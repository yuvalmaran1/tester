"""Periodic and on-demand sync from a local SQLite station DB to a central PostgreSQL server.

Each station operates independently against its local SQLite database (so tests
never block on network hiccups). When upstream PostgreSQL credentials are
configured in ``station.json``, :class:`UpstreamSyncManager` pushes completed
runs (with all test results), configuration/drift audit history, and the
station's current lock seal to the central server.

Multi-station safety: local ``run_id`` / ``config_history.id`` values are only
unique per station. The upstream server assigns its own globally unique
``SERIAL`` primary keys and tracks ``(source_station_id, entity_type,
source_id) -> upstream_id`` in ``sync_ledger`` so multiple stations never
collide and retries are 100% idempotent.
"""
from __future__ import annotations

import json as std_json
import logging
import threading
from datetime import datetime
from typing import Any, Callable
from urllib.parse import quote

import psycopg2
from psycopg2 import sql as pg_sql

from .database.postgres_db import PostgreSQLDatabase

LOGGER = logging.getLogger("tester.upstream_sync")


def build_postgres_url(station_config) -> str:
    """Build a ``postgresql://`` URL from StationConfig fields, or ``''`` if disabled."""
    host = (getattr(station_config, "upstream_pg_host", "") or "").strip()
    database = (getattr(station_config, "upstream_pg_database", "") or "").strip()
    if not host or not database:
        return ""
    port = int(getattr(station_config, "upstream_pg_port", 5432) or 5432)
    user = (getattr(station_config, "upstream_pg_user", "") or "").strip()
    secret = getattr(station_config, "upstream_pg_password", None)
    password = secret.get_secret_value() if hasattr(secret, "get_secret_value") else (secret or "")

    if user:
        auth = f"{quote(user, safe='')}:{quote(password, safe='')}@" if password else f"{quote(user, safe='')}@"
    else:
        auth = ""
    return f"postgresql://{auth}{host}:{port}/{quote(database, safe='')}"


def _same_run(local: tuple[str, str], upstream: tuple[str, str] | None) -> bool:
    """Whether a ledger entry's upstream run is this local run; both are ``(run_uuid, start_date)``."""
    if upstream is None:
        return True         # deleted upstream on purpose: do not send it again
    if local[0] and upstream[0]:
        return local[0] == upstream[0]
    return local[1] == upstream[1]


def ensure_postgres_database(station_config) -> bool:
    """Create the configured PostgreSQL database if it does not exist yet.

    Returns ``True`` when the database was newly created, ``False`` if it
    already existed or if the maintenance DB was inaccessible (in which case
    the caller proceeds directly to initializing tables on the target DB).
    """
    host = (getattr(station_config, "upstream_pg_host", "") or "").strip()
    database = (getattr(station_config, "upstream_pg_database", "") or "").strip()
    port = int(getattr(station_config, "upstream_pg_port", 5432) or 5432)
    user = (getattr(station_config, "upstream_pg_user", "") or "").strip()
    secret = getattr(station_config, "upstream_pg_password", None)
    password = secret.get_secret_value() if hasattr(secret, "get_secret_value") else (secret or "")

    try:
        conn = psycopg2.connect(
            host=host,
            port=port,
            database="postgres",
            user=user or None,
            password=password or None,
            connect_timeout=5,
        )
    except psycopg2.Error as exc:
        LOGGER.info(f"Skipping CREATE DATABASE check via 'postgres' maintenance DB: {exc}")
        return False

    try:
        conn.autocommit = True
        with conn.cursor() as cursor:
            cursor.execute("SELECT 1 FROM pg_database WHERE datname = %s", (database,))
            if cursor.fetchone() is not None:
                return False
            cursor.execute(pg_sql.SQL("CREATE DATABASE {}").format(pg_sql.Identifier(database)))
            return True
    finally:
        conn.close()


class _PostgresUpstreamAdapter:
    """Thin wrapper around PostgreSQLDatabase adding the ``sync_ledger`` table."""

    LEDGER_TABLE = "sync_ledger"

    def __init__(self, url: str) -> None:
        self._db = PostgreSQLDatabase(url)
        self._ensure_ledger()

    def _ensure_ledger(self) -> None:
        conn = self._db._get_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute(
                    f"CREATE TABLE IF NOT EXISTS {self.LEDGER_TABLE} ("
                    "source_station_id TEXT NOT NULL, "
                    "entity_type TEXT NOT NULL, "
                    "source_id INTEGER NOT NULL, "
                    "upstream_id INTEGER, "
                    "synced_at TEXT NOT NULL, "
                    "PRIMARY KEY (source_station_id, entity_type, source_id))"
                )
                conn.commit()
        finally:
            self._db._return_connection(conn)

    def has_synced(self, station_id: str, entity_type: str, source_id: int) -> bool:
        conn = self._db._get_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute(
                    f"SELECT 1 FROM {self.LEDGER_TABLE} "
                    "WHERE source_station_id = %s AND entity_type = %s AND source_id = %s",
                    (station_id, entity_type, int(source_id)),
                )
                return cursor.fetchone() is not None
        finally:
            self._db._return_connection(conn)

    def synced_run_keys(self, station_id: str) -> dict[int, tuple[str, str] | None]:
        """``{local run_id: (run_uuid, start_date)}`` of the runs the ledger lists for *station_id*.

        The value is None when the run was deleted upstream after it was synced.
        """
        conn = self._db._get_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute(
                    f"SELECT l.source_id, r.run_id, r.run_uuid, r.start_date FROM {self.LEDGER_TABLE} l "
                    f"LEFT JOIN {self._db.RUNS_TABLE} r ON r.run_id = l.upstream_id "
                    "WHERE l.source_station_id = %s AND l.entity_type = 'run'", (station_id,))
                return {int(r[0]): (r[2] or '', r[3] or '') if r[1] is not None else None
                        for r in cursor.fetchall()}
        finally:
            self._db._return_connection(conn)

    def push_run(self, station_id: str, local_run_id: int, run) -> int | None:
        """Insert *run* and all its results under a new upstream ``run_id``; returns it or None if already synced.

        A run is recognised by its ``run_uuid``. The ledger alone is not enough: before run ids
        were kept across "Clear Database", a new run could get the id of an older, synced one.
        """
        run_uuid = getattr(run, 'run_uuid', '') or ''
        existing = self._db.find_run_by_uuid(run_uuid)
        if existing is not None:
            # An earlier sync may have been cut off between the run and its last result
            if self._db.count_results(existing) < len(run.test_results):
                self._db.delete_results(existing)
                for res in run.test_results:
                    self._db.append_result(res, existing)
            self._record_ledger(station_id, "run", local_run_id, existing)
            return None
        if self.has_synced(station_id, "run", local_run_id) and _same_run(
                (run_uuid, str(run.start_date)), self.synced_run_keys(station_id).get(int(local_run_id))):
            return None
        upstream_run_id = self._db.create_run(run)
        for res in run.test_results:
            self._db.append_result(res, upstream_run_id)
        self._record_ledger(station_id, "run", local_run_id, upstream_run_id)
        return upstream_run_id

    def push_history_entry(self, station_id: str, entry: dict[str, Any]) -> int | None:
        local_id = int(entry["id"])
        if self.has_synced(station_id, "config_history", local_id):
            return None
        rec = self._db.append_maintenance_operation(
            station_id=entry.get("station_id") or station_id,
            operator=entry.get("operator", ""),
            event_type=entry.get("event_type", ""),
            summary=entry.get("summary", ""),
            details=entry.get("details") or {},
            category=entry.get("category", ""),
            asset=entry.get("asset", ""),
            result=entry.get("result", ""),
            run_id=entry.get("run_id"),
            corrects_id=entry.get("corrects_id"),
            timestamp=entry.get("timestamp") or None,
        )
        upstream_id = int(rec["id"])
        self._record_ledger(station_id, "config_history", local_id, upstream_id)
        return upstream_id

    def push_station_lock(self, lock_record: dict[str, Any]) -> None:
        self._db.set_station_lock(
            station_id=lock_record["station_id"],
            locked=bool(lock_record.get("locked")),
            locked_by=lock_record.get("locked_by", ""),
            locked_at=lock_record.get("locked_at", ""),
            note=lock_record.get("note", ""),
            manifest=lock_record.get("manifest") or {},
        )

    def _record_ledger(self, station_id: str, entity_type: str, source_id: int, upstream_id: int) -> None:
        ts = datetime.now().isoformat(timespec="seconds")
        conn = self._db._get_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute(
                    f"INSERT INTO {self.LEDGER_TABLE} "
                    "(source_station_id, entity_type, source_id, upstream_id, synced_at) "
                    "VALUES (%s, %s, %s, %s, %s) ON CONFLICT (source_station_id, entity_type, source_id) "
                    "DO UPDATE SET upstream_id = EXCLUDED.upstream_id, synced_at = EXCLUDED.synced_at",
                    (station_id, entity_type, int(source_id), int(upstream_id), ts),
                )
                conn.commit()
        finally:
            self._db._return_connection(conn)

    def schema_status(self) -> dict[str, Any]:
        return self._db.schema_status()

    def close(self) -> None:
        self._db.close()


class UpstreamSyncManager:
    """Manages periodic and manual syncs from a local SQLite TestDB to upstream PostgreSQL."""

    def __init__(
        self,
        local_db,
        station_config,
        station_id: str,
        *,
        upstream_factory: Callable[[str], Any] = _PostgresUpstreamAdapter,
    ) -> None:
        self._local_db = local_db
        self._station_config = station_config
        self._station_id = station_id
        self._upstream_factory = upstream_factory
        self._lock = threading.Lock()
        self._timer: threading.Timer | None = None
        self._stopped = threading.Event()
        self._syncing = False
        self._last_sync_at = ""
        self._last_error = ""
        self._last_result: dict[str, Any] = {}
        self._runs_rechecked = False    # see _missed_run_ids
        self._upstream_schema: dict[str, Any] | None = None   # schema_status() of the upstream DB at the last sync

    @property
    def _is_sqlite_local(self) -> bool:
        return hasattr(self._local_db.db, "list_completed_run_ids_after")

    @property
    def enabled(self) -> bool:
        return self._is_sqlite_local and bool(build_postgres_url(self._station_config))

    def reconfigure(self, station_config, station_id: str) -> None:
        self.stop()
        self._station_config = station_config
        self._station_id = station_id
        self._runs_rechecked = False
        self._stopped.clear()
        self.start_background()

    def start_background(self) -> None:
        interval = int(getattr(self._station_config, "upstream_sync_interval_s", 0) or 0)
        if not self.enabled or interval <= 0 or self._stopped.is_set():
            return
        self._schedule_next(interval)

    def _schedule_next(self, interval: int) -> None:
        if self._stopped.is_set():
            return

        def _tick():
            if self._stopped.is_set():
                return
            try:
                self.sync_now()
            except Exception as exc:
                LOGGER.warning(f"Background upstream sync failed: {exc}")
            finally:
                next_interval = int(getattr(self._station_config, "upstream_sync_interval_s", 0) or 0)
                if self.enabled and next_interval > 0 and not self._stopped.is_set():
                    self._schedule_next(next_interval)

        t = threading.Timer(interval, _tick)
        t.daemon = True
        self._timer = t
        t.start()

    def stop(self) -> None:
        self._stopped.set()
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None

    def status(self) -> dict[str, Any]:
        host = (getattr(self._station_config, "upstream_pg_host", "") or "").strip()
        port = int(getattr(self._station_config, "upstream_pg_port", 5432) or 5432)
        database = (getattr(self._station_config, "upstream_pg_database", "") or "").strip()
        user = (getattr(self._station_config, "upstream_pg_user", "") or "").strip()
        secret = getattr(self._station_config, "upstream_pg_password", None)
        has_password = bool(secret.get_secret_value() if hasattr(secret, "get_secret_value") else secret)
        interval = int(getattr(self._station_config, "upstream_sync_interval_s", 0) or 0)
        pending_runs = 0
        last_synced_run_id = 0
        last_sync_at = self._last_sync_at
        last_error = self._last_error

        if self._is_sqlite_local:
            cur = self._local_db.db.get_sync_cursor("run")
            last_synced_run_id = cur["last_synced_id"]
            if not last_sync_at and cur["last_sync_at"]:
                last_sync_at = cur["last_sync_at"]
            if not last_error and cur["last_error"]:
                last_error = cur["last_error"]
            pending_runs = len(self._local_db.db.list_completed_run_ids_after(last_synced_run_id))

        return {
            "enabled": self.enabled,
            "local_sqlite": self._is_sqlite_local,
            "host": host,
            "port": port,
            "database": database,
            "user": user,
            "has_password": has_password,
            "interval_s": interval,
            "syncing": self._syncing,
            "last_sync_at": last_sync_at,
            "last_error": last_error,
            "last_synced_run_id": last_synced_run_id,
            "pending_runs": pending_runs,
            "upstream_schema": self._upstream_schema,
            "last_result": self._last_result,
        }

    def initialize_upstream(self) -> dict[str, Any]:
        """Create the upstream PostgreSQL database (if missing) and initialize all tables."""
        url = build_postgres_url(self._station_config)
        if not url:
            return {"success": False, "error": "Upstream PostgreSQL host and database are not configured."}

        with self._lock:
            upstream = None
            try:
                db_created = False
                if self._upstream_factory is _PostgresUpstreamAdapter:
                    db_created = ensure_postgres_database(self._station_config)
                upstream = self._upstream_factory(url)
                self._last_error = ""
                return {
                    "success": True,
                    "database": (getattr(self._station_config, "upstream_pg_database", "") or "").strip(),
                    "database_created": db_created,
                    "tables_ready": True,
                    "status": self.status(),
                }
            except Exception as exc:
                err = f"{type(exc).__name__}: {exc}"
                self._last_error = err
                LOGGER.warning(f"Upstream initialization failed: {err}")
                return {"success": False, "error": err, "status": self.status()}
            finally:
                if upstream is not None:
                    try:
                        upstream.close()
                    except Exception:
                        pass

    def _missed_run_ids(self, upstream, cursor: int) -> list[int]:
        """Completed runs at or before the sync cursor that the upstream database does not have.

        Earlier versions skipped runs whose id was reused after "Clear Database", and runs that
        ended UNKNOWN (info-only). Checked on the first sync after start-up. An upstream with no
        ledger for this station is a new one, and is not filled with the whole history.
        """
        if cursor <= 0 or not hasattr(upstream, "synced_run_keys"):
            return []
        synced = upstream.synced_run_keys(self._station_id)
        if not synced:
            return []
        missed = [rid for rid, run_uuid, start in self._local_db.db.list_completed_run_keys()
                  if rid <= cursor and not (rid in synced and _same_run((run_uuid, start), synced[rid]))]
        if missed:
            LOGGER.warning(f"{len(missed)} earlier run(s) are missing upstream; sending them now")
        return missed

    def sync_now(self) -> dict[str, Any]:
        """Synchronize all new completed runs, config history, and station lock upstream."""
        if not self._is_sqlite_local:
            return {"success": False, "error": "Upstream sync is only used when the local DB is SQLite."}
        url = build_postgres_url(self._station_config)
        if not url:
            return {"success": False, "error": "Upstream PostgreSQL host and database are not configured."}

        with self._lock:
            self._syncing = True
            upstream = None
            runs_pushed = 0
            runs_skipped = 0
            history_pushed = 0
            lock_synced = False
            try:
                upstream = self._upstream_factory(url)
                local = self._local_db.db
                if hasattr(upstream, "schema_status"):
                    self._upstream_schema = upstream.schema_status()
                    if self._upstream_schema.get("state") == "newer":
                        LOGGER.warning(
                            f"Upstream database schema v{self._upstream_schema.get('database')} is newer than "
                            f"this framework's v{self._upstream_schema.get('framework')}; syncing without "
                            "migrating it. Update the tester framework.")

                # 1. Sync completed runs (each gets a new globally unique run_id upstream)
                run_cursor = local.get_sync_cursor("run")
                last_run_id = run_cursor["last_synced_id"]
                max_run_id = local.max_run_id()
                if last_run_id > max_run_id:        # the database was cleared or replaced
                    last_run_id = max_run_id
                    self._runs_rechecked = False
                    local.set_sync_cursor("run", last_run_id)
                missed = [] if self._runs_rechecked else self._missed_run_ids(upstream, last_run_id)
                for local_run_id in missed + local.list_completed_run_ids_after(last_run_id):
                    run_obj = self._local_db.get_run(local_run_id)
                    if not run_obj.station_id:
                        run_obj.station_id = self._station_id
                    run_obj.metadata = {**(run_obj.metadata or {}), "local_run_id": local_run_id}
                    res = upstream.push_run(self._station_id, local_run_id, run_obj)
                    if res is not None:
                        runs_pushed += 1
                    else:
                        runs_skipped += 1
                    last_run_id = max(last_run_id, local_run_id)
                    local.set_sync_cursor("run", last_run_id)
                self._runs_rechecked = True

                # 2. Sync config & drift audit history
                hist_cursor = local.get_sync_cursor("config_history")
                last_hist_id = hist_cursor["last_synced_id"]
                for entry in local.list_config_history_after(last_hist_id):
                    res = upstream.push_history_entry(self._station_id, entry)
                    if res is not None:
                        history_pushed += 1
                    last_hist_id = int(entry["id"])
                    local.set_sync_cursor("config_history", last_hist_id)

                # 3. Sync station lock record
                lock_rec = self._local_db.get_station_lock(self._station_id)
                if lock_rec:
                    upstream.push_station_lock(lock_rec)
                    lock_synced = True

                self._last_sync_at = datetime.now().isoformat(timespec="seconds")
                self._last_error = ""
                self._last_result = {
                    "runs_pushed": runs_pushed,
                    "runs_skipped": runs_skipped,
                    "history_pushed": history_pushed,
                    "lock_synced": lock_synced,
                }
                local.set_sync_cursor("run", last_run_id, "")
                return {"success": True, **self._last_result, "status": self.status()}
            except Exception as exc:
                err = f"{type(exc).__name__}: {exc}"
                self._last_error = err
                try:
                    cur = self._local_db.db.get_sync_cursor("run")
                    self._local_db.db.set_sync_cursor("run", cur["last_synced_id"], err)
                except Exception:
                    pass
                LOGGER.warning(f"Upstream sync error: {err}")
                return {"success": False, "error": err, "status": self.status()}
            finally:
                self._syncing = False
                if upstream is not None:
                    try:
                        upstream.close()
                    except Exception:
                        pass
