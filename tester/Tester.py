from contextlib import contextmanager
from contextvars import ContextVar
import dataclasses
import hashlib
import platform
import socket
import traceback
import pathlib
import copy
import pyjson5 as json
import os
import ctypes
import threading
from threading import Lock, RLock, Thread
from datetime import datetime, timedelta
from importlib.metadata import PackageNotFoundError, version
from abc import ABC, abstractmethod, ABCMeta
from flask import has_request_context, request
from .TestDB import TestDB
from .TestProgram import TestProgram
from .TestResult import TestResult
from .TestReport import TestReport
from .TesterIf import TesterIf, TesterRequest
from .TesterConfig import TesterConfig
from .StationConfig import (
    StationConfig, load_station_file, merge_station_values, serialize_station_config,
    station_file_hash, station_form_values, station_schema, validation_errors,
    write_station_file,
)
from .ManualControl import ManualControl
from .StationLock import (
    compute_manifest, diff_dicts, diff_manifests, evaluate_lock, manifest_hash,
)
from .UpstreamSync import UpstreamSyncManager
from pydantic import ValidationError
from .TestCase import TestCase
from .TestLogger import TestLogger
from .TestUtil import AbortRunException, TestDialog, TestAttachment, RunMetadata
from .Dut import Dut
from .DutConfig import (
    discover_test_classes, file_hash, load_dut_config, restore_backups, uses_json5,
    validate_dut_config, write_dut_config,
)
from .RunExecutor import RunExecutorMixin
from .StateManager import StateManagerMixin
from .AnalysisManager import AnalysisMixin
from .CalibrationManager import CalibrationMixin
from .StationHealth import HealthMixin, parse_downtime_reasons
from .Calibration import CalibrationRequiredError, parse_calibrations
from .ReferenceUnits import ReferenceUnitError, parse_reference_units
from . import Maintenance
from .Operator import hash_password, verify_password
from .manual import MANUAL_FILE
from .paths import app_path

#: ``(operator,)`` while a state event is built for one particular client (``Tester._acting_as``).
_acting_operator: ContextVar[tuple | None] = ContextVar('tester_acting_operator', default=None)
_REQUESTER = object()


class Tester(RunExecutorMixin, StateManagerMixin, CalibrationMixin, HealthMixin, AnalysisMixin, ABC):
    __metaclass__ = ABCMeta
    DEFAULT_REPORT_PATH = './report.html'
    ADMIN_DEFAULT_SERIAL_NUMBER = '0000'

    def __init__(self, config: TesterConfig) -> None:
        super().__init__()
        self.db = TestDB(config.db_config)
        self.name = config.name
        self.description = config.description
        self.version: str = config.version
        self.config = config
        Tester._active_instance = self
        self.dialog = TestDialog()
        self.attachment = TestAttachment()
        self.metadata = RunMetadata()
        self.logger = TestLogger(name=self.name, dirname=config.log_dir)
        self._started_at = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        self.logger.info(f'Starting Tester {self.name}')

        self.station_cls = config.station_config_class or StationConfig
        self.station_config: StationConfig = self.station_cls.model_construct()
        self.station_config_hash = ''
        self.station_busy = False
        self._run_state_lock = Lock()
        self._manual_controls: dict[str, ManualControl] = {}
        self._manual_busy_count = 0
        self._clear_setup()
        self.assets = None
        self._load_station_config()

        duts_doc = json.load(open(config.duts_file, 'r', encoding='utf-8-sig'))
        self.duts_configuration = duts_doc.get('configuration') or {}
        self.duts = self.populate_duts(duts_doc)
        self._finalize_interrupted_runs()
        self._init_calibrations(duts_doc)
        self.reference_units = parse_reference_units(duts_doc)
        self._reference_unit = None
        self._init_health(duts_doc)
        with open(config.duts_file, 'rb') as _f:
            self.config_hash = hashlib.sha256(_f.read()).hexdigest()
        self.duts_path = pathlib.Path(config.duts_file).parent.resolve()
        self.active_dut: Dut = None
        self.active_configuration: dict | None = None
        self.dut_setup: TestCase = None
        self.dut_cleanup: TestCase = None
        self.active_program: TestProgram = None
        self.test_run = None
        self.status_str = "Idle"
        self.running = False
        self._reset_stats()
        self.active_test = -1
        self.abort_run = False
        self.abort_reason = ''
        self.aborted_by = ''
        self.failure_stop = None  # name of the abortonfailure test that stopped the current run
        self.serial_number = ''
        self.run_thread = None
        self.current_operator = None  # see the property
        self._reload_lock = RLock()

        # Seed admin and resolve initial operator
        self._seed_admin()
        if not config.require_login:
            self.current_operator = self.db.get_operator_by_username('admin')
            if self.current_operator:
                # Strip password_hash for safety
                self.current_operator = {k: v for k, v in self.current_operator.items() if k != 'password_hash'}

        # interface
        self.interface = TesterIf(
            ssl_cert_file=config.ssl_cert_file,
            ssl_key_file=config.ssl_key_file,
        )
        self.interface.personalise_handler = self._personalise
        self.interface.is_authenticated_handler = self._is_authenticated
        self.interface.connect_handler = self._client_connected_handler
        self.interface.disconnect_handler = self._client_disconnected_handler
        self.interface.set_dut_handler = self._set_dut_handler
        self.interface.set_configuration_handler = self._set_configuration_handler
        self.interface.set_program_handler = self._set_program_handler
        self.interface.start_run_handler = self._start_run_handler
        self.interface.stop_run_handler = self._stop_run_handler
        self.interface.get_dut_image_handler = self._get_dut_image_handler
        self.interface.get_company_logo_handler = self._get_company_logo_handler
        self.interface.get_app_icon_handler = self._get_app_icon_handler
        self.interface.get_manual_handler = self._get_manual_handler
        self.interface.get_report_handler = self._get_report_handler
        self.interface.get_pdf_report_handler = self._get_pdf_report_handler
        self.interface.get_runs_handler = self._get_runs_handler
        self.interface.get_available_tests_handler = self._get_available_tests_handler
        self.interface.get_available_programs_handler = self._get_available_programs_handler
        self.interface.get_available_duts_handler = self._get_available_duts_handler
        self.interface.get_available_stations_handler = self._get_available_stations_handler
        self.interface.query_test_results_handler = self._query_test_results_handler
        self.interface.get_state_handler = self._get_state_handler
        self.interface.reload_handler = self._reload_handler
        self.interface.attr_handler = self._attr_handler
        self.interface.request_handler = self._request_handler
        self.interface.dialog_response_handler = self._dialog_response_handler
        self.interface.test_execute_state_handler = self._test_execute_state_handler
        self.interface.login_handler = self._login_handler
        self.interface.logout_handler = self._logout_handler
        self.interface.list_operators_handler = self._list_operators_handler
        self.interface.add_operator_handler = self._add_operator_handler
        self.interface.update_operator_handler = self._update_operator_handler
        self.interface.delete_operator_handler = self._delete_operator_handler
        self.interface.update_operator_password_handler = self._update_operator_password_handler
        self.interface.clear_database_handler = self._clear_database_handler
        self.interface.get_station_config_handler = self._get_station_config_handler
        self.interface.save_station_config_handler = self._save_station_config_handler
        self.interface.retry_init_handler = self._retry_init_handler
        self.interface.set_serial_handler = self._set_serial_handler
        self.interface.get_dut_config_handler = self._get_dut_config_handler
        self.interface.get_test_catalog_handler = self._get_test_catalog_handler
        self.interface.save_dut_config_handler = self._save_dut_config_handler
        self.interface.list_manual_controls_handler = self._list_manual_controls_handler
        self.interface.get_manual_control_handler = self._get_manual_control_handler
        self.interface.read_manual_control_handler = self._read_manual_control_handler
        self.interface.invoke_manual_action_handler = self._invoke_manual_action_handler
        self.interface.invoke_manual_console_handler = self._invoke_manual_console_handler
        self.interface.upload_manual_file_handler = self._upload_manual_file_handler
        self.interface.get_station_lock_handler = self._get_station_lock_handler
        self.interface.lock_station_handler = self._lock_station_handler
        self.interface.unlock_station_handler = self._unlock_station_handler
        self.interface.get_config_history_handler = self._get_config_history_handler
        self.interface.get_sync_status_handler = self._get_sync_status_handler
        self.interface.trigger_sync_handler = self._trigger_sync_handler
        self.interface.init_upstream_handler = self._init_upstream_handler
        self.interface.download_db_backup_handler = self._download_db_backup_handler
        self.interface.shutdown_app_handler = self._shutdown_app_handler
        self.interface.calibration_override_handler = self._calibration_override_handler
        self.interface.get_calibrations_handler = self._get_calibrations_handler
        self.interface.get_calibration_results_handler = self._get_calibration_results_handler
        self.interface.get_maintenance_log_handler = self._get_maintenance_log_handler
        self.interface.add_maintenance_entry_handler = self._add_maintenance_entry_handler
        self.interface.report_fault_handler = self._report_fault_handler
        self.interface.resolve_fault_handler = self._resolve_fault_handler
        self.interface.maintenance_report_handler = self._maintenance_report_handler
        self.interface.analysis_options_handler = self._analysis_options_handler
        self.interface.analysis_handler = self._analysis_handler
        self.interface.analysis_test_handler = self._analysis_test_handler
        self.interface.analysis_report_handler = self._analysis_report_handler
        self.interface.analysis_csv_handler = self._analysis_csv_handler
        self.interface.get_health_handler = self._get_health_handler
        self.interface.downtime_handler = self._downtime_handler
        self.upstream_sync = UpstreamSyncManager(self.db, self.station_config, self.station_id)
        if config.ui is True:
            self.upstream_sync.start_background()
        self.station_lock_state = None
        self._evaluate_station_lock(record_drift=True)
        self.refresh_calibrations(emit=False)
        self._generate_state()
        self.select_dut(next(iter(self.duts)).name)
        self.select_program(next(iter(self.active_dut.programs)).name)

        self._start_calibration_timer()
        if config.ui is True:
            self.interface.run()

    def _finalize_interrupted_runs(self) -> None:
        """Close runs left open by a power loss or crash, so they can be read, reported and synced."""
        try:
            for run_id in self.db.db.finalize_interrupted_runs(self.station_id):
                self.logger.warning(f"Run #{run_id} was interrupted before it ended; recorded as ABORTED")
        except Exception as exc:
            self.logger.error(f"Could not close interrupted runs: {exc}")

    def populate_duts(self, d):
        dut_list = []
        for dut in d['duts']:
            dut_list.append(Dut.from_dict(dut, self.assets, debug_reload=self.config.debug_reload))
        return dut_list

    def _program_allowed(self, program) -> bool:
        return not program.admin_only or self._is_admin()

    def select_program(self, program_name: str, reset_attr = True):
        if not self.active_dut:
            raise ValueError("No DUT selected")
        allowed = [p for p in self.active_dut.programs if self._program_allowed(p)] or self.active_dut.programs
        program = next((p for p in allowed if p.name == program_name), allowed[0])

        # Preserve user's checkbox states if we have an existing active_program
        user_skip_states = {}
        if hasattr(self, 'active_program') and self.active_program:
            for ts in self.active_program.testsuites:
                if ts.setup:
                    user_skip_states[f"{ts.name}_setup"] = ts.setup.config.skip
                for tc in ts.testcases:
                    user_skip_states[f"{ts.name}_{tc.config.name}"] = tc.config.skip
                if ts.cleanup:
                    user_skip_states[f"{ts.name}_cleanup"] = ts.cleanup.config.skip

        self.active_program = copy.deepcopy(program)
        # sn_generator is stateful (counter) — preserve the original instance
        # so state (e.g. sequential counter) is maintained across runs.
        self.active_program.sn_generator = program.sn_generator
        self.dut_setup = copy.deepcopy(self.active_dut.setup)
        self.dut_cleanup = copy.deepcopy(self.active_dut.cleanup)

        # Restore user's checkbox states
        for ts in self.active_program.testsuites:
            if ts.setup and f"{ts.name}_setup" in user_skip_states:
                ts.setup.config.skip = user_skip_states[f"{ts.name}_setup"]
            for tc in ts.testcases:
                if f"{ts.name}_{tc.config.name}" in user_skip_states:
                    tc.config.skip = user_skip_states[f"{ts.name}_{tc.config.name}"]
            if ts.cleanup and f"{ts.name}_cleanup" in user_skip_states:
                ts.cleanup.config.skip = user_skip_states[f"{ts.name}_cleanup"]

        if reset_attr:
            # Attribute precedence: DUT defaults < active DUT configuration < Program defaults
            config_attr = (self.active_configuration or {}).get('attr') or {}
            self.run_attr = self.active_dut.attr | config_attr | self.active_program.attr
            self._set_program_serial_default()
            self._update_tester(emit=False)
        self._create_run()
        self._reset_stats(total=len(self.test_run.test_results))
        self._update_program()
        self.logger.info(f"Selected program '{self.active_program.name}'")

    def select_configuration(self, config_name: str):
        if not self.active_dut:
            raise ValueError("No DUT selected")
        configs = getattr(self.active_dut, 'configurations', None) or []
        if not configs:
            self.active_configuration = None
            return
        match = next((c for c in configs if c.get('name') == config_name), None)
        if match is None:
            raise ValueError(f"Configuration '{config_name}' not found for DUT '{self.active_dut.name}'")
        self.active_configuration = match
        self._update_dut()
        if self.active_program:
            self.select_program(program_name=self.active_program.name)
        self.logger.info(f"Selected configuration '{match['name']}'")

    def select_dut(self, dut_name: str):
        program_name = self.active_program.name if self.active_program else None
        dut = next(d for d in self.duts if d.name == dut_name)
        self.active_dut = dut
        configs = getattr(dut, 'configurations', None) or []
        self.active_configuration = configs[0] if configs else None
        self._reset_stats()
        self._update_dut()
        self.logger.info(f"Selected DUT '{self.active_dut.name}'")
        self.select_program(program_name=program_name)

    def _client_connected_handler(self):
        self.interface.reply_event(TesterRequest.State.value, self.state)

    def _client_disconnected_handler(self):
        pass

    def _set_dut_handler(self, data):
        if not self._is_authenticated() or self.running:
            return
        if data.get('dut', None):
            self.select_dut(data.get('dut'))

    def _set_configuration_handler(self, data):
        if not self._is_authenticated() or self.running:
            return
        cfg_name = (data or {}).get('configuration')
        if cfg_name:
            self.select_configuration(cfg_name)

    def _set_program_handler(self, data):
        if not self._is_authenticated() or self.running:
            return
        if data.get('program', None):
            self.select_program(data.get('program'))

    def _start_run_handler(self):
        if not self._is_authenticated() or self.setup_required or self.station_busy:
            return
        try:
            self.run()
        except (PermissionError, Maintenance.StationFaultError, ReferenceUnitError) as e:
            self.logger.warning(f"Run refused: {e}")

    def _stop_run_handler(self):
        if self.running and not self.abort_run:
            op = self.current_operator or {}
            self.aborted_by = op.get('display_name') or op.get('username', '')
            self.abort_reason = 'Stopped by operator'
            self.abort_run = True
            if TestCase.is_executing():
                self._ctype_async_raise(self._get_run_thread_id(), AbortRunException)

    def _get_dut_image_handler(self):
        path = self.duts_path.joinpath(self.active_dut.image)
        return path if os.path.isfile(path) else None

    def _get_company_logo_handler(self):
        logo = self.config.company_logo
        if logo and os.path.isfile(logo):
            return pathlib.Path(logo).resolve()
        return None

    def _get_app_icon_handler(self):
        icon = getattr(self.config, 'app_icon', None)
        if icon and os.path.isfile(icon):
            return pathlib.Path(icon).resolve()
        return None

    def _get_manual_handler(self):
        """The installed user manual (generated by `tester.package`), or None."""
        manual = pathlib.Path(app_path(MANUAL_FILE))
        return manual if manual.is_file() else None

    def _get_report_handler(self, id=0):
        try:
            id = int(id)
            if id == 0:
                id = self.db.get_latest_run_id()

            run = self.fill_calibration_operators(self.db.get_run(id))
            report_name = f'report_{run.dut}_{run.program}_{run.start_date.strftime("%Y_%m_%d_%H_%M_%S")}'.replace(' ','_')
            return (TestReport(run, config=self.config).generate(), report_name)
        except ValueError:
            return ('','')

    def _get_pdf_report_handler(self, id=0):
        try:
            id = int(id)
            if id == 0:
                id = self.db.get_latest_run_id()

            run = self.fill_calibration_operators(self.db.get_run(id))
            report_name = f'report_{run.dut}_{run.program}_{run.start_date.strftime("%Y_%m_%d_%H_%M_%S")}'.replace(' ','_')
            return (TestReport(run, config=self.config).generate_pdf(), report_name)
        except ValueError:
            return (b'', '')

    def _get_runs_handler(self):
        return self.db.get_runs()

    def _get_available_tests_handler(self):
        return self.db.get_available_tests()

    def _get_available_programs_handler(self):
        return self.db.get_available_programs()

    def _get_available_duts_handler(self):
        return self.db.get_available_duts()

    def _get_available_stations_handler(self):
        return self.db.get_available_stations()

    def _query_test_results_handler(self, query_params):
        return self.db.query_test_results(query_params)

    def _get_state_handler(self):
        return self.state

    def _reload_handler(self):
        with self._reload_lock:
            if self.running or not self._is_admin():
                return
            self._rebuild_duts()

    def _rebuild_duts(self):
        """Re-read duts.json and rebuild all DUTs with the current assets, keeping the selection."""
        with self._reload_lock:
            dut_name = self.active_dut.name if self.active_dut else None
            program_name = self.active_program.name if self.active_program else None
            with open(self.config.duts_file, 'r', encoding='utf-8-sig') as config_file:
                new_doc = json.load(config_file)
            new_duts = self.populate_duts(copy.deepcopy(new_doc))
            new_calibrations = parse_calibrations(new_doc)
            new_categories = Maintenance.parse_maintenance_categories(new_doc)
            new_reference_units = parse_reference_units(new_doc)
            new_downtime_reasons = parse_downtime_reasons(new_doc)
            if not new_duts:
                raise ValueError("DUT configuration must contain at least one DUT")
            with open(self.config.duts_file, 'rb') as config_file:
                config_hash = hashlib.sha256(config_file.read()).hexdigest()
            selected_dut = next((dut for dut in new_duts if dut.name == dut_name), new_duts[0])
            if dut_name and selected_dut.name != dut_name:
                self.logger.warning(
                    f"Previously selected DUT '{dut_name}' is no longer configured; "
                    f"selected '{selected_dut.name}'"
                )
            self.duts = new_duts
            self.calibrations = new_calibrations
            self._maintenance_categories = new_categories
            self.reference_units = new_reference_units
            self.downtime_reasons = new_downtime_reasons
            self.refresh_calibrations(emit=False)
            self.config_hash = config_hash
            self.active_dut: Dut = None
            self.dut_setup: TestCase = None
            self.dut_cleanup: TestCase = None
            self.active_program: TestProgram = None
            self.test_run = None
            self.select_dut(selected_dut.name)
            self.select_program(program_name)
            self._generate_state()
            self.interface.emit_event(TesterRequest.State.value, self.state)

    def _attr_handler(self,attr):
        if not self._is_authenticated() or self.running:
            return
        # sync only if this makes a difference (to avoid endless update loop)
        if self.run_attr | attr != self.run_attr:
            self.run_attr |= attr
            self._update_program()

    def _set_serial_handler(self, data):
        if not self._is_authenticated() or self.running:
            return
        self.serial_number = (data or {}).get('serial_number', '')
        self._update_tester()

    def _dialog_response_handler(self, rsp, data):
        if self._is_authenticated():
            self.dialog.submit_response(rsp, data)

    def _test_execute_state_handler(self, data):
        """Handle test execution state changes from frontend"""
        if not self._is_admin() or self.running:
            return
        test_id = data.get('test_id')
        execute = data.get('execute', True)
        test_type = data.get('type', 'testcase')

        if not self.active_program or not test_id:
            return

        # Update the skip state of the corresponding test case or entire suite
        suite_name = data.get('suite')
        for ts in self.active_program.testsuites:
            if test_type == 'suite' and (ts.name == suite_name or f"{ts.name}_suite" == test_id):
                if ts.setup:
                    ts.setup.config.skip = not execute
                if ts.cleanup:
                    ts.cleanup.config.skip = not execute
                for tc in ts.testcases:
                    tc.config.skip = not execute
                break
            elif test_type == 'setup' and ts.setup and f"{ts.name}_setup" == test_id:
                ts.setup.config.skip = not execute
                # Setup controls cleanup and test cases
                if ts.cleanup:
                    ts.cleanup.config.skip = not execute
                for tc in ts.testcases:
                    tc.config.skip = not execute
                break
            elif test_type == 'cleanup' and ts.cleanup and f"{ts.name}_cleanup" == test_id:
                ts.cleanup.config.skip = not execute
                # Cleanup controls setup and test cases
                if ts.setup:
                    ts.setup.config.skip = not execute
                for tc in ts.testcases:
                    tc.config.skip = not execute
                break
            elif test_type == 'testcase':
                for tc in ts.testcases:
                    if f"{ts.name}_{tc.config.name}" == test_id:
                        tc.config.skip = not execute
                        break

        # Update the program state and broadcast to all clients
        self._update_program(emit=True)

        # Broadcast the change to all connected clients
        self.interface.emit_event(TesterRequest.TestExecuteState.value, data)

    def _set_rest_serial(self, serial) -> str:
        """Take the serial number of a REST run; returns an error message or ''.

        The station never makes one up: without ``serial_number`` only a program's own
        ``default_serial_number`` is used, never a serial left over from the dashboard.
        """
        program = self.active_program
        if serial is None or serial == '':
            if program.needs_serial_input and program.sn_generator is None and not program.default_serial_number:
                return f"serial_number is required for program {program.name}"
            self.serial_number = program.default_serial_number
            return ''
        if isinstance(serial, bool) or not isinstance(serial, (str, int)):
            return "serial_number must be a string"
        if program.sn_generator is not None:
            return f"Program {program.name} generates its own serial numbers; do not send serial_number"
        self.serial_number = str(serial).strip()
        return ''

    def _request_handler(self, req):
        if not self._is_authenticated():
            return {"code": 401, "data": "Authentication required"}
        cmd = req.get('cmd', None)

        not_ready = self.not_ready_message()
        if not_ready and cmd != 'stop':
            return {"code": 503, "data": not_ready}

        if cmd == 'run':
            dut = req.get('dut', "")
            program = req.get('program', "")
            attr = req.get('attr', {})

            if self.running:
                return {"code": 500, "data": "Tester Already Running"}

            try:
                self.select_dut(dut)
            except:
                return {"code": 500, "data": f"DUT {dut} not found"}

            requested = next((p for p in self.active_dut.programs if p.name == program), None)
            if requested is None:
                return {"code": 500, "data": f"Program {program} not found for DUT {dut}"}
            if not self._program_allowed(requested):
                return {"code": 403, "data": f"Program {program} can only be run by an administrator"}

            try:
                self.select_program(program)
            except:
                return {"code": 500, "data": f"Program {program} not found for DUT {dut}"}

            self._attr_handler(attr)
            error = self._set_rest_serial(req.get('serial_number'))
            if error:
                return {"code": 400, "data": error}
            try:
                self.run()
            except CalibrationRequiredError as exc:
                return {"code": 403, "data": str(exc)}
            except Maintenance.StationFaultError as exc:
                return {"code": 503, "data": str(exc)}
            except ValueError as exc:       # includes ReferenceUnitError
                return {"code": 400, "data": str(exc)}
            return {"code": 200, "data": f"Running DUT {dut} Program {program}"}

        elif cmd == 'stop':
            if not self.running:
                return {"code": 500, "data": "Tester Not Running"}
            else:
                self._stop_run_handler()
                return {"code": 200, "data": "Stopping"}

    # ── Operator / authentication helpers ────────────────────────────────────

    @property
    def current_operator(self) -> dict | None:
        """The operator (id, username, display_name, role) this code acts for, or None.

        While a browser or REST request is handled: the operator logged in on *that* browser
        session, or named by the request's Basic credentials. In the run thread: whoever started
        the run. Elsewhere: the operator set by code that embeds the tester.
        Without ``require_login`` it is always the built-in admin.
        """
        if _acting_operator.get() is not None:
            return _acting_operator.get()[0]
        if not self.config.require_login:
            return self._station_operator
        if has_request_context():
            return self.interface.sessions.get(self.interface.session_key()) or self._basic_auth_operator()
        if threading.current_thread() is getattr(self, 'run_thread', None):
            return self._run_operator
        return self._station_operator

    @current_operator.setter
    def current_operator(self, operator: dict | None) -> None:
        if self.config.require_login and has_request_context():
            self.interface.sessions.set(self.interface.session_key(), operator)
        else:
            self._station_operator = operator

    @contextmanager
    def _acting_as(self, operator: dict | None):
        token = _acting_operator.set((operator,))
        try:
            yield
        finally:
            _acting_operator.reset(token)

    def _verify_operator(self, username: str, password: str) -> dict | None:
        op = self.db.get_operator_by_username(username)
        if op and op.get('active') and verify_password(password, op.get('password_hash', '')):
            return {k: v for k, v in op.items() if k != 'password_hash'}
        return None

    def _basic_auth_operator(self) -> dict | None:
        """Operator named by an HTTP request's Basic credentials (REST clients)."""
        if getattr(request, 'sid', None) or request.authorization is None:
            return None
        if 'tester.operator' not in request.environ:        # checking a password is slow: once per request
            auth = request.authorization
            request.environ['tester.operator'] = (
                self._verify_operator(auth.username or '', auth.password or '') if auth.type == 'basic' else None)
        return request.environ['tester.operator']

    def _admin_logged_in(self) -> bool:
        return any(op.get('role') == 'admin' for op in self.interface.sessions.operators())

    def _operators_changed(self) -> None:
        self.interface.sessions.refresh(self.db.list_operators())
        self._update_tester()

    def _personalise(self, event: str, payload, operator=_REQUESTER):
        """What one client may see of a state event; None: do not send it.

        The state is built once for the station. The operator, manual controls and program list
        depend on who is logged in on the receiving browser, and a browser with no login gets
        neither results nor the log.
        """
        if not self.config.require_login or payload is None:
            return payload
        if operator is _REQUESTER:
            operator = self.current_operator
        with self._acting_as(operator):
            if event == TesterRequest.Tester.value:
                return self._personal_tester(payload)
            if event == TesterRequest.State.value:
                state = dict(payload)
                if state.get('tester'):
                    state['tester'] = self._personal_tester(state['tester'])
                if self.active_dut:
                    allowed = [p for p in self.active_dut.programs if self._program_allowed(p)]
                    state['programs'] = [p.name for p in allowed]
                    state['program_kinds'] = {p.name: p.kind for p in allowed}
                if operator is None:
                    state['run'], state['log'] = [], []
                return state
            return payload if operator is not None else None

    def _personal_tester(self, tester: dict) -> dict:
        t = dict(tester, operator=self.current_operator, manual_controls=self._visible_manual_controls())
        if self.current_operator is None:
            t['serial_number'] = ''
        return t

    def _is_authenticated(self):
        return not self.config.require_login or self.current_operator is not None

    def _is_admin(self):
        return self._is_authenticated() and (
            not self.config.require_login or self.current_operator.get('role') == 'admin'
        )

    def _set_program_serial_default(self):
        self.serial_number = self.active_program.default_serial_number
        if (
            not self.serial_number
            and self.active_program.needs_serial_input
            and self.current_operator
            and self.current_operator.get('role') == 'admin'
        ):
            self.serial_number = self.ADMIN_DEFAULT_SERIAL_NUMBER

    def _seed_admin(self):
        """Create default admin account if no operators exist."""
        if not self.db.list_operators():
            self.db.add_operator(
                username='admin',
                display_name='Administrator',
                password_hash=hash_password('admin'),
                role='admin',
            )
            self.logger.info("Created default admin account (username: admin, password: admin)")

    def _login_handler(self, data):
        username = (data or {}).get('username', '')
        password = (data or {}).get('password', '')
        op = self._verify_operator(username, password)
        if op:
            self.current_operator = op
            if self.active_program and not self.serial_number:
                self._set_program_serial_default()
            self._update_tester()
            self._refresh_program_access()
            self.interface.reply_event(TesterRequest.LoginResult.value, {'success': True, 'operator': self.current_operator})
            self.logger.info(f"Operator '{username}' logged in")
        else:
            self.interface.reply_event(TesterRequest.LoginResult.value, {'success': False, 'error': 'Invalid username or password'})

    def _logout_handler(self):
        if self.current_operator:
            self.logger.info(f"Operator '{self.current_operator['username']}' logged out")
        self.current_operator = None
        if (
            self.active_program
            and not self.active_program.default_serial_number
            and self.serial_number == self.ADMIN_DEFAULT_SERIAL_NUMBER
            and not self.running and not self._admin_logged_in()
        ):
            self.serial_number = ''
        self._update_tester()
        self._refresh_program_access()

    def _refresh_program_access(self):
        """Re-publish the program list and leave an admin-only program when the operator changes."""
        if not self.active_dut:
            return
        if (self.active_program and not self.running and not self._program_allowed(self.active_program)
                and not self._admin_logged_in()):     # an admin on another browser may be using it
            self.select_program(None)
        self._update_programs()

    def _list_operators_handler(self):
        if not self.current_operator or self.current_operator.get('role') != 'admin':
            return
        ops = self.db.list_operators()
        self.interface.reply_event(TesterRequest.OperatorList.value, ops)

    def _add_operator_handler(self, data):
        if not self.current_operator or self.current_operator.get('role') != 'admin':
            return
        username = (data or {}).get('username', '').strip()
        display_name = (data or {}).get('display_name', '').strip()
        password = (data or {}).get('password', '')
        role = (data or {}).get('role', 'operator')
        if not username or not password:
            return
        try:
            self.db.add_operator(username, display_name or username, hash_password(password), role)
            self.interface.reply_event(TesterRequest.OperatorList.value, self.db.list_operators())
        except Exception as e:
            self.logger.error(f"Failed to add operator '{username}': {e}")

    def _update_operator_handler(self, data):
        if not self.current_operator or self.current_operator.get('role') != 'admin':
            return
        op_id = (data or {}).get('id')
        display_name = (data or {}).get('display_name', '')
        role = (data or {}).get('role', 'operator')
        active = (data or {}).get('active', True)
        if op_id is None:
            return
        self.db.update_operator(op_id, display_name, role, active)
        self._operators_changed()
        self.interface.reply_event(TesterRequest.OperatorList.value, self.db.list_operators())

    def _delete_operator_handler(self, data):
        if not self.current_operator or self.current_operator.get('role') != 'admin':
            return
        op_id = (data or {}).get('id')
        if op_id is None:
            return
        # Prevent deleting own account
        if self.current_operator.get('id') == op_id:
            return
        self.db.delete_operator(op_id)
        self._operators_changed()
        self.interface.reply_event(TesterRequest.OperatorList.value, self.db.list_operators())

    def _update_operator_password_handler(self, data):
        if not self.current_operator:
            return
        op_id = (data or {}).get('id')
        password = (data or {}).get('password', '')
        if op_id is None or not password:
            return
        # Operators can only change their own password; admins can change any
        if self.current_operator.get('role') != 'admin' and self.current_operator.get('id') != op_id:
            return
        self.db.update_operator_password(op_id, hash_password(password))

    CLEAR_DATABASE_CONFIRMATION = 'DELETE'

    def _clear_database_handler(self, data):
        """Delete all test runs and results. Operator accounts are preserved."""
        def result(success, error=None):
            payload = {'success': success}
            if error:
                payload['error'] = error
            self.interface.reply_event(TesterRequest.ClearDatabaseResult.value, payload)

        if not self.current_operator or self.current_operator.get('role') != 'admin':
            return result(False, 'Admin access required')
        if (data or {}).get('confirm') != self.CLEAR_DATABASE_CONFIRMATION:
            return result(False, f"Confirmation text must be '{self.CLEAR_DATABASE_CONFIRMATION}'")
        if self.running:
            return result(False, 'Cannot clear the database while a run is in progress')
        try:
            self.db.clear_runs()
        except Exception as e:
            self.logger.error(f"Failed to clear database: {e}")
            return result(False, str(e))
        self.logger.warning(f"Database cleared by operator '{self.current_operator['username']}'")
        result(True)

    # ── Station configuration ────────────────────────────────────────────────

    # Why the tester cannot run tests (``setup_reason``)
    SETUP_MISSING_CONFIG = 'missing_config'
    SETUP_INVALID_CONFIG = 'invalid_config'
    SETUP_INIT_FAILED = 'init_failed'

    def _enter_setup(self, reason, error, errors=None, detail=None):
        self._note_setup_entered()
        self._setup_last_error = error
        self.setup_required = True
        self.setup_reason = reason
        self.setup_error = error
        self.setup_errors = errors or []
        self.setup_detail = detail
        self.logger.error(f"Tester not ready: {error}")
        for e in self.setup_errors:
            self.logger.error(f"  {e['field']}: {e['message']}")

    def _clear_setup(self):
        if getattr(self, 'setup_required', False):
            self._note_setup_cleared()
        self.setup_required = False
        self.setup_reason = None
        self.setup_error = None
        self.setup_errors = []
        self.setup_detail = None

    def _load_station_config(self):
        """Load and validate station.json, then initialize hardware.

        Never raises: a missing/invalid file or a failing ``_init()`` leaves the tester
        running in setup mode, where runs are refused and an admin can fix the station
        configuration from the browser.
        """
        path = self.config.station_config_file
        try:
            raw = load_station_file(path)
        except FileNotFoundError:
            return self._enter_setup(self.SETUP_MISSING_CONFIG,
                                     f"Station configuration file not found: {path}")
        except Exception as e:
            return self._enter_setup(self.SETUP_INVALID_CONFIG,
                                     f"Station configuration file could not be read: {e}")
        try:
            cfg = self.station_cls.model_validate(raw)
        except ValidationError as e:
            return self._enter_setup(self.SETUP_INVALID_CONFIG, "Station configuration is invalid",
                                     validation_errors(e))
        self.station_config = cfg
        self.station_config_hash = station_file_hash(path)
        self._init_assets()

    def _init_assets(self):
        self.metadata.clear_station()
        self._manual_controls = {}
        try:
            self.assets = self._init(self.station_config)
        except Exception as e:
            self.assets = None
            self._manual_controls = {}
            self.logger.error("Tester initialization failed", exc_info=True)
            return self._enter_setup(
                self.SETUP_INIT_FAILED,
                f"Tester initialization failed: {type(e).__name__}: {e}",
                detail=traceback.format_exc(),
            )
        self._discover_asset_manual_controls(self.assets)
        self._clear_setup()

    def driver_versions(self) -> dict[str, str]:
        """Override in subclasses to report instrument/driver package versions in System Info."""
        return {}

    def system_info(self) -> dict:
        """Return structured tester identity, software state, hashes, dates, and driver versions."""
        def _mtime(path_str: str) -> str:
            try:
                if path_str and os.path.isfile(path_str):
                    return datetime.fromtimestamp(os.path.getmtime(path_str)).strftime('%Y-%m-%d %H:%M:%S')
            except OSError:
                pass
            return ''

        cfg = self.config
        st = self.station_config
        duts_cfg = getattr(self, 'duts_configuration', None) or {}
        active_cfg = getattr(self, 'active_configuration', None) or {}
        env = self.environment_info()
        try:
            drivers = dict(self.driver_versions() or {})
        except Exception:
            drivers = {}
        return {
            'tester_name': self.name,
            'tester_part_number': (
                (getattr(st, 'station_part_number', '') or '').strip()
                or (getattr(cfg, 'tester_part_number', None) or '')
            ),
            'tester_revision': (
                (getattr(st, 'station_revision', '') or '').strip()
                or (getattr(cfg, 'tester_revision', None) or '')
            ),
            'station_id': self.station_id,
            'station_serial_number': (getattr(st, 'station_serial_number', '') or '').strip(),
            'hostname': env.get('hostname', ''),
            'sw_name': getattr(cfg, 'tester_sw_name', None) or self.name,
            'sw_part_number': getattr(cfg, 'tester_sw_part_number', None) or '',
            'sw_revision': getattr(cfg, 'tester_sw_revision', None) or self.version,
            'framework_version': env.get('framework_version', ''),
            'python_version': env.get('python_version', ''),
            'os': env.get('os', ''),
            'config_name': (
                (active_cfg.get('name') or '').strip()
                or (duts_cfg.get('name') or '').strip()
                or (getattr(cfg, 'config_name', None) or '')
            ),
            'config_part_number': (
                (active_cfg.get('part_number') or '').strip()
                or (duts_cfg.get('part_number') or '').strip()
                or (getattr(cfg, 'config_part_number', None) or '')
            ),
            'config_revision': (
                (active_cfg.get('revision') or '').strip()
                or (duts_cfg.get('revision') or '').strip()
                or (getattr(cfg, 'config_revision', None) or '')
            ),
            'config_hash': getattr(self, 'config_hash', '') or '',
            'station_config_hash': getattr(self, 'station_config_hash', '') or '',
            'duts_updated_at': _mtime(getattr(cfg, 'duts_file', '')),
            'station_config_updated_at': _mtime(getattr(cfg, 'station_config_file', '')),
            'corporate_classification': getattr(cfg, 'corporate_classification', None) or '',
            'security_classification': getattr(cfg, 'security_classification', None) or '',
            'report_form_version': getattr(cfg, 'report_form_version', None) or '',
            'demo_mode': self.demo_mode,
            'started_at': getattr(self, '_started_at', ''),
            'drivers': drivers,
        }

    @property
    def demo_mode(self) -> bool:
        """True when running with simulated hardware (via TesterConfig or station.json)."""
        return bool(
            getattr(self.config, 'demo_mode', False)
            or getattr(self.station_config, 'demo_mode', False)
        )

    @property
    def station_id(self) -> str:
        """Configured ``station_id`` from station.json, or the computer's hostname."""
        return (getattr(self.station_config, 'station_id', '') or '').strip() or socket.gethostname()

    @staticmethod
    def environment_info() -> dict:
        try:
            framework_version = version('tester')
        except PackageNotFoundError:
            framework_version = ''
        return {
            'hostname': socket.gethostname(),
            'framework_version': framework_version,
            'python_version': platform.python_version(),
            'os': platform.platform(),
        }

    def _retry_init_handler(self):
        """Re-run ``_init()`` with the current station configuration (e.g. after powering an instrument)."""
        if not self._is_authenticated():
            return
        with self._run_state_lock:
            if self.running or self.station_busy or self._manual_busy_count > 0 or self.setup_reason != self.SETUP_INIT_FAILED:
                return
            self.station_busy = True
        try:
            self.logger.info("Retrying tester initialization")
            self._apply_station_config(self.station_config)
        finally:
            self.station_busy = False
            self._update_tester()

    def not_ready_message(self) -> str:
        """Human-readable reason the tester cannot run tests, or '' when it is ready."""
        if self.setup_required:
            return self.setup_error or "Station setup required"
        if self.station_busy:
            return "Station configuration is being applied"
        return ''
    def _admin_password_change_required(self) -> bool:
        if not self.setup_required or not self.config.require_login:
            return False
        admin = self.db.get_operator_by_username('admin')
        return bool(admin) and verify_password('admin', admin.get('password_hash', ''))

    def _read_station_raw(self) -> dict:
        try:
            return load_station_file(self.config.station_config_file)
        except Exception:
            return {}

    def _get_station_config_handler(self):
        if not self._is_admin():
            return
        self.interface.reply_event(TesterRequest.StationConfig.value, {
            'schema': station_schema(self.station_cls),
            'values': station_form_values(self.station_cls, self._read_station_raw()),
            'setup_required': self.setup_required,
            'reason': self.setup_reason,
            'error': self.setup_error,
            'errors': self.setup_errors,
            'require_admin_password': self._admin_password_change_required(),
            'file': str(pathlib.Path(self.config.station_config_file).resolve()),
        })

    def _save_station_config_handler(self, data):
        def result(success, error=None, errors=None, saved=False):
            self.interface.reply_event(TesterRequest.SaveStationConfigResult.value, {
                'success': success, 'saved': saved, 'error': error, 'errors': errors or [],
            })

        if not self._is_admin():
            return result(False, 'Admin access required')
        if not self.setup_required and self._is_station_locked():
            return result(False, 'Station is locked. Unlock the station in Admin before changing configuration.')
        values = (data or {}).get('values')
        if not isinstance(values, dict):
            return result(False, 'No configuration values received')

        with self._run_state_lock:
            if self.running:
                return result(False, 'Cannot change the station configuration while a run is in progress')
            if self.station_busy:
                return result(False, 'The station configuration is already being applied')
            if self._manual_busy_count > 0:
                return result(False, 'Cannot change the station configuration while a manual operation is in progress')
            # Blocks run() until the new configuration is fully applied
            self.station_busy = True
        try:
            self._save_station_config(data, values, result)
        finally:
            self.station_busy = False
            self._update_tester()

    def _save_station_config(self, data, values, result):
        password_required = self._admin_password_change_required()
        new_password = (data or {}).get('admin_password') or ''
        if password_required and (len(new_password) < 4 or new_password == 'admin'):
            return result(False, 'Choose a new admin password (at least 4 characters, not "admin")',
                          [{'field': 'admin_password', 'message': 'A new admin password is required'}])

        old_raw = self._read_station_raw()
        merged = merge_station_values(self.station_cls, old_raw, values)
        try:
            cfg = self.station_cls.model_validate(merged)
        except ValidationError as e:
            return result(False, 'Invalid station configuration', validation_errors(e))

        try:
            backup = write_station_file(self.config.station_config_file,
                                        serialize_station_config(cfg, merged))
        except Exception as e:
            self.logger.error(f"Failed to write station configuration: {e}")
            return result(False, f'Failed to write station configuration: {e}')

        if password_required:
            admin = self.db.get_operator_by_username('admin')
            self.db.update_operator_password(admin['id'], hash_password(new_password))

        user = self.current_operator['username'] if self.current_operator else 'unknown'
        self.logger.warning(
            f"Station configuration updated by '{user}'" + (f" (backup: {backup})" if backup else ''))
        changes = diff_dicts(old_raw, merged)
        self.db.append_config_history(
            station_id=self.station_id,
            operator=user,
            event_type='station_config_updated',
            summary='; '.join(changes) if changes else 'Station settings saved (no field changes)',
            details={'changes': changes, 'backup': str(backup) if backup else ''},
        )

        self._apply_station_config(cfg)
        self._evaluate_station_lock(record_drift=True)
        if self.setup_required:
            return result(False, f'Configuration saved, but {self.setup_error}', saved=True)
        result(True, saved=True)

    def _apply_station_config(self, cfg: StationConfig):
        """Re-initialize hardware with a new station configuration and rebuild the DUTs."""
        with self._reload_lock:
            if self.assets is not None:
                try:
                    self._close(self.assets)
                except Exception as e:
                    self.logger.error(f"Failed to close assets: {e}")
            self.assets = None
            self.station_config = cfg
            self.station_config_hash = station_file_hash(self.config.station_config_file)
            if hasattr(self, 'upstream_sync') and self.upstream_sync is not None:
                self.upstream_sync.reconfigure(cfg, self.station_id)
            self._init_assets()
            if not self.setup_required:
                self._rebuild_duts()
            else:
                self._generate_state()
                self.interface.emit_event(TesterRequest.State.value, self.state)

    def _close(self, assets) -> None:
        """Optional hook: release hardware opened by ``_init()``.

        Called before hardware is re-initialized after the station configuration changes.
        """
        pass

    # ── DUT configuration editor ─────────────────────────────────────────────

    def _duts_editable(self) -> bool:
        """duts.json can only be edited when DUTs are built from it (populate_duts not overridden)."""
        return type(self).populate_duts is Tester.populate_duts

    def _get_dut_config_handler(self):
        if not self._is_admin():
            return
        path = self.config.duts_file
        payload = {
            'editable': self._duts_editable(),
            'running': self.running,
            'file': str(pathlib.Path(path).resolve()),
            'config': None,
            'config_hash': '',
            'json5': False,
            'error': None,
        }
        if not payload['editable']:
            payload['error'] = ('DUTs are defined in code (populate_duts() is overridden), '
                                'so duts.json cannot be edited here.')
        try:
            payload['config_hash'] = file_hash(path)
            payload['json5'] = uses_json5(path)
            payload['config'] = load_dut_config(path)
        except Exception as e:
            payload['error'] = f"Failed to read {path}: {e}"
        self.interface.reply_event(TesterRequest.DutConfig.value, payload)

    def _get_test_catalog_handler(self):
        if not self._is_admin():
            return
        try:
            data = load_dut_config(self.config.duts_file)
        except Exception:
            data = None
        catalog = discover_test_classes(self.duts_path, data)
        self.interface.reply_event(TesterRequest.TestCatalog.value, catalog)

    def _save_dut_config_handler(self, data):
        def result(success, error=None, errors=None, **extra):
            self.interface.reply_event(TesterRequest.SaveDutConfigResult.value, {
                'success': success, 'error': error, 'errors': errors or [], **extra,
            })

        if not self._is_admin():
            return result(False, 'Admin access required')
        if self._is_station_locked():
            return result(False, 'Station is locked. Unlock the station in Admin before editing DUT configuration.')
        if not self._duts_editable():
            return result(False, 'DUTs are defined in code and cannot be edited')
        config = (data or {}).get('config')
        if not isinstance(config, dict):
            return result(False, 'No configuration received')

        with self._run_state_lock:
            if self.running:
                return result(False, 'Cannot change the DUT configuration while a run is in progress')
            if self.station_busy:
                return result(False, 'The tester is busy applying a configuration')
            # Blocks run() until the new configuration is fully applied
            self.station_busy = True
        try:
            self._save_dut_config(config, (data or {}).get('config_hash'), result)
        finally:
            self.station_busy = False
            self._update_tester()

    def _save_dut_config(self, config, base_hash, result):
        path = self.config.duts_file
        if base_hash and os.path.isfile(path) and file_hash(path) != base_hash:
            return result(False, 'duts.json was changed on disk after the editor loaded it. '
                                 'Reload the editor to get the latest version.', conflict=True)

        errors = validate_dut_config(config)
        if errors:
            return result(False, 'The configuration has errors', errors)
        try:
            # Dry run: builds every DUT/program exactly as a reload would (from_dict mutates its input)
            self.populate_duts(copy.deepcopy(config))
        except Exception as e:
            msg = f"{type(e).__name__}: {e}"
            return result(False, f'The configuration could not be loaded: {msg}', [{'path': [], 'message': msg}])

        try:
            written = write_dut_config(path, config)
        except Exception as e:
            self.logger.error(f"Failed to write DUT configuration: {e}")
            return result(False, f'Failed to write the DUT configuration: {e}')

        try:
            self._rebuild_duts()
        except Exception as e:
            self.logger.error(f"Reloading the new DUT configuration failed, restoring the previous one: {e}")
            restore_backups(written)
            self._rebuild_duts()
            return result(False, f'Reloading the new configuration failed ({type(e).__name__}: {e}); '
                                 'the previous configuration was restored.')

        user = self.current_operator['username'] if self.current_operator else 'unknown'
        backups = [b for _, b in written if b]
        self.logger.warning(f"DUT configuration updated by '{user}'"
                            + (f" (backup: {', '.join(backups)})" if backups else ''))
        self.db.append_config_history(
            station_id=self.station_id,
            operator=user,
            event_type='dut_config_updated',
            summary=f"DUT configuration updated ({(base_hash or '')[:12]} -> {self.config_hash[:12]})",
            details={'old_hash': base_hash or '', 'new_hash': self.config_hash, 'backups': [str(b) for b in backups]},
        )
        self._evaluate_station_lock(record_drift=True)
        result(True, backups=backups, config_hash=self.config_hash)

    # ── Manual instrument controls ──────────────────────────────────────────

    def register_manual_control(self, control: ManualControl) -> None:
        """Register a :class:`ManualControl` plugin to expose in the web UI and REST API."""
        if not isinstance(control, ManualControl):
            raise TypeError(f"Expected a ManualControl instance, got {type(control).__name__}")
        if not control.id:
            raise ValueError("ManualControl.id must be a non-empty string")
        self._manual_controls[control.id] = control

    def _discover_asset_manual_controls(self, assets) -> None:
        """Auto-register any ManualControl instances or providers returned by ``_init()``."""
        if assets is None:
            return
        values = []
        if isinstance(assets, dict):
            values = list(assets.values())
        elif dataclasses.is_dataclass(assets) and not isinstance(assets, type):
            values = [getattr(assets, f.name) for f in dataclasses.fields(assets)]
        elif isinstance(assets, ManualControl):
            values = [assets]

        for item in values:
            if item is None:
                continue
            ctrl = None
            if isinstance(item, ManualControl):
                ctrl = item
            elif callable(getattr(item, 'manual_control', None)):
                candidate = item.manual_control()
                if isinstance(candidate, ManualControl):
                    ctrl = candidate
            if ctrl is not None and ctrl.id not in self._manual_controls:
                self.register_manual_control(ctrl)

    def _dialog_allows_control(self, control_id: str) -> bool:
        return self.running and control_id in self.dialog.active_manual_controls()

    def _control_allowed(self, control: ManualControl) -> bool:
        if not self._is_authenticated():
            return False
        if self._dialog_allows_control(control.id):
            return True
        if control.admin_only:
            return self._is_admin()
        return True

    def _visible_manual_controls(self) -> list[dict]:
        return [
            ctrl.summary()
            for ctrl in self._manual_controls.values()
            if self._control_allowed(ctrl)
        ]

    @contextmanager
    def _enter_manual_op(self, control_id: str | None = None):
        with self._run_state_lock:
            if self.setup_required:
                raise PermissionError(self.setup_error or "Station setup required")
            if self.running and not (control_id and control_id in self.dialog.active_manual_controls()):
                raise RuntimeError("Manual control is disabled while a test run is in progress")
            if self.station_busy:
                raise RuntimeError("Manual control is disabled while station configuration is being applied")
            self._manual_busy_count += 1
        try:
            yield
        finally:
            with self._run_state_lock:
                self._manual_busy_count -= 1

    def _resolve_manual_control(self, control_id: str) -> tuple[ManualControl | None, int, str | None]:
        ctrl = self._manual_controls.get(control_id)
        if ctrl is None:
            return None, 404, f"Unknown manual control '{control_id}'"
        if not self._control_allowed(ctrl):
            return None, 403, "Admin access required" if ctrl.admin_only else "Authentication required"
        return ctrl, 200, None

    def _list_manual_controls_handler(self) -> tuple[dict, int]:
        if not self._is_authenticated():
            return {"error": "Authentication required"}, 403
        return {"controls": self._visible_manual_controls()}, 200

    def _get_manual_control_handler(self, control_id: str) -> tuple[dict, int]:
        ctrl, status, err = self._resolve_manual_control(control_id)
        if err:
            return {"error": err}, status
        return ctrl.describe(), 200

    def _read_manual_control_handler(self, control_id: str, names: list[str] | None = None) -> tuple[dict, int]:
        ctrl, status, err = self._resolve_manual_control(control_id)
        if err:
            return {"error": err}, status
        try:
            with self._enter_manual_op(control_id):
                return ctrl.read_all(names=names), 200
        except PermissionError as exc:
            return {"error": str(exc)}, 503
        except RuntimeError as exc:
            return {"error": str(exc)}, 409

    def _invoke_manual_action_handler(self, control_id: str, action_name: str, params: dict | None = None) -> tuple[dict, int]:
        ctrl, status, err = self._resolve_manual_control(control_id)
        if err:
            return {"success": False, "error": err}, status
        user = (self.current_operator or {}).get('username', 'unknown')
        try:
            with self._enter_manual_op(control_id):
                self.logger.info(f"Manual action [{user}] {control_id}.{action_name}({params or {}})")
                res = ctrl.invoke_action(action_name, params)
                return res, 400 if res.get("errors") else 200
        except KeyError as exc:
            return {"success": False, "error": str(exc)}, 404
        except PermissionError as exc:
            return {"success": False, "error": str(exc)}, 503
        except RuntimeError as exc:
            return {"success": False, "error": str(exc)}, 409

    def _invoke_manual_console_handler(self, control_id: str, command: str) -> tuple[dict, int]:
        ctrl, status, err = self._resolve_manual_control(control_id)
        if err:
            return {"success": False, "error": err}, status
        user = (self.current_operator or {}).get('username', 'unknown')
        try:
            with self._enter_manual_op(control_id):
                self.logger.info(f"Manual console [{user}] {control_id}: {command}")
                return ctrl.invoke_console(command), 200
        except KeyError as exc:
            return {"success": False, "error": str(exc)}, 404
        except PermissionError as exc:
            return {"success": False, "error": str(exc)}, 503
        except RuntimeError as exc:
            return {"success": False, "error": str(exc)}, 409

    def _upload_manual_file_handler(self, control_id: str, filename: str, content: bytes) -> tuple[dict, int]:
        import tempfile
        import uuid
        ctrl, status, err = self._resolve_manual_control(control_id)
        if err:
            return {"success": False, "error": err}, status
        base_name = os.path.basename(filename or "upload.bin")
        safe_name = "".join(c if c.isalnum() or c in "._-" else "_" for c in base_name) or "upload.bin"
        upload_dir = pathlib.Path(tempfile.gettempdir()) / "tester_manual_uploads" / uuid.uuid4().hex[:12]
        upload_dir.mkdir(parents=True, exist_ok=True)
        dest = upload_dir / safe_name
        dest.write_bytes(content)
        user = (self.current_operator or {}).get('username', 'unknown')
        self.logger.info(f"Manual control '{control_id}' file uploaded by '{user}': {safe_name} ({len(content)} bytes)")
        return {"success": True, "path": str(dest), "filename": safe_name, "size": len(content)}, 200

    # ── Station configuration lock & audit history ──────────────────────────

    def _current_station_manifest(self) -> dict:
        return compute_manifest(station_file=self.config.station_config_file)

    def _is_station_locked(self) -> bool:
        rec = self.db.get_station_lock(self.station_id)
        return bool(rec and rec.get('locked'))

    def _evaluate_station_lock(self, *, record_drift: bool = True) -> dict:
        manifest = self._current_station_manifest()
        record = self.db.get_station_lock(self.station_id)
        status = evaluate_lock(record, manifest)

        if record_drift and status['drifted'] and record:
            last_seen = record.get('last_seen_manifest') or record.get('manifest') or {}
            if manifest_hash(manifest) != manifest_hash(last_seen):
                incremental = diff_manifests(last_seen, manifest)
                inc_devs = incremental['deviations'] or status['deviations']
                summary = '; '.join(inc_devs)
                self.logger.warning(f"Station configuration drift detected: {summary}")
                self.db.append_config_history(
                    station_id=self.station_id,
                    operator='system',
                    event_type='drift_detected',
                    summary=summary,
                    details={
                        'incremental_deviations': inc_devs,
                        'all_deviations': status['deviations'],
                        'changed_files': incremental['changed_files'],
                        'changed_configs': incremental['changed_configs'],
                        'changed_versions': incremental['changed_versions'],
                        'sealed_manifest_hash': status['manifest_hash'],
                        'new_manifest_hash': manifest_hash(manifest)[:16],
                    },
                )
                self.db.update_station_lock_last_seen(self.station_id, manifest)

        self.station_lock_state = status
        return status

    def _get_station_lock_handler(self) -> tuple[dict, int]:
        if not self._is_authenticated():
            return {'error': 'Authentication required'}, 403
        status = self._evaluate_station_lock(record_drift=True)
        self._update_tester()
        return status, 200

    def _lock_station_handler(self, body: dict | None = None) -> tuple[dict, int]:
        if not self._is_admin():
            return {'error': 'Admin access required'}, 403
        if self.running:
            return {'error': 'Cannot lock the station while a test run is in progress'}, 409
        note = str((body or {}).get('note') or '').strip()
        user = (self.current_operator or {}).get('username', 'admin')
        now = datetime.now().isoformat(timespec='seconds')
        manifest = self._current_station_manifest()
        self.db.set_station_lock(
            station_id=self.station_id,
            locked=True,
            locked_by=user,
            locked_at=now,
            note=note,
            manifest=manifest,
        )
        m_hash = manifest_hash(manifest)[:16]
        summary = f"Station settings locked (station.json {m_hash})" + (f" — {note}" if note else "")
        sw = getattr(self, 'software_status', None) or {}
        self.db.append_config_history(
            station_id=self.station_id,
            operator=user,
            event_type='locked',
            summary=summary,
            details={
                'note': note,
                'manifest_hash': m_hash,
                'software_state': sw.get('state', ''),
                'software_release': sw.get('version', ''),
                'release_hash': sw.get('release_hash', ''),
            },
        )
        self.logger.info(f"Station '{self.station_id}' locked by '{user}' (manifest {m_hash})")
        status = self._evaluate_station_lock(record_drift=False)
        self._update_tester()
        return status, 200

    def _unlock_station_handler(self, body: dict | None = None) -> tuple[dict, int]:
        if not self._is_admin():
            return {'error': 'Admin access required'}, 403
        if self.running:
            return {'error': 'Cannot unlock the station while a test run is in progress'}, 409
        note = str((body or {}).get('note') or '').strip()
        user = (self.current_operator or {}).get('username', 'admin')
        now = datetime.now().isoformat(timespec='seconds')
        self.db.set_station_lock(
            station_id=self.station_id,
            locked=False,
            locked_by=user,
            locked_at=now,
            note=note,
            manifest={},
        )
        summary = "Station unlocked" + (f" — {note}" if note else "")
        self.db.append_config_history(
            station_id=self.station_id,
            operator=user,
            event_type='unlocked',
            summary=summary,
            details={'note': note},
        )
        self.logger.warning(f"Station '{self.station_id}' unlocked by '{user}'")
        status = self._evaluate_station_lock(record_drift=False)
        self._update_tester()
        return status, 200

    def _get_config_history_handler(self, limit: int = 100) -> tuple[dict, int]:
        if not self._is_admin():
            return {'error': 'Admin access required'}, 403
        # Re-check for any fresh drift when admin inspects history
        self._evaluate_station_lock(record_drift=True)
        entries = self.db.list_config_history(station_id=self.station_id, limit=limit)
        return {'entries': entries}, 200

    # ── Upstream PostgreSQL sync & SQLite backup ────────────────────────────

    def _get_sync_status_handler(self) -> tuple[dict, int]:
        if not self._is_admin():
            return {'error': 'Admin access required'}, 403
        return self.upstream_sync.status(), 200

    def _trigger_sync_handler(self) -> tuple[dict, int]:
        if not self._is_admin():
            return {'error': 'Admin access required'}, 403
        res = self.upstream_sync.sync_now()
        return res, 200 if res.get('success') else 502

    def _init_upstream_handler(self) -> tuple[dict, int]:
        if not self._is_admin():
            return {'error': 'Admin access required'}, 403
        res = self.upstream_sync.initialize_upstream()
        return res, 200 if res.get('success') else 502

    def _download_db_backup_handler(self):
        import tempfile
        from flask import Response, jsonify
        if not self._is_admin():
            resp = jsonify({'error': 'Admin access required'})
            resp.status_code = 403
            return resp
        ts = datetime.now().strftime('%Y%m%d_%H%M%S')
        safe_station = ''.join(c if c.isalnum() or c in '-_' else '_' for c in self.station_id) or 'station'
        filename = f"{safe_station}_backup_{ts}.db"
        tmp_dir = tempfile.mkdtemp(prefix='tester_db_backup_')
        tmp_path = os.path.join(tmp_dir, filename)
        try:
            self.db.backup_to(tmp_path)
            with open(tmp_path, 'rb') as f:
                data = f.read()
            self._record_backup(filename)
        except NotImplementedError as exc:
            resp = jsonify({'error': str(exc)})
            resp.status_code = 400
            return resp
        except Exception as exc:
            resp = jsonify({'error': f'Database backup failed: {exc}'})
            resp.status_code = 500
            return resp
        finally:
            try:
                if os.path.exists(tmp_path):
                    os.remove(tmp_path)
                os.rmdir(tmp_dir)
            except OSError:
                pass
        return Response(
            data,
            status=200,
            mimetype='application/octet-stream',
            headers={'Content-Disposition': f'attachment; filename="{filename}"'},
        )

    def _get_health_handler(self) -> tuple[dict, int]:
        if not self._is_admin():
            return {'error': 'Admin access required'}, 403
        return self.health_snapshot(), 200

    def _downtime_handler(self, body: dict | None = None) -> tuple[dict, int]:
        """Answer (``{reason, note}``) or dismiss (``{dismiss: true}``) the open downtime question."""
        if not self._is_authenticated():
            return {'error': 'Authentication required'}, 403
        body = body or {}
        try:
            rec = self.answer_downtime(reason=str(body.get('reason') or ''), note=str(body.get('note') or ''),
                                       dismiss=bool(body.get('dismiss')))
        except ValueError as exc:
            return {'error': str(exc)}, 400
        self._update_tester()
        return {'success': True, 'entry': rec}, 200

    _active_instance: 'Tester | None' = None

    @classmethod
    def request_process_shutdown(cls) -> bool:
        """Invoke the active Tester's shutdown sequence (same path as WebUI Exit)."""
        inst = cls._active_instance
        if inst is None:
            return False
        inst._perform_process_exit()
        return True

    def _perform_process_exit(self) -> None:
        """Stop background services, close hardware best-effort, and terminate process."""
        # First: a requested exit is clean even if closing the hardware stalls and the
        # desktop launcher's failsafe timer ends the process before we get further.
        self._mark_clean_shutdown()
        try:
            if hasattr(self, 'upstream_sync') and self.upstream_sync is not None:
                self.upstream_sync.stop()
        except Exception:
            pass
        try:
            if self.assets is not None:
                self._close(self.assets)
        except Exception:
            pass
        os._exit(0)

    def _shutdown_app_handler(self, body: dict | None = None) -> tuple[dict, int]:
        if not self._is_authenticated():
            return {'success': False, 'error': 'Authentication required'}, 403
        force = bool((body or {}).get('force'))
        if self.running and not force:
            return {'success': False, 'error': 'A test run is in progress. Confirm force shutdown to stop.'}, 409
        user = (self.current_operator or {}).get('username', 'unknown')
        self.logger.warning(f"Application shutdown requested by '{user}' (force={force})")
        import threading
        t = threading.Timer(0.3, self._perform_process_exit)
        t.daemon = True
        t.start()
        return {'success': True, 'message': 'Shutting down tester backend'}, 200

    @abstractmethod
    def _init(self, station_config: StationConfig) -> dict:
        pass
