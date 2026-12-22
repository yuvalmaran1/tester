"""Reference (golden) unit verification: registration, comparison, refusal, reports and validation."""
import importlib

import pytest

from tester.DutConfig import validate_dut_config
from tester.ReferenceUnits import (ReferenceUnit, ReferenceUnitError, ReferenceValue, parse_reference_units)
report_mod = importlib.import_module("tester.TestReport")
from tester.TestResult import TestResult

MOD = "fixtures.fast_tests"
E = TestResult.TestEval


def _duts(gain=1.5, refs=None, **overrides):
    d = {
        "reference_units": [{
            "serial_number": "GOLD-1", "dut": "Board", "name": "Golden board",
            "references": refs if refs is not None else [
                {"suite": "Golden", "test": "Gain", "value": 1.5, "max_diff": 0.05},
                {"test": "Offset", "value": 2.0, "max_diff_pct": 10},
            ],
        }],
        "duts": [{
            "name": "Board", "module": MOD,
            "programs": [
                {"name": "Production", "testsuites": ["Golden"]},
                {"name": "Verify", "kind": "verification", "require_serial_number": True,
                 "testsuites": ["Golden"]},
            ],
            "testsuites": [
                {"name": "Golden", "module": MOD, "testcases": [
                    {"name": "Gain", "test": "CalGainMeasure", "attr": {"gain": gain},
                     "tolerance": {"min": 0, "max": 10}},
                    # no limits of its own: only the reference decides
                    {"name": "Offset", "test": "CalGainMeasure", "attr": {"gain": 2.1}, "infoonly": True,
                     "tolerance": {}},
                    {"name": "Plain", "test": "FastPassTest", "tolerance": {}},
                ]},
            ],
        }],
    }
    d.update(overrides)
    return d


def _run(t, program, serial):
    t.select_program(program)
    t.serial_number = serial
    t.run()
    t.wait_for_test_end()
    return t.test_run


def _result(run, name):
    return next(r for r in run.test_results if r.name == name)


# ── model ───────────────────────────────────────────────────────────────────

def test_parse_reference_units_and_errors():
    units = parse_reference_units(_duts())
    assert [u.serial_number for u in units] == ["GOLD-1"]
    gain, offset = units[0].references
    assert gain.allowed() == pytest.approx(0.05) and gain.allowed_str() == "±0.05"
    assert offset.allowed() == pytest.approx(0.2) and offset.allowed_str() == "±10% (±0.2)"
    assert parse_reference_units({}) == []
    with pytest.raises(ValueError, match="exactly one of"):
        ReferenceValue.from_dict({"test": "T", "value": 1}, "u")
    with pytest.raises(ValueError, match="exactly one of"):
        ReferenceValue.from_dict({"test": "T", "value": 1, "max_diff": 1, "max_diff_pct": 1}, "u")
    with pytest.raises(ValueError, match="'value' is required"):
        ReferenceValue.from_dict({"test": "T", "max_diff": 1}, "u")
    with pytest.raises(ValueError, match="must not be negative"):
        ReferenceValue.from_dict({"test": "T", "value": 1, "max_diff": -1}, "u")
    with pytest.raises(ValueError, match="non-empty list"):
        ReferenceUnit.from_dict({"serial_number": "S", "dut": "D", "references": []})
    with pytest.raises(ValueError, match="declared twice"):
        parse_reference_units({"reference_units": [_duts()["reference_units"][0]] * 2})


def test_suite_specific_reference_wins():
    u = ReferenceUnit.from_dict({"serial_number": "S", "dut": "D", "references": [
        {"test": "T", "value": 1, "max_diff": 1},
        {"suite": "B", "test": "T", "value": 5, "max_diff": 1},
    ]})
    assert u.reference_for("A", "T").value == 1
    assert u.reference_for("B", "T").value == 5
    assert u.reference_for("A", "Other") is None


# ── runs ────────────────────────────────────────────────────────────────────

def test_verification_within_reference_passes(make_tester):
    t = make_tester(_duts())
    run = _run(t, "Verify", "GOLD-1")
    assert run.result == E.PASS
    assert _result(run, "Offset").result == E.PASS           # info-only, decided by its reference
    assert "Reference check passed" in _result(run, "Gain").comment
    ref = t.db.get_run(run.run_id).reference
    assert ref["serial_number"] == "GOLD-1" and ref["name"] == "Golden board"
    assert ref["failed"] == 0 and ref["not_run"] == []
    gain = next(c for c in ref["checks"] if c["test"] == "Gain")
    assert gain["ok"] and gain["diff"] == pytest.approx(0.0) and gain["reference"] == 1.5


def test_verification_outside_reference_fails_although_within_limits(make_tester):
    t = make_tester(_duts(gain=1.6))      # inside 0..10, but 0.1 away from the reference
    run = _run(t, "Verify", "GOLD-1")
    gain = _result(run, "Gain")
    assert gain.result == E.FAIL and "Reference check FAILED" in gain.comment
    assert run.result == E.FAIL
    stored = t.db.get_run(run.run_id)
    assert stored.result == E.FAIL and stored.reference["failed"] == 1


def test_unregistered_serial_is_refused_for_verification(make_tester):
    t = make_tester(_duts())
    t.select_program("Verify")
    t.serial_number = "SN-123"
    with pytest.raises(ReferenceUnitError, match="not a registered reference unit"):
        t.run()
    assert not t.running


def test_production_runs_ignore_reference_units(make_tester):
    t = make_tester(_duts(gain=1.6))
    run = _run(t, "Production", "GOLD-1")
    assert run.result == E.PASS
    assert _result(run, "Offset").result == E.INFOONLY
    assert run.reference == {} and t.db.get_run(run.run_id).reference == {}


def test_dut_without_reference_units_is_unchanged(make_tester):
    d = _duts()
    d["reference_units"] = []
    t = make_tester(d)
    run = _run(t, "Verify", "ANY-SERIAL")
    assert run.result == E.PASS and run.reference == {}


def test_skipped_reference_test_is_listed_as_not_run(make_tester):
    t = make_tester(_duts())
    t.select_program("Verify")
    for ts in t.active_program.testsuites:
        for tc in ts.testcases:
            if tc.config.name == "Offset":
                tc.config.skip = True
    t.serial_number = "GOLD-1"
    t.run()
    t.wait_for_test_end()
    ref = t.db.get_run(t.test_run.run_id).reference
    assert ref["not_run"] == [{"suite": "", "test": "Offset"}]
    assert [c["test"] for c in ref["checks"]] == ["Gain"]


def test_non_numeric_result_with_reference_errors(make_tester):
    refs = [{"test": "Plain", "value": 1.0, "max_diff": 0.1}]
    t = make_tester(_duts(refs=refs))
    run = _run(t, "Verify", "GOLD-1")
    assert _result(run, "Plain").result == E.ERROR
    assert t.db.get_run(run.run_id).reference["checks"][0]["note"] == "not a numeric result"


def test_state_lists_reference_units_for_verification_program(make_tester):
    t = make_tester(_duts())
    t.select_program("Verify")
    assert t.state["program"]["reference_units"] == [
        {"serial_number": "GOLD-1", "name": "Golden board", "description": ""}]
    t.select_program("Production")
    assert t.state["program"]["reference_units"] == []


def test_reports_show_reference_unit(make_tester):
    pytest.importorskip("reportlab")
    t = make_tester(_duts(gain=1.6))
    run = t.db.get_run(_run(t, "Verify", "GOLD-1").run_id)
    report = report_mod.TestReport(run)
    html = report._generate_reference_html()
    assert "Reference Unit" in html and "Golden board (serial GOLD-1)" in html
    assert "1 of 2 reference values" in html and "+0.1" in html
    pdf = report.generate_pdf() if hasattr(report, "generate_pdf") else None
    if pdf is not None:
        fitz = pytest.importorskip("pymupdf")
        text = "".join(p.get_text() for p in fitz.open(stream=pdf, filetype="pdf"))
        assert "REFERENCE UNIT" in text
    # runs without a reference unit have no section
    other = t.db.get_run(_run(t, "Production", "SN-9").run_id)
    assert report_mod.TestReport(other)._generate_reference_html() == ""


# ── validation ──────────────────────────────────────────────────────────────

def test_validation_reports_bad_reference_units():
    assert validate_dut_config(_duts()) == []
    d = _duts()
    d["reference_units"][0]["dut"] = "Nope"
    assert any("unknown DUT 'Nope'" in e["message"] for e in validate_dut_config(d))
    d = _duts(refs=[{"suite": "Golden", "test": "Missing", "value": 1, "max_diff": 1}])
    errs = validate_dut_config(d)
    assert any("no test suite 'Golden', 'Missing'" in e["message"] for e in errs)
    assert errs[0]["path"] == ["reference_units", 0, "references", 0]
    d = _duts(refs=[{"test": "Gain", "value": 1}])
    assert any("exactly one of" in e["message"] for e in validate_dut_config(d))


def test_reload_picks_up_new_reference_units(make_tester):
    import json
    t = make_tester(_duts())
    d = _duts()
    d["reference_units"][0]["serial_number"] = "GOLD-2"
    with open(t.config.duts_file, "w") as f:
        json.dump(d, f)
    t._rebuild_duts()
    assert [u.serial_number for u in t.reference_units] == ["GOLD-2"]


def test_rest_run_on_unregistered_unit_is_400(make_tester):
    t = make_tester(_duts())
    client = t.interface.app.test_client()
    resp = client.post("/req/", json={"cmd": "run", "dut": "Board", "program": "Verify", "attr": {}, "serial_number": "SN-123"})
    # the serial in the message proves that the one sent was the one checked
    assert resp.status_code == 400 and b"'SN-123' is not a registered reference unit" in resp.data
    assert not t.running


def test_socket_run_on_unregistered_unit_does_not_raise(make_tester):
    t = make_tester(_duts())
    t.select_program("Verify")
    t.serial_number = "SN-123"
    t._start_run_handler()
    assert not t.running
