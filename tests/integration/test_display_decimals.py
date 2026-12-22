"""Display precision (`decimals` / `x_decimals`): formatting only, stored with each result."""
import pytest

from tester.DutConfig import validate_dut_config
from tester.TestConfig import TestConfig, format_number
from tester.TestReport import TestReport
from tester.TestResults.Numeric2dTestResult import Numeric2dTestResult
from tester.TestResults.NumericTestResult import NumericTestResult

MOD = "fixtures.fast_tests"


def _duts(suite_extra=None, tc_extra=None):
    tc = {"name": "Gain", "test": "CalGainMeasure", "unit": "V", "attr": {"gain": 3.3},
          "tolerance": {"min": 3.2, "max": 3.4}, **(tc_extra or {})}
    return {"duts": [{"name": "Board", "module": MOD,
                      "programs": [{"name": "P", "testsuites": ["S"]}],
                      "testsuites": [{"name": "S", "module": MOD, "testcases": [tc], **(suite_extra or {})}]}]}


def test_numeric_value_and_limits_use_decimals_but_evaluation_uses_the_full_value():
    cfg = TestConfig(attr={}, tolerance={"min": 3.2, "max": 3.30001}, decimals=2)
    r = NumericTestResult(cfg, 3.300004)
    d = r.to_dict()
    assert (d["Min"], d["Value"], d["Max"]) == ("3.20", "3.30", "3.30")
    assert d["RawValue"] == 3.300004 and r.result.name == "PASS"
    assert NumericTestResult(TestConfig(attr={}, tolerance={"min": 0, "max": 9}), 1.23456789).to_dict()["Value"] == "1.23456789"
    assert format_number("n/a", 3) == "n/a" and format_number(True, 2) is True


def test_2d_plot_data_carries_axis_precision():
    cfg = TestConfig(attr={}, tolerance={"min": -1, "max": 1}, x_unit="Hz", decimals=3, x_decimals=0)
    r = Numeric2dTestResult(cfg, {"x": [1.5, 2.5], "y": [0.1234, 0.5]})
    assert r.plot_data["decimals"] == 3 and r.plot_data["x_decimals"] == 0
    assert r.display == {"decimals": 3, "x_decimals": 0, "x_unit": "Hz"}


def test_suite_default_test_override_and_persistence_in_reports(make_tester):
    pymupdf = pytest.importorskip("pymupdf")
    t = make_tester(_duts(suite_extra={"decimals": 4}))
    assert t.active_program.testsuites[0].testcases[0].config.decimals == 4
    t.serial_number = "SN-1"
    t.run()
    t.wait_for_test_end()
    run = t.db.get_run(t.test_run.run_id)                 # read back from the database
    gain = next(r for r in run.test_results if r.name == "Gain")
    assert gain.decimals == 4 and gain.to_dict()["Value"] == "3.3000"
    html = TestReport(run)._generate_html_string(None)
    assert "3.3000" in html and "3.2000" in html
    pdf = " ".join(p.get_text() for p in pymupdf.open(stream=TestReport(run).generate_pdf(), filetype="pdf"))
    assert "3.3000" in pdf and "3.4000" in pdf          # trailing zeros kept (not reformatted to .6g)

    t2 = make_tester(_duts(suite_extra={"decimals": 4}, tc_extra={"decimals": 1}))
    assert t2.active_program.testsuites[0].testcases[0].config.decimals == 1


def test_invalid_decimals_are_reported():
    errs = [e["message"] for e in validate_dut_config(_duts(tc_extra={"decimals": -1},
                                                            suite_extra={"x_decimals": 2.5}))]
    assert any("decimals must be a whole number from 0 to 12, got -1" in m for m in errs)
    assert any("x_decimals must be a whole number from 0 to 12, got 2.5" in m for m in errs)
