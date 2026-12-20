"""
station_tests.py
================
Test station maintenance: self-test and calibration.

These run on the "Test Station" pseudo-DUT in duts.json. Its programs have a
``kind`` (``self_test`` / ``calibration``) and are declared under the top-level
``calibrations`` list, so the framework tracks when they last passed and blocks
production programs that ``require`` them once they expire.

Daily Self-Test (kind: self_test)
    PsuOutputCheck, DmmZeroCheck, FixtureContactCheck — quick checks that the
    instruments and fixture work before production starts.

PSU Calibration (kind: calibration)
    PsuReadbackOffsetTest measures the PSU voltage readback error of each rail
    against the DMM. Production's VoltageRailTest reads these results with
    ``Calibrations().get('psu_cal')`` and corrects its readings.
"""
from tester.TestResult import TestResult
from tester.TestConfig import TestConfig
from tester.TestResults.NumericTestResult import NumericTestCase
from tester.TestResults.PassFailTestResult import PassFailTestCase
from tester.TestLogger import TestLogger


class StationSetup(PassFailTestCase):
    """Power the fixture's calibration load from the PSU."""
    def _execute(self, config: TestConfig, assets, run_data: dict) -> TestResult.TestEval:
        TestLogger().info("Station setup: PSU 5 V, 0.5 A limit, output on")
        assets.psu.set_voltage(5.0)
        assets.psu.set_current_limit(0.5)
        assets.psu.enable()
        return TestResult.TestEval.PASS


class StationCleanup(PassFailTestCase):
    """Turn the PSU output off."""
    def _execute(self, config: TestConfig, assets, run_data: dict) -> TestResult.TestEval:
        assets.psu.disable()
        return TestResult.TestEval.PASS


class PsuOutputCheck(NumericTestCase):
    """PSU 5 V output measured by the DMM (V)."""
    def _execute(self, config: TestConfig, assets, run_data: dict) -> float:
        voltage = assets.dmm.measure_dc_voltage("5v")
        TestLogger().info(f"PSU output (DMM) = {voltage:.4f} V")
        return voltage


class DmmZeroCheck(NumericTestCase):
    """DMM reading with its input shorted (mV)."""
    def _execute(self, config: TestConfig, assets, run_data: dict) -> float:
        return assets.dmm.measure_shorted_input() * 1000.0


class FixtureContactCheck(PassFailTestCase):
    """Loopback through the fixture's pogo pins to the DUT port."""
    def _execute(self, config: TestConfig, assets, run_data: dict) -> TestResult.TestEval:
        ok = assets.dut.uart_loopback_ok()
        return TestResult.TestEval.PASS if ok else TestResult.TestEval.FAIL


class PsuReadbackOffsetTest(NumericTestCase):
    """PSU voltage readback error of one rail: mean(PSU readback − DMM) (V).

    config.attr keys:
        rail (str): "3v3", "1v8" or "5v"
        n_samples (int): readings to average (default 10)
    """
    def _execute(self, config: TestConfig, assets, run_data: dict) -> float:
        rail = config.attr.get("rail", "3v3")
        n = int(config.attr.get("n_samples", 10))
        diffs = [assets.psu.measure_voltage(rail) - assets.dmm.measure_dc_voltage(rail) for _ in range(n)]
        offset = sum(diffs) / n
        TestLogger().info(f"PSU readback offset on '{rail}': {offset * 1000:+.1f} mV (mean of {n})")
        self.set_comment(f"Mean of {n} readings")
        return offset
