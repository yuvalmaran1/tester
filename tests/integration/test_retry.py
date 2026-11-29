"""Automatic retry on failure for test cases, suites and programs."""
import pytest

from fixtures import fast_tests
from tester.TestResult import TestResult

PASS, FAIL = TestResult.TestEval.PASS, TestResult.TestEval.FAIL


@pytest.fixture(autouse=True)
def reset_flaky():
    fast_tests.FLAKY_CALLS.clear()


def _tc(name, test, **kw):
    return {"name": name, "module": "fixtures.fast_tests", "test": test, **kw}


def _duts(testcases, suite_kw=None, program_kw=None, entry_kw=None):
    entry = {"testsuite": "Suite", **(entry_kw or {})}
    return {"duts": [{
        "name": "D", "description": "", "image": "", "product_id": "p",
        "module": "fixtures.fast_tests", "attr": {},
        "programs": [{"name": "P", "testsuites": [entry], **(program_kw or {})}],
        "testsuites": [{
            "name": "Suite", "module": "fixtures.fast_tests",
            "setup": "FastSetupTest", "cleanup": "FastCleanupTest",
            "testcases": testcases, **(suite_kw or {}),
        }],
    }]}


def _run(t):
    t.serial_number = "SN-1"
    t.run()
    t.wait_for_test_end()
    return {r.name: r for r in t.db.get_run(t.test_run.run_id).test_results}


def _flaky(name, fail_times, key="k", **kw):
    return _tc(name, "FlakyTest", attr={"fail_times": fail_times, "flaky_key": key}, **kw)


def test_testcase_retry_passes_and_stores_only_final_attempt(make_tester):
    t = make_tester(_duts([_flaky("Flaky", 2, retry=2)]))

    results = _run(t)

    assert fast_tests.FLAKY_CALLS["k"] == 3
    assert results["Flaky"].result == PASS
    assert results["Flaky"].comment == "Passed on attempt 3 of 3"
    assert len(t.db.get_run(t.test_run.run_id).test_results) == 3  # suite setup, test, cleanup; no duplicates
    assert t.test_run.result == PASS


def test_testcase_retry_gives_up_after_configured_attempts(make_tester):
    t = make_tester(_duts([_flaky("Flaky", 5, retry=1)]))

    results = _run(t)

    assert fast_tests.FLAKY_CALLS["k"] == 2
    assert results["Flaky"].result == FAIL
    assert results["Flaky"].comment == "Failed after 2 attempts"


def test_first_attempt_pass_has_no_retry_comment(make_tester):
    t = make_tester(_duts([_flaky("Flaky", 0, retry=3)]))

    results = _run(t)

    assert fast_tests.FLAKY_CALLS["k"] == 1
    assert results["Flaky"].comment == ""


def test_suite_retry_reruns_whole_suite(make_tester):
    t = make_tester(_duts([_tc("Pass", "FastPassTest"), _flaky("Flaky", 1)], suite_kw={"retry": 1}))

    results = _run(t)

    assert results["Flaky"].result == PASS
    assert results["Pass"].comment == "Suite 'Suite' attempt 2 of 2"
    stored = t.db.get_run(t.test_run.run_id).test_results
    assert [r.name for r in stored].count("Pass") == 1
    assert t.test_stats["done"] == t.test_stats["total"] == 4
    assert t.test_stats["FAIL"] == 0


def test_program_suite_entry_overrides_suite_retry(make_tester):
    t = make_tester(_duts([_flaky("Flaky", 1)], entry_kw={"retry": 1}))

    assert _run(t)["Flaky"].result == PASS


def test_program_retry_reruns_dut_setup_and_suites(make_tester):
    duts = _duts([_flaky("Flaky", 1)], program_kw={"retry": 1})
    duts["duts"][0].update(setup="FastSetupTest", cleanup="FastCleanupTest")
    t = make_tester(duts)

    results = _run(t)

    assert results["Flaky"].result == PASS
    assert results["Flaky"].comment == "Program 'P' attempt 2 of 2"
    assert t.test_run.result == PASS
    assert len(t.db.get_run(t.test_run.run_id).test_results) == len(t.test_run.test_results)


def test_no_retry_after_abort(make_tester, monkeypatch):
    t = make_tester(_duts([_flaky("Flaky", 5, retry=3)]))
    original = t._execute_test_case_once

    def abort_after_first(tc):
        original(tc)
        if tc.config.name == "Flaky":
            t.abort_run = True

    monkeypatch.setattr(t, "_execute_test_case_once", abort_after_first)
    _run(t)

    assert fast_tests.FLAKY_CALLS["k"] == 1


@pytest.mark.parametrize("value", [-1, 1.5, "2", True])
def test_invalid_retry_value_is_rejected(make_tester, value):
    with pytest.raises(ValueError, match="retry"):
        make_tester(_duts([_flaky("Flaky", 0, retry=value)]))
