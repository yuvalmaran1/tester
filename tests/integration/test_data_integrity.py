"""Sequences that lose or misplace data when each step works on its own.

Clear Database then sync, power loss during a run, runs with only info-only tests, and a sync cut
off half way. Each test follows the data to where it is finally read.
"""
import copy
import dataclasses
import sqlite3
import time

import pytest

from tester.StationConfig import StationConfig
from tester.TestReport import TestReport as Report
from tester.TestResult import TestResult
from tester.UpstreamSync import UpstreamSyncManager
from tests.conftest import DUTS_STANDARD
from tests.integration.test_fleet_readiness import PG_URL, _LedgerlessAdapter, _run, pg  # noqa: F401

E = TestResult.TestEval


@pytest.fixture
def upstream(tmp_path):
    up = _LedgerlessAdapter(tmp_path / "up.db")
    up.push_history_entry = lambda station_id, entry: None
    up.push_station_lock = lambda rec: None
    up.close = lambda: None
    up.serials = lambda: [r[0] for r in sqlite3.connect(up._db.db_file).execute(
        "SELECT serial_number FROM runs ORDER BY run_id")]
    return up


def _sync(tester, up):
    cfg = StationConfig(station_id="ST-1", upstream_pg_host="pg.internal", upstream_pg_database="central",
                        upstream_sync_interval_s=0)
    return UpstreamSyncManager(tester.db, cfg, "ST-1", upstream_factory=lambda _u: up)


def _reuse_run_ids(tester):
    """What Clear Database did before run ids were kept."""
    tester.db.clear_runs()
    with sqlite3.connect(tester.config.db_config) as con:
        con.execute("DELETE FROM sqlite_sequence WHERE name IN ('runs', 'results')")


# ── Clear Database, then sync ────────────────────────────────────────────────

def test_runs_after_clear_database_reach_upstream(headless_tester, upstream):
    t, sync = headless_tester, _sync(headless_tester, upstream)
    last = [_run(t, serial=f"A{i}") for i in range(3)][-1].run_id
    assert sync.sync_now()["runs_pushed"] == 3
    t._clear_database_handler({"confirm": "DELETE"})
    assert _run(t, serial="B0").run_id == last + 1
    _run(t, serial="B1")
    assert sync.status()["pending_runs"] == 2
    assert sync.sync_now()["runs_pushed"] == 2
    assert upstream.serials() == ["A0", "A1", "A2", "B0", "B1"]


@pytest.mark.parametrize("new_runs", [2, 5])
def test_runs_lost_by_an_earlier_version_are_recovered(headless_tester, upstream, new_runs):
    t = headless_tester
    for i in range(3):
        _run(t, serial=f"A{i}")
    _sync(t, upstream).sync_now()
    _reuse_run_ids(t)
    for i in range(new_runs):
        _run(t, serial=f"B{i}")
    if new_runs > 3:        # ids passed the old cursor, so the old version synced only these
        t.db.db.set_sync_cursor("run", new_runs)
    sync = _sync(t, upstream)
    assert sync.sync_now()["runs_pushed"] == new_runs
    assert sorted(upstream.serials()) == ["A0", "A1", "A2"] + [f"B{i}" for i in range(new_runs)]
    assert sync.sync_now()["runs_pushed"] == 0


def test_recheck_does_not_resend_known_or_deleted_runs(headless_tester, upstream):
    t = headless_tester
    for i in range(3):
        _run(t, serial=f"A{i}")
    _sync(t, upstream).sync_now()
    with sqlite3.connect(upstream._db.db_file) as con:
        con.execute("DELETE FROM runs WHERE serial_number = 'A1'")
    assert _sync(t, upstream).sync_now()["runs_pushed"] == 0
    # a new, empty upstream is not filled with history the station had already sent elsewhere
    upstream.ledger.clear()
    assert _sync(t, upstream).sync_now()["runs_pushed"] == 0


def test_sync_cut_off_between_results_is_completed(headless_tester, upstream, monkeypatch):
    t = headless_tester
    total = len(t.db.get_run(_run(t).run_id).test_results)
    real, calls = upstream._db.append_result, []

    def failing(res, run_id):
        calls.append(res)
        if len(calls) == total:
            raise ConnectionError("network lost")
        real(res, run_id)
    monkeypatch.setattr(upstream._db, "append_result", failing)
    sync = _sync(t, upstream)
    assert sync.sync_now()["success"] is False
    monkeypatch.setattr(upstream._db, "append_result", real)
    assert sync.sync_now()["success"] is True
    assert len(upstream.serials()) == 1 and upstream._db.count_results(1) == total


# ── power loss during a run ──────────────────────────────────────────────────

def _duts_two_tests():
    d = copy.deepcopy(DUTS_STANDARD)
    d["duts"][0]["testsuites"][0]["testcases"] = [
        {"name": "First", "module": "fixtures.fast_tests", "test": "FastPassTest", "tolerance": {}},
        {"name": "Slow", "module": "fixtures.fast_tests", "test": "WaitForReleaseTest", "tolerance": {}}]
    return d


def test_run_cut_off_by_power_loss_is_closed_reported_and_synced(make_tester, upstream, tmp_path):
    from fixtures.fast_tests import WaitForReleaseTest
    WaitForReleaseTest.release.clear()
    t = make_tester(_duts_two_tests())
    t.select_program("Test Program")
    t.serial_number = "SN-CUT"
    t.run()
    after = tmp_path / "after_power_loss.db"
    try:
        assert WaitForReleaseTest.started.wait(5)
        deadline = time.monotonic() + 5
        while t.db.db.count_results(1) < 1 and time.monotonic() < deadline:
            time.sleep(0.02)
        # the live run can be opened while it is still going
        assert t.db.get_run(1).end_date is None
        assert t.interface.app.test_client().get("/show_report/1").data
        with sqlite3.connect(t.config.db_config) as src, sqlite3.connect(str(after)) as dst:
            src.backup(dst)                         # what is on disk when the power goes
    finally:
        WaitForReleaseTest.release.set()
        t.wait_for_test_end()

    t2 = type(t)(dataclasses.replace(t.config, db_config=str(after)))       # power is back
    run = t2.db.get_run(1)
    assert run.result == E.ABORTED and "power loss" in run.abort_reason
    assert run.end_date >= run.start_date and run.ended_at
    assert "First" in [r.name for r in run.test_results]                    # what was measured is kept
    assert "Slow" not in [r.name for r in run.test_results]
    client = t2.interface.app.test_client()
    assert b"SN-CUT" in client.get("/show_report/1").data
    pytest.importorskip("reportlab")
    assert client.get("/generate_report_pdf/1").data.startswith(b"%PDF")
    _sync(t2, upstream).sync_now()
    assert upstream.serials() == ["SN-CUT"]


def test_only_this_stations_unfinished_runs_are_closed(headless_tester):
    t = headless_tester
    mine, other, done = (_run(t).run_id for _ in range(3))
    with sqlite3.connect(t.config.db_config) as con:
        con.execute("UPDATE runs SET end_date = 'None', result = 'UNKNOWN' WHERE run_id IN (?, ?)", (mine, other))
        con.execute("UPDATE runs SET station_id = 'OTHER' WHERE run_id = ?", (other,))
    assert t.db.db.finalize_interrupted_runs(t.station_id) == [mine]
    assert t.db.get_run(mine).result == E.ABORTED
    assert t.db.get_run(other).end_date is None and t.db.get_run(done).result != E.ABORTED
    assert t.db.db.finalize_interrupted_runs(t.station_id) == []


# ── info-only runs ───────────────────────────────────────────────────────────

def test_info_only_run_is_synced(make_tester, upstream):
    d = copy.deepcopy(DUTS_STANDARD)
    d["duts"][0]["testsuites"][0]["testcases"] = [
        {"name": "Info", "module": "fixtures.fast_tests", "test": "FastPassTest", "tolerance": {}, "infoonly": True}]
    for level in (d["duts"][0], d["duts"][0]["testsuites"][0]):
        for step in ("setup", "cleanup"):
            level.pop(step, None)
    t = make_tester(d)
    assert _run(t, serial="SN-INFO").result == E.UNKNOWN
    _sync(t, upstream).sync_now()
    assert upstream.serials() == ["SN-INFO"]


# ── the same on a real PostgreSQL server (opt-in, see test_fleet_readiness) ──

@pytest.mark.skipif(not PG_URL, reason="set TESTER_TEST_PG_URL to run PostgreSQL tests")
def test_postgres_clear_interrupt_and_recover(pg, headless_tester):  # noqa: F811
    t = headless_tester
    run = t.db.get_run(_run(t, serial="A0").run_id)
    first = pg.create_run(run)
    pg.append_result(run.test_results[0], first)
    assert pg.count_results(first) == 1
    pg.clear_runs()
    second = pg.create_run(_in_progress(run))
    assert second == first + 1 and pg.count_results(second) == 0
    assert pg.finalize_interrupted_runs(run.station_id) == [second]
    assert pg.get_run(second).result == E.ABORTED

    from tester.UpstreamSync import _PostgresUpstreamAdapter
    pg.clear_runs()
    cfg = StationConfig(station_id="ST-1", upstream_pg_host="x", upstream_pg_database="y", upstream_sync_interval_s=0)

    def sync():
        return UpstreamSyncManager(t.db, cfg, "ST-1", upstream_factory=lambda _u: _PostgresUpstreamAdapter(PG_URL)).sync_now()
    assert sync()["runs_pushed"] == 1
    _reuse_run_ids(t)
    _run(t, serial="B0")
    assert sync()["runs_pushed"] == 1 and sync()["runs_pushed"] == 0


def _in_progress(run):
    """The same run as it is stored while still in progress."""
    r = copy.copy(run)
    r.end_date, r.result, r.ended_at = None, E.UNKNOWN, ''
    return r
