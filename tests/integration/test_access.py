"""Logins, protected pages and REST runs, through the real HTTP and Socket.IO interfaces.

A ``Browser`` loads the start page, keeps its cookies and opens a socket, like the web UI.
"""
import copy

import pytest

from tester.Operator import hash_password
from tests.conftest import DUTS_STANDARD, DUTS_SN_GENERATOR, login_client

RESULT_PAGES = ("/get_runs", "/show_report/1", "/generate_report/1", "/generate_report_pdf/1", "/get_report",
                "/get_report_pdf", "/get_available_tests", "/get_available_programs", "/get_available_duts",
                "/get_available_stations", "/query_test_results?test_names=x", "/api/calibrations")


class Browser:
    def __init__(self, tester):
        app = tester.interface.app
        self.http = app.test_client()
        self.http.get("/")
        self.new_tab(tester)

    def new_tab(self, tester):
        self.socket = tester.interface.sio.test_client(tester.interface.app, flask_test_client=self.http)

    def login(self, username="admin", password="admin"):
        self.socket.emit("login", {"username": username, "password": password})
        return self

    def last(self, event):
        got = [m["args"][0] for m in self.socket.get_received() if m["name"] == event]
        return got[-1] if got else None

    def operator(self):
        self.socket.emit("get_state")
        op = self.last("state")["tester"]["operator"]
        return op and op["username"]


def _duts(default_serial="", kind=None):
    d = copy.deepcopy(DUTS_STANDARD)
    prog = d["duts"][0]["programs"][0]
    prog["default_serial_number"] = default_serial
    if kind:
        prog["kind"] = kind
    return d


@pytest.fixture
def station(make_tester):
    t = make_tester(require_login=True)
    t.db.add_operator("op1", "Operator One", hash_password("secret"), "operator")
    return t


# ── one login per browser ────────────────────────────────────────────────────

def test_login_applies_to_one_browser_only(station):
    admin, other = Browser(station).login(), Browser(station)
    assert admin.operator() == "admin" and other.operator() is None
    assert admin.http.get("/api/health").status_code == 200
    assert other.http.get("/api/health").status_code == 403
    other.login("op1", "secret")
    assert (admin.operator(), other.operator()) == ("admin", "op1")
    assert other.http.get("/api/health").status_code == 403         # still not an admin
    admin.socket.emit("logout")
    assert (admin.operator(), other.operator()) == (None, "op1")


def test_login_is_shared_by_the_tabs_of_a_browser_and_survives_reload(station):
    b = Browser(station).login()
    b.new_tab(station)
    assert b.operator() == "admin"


def test_background_updates_reach_each_browser_with_its_own_operator(station):
    admin, op, nobody = Browser(station).login(), Browser(station).login("op1", "secret"), Browser(station)
    for b in (admin, op, nobody):
        b.socket.get_received()
    station._update_tester()                        # not caused by any browser
    seen = [b.last("tester")["operator"] for b in (admin, op, nobody)]
    assert [o and o["username"] for o in seen] == ["admin", "op1", None]


def test_failed_login_and_admin_replies_go_to_the_requester_only(station):
    admin, other = Browser(station).login(), Browser(station)
    admin.socket.get_received(), other.socket.get_received()
    other.login("admin", "wrong")
    assert other.last("login_result")["success"] is False
    assert admin.last("login_result") is None and other.operator() is None
    admin.socket.emit("list_operators")
    assert len(admin.last("operator_list")) == 2 and other.last("operator_list") is None


def test_run_is_recorded_under_the_operator_who_started_it(station):
    Browser(station).login()
    op = Browser(station).login("op1", "secret")
    op.socket.emit("set_serial", {"serial_number": "SN-OP1"})
    op.socket.emit("start_run")
    station.wait_for_test_end()
    run = station.db.get_run(1)
    assert (run.operator, run.serial_number) == ("Operator One", "SN-OP1")


def test_deactivated_operator_is_logged_out(station):
    admin, op = Browser(station).login(), Browser(station).login("op1", "secret")
    op_id = station.db.get_operator_by_username("op1")["id"]
    admin.socket.emit("update_operator", {"id": op_id, "display_name": "One", "role": "admin", "active": True})
    assert op.http.get("/api/health").status_code == 200            # promoted at once
    admin.socket.emit("update_operator", {"id": op_id, "display_name": "One", "role": "operator", "active": False})
    assert op.operator() is None and op.http.get("/get_runs").status_code == 401
    assert admin.operator() == "admin"


def test_session_cookie_is_not_readable_by_scripts(station):
    header = station.interface.app.test_client().get("/").headers["Set-Cookie"]
    assert "tester_session=" in header and "HttpOnly" in header and "SameSite=Lax" in header


# ── results need a login ─────────────────────────────────────────────────────

def test_results_are_not_readable_without_login(station):
    station.serial_number = "SN-SECRET"
    station.run()
    station.wait_for_test_end()
    nobody, op = Browser(station), Browser(station).login("op1", "secret")
    assert {u: nobody.http.get(u).status_code for u in RESULT_PAGES} == dict.fromkeys(RESULT_PAGES, 401)
    assert {u: op.http.get(u).status_code for u in RESULT_PAGES} == dict.fromkeys(RESULT_PAGES, 200)

    nobody.socket.emit("get_state")
    state = nobody.last("state")
    assert state["run"] == [] and state["log"] == [] and state["tester"]["serial_number"] == ""
    assert "SN-SECRET" not in nobody.http.get("/req/").get_data(as_text=True)
    assert nobody.http.get("/").status_code == 200                  # the login page itself
    station._update_run()
    assert nobody.last("run") is None and op.last("run")


def test_station_without_login_is_open_as_before(make_tester):
    t = make_tester(require_login=False)
    t.run()
    t.wait_for_test_end()
    b = Browser(t)
    assert b.operator() == "admin"
    assert {b.http.get(u).status_code for u in RESULT_PAGES} == {200}


# ── REST runs ────────────────────────────────────────────────────────────────

def _post(client, program="Test Program", **extra):
    return client.post("/req/", json={"cmd": "run", "dut": "Test DUT", "program": program, **extra})


def test_rest_run_stores_the_serial_that_was_sent(make_tester):
    t = make_tester(_duts())
    r = _post(t.interface.app.test_client(), serial_number=" SN-9 ")
    assert r.status_code == 200
    t.wait_for_test_end()
    assert t.db.get_run(1).serial_number == "SN-9"


def test_rest_run_without_serial_is_refused_not_invented(make_tester):
    t = make_tester(_duts())
    t.serial_number = "LEFT-OVER"               # typed on the dashboard earlier
    r = _post(t.interface.app.test_client())
    assert r.status_code == 400 and b"serial_number is required" in r.data
    assert t.test_run is None or t.test_run.run_id is None
    assert t.db.get_runs() == "[]"


def test_rest_run_uses_the_programs_default_serial(make_tester):
    t = make_tester(_duts(default_serial="GOLD"))
    t.serial_number = "LEFT-OVER"
    assert _post(t.interface.app.test_client()).status_code == 200
    t.wait_for_test_end()
    assert t.db.get_run(1).serial_number == "GOLD"


def test_rest_maintenance_run_needs_no_serial(make_tester):
    t = make_tester(_duts(kind="self_test"))
    assert _post(t.interface.app.test_client()).status_code == 200
    t.wait_for_test_end()
    assert t.db.get_run(1).serial_number == ""


@pytest.mark.parametrize("serial", [True, 1.5, ["SN"], {"a": 1}])
def test_rest_run_rejects_a_serial_that_is_not_text(make_tester, serial):
    t = make_tester(_duts())
    assert _post(t.interface.app.test_client(), serial_number=serial).status_code == 400


def test_rest_run_rejects_a_serial_for_a_program_that_generates_them(make_tester):
    t = make_tester(DUTS_SN_GENERATOR)
    prog = t.active_dut.programs[0].name
    client = t.interface.app.test_client()
    url = {"cmd": "run", "dut": t.active_dut.name, "program": prog}
    assert client.post("/req/", json={**url, "serial_number": "SN-1"}).status_code == 400
    assert client.post("/req/", json=url).status_code == 200


def test_rest_client_logs_in_with_basic_credentials(station):
    client = station.interface.app.test_client()
    assert _post(client, serial_number="SN-1").status_code == 401
    assert _post(login_client(client, "op1", "wrong"), serial_number="SN-1").status_code == 401
    assert _post(login_client(client, "op1", "secret"), serial_number="SN-1").status_code == 200
    station.wait_for_test_end()
    run = station.db.get_run(1)
    assert (run.serial_number, run.operator) == ("SN-1", "Operator One")
    assert Browser(station).operator() is None          # credentials of one request log nobody else in
