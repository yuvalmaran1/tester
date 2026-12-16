"""Tests for SQLite pre-migration backup, admin DB backup download, and multi-station upstream sync."""
from __future__ import annotations

import sqlite3

from tester.Operator import hash_password
from tester.StationConfig import StationConfig
from tester.UpstreamSync import UpstreamSyncManager, build_postgres_url
from tester.database.sqlite_db import SQLiteDatabase


class _FakeUpstreamAdapter:
    """In-memory multi-station upstream store mirroring PostgreSQL SERIAL IDs + sync_ledger."""

    def __init__(self) -> None:
        self.next_run_id = 1
        self.next_hist_id = 1
        self.runs: dict[int, tuple[str, object, list]] = {}
        self.history: dict[int, dict] = {}
        self.locks: dict[str, dict] = {}
        self.ledger: dict[tuple[str, str, int], int] = {}

    def push_run(self, station_id: str, local_run_id: int, run):
        key = (station_id, "run", int(local_run_id))
        if key in self.ledger:
            return None
        uid = self.next_run_id
        self.next_run_id += 1
        self.runs[uid] = (station_id, run, list(run.test_results))
        self.ledger[key] = uid
        return uid

    def push_history_entry(self, station_id: str, entry: dict):
        key = (station_id, "config_history", int(entry["id"]))
        if key in self.ledger:
            return None
        uid = self.next_hist_id
        self.next_hist_id += 1
        self.history[uid] = dict(entry)
        self.ledger[key] = uid
        return uid

    def push_station_lock(self, lock_record: dict):
        self.locks[lock_record["station_id"]] = dict(lock_record)

    def close(self):
        pass


def test_sqlite_creates_pre_migration_backup_before_altering(tmp_path):
    db_file = tmp_path / "legacy.db"
    # Create a legacy runs table missing newer trace columns
    con = sqlite3.connect(str(db_file))
    con.execute("CREATE TABLE runs (run_id integer primary key autoincrement, tester text)")
    con.execute("INSERT INTO runs (tester) VALUES ('old_tester')")
    con.commit()
    con.close()

    SQLiteDatabase(str(db_file))
    backups = list(tmp_path.glob("legacy.pre-migration-*.bak"))
    assert len(backups) == 1
    assert backups[0].stat().st_size > 0


def test_admin_db_backup_download_endpoint(make_tester, tmp_path):
    tester = make_tester(require_login=True)
    client = tester.interface.app.test_client()

    tester.db.add_operator("op1", "Operator One", hash_password("secret"), "operator")
    tester._login_handler({"username": "op1", "password": "secret"})
    assert client.get("/api/admin/db-backup").status_code == 403

    tester._login_handler({"username": "admin", "password": "admin"})
    resp = client.get("/api/admin/db-backup")
    assert resp.status_code == 200
    assert resp.data.startswith(b"SQLite format 3\x00")
    assert "attachment;" in resp.headers.get("Content-Disposition", "")


def test_multi_station_upstream_sync_handles_colliding_local_run_ids(make_tester):
    shared_upstream = _FakeUpstreamAdapter()

    # Two independent stations, each with its own local SQLite DB starting at run_id = 1
    t_a = make_tester()
    t_b = make_tester()
    t_a.serial_number = "SN-A1"
    t_b.serial_number = "SN-B1"
    t_a.run()
    t_a.wait_for_test_end()
    t_b.run()
    t_b.wait_for_test_end()

    assert t_a.test_run.run_id == 1
    assert t_b.test_run.run_id == 1

    cfg_a = StationConfig(
        station_id="STATION-A",
        upstream_pg_host="pg.internal",
        upstream_pg_database="central_ate",
        upstream_pg_user="sync_user",
        upstream_pg_password="s3cr3t!pass",
        upstream_sync_interval_s=0,
    )
    cfg_b = StationConfig(
        station_id="STATION-B",
        upstream_pg_host="pg.internal",
        upstream_pg_database="central_ate",
        upstream_pg_user="sync_user",
        upstream_pg_password="s3cr3t!pass",
        upstream_sync_interval_s=0,
    )
    assert "s3cr3t%21pass@" in build_postgres_url(cfg_a)

    sync_a = UpstreamSyncManager(t_a.db, cfg_a, "STATION-A", upstream_factory=lambda _u: shared_upstream)
    sync_b = UpstreamSyncManager(t_b.db, cfg_b, "STATION-B", upstream_factory=lambda _u: shared_upstream)

    init_res = sync_a.initialize_upstream()
    assert init_res["success"] is True and init_res["tables_ready"] is True

    res_a = sync_a.sync_now()
    res_b = sync_b.sync_now()
    assert res_a["success"] is True and res_a["runs_pushed"] == 1
    assert res_b["success"] is True and res_b["runs_pushed"] == 1

    # Both local run_id=1 runs coexist upstream under distinct global run_ids (1 and 2)
    assert sorted(shared_upstream.runs.keys()) == [1, 2]
    assert shared_upstream.runs[1][0] == "STATION-A"
    assert shared_upstream.runs[1][1].metadata["local_run_id"] == 1
    assert shared_upstream.runs[2][0] == "STATION-B"
    assert shared_upstream.runs[2][1].metadata["local_run_id"] == 1

    # Re-syncing is idempotent (0 new runs pushed)
    res_a2 = sync_a.sync_now()
    assert res_a2["success"] is True and res_a2["runs_pushed"] == 0
    assert len(shared_upstream.runs) == 2
