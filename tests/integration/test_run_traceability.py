"""Station identity, environment, run metadata and stop reasons recorded with each run."""
import copy
import platform
import socket
import threading

from tester.TestReport import TestReport
from tester.TestResult import TestResult
from tester.TestUtil import RunMetadata

from conftest import DUTS_SLOW, DUTS_STANDARD

E = TestResult.TestEval


def _run_and_fetch(tester):
    tester.run()
    tester.wait_for_test_end()
    return tester.db.get_run(tester.db.get_latest_run_id())


def _duts_with_test(test_name, abortonfailure=False):
    duts = copy.deepcopy(DUTS_STANDARD)
    suite = duts["duts"][0]["testsuites"][0]
    suite["testcases"] = [
        {"name": "Probe", "module": "fixtures.fast_tests", "test": test_name,
         "tolerance": {}, "abortonfailure": abortonfailure},
        {"name": "After", "module": "fixtures.fast_tests", "test": "FastPassTest", "tolerance": {}},
    ]
    return duts


def test_station_id_defaults_to_hostname_and_environment_is_recorded(make_tester):
    run = _run_and_fetch(make_tester())

    assert run.station_id == socket.gethostname()
    assert run.hostname == socket.gethostname()
    assert run.python_version == platform.python_version()
    assert run.os == platform.platform()
    assert run.abort_reason == '' and run.aborted_by == ''


def test_configured_station_id_is_recorded_and_queryable(make_tester):
    t = make_tester()
    t.station_config = t.station_config.model_copy(update={"station_id": "  LAB-07 "})
    run = _run_and_fetch(t)

    assert run.station_id == "LAB-07"
    assert t.db.get_available_stations() == ["LAB-07"]
    response = t.interface.app.test_client().get(
        "/query_test_results", query_string={"test_names": "Pass Test", "stations": "LAB-07"})
    assert [r["Station"] for r in response.get_json(force=True)] == ["LAB-07"]


def test_station_metadata_applies_to_every_run_and_run_metadata_to_one(make_tester):
    t = make_tester(_duts_with_test("MetadataWriteTest"))
    RunMetadata().set("dmm", "SN-DMM-1")  # outside a run → station-level

    first = _run_and_fetch(t)
    assert first.metadata == {"dmm": "SN-DMM-1", "fixture_id": "FX-7"}

    t._test_execute_state_handler({'test_id': 'Suite1_Probe', 'execute': False, 'type': 'testcase'})
    second = _run_and_fetch(t)
    assert second.metadata == {"dmm": "SN-DMM-1"}


def test_reinit_clears_station_metadata(make_tester):
    t = make_tester()
    RunMetadata().set("dmm", "old")
    t._init_assets()
    assert _run_and_fetch(t).metadata == {}


def test_operator_stop_records_reason_and_operator(make_tester):
    t = make_tester(DUTS_SLOW)
    timer = threading.Timer(0.15, t._stop_run_handler)
    timer.start()
    try:
        run = _run_and_fetch(t)
    finally:
        timer.cancel()

    op = t.current_operator
    assert run.abort_reason == "Stopped by operator"
    assert run.aborted_by == (op.get("display_name") or op.get("username"))


def test_test_initiated_abort_records_test_and_message(make_tester):
    run = _run_and_fetch(make_tester(_duts_with_test("SelfAbortTest")))

    assert run.result == E.ABORTED
    assert run.abort_reason == "Aborted by test 'Probe': fixture lid open"
    assert run.aborted_by == ''


def test_abortonfailure_records_stop_reason(make_tester):
    run = _run_and_fetch(make_tester(_duts_with_test("FastFailTest", abortonfailure=True)))

    assert run.abort_reason == "Stopped after 'Probe' failed (abortonfailure)"


def test_next_run_does_not_inherit_previous_stop_reason(make_tester):
    t = make_tester(_duts_with_test("SelfAbortTest"))
    _run_and_fetch(t)
    t._test_execute_state_handler({'test_id': 'Suite1_Probe', 'execute': False, 'type': 'testcase'})
    assert _run_and_fetch(t).abort_reason == ''


def test_reports_show_station_metadata_and_stop_reason(make_tester):
    t = make_tester(_duts_with_test("SelfAbortTest"))
    t.station_config = t.station_config.model_copy(update={"station_id": "LAB-<9>"})
    RunMetadata().set("dmm", "<SN & 1>")
    run = _run_and_fetch(t)

    report = TestReport(run).generate()
    assert "Test Station" in report and "LAB-&lt;9&gt;" in report
    assert "Run Metadata" in report and "&lt;SN &amp; 1&gt;" in report
    assert "Aborted by test &#x27;Probe&#x27;: fixture lid open" in report
    assert TestReport(run).generate_pdf().startswith(b"%PDF-")
