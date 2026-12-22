"""Fleet readiness: run_uuid, ISO 8601 start/end times with UTC offset, schema version, indexes,
upstream de-duplication by run_uuid.

The PostgreSQL tests run only when ``TESTER_TEST_PG_URL`` points at a scratch database
(e.g. ``postgresql://user@localhost:5432/tester_test``); every table in it may be dropped.
"""
import os
import sqlite3
import uuid
from datetime import datetime

import pytest

from tester.UpstreamSync import _PostgresUpstreamAdapter
from tester.database.base import DatabaseInterface
from tester.database.sqlite_db import SQLiteDatabase

PG_URL = os.environ.get("TESTER_TEST_PG_URL", "")


def _run(tester, program="Test Program", serial="SN-1"):
    tester.select_program(program)
    tester.serial_number = serial
    tester.run()
    tester.wait_for_test_end()
    return tester.test_run


def _offset_of_local(dt: datetime):
    return dt.astimezone().utcoffset()


# ── run_uuid and ISO times ───────────────────────────────────────────────────

def test_run_gets_uuid_and_iso_times_with_offset(headless_tester):
    run = _run(headless_tester)
    assert str(uuid.UUID(run.run_uuid)) == run.run_uuid
    started = datetime.fromisoformat(run.started_at)
    ended = datetime.fromisoformat(run.ended_at)
    assert started.utcoffset() == _offset_of_local(run.start_date)
    assert started.replace(tzinfo=None) == run.start_date and ended.replace(tzinfo=None) == run.end_date

    stored = headless_tester.db.get_run(run.run_id)
    assert (stored.run_uuid, stored.started_at, stored.ended_at) == (run.run_uuid, run.started_at, run.ended_at)
    import json
    runs = headless_tester.db.get_runs()
    runs = json.loads(runs) if isinstance(runs, str) else runs
    runs = runs.get("runs", runs) if isinstance(runs, dict) else runs
    listed = next(r for r in runs if r["run_id"] == run.run_id)
    assert listed["run_uuid"] == run.run_uuid and listed["started_at"] == run.started_at
    assert headless_tester.db.db.find_run_by_uuid(run.run_uuid) == run.run_id
    assert headless_tester.db.db.find_run_by_uuid("nope") is None
    assert headless_tester.db.db.find_run_by_uuid("") is None


def test_every_run_gets_its_own_uuid(headless_tester):
    a, b = _run(headless_tester).run_uuid, _run(headless_tester).run_uuid
    assert a and b and a != b


def test_legacy_rows_read_with_empty_uuid_and_times(tmp_path):
    db = SQLiteDatabase(str(tmp_path / "t.db"))
    with sqlite3.connect(str(tmp_path / "t.db")) as con:
        con.execute("INSERT INTO runs (tester, tester_ver, dut, dut_desc, dut_product_id, dut_image, program, "
                    "program_desc, start_date, end_date, result, log, attachment) VALUES "
                    "('T','1','D','','','','P','','2026-01-01 10:00:00.000000','2026-01-01 10:01:00.000000',"
                    "'PASS','[]',X'')")
    run = db.get_run(1)
    assert run.run_uuid == "" and run.started_at == "" and run.ended_at == ""


def test_report_shows_utc_offset(headless_tester):
    from tester.TestReport import TestReport
    run = headless_tester.db.get_run(_run(headless_tester).run_id)
    label = TestReport(run)._utc_offset_label()
    assert label.startswith("UTC") and len(label) == 9
    assert f"({label})" in TestReport(run, config=headless_tester.config).generate()
    run.started_at = ""
    assert TestReport(run)._utc_offset_label() == ""


# ── schema version and indexes ───────────────────────────────────────────────

def _stored_version(path):
    with sqlite3.connect(str(path)) as con:
        return con.execute("SELECT version, framework_version FROM schema_version WHERE id = 1").fetchone()


def test_new_database_records_schema_version(tmp_path):
    db = SQLiteDatabase(str(tmp_path / "t.db"))
    assert _stored_version(tmp_path / "t.db")[0] == DatabaseInterface.SCHEMA_VERSION
    assert db.schema_status() == {"database": DatabaseInterface.SCHEMA_VERSION,
                                  "framework": DatabaseInterface.SCHEMA_VERSION, "state": "current"}


def test_older_schema_is_upgraded_and_newer_is_never_lowered(tmp_path):
    path = tmp_path / "t.db"
    SQLiteDatabase(str(path))
    with sqlite3.connect(str(path)) as con:
        con.execute("UPDATE schema_version SET version = 0")
    SQLiteDatabase(str(path))
    assert _stored_version(path)[0] == DatabaseInterface.SCHEMA_VERSION

    future = DatabaseInterface.SCHEMA_VERSION + 5
    with sqlite3.connect(str(path)) as con:
        con.execute("UPDATE schema_version SET version = ?", (future,))
    db = SQLiteDatabase(str(path))
    assert _stored_version(path)[0] == future
    assert db.schema_status()["state"] == "newer"


def test_database_without_schema_table_reports_unknown(tmp_path):
    db = SQLiteDatabase(str(tmp_path / "t.db"))
    with sqlite3.connect(str(tmp_path / "t.db")) as con:
        con.execute("DROP TABLE schema_version")
    assert db.schema_status()["state"] == "unknown"


def test_indexes_exist(tmp_path):
    SQLiteDatabase(str(tmp_path / "t.db"))
    with sqlite3.connect(str(tmp_path / "t.db")) as con:
        names = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type = 'index'")}
    assert {"idx_runs_run_uuid", "idx_runs_station_start", "idx_results_run_id"} <= names


def test_legacy_table_missing_indexed_columns_still_opens(tmp_path):
    path = tmp_path / "old.db"
    with sqlite3.connect(str(path)) as con:
        con.execute("CREATE TABLE runs (run_id integer primary key autoincrement, tester text)")
    SQLiteDatabase(str(path))           # must not raise on idx_runs_station_start
    with sqlite3.connect(str(path)) as con:
        cols = {r[1] for r in con.execute("PRAGMA table_info(runs)")}
    assert {"run_uuid", "started_at", "ended_at"} <= cols


# ── upstream de-duplication by run_uuid ──────────────────────────────────────

class _LedgerlessAdapter(_PostgresUpstreamAdapter):
    """The PostgreSQL adapter's push logic over a SQLite DB, with an in-memory ledger."""

    def __init__(self, path):
        self._db = SQLiteDatabase(str(path))
        self.ledger = {}

    def has_synced(self, station_id, entity_type, source_id):
        return (station_id, entity_type, int(source_id)) in self.ledger

    def _record_ledger(self, station_id, entity_type, source_id, upstream_id):
        self.ledger[(station_id, entity_type, int(source_id))] = upstream_id

    def synced_run_keys(self, station_id):
        with sqlite3.connect(self._db.db_file) as con:
            runs = {r[0]: (r[1] or '', r[2] or '') for r in con.execute("SELECT run_id, run_uuid, start_date FROM runs")}
        return {src: runs.get(up) for (st, kind, src), up in self.ledger.items() if st == station_id and kind == "run"}


def test_push_links_a_run_already_upstream_by_uuid(headless_tester, tmp_path):
    run = headless_tester.db.get_run(_run(headless_tester).run_id)
    up = _LedgerlessAdapter(tmp_path / "up.db")
    first = up.push_run("ST", run.run_id, run)
    assert first is not None
    up.ledger.clear()                                   # ledger lost / local DB restored
    assert up.push_run("ST", run.run_id, run) is None   # linked, not inserted again
    assert up.ledger[("ST", "run", run.run_id)] == first
    with sqlite3.connect(str(tmp_path / "up.db")) as con:
        assert con.execute("SELECT COUNT(*) FROM runs").fetchone()[0] == 1
    # legacy runs without a uuid are still pushed normally
    run.run_uuid = ""
    up.ledger.clear()
    assert up.push_run("ST", run.run_id, run) is not None


def test_sync_status_reports_upstream_schema(headless_tester, tmp_path):
    from tester.StationConfig import StationConfig
    from tester.UpstreamSync import UpstreamSyncManager
    _run(headless_tester)
    up = _LedgerlessAdapter(tmp_path / "up.db")
    up.push_history_entry = lambda station_id, entry: None
    up.push_station_lock = lambda rec: None
    up.close = lambda: None
    cfg = StationConfig(station_id="ST-1", upstream_pg_host="pg.internal",
                        upstream_pg_database="central", upstream_sync_interval_s=0)
    sync = UpstreamSyncManager(headless_tester.db, cfg, "ST-1", upstream_factory=lambda _u: up)
    assert sync.status()["upstream_schema"] is None
    res = sync.sync_now()
    assert res["success"] and res["status"]["upstream_schema"]["state"] == "current"


# ── PostgreSQL (opt-in) ──────────────────────────────────────────────────────

@pytest.fixture
def pg():
    if not PG_URL:
        pytest.skip("set TESTER_TEST_PG_URL to run PostgreSQL tests")
    psycopg2 = pytest.importorskip("psycopg2")
    con = psycopg2.connect(PG_URL)
    con.autocommit = True
    with con.cursor() as cur:
        cur.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public")
    con.close()
    from tester.database.postgres_db import PostgreSQLDatabase
    db = PostgreSQLDatabase(PG_URL)
    yield db
    db.close()


def test_postgres_schema_version_columns_and_uuid(pg, headless_tester):
    assert pg.schema_status()["state"] == "current"
    run = headless_tester.db.get_run(_run(headless_tester).run_id)
    rid = pg.create_run(run)
    pg.update_run_end(type("R", (), {**vars(run), "run_id": rid})())
    got = pg.get_run(rid)
    assert (got.run_uuid, got.started_at, got.ended_at) == (run.run_uuid, run.started_at, run.ended_at)
    assert pg.find_run_by_uuid(run.run_uuid) == rid

    conn = pg._get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("UPDATE schema_version SET version = %s", (DatabaseInterface.SCHEMA_VERSION + 3,))
            conn.commit()
            cur.execute("SELECT indexname FROM pg_indexes WHERE tablename IN ('runs', 'results')")
            names = {r[0] for r in cur.fetchall()}
    finally:
        pg._return_connection(conn)
    assert {"idx_runs_run_uuid", "idx_runs_station_start", "idx_results_run_id"} <= names
    from tester.database.postgres_db import PostgreSQLDatabase
    again = PostgreSQLDatabase(PG_URL)       # a station with an older framework connects
    try:
        assert again.schema_status() == {"database": DatabaseInterface.SCHEMA_VERSION + 3,
                                         "framework": DatabaseInterface.SCHEMA_VERSION, "state": "newer"}
    finally:
        again.close()


def test_postgres_adapter_dedupes_by_uuid(pg, headless_tester):
    run = headless_tester.db.get_run(_run(headless_tester).run_id)
    pg.close()
    up = _PostgresUpstreamAdapter(PG_URL)
    try:
        first = up.push_run("ST", run.run_id, run)
        assert first is not None
        assert up.push_run("ST-other-ledger", run.run_id, run) is None   # same uuid → linked
        assert up.has_synced("ST-other-ledger", "run", run.run_id)
        assert up.schema_status()["state"] == "current"
    finally:
        up.close()
