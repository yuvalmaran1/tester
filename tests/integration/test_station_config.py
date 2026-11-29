"""Station configuration: setup mode, schema-driven editing and traceability."""
import json
import uuid
from pathlib import Path

import pytest
from pydantic import BaseModel, Field, SecretStr, ValidationError

from tester import Tester
from tester.Operator import verify_password
from tester.StationConfig import StationConfig
from tester.TesterConfig import TesterConfig
from tester.TesterIf import TesterIf

from conftest import DUTS_STANDARD


class HwStationConfig(StationConfig):
    psu_address: str = Field(title="PSU address")
    channels: int = Field(2, ge=1, le=8)
    api_key: SecretStr = SecretStr("")


class HwTester(Tester):
    fail_init = False

    def _init(self, station_config):
        if HwTester.fail_init:
            raise ConnectionError("PSU not reachable")
        self.init_calls = getattr(self, "init_calls", 0) + 1
        return {"psu": station_config.psu_address}

    def _close(self, assets):
        self.closed = assets


@pytest.fixture
def make_hw_tester(tmp_path, monkeypatch):
    monkeypatch.setattr(TesterIf, "run", lambda self: None)
    HwTester.fail_init = False

    def _factory(station=None, ui=True, require_login=False):
        subdir = tmp_path / str(uuid.uuid4())
        subdir.mkdir()
        (subdir / "duts.json").write_text(json.dumps(DUTS_STANDARD))
        if station is not None:
            (subdir / "station.json").write_text(
                station if isinstance(station, str) else json.dumps(station))
        cfg = TesterConfig(
            name="HW", db_config=str(subdir / "test.db"),
            station_config_file=str(subdir / "station.json"),
            duts_file=str(subdir / "duts.json"), log_dir=None, ui=ui,
            require_login=require_login, station_config_class=HwStationConfig,
        )
        t = HwTester(cfg)
        t.events = []
        capture = lambda name, data=None, *a, **kw: t.events.append((name, data))
        t.interface.emit_event = capture
        t.interface.reply_event = capture
        return t

    yield _factory


def _last(t, name):
    return next(d for n, d in reversed(t.events) if n == name)


def _station_file(t):
    with open(t.config.station_config_file) as f:
        return json.load(f)


def _run_and_wait(t):
    t.run()
    t.wait_for_test_end()


# ── Setup mode ────────────────────────────────────────────────────────────────

def test_missing_station_file_enters_setup_mode(make_hw_tester):
    t = make_hw_tester(station=None)

    assert t.setup_required
    assert "not found" in t.setup_error
    assert t.assets is None
    assert t.state["tester"]["setup_required"] is True
    with pytest.raises(RuntimeError, match="not ready: Station configuration file not found"):
        t.run()
    assert t._request_handler({"cmd": "run"})["code"] == 503


def test_invalid_station_file_reports_field_errors(make_hw_tester):
    t = make_hw_tester(station={"psu_address": "10.0.0.1", "channels": 99})

    assert t.setup_required
    assert [e["field"] for e in t.setup_errors] == ["channels"]


def test_failing_hardware_init_enters_setup_mode(make_hw_tester):
    HwTester.fail_init = True
    t = make_hw_tester(station={"psu_address": "10.0.0.1"})

    assert t.setup_required
    assert "PSU not reachable" in t.setup_error


def test_headless_tester_does_not_crash_on_invalid_station_file(make_hw_tester):
    t = make_hw_tester(station={"channels": 2}, ui=False)

    assert t.setup_required
    assert t.setup_reason == "invalid_config"
    with pytest.raises(RuntimeError, match="not ready: Station configuration is invalid"):
        t.run()


def test_init_exception_is_caught_and_reported(make_hw_tester):
    HwTester.fail_init = True
    t = make_hw_tester(station={"psu_address": "10.0.0.1"}, ui=False)

    tester_state = t.state["tester"]
    assert tester_state["setup_reason"] == "init_failed"
    assert tester_state["ready"] is False
    assert tester_state["setup_error"] == "Tester initialization failed: ConnectionError: PSU not reachable"
    assert "Traceback" in tester_state["setup_detail"]


def test_rest_api_reports_init_failure_with_503(make_hw_tester):
    HwTester.fail_init = True
    t = make_hw_tester(station={"psu_address": "10.0.0.1"})
    t.interface.get_state_handler = lambda: t.state
    client = t.interface.app.test_client()

    get = client.get("/req/")
    post = client.post("/req/", json={"cmd": "run", "dut": "Test DUT", "program": "Test Program"})

    assert get.status_code == 503
    assert "PSU not reachable" in json.loads(get.data)["error"]
    assert post.status_code == 503
    assert "PSU not reachable" in post.get_data(as_text=True)


def test_rest_api_reports_ready_tester_with_200(make_hw_tester):
    t = make_hw_tester(station={"psu_address": "10.0.0.1"})
    t.interface.get_state_handler = lambda: t.state

    response = t.interface.app.test_client().get("/req/")

    assert response.status_code == 200
    assert json.loads(response.data)["ready"] is True


def test_retry_init_recovers_after_hardware_becomes_available(make_hw_tester):
    HwTester.fail_init = True
    t = make_hw_tester(station={"psu_address": "10.0.0.1"})
    assert t.setup_required

    HwTester.fail_init = False
    t._retry_init_handler()

    assert not t.setup_required
    assert t.assets == {"psu": "10.0.0.1"}
    assert t.active_program.testsuites[0].testcases[0].assets == {"psu": "10.0.0.1"}
    assert t.state["tester"]["ready"] is True


# ── Reading the configuration ─────────────────────────────────────────────────

def test_get_station_config_returns_schema_and_masks_secrets(make_hw_tester):
    t = make_hw_tester(station={"psu_address": "10.0.0.1", "api_key": "s3cret"})

    t._get_station_config_handler()
    payload = _last(t, "station_config")

    assert payload["schema"]["properties"]["psu_address"]["title"] == "PSU address"
    assert payload["values"]["psu_address"] == "10.0.0.1"
    assert payload["values"]["channels"] == 2
    assert payload["values"]["api_key"] == ""
    assert payload["setup_required"] is False


def test_station_config_requires_admin(make_hw_tester):
    t = make_hw_tester(station={"psu_address": "10.0.0.1"}, require_login=True)

    t._get_station_config_handler()
    t._save_station_config_handler({"values": {"psu_address": "10.9.9.9"}})

    assert not any(n == "station_config" for n, _ in t.events)
    assert _last(t, "save_station_config_result")["error"] == "Admin access required"
    assert _station_file(t)["psu_address"] == "10.0.0.1"


# ── Saving ────────────────────────────────────────────────────────────────────

def test_save_invalid_values_does_not_write(make_hw_tester):
    t = make_hw_tester(station={"psu_address": "10.0.0.1"})

    t._save_station_config_handler({"values": {"psu_address": "10.0.0.1", "channels": 0}})

    res = _last(t, "save_station_config_result")
    assert res["success"] is False and res["saved"] is False
    assert res["errors"][0]["field"] == "channels"
    assert _station_file(t) == {"psu_address": "10.0.0.1"}


def test_save_writes_backup_preserves_unknown_keys_and_secrets(make_hw_tester):
    t = make_hw_tester(station={"psu_address": "10.0.0.1", "api_key": "s3cret", "legacy": 1})
    old_hash = t.station_config_hash

    t._save_station_config_handler({"values": {"psu_address": "10.0.0.2", "channels": 4, "api_key": ""}})

    assert _last(t, "save_station_config_result")["success"] is True
    data = _station_file(t)
    assert data["psu_address"] == "10.0.0.2"
    assert data["channels"] == 4
    assert data["api_key"] == "s3cret"
    assert data["legacy"] == 1
    backups = list(Path(t.config.station_config_file).parent.glob("station.json.*.bak"))
    assert len(backups) == 1
    assert json.loads(backups[0].read_text())["psu_address"] == "10.0.0.1"
    assert t.station_config_hash != old_hash


def test_save_reinitializes_hardware_and_rebuilds_duts(make_hw_tester):
    t = make_hw_tester(station={"psu_address": "10.0.0.1"})

    t._save_station_config_handler({"values": {"psu_address": "10.0.0.2"}})

    assert t.closed == {"psu": "10.0.0.1"}
    assert t.init_calls == 2
    assert t.assets == {"psu": "10.0.0.2"}
    tc = t.active_program.testsuites[0].testcases[0]
    assert tc.assets == {"psu": "10.0.0.2"}


def test_save_is_blocked_while_running(make_hw_tester):
    t = make_hw_tester(station={"psu_address": "10.0.0.1"})
    t.running = True
    try:
        t._save_station_config_handler({"values": {"psu_address": "10.0.0.2"}})
    finally:
        t.running = False

    assert _last(t, "save_station_config_result")["success"] is False
    assert _station_file(t)["psu_address"] == "10.0.0.1"


def test_runs_are_refused_while_a_configuration_is_being_applied(make_hw_tester):
    t = make_hw_tester(station={"psu_address": "10.0.0.1"})
    t.serial_number = "SN-1"
    attempts = []

    def init_and_try_to_run(station_config):
        with pytest.raises(RuntimeError, match="being applied"):
            t.run()
        attempts.append(t._request_handler({"cmd": "run"})["code"])
        return {"psu": station_config.psu_address}

    t._init = init_and_try_to_run
    t._save_station_config_handler({"values": {"psu_address": "10.0.0.2"}})

    assert attempts == [503]
    assert not t.running and not t.station_busy
    _run_and_wait(t)


def test_nested_secrets_are_masked_and_preserved(make_hw_tester):
    class Instrument(BaseModel):
        host: str
        token: SecretStr

    class NestedConfig(StationConfig):
        instruments: list[Instrument] = []

    t = make_hw_tester(station={"instruments": [{"host": "a", "token": "REAL"}]})
    t.station_cls = NestedConfig
    t._init = lambda station_config: {}

    t._get_station_config_handler()
    values = _last(t, "station_config")["values"]
    assert values["instruments"] == [{"host": "a", "token": ""}]

    values["instruments"][0]["host"] = "b"
    t._save_station_config_handler({"values": values})

    assert _last(t, "save_station_config_result")["success"] is True
    assert _station_file(t)["instruments"] == [{"host": "b", "token": "REAL"}]


def test_station_config_is_only_sent_to_the_requesting_client(make_hw_tester):
    t = make_hw_tester(station={"psu_address": "10.0.0.1"})
    del t.interface.emit_event, t.interface.reply_event
    requester = t.interface.sio.test_client(t.interface.app)
    other = t.interface.sio.test_client(t.interface.app)
    requester.get_received(), other.get_received()

    requester.emit("get_station_config")

    assert [m["name"] for m in requester.get_received()] == ["station_config"]
    assert other.get_received() == []


def test_first_run_setup_requires_new_admin_password(make_hw_tester):
    t = make_hw_tester(station=None, require_login=True)
    t._login_handler({"username": "admin", "password": "admin"})

    t._get_station_config_handler()
    assert _last(t, "station_config")["require_admin_password"] is True

    t._save_station_config_handler({"values": {"psu_address": "10.0.0.1"}, "admin_password": "admin"})
    assert _last(t, "save_station_config_result")["errors"][0]["field"] == "admin_password"
    assert t.setup_required

    t._save_station_config_handler({"values": {"psu_address": "10.0.0.1"}, "admin_password": "n3w-pass"})

    assert _last(t, "save_station_config_result")["success"] is True
    assert not t.setup_required
    assert t.state["tester"]["setup_required"] is False
    admin = t.db.get_operator_by_username("admin")
    assert verify_password("n3w-pass", admin["password_hash"])


def test_save_with_failing_init_stays_in_setup_mode(make_hw_tester):
    t = make_hw_tester(station=None)
    HwTester.fail_init = True

    t._save_station_config_handler({"values": {"psu_address": "10.0.0.1"}})

    res = _last(t, "save_station_config_result")
    assert res["saved"] is True and res["success"] is False
    assert "PSU not reachable" in res["error"]
    assert t.setup_required
    assert _station_file(t)["psu_address"] == "10.0.0.1"


# ── Traceability ──────────────────────────────────────────────────────────────

def test_run_stores_station_config_hash(make_hw_tester):
    t = make_hw_tester(station={"psu_address": "10.0.0.1"})
    t.serial_number = "SN-1"

    _run_and_wait(t)

    stored = t.db.get_run(t.test_run.run_id)
    assert len(stored.station_config_hash) == 64
    assert stored.station_config_hash == t.station_config_hash
