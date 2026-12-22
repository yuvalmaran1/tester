from flask import Flask, Response, has_request_context, jsonify, request, send_file, \
                  send_from_directory, render_template, stream_with_context
from flask_socketio import SocketIO
from enum import Enum
import os
import pathlib
import pyjson5 as json
import threading
from time import sleep
from .Sessions import COOKIE_NAME, SessionStore
from .TestLogger import TestLogger
from logging import StreamHandler

DEFAULT_PORT = 5050  # override with the TESTER_PORT environment variable; TESTER_HOST sets the listen address

DUT_IMAGE_PATH = pathlib.Path(__file__).parent.resolve().joinpath('Assets').joinpath('dut.png')
FRONTEND_BUILD_PATH = pathlib.Path(__file__).parent.joinpath('frontend')
FRONTEND_TEMPLATE_PATH = FRONTEND_BUILD_PATH
FRONTEND_STATIC_PATH = FRONTEND_BUILD_PATH.joinpath('_next').joinpath('static') #
FRONTEND_MEDIA_PATH = FRONTEND_STATIC_PATH.joinpath('media')

class EndpointAction(object):
    def __init__(self, action):
        self.action = action

    def __call__(self, *args, **kwargs):
        # Perform the action
        answer = self.action(**kwargs)

        if isinstance(answer, Response):
            self.response = answer
        else:
            self.response = Response(answer, status=200, headers={})

        # Send it
        return self.response

class TesterRequest(Enum):
    GetState = "get_state"
    CalibrationOverride = "calibration_override"
    State = "state"
    Tester = "tester"
    Log = "log"
    LogClear = "log_clear"
    ActiveDut = "active_dut"
    ActiveProgram = "active_program"
    RunState = "run"
    RunItem = "run_item"
    SetDut = "set_dut"
    SetConfiguration = "set_configuration"
    SetProgram = "set_program"
    StartRun = "start_run"
    StopRun = "stop_run"
    Reload = "reload"
    Attr = "attr"
    TestExecuteState = "test_execute_state"
    DialogResponse = "dialog_response"
    Login = "login"
    Logout = "logout"
    LoginResult = "login_result"
    ListOperators = "list_operators"
    AddOperator = "add_operator"
    UpdateOperator = "update_operator"
    DeleteOperator = "delete_operator"
    UpdateOperatorPassword = "update_operator_password"
    OperatorList = "operator_list"
    ClearDatabase = "clear_database"
    ClearDatabaseResult = "clear_database_result"
    GetStationConfig = "get_station_config"
    StationConfig = "station_config"
    SaveStationConfig = "save_station_config"
    SaveStationConfigResult = "save_station_config_result"
    RetryInit = "retry_init"
    SetSerial = "set_serial"
    SerialNumber = "serial_number"
    GetDutConfig = "get_dut_config"
    DutConfig = "dut_config"
    GetTestCatalog = "get_test_catalog"
    TestCatalog = "test_catalog"
    SaveDutConfig = "save_dut_config"
    SaveDutConfigResult = "save_dut_config_result"

class TesterIf:
    def __init__(self, ssl_cert_file=None, ssl_key_file=None) -> None:
        self.ssl_cert_file = ssl_cert_file
        self.ssl_key_file = ssl_key_file
        self.app = Flask('tester',template_folder=FRONTEND_TEMPLATE_PATH, static_folder=FRONTEND_STATIC_PATH)
        self.app.config['EXPLAIN_TEMPLATE_LOADING'] = True

        self.sio = SocketIO(self.app, async_mode='threading')
        self.sessions = SessionStore()
        self._clients: dict[str, str] = {}      # Socket.IO sid -> session key
        self._clients_lock = threading.Lock()
        self.personalise_handler = None         # (event, payload, operator) -> payload or None (do not send)
        self.is_authenticated_handler = None
        self.app.before_request(self._begin_session)
        self.app.after_request(self._send_session_cookie)
        self.connect_handler = None
        self.disconnect_handler = None
        self.start_run_handler = None
        self.stop_run_handler = None
        self.set_dut_handler = None
        self.set_configuration_handler = None
        self.set_program_handler = None
        self.get_dut_image_handler = None
        self.get_company_logo_handler = None
        self.get_app_icon_handler = None
        self.get_manual_handler = None
        self.get_report_handler = None
        self.get_pdf_report_handler = None
        self.get_runs_handler = None
        self.get_state_handler = None
        self.reload_handler = None
        self.attr_handler = None
        self.request_handler = None
        self.dialog_response_handler = None
        self.test_execute_state_handler = None
        self.get_available_tests_handler = None
        self.get_available_programs_handler = None
        self.get_available_duts_handler = None
        self.get_available_stations_handler = None
        self.query_test_results_handler = None
        self.login_handler = None
        self.logout_handler = None
        self.list_operators_handler = None
        self.add_operator_handler = None
        self.update_operator_handler = None
        self.delete_operator_handler = None
        self.update_operator_password_handler = None
        self.clear_database_handler = None
        self.get_station_config_handler = None
        self.save_station_config_handler = None
        self.retry_init_handler = None
        self.set_serial_handler = None
        self.get_dut_config_handler = None
        self.get_test_catalog_handler = None
        self.save_dut_config_handler = None
        self.list_manual_controls_handler = None
        self.get_manual_control_handler = None
        self.read_manual_control_handler = None
        self.invoke_manual_action_handler = None
        self.invoke_manual_console_handler = None
        self.upload_manual_file_handler = None
        self.get_station_lock_handler = None
        self.lock_station_handler = None
        self.unlock_station_handler = None
        self.get_config_history_handler = None
        self.get_sync_status_handler = None
        self.trigger_sync_handler = None
        self.init_upstream_handler = None
        self.download_db_backup_handler = None
        self.shutdown_app_handler = None
        self.calibration_override_handler = None
        self.get_calibrations_handler = None
        self.get_calibration_results_handler = None
        self.get_maintenance_log_handler = None
        self.get_health_handler = None
        self.downtime_handler = None
        self.add_maintenance_entry_handler = None
        self.report_fault_handler = None
        self.resolve_fault_handler = None
        self.maintenance_report_handler = None
        self.analysis_options_handler = None
        self.analysis_handler = None
        self.analysis_test_handler = None
        self.analysis_report_handler = None
        self.analysis_csv_handler = None
        self.register_request('connect', self._connect_handler)
        self.register_request('disconnect', self._disconnect_handler)
        self.register_request(TesterRequest.StartRun.value, self._start_run_handler)
        self.register_request(TesterRequest.StopRun.value, self._stop_run_handler)
        self.register_request(TesterRequest.CalibrationOverride.value, self._calibration_override_handler)
        self.register_request(TesterRequest.SetDut.value, self._set_dut_handler)
        self.register_request(TesterRequest.SetConfiguration.value, self._set_configuration_handler)
        self.register_request(TesterRequest.SetProgram.value, self._set_program_handler)
        self.register_request(TesterRequest.GetState.value, self._get_state_handler)
        self.register_request(TesterRequest.Reload.value, self._reload_handler)
        self.register_request(TesterRequest.Attr.value, self._attr_handler)
        self.register_request(TesterRequest.TestExecuteState.value, self._test_execute_state_handler)
        self.register_request(TesterRequest.DialogResponse.value, self._dialog_response_handler)
        self.register_request(TesterRequest.Login.value, self._login_handler)
        self.register_request(TesterRequest.Logout.value, self._logout_handler)
        self.register_request(TesterRequest.ListOperators.value, self._list_operators_handler)
        self.register_request(TesterRequest.AddOperator.value, self._add_operator_handler)
        self.register_request(TesterRequest.UpdateOperator.value, self._update_operator_handler)
        self.register_request(TesterRequest.DeleteOperator.value, self._delete_operator_handler)
        self.register_request(TesterRequest.UpdateOperatorPassword.value, self._update_operator_password_handler)
        self.register_request(TesterRequest.ClearDatabase.value, self._clear_database_handler)
        self.register_request(TesterRequest.GetStationConfig.value, self._get_station_config_handler)
        self.register_request(TesterRequest.SaveStationConfig.value, self._save_station_config_handler)
        self.register_request(TesterRequest.RetryInit.value, self._retry_init_handler)
        self.register_request(TesterRequest.SetSerial.value, self._set_serial_handler)
        self.register_request(TesterRequest.GetDutConfig.value, self._get_dut_config_handler)
        self.register_request(TesterRequest.GetTestCatalog.value, self._get_test_catalog_handler)
        self.register_request(TesterRequest.SaveDutConfig.value, self._save_dut_config_handler)
        self._add_endpoints()
        log_handler = SocketLogHandler(self)
        log_handler.setFormatter(TestLogger._fmt)
        TestLogger().addHandler(log_handler)

    def run(self):
        if bool(self.ssl_cert_file) != bool(self.ssl_key_file):
            raise ValueError("ssl_cert_file and ssl_key_file must be configured together")

        run_options = {
            'host': os.environ.get('TESTER_HOST', '0.0.0.0'),
            'port': int(os.environ.get('TESTER_PORT', DEFAULT_PORT)),
            'use_reloader': False,
            'allow_unsafe_werkzeug': True,
        }
        if self.ssl_cert_file:
            run_options['ssl_context'] = (self.ssl_cert_file, self.ssl_key_file)
        self.sio.run(self.app, **run_options)

    def _add_endpoints(self):
        self._add_endpoint(endpoint='/', endpoint_name='/', handler=self.index_handler)
        self._add_endpoint(endpoint='/results', endpoint_name='/results', handler=self.results_handler)
        self._add_endpoint(endpoint='/test-query', endpoint_name='/test-query', handler=self.test_query_handler)
        self._add_endpoint(endpoint='/admin', endpoint_name='/admin', handler=self.admin_handler)
        self._add_endpoint(endpoint='/dut-editor', endpoint_name='/dut-editor', handler=self.dut_editor_handler)
        self._add_endpoint(endpoint='/station-settings', endpoint_name='/station-settings', handler=self.station_settings_handler)
        self._add_endpoint(endpoint='/station-lock', endpoint_name='/station-lock', handler=self.station_lock_handler)
        self._add_endpoint(endpoint='/maintenance', endpoint_name='/maintenance', handler=self.maintenance_page_handler)
        self._add_endpoint(endpoint='/controls', endpoint_name='/controls', handler=self.controls_handler)
        self._add_endpoint(endpoint='/manifest.json', endpoint_name='/manifest.json', handler=self.manifest_handler)
        self._add_endpoint(endpoint='/favicon.ico', endpoint_name='/favicon.ico', handler=self.favicon_handler)
        self._add_endpoint(endpoint='/icon.svg', endpoint_name='/icon.svg', handler=self.favicon_handler)
        self._add_endpoint(endpoint='/<path:path>', endpoint_name='/<path:path>', handler=self.file_handler)
        self._add_endpoint(endpoint='/dut_image', endpoint_name='/dut_image', handler=self._get_dut_image_handler)
        self._add_endpoint(endpoint='/company_logo', endpoint_name='/company_logo', handler=self._get_company_logo_handler)
        self._add_endpoint(endpoint='/manual', endpoint_name='/manual', handler=self._get_manual_handler)
        self._add_endpoint(endpoint='/get_report', endpoint_name='/get_report', handler=self._get_report_handler, login=True)
        self._add_endpoint(endpoint='/get_report_pdf', endpoint_name='/get_report_pdf', handler=self._get_pdf_report_handler, login=True)
        self._add_endpoint(endpoint='/get_runs', endpoint_name='/get_runs', handler=self._get_runs_handler, login=True)
        self._add_endpoint(endpoint='/generate_report/<id>', endpoint_name='/generate_report/<id>', handler=self._generate_report_handler, login=True)
        self._add_endpoint(endpoint='/generate_report_pdf/<id>', endpoint_name='/generate_report_pdf/<id>', handler=self._generate_pdf_report_handler, login=True)
        self._add_endpoint(endpoint='/show_report/<id>', endpoint_name='/show_report/<id>', handler=self._show_report_handler, login=True)
        self._add_endpoint(endpoint='/get_available_tests', endpoint_name='/get_available_tests', handler=self._get_available_tests_handler, login=True)
        self._add_endpoint(endpoint='/get_available_programs', endpoint_name='/get_available_programs', handler=self._get_available_programs_handler, login=True)
        self._add_endpoint(endpoint='/get_available_duts', endpoint_name='/get_available_duts', handler=self._get_available_duts_handler, login=True)
        self._add_endpoint(endpoint='/get_available_stations', endpoint_name='/get_available_stations', handler=self._get_available_stations_handler, login=True)
        self._add_endpoint(endpoint='/query_test_results', endpoint_name='/query_test_results', handler=self._query_test_results_handler, login=True)
        self._add_endpoint(endpoint='/req/', endpoint_name='/req/', methods = ['GET', 'POST'], handler=self._request_handler)
        self._add_endpoint(endpoint='/api/controls', endpoint_name='/api/controls', methods=['GET'], handler=self._list_manual_controls_endpoint)
        self._add_endpoint(endpoint='/api/controls/<control_id>', endpoint_name='/api/controls/<control_id>', methods=['GET'], handler=self._get_manual_control_endpoint)
        self._add_endpoint(endpoint='/api/controls/<control_id>/readings', endpoint_name='/api/controls/<control_id>/readings', methods=['GET'], handler=self._read_manual_control_endpoint)
        self._add_endpoint(endpoint='/api/controls/<control_id>/actions/<action_name>', endpoint_name='/api/controls/<control_id>/actions/<action_name>', methods=['POST'], handler=self._invoke_manual_action_endpoint)
        self._add_endpoint(endpoint='/api/controls/<control_id>/console', endpoint_name='/api/controls/<control_id>/console', methods=['POST'], handler=self._invoke_manual_console_endpoint)
        self._add_endpoint(endpoint='/api/controls/<control_id>/upload', endpoint_name='/api/controls/<control_id>/upload', methods=['POST'], handler=self._upload_manual_file_endpoint)
        self._add_endpoint(endpoint='/api/station/lock', endpoint_name='/api/station/lock_get', methods=['GET'], handler=self._get_station_lock_endpoint)
        self._add_endpoint(endpoint='/api/station/lock', endpoint_name='/api/station/lock_post', methods=['POST'], handler=self._lock_station_endpoint)
        self._add_endpoint(endpoint='/api/station/unlock', endpoint_name='/api/station/unlock', methods=['POST'], handler=self._unlock_station_endpoint)
        self._add_endpoint(endpoint='/api/station/history', endpoint_name='/api/station/history', methods=['GET'], handler=self._get_config_history_endpoint)
        self._add_endpoint(endpoint='/api/station/sync', endpoint_name='/api/station/sync_get', methods=['GET'], handler=self._get_sync_status_endpoint)
        self._add_endpoint(endpoint='/api/station/sync', endpoint_name='/api/station/sync_post', methods=['POST'], handler=self._trigger_sync_endpoint)
        self._add_endpoint(endpoint='/api/station/sync/init', endpoint_name='/api/station/sync_init', methods=['POST'], handler=self._init_upstream_endpoint)
        self._add_endpoint(endpoint='/api/admin/db-backup', endpoint_name='/api/admin/db-backup', methods=['GET'], handler=self._download_db_backup_endpoint)
        self._add_endpoint(endpoint='/api/calibrations', endpoint_name='/api/calibrations', methods=['GET'], handler=self._get_calibrations_endpoint, login=True)
        self._add_endpoint(endpoint='/api/calibrations/<cal_id>/results', endpoint_name='/api/calibrations/results', methods=['GET'], handler=self._get_calibration_results_endpoint, login=True)
        self._add_endpoint(endpoint='/api/maintenance/log', endpoint_name='/api/maintenance/log', methods=['GET'], handler=self._get_maintenance_log_endpoint)
        self._add_endpoint(endpoint='/api/maintenance/entries', endpoint_name='/api/maintenance/entries', methods=['POST'], handler=self._add_maintenance_entry_endpoint)
        self._add_endpoint(endpoint='/api/maintenance/faults', endpoint_name='/api/maintenance/faults', methods=['POST'], handler=self._report_fault_endpoint)
        self._add_endpoint(endpoint='/api/maintenance/faults/<fault_id>/resolve', endpoint_name='/api/maintenance/faults/resolve', methods=['POST'], handler=self._resolve_fault_endpoint)
        self._add_endpoint(endpoint='/api/maintenance/report.pdf', endpoint_name='/api/maintenance/report', methods=['GET'], handler=self._maintenance_report_endpoint)
        for path, name, args in (('', 'analysis_handler', ()), ('/options', 'analysis_options_handler', ()),
                                 ('/test', 'analysis_test_handler', ()), ('/export.csv', 'analysis_csv_handler', ()),
                                 ('/report.pdf', 'analysis_report_handler', ('pdf',)),
                                 ('/report.html', 'analysis_report_handler', ('html',))):
            self._add_endpoint(endpoint=f'/api/analysis{path}', endpoint_name=f'/api/analysis{path}', methods=['GET'],
                               handler=self._analysis_endpoint(name, *args), login=True)
        self._add_endpoint(endpoint='/api/app/shutdown', endpoint_name='/api/app/shutdown', methods=['POST'], handler=self._shutdown_app_endpoint)
        self._add_endpoint(endpoint='/api/health', endpoint_name='/api/health', methods=['GET'], handler=self._get_health_endpoint)
        self._add_endpoint(endpoint='/api/health/downtime', endpoint_name='/api/health/downtime', methods=['POST'], handler=self._downtime_endpoint)

    def _add_endpoint(self, endpoint=None, endpoint_name=None, handler=None, methods=None, login=False):
        """Register *endpoint*; with ``login`` it answers 401 unless the caller is logged in."""
        action = handler
        if login:
            def action(**kwargs):
                if self.is_authenticated_handler and not self.is_authenticated_handler():
                    return self._json_response({"error": "Authentication required"}, 401)
                return handler(**kwargs)
        self.app.add_url_rule(endpoint, endpoint_name, EndpointAction(action), methods=methods)

    # ── sessions (one login per browser) ─────────────────────────────────────

    def _begin_session(self):
        token = request.cookies.get(COOKIE_NAME)
        if not SessionStore.valid_token(token):
            request.environ['tester.new_session'] = SessionStore.new_token()

    def _send_session_cookie(self, response):
        token = request.environ.get('tester.new_session')
        if token:
            response.set_cookie(COOKIE_NAME, token, httponly=True, samesite='Lax', secure=request.is_secure)
        return response

    def session_key(self) -> str | None:
        """Key of the browser session of the request being handled (None outside a request)."""
        if not has_request_context():
            return None
        token = request.cookies.get(COOKIE_NAME)
        if SessionStore.valid_token(token):
            return token
        sid = getattr(request, 'sid', None)     # a socket whose page never got the cookie
        return f'sid:{sid}' if sid else request.environ.get('tester.new_session')

    def register_request(self, req: str, handler):
        self.sio.on_event(req, handler=handler)

    #: Events whose content depends on who receives them (see Tester._personalise).
    PERSONAL_EVENTS = frozenset(('state', 'tester', 'run', 'run_item', 'log'))

    def emit_event(self, evt: str, payload: dict = None):
        if evt not in self.PERSONAL_EVENTS or self.personalise_handler is None:
            self.sio.emit(evt, payload)
            return
        with self._clients_lock:
            clients = list(self._clients.items())
        by_session = {}
        for sid, key in clients:
            if key not in by_session:
                by_session[key] = self.personalise_handler(evt, payload, self.sessions.get(key))
            if by_session[key] is not None:
                self.sio.emit(evt, by_session[key], to=sid)

    def reply_event(self, evt: str, payload: dict = None):
        """Emit only to the client whose Socket.IO event is being handled (broadcast outside a request)."""
        sid = getattr(request, 'sid', None) if has_request_context() else None
        if sid:
            if evt in self.PERSONAL_EVENTS and self.personalise_handler is not None:
                payload = self.personalise_handler(evt, payload, self.sessions.get(self.session_key()))
                if payload is None:
                    return
            self.sio.emit(evt, payload, to=sid)
        else:
            self.sio.emit(evt, payload)

    def index_handler(self):
        return render_template("index.html")

    def results_handler(self):
        return render_template("results.html")

    def test_query_handler(self):
        return render_template("test-query.html")

    def admin_handler(self):
        return render_template("admin.html")

    def dut_editor_handler(self):
        return render_template("dut-editor.html")

    def station_settings_handler(self):
        return render_template("station-settings.html")

    def station_lock_handler(self):
        return render_template("station-lock.html")

    def maintenance_page_handler(self):
        return render_template("maintenance.html")

    def controls_handler(self):
        return render_template("controls.html")

    def _json_response(self, payload: dict, status: int = 200) -> Response:
        resp = jsonify(payload)
        resp.status_code = status
        return resp

    def _list_manual_controls_endpoint(self):
        if not self.list_manual_controls_handler:
            return self._json_response({"controls": []}, 200)
        payload, status = self.list_manual_controls_handler()
        return self._json_response(payload, status)

    def _get_manual_control_endpoint(self, control_id):
        if not self.get_manual_control_handler:
            return self._json_response({"error": "Not configured"}, 503)
        payload, status = self.get_manual_control_handler(control_id)
        return self._json_response(payload, status)

    def _get_station_lock_endpoint(self):
        if not self.get_station_lock_handler:
            return self._json_response({"error": "Not configured"}, 503)
        payload, status = self.get_station_lock_handler()
        return self._json_response(payload, status)

    def _lock_station_endpoint(self):
        if not self.lock_station_handler:
            return self._json_response({"error": "Not configured"}, 503)
        body = request.get_json(silent=True) or {}
        payload, status = self.lock_station_handler(body)
        return self._json_response(payload, status)

    def _unlock_station_endpoint(self):
        if not self.unlock_station_handler:
            return self._json_response({"error": "Not configured"}, 503)
        body = request.get_json(silent=True) or {}
        payload, status = self.unlock_station_handler(body)
        return self._json_response(payload, status)

    def _get_config_history_endpoint(self):
        if not self.get_config_history_handler:
            return self._json_response({"error": "Not configured"}, 503)
        try:
            limit = int(request.args.get("limit", 100))
        except (TypeError, ValueError):
            limit = 100
        payload, status = self.get_config_history_handler(limit=max(1, min(500, limit)))
        return self._json_response(payload, status)

    def _calibration_override_handler(self, data=None):
        if self.calibration_override_handler:
            self.calibration_override_handler(data)

    def _get_calibrations_endpoint(self):
        if not self.get_calibrations_handler:
            return self._json_response({"error": "Not configured"}, 503)
        payload, status = self.get_calibrations_handler()
        return self._json_response(payload, status)

    def _get_calibration_results_endpoint(self, cal_id):
        if not self.get_calibration_results_handler:
            return self._json_response({"error": "Not configured"}, 503)
        payload, status = self.get_calibration_results_handler(cal_id)
        return self._json_response(payload, status)

    def _get_maintenance_log_endpoint(self):
        if not self.get_maintenance_log_handler:
            return self._json_response({"error": "Not configured"}, 503)
        payload, status = self.get_maintenance_log_handler(dict(request.args))
        return self._json_response(payload, status)

    def _add_maintenance_entry_endpoint(self):
        if not self.add_maintenance_entry_handler:
            return self._json_response({"error": "Not configured"}, 503)
        payload, status = self.add_maintenance_entry_handler(request.get_json(silent=True) or {})
        return self._json_response(payload, status)

    def _report_fault_endpoint(self):
        if not self.report_fault_handler:
            return self._json_response({"error": "Not configured"}, 503)
        payload, status = self.report_fault_handler(request.get_json(silent=True) or {})
        return self._json_response(payload, status)

    def _resolve_fault_endpoint(self, fault_id):
        if not self.resolve_fault_handler:
            return self._json_response({"error": "Not configured"}, 503)
        payload, status = self.resolve_fault_handler(fault_id, request.get_json(silent=True) or {})
        return self._json_response(payload, status)

    def _maintenance_report_endpoint(self):
        if not self.maintenance_report_handler:
            return self._json_response({"error": "Not configured"}, 503)
        payload, extra = self.maintenance_report_handler(dict(request.args))
        if isinstance(payload, dict):
            return self._json_response(payload, extra)
        resp = Response(payload, mimetype='application/pdf')
        disposition = 'attachment' if request.args.get('download') else 'inline'
        resp.headers['Content-Disposition'] = f'{disposition}; filename="{extra}"'
        return resp

    def _analysis_endpoint(self, name, *extra):
        """Endpoint for one of the ``analysis_*`` handlers: JSON, or a file to show or download."""
        def endpoint():
            handler = getattr(self, name)
            if not handler:
                return self._json_response({"error": "Not configured"}, 503)
            try:
                answer = handler(request.args, *extra)
            except ValueError as e:
                return self._json_response({"error": str(e)}, 400)
            if len(answer) == 2:
                return self._json_response(*answer)
            content, mimetype, filename = answer
            resp = Response(content, mimetype=mimetype)
            disposition = 'attachment' if request.args.get('download') or mimetype == 'text/csv' else 'inline'
            resp.headers['Content-Disposition'] = f'{disposition}; filename="{filename}"'
            return resp
        return endpoint

    def _get_sync_status_endpoint(self):
        if not self.get_sync_status_handler:
            return self._json_response({"error": "Not configured"}, 503)
        payload, status = self.get_sync_status_handler()
        return self._json_response(payload, status)

    def _trigger_sync_endpoint(self):
        if not self.trigger_sync_handler:
            return self._json_response({"error": "Not configured"}, 503)
        payload, status = self.trigger_sync_handler()
        return self._json_response(payload, status)

    def _init_upstream_endpoint(self):
        if not self.init_upstream_handler:
            return self._json_response({"error": "Not configured"}, 503)
        payload, status = self.init_upstream_handler()
        return self._json_response(payload, status)

    def _download_db_backup_endpoint(self):
        if not self.download_db_backup_handler:
            return self._json_response({"error": "Not configured"}, 503)
        return self.download_db_backup_handler()

    def _shutdown_app_endpoint(self):
        if not self.shutdown_app_handler:
            return self._json_response({"error": "Not configured"}, 503)
        body = request.get_json(silent=True) or {}
        payload, status = self.shutdown_app_handler(body)
        return self._json_response(payload, status)

    def _get_health_endpoint(self):
        if not self.get_health_handler:
            return self._json_response({"error": "Not configured"}, 503)
        payload, status = self.get_health_handler()
        return self._json_response(payload, status)

    def _downtime_endpoint(self):
        if not self.downtime_handler:
            return self._json_response({"error": "Not configured"}, 503)
        payload, status = self.downtime_handler(request.get_json(silent=True) or {})
        return self._json_response(payload, status)

    def _read_manual_control_endpoint(self, control_id):
        if not self.read_manual_control_handler:
            return self._json_response({"error": "Not configured"}, 503)
        raw_names = request.args.get('names')
        names = [n.strip() for n in raw_names.split(',') if n.strip()] if raw_names else None
        payload, status = self.read_manual_control_handler(control_id, names=names)
        return self._json_response(payload, status)

    def _invoke_manual_action_endpoint(self, control_id, action_name):
        if not self.invoke_manual_action_handler:
            return self._json_response({"success": False, "error": "Not configured"}, 503)
        body = request.get_json(silent=True)
        if body is None:
            params = {}
        elif isinstance(body, dict):
            params = body.get("params", body) if "params" in body and len(body) == 1 and isinstance(body["params"], dict) else body
        else:
            return self._json_response({"success": False, "error": "JSON object expected"}, 400)
        payload, status = self.invoke_manual_action_handler(control_id, action_name, params)
        return self._json_response(payload, status)

    def _invoke_manual_console_endpoint(self, control_id):
        if not self.invoke_manual_console_handler:
            return self._json_response({"success": False, "error": "Not configured"}, 503)
        body = request.get_json(silent=True) or {}
        command = body.get("command") if isinstance(body, dict) else None
        if not isinstance(command, str) or not command.strip():
            return self._json_response({"success": False, "error": "Non-empty 'command' string is required"}, 400)
        payload, status = self.invoke_manual_console_handler(control_id, command.strip())
        return self._json_response(payload, status)

    def _upload_manual_file_endpoint(self, control_id):
        if not self.upload_manual_file_handler:
            return self._json_response({"success": False, "error": "Not configured"}, 503)
        uploaded = request.files.get("file")
        if uploaded is None or not uploaded.filename:
            return self._json_response({"success": False, "error": "No file uploaded"}, 400)
        payload, status = self.upload_manual_file_handler(control_id, uploaded.filename, uploaded.read())
        return self._json_response(payload, status)

    def favicon_handler(self):
        icon = self.get_app_icon_handler() if self.get_app_icon_handler else None
        if icon:
            return send_file(icon)
        return send_from_directory(FRONTEND_BUILD_PATH, 'icon.svg', mimetype='image/svg+xml')

    def manifest_handler(self):
        return send_from_directory(FRONTEND_BUILD_PATH, 'build-manifest.json')

    def file_handler(self, path):
        return send_from_directory(FRONTEND_BUILD_PATH, path)

    def _get_report_handler(self):
        if self.get_report_handler:
            report_str, report_name = self.get_report_handler()
            return Response(report_str,
                            mimetype="text/json",
                            headers={"Content-disposition":
                                f"attachment; filename={report_name}.html"})

    def _get_pdf_report_handler(self):
        if self.get_pdf_report_handler:
            report_bytes, report_name = self.get_pdf_report_handler()
            return Response(report_bytes,
                            mimetype="application/pdf",
                            headers={"Content-disposition":
                                f"attachment; filename={report_name}.pdf"})

    def _get_runs_handler(self):
        if self.get_runs_handler:
            runs = self.get_runs_handler()
            return Response(runs, mimetype="text/json")

    def _generate_report_handler(self, id):
        if self.get_report_handler:
            report_str, report_name = self.get_report_handler(id)
            return Response(report_str,
                            mimetype="text/html",
                            headers={"Content-disposition":
                                f"attachment; filename={report_name}.html"})

    def _generate_pdf_report_handler(self, id):
        if self.get_pdf_report_handler:
            report_bytes, report_name = self.get_pdf_report_handler(id)
            return Response(report_bytes,
                            mimetype="application/pdf",
                            headers={"Content-disposition":
                                f"attachment; filename={report_name}.pdf"})

    def _show_report_handler(self, id):
        if self.get_report_handler:
            report_str, _ = self.get_report_handler(id)
            return Response(report_str, mimetype="text/html")

    def _request_handler(self):
        if request.method == 'GET':
            tester = self.get_state_handler()["tester"]
            if self.personalise_handler is not None:
                tester = self.personalise_handler(TesterRequest.Tester.value, tester)
            if tester.get("ready", True):
                return Response(json.dumps(tester), mimetype="text/json")
            # 503 tells REST clients the tester cannot run tests; the body says why
            body = dict(tester, error=tester.get("setup_error") or "Tester not ready")
            return Response(json.dumps(body), status=503, mimetype="text/json")
        elif request.method == 'POST' and self.request_handler:
            rsp = self.request_handler(request.json)
            if rsp:
                return Response(rsp["data"], status=rsp["code"], mimetype="text/plain")

    def _get_dut_image_handler(self):
        img = None
        if self.get_dut_image_handler:
            img = self.get_dut_image_handler()
        if img is None:
            img = DUT_IMAGE_PATH

        return send_file(img, mimetype='image/png')

    def _get_company_logo_handler(self):
        logo = self.get_company_logo_handler() if self.get_company_logo_handler else None
        if logo is None:
            return Response(status=404)
        return send_file(logo)

    def _get_manual_handler(self):
        manual = self.get_manual_handler() if self.get_manual_handler else None
        if manual is None:
            return Response(status=404)
        return send_file(manual, mimetype='application/pdf')

    def _get_available_tests_handler(self):
        if self.get_available_tests_handler:
            tests = self.get_available_tests_handler()
            return Response(json.dumps(tests), mimetype="text/json")
        return Response(json.dumps([]), mimetype="text/json")

    def _get_available_programs_handler(self):
        if self.get_available_programs_handler:
            programs = self.get_available_programs_handler()
            return Response(json.dumps(programs), mimetype="text/json")
        return Response(json.dumps([]), mimetype="text/json")

    def _get_available_duts_handler(self):
        if self.get_available_duts_handler:
            duts = self.get_available_duts_handler()
            return Response(json.dumps(duts), mimetype="text/json")
        return Response(json.dumps([]), mimetype="text/json")

    def _get_available_stations_handler(self):
        if self.get_available_stations_handler:
            stations = self.get_available_stations_handler()
            return Response(json.dumps(stations), mimetype="text/json")
        return Response(json.dumps([]), mimetype="text/json")

    def _query_test_results_handler(self):
        if self.query_test_results_handler:
            try:
                # Get query parameters - support both old and new parameter names
                test_name = request.args.get('test_name')
                test_names = request.args.get('test_names')
                program = request.args.get('program')
                programs = request.args.get('programs')
                dut = request.args.get('dut')
                duts = request.args.get('duts')
                result = request.args.get('result')
                results = request.args.get('results')
                start_date = request.args.get('start_date')
                end_date = request.args.get('end_date')

                # Build query parameters dict - prefer new parameter names
                query_params = {
                    'test_names': test_names,
                    'test_name': test_name,  # fallback for backward compatibility
                    'programs': programs,
                    'program': program,  # fallback for backward compatibility
                    'duts': duts,
                    'dut': dut,  # fallback for backward compatibility
                    'stations': request.args.get('stations'),
                    'kinds': request.args.get('kinds'),
                    'results': results,
                    'result': result,  # fallback for backward compatibility
                    'start_date': start_date,
                    'end_date': end_date
                }

                # Remove None values
                query_params = {k: v for k, v in query_params.items() if v is not None}

                results = self.query_test_results_handler(query_params)
                return Response(json.dumps(results), mimetype="text/json")
            except Exception as e:
                print(f"Error in query_test_results_handler: {e}")
                return Response(json.dumps({"error": str(e)}), mimetype="text/json", status=500)
        return Response(json.dumps([]), mimetype="text/json")

    def _connect_handler(self, event):
        with self._clients_lock:
            self._clients[request.sid] = self.session_key()
        if self.connect_handler:
            self.connect_handler()

    def _disconnect_handler(self, *_reason):
        with self._clients_lock:
            key = self._clients.pop(request.sid, None)
        if key and key.startswith('sid:'):
            self.sessions.set(key, None)
        if self.disconnect_handler:
            self.disconnect_handler()

    def _start_run_handler(self):
        if self.start_run_handler:
            self.start_run_handler()

    def _stop_run_handler(self):
        if self.stop_run_handler:
            self.stop_run_handler()

    def _set_dut_handler(self, data):
        if self.set_dut_handler:
            self.set_dut_handler(data)

    def _set_configuration_handler(self, data):
        if self.set_configuration_handler:
            self.set_configuration_handler(data)

    def _set_program_handler(self, data):
        if self.set_program_handler:
            self.set_program_handler(data)

    def _get_state_handler(self):
        if self.get_state_handler:
            state = self.get_state_handler()
            self.reply_event(TesterRequest.State.value, state)

    def _reload_handler(self):
        if self.reload_handler:
            self.reload_handler()

    def _attr_handler(self, attr):
        if self.attr_handler:
            self.attr_handler(attr)

    def _test_execute_state_handler(self, data):
        if self.test_execute_state_handler:
            self.test_execute_state_handler(data)

    def _dialog_response_handler(self, response, data):
        if self.dialog_response_handler:
            self.dialog_response_handler(response, data)

    def _login_handler(self, data):
        if self.login_handler:
            self.login_handler(data)

    def _logout_handler(self):
        if self.logout_handler:
            self.logout_handler()

    def _list_operators_handler(self):
        if self.list_operators_handler:
            self.list_operators_handler()

    def _add_operator_handler(self, data):
        if self.add_operator_handler:
            self.add_operator_handler(data)

    def _update_operator_handler(self, data):
        if self.update_operator_handler:
            self.update_operator_handler(data)

    def _delete_operator_handler(self, data):
        if self.delete_operator_handler:
            self.delete_operator_handler(data)

    def _update_operator_password_handler(self, data):
        if self.update_operator_password_handler:
            self.update_operator_password_handler(data)

    def _clear_database_handler(self, data=None):
        if self.clear_database_handler:
            self.clear_database_handler(data)

    def _get_station_config_handler(self, data=None):
        if self.get_station_config_handler:
            self.get_station_config_handler()

    def _save_station_config_handler(self, data=None):
        if self.save_station_config_handler:
            self.save_station_config_handler(data)

    def _retry_init_handler(self, data=None):
        if self.retry_init_handler:
            self.retry_init_handler()

    def _set_serial_handler(self, data):
        if self.set_serial_handler:
            self.set_serial_handler(data)

    def _get_dut_config_handler(self, data=None):
        if self.get_dut_config_handler:
            self.get_dut_config_handler()

    def _get_test_catalog_handler(self, data=None):
        if self.get_test_catalog_handler:
            self.get_test_catalog_handler()

    def _save_dut_config_handler(self, data=None):
        if self.save_dut_config_handler:
            self.save_dut_config_handler(data)


class SocketLogHandler(StreamHandler):
    _FLUSH_INTERVAL_S = 0.1

    def __init__(self, interface):
        StreamHandler.__init__(self)
        self.interface = interface
        self._buf_lock = threading.Lock()
        self._buf = []
        self._timer = None

    def _flush_buf(self):
        with self._buf_lock:
            self._timer = None
            if not self._buf:
                return
            batch = ''.join(self._buf)
            self._buf.clear()
        self.interface.emit_event(TesterRequest.Log.value, batch)

    def emit(self, record):
        msg = self.format(record) + '\n'
        with self._buf_lock:
            self._buf.append(msg)
            if self._timer is None:
                timer = threading.Timer(self._FLUSH_INTERVAL_S, self._flush_buf)
                timer.daemon = True
                self._timer = timer
                timer.start()
