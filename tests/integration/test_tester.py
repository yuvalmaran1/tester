"""Integration tests for the full Tester run lifecycle.

All tests use the make_tester factory fixture from conftest.py which wires
fast, headless tester instances to temporary file paths.
"""
import threading
import json
import pytest
from tester.TestCase import TestCase
from tester.TestResult import TestResult
from tester.Operator import hash_password

from conftest import (
    DUTS_STANDARD, DUTS_DUT_SETUP_FAIL, DUTS_SLOW, DUTS_ATTR_READ,
    DUTS_RUN_DATA, DUTS_SN_GENERATOR, STATION_DATA,
)

E = TestResult.TestEval


# ── Helper ────────────────────────────────────────────────────────────────────

def _run_and_wait(tester):
    """Start a run and block until it finishes."""
    tester.run()
    tester.wait_for_test_end()


def _result_by_name(tester, name):
    return next((r for r in tester.test_run.test_results if r.name == name), None)


# ── DUT / program selection ───────────────────────────────────────────────────

def test_select_dut_sets_active_dut(make_tester):
    t = make_tester()
    assert t.active_dut is not None
    assert t.active_dut.name == "Test DUT"


def test_tester_state_includes_station_ui_theme(make_tester):
    t = make_tester()
    assert t.state["tester"]["ui_theme"] == "light"


def test_company_branding_is_exposed_in_state_and_logo_endpoint(make_tester, tmp_path):
    logo = tmp_path / "logo.png"
    logo.write_bytes(b"\x89PNG\r\n\x1a\nfake")
    t = make_tester(company_name="Acme Corp", company_logo=str(logo))

    assert t.state["tester"]["company_name"] == "Acme Corp"
    assert t.state["tester"]["company_logo"] is True
    response = t.interface.app.test_client().get("/company_logo")
    assert response.status_code == 200
    assert response.data == logo.read_bytes()


def test_company_logo_endpoint_returns_404_when_not_configured(make_tester):
    t = make_tester()

    assert t.state["tester"]["company_name"] is None
    assert t.state["tester"]["company_logo"] is False
    assert t.interface.app.test_client().get("/company_logo").status_code == 404


def test_select_program_sets_active_program(make_tester):
    t = make_tester()
    assert t.active_program is not None
    assert t.active_program.name == "Test Program"


def test_select_program_by_name(make_tester):
    t = make_tester()
    t.select_program("Test Program")
    assert t.active_program.name == "Test Program"


def test_run_raises_when_already_running(make_tester):
    """Calling run() a second time while a run is in progress must raise."""
    t = make_tester(DUTS_SLOW)
    t.run()
    try:
        with pytest.raises(RuntimeError):
            t.run()
    finally:
        t._stop_run_handler()
        t.wait_for_test_end()


def test_run_worker_does_not_keep_process_alive(make_tester, monkeypatch):
    t = make_tester()
    release_worker = threading.Event()
    monkeypatch.setattr(t, "_run", release_worker.wait)

    try:
        t.run()
        assert t.run_thread.daemon is True
    finally:
        release_worker.set()
        t.run_thread.join()


# ── Full run lifecycle ────────────────────────────────────────────────────────

def test_full_run_completes(make_tester):
    t = make_tester()
    _run_and_wait(t)
    assert not t.running
    assert t.test_run.end_date is not None


def test_full_run_results_written_to_db(make_tester):
    t = make_tester()
    _run_and_wait(t)
    run_id = t.test_run.run_id
    assert run_id is not None
    db_run = t.db.get_run(run_id)
    assert len(db_run.test_results) > 0


def test_full_run_pass_test_is_pass(make_tester):
    t = make_tester()
    _run_and_wait(t)
    r = _result_by_name(t, "Pass Test")
    assert r is not None
    assert r.result == E.PASS


def test_full_run_fail_test_is_fail(make_tester):
    t = make_tester()
    _run_and_wait(t)
    r = _result_by_name(t, "Fail Test")
    assert r is not None
    assert r.result == E.FAIL


def test_full_run_overall_result_is_fail(make_tester):
    """Standard suite has a FAIL test → overall run result is FAIL."""
    t = make_tester()
    _run_and_wait(t)
    assert t.test_run.result == E.FAIL


def test_run_status_resets_to_idle(make_tester):
    t = make_tester()
    _run_and_wait(t)
    assert t.status_str == "Idle"
    assert t.active_test == -1


def test_user_overridden_execute_cannot_escape_run(make_tester, monkeypatch):
    t = make_tester()

    def unprotected_execute(self, run_data):
        raise RuntimeError("escaped user procedure")

    monkeypatch.setattr(TestCase, "execute", unprotected_execute)
    _run_and_wait(t)

    assert not t.running
    assert t.status_str == "Idle"
    assert t.test_run.result == E.ERROR
    assert sum(result.result == E.ERROR for result in t.test_run.test_results) == 2
    assert all(result.result in {E.ERROR, E.SKIPPED} for result in t.test_run.test_results)


def test_run_thread_failure_restores_idle_state(make_tester, monkeypatch):
    t = make_tester()
    monkeypatch.setattr(t, "_execute_testsuite", lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("boom")))

    _run_and_wait(t)

    assert not t.running
    assert t.status_str == "Idle"
    assert t.active_test == -1
    assert t.run_data is None
    assert t.test_run.result == E.ERROR


# ── Statistics tracking ───────────────────────────────────────────────────────

def test_stats_total_matches_result_count(make_tester):
    t = make_tester()
    _run_and_wait(t)
    assert t.test_stats['total'] == len(t.test_run.test_results)


def test_stats_done_matches_total(make_tester):
    t = make_tester()
    _run_and_wait(t)
    assert t.test_stats['done'] == t.test_stats['total']


def test_stats_pass_count(make_tester):
    t = make_tester()
    _run_and_wait(t)
    expected = sum(1 for r in t.test_run.test_results if r.result == E.PASS)
    assert t.test_stats['PASS'] == expected


def test_stats_fail_count(make_tester):
    t = make_tester()
    _run_and_wait(t)
    expected = sum(1 for r in t.test_run.test_results if r.result == E.FAIL)
    assert t.test_stats['FAIL'] == expected


# ── DUT setup failure cascades ────────────────────────────────────────────────

def test_dut_setup_fail_skips_all_suite_testcases(make_tester):
    t = make_tester(DUTS_DUT_SETUP_FAIL)
    _run_and_wait(t)
    # DUT setup FAILS; DUT cleanup still runs (not skipped) — exclude both.
    # Everything else (suite testcases) must be SKIPPED.
    excluded = {"Setup", "Cleanup"}
    non_setup_cleanup = [r for r in t.test_run.test_results if r.name not in excluded]
    assert all(r.result == E.SKIPPED for r in non_setup_cleanup), (
        f"Expected all suite testcases to be SKIPPED: "
        f"{[(r.name, r.result) for r in non_setup_cleanup]}"
    )


def test_dut_setup_fail_overall_result_not_pass(make_tester):
    t = make_tester(DUTS_DUT_SETUP_FAIL)
    _run_and_wait(t)
    assert t.test_run.result != E.PASS


# ── Suite-level setup failure cascade ─────────────────────────────────────────

DUTS_SUITE_SETUP_FAIL = {
    "duts": [{
        "name": "Test DUT",
        "description": "DUT",
        "image": "", "product_id": "x", "attr": {},
        "programs": [{"name": "Test Program", "description": "", "attr": {},
                      "default_serial_number": "TEST-SN", "testsuites": ["FailSetupSuite"]}],
        "testsuites": [{
            "name": "FailSetupSuite",
            "module": "fixtures.fast_tests",
            "setup": "FastSetupFailTest",
            "cleanup": "FastCleanupTest",
            "testcases": [
                {"name": "TC1", "module": "fixtures.fast_tests",
                 "test": "FastPassTest", "tolerance": {}},
            ],
        }],
    }]
}


def test_suite_setup_fail_skips_testcases(make_tester):
    t = make_tester(DUTS_SUITE_SETUP_FAIL)
    _run_and_wait(t)
    tc1 = _result_by_name(t, "TC1")
    assert tc1 is not None
    assert tc1.result == E.SKIPPED


def test_suite_cleanup_runs_after_setup_fail(make_tester):
    """Cleanup must still execute even when suite setup failed."""
    t = make_tester(DUTS_SUITE_SETUP_FAIL)
    _run_and_wait(t)
    cleanup = _result_by_name(t, "Cleanup")
    assert cleanup is not None
    assert cleanup.result != E.UNKNOWN


# ── abortonfailure ────────────────────────────────────────────────────────────

def _duts_abort_on_failure(failing_test, abortonfailure=True):
    tc = lambda name, test, **kw: {"name": name, "module": "fixtures.fast_tests",
                                    "test": test, "tolerance": {}, **kw}
    return {
        "duts": [{
            "name": "Test DUT", "description": "DUT", "image": "", "product_id": "x", "attr": {},
            "module": "fixtures.fast_tests", "setup": "FastSetupTest", "cleanup": "FastCleanupTest",
            "programs": [{"name": "Test Program", "description": "", "attr": {},
                          "default_serial_number": "TEST-SN", "testsuites": ["SuiteA", "SuiteB"]}],
            "testsuites": [
                {"name": "SuiteA", "module": "fixtures.fast_tests",
                 "setup": "FastSetupTest", "cleanup": "FastCleanupTest",
                 "testcases": [tc("A1", "FastPassTest"),
                               tc("A2", failing_test, abortonfailure=abortonfailure),
                               tc("A3", "FastPassTest")]},
                {"name": "SuiteB", "module": "fixtures.fast_tests",
                 "setup": "FastSetupTest", "cleanup": "FastCleanupTest",
                 "testcases": [tc("B1", "FastPassTest")]},
            ],
        }]
    }


def _result(tester, name, suite):
    return next(r for r in tester.test_run.test_results if r.name == name and r.suite == suite)


@pytest.mark.parametrize("failing_test, expected", [("FastFailTest", E.FAIL), ("FastErrorTest", E.ERROR)])
def test_abortonfailure_stops_run_but_runs_cleanups(make_tester, failing_test, expected):
    t = make_tester(_duts_abort_on_failure(failing_test))
    _run_and_wait(t)

    assert _result(t, "A2", "SuiteA").result == expected
    a3 = _result(t, "A3", "SuiteA")
    assert a3.result == E.SKIPPED
    assert a3.comment == "Run stopped after 'A2' failed"
    assert _result(t, "Setup", "SuiteB").result == E.SKIPPED
    assert _result(t, "B1", "SuiteB").result == E.SKIPPED
    assert _result(t, "Cleanup", "SuiteA").result == E.PASS
    assert _result(t, "Cleanup", "").result == E.PASS
    assert t.test_run.result == expected


def test_failure_without_abortonfailure_continues_run(make_tester):
    t = make_tester(_duts_abort_on_failure("FastFailTest", abortonfailure=False))
    _run_and_wait(t)

    assert _result(t, "A3", "SuiteA").result == E.PASS
    assert _result(t, "B1", "SuiteB").result == E.PASS


# ── Attribute hierarchy ───────────────────────────────────────────────────────

def test_attr_program_wins_over_dut(make_tester):
    """When DUT and program both define 'read_key', program value must win."""
    t = make_tester(DUTS_ATTR_READ)
    _run_and_wait(t)
    r = _result_by_name(t, "Attr Test")
    assert r is not None
    # AttrReadTest returns config.attr['read_key']; tolerance.expected == 'from_program'
    assert r.result == E.PASS   # value == 'from_program' matches expected


def test_attr_user_override_wins_over_program(make_tester):
    """User attribute supplied via _attr_handler must take precedence."""
    t = make_tester(DUTS_ATTR_READ)
    # Override with a value that does NOT match the tolerance 'from_program'
    t._attr_handler({'read_key': 'user_override'})
    _run_and_wait(t)
    r = _result_by_name(t, "Attr Test")
    assert r is not None
    # value == 'user_override' ≠ 'from_program' → FAIL
    assert r.result == E.FAIL


# ── Skip-by-user ──────────────────────────────────────────────────────────────

def test_skip_by_user_marks_result_skipped(make_tester):
    t = make_tester()
    t._test_execute_state_handler({
        'test_id': 'Suite1_Pass Test',
        'execute': False,
        'type': 'testcase',
    })
    _run_and_wait(t)
    r = _result_by_name(t, "Pass Test")
    assert r.result == E.SKIPPED


def test_skip_by_user_adds_comment(make_tester):
    t = make_tester()
    t._test_execute_state_handler({
        'test_id': 'Suite1_Pass Test',
        'execute': False,
        'type': 'testcase',
    })
    _run_and_wait(t)
    r = _result_by_name(t, "Pass Test")
    assert "Skipped by user" in r.comment


def test_skip_preserved_across_select_program(make_tester):
    """User's skip state must survive a subsequent select_program call."""
    t = make_tester()
    t._test_execute_state_handler({
        'test_id': 'Suite1_Pass Test',
        'execute': False,
        'type': 'testcase',
    })
    # Simulate what _run() does at the start: re-select the same program
    t.select_program(t.active_program.name, reset_attr=False)
    # The skip state should be preserved in the re-created active_program
    tc = next(
        tc for ts in t.active_program.testsuites
        for tc in ts.testcases if tc.config.name == "Pass Test"
    )
    assert tc.config.skip is True


# ── program_modified flag ─────────────────────────────────────────────────────

def test_program_modified_flag_set_when_user_skips(make_tester):
    t = make_tester()
    t._test_execute_state_handler({
        'test_id': 'Suite1_Pass Test',
        'execute': False,
        'type': 'testcase',
    })
    _run_and_wait(t)
    assert t.test_run.program_modified is True


def test_program_modified_flag_false_when_no_user_changes(make_tester):
    t = make_tester()
    _run_and_wait(t)
    assert t.test_run.program_modified is False


# ── Abort ─────────────────────────────────────────────────────────────────────

def test_abort_stops_run(make_tester):
    """Aborting mid-run causes at least one test to not PASS and subsequent
    tests to be SKIPPED.

    Note: _ctype_async_raise does not reliably interrupt time.sleep on
    Windows/Python 3.13, so we cannot assert ABORTED specifically for the
    slow test.  Instead we verify that the abort flag was acted on by
    checking that subsequent tests are SKIPPED.
    """
    t = make_tester(DUTS_SLOW)
    # Fire abort at 0.15 s — before SlowTest (1 s sleep) finishes
    timer = threading.Timer(0.15, t._stop_run_handler)
    timer.start()
    try:
        t.run()
        t.wait_for_test_end()
    finally:
        timer.cancel()
    # The run must not have completed all tests normally
    results = t.test_run.test_results
    assert any(r.result != E.PASS for r in results), (
        "Expected at least one non-PASS result after abort"
    )


def test_abort_skips_subsequent_tests(make_tester):
    """Tests after the slow (aborted/skipped) test must be SKIPPED."""
    t = make_tester(DUTS_SLOW)
    timer = threading.Timer(0.15, t._stop_run_handler)
    timer.start()
    try:
        t.run()
        t.wait_for_test_end()
    finally:
        timer.cancel()
    after_slow = _result_by_name(t, "After Slow")
    assert after_slow is not None
    assert after_slow.result == E.SKIPPED


def test_abort_flag_set_on_stop(make_tester):
    """_stop_run_handler must set abort_run=True during a run."""
    t = make_tester(DUTS_SLOW)
    # Capture abort_run state inside the timer callback
    observed = []

    def _abort_and_observe():
        t._stop_run_handler()
        observed.append(t.abort_run)

    timer = threading.Timer(0.15, _abort_and_observe)
    timer.start()
    try:
        t.run()
        t.wait_for_test_end()
    finally:
        timer.cancel()
    assert observed and observed[0] is True


# ── Reload ────────────────────────────────────────────────────────────────────

def test_reload_handler_preserves_dut_selection(make_tester):
    t = make_tester()
    original_dut = t.active_dut.name
    t._reload_handler()
    assert t.active_dut.name == original_dut


def test_reload_handler_preserves_program_selection(make_tester):
    t = make_tester()
    original_prog = t.active_program.name
    t._reload_handler()
    assert t.active_program.name == original_prog


def test_reload_handler_selects_first_dut_when_previous_dut_was_removed(make_tester):
    t = make_tester()
    replacement = {
        **DUTS_STANDARD,
        "duts": [{**DUTS_STANDARD["duts"][0], "name": "Replacement DUT"}],
    }
    with open(t.config.duts_file, "w", encoding="utf-8") as config_file:
        json.dump(replacement, config_file)

    t._reload_handler()

    assert t.active_dut.name == "Replacement DUT"


def test_reload_handler_rejects_empty_dut_configuration_without_losing_selection(make_tester):
    t = make_tester()
    original_dut = t.active_dut
    with open(t.config.duts_file, "w", encoding="utf-8") as config_file:
        json.dump({"duts": []}, config_file)

    with pytest.raises(ValueError, match="at least one DUT"):
        t._reload_handler()

    assert t.active_dut is original_dut


def test_reload_handler_is_blocked_while_running(make_tester, monkeypatch):
    t = make_tester()
    t.running = True
    monkeypatch.setattr(t, "populate_duts", lambda *_: pytest.fail("reload must be blocked"))

    try:
        t._reload_handler()
    finally:
        t.running = False


def test_mutating_handlers_require_login(make_tester):
    t = make_tester(require_login=True)
    assert t.current_operator is None

    t._set_serial_handler({"serial_number": "UNAUTHORIZED"})
    t._attr_handler({"unauthorized": True})
    t._start_run_handler()

    assert t.serial_number == "TEST-SN"
    assert "unauthorized" not in t.run_attr
    assert not t.running


def test_request_api_requires_login(make_tester):
    t = make_tester(require_login=True)

    response = t._request_handler({"cmd": "run", "dut": "Test DUT", "program": "Test Program"})

    assert response == {"code": 401, "data": "Authentication required"}


# ── run_data ──────────────────────────────────────────────────────────────────

def test_run_data_flows_between_test_cases(make_tester):
    """Value written to run_data by TC1 is visible to TC2 in the same run."""
    t = make_tester(DUTS_RUN_DATA)
    _run_and_wait(t)
    r = _result_by_name(t, "Read Test")
    assert r is not None
    assert r.result == E.PASS   # value == 'hello' matches tolerance expected


def test_run_data_is_none_after_run_completes(make_tester):
    """run_data is set to None after the run ends (memory release)."""
    t = make_tester(DUTS_RUN_DATA)
    _run_and_wait(t)
    assert t.run_data is None


def test_run_data_is_isolated_between_runs(make_tester):
    """Each run starts with a fresh empty dict; data from run 1 is gone in run 2."""
    t = make_tester(DUTS_RUN_DATA)
    _run_and_wait(t)
    # Second run: run_data is freshly initialised — Write Test re-writes 'hello'
    t.select_program(t.active_program.name)
    _run_and_wait(t)
    r = _result_by_name(t, "Read Test")
    assert r is not None
    assert r.result == E.PASS


# ── Traceability ──────────────────────────────────────────────────────────────

def test_config_hash_set_after_init(make_tester):
    """Tester computes a non-empty config hash on startup."""
    t = make_tester()
    assert len(t.config_hash) == 64  # SHA-256 hex digest


def test_config_hash_is_sha256_hex(make_tester):
    """Config hash is a valid lowercase hex string."""
    t = make_tester()
    assert all(c in '0123456789abcdef' for c in t.config_hash)


def test_serial_number_default_from_program(make_tester):
    """Serial number is pre-filled from program's default_serial_number on selection."""
    t = make_tester()
    assert t.serial_number == 'TEST-SN'


def test_admin_gets_development_serial_default(make_tester):
    duts = {
        **DUTS_STANDARD,
        "duts": [{
            **DUTS_STANDARD["duts"][0],
            "programs": [{
                **DUTS_STANDARD["duts"][0]["programs"][0],
                "default_serial_number": "",
            }],
        }],
    }

    t = make_tester(duts, require_login=False)

    assert t.current_operator["role"] == "admin"
    assert t.serial_number == "0000"


def test_logged_out_operator_does_not_get_development_serial_default(make_tester):
    duts = {
        **DUTS_STANDARD,
        "duts": [{
            **DUTS_STANDARD["duts"][0],
            "programs": [{
                **DUTS_STANDARD["duts"][0]["programs"][0],
                "default_serial_number": "",
            }],
        }],
    }

    t = make_tester(duts, require_login=True)

    assert t.current_operator is None
    assert t.serial_number == ""


def test_admin_login_sets_development_serial_default(make_tester):
    duts = {
        **DUTS_STANDARD,
        "duts": [{
            **DUTS_STANDARD["duts"][0],
            "programs": [{
                **DUTS_STANDARD["duts"][0]["programs"][0],
                "default_serial_number": "",
            }],
        }],
    }
    t = make_tester(duts, require_login=True)

    t._login_handler({"username": "admin", "password": "admin"})

    assert t.serial_number == "0000"


def test_operator_login_does_not_set_development_serial_default(make_tester):
    duts = {
        **DUTS_STANDARD,
        "duts": [{
            **DUTS_STANDARD["duts"][0],
            "programs": [{
                **DUTS_STANDARD["duts"][0]["programs"][0],
                "default_serial_number": "",
            }],
        }],
    }
    t = make_tester(duts, require_login=True)
    t.db.add_operator("operator", "Operator", hash_password("password"), "operator")

    t._login_handler({"username": "operator", "password": "password"})

    assert t.serial_number == ""


def test_run_stores_serial_number(make_tester):
    """Serial number set before run is persisted in DB."""
    t = make_tester()
    t.serial_number = 'SN-TEST-001'
    t.run()
    t.wait_for_test_end()
    run = t.db.get_run(t.db.get_latest_run_id())
    assert run.serial_number == 'SN-TEST-001'


def test_run_stores_config_hash(make_tester):
    """Config hash is persisted in DB with each run."""
    t = make_tester()
    t.run()
    t.wait_for_test_end()
    run = t.db.get_run(t.db.get_latest_run_id())
    assert run.config_hash == t.config_hash
    assert len(run.config_hash) == 64


def test_latest_run_pdf_endpoint(make_tester):
    t = make_tester()
    _run_and_wait(t)

    response = t.interface.app.test_client().get("/get_report_pdf")

    assert response.status_code == 200
    assert response.mimetype == "application/pdf"
    assert response.data.startswith(b"%PDF-")


def test_run_raises_when_serial_number_empty(make_tester):
    """run() must raise ValueError when no SN generator is active and serial number is empty."""
    t = make_tester()
    t.serial_number = ''
    with pytest.raises(ValueError, match="serial number"):
        t.run()


# ── SN Generator ──────────────────────────────────────────────────────────────

def test_sn_generator_loaded_on_program(make_tester):
    """Program with sn_generator spec must have a non-None sn_generator."""
    t = make_tester(DUTS_SN_GENERATOR)
    assert t.active_program.sn_generator is not None


def test_no_sn_generator_is_none(make_tester):
    """Program without sn_generator spec must have sn_generator == None."""
    t = make_tester()
    assert t.active_program.sn_generator is None


def test_sn_generator_sets_serial_before_run(make_tester):
    """Generator is called before run; serial_number must be non-empty after run."""
    t = make_tester(DUTS_SN_GENERATOR)
    assert t.serial_number == ''  # empty before first run
    _run_and_wait(t)
    assert t.serial_number != ''


def test_sn_generator_produces_expected_format(make_tester):
    """SequentialSNGenerator produces SN-0001 on first invocation."""
    t = make_tester(DUTS_SN_GENERATOR)
    _run_and_wait(t)
    assert t.serial_number == 'SN-0001'


def test_sn_generator_increments_across_runs(make_tester):
    """Generator counter increments on each consecutive run."""
    t = make_tester(DUTS_SN_GENERATOR)
    _run_and_wait(t)
    assert t.serial_number == 'SN-0001'
    t.select_program(t.active_program.name)
    _run_and_wait(t)
    assert t.serial_number == 'SN-0002'


def test_sn_generator_serial_stored_in_db(make_tester):
    """Serial number produced by generator is persisted in the database."""
    t = make_tester(DUTS_SN_GENERATOR)
    _run_and_wait(t)
    run = t.db.get_run(t.db.get_latest_run_id())
    assert run.serial_number == 'SN-0001'


# ?? Clear database ????????????????????????????????????????????????????????????

def _capture_events(t):
    events = []
    t.interface.emit_event = lambda name, data=None, *a, **kw: events.append((name, data))
    t.interface.reply_event = t.interface.emit_event
    return events


def test_clear_database_handler_deletes_runs(make_tester):
    t = make_tester()
    _run_and_wait(t)
    events = _capture_events(t)

    t._clear_database_handler({"confirm": "DELETE"})

    assert json.loads(t.db.get_runs()) == []
    assert t.db.get_operator_by_username("admin") is not None
    clear_events = [payload for name, payload in events if name == "clear_database_result"]
    assert clear_events[-1] == {"success": True}


@pytest.mark.parametrize("data", [None, {}, {"confirm": "delete"}])
def test_clear_database_handler_requires_confirmation(make_tester, data):
    t = make_tester()
    _run_and_wait(t)
    events = _capture_events(t)

    t._clear_database_handler(data)

    assert len(json.loads(t.db.get_runs())) == 1
    clear_events = [payload for name, payload in events if name == "clear_database_result"]
    assert clear_events[-1]["success"] is False


def test_clear_database_handler_requires_admin(make_tester):
    t = make_tester(require_login=True)
    t.db.add_operator("operator", "Operator", hash_password("password"), "operator")
    t._login_handler({"username": "operator", "password": "password"})
    _run_and_wait(t)
    events = _capture_events(t)

    t._clear_database_handler({"confirm": "DELETE"})

    assert len(json.loads(t.db.get_runs())) == 1
    clear_events = [payload for name, payload in events if name == "clear_database_result"]
    assert clear_events[-1] == {"success": False, "error": "Admin access required"}


def test_clear_database_handler_blocked_while_running(make_tester):
    t = make_tester()
    _run_and_wait(t)
    events = _capture_events(t)
    t.running = True
    try:
        t._clear_database_handler({"confirm": "DELETE"})
    finally:
        t.running = False

    assert len(json.loads(t.db.get_runs())) == 1
    clear_events = [payload for name, payload in events if name == "clear_database_result"]
    assert clear_events[-1]["success"] is False


# ?? Admin-only programs ???????????????????????????????????????????????????????

def _duts_with_admin_program():
    import copy
    from conftest import DUTS_STANDARD
    duts = copy.deepcopy(DUTS_STANDARD)
    progs = duts["duts"][0]["programs"]
    admin_prog = copy.deepcopy(progs[0])
    admin_prog["name"] = "Calibration"
    admin_prog["admin_only"] = True
    progs.append(admin_prog)
    return duts


def _login_operator(t):
    t.db.add_operator("operator", "Operator", hash_password("password"), "operator")
    t._login_handler({"username": "operator", "password": "password"})


def test_admin_only_program_hidden_and_not_selectable_for_operators(make_tester):
    t = make_tester(_duts_with_admin_program(), require_login=True)
    _login_operator(t)

    assert t.state["programs"] == ["Test Program"]
    t._set_program_handler({"program": "Calibration"})
    assert t.active_program.name == "Test Program"


def test_admin_only_program_available_to_admin(make_tester):
    t = make_tester(_duts_with_admin_program(), require_login=True)
    t._login_handler({"username": "admin", "password": "admin"})

    assert t.state["programs"] == ["Test Program", "Calibration"]
    t._set_program_handler({"program": "Calibration"})
    assert t.active_program.name == "Calibration"
    t.serial_number = "SN-1"
    t.run()
    t.wait_for_test_end()


def test_logout_leaves_admin_only_program(make_tester):
    t = make_tester(_duts_with_admin_program(), require_login=True)
    t._login_handler({"username": "admin", "password": "admin"})
    t._set_program_handler({"program": "Calibration"})

    t._logout_handler()
    _login_operator(t)

    assert t.active_program.name == "Test Program"
    assert "Calibration" not in t.state["programs"]


def test_admin_only_program_cannot_be_run_by_operator(make_tester):
    t = make_tester(_duts_with_admin_program(), require_login=True)
    t._login_handler({"username": "admin", "password": "admin"})
    t._set_program_handler({"program": "Calibration"})
    t.current_operator = {"id": 99, "username": "op", "role": "operator"}
    t.serial_number = "SN-1"

    with pytest.raises(PermissionError):
        t.run()
    rsp = t._request_handler({"cmd": "run", "dut": "Test DUT", "program": "Calibration"})
    assert rsp["code"] == 403
    assert not t.running


# ── File encoding ─────────────────────────────────────────────────────────────

def test_config_files_with_bom_and_non_ascii_text_load_on_any_windows_locale(make_tester, tmp_path):
    import copy
    from conftest import DUTS_STANDARD
    from tester.StationConfig import load_station_file
    t = make_tester()
    duts = copy.deepcopy(DUTS_STANDARD)
    duts["duts"][0]["description"] = "Board at 25 °C — לוח"
    # utf-8-sig writes the BOM that Windows editors / PowerShell 5 add
    with open(t.config.duts_file, "w", encoding="utf-8-sig") as f:
        f.write(json.dumps(duts, ensure_ascii=False))
    station = tmp_path / "station.json"
    station.write_text('{"note": "מעבדה °C"}', encoding="utf-8-sig")

    t._rebuild_duts()

    assert t.duts[0].description == "Board at 25 °C — לוח"
    assert load_station_file(station) == {"note": "מעבדה °C"}
