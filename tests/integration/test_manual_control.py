"""Tests for ManualControl plugin registration, schema generation, locking, and REST API."""
from __future__ import annotations

import dataclasses
import json
from enum import Enum
from pathlib import Path
from typing import Annotated

import pytest
from pydantic import BaseModel, Field

from tester import (
    ManualControl,
    StationConfig,
    Tester,
    TesterConfig,
    manual_action,
    manual_console,
    manual_reading,
)
from tester.Operator import hash_password
from conftest import DUTS_STANDARD


class Mode(str, Enum):
    AUTO = "auto"
    MANUAL = "manual"


@dataclasses.dataclass
class StatusSnapshot:
    voltage: float
    enabled: bool


class PowerParams(BaseModel):
    volts: float = Field(12.0, ge=0.0, le=60.0, title="Voltage (V)")
    amps: float = Field(1.0, ge=0.0, le=5.0, title="Current Limit (A)")


class FakeInstrumentControl(ManualControl):
    id = "fake-psu"
    name = "Fake PSU"
    description = "Simulated programmable power supply"

    def __init__(self, *, admin_only: bool = True):
        super().__init__(admin_only=admin_only)
        self.volts = 0.0
        self.amps = 0.0
        self.enabled = False
        self.fail_current = False
        self.last_console = ""

    @manual_reading("Output Voltage", unit="V", group="Power", order=1)
    def voltage(self) -> float:
        return self.volts

    @manual_reading("Output Current", unit="A", group="Power", order=2)
    def current(self) -> float:
        if self.fail_current:
            raise RuntimeError("sensor disconnected")
        return self.amps

    @manual_action("Set Voltage", group="Power", order=1)
    def set_voltage(
        self,
        volts: Annotated[float, Field(ge=0.0, le=60.0, title="Voltage (V)")] = 5.0,
    ) -> float:
        self.volts = volts
        return self.volts

    @manual_action("Configure Power", group="Power", params_model=PowerParams, order=2)
    def configure_power(self, volts: float, amps: float) -> StatusSnapshot:
        self.volts = volts
        self.amps = amps
        self.enabled = True
        return StatusSnapshot(voltage=self.volts, enabled=self.enabled)

    @manual_action("Set Mode", group="System", order=3)
    def set_mode(self, mode: Mode = Mode.AUTO) -> str:
        return mode.value

    @manual_action("Explode", group="System", confirm="Really explode?", danger=True, order=4)
    def explode(self) -> None:
        raise RuntimeError("boom")

    @manual_console("SCPI Console", placeholder="*IDN?")
    def raw_command(self, command: str) -> str:
        self.last_console = command
        if command == "FAIL":
            raise RuntimeError("bad command")
        return f"OK:{command}"


class OperatorVisibleControl(ManualControl):
    id = "fixture-led"
    name = "Fixture LED"
    admin_only = False

    @manual_action("Blink")
    def blink(self) -> bool:
        return True


class _AutoProvider:
    def __init__(self, ctrl: ManualControl):
        self._ctrl = ctrl

    def manual_control(self) -> ManualControl:
        return self._ctrl


@dataclasses.dataclass
class _DemoAssets:
    psu: FakeInstrumentControl
    led: _AutoProvider


class ControlTester(Tester):
    def __init__(self, cfg: TesterConfig, *, auto_discover: bool = False):
        self._auto_discover = auto_discover
        self.init_count = 0
        super().__init__(cfg)

    def _init(self, station_config: StationConfig):
        self.init_count += 1
        psu = FakeInstrumentControl(admin_only=True)
        led = OperatorVisibleControl()
        if self._auto_discover:
            return _DemoAssets(psu=psu, led=_AutoProvider(led))
        self.register_manual_control(psu)
        self.register_manual_control(led)
        return {"psu": psu, "led": led}


def _make_control_tester(tmp_path: Path, *, require_login: bool = False, auto_discover: bool = False) -> ControlTester:
    duts_file = tmp_path / "duts.json"
    duts_file.write_text(json.dumps(DUTS_STANDARD), encoding="utf-8")
    station_file = tmp_path / "station.json"
    station_file.write_text(json.dumps({}), encoding="utf-8")
    cfg = TesterConfig(
        name="ControlTest",
        description="Manual control test",
        version="0.1.0",
        db_config=str(tmp_path / "test.db"),
        duts_file=str(duts_file),
        log_dir=None,
        ui=False,
        require_login=require_login,
        station_config_file=str(station_file),
    )
    return ControlTester(cfg, auto_discover=auto_discover)


def test_describe_generates_inlined_json_schemas():
    ctrl = FakeInstrumentControl()
    desc = ctrl.describe()

    assert desc["id"] == "fake-psu"
    assert desc["admin_only"] is True
    assert desc["groups"] == ["Power", "System"]
    assert [r["name"] for r in desc["readings"]] == ["voltage", "current"]

    actions = {a["name"]: a for a in desc["actions"]}
    assert actions["set_voltage"]["has_params"] is True
    assert actions["set_voltage"]["defaults"] == {"volts": 5.0}
    assert actions["set_voltage"]["schema"]["properties"]["volts"]["maximum"] == 60.0

    # Enum $ref should be inlined for JSONForms compatibility
    mode_schema = actions["set_mode"]["schema"]
    assert "$defs" not in mode_schema
    assert mode_schema["properties"]["mode"]["enum"] == ["auto", "manual"]
    assert actions["set_mode"]["defaults"] == {"mode": "auto"}

    assert actions["explode"]["confirm"] == "Really explode?"
    assert actions["explode"]["danger"] is True
    assert desc["console"]["label"] == "SCPI Console"


def test_readings_isolate_per_reading_errors():
    ctrl = FakeInstrumentControl()
    ctrl.volts = 24.5
    ctrl.fail_current = True

    res = ctrl.read_all()
    assert res["readings"]["voltage"] == {"value": 24.5, "unit": "V", "ok": True}
    assert res["readings"]["current"]["ok"] is False
    assert "sensor disconnected" in res["readings"]["current"]["error"]


def test_rest_api_list_describe_read_invoke_and_console(tmp_path):
    tester = _make_control_tester(tmp_path)
    client = tester.interface.app.test_client()

    # List controls
    resp = client.get("/api/controls")
    assert resp.status_code == 200
    ids = [c["id"] for c in resp.get_json()["controls"]]
    assert ids == ["fake-psu", "fixture-led"]

    # State includes manual_controls for the sidebar
    assert [c["id"] for c in tester.state["tester"]["manual_controls"]] == ["fake-psu", "fixture-led"]

    # Describe
    resp = client.get("/api/controls/fake-psu")
    assert resp.status_code == 200
    assert resp.get_json()["name"] == "Fake PSU"

    # Invoke action with params_model + dataclass return
    resp = client.post("/api/controls/fake-psu/actions/configure_power", json={"volts": 30.0, "amps": 2.5})
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["success"] is True
    assert body["result"] == {"voltage": 30.0, "enabled": True}

    # Readings reflect updated state
    resp = client.get("/api/controls/fake-psu/readings")
    assert resp.status_code == 200
    readings = resp.get_json()["readings"]
    assert readings["voltage"]["value"] == 30.0
    assert readings["current"]["value"] == 2.5

    # Validation error returns 400
    resp = client.post("/api/controls/fake-psu/actions/set_voltage", json={"volts": 999.0})
    assert resp.status_code == 400
    assert resp.get_json()["success"] is False
    assert resp.get_json()["errors"]

    # Driver exception returns success=False cleanly
    resp = client.post("/api/controls/fake-psu/actions/explode", json={})
    assert resp.status_code == 200
    assert resp.get_json()["success"] is False
    assert "boom" in resp.get_json()["error"]

    # Console command
    resp = client.post("/api/controls/fake-psu/console", json={"command": "*IDN?"})
    assert resp.status_code == 200
    assert resp.get_json()["result"] == "OK:*IDN?"

    # Unknown control / action -> 404
    assert client.get("/api/controls/nope").status_code == 404
    assert client.post("/api/controls/fake-psu/actions/nope", json={}).status_code == 404


def test_admin_only_default_access_control(tmp_path):
    tester = _make_control_tester(tmp_path, require_login=True)
    client = tester.interface.app.test_client()

    # Unauthenticated -> 403
    assert client.get("/api/controls").status_code == 403
    assert client.get("/api/controls/fake-psu").status_code == 403
    assert tester.state["tester"]["manual_controls"] == []

    # Log in as regular operator -> sees only admin_only=False control
    tester.db.add_operator("op1", "Operator One", hash_password("secret"), "operator")
    tester._login_handler({"username": "op1", "password": "secret"})

    resp = client.get("/api/controls")
    assert resp.status_code == 200
    assert [c["id"] for c in resp.get_json()["controls"]] == ["fixture-led"]
    assert client.get("/api/controls/fake-psu").status_code == 403
    assert client.post("/api/controls/fixture-led/actions/blink", json={}).status_code == 200

    # Log in as admin -> sees all controls
    tester._login_handler({"username": "admin", "password": "admin"})
    resp = client.get("/api/controls")
    assert [c["id"] for c in resp.get_json()["controls"]] == ["fake-psu", "fixture-led"]
    assert client.get("/api/controls/fake-psu").status_code == 200


def test_mutual_exclusion_with_test_runs(tmp_path):
    tester = _make_control_tester(tmp_path)
    client = tester.interface.app.test_client()

    # Simulate an active test run -> manual operations refused with 409
    tester.running = True
    try:
        assert client.get("/api/controls/fake-psu/readings").status_code == 409
        assert client.post("/api/controls/fake-psu/actions/set_voltage", json={"volts": 10.0}).status_code == 409
        assert client.post("/api/controls/fake-psu/console", json={"command": "*IDN?"}).status_code == 409
    finally:
        tester.running = False

    # Simulate an in-flight manual op -> run() refuses to start
    with tester._enter_manual_op():
        with pytest.raises(RuntimeError, match="manual control operation is in progress"):
            tester.run()


def test_auto_discovery_and_station_reload(tmp_path):
    tester = _make_control_tester(tmp_path, auto_discover=True)
    assert set(tester._manual_controls.keys()) == {"fake-psu", "fixture-led"}
    assert tester.init_count == 1

    # Applying station config clears and re-registers controls cleanly
    tester._apply_station_config(tester.station_config)
    assert tester.init_count == 2
    assert set(tester._manual_controls.keys()) == {"fake-psu", "fixture-led"}


def test_execute_checkboxes_restricted_to_admin(tmp_path):
    tester = _make_control_tester(tmp_path, require_login=True)
    tester.db.add_operator("op1", "Operator One", hash_password("secret"), "operator")
    tester._login_handler({"username": "op1", "password": "secret"})

    tc = tester.active_program.testsuites[0].testcases[0]
    assert tc.config.skip is False

    # Non-admin attempt to toggle checkbox is ignored
    tester._test_execute_state_handler({
        "test_id": f"{tester.active_program.testsuites[0].name}_{tc.config.name}",
        "execute": False,
        "type": "testcase",
    })
    assert tc.config.skip is False

    # Admin can toggle checkbox
    tester._login_handler({"username": "admin", "password": "admin"})
    tester._test_execute_state_handler({
        "test_id": f"{tester.active_program.testsuites[0].name}_{tc.config.name}",
        "execute": False,
        "type": "testcase",
    })
    assert tc.config.skip is True


def test_dialog_grants_manual_controls_during_run_including_non_admin(tmp_path):
    tester = _make_control_tester(tmp_path, require_login=True)
    client = tester.interface.app.test_client()

    tester.db.add_operator("op1", "Operator One", hash_password("secret"), "operator")
    tester._login_handler({"username": "op1", "password": "secret"})

    # Outside a dialog, regular operator cannot access admin-only fake-psu
    assert client.get("/api/controls/fake-psu").status_code == 403

    tester.running = True
    try:
        # Without a dialog grant, active run still blocks manual control
        assert client.post("/api/controls/fixture-led/actions/blink", json={}).status_code == 409

        # Opening a dialog granting fake-psu allows even a non-admin operator to use it during the run
        tester.dialog.display_non_blocking(
            title="Manual Operation",
            manual_controls=["fake-psu"],
            responses=[tester.dialog.Response.Exit],
        )
        encoded = tester.dialog.encode()
        assert encoded["manual_controls"] == ["fake-psu"]
        assert encoded["responses"] == ["Exit"]

        assert client.get("/api/controls/fake-psu").status_code == 200
        resp = client.post("/api/controls/fake-psu/actions/set_voltage", json={"volts": 12.5})
        assert resp.status_code == 200
        assert resp.get_json()["success"] is True
        assert client.get("/api/controls/fake-psu/readings").status_code == 200
        assert client.post("/api/controls/fake-psu/console", json={"command": "*IDN?"}).status_code == 200

        # Non-granted controls remain blocked during the run
        assert client.post("/api/controls/fixture-led/actions/blink", json={}).status_code == 409

        # Closing the dialog revokes the grant immediately
        tester.dialog.close()
        assert client.get("/api/controls/fake-psu").status_code == 403
        assert client.post("/api/controls/fake-psu/actions/set_voltage", json={"volts": 5.0}).status_code == 403
    finally:
        tester.dialog.close()
        tester.running = False

