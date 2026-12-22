"""Calibration / self-test validity, requirements, enforcement, override and results API."""
import copy
import json
from datetime import datetime, timedelta

import pytest

from tester.Calibration import (CalibrationDef, CalibrationRequiredError, evaluate, parse_calibrations,
                                required_calibrations)
from tester.DutConfig import validate_dut_config
from tester.TestUtil import Calibrations

MOD = "fixtures.fast_tests"


def _duts(**overrides):
    d = {
        "calibrations": [
            {"id": "dmm", "name": "DMM calibration", "kind": "calibration", "dut": "Board",
             "program": "DMM Cal", "valid_days": 90, "lead_days": 7},
            {"id": "selftest", "name": "Daily self-test", "kind": "self_test", "dut": "Board",
             "program": "Self-test", "valid_days": 1},
        ],
        "duts": [{
            "name": "Board", "module": MOD,
            "programs": [
                {"name": "Production", "requires": ["selftest"], "testsuites": ["Main"]},
                {"name": "DMM Cal", "kind": "calibration", "testsuites": ["Cal"]},
                {"name": "Self-test", "kind": "self_test", "testsuites": ["Self"]},
                {"name": "Bad Cal", "kind": "calibration", "testsuites": ["Failing"]},
            ],
            "testsuites": [
                {"name": "Main", "module": MOD, "requires": [], "testcases": [
                    {"name": "Uses DMM", "test": "CalibrationReaderTest", "requires": ["dmm"],
                     "tolerance": {"min": 0, "max": 10}},
                    {"name": "Plain", "test": "FastPassTest", "tolerance": {}},
                ]},
                {"name": "Cal", "module": MOD, "testcases": [
                    {"name": "Gain", "test": "CalGainMeasure", "attr": {"gain": 1.5},
                     "tolerance": {"min": 0, "max": 10}, "unit": "V/V"},
                ]},
                {"name": "Self", "module": MOD, "testcases": [
                    {"name": "Loopback", "test": "FastPassTest", "tolerance": {}}]},
                {"name": "Failing", "module": MOD, "testcases": [
                    {"name": "Gain", "test": "FastFailTest", "tolerance": {}}]},
            ],
        }],
    }
    d.update(overrides)
    return d


@pytest.fixture
def tester(make_tester):
    t = make_tester(_duts())
    t._calibration_clock = datetime.now
    return t


def _run(t, program, serial="SN-1"):
    t.select_program(program)
    t.serial_number = serial
    t.run()
    t.wait_for_test_end()
    return t.test_run


def _history(t, event_type):
    return [h for h in t.db.list_config_history(limit=500) if h["event_type"] == event_type]


# ── pure model ────────────────────────────────────────────────────────────────

def test_parse_calibrations_and_errors():
    defs = parse_calibrations(_duts())
    assert [c.id for c in defs] == ["dmm", "selftest"]
    assert defs[0].valid_days == 90 and defs[0].lead_days == 7 and defs[1].kind == "self_test"
    with pytest.raises(ValueError, match="valid_days and/or valid_runs"):
        CalibrationDef.from_dict({"id": "x", "dut": "D", "program": "P"})
    with pytest.raises(ValueError, match="invalid kind"):
        CalibrationDef.from_dict({"id": "x", "dut": "D", "program": "P", "valid_days": 1, "kind": "production"})
    with pytest.raises(ValueError, match="duplicate"):
        parse_calibrations({"calibrations": [{"id": "x", "dut": "D", "program": "P", "valid_days": 1}] * 2})
    assert parse_calibrations({}) == []


def _r(run_id, end, result="PASS"):
    return {"run_id": run_id, "start_date": end, "end_date": end, "result": result}


def test_evaluate_state_transitions_with_clock():
    c = CalibrationDef(id="c", name="C", kind="calibration", dut="D", program="P", valid_days=90, lead_days=7)
    passed = datetime(2027, 1, 1, 12, 0, 0)
    runs = [_r(5, str(passed) + ".000000")]
    none = lambda since: 0
    assert evaluate(c, [], none, passed).state == "unknown"
    assert evaluate(c, runs, none, passed + timedelta(days=10)).state == "ok"
    assert evaluate(c, runs, none, passed + timedelta(days=83, hours=1)).state == "due_soon"
    st = evaluate(c, runs, none, passed + timedelta(days=90))
    assert st.state == "expired" and not st.valid and "expired on 2027-04-01" in st.reason
    # a failing run after the pass invalidates it, a later pass renews it
    failed = [_r(6, str(passed + timedelta(days=1)) + ".000000", "FAIL")] + runs
    assert evaluate(c, failed, none, passed + timedelta(days=2)).state == "failed"
    renewed = [_r(7, str(passed + timedelta(days=3)) + ".000000")] + failed
    st = evaluate(c, renewed, none, passed + timedelta(days=4))
    assert st.state == "ok" and st.last_pass_run_id == 7
    # aborted / incomplete runs are ignored
    aborted = [_r(8, str(passed + timedelta(days=5)) + ".000000", "ABORTED")] + renewed
    assert evaluate(c, aborted, none, passed + timedelta(days=6)).state == "ok"


def test_evaluate_usage_counting():
    c = CalibrationDef(id="c", name="C", kind="calibration", dut="D", program="P", valid_runs=100, lead_runs=10)
    runs = [_r(1, "2027-01-01 00:00:00.000000")]
    now = datetime(2027, 1, 2)
    assert evaluate(c, runs, lambda s: 50, now).runs_remaining == 50
    assert evaluate(c, runs, lambda s: 50, now).state == "ok"
    assert evaluate(c, runs, lambda s: 92, now).state == "due_soon"
    assert evaluate(c, runs, lambda s: 100, now).state == "expired"


def test_requirements_bubble_up_from_selected_tests(tester):
    tester.select_program("Production")
    assert required_calibrations(tester.active_program) == ["selftest", "dmm"]
    uses = next(tc for tc in tester.active_program.testsuites[0].testcases if tc.config.name == "Uses DMM")
    uses.config.skip = True
    assert required_calibrations(tester.active_program) == ["selftest"]


# ── tester integration ───────────────────────────────────────────────────────

def test_production_refused_until_calibrations_pass(tester):
    snap = tester.calibration_snapshot()
    assert {c["id"]: c["state"] for c in snap["calibrations"]} == {"dmm": "unknown", "selftest": "unknown"}
    tester.select_program("Production")
    assert [b["id"] for b in tester.state["tester"]["calibration"]["blocking"]] == ["selftest", "dmm"]
    with pytest.raises(CalibrationRequiredError, match="never passed"):
        tester.run()

    # maintenance programs are never blocked by the calibration they renew
    _run(tester, "Self-test", serial="")
    _run(tester, "DMM Cal", serial="")
    assert {k: v.state for k, v in tester.calibration_status.items()} == {"dmm": "ok", "selftest": "ok"}

    run = _run(tester, "Production")
    assert run.run_id is not None
    stored = tester.db.get_run(run.run_id)
    cal = stored.calibrations
    assert cal["invalid"] is False and cal["required"] == ["selftest", "dmm"]
    items = {i["id"]: i for i in cal["items"]}
    assert items["dmm"]["state"] == "ok" and items["dmm"]["required"] is True
    assert items["dmm"]["last_pass_run_id"] == tester.calibration_status["dmm"].last_pass_run_id
    assert 89 < items["dmm"]["days_remaining"] <= 90
    assert stored.result.name == "PASS"


def test_results_api_reads_last_passing_calibration(tester):
    _run(tester, "Self-test", serial="")
    cal = _run(tester, "DMM Cal", serial="")
    res = Calibrations().get("dmm")
    assert res.run_id == cal.run_id and res.value("Gain") == 1.5
    assert res.values() == {"Cal/Gain": 1.5}
    assert Calibrations().status("dmm").state == "ok"
    with pytest.raises(KeyError):
        res.value("Nope")
    assert res.value("Nope", default=None) is None

    # a production test reads the value through the API during the run
    run = _run(tester, "Production")
    uses = next(r for r in tester.db.get_run(run.run_id).test_results if r.name == "Uses DMM")
    assert uses.value == 1.5


def test_failed_calibration_blocks_and_skipping_dependent_test_unblocks(make_tester):
    d = _duts()
    d["calibrations"][0]["program"] = "Bad Cal"
    t = make_tester(d)
    _run(t, "Self-test", serial="")
    _run(t, "Bad Cal", serial="")
    assert t.calibration_status["dmm"].state == "failed"

    t.select_program("Production")
    with pytest.raises(CalibrationRequiredError, match="failed"):
        t.run()
    for tc in t.active_program.testsuites[0].testcases:
        if tc.config.name == "Uses DMM":
            tc.config.skip = True
    t.serial_number = "SN-2"
    t.run()
    t.wait_for_test_end()
    assert t.test_run.run_id is not None


def test_time_based_expiry_and_due_soon(tester):
    _run(tester, "Self-test", serial="")
    _run(tester, "DMM Cal", serial="")
    base = datetime.now()
    tester._calibration_clock = lambda: base + timedelta(days=85)
    tester.refresh_calibrations()
    assert tester.calibration_status["dmm"].state == "due_soon"
    assert tester.calibration_status["selftest"].state == "expired"   # valid 1 day

    tester._calibration_clock = lambda: base + timedelta(days=91)
    tester.refresh_calibrations()
    assert tester.calibration_status["dmm"].state == "expired"
    tester.select_program("Production")
    with pytest.raises(CalibrationRequiredError, match="expired"):
        tester.run()

    # renewing both makes production runnable again
    tester._calibration_clock = datetime.now
    _run(tester, "Self-test", serial="")
    _run(tester, "DMM Cal", serial="")
    assert _run(tester, "Production").run_id is not None


def test_state_changes_go_to_config_history(tester):
    _run(tester, "Self-test", serial="")
    _run(tester, "DMM Cal", serial="")
    hist = _history(tester, "calibration_state")
    summaries = [h["summary"] for h in hist]
    assert "DMM calibration: Never done" in summaries
    assert "DMM calibration: Never done \u2192 Valid" in summaries
    assert "Daily self-test: Never done \u2192 Valid" in summaries
    n = len(hist)
    tester.refresh_calibrations()          # no change, nothing new recorded
    assert len(_history(tester, "calibration_state")) == n
    _run(tester, "DMM Cal", serial="")     # renewal is recorded
    assert any("renewed by run" in h["summary"] for h in _history(tester, "calibration_state"))


def test_admin_override_allows_one_run_and_is_recorded(tester):
    tester.select_program("Production")
    tester._test_execute_state_handler({"test_id": "Main_Uses DMM", "execute": False,
                                        "type": "testcase", "suite": "Main"})
    tester._calibration_override_handler({"reason": ""})          # reason required
    assert tester._calibration_override is None
    tester._calibration_override_handler({"reason": "Cal lab closed, approved by QA"})
    assert tester.state["tester"]["calibration"]["override"]["reason"] == "Cal lab closed, approved by QA"
    assert _history(tester, "calibration_override")

    run = _run(tester, "Production")
    stored = tester.db.get_run(run.run_id)
    cal = stored.calibrations
    assert cal["invalid"] is True and "Cal lab closed" in cal["override"]["reason"]
    assert {b["id"] for b in cal["override"]["blockers"]} == {"selftest"}
    # all tests passed, but a run made with invalid calibration can never PASS
    assert all(r.result.name == "PASS" for r in stored.test_results if r.role == "testcase" and r.name == "Plain")
    assert stored.result.name == "INVALID"
    assert _history(tester, "calibration_override_used")

    tester.serial_number = "SN-3"
    with pytest.raises(CalibrationRequiredError):              # only once
        tester.run()


def test_override_requires_admin(make_tester):
    t = make_tester(_duts(), require_login=True)
    t.select_program("Production")
    t._calibration_override_handler({"reason": "x"})
    assert t._calibration_override is None


def test_rest_endpoints_and_run_refusal(tester):
    client = tester.interface.app.test_client()
    resp = client.post("/req/", json={"cmd": "run", "dut": "Board", "program": "Production", "attr": {}, "serial_number": "SN-1"})
    assert resp.status_code == 403 and b"Run blocked: " in resp.data

    _run(tester, "DMM Cal", serial="")
    data = json.loads(client.get("/api/calibrations").data)
    assert {c["id"]: c["state"] for c in data["calibrations"]}["dmm"] == "ok"
    res = json.loads(client.get("/api/calibrations/dmm/results").data)
    assert res["results"][0]["name"] == "Gain" and res["results"][0]["value"] == 1.5
    assert client.get("/api/calibrations/nope/results").status_code == 404


def test_no_calibrations_behaves_as_before(headless_tester):
    assert headless_tester.calibrations == []
    assert headless_tester.calibration_snapshot()["blocking"] == []
    headless_tester.serial_number = "SN"
    headless_tester.run()
    headless_tester.wait_for_test_end()
    assert headless_tester.db.get_run(headless_tester.test_run.run_id).calibrations == {}


def test_reload_picks_up_new_calibration_rules(tester):
    _run(tester, "DMM Cal", serial="")
    d = _duts()
    d["calibrations"][0]["valid_days"] = 0
    with open(tester.config.duts_file, "w") as f:
        json.dump(d, f)
    tester._rebuild_duts()
    assert tester.calibration_status["dmm"].state == "expired"


# ── validation ────────────────────────────────────────────────────────────────

def test_dut_config_validation():
    assert validate_dut_config(_duts()) == []
    bad = _duts()
    bad["calibrations"][0]["program"] = "Missing"
    bad["calibrations"][1]["kind"] = "calibration"          # program is self_test
    bad["duts"][0]["programs"][0]["requires"] = ["nope"]
    msgs = [e["message"] for e in validate_dut_config(bad)]
    assert any("program 'Missing' not found" in m for m in msgs)
    assert any("is a calibration but program 'Self-test' has kind 'self_test'" in m for m in msgs)
    assert any("requires unknown calibration 'nope'" in m for m in msgs)

    bad2 = _duts()
    bad2["calibrations"].append(copy.deepcopy(bad2["calibrations"][0]))
    assert any("Duplicate calibration id" in e["message"] for e in validate_dut_config(bad2))


def test_unticking_dependent_test_in_ui_clears_the_block(tester):
    _run(tester, "Self-test", serial="")
    tester.select_program("Production")
    assert [b["id"] for b in tester.state["tester"]["calibration"]["blocking"]] == ["dmm"]
    tester._test_execute_state_handler({"test_id": "Main_Uses DMM", "execute": False,
                                        "type": "testcase", "suite": "Main"})
    assert tester.state["tester"]["calibration"]["blocking"] == []


def test_report_shows_calibration_state_and_invalid(tester):
    from tester.TestReport import TestReport
    _run(tester, "Self-test", serial="")
    cal = _run(tester, "DMM Cal", serial="")
    run = tester.db.get_run(_run(tester, "Production").run_id)
    html = TestReport(run, config=tester.config).generate()
    assert "Calibration and Self-test" in html and "All required calibrations were valid" in html
    assert f'href="/show_report/{cal.run_id}"' in html
    assert TestReport(run, config=tester.config).generate_pdf().startswith(b"%PDF")

    tester._calibration_clock = lambda: datetime.now() + timedelta(days=95)
    tester.refresh_calibrations()
    tester.select_program("Production")
    tester._calibration_override_handler({"reason": "QA waiver 17"})
    bad = tester.db.get_run(_run(tester, "Production", serial="SN-9").run_id)
    html = TestReport(bad, config=tester.config).generate()
    assert "INVALID: run started by override although not valid:" in html and "QA waiver 17" in html
    assert TestReport(bad, config=tester.config).generate_pdf().startswith(b"%PDF")


def test_report_calibration_table_rows_with_operator_and_lock(tester):
    from tester.TestReport import TestReport
    tester.current_operator = {"username": "tech1", "role": "admin"}
    _run(tester, "Self-test", serial="")
    cal = _run(tester, "DMM Cal", serial="")
    run = tester.db.get_run(_run(tester, "Production").run_id)
    run.lock_status = "locked"
    run.lock_details = {"locked_by": "qa", "locked_at": "2026-12-20T09:49:26", "manifest_hash": "25b61bc1"}
    rows = {r["item"]: r for r in TestReport(run, config=tester.config)._qualification_rows()}

    dmm = rows["DMM calibration"]
    assert (dmm["result"], dmm["run_id"], dmm["operator"]) == ("PASS", cal.run_id, "tech1")
    assert dmm["date"] and dmm["remaining"] != "-"
    lock = rows["Station lock"]
    assert (lock["result"], lock["run_id"], lock["operator"], lock["remaining"]) == ("PASS", None, "qa", "-")
    assert lock["date"] == "2026-12-20 09:49" and "manifest 25b61bc1" in lock["detail"]

    html = TestReport(run, config=tester.config).generate()
    assert "<th>Operator</th>" in html and "tech1" in html and "STATION SEAL VERIFIED" not in html
