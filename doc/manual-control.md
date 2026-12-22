# Manual Instrument Control

The framework includes a plugin system for operating ATE instruments and drivers manually from the web UI (`/controls`) and REST API (`/api/controls/*`). Each registered component automatically gets a sub-button under **Manual Control** in the sidebar and a schema-driven UI with live readings, parameterized actions, confirmation dialogs, and an optional raw command console.

See [`example_tester/instruments/manual_controls.py`](../example_tester/instruments/manual_controls.py) for a complete working example.

---

## Quick Start

### 1. Define a `ManualControl` subclass

Keep your hardware drivers decoupled from the framework by writing a thin `ManualControl` adapter (or subclass `ManualControl` directly if you prefer):

```python
from enum import Enum
from typing import Annotated
from pydantic import Field
from tester import ManualControl, manual_action, manual_console, manual_reading


class Rail(str, Enum):
    V3_3 = "3v3"
    V5_0 = "5v"


class PowerSupplyControl(ManualControl):
    id = "psu"                         # URL slug (?device=psu)
    name = "Power Supply"              # Sidebar & page title
    description = "Bench PSU controls"
    admin_only = True                  # default: True (restrict to admins)
    poll_interval_s = 1.5              # default auto-refresh interval (s)
    auto_poll = True                   # default: False; start with Auto-refresh switched on

    def __init__(self, psu) -> None:
        super().__init__()
        self._psu = psu

    @manual_reading("Output Voltage", unit="V", order=1)
    def voltage(self) -> float:
        return self._psu.measure_voltage()

    @manual_action("Set Voltage", order=1)
    def set_voltage(
        self,
        volts: Annotated[float, Field(ge=0.0, le=60.0, title="Voltage (V)")] = 12.0,
    ) -> float:
        self._psu.set_voltage(volts)
        return volts

    @manual_action("Measure Rail", order=2)
    def measure_rail(
        self,
        rail: Annotated[Rail, Field(title="Rail")] = Rail.V3_3,
    ) -> dict:
        return {"rail": rail.value, "volts": self._psu.measure_voltage(rail.value)}

    @manual_action(
        "Power Off",
        confirm="Disable DUT power output?",
        danger=True,
        order=3,
    )
    def power_off(self) -> dict:
        self._psu.power_off()
        return {"output": False}

    @manual_console("SCPI Console", placeholder="*IDN? | VOUT1?")
    def scpi(self, command: str) -> str:
        return self._psu.query(command)
```

### 2. Register it in `Tester._init()`

```python
class MyTester(Tester):
    def _init(self, station_config):
        psu = MyPowerSupply(station_config.psu_port)
        self.register_manual_control(PowerSupplyControl(psu))
        return {"psu": psu}
```

**Auto-discovery:** If any value in the `dict` or `@dataclass` returned by `_init()` is already a `ManualControl` instance, or exposes a `manual_control() -> ManualControl` method, the framework registers it automatically.

Whenever an admin saves **Station Settings** or retries initialization, the registry is cleared and rebuilt from `_init()`, and connected browsers update their sidebar automatically.

---

## Decorators & UI Generation

| Decorator | Purpose | UI Representation |
|---|---|---|
| `@manual_reading(label, *, unit="", group="", description="", order=0, hidden=False)` | Zero-argument live measurement or status getter. Errors are isolated per reading. Set `hidden=True` to feed UI state/options without showing a telemetry chip. | Metric card in **Live Readings** with manual Refresh and Auto-refresh switch. |
| `@manual_action(label, *, group="", description="", confirm=None, danger=False, params_model=None, order=0, ui=None)` | Invokable command. Parameters are validated with Pydantic and converted to JSON Schema. Optional `ui` dict enables `dual_buttons`, `toggle`, `dynamic_options`, and `file_fields` (editable path + Browse upload picker). | Card in **Actions** with auto-generated JSONForms inputs (or custom `ui` controls), optional confirmation dialog, execution duration, and formatted return value. |
| `@manual_console(label="Raw Console", *, placeholder="...", description="")` | Interactive `(self, command: str)` handler. | Terminal-style **Raw Console** with command input and scrollable history. |

### Instrument Display Panel & UI Hints

- **7-segment instrument front panel (`ManualControl.display`)**: Set `display = {"type": "seven_segment", "brand": "...", "model": "...", "channels": [...], "indicators": [...], "embed_action": "..."}` on a `ManualControl` subclass to render a dark-bezel glowing 7-segment LED display with status LEDs and optional embedded setpoint + ON/OFF controls.
  - `sync_fields: {"<action field>": "<reading>"}` keeps the embedded setpoint inputs in step with the instrument: each time readings refresh, the field takes the reading's value (for example `{"volts": "vset", "amps": "iset"}` from `VSET1?` / `ISET1?`), so a setpoint changed on the instrument's own front panel shows up in the UI. A field the user is currently editing is not overwritten.
- **Auto-refresh**: the **Live Readings** Auto-refresh switch polls every `poll_interval_s` seconds. Set `auto_poll = True` (class attribute or constructor argument) to have it switched on when the page opens. A refresh is skipped while the previous one is still in flight, so slow instruments are never queried by overlapping requests.
- **Action UI hints (`ui={...}`)**:
  - `mode: "dual_buttons"` — renders side-by-side colored buttons (e.g. green `ON` / red `OFF`) synced to `state_reading`, automatically greying out the currently active button.
  - `mode: "toggle"` — renders a live Switch bound to `state_reading` so external state changes update dynamically.
  - `dynamic_options` — populates dropdown `enum` choices from a live reading (e.g. available COM ports).
  - `file_fields` — renders an editable path field paired with a **Browse** button that uploads the chosen file via `POST /api/controls/<id>/upload`.

### Parameter schemas

- **Inferred from type hints:** Annotate parameters with `float`, `int`, `bool`, `str`, `Enum`, `Literal[...]`, or `Annotated[T, Field(title=..., ge=..., le=..., description=...)]`.
- **Explicit Pydantic model:** Pass `params_model=MyBaseModel` to `@manual_action(...)` when you want reusable models or custom Pydantic validators.
- **Return values:** Primitives render inline; flat `dict`s and `@dataclass` instances render as key/value tables; nested structures render as formatted JSON.
- **Groups:** Set `group="Power"` / `group="Sensors"` on readings and actions to automatically render filter tabs for complex instruments.

---

## Access Control & Safety

- **Admin-only by default:** `ManualControl.admin_only` defaults to `True`. Non-admin operators do not see admin-only controls in the sidebar and receive `403 Forbidden` from the REST API. Set `admin_only = False` on a control class or instance to allow regular operators.
- **Mutual exclusion with test runs:**
  - All manual reads, actions, and console commands return `409 Conflict` while a test run is active (`running=True`) or station configuration is being applied (`station_busy=True`), and `503 Service Unavailable` while in setup mode.
  - Starting an automated test run is refused while a manual operation is in flight.
- **Thread safety & audit log:** Each `ManualControl` serializes concurrent calls with an internal `RLock`, and every action/console invocation is logged via `TestLogger` with the operator's username.

---

## REST API

All endpoints return JSON and enforce the same authentication, role, and run-lock checks as the web UI:

| Method & Path | Description |
|---|---|
| `GET /api/controls` | List manual controls visible to the current operator. |
| `GET /api/controls/<id>` | Full descriptor for a control (groups, readings, action JSON Schemas, defaults, console). |
| `GET /api/controls/<id>/readings` | Read all telemetry values (optional `?names=a,b` filter). |
| `POST /api/controls/<id>/actions/<action>` | Validate JSON body and invoke an action (`400` on validation error, `200` with `{success, result|error, duration_ms}`). |
| `POST /api/controls/<id>/console` | Invoke the raw console with `{"command": "..."}`. |
| `POST /api/controls/<id>/upload` | Upload a file (`multipart/form-data`, field `file`) for `file_fields` actions; returns `{success, path, filename, size}`. |
