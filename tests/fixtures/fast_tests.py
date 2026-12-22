"""Fast test case implementations for use in integration tests.

All test cases here complete instantly (no sleep) so that the test suite
runs quickly.  They are referenced by name in duts.json fixtures written
by conftest.py.
"""
import threading
import time

from tester.TestResult import TestResult
from tester.TestConfig import TestConfig
from tester.TestResults.PassFailTestResult import PassFailTestCase
from tester.TestResults.StringTestResult import StringTestCase
from tester.TestUtil import AbortRunException, RunMetadata


class FastPassTest(PassFailTestCase):
    """Immediately returns PASS."""
    def _execute(self, config: TestConfig, assets, run_data: dict) -> TestResult.TestEval:
        return TestResult.TestEval.PASS


class FastFailTest(PassFailTestCase):
    """Immediately returns FAIL."""
    def _execute(self, config: TestConfig, assets, run_data: dict) -> TestResult.TestEval:
        return TestResult.TestEval.FAIL


class FastErrorTest(PassFailTestCase):
    """Raises an exception so the framework records ERROR."""
    def _execute(self, config: TestConfig, assets, run_data: dict) -> TestResult.TestEval:
        raise RuntimeError("deliberate test error")


class FastSetupTest(PassFailTestCase):
    """Generic setup that always passes."""
    def _execute(self, config: TestConfig, assets, run_data: dict) -> TestResult.TestEval:
        return TestResult.TestEval.PASS


class FastCleanupTest(PassFailTestCase):
    """Generic cleanup that always passes."""
    def _execute(self, config: TestConfig, assets, run_data: dict) -> TestResult.TestEval:
        return TestResult.TestEval.PASS


class FastSetupFailTest(PassFailTestCase):
    """Setup that always fails — used to test cascade-skip behavior."""
    def _execute(self, config: TestConfig, assets, run_data: dict) -> TestResult.TestEval:
        return TestResult.TestEval.FAIL


class AttrReadTest(StringTestCase):
    """Returns the value of config.attr['read_key'] so attr-hierarchy tests can
    verify the correct value flowed through the merge chain."""
    def _execute(self, config: TestConfig, assets, run_data: dict) -> str:
        return str(config.attr.get('read_key', 'missing'))


class RunDataWriteTest(PassFailTestCase):
    """Writes a known value into run_data so tests can verify it was threaded through."""
    def _execute(self, config: TestConfig, assets, run_data: dict) -> TestResult.TestEval:
        run_data['written'] = 'hello'
        return TestResult.TestEval.PASS


class RunDataReadTest(StringTestCase):
    """Reads run_data['written'] — used to verify data flows between test cases."""
    def _execute(self, config: TestConfig, assets, run_data: dict) -> str:
        return run_data.get('written', 'missing')


class SequentialSNGenerator(StringTestCase):
    """Generates serial numbers SN-0001, SN-0002, … for use in tests."""

    def __init__(self, config, assets, suite):
        super().__init__(config, assets, suite)
        self._counter = 0

    def _execute(self, config, assets, run_data) -> str:
        self._counter += 1
        return f"SN-{self._counter:04d}"


class SlowTest(PassFailTestCase):
    """Sleeps long enough that an abort signal can be delivered before the test
    finishes, but short enough that the test suite does not take forever if
    _ctype_async_raise does not interrupt time.sleep (Windows/Python 3.13).
    Used exclusively in abort-run tests."""
    def _execute(self, config: TestConfig, assets, run_data: dict) -> TestResult.TestEval:
        time.sleep(1)
        return TestResult.TestEval.PASS


class MetadataWriteTest(PassFailTestCase):
    """Records a run-specific RunMetadata value."""
    def _execute(self, config: TestConfig, assets, run_data: dict) -> TestResult.TestEval:
        RunMetadata().set('fixture_id', 'FX-7')
        return TestResult.TestEval.PASS


class SelfAbortTest(PassFailTestCase):
    """Aborts the run from inside the test, with a reason."""
    def _execute(self, config: TestConfig, assets, run_data: dict) -> TestResult.TestEval:
        raise AbortRunException("fixture lid open")


#: Attempt counters for FlakyTest, keyed by attr['flaky_key'].
FLAKY_CALLS = {}


class FlakyTest(PassFailTestCase):
    """FAILs the first ``attr['fail_times']`` calls (per ``attr['flaky_key']``), then PASSes."""
    def _execute(self, config: TestConfig, assets, run_data: dict) -> TestResult.TestEval:
        key = config.attr.get('flaky_key', config.name)
        FLAKY_CALLS[key] = FLAKY_CALLS.get(key, 0) + 1
        if FLAKY_CALLS[key] <= config.attr.get('fail_times', 0):
            return TestResult.TestEval.FAIL
        return TestResult.TestEval.PASS


# ── Calibration fixtures ────────────────────────────────────────────────────

from tester.TestResults.NumericTestResult import NumericTestCase  # noqa: E402
from tester.TestUtil import Calibrations  # noqa: E402


class CalGainMeasure(NumericTestCase):
    """Calibration measurement: returns config.attr['gain'] (default 1.25)."""
    def _execute(self, config: TestConfig, assets, run_data: dict):
        return float(config.attr.get('gain', 1.25))


class CalibrationReaderTest(NumericTestCase):
    """Production test that reads the 'Gain' result of calibration 'dmm' through the API."""
    def _execute(self, config: TestConfig, assets, run_data: dict):
        return float(Calibrations().value('dmm', 'Gain'))


class InstrumentFailTest(PassFailTestCase):
    """Raises InstrumentError('dmm', 'read timeout'): ERROR, and counted as a DMM error."""
    def _execute(self, config: TestConfig, assets, run_data: dict):
        from tester.StationHealth import InstrumentError
        raise InstrumentError("dmm", "read timeout")


class WaitForReleaseTest(PassFailTestCase):
    """Sets ``started``, then waits until the test releases it: a run stopped at a known point."""
    started = threading.Event()
    release = threading.Event()

    def _execute(self, config: TestConfig, assets, run_data: dict):
        self.started.set()
        self.release.wait(10)
        return TestResult.TestEval.PASS
