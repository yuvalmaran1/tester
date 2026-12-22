"""RunExecutorMixin — test execution logic extracted from Tester.

Contains all methods responsible for running a test program:
  - Test statistics tracking (_reset_stats, _test_done)
  - Per-testsuite execution (_execute_testsuite)
  - Run lifecycle (run, _run, wait_for_test_end)
  - Low-level thread helpers (_get_run_thread_id, _ctype_async_raise)
  - Run object construction (_create_run)
  - Skip-state tracking (_store_original_skip_states, _track_program_modifications)
"""

import copy
import ctypes
import threading
import time
from threading import Thread
from datetime import datetime

from .TestResult import TestResult
from .TestSuite import TestSuite
from .TestLogger import TestLogger
from .TestRun import TestRun
from .TesterIf import TesterRequest
from .TestUtil import AbortRunException, TestAttachment
from .TestCase import TestCase


class RunExecutorMixin:
    """Mixin providing test run execution for Tester.

    Expects the host class to supply the following attributes on self:
    db, active_test, abort_run, failure_stop, running, test_run, active_program,
    active_dut, dut_setup, dut_cleanup, logger, attachment, metadata, run_attr,
    state, original_skip_states, interface, test_stats, abort_reason, aborted_by.
    """

    def _reset_stats(self, total=0):
        self.test_stats = {
            "total": total,
            "done": 0,
            TestResult.TestEval.PASS.name: 0,
            TestResult.TestEval.FAIL.name: 0,
            TestResult.TestEval.ERROR.name: 0,
            TestResult.TestEval.SKIPPED.name: 0,
            TestResult.TestEval.INFOONLY.name: 0,
            TestResult.TestEval.ABORTED.name: 0
        }

    def _test_done(self, result):
        self.test_stats['done'] += 1
        self.test_stats[result.name] += 1

    RETRY_ON = (TestResult.TestEval.FAIL, TestResult.TestEval.ERROR)

    def _execute_test_case(self, test_case: TestCase):
        """Execute a test case, retrying it automatically after FAIL/ERROR when ``retry`` is set."""
        attempts = 1 + test_case.config.retry
        attempt = 1
        while True:
            self._execute_test_case_once(test_case)
            if (attempt >= attempts or self.abort_run
                    or test_case.result.result not in self.RETRY_ON):
                break
            attempt += 1
            self.logger.warning(f"Test '{test_case.config.name}' {test_case.result.result.name} — "
                                f"retrying (attempt {attempt} of {attempts})")
            if not self._retry_wait(test_case.config.retry_delay):
                break
            self._reset_result(test_case.result)
        if attempt > 1:
            passed = test_case.result.result not in self.RETRY_ON
            self._append_comment(test_case.result, f"Passed on attempt {attempt} of {attempts}"
                                 if passed else f"Failed after {attempt} attempts")
        self._check_abort_on_failure(test_case)

    def _execute_test_case_once(self, test_case: TestCase):
        """Execute user-provided test code without allowing it to escape the run."""
        try:
            test_case.execute(self.run_data)
        except BaseException as exc:
            test_case.result.date = datetime.now(tz=None)
            test_case.result.comment = str(exc)
            test_case.result.result = TestResult.TestEval.ERROR
            self.logger.error(f"Test '{test_case.config.name}' escaped execution protection: {exc}")
            self.record_exception('test', f"{type(exc).__name__}: {exc}")
        self._apply_reference_check(test_case)

    @staticmethod
    def _reset_result(result: TestResult):
        result.value = None
        result.result = TestResult.TestEval.UNKNOWN
        result.comment = ''
        result.plot_data = {}

    @staticmethod
    def _append_comment(result: TestResult, text: str):
        result.comment = f"{result.comment} | {text}" if result.comment else text

    def _retry_wait(self, delay: float) -> bool:
        """Sleep before a retry; returns False when the run was aborted meanwhile."""
        end = time.monotonic() + max(0.0, delay)
        while not self.abort_run and time.monotonic() < end:
            time.sleep(min(0.1, end - time.monotonic()))
        return not self.abort_run

    # ── reference (golden) units ─────────────────────────────────────────────

    def _reference_unit_for_run(self, serial_number: str):
        """The registered reference unit this run compares against, or None.

        Only verification programs compare against reference units. When reference
        units are declared for the active DUT, a verification program only runs on
        one of them (:class:`ReferenceUnitError` otherwise).
        """
        from .ReferenceUnits import ReferenceUnitError, find_unit, units_for_dut
        if self.active_program is None or self.active_program.kind != 'verification':
            return None
        dut = self.active_dut.name
        units = units_for_dut(getattr(self, 'reference_units', []), dut)
        if not units:
            return None
        unit = find_unit(units, dut, serial_number)
        if unit is None:
            known = ', '.join(u.serial_number for u in units)
            raise ReferenceUnitError(
                f"'{serial_number or '(no serial number)'}' is not a registered reference unit for "
                f"DUT '{dut}' (registered: {known})")
        return unit

    def _start_reference_checks(self) -> None:
        """Pick the reference unit for this run and start its record in ``runs.reference``."""
        self._reference_unit = None
        self.test_run.reference = {}
        unit = self._reference_unit_for_run(self.serial_number)
        if unit is None:
            return
        self._reference_unit = unit
        self.test_run.reference = {
            'serial_number': unit.serial_number, 'name': unit.name, 'dut': unit.dut,
            'checks': [], 'failed': 0, 'not_run': [],
        }
        self._update_reference_not_run()
        self.logger.info(f"Reference unit '{unit.label}': {len(unit.references)} reference value(s) "
                         f"compared in addition to the test limits")

    def _apply_reference_check(self, test_case: TestCase) -> None:
        """Compare a just-executed test result with the reference unit's value, if it has one."""
        unit = getattr(self, '_reference_unit', None)
        result = getattr(test_case, 'result', None)
        if unit is None or result is None or getattr(result, 'role', 'testcase') != 'testcase' \
                or self.test_run is None:
            return
        from .ReferenceUnits import check_result
        ref = unit.reference_for(result.suite, result.name)
        if ref is None:
            return
        rec = check_result(ref, result)
        if rec is None:
            return
        info = self.test_run.reference
        checks = [c for c in info.get('checks', [])
                  if not (c['suite'] == rec['suite'] and c['test'] == rec['test'])]
        checks.append(rec)
        info['checks'] = checks
        info['failed'] = sum(1 for c in checks if not c['ok'])
        self._update_reference_not_run()
        if not rec['ok']:
            self.logger.warning(f"Reference check failed for '{result.name}': {result.comment}")

    def _update_reference_not_run(self) -> None:
        unit = getattr(self, '_reference_unit', None)
        if unit is None:
            return
        info = self.test_run.reference
        done = {(c['suite'], c['test']) for c in info.get('checks', [])}
        info['not_run'] = [
            {'suite': r.suite, 'test': r.test} for r in unit.references
            if not any(r.matches(s, t) for s, t in done)
        ]

    def _record_result(self, result: TestResult, run_id):
        """Persist a result, or hold it back while a suite/program attempt may still be retried."""
        if getattr(self, '_pending_results', None) is not None:
            self._pending_results.append(result)
        else:
            self.db.append_result(result, run_id)

    def _execute_with_retry(self, scope: str, retry: int, delay: float, results, body):
        """Run ``body`` and re-run it after a FAIL/ERROR in ``results`` (up to ``retry`` times).

        Results are only persisted for the final attempt; live statistics are rolled
        back before each new attempt.
        """
        if retry <= 0:
            return body()
        attempts = 1 + retry
        outer = getattr(self, '_pending_results', None)
        stats, active_test, failure_stop = copy.deepcopy(self.test_stats), self.active_test, self.failure_stop
        attempt = 1
        while True:
            self._pending_results = []
            body()
            pending = self._pending_results
            failed = any(r.result in self.RETRY_ON for r in results)
            if attempt >= attempts or self.abort_run or not failed:
                break
            attempt += 1
            self.logger.warning(f"{scope} failed — retrying (attempt {attempt} of {attempts})")
            if not self._retry_wait(delay):
                break
            self.test_stats = copy.deepcopy(stats)
            self.active_test = active_test
            self.failure_stop = failure_stop
            for r in results:
                self._reset_result(r)
            self._update_run()
            self._update_tester()
        if attempt > 1:
            for r in results:
                self._append_comment(r, f"{scope} attempt {attempt} of {attempts}")
        self._pending_results = outer
        for r in pending:
            self._record_result(r, self.test_run.run_id)

    def _check_abort_on_failure(self, test_case: TestCase):
        """Stop the run (cleanups still execute) when an ``abortonfailure`` test fails or errors."""
        if (test_case.config.abortonfailure and self.failure_stop is None
                and test_case.result.result in (TestResult.TestEval.FAIL, TestResult.TestEval.ERROR)):
            self.failure_stop = test_case.config.name
            self.logger.warning(f"Test '{test_case.config.name}' {test_case.result.result.name} "
                                f"with abortonfailure set — skipping remaining tests")

    def _skip_after_failure_stop(self, test_case: TestCase):
        test_case.skip()
        if self.failure_stop is not None and not test_case.config.skip:
            test_case.result.comment = f"Run stopped after '{self.failure_stop}' failed"

    def _execute_testsuite(self, ts: TestSuite, run_id, skip_suite: bool = False):
        results = ([ts.setup.result] if ts.setup else []) + [tc.result for tc in ts.testcases] \
            + ([ts.cleanup.result] if ts.cleanup else [])
        retry = 0 if skip_suite else ts.retry
        self._execute_with_retry(f"Suite '{ts.name}'", retry, ts.retry_delay, results,
                                 lambda: self._execute_testsuite_once(ts, run_id, skip_suite))

    def _execute_testsuite_once(self, ts: TestSuite, run_id, skip_suite: bool = False):
        skip_testcases = False
        self._update_status(f"Executing Test Suite '{ts.name}'")
        if ts.setup:
            self._update_status(f"Executing Test Case '{ts.setup.config.name}'")
            if skip_suite or ts.setup.config.skip:
                self._skip_after_failure_stop(ts.setup)
                # Add comment if skipped due to user modification
                if hasattr(self, 'original_skip_states'):
                    test_id = f"{ts.name}_setup"
                    original_skip = self.original_skip_states.get(test_id, False)
                    if not original_skip and ts.setup.config.skip:
                        if ts.setup.result.comment:
                            ts.setup.result.comment += " | Skipped by user"
                        else:
                            ts.setup.result.comment = "Skipped by user"
            else:
                self._execute_test_case(ts.setup)
                skip_testcases = ts.setup.result.result != TestResult.TestEval.PASS
                self._check_test_abort(ts.setup)
            self._record_result(ts.setup.result, run_id)
            self._update_run()
            self._test_done(ts.setup.result.result)
            self.active_test += 1
            self.logger.info(f"Test '{ts.setup.config.name}' complete. Result: {ts.setup.result.result.name}")

        for tc in ts.testcases:
            if self.abort_run or self.failure_stop is not None:
                skip_testcases = True
            if skip_testcases or skip_suite or tc.config.skip:
                self._update_status(f"Skipping Test Case '{tc.config.name}'")
                self._skip_after_failure_stop(tc)
                # Add comment if skipped due to user modification
                if hasattr(self, 'original_skip_states'):
                    test_id = f"{ts.name}_{tc.config.name}"
                    original_skip = self.original_skip_states.get(test_id, False)
                    if not original_skip and tc.config.skip:
                        if tc.result.comment:
                            tc.result.comment += " | Skipped by user"
                        else:
                            tc.result.comment = "Skipped by user"
            else:
                self._update_status(f"Executing Test Case '{tc.config.name}'")
                self._execute_test_case(tc)
                self._check_test_abort(tc)
            self._record_result(tc.result, run_id)
            self._update_run()
            self._test_done(tc.result.result)
            self.active_test += 1
            self.logger.info(f"Test '{tc.config.name}' complete. Result: {tc.result.result.name}")

        if ts.cleanup:
            self._update_status(f"Executing Test Case '{ts.cleanup.config.name}'")
            if skip_suite or ts.cleanup.config.skip:
                self._skip_after_failure_stop(ts.cleanup)
                # Add comment if skipped due to user modification
                if hasattr(self, 'original_skip_states'):
                    test_id = f"{ts.name}_cleanup"
                    original_skip = self.original_skip_states.get(test_id, False)
                    if not original_skip and ts.cleanup.config.skip:
                        if ts.cleanup.result.comment:
                            ts.cleanup.result.comment += " | Skipped by user"
                        else:
                            ts.cleanup.result.comment = "Skipped by user"
            else:
                self._execute_test_case(ts.cleanup)
            self._record_result(ts.cleanup.result, run_id)
            self._update_run()
            self._test_done(ts.cleanup.result.result)
            self.active_test += 1
            self.logger.info(f"Test '{ts.cleanup.config.name}' complete. Result: {ts.cleanup.result.result.name}")

    def run(self):
        if not self.active_dut or not self.active_program:
            raise ValueError("no program selected")

        with self._run_state_lock:
            if self.running:
                raise RuntimeError("Test already running")

            if self.setup_required or self.station_busy:
                raise RuntimeError(f"tester not ready: {self.not_ready_message()}")

            if getattr(self, '_manual_busy_count', 0) > 0:
                raise RuntimeError("tester not ready: a manual control operation is in progress")

            if not self._program_allowed(self.active_program):
                raise PermissionError(
                    f"program '{self.active_program.name}' can only be run by an administrator")

            if self.active_program.needs_serial_input and not self.serial_number:
                raise ValueError("serial number is required")

            if self.active_program.sn_generator is None:
                self._reference_unit_for_run(self.serial_number)

            self._check_station_faults_for_run()
            self._check_calibrations_for_run()

            self.running = True
        self.abort_run = False
        self.abort_reason = ''
        self.aborted_by = ''
        self.failure_stop = None

        self._run_operator = self.current_operator      # the run thread acts for whoever started it
        self.run_thread = Thread(target=self._run, daemon=True)
        self.run_thread.start()

    def _get_run_thread_id(self) -> int:
        for id, thread in threading._active.items():
            if thread is self.run_thread:
                return id

    @staticmethod
    def _ctype_async_raise(target_tid, exception):
        ret = ctypes.pythonapi.PyThreadState_SetAsyncExc(ctypes.c_long(target_tid), ctypes.py_object(exception))
        if ret == 0:
            raise ValueError("Invalid thread ID")
        elif ret > 1:
            ctypes.pythonapi.PyThreadState_SetAsyncExc(target_tid, 0)
            raise SystemError("PyThreadState_SetAsyncExc failed")

    def wait_for_test_end(self):
        if self.running:
            self.run_thread.join()

    def _run(self):
        try:
            self._run_impl()
        except BaseException as exc:
            self.logger.error(f"Unhandled run exception: {exc}")
            self.record_exception('run', f"{type(exc).__name__}: {exc}")
            if self.test_run and self.test_run.start_date:
                if self.test_run.end_date is None:
                    self.test_run.end()
                self.test_run.result = TestResult.TestEval.ERROR
                self.test_run.abort_reason = self.abort_reason or f"Unhandled exception: {exc}"
                self.test_run.aborted_by = self.aborted_by
                if self.test_run.run_id is not None:
                    try:
                        self.db.update_run_end(self.test_run)
                    except Exception as db_exc:
                        self.logger.error(f"Failed to persist run failure: {db_exc}")
        finally:
            self.run_data = None
            self.running = False
            self.status_str = "Idle"
            self.active_test = -1
            self.dialog.close()
            self.attachment.set_run(None)
            self.metadata.set_run(None)
            self._run_calibration_override = None
            self._reference_unit = None
            try:
                self.refresh_calibrations(emit=False)
            except Exception as cal_exc:
                self.logger.error(f"Failed to re-evaluate calibrations: {cal_exc}")
            try:
                self._sample_health_gauges()
            except Exception:
                pass
            try:
                self._update_tester()
            except Exception as state_exc:
                self.logger.error(f"Failed to publish final run state: {state_exc}")

    def _run_impl(self):
        self.interface.emit_event(TesterRequest.LogClear.value)
        self.select_program(self.active_program.name, reset_attr=False)
        self._timer_update()
        self.logger.start_run(self.test_run.log)
        self.state['log'] = self.test_run.log
        self.attachment.set_run(self.test_run)

        self._reset_stats(total=len(self.test_run.test_results))
        self.active_test = 0
        self.run_data = {}
        op = self.current_operator or {}
        self.test_run.operator = op.get('display_name') or op.get('username', '')

        # If the active program has an SN generator, execute it and read the value
        if self.active_program.sn_generator is not None:
            try:
                tc = self.active_program.sn_generator
                self._execute_test_case(tc)
                if tc.result.result == TestResult.TestEval.ERROR:
                    raise RuntimeError(tc.result.comment or "serial number generator failed")
                self.serial_number = str(tc.result.value)
                self.logger.info(f"Generated serial number: {self.serial_number}")
                self._update_tester()
            except Exception as exc:
                self.logger.error(f"Serial number generator failed: {exc}")

        self.test_run.serial_number = self.serial_number
        self._start_reference_checks()
        self.test_run.config_hash = self.config_hash
        self.test_run.station_config_hash = self.station_config_hash
        self.test_run.station_id = self.station_id
        for key, value in self.environment_info().items():
            setattr(self.test_run, key, value)
        lock_state = self._evaluate_station_lock(record_drift=True)
        is_demo = bool(getattr(self, 'demo_mode', False))
        self.test_run.lock_status = 'demo' if is_demo else lock_state.get('status', 'unlocked')
        self.test_run.lock_details = {
            'locked_by': lock_state.get('locked_by', ''),
            'locked_at': lock_state.get('locked_at', ''),
            'note': lock_state.get('note', ''),
            'deviations': lock_state.get('deviations', []),
            'manifest_hash': lock_state.get('manifest_hash', ''),
        }
        self.metadata.set_run(self.test_run)
        sw = self.software_snapshot()
        self.test_run.software = {k: sw.get(k) for k in ('state', 'version', 'release_hash', 'deviations')}
        self._record_run_calibrations(self.test_run)
        cfg = getattr(self, 'config', None)
        st_cfg = getattr(self, 'station_config', None)
        duts_cfg = getattr(self, 'duts_configuration', None) or {}
        active_cfg = getattr(self, 'active_configuration', None) or {}
        dut_pn = getattr(self.active_dut, 'part_number', '') or getattr(self.active_dut, 'product_id', '')
        dut_rev = getattr(self.active_dut, 'revision', '') or ''
        cfg_name = (
            (active_cfg.get('name') or '').strip()
            or (duts_cfg.get('name') or '').strip()
            or (getattr(cfg, 'config_name', None) or '')
        )
        cfg_pn = (
            (active_cfg.get('part_number') or '').strip()
            or (duts_cfg.get('part_number') or '').strip()
            or (getattr(cfg, 'config_part_number', None) or '')
        )
        cfg_rev = (
            (active_cfg.get('revision') or '').strip()
            or (duts_cfg.get('revision') or '').strip()
            or (getattr(cfg, 'config_revision', None) or '')
        )
        # Expose controlled DUT & configuration identity to every test case via run_data
        self.run_data.update({
            'dut_part_number': dut_pn,
            'dut_revision': dut_rev,
            'config_name': cfg_name,
            'config_part_number': cfg_pn,
            'config_revision': cfg_rev,
            'demo_mode': is_demo,
        })
        report_info = {
            'company_name': getattr(cfg, 'company_name', None) or '',
            'dut_revision': dut_rev,
            'tester_part_number': (
                (getattr(st_cfg, 'station_part_number', '') or '').strip()
                or (getattr(cfg, 'tester_part_number', None) or '')
            ),
            'tester_revision': (
                (getattr(st_cfg, 'station_revision', '') or '').strip()
                or (getattr(cfg, 'tester_revision', None) or '')
            ),
            'station_serial_number': (getattr(st_cfg, 'station_serial_number', '') or '').strip(),
            'tester_sw_name': getattr(cfg, 'tester_sw_name', None) or '',
            'tester_sw_part_number': getattr(cfg, 'tester_sw_part_number', None) or '',
            'tester_sw_revision': getattr(cfg, 'tester_sw_revision', None) or '',
            'config_name': cfg_name,
            'config_part_number': cfg_pn,
            'config_revision': cfg_rev,
            'report_form_version': getattr(cfg, 'report_form_version', None) or '',
            'corporate_classification': getattr(cfg, 'corporate_classification', None) or '',
            'security_classification': getattr(cfg, 'security_classification', None) or '',
            'report_footer': getattr(cfg, 'report_footer', None) or '',
        }
        report_info = {k: v for k, v in report_info.items() if v}
        if is_demo:
            report_info['demo_mode'] = True
        if report_info:
            self.test_run.metadata['_report_info'] = report_info
        self.test_run.start()
        run_id = self.db.append_run(self.test_run)
        self.test_run.run_id = run_id
        self._update_run()
        self._pending_results = None

        self.logger.info(f"Starting Program '{self.active_program.name}'. RunID: {run_id}")
        self.logger.info(f"Station: {self.test_run.station_id}")
        if lock_state.get('status') == 'drifted':
            self.logger.warning(
                "STATION CONFIGURATION DEVIATION — results are NOT valid for DUT acceptance: "
                + "; ".join(lock_state.get('deviations', []))
            )
        elif lock_state.get('status') == 'unlocked':
            self.logger.warning("Station is UNLOCKED — results are not valid for DUT acceptance")
        if self.serial_number:
            self.logger.info(f"Serial number: {self.serial_number}")
        self.logger.info(f"Config hash: {self.config_hash[:12]}…")
        self.logger.info(f"Station config hash: {self.station_config_hash[:12]}…")

        program = self.active_program
        run_data_before = dict(self.run_data)
        self._execute_with_retry(f"Program '{program.name}'", program.retry, program.retry_delay,
                                 list(self.test_run.test_results),
                                 lambda: self._execute_program_once(run_id, run_data_before))

        self.run_data = None
        self.running = False
        self.test_run.end()
        if not self.abort_reason and self.failure_stop is not None:
            self.abort_reason = f"Stopped after '{self.failure_stop}' failed (abortonfailure)"
        self.test_run.abort_reason = self.abort_reason
        self.test_run.aborted_by = self.aborted_by
        self._track_program_modifications()
        self._update_status("Idle")
        self.active_test = -1
        self._update_tester()
        self.logger.info(f"Program '{self.active_program.name}' done. RunID: {run_id}. Result: {self.test_run.result.name}")
        self.logger.stop_run()
        self.db.update_run_end(self.test_run)
        if getattr(self.test_run, 'run_kind', 'production') != 'production':
            kind = self.test_run.run_kind
            kind_label = {'calibration': 'Calibration', 'self_test': 'Self-test', 'verification': 'Verification'}.get(kind, kind)
            result_name = self.test_run.result.name
            self.db.append_maintenance_operation(
                station_id=self.station_id,
                operator=self.test_run.operator or '',
                event_type='maintenance_run',
                summary=f"{kind_label} run #{self.test_run.run_id}: {result_name}",
                details={
                    'kind': kind,
                    'dut': self.test_run.dut,
                    'program': self.test_run.program,
                    'result': result_name,
                    'run_id': self.test_run.run_id,
                },
                category=kind_label,
                result=result_name,
                run_id=self.test_run.run_id,
            )
        self.attachment.set_run(None)
        self.metadata.set_run(None)

    def _check_test_abort(self, test_case: TestCase):
        """Stop the run when a test ended ABORTED, recording which test aborted it."""
        if test_case.result.result != TestResult.TestEval.ABORTED:
            return
        if not self.abort_reason:
            comment = test_case.result.comment
            self.abort_reason = f"Aborted by test '{test_case.config.name}'" + (f": {comment}" if comment else '')
        self.abort_run = True

    def _execute_program_once(self, run_id, run_data_before):
        """One attempt of the whole program: DUT setup, all suites, DUT cleanup."""
        self.run_data = dict(run_data_before)
        skip_all = False
        self._update_status(f"Executing {self.active_dut.name} Setup")
        if self.dut_setup:
            self._update_status(f"Executing Test Case '{self.dut_setup.config.name}'")
            self._execute_test_case(self.dut_setup)
            skip_all = self.dut_setup.result.result != TestResult.TestEval.PASS
            self._check_test_abort(self.dut_setup)
            self._record_result(self.dut_setup.result, run_id)
            self._update_run()
            self._test_done(self.dut_setup.result.result)
            self.active_test += 1
            self.logger.info(f"Test '{self.dut_setup.config.name}' complete. Result: {self.dut_setup.result.result.name}")
        for ts in self.active_program.testsuites:
            if self.abort_run or self.failure_stop is not None:
                skip_all = True
            self._execute_testsuite(ts, run_id, skip_all)

        self._update_status(f"Executing {self.active_dut.name} Cleanup")
        if self.dut_cleanup:
            self._update_status(f"Executing Test Case '{self.dut_cleanup.config.name}'")
            self._execute_test_case(self.dut_cleanup)
            self._record_result(self.dut_cleanup.result, run_id)
            self._update_run()
            self._test_done(self.dut_cleanup.result.result)
            self.active_test += 1
            self.logger.info(f"Test '{self.dut_cleanup.config.name}' complete. Result: {self.dut_cleanup.result.result.name}")

    def _create_run(self):
        tester_info = {
            'name': self.name,
            'version': self.version
        }
        dut_info = {
            'name': self.active_dut.name,
            'description': self.active_dut.description,
            'product_id': self.active_dut.product_id,
            'image': self.active_dut.image,
        }
        # Extract program attributes from run_attr (which includes user modifications).
        # Program attributes = run_attr but exclude DUT-only attributes
        # (keys that exist in DUT but not in original program and have same value).
        program_attr = {}
        for key, value in self.run_attr.items():
            if key in self.active_program.attr:
                program_attr[key] = value
            elif key not in self.active_dut.attr:
                program_attr[key] = value
            elif self.run_attr.get(key) != self.active_dut.attr.get(key):
                program_attr[key] = value
        program_info = {
            'name': self.active_program.name,
            'description': self.active_program.description,
            'attr': program_attr,
            'kind': self.active_program.kind,
        }
        self.test_run = TestRun(tester_info, dut_info, program_info)

        self._store_original_skip_states()

        if self.dut_setup:
            self.dut_setup.config.attr = self.dut_setup.config.attr | self.run_attr
            self.test_run.append_result(self.dut_setup.result)

        for ts in self.active_program.testsuites:
            if ts.setup:
                ts.setup.config.attr = ts.setup.config.attr | self.run_attr
                self.test_run.append_result(ts.setup.result)
            for tc in ts.testcases:
                tc.config.attr = tc.config.attr | self.run_attr
                self.test_run.append_result(tc.result)
            if ts.cleanup:
                ts.cleanup.config.attr = ts.cleanup.config.attr | self.run_attr
                self.test_run.append_result(ts.cleanup.result)

        if self.dut_cleanup:
            self.dut_cleanup.config.attr = self.dut_cleanup.config.attr | self.run_attr
            self.test_run.append_result(self.dut_cleanup.result)

        self._update_run()

    def _store_original_skip_states(self):
        self.original_skip_states = {}
        original_program = next((p for p in self.active_dut.programs if p.name == self.active_program.name), None)
        if not original_program:
            return
        for ts in original_program.testsuites:
            if ts.setup:
                self.original_skip_states[f"{ts.name}_setup"] = ts.setup.config.skip
            for tc in ts.testcases:
                self.original_skip_states[f"{ts.name}_{tc.config.name}"] = tc.config.skip
            if ts.cleanup:
                self.original_skip_states[f"{ts.name}_cleanup"] = ts.cleanup.config.skip

    def _track_program_modifications(self):
        if not hasattr(self, 'original_skip_states'):
            return
        modifications = []
        for ts in self.active_program.testsuites:
            if ts.setup:
                test_id = f"{ts.name}_setup"
                original_skip = self.original_skip_states.get(test_id, False)
                final_skip = ts.setup.config.skip
                if original_skip != final_skip:
                    modifications.append({
                        'test_id': test_id,
                        'test_name': ts.setup.config.name,
                        'suite': ts.name,
                        'type': 'setup',
                        'original_skip': original_skip,
                        'final_skip': final_skip,
                        'action': 'disabled' if final_skip else 'enabled'
                    })
            for tc in ts.testcases:
                test_id = f"{ts.name}_{tc.config.name}"
                original_skip = self.original_skip_states.get(test_id, False)
                final_skip = tc.config.skip
                if original_skip != final_skip:
                    modifications.append({
                        'test_id': test_id,
                        'test_name': tc.config.name,
                        'suite': ts.name,
                        'type': 'testcase',
                        'original_skip': original_skip,
                        'final_skip': final_skip,
                        'action': 'disabled' if final_skip else 'enabled'
                    })
            if ts.cleanup:
                test_id = f"{ts.name}_cleanup"
                original_skip = self.original_skip_states.get(test_id, False)
                final_skip = ts.cleanup.config.skip
                if original_skip != final_skip:
                    modifications.append({
                        'test_id': test_id,
                        'test_name': ts.cleanup.config.name,
                        'suite': ts.name,
                        'type': 'cleanup',
                        'original_skip': original_skip,
                        'final_skip': final_skip,
                        'action': 'disabled' if final_skip else 'enabled'
                    })
        self.test_run.program_modified = len(modifications) > 0
