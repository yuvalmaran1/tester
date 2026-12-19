"""Integration tests for run kinds: stored on the run, listed, filtered, reported and synced upstream."""
import copy
import json
import sqlite3

import pytest

from tester.StationConfig import StationConfig
from tester.TestReport import TestReport
from tester.UpstreamSync import UpstreamSyncManager
from tester.database.postgres_db import PostgreSQLDatabase
from tester.database.sqlite_db import SQLiteDatabase
from tests.conftest import DUTS_STANDARD


def _duts_with_calibration():
    d = copy.deepcopy(DUTS_STANDARD)
    prod = d["duts"][0]["programs"][0]
    prod.pop("default_serial_number", None)
    cal = {"name": "Calibration", "description": "Station calibration",
           "kind": "calibration", "testsuites": ["Suite1"]}
    d["duts"][0]["programs"].append(cal)
    return d


class _SqliteUpstreamAdapter:
    """Upstream adapter backed by a real database: pushes through ``create_run`` like the
    PostgreSQL adapter does, so the stored columns (including ``run_kind``) are exercised."""

    def __init__(self, path):
        self.db = SQLiteDatabase(str(path))
        self.ledger = {}

    def push_run(self, station_id, local_run_id, run):
        key = (station_id, "run", int(local_run_id))
        if key in self.ledger:
            return None
        uid = self.db.create_run(run)
        for res in run.test_results:
            self.db.append_result(res, uid)
        self.ledger[key] = uid
        return uid

    def push_history_entry(self, station_id, entry):
        return None

    def push_station_lock(self, lock_record):
        pass

    def close(self):
        pass


@pytest.fixture
def tester(make_tester):
    return make_tester(_duts_with_calibration())


def _run(tester, program, serial=""):
    tester.select_program(program)
    tester.serial_number = serial
    tester.run()
    tester.wait_for_test_end()
    return tester.test_run.run_id


def test_production_still_requires_serial(tester):
    tester.select_program("Test Program")
    tester.serial_number = ""
    with pytest.raises(ValueError, match="serial number is required"):
        tester.run()


def test_calibration_run_needs_no_serial_and_is_stored_with_kind(tester):
    tester.select_program("Calibration")
    assert tester.state["program"]["kind"] == "calibration"
    assert tester.state["program"]["needs_serial_number"] is False
    assert tester.state["program_kinds"] == {"Test Program": "production", "Calibration": "calibration"}

    cal_id = _run(tester, "Calibration")
    prod_id = _run(tester, "Test Program", serial="SN-1")

    assert tester.db.get_run(cal_id).run_kind == "calibration"
    assert tester.db.get_run(prod_id).run_kind == "production"

    runs = {r["run_id"]: r for r in json.loads(tester.db.get_runs())}
    assert runs[cal_id]["run_kind"] == "calibration"
    assert runs[prod_id]["run_kind"] == "production"


def test_query_filter_by_kind(tester):
    cal_id = _run(tester, "Calibration")
    prod_id = _run(tester, "Test Program", serial="SN-1")

    cal = tester.db.query_test_results({"test_names": "Pass Test", "kinds": "calibration"})
    assert {r["run_id"] for r in cal} == {cal_id}
    assert all(r["Kind"] == "calibration" for r in cal)

    both = tester.db.query_test_results({"test_names": "Pass Test", "kinds": "production,calibration"})
    assert {r["run_id"] for r in both} == {cal_id, prod_id}

    client = tester.interface.app.test_client()
    resp = client.get("/query_test_results", query_string={"test_names": "Pass Test", "kinds": "production"})
    assert resp.status_code == 200
    assert {r["run_id"] for r in json.loads(resp.data)} == {prod_id}


def test_legacy_runs_without_kind_count_as_production(tester):
    prod_id = _run(tester, "Test Program", serial="SN-1")
    con = sqlite3.connect(tester.config.db_config)
    con.execute("UPDATE runs SET run_kind = NULL WHERE run_id = ?", (prod_id,))
    con.commit()
    con.close()

    assert tester.db.get_run(prod_id).run_kind == "production"
    assert json.loads(tester.db.get_runs())[0]["run_kind"] == "production"
    res = tester.db.query_test_results({"test_names": "Pass Test", "kinds": "production"})
    assert {r["run_id"] for r in res} == {prod_id}


def test_existing_database_is_migrated_with_run_kind(tmp_path):
    db_file = tmp_path / "old.db"
    con = sqlite3.connect(str(db_file))
    con.execute("CREATE TABLE runs (run_id integer primary key autoincrement, tester text)")
    con.commit()
    con.close()
    SQLiteDatabase(str(db_file))
    con = sqlite3.connect(str(db_file))
    cols = {row[1] for row in con.execute("PRAGMA table_info(runs)")}
    con.close()
    assert "run_kind" in cols


def test_report_shows_kind(tester):
    cal_id = _run(tester, "Calibration")
    run = tester.db.get_run(cal_id)
    html = TestReport(run, config=tester.config).generate()
    assert ">Kind<" in html and "Calibration" in html
    assert TestReport(run, config=tester.config).generate_pdf().startswith(b"%PDF")


def test_calibration_run_is_synced_upstream_with_its_kind(tester, tmp_path):
    cal_id = _run(tester, "Calibration")
    prod_id = _run(tester, "Test Program", serial="SN-1")
    upstream = _SqliteUpstreamAdapter(tmp_path / "upstream.db")
    cfg = StationConfig(station_id="ST-1", upstream_pg_host="pg.internal",
                        upstream_pg_database="central", upstream_sync_interval_s=0)
    sync = UpstreamSyncManager(tester.db, cfg, "ST-1", upstream_factory=lambda _u: upstream)

    res = sync.sync_now()
    assert res["success"] is True and res["runs_pushed"] == 2
    kinds = {upstream.db.get_run(upstream.ledger[("ST-1", "run", i)]).run_kind for i in (cal_id, prod_id)}
    assert kinds == {"calibration", "production"}

    assert sync.sync_now()["runs_pushed"] == 0  # idempotent


def test_postgres_backend_declares_run_kind_column():
    assert "run_kind" in PostgreSQLDatabase.RUNS_COLS.replace(" ", "").split(",")
    assert "run_kind TEXT" in PostgreSQLDatabase.RUNS_COLS_DEF
    assert "run_kind" in PostgreSQLDatabase.RUNS_REPORT_COLS
    assert "run_kind" in PostgreSQLDatabase.RUN_TRACE_COLS
