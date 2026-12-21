"""Station health: counters and gauges, snapshot, instrument errors, unclean shutdown, downtime reasons."""
import copy
import json
import os
import threading
from datetime import datetime

import pytest

from tester.DutConfig import validate_dut_config
from tester.Maintenance import build_log
from tester.StationHealth import (DEFAULT_DOWNTIME_REASONS, InstrumentError, StationHealth, TRIGGER_SETUP,
                                  TRIGGER_UNCLEAN, parse_downtime_reasons)
from tester.TestResult import TestResult
from tests.conftest import DUTS_STANDARD

E = TestResult.TestEval


def _duts(reasons=None, extra_cases=()):
    d = copy.deepcopy(DUTS_STANDARD)
    if reasons is not None:
        d["downtime_reasons"] = reasons
    suite = d["duts"][0]["testsuites"][0]
    suite["testcases"] = list(suite["testcases"]) + list(extra_cases)
    return d


def _run(t, program="Test Program", serial="SN-1"):
    t.select_program(program)
    t.serial_number = serial
    t.run()
    t.wait_for_test_end()
    return t.test_run


def _restart(t):
    """A new tester on the same files and database (what a station restart looks like)."""
    return type(t)(t.config)


# ── model ───────────────────────────────────────────────────────────────────

def test_parse_downtime_reasons():
    assert parse_downtime_reasons({}) is None                     # off
    assert parse_downtime_reasons({"downtime_reasons": None}) is None
    assert parse_downtime_reasons({"downtime_reasons": []}) == list(DEFAULT_DOWNTIME_REASONS)
    assert parse_downtime_reasons({"downtime_reasons": [" Power ", "Other"]}) == ["Power", "Other"]
    with pytest.raises(ValueError, match="duplicate"):
        parse_downtime_reasons({"downtime_reasons": ["A", "a"]})
    with pytest.raises(ValueError, match="needs a name"):
        parse_downtime_reasons({"downtime_reasons": [""]})
    errs = validate_dut_config(_duts(reasons=["A", "A"]))
    assert any(e["path"] == ["downtime_reasons"] for e in errs)
    assert validate_dut_config(_duts(reasons=["A"])) == []


# ── snapshot, gauges, counters ──────────────────────────────────────────────

def test_snapshot_shape_and_gauges(headless_tester):
    snap = headless_tester.health_snapshot()
    json.dumps(snap)                                   # heartbeat-ready
    assert snap["station_id"] == headless_tester.station_id
    assert snap["disk"]["free_bytes"] > 0 and 0 <= snap["disk"]["free_pct"] <= 100
    assert snap["database"]["backend"] == "sqlite" and snap["database"]["size_bytes"] > 0
    assert snap["database"]["schema"]["state"] == "current"
    assert snap["exceptions"]["today"] == 0 and len(snap["exceptions"]["days"]) == 7
    assert snap["instruments"] == [] and snap["downtime"] == {"enabled": False, "open": None}
    assert "The database has never been backed up from this station" in snap["warnings"]
    rows = headless_tester.db.db.list_health_daily(headless_tester.station_id)
    assert {r["metric"] for r in rows} >= {"disk_free_bytes", "db_size_bytes"}


def test_instrument_errors_are_counted_per_instrument_per_day(make_tester):
    t = make_tester(_duts(extra_cases=[{"name": "Talk to DMM", "test": "InstrumentFailTest",
                                        "module": "fixtures.fast_tests", "tolerance": {}}]))
    run = _run(t)
    assert next(r for r in run.test_results if r.name == "Talk to DMM").result == E.ERROR
    StationHealth().instrument_error("psu", "no answer")
    StationHealth().instrument_error("psu", "no answer again")
    snap = t.health_snapshot()
    by = {i["instrument"]: i for i in snap["instruments"]}
    assert by["dmm"]["today"] == 1 and by["psu"]["today"] == 2 and by["psu"]["total"] == 2
    assert by["psu"]["last_error"] == "no answer again" and by["psu"]["last_error_at"]
    assert any("Instrument communication errors today: dmm, psu" in w for w in snap["warnings"])


def test_counters_survive_a_restart(make_tester):
    t = make_tester(_duts())
    t.record_instrument_error("dmm", "timeout")
    t2 = _restart(t)
    by = {i["instrument"]: i for i in t2.health_snapshot()["instruments"]}
    assert by["dmm"]["today"] == 1 and by["dmm"]["last_error"] == ""    # message is in-memory only


@pytest.mark.filterwarnings("ignore::pytest.PytestUnhandledThreadExceptionWarning")
def test_unhandled_exceptions_are_counted(headless_tester):
    headless_tester.record_exception("run", "boom")
    th = threading.Thread(target=lambda: (_ for _ in ()).throw(RuntimeError("thread boom")))
    th.start()
    th.join()
    snap = headless_tester.health_snapshot()
    assert snap["exceptions"]["today"] == 2
    assert snap["exceptions"]["by_source"] == {"run": 1, "thread": 1}
    assert "2 unhandled exception(s) today" in snap["warnings"]


def test_manual_control_failure_counts_as_instrument_error(headless_tester):
    from tester.ManualControl import _count_instrument_error
    _count_instrument_error("scope", OSError("port closed"))
    _count_instrument_error("scope", InstrumentError("scope-ch2", "no trigger"))
    names = {i["instrument"] for i in headless_tester.health_snapshot()["instruments"]}
    assert names == {"scope", "scope-ch2"}


def test_backup_is_recorded(headless_tester):
    resp = headless_tester.interface.app.test_client().get("/api/admin/db-backup")
    assert resp.status_code == 200 and len(resp.data) > 0
    snap = headless_tester.health_snapshot()
    assert snap["backup"]["last_at"]
    assert not any("never been backed up" in w for w in snap["warnings"])
    log = build_log(headless_tester.db, headless_tester.station_id)
    assert any(e["type"] == "db_backup" for e in log)


def test_rest_health_is_admin_only(make_tester):
    t = make_tester(_duts(), require_login=True)
    client = t.interface.app.test_client()
    assert client.get("/api/health").status_code == 403
    t.current_operator = {"username": "admin", "role": "admin", "id": 1}
    resp = client.get("/api/health")
    assert resp.status_code == 200 and "disk" in json.loads(resp.data)


# ── unclean shutdown and downtime reasons ───────────────────────────────────

def test_unclean_shutdown_is_detected_and_asks_for_a_reason(make_tester):
    t = make_tester(_duts(reasons=["Power loss", "Other"]))
    marker = t._health_marker_path()
    assert os.path.isfile(marker)                       # running marker written
    assert t.downtime_prompt is None
    t2 = _restart(t)                                    # first tester never shut down cleanly
    assert t2.health_snapshot()["unclean_shutdown"]["detected"] is True
    p = t2.downtime_prompt
    assert p["trigger"] == TRIGGER_UNCLEAN and p["reasons"] == ["Power loss", "Other"] and p["since"]
    assert t2.state["tester"]["downtime_prompt"]["trigger"] == TRIGGER_UNCLEAN

    with pytest.raises(ValueError, match="unknown downtime reason"):
        t2.answer_downtime("Aliens")
    rec = t2.answer_downtime("Power loss", note="UPS battery dead")
    assert t2.downtime_prompt is None and rec["event_type"] == "downtime_reason"
    entry = next(e for e in build_log(t2.db, t2.station_id) if e["type"] == "downtime")
    assert entry["category"] == "Power loss" and "UPS battery dead" in entry["text"] and " down)" in entry["text"]
    with pytest.raises(ValueError, match="no downtime question"):
        t2.answer_downtime("Other")


def test_clean_shutdown_does_not_ask(make_tester):
    t = make_tester(_duts(reasons=[]))
    t._mark_clean_shutdown()
    t2 = _restart(t)
    assert t2.downtime_prompt is None and t2.health_snapshot()["unclean_shutdown"] is None


def test_without_downtime_reasons_nothing_is_asked(make_tester):
    t = make_tester(_duts())
    t2 = _restart(t)
    assert t2.health_snapshot()["unclean_shutdown"]["detected"] is True   # still shown on the Health panel
    assert t2.downtime_prompt is None


def test_leaving_setup_mode_asks_for_a_reason(make_tester):
    t = make_tester(_duts(reasons=[]))
    t._mark_clean_shutdown()
    t.downtime_prompt = None
    t._enter_setup(t.SETUP_INIT_FAILED, "PSU not found")
    assert t.downtime_prompt is None                     # asked when the station is back, not before
    t._clear_setup()
    p = t.downtime_prompt
    assert p["trigger"] == TRIGGER_SETUP and p["detail"] == "PSU not found"
    assert p["reasons"] == list(DEFAULT_DOWNTIME_REASONS)


def test_downtime_rest_dismiss(make_tester):
    t = make_tester(_duts(reasons=["Other"]))
    client = t.interface.app.test_client()
    assert client.post("/api/health/downtime", json={"reason": "Other"}).status_code == 400  # nothing open
    t._open_downtime(TRIGGER_UNCLEAN, since=datetime.now().astimezone().isoformat())
    resp = client.post("/api/health/downtime", json={"dismiss": True})
    assert resp.status_code == 200 and t.downtime_prompt is None
    entry = next(e for e in build_log(t.db, t.station_id) if e["type"] == "downtime")
    assert entry["category"] == "No reason given" and entry["result"] == "failed"


def test_reload_picks_up_downtime_reasons(make_tester):
    t = make_tester(_duts())
    assert t.downtime_reasons is None
    with open(t.config.duts_file, "w") as f:
        json.dump(_duts(reasons=["Power loss"]), f)
    t._rebuild_duts()
    assert t.downtime_reasons == ["Power loss"]


def test_health_failures_never_break_a_run(headless_tester, monkeypatch):
    def broken(*a, **k):
        raise RuntimeError("db down")
    monkeypatch.setattr(headless_tester.db.db, "health_add", broken)
    monkeypatch.setattr(headless_tester.db.db, "health_set", broken)
    headless_tester.record_instrument_error("dmm", "x")
    run = _run(headless_tester)
    assert run.run_id is not None


@pytest.mark.skipif(not os.environ.get("TESTER_TEST_PG_URL"), reason="set TESTER_TEST_PG_URL to run PostgreSQL tests")
def test_postgres_health_rollups():
    psycopg2 = pytest.importorskip("psycopg2")
    url = os.environ["TESTER_TEST_PG_URL"]
    con = psycopg2.connect(url)
    con.autocommit = True
    with con.cursor() as cur:
        cur.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public")
    con.close()
    from tester.database.postgres_db import PostgreSQLDatabase
    db = PostgreSQLDatabase(url)
    try:
        db.health_add("ST", "2026-12-21", "instrument_errors", "dmm", 1)
        db.health_add("ST", "2026-12-21", "instrument_errors", "dmm", 2)
        db.health_set("ST", "2026-12-21", "disk_free_bytes", "", 10)
        db.health_set("ST", "2026-12-21", "disk_free_bytes", "", 7)
        rows = {(r["metric"], r["item"]): r["value"] for r in db.list_health_daily("ST", "2026-12-01")}
        assert rows == {("instrument_errors", "dmm"): 3, ("disk_free_bytes", ""): 7}
        assert db.list_health_daily("OTHER") == []
        assert db.database_size_bytes() > 0
        assert db.schema_status()["database"] == 2
    finally:
        db.close()


def test_requested_exit_marks_a_clean_shutdown_before_closing_hardware(headless_tester, monkeypatch):
    marker = headless_tester._health_marker_path()
    seen = {}
    monkeypatch.setattr(type(headless_tester), "_close",
                        lambda self, assets: seen.setdefault("marker_at_close", os.path.isfile(marker)), raising=False)
    headless_tester.assets = {}
    monkeypatch.setattr(os, "_exit", lambda code: seen.setdefault("exit", code))
    headless_tester._perform_process_exit()
    assert seen == {"marker_at_close": False, "exit": 0}
