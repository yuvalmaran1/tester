# User Guide

This guide walks through everything needed to build a complete tester using the framework.

## Table of Contents

1. [Overview of the hierarchy](#1-overview-of-the-hierarchy)
2. [Subclassing Tester](#2-subclassing-tester)
3. [Station configuration](#3-station-configuration)
4. [Writing test cases](#4-writing-test-cases)
5. [duts.json reference](#5-dutsjson-reference)
6. [Test programs and test suites](#6-test-programs-and-test-suites)
7. [Attributes (attr)](#7-attributes-attr)
8. [Skip / infoonly](#8-skip--infoonly)
9. [Programmatic control (no UI)](#9-programmatic-control-no-ui)

---

## 1. Overview of the Hierarchy

```
Tester
└── Dut  (one or more physical device types)
    ├── setup / cleanup  (DUT-level; runs once before/after all suites)
    ├── TestSuite  (a logical group of related tests; defined on the DUT)
    │   ├── setup  (runs before tests in this suite; if it fails, tests are skipped)
    │   ├── TestCase  (one measurable quantity)
    │   └── cleanup  (runs after tests in this suite regardless of results)
    └── TestProgram  (a named sequence of TestSuites; defined on the DUT)
        └── references to TestSuites (ordered, may repeat, may override attr)
```

A **DUT** represents a type of hardware (e.g. "Board Rev A"). A DUT can have multiple **programs** (e.g. "Quick Sanity", "Full Production"). Each program is an ordered list of **test suites** selected from the DUT's suite pool. When the operator presses Run, the selected program executes from top to bottom.

---

## 2. Subclassing Tester

Every tester application starts by subclassing `Tester` and implementing `_init()`:

```python
from tester import Tester, TesterConfig
from tester.StationConfig import StationConfig

class MyTester(Tester):
    def __init__(self):
        cfg = TesterConfig(
            name="My Production Tester",
            description="Tests the 3V3 power rails",
            version="2.1.0",
            db_config="./results.db",          # SQLite path (or PostgreSQL URL)
            setup_file="./station.json",        # fallback config file
            duts_file="./duts.json",
            log_dir="./logs",                   # None to disable file logging
            ui=True,                            # False to skip Flask startup
            station_config_file="./station.json",
            station_config_class=MyStationConfig,
            debug_reload=False,                 # True to reload test modules on each run
        )
        super().__init__(cfg)

    def _init(self, station_config: MyStationConfig) -> "MyAssets":
        """
        Called once at startup. Open hardware connections here.
        Return an assets dataclass whose fields your test cases will receive.
        """
        return MyAssets(
            instrument=MyInstrument(station_config.serial_port),
            psu=MyPowerSupply(station_config.ip_address),
        )

if __name__ == "__main__":
    MyTester()
```

`_init()` receives the validated `StationConfig` subclass and returns the **assets** object. Assets are shared across all test cases and all runs without re-initialisation.

### Assets dataclass

Define assets as a `@dataclass` so that every `_execute()` implementation has IDE auto-complete and type-checking:

```python
from dataclasses import dataclass

@dataclass
class MyAssets:
    instrument: MyInstrument
    psu: MyPowerSupply
```

In every test case, annotate `assets` with this type:

```python
class SupplyVoltageTest(NumericTestCase):
    def _execute(self, config: TestConfig, assets: MyAssets, run_data: dict) -> float:
        return assets.psu.measure_3v3()   # full IDE auto-complete
```

The framework does not enforce the type — it passes whatever `_init()` returns — but using a dataclass makes errors obvious at development time.

### TesterConfig fields

| Field | Required | Description |
|---|---|---|
| `name` | yes | Display name shown in the UI and reports |
| `version` | yes | Your application version string |
| `db_config` | yes | SQLite file path or `postgresql://...` URL |
| `duts_file` | yes | Path to `duts.json` |
| `setup_file` | yes | Path to a JSON file used as fallback station config |
| `description` | no | Shown in the UI subtitle |
| `log_dir` | no | Directory for log files; `None` disables file logging |
| `ui` | no | `True` (default) starts the Flask server; `False` skips it |
| `station_config_file` | no | Path to station JSON (preferred over `setup_file`) |
| `station_config_class` | no | Pydantic `StationConfig` subclass to validate the file |
| `debug_reload` | no | `True` reloads test modules each run — useful during development |

Use `tester.paths.app_path()` for files shipped with the tester (`duts.json`, assets) and `data_path()` for files it writes (`station.json`, database, logs). From source both point to the script's folder; an installed tester keeps data in `C:\ProgramData\<app_id>` — see [Windows Installer](installer.md).

---

## 3. Station Configuration

`StationConfig` is a [Pydantic](https://docs.pydantic.dev/) `BaseModel` that validates the per-station JSON file. Subclass it to declare the hardware parameters for your bench:

```python
from tester.StationConfig import StationConfig

class MyStationConfig(StationConfig):
    serial_port: str = "COM1"
    ip_address: str = "192.168.1.1"
    calibration_offset: float = 0.0
    use_external_clock: bool = False
```

Fields not present in the JSON file take their default values. Extra keys in the JSON file are silently ignored.

Every station also supports a built-in `ui_theme` setting. Use `"light"` or `"dark"`; when omitted, the UI starts in light mode:

```json
{
  "ui_theme": "dark",
  "serial_port": "COM3"
}
```

Operators can switch modes at any time using the theme button in the sidebar. The station setting is reapplied when the UI is reloaded.

Every station also has a built-in `station_id` setting: a unique name for the station (e.g. `"LAB-01"`) that is stored with every run, shown in reports and the Runs list, and offered as a filter on the Runs and Analysis pages. When left blank, the computer's hostname is used. Set it explicitly when several stations write to the same PostgreSQL database, so their runs can be told apart even if a PC is replaced or renamed.

The validated config object is passed to `_init()` and its fields are accessed by name:

```python
def _init(self, station_config: MyStationConfig) -> MyAssets:
    port = station_config.serial_port           # type: str
    offset = station_config.calibration_offset  # type: float
    return MyAssets(instrument=MyInstrument(port), ...)
```

### Editing the configuration from the UI

Admins edit `station.json` from **Admin Panel → Station Settings**. The form is generated from the `StationConfig` subclass's JSON Schema, so describe each field with `pydantic.Field` — the title becomes the label, the description becomes help text, and constraints (`ge`/`le`, `pattern`, `Literal` choices, …) are validated both in the browser and on the server:

```python
from pydantic import Field, SecretStr

class MyStationConfig(StationConfig):
    serial_port: str = Field("COM1", title="Serial port", pattern=r"^COM\d+$")
    calibration_offset: float = Field(0.0, title="Calibration offset (V)", ge=-1, le=1)
    instrument_password: SecretStr = SecretStr("")   # shown as a password field, never sent to the browser
```

On **Save and apply**, the framework:

1. validates the values with the Pydantic model (nothing is written if validation fails);
2. keeps a timestamped backup of the previous file next to it (`station.json.<timestamp>.bak`);
3. writes the new file atomically — keys unknown to the model are preserved, and a blank secret field keeps its stored value;
4. calls the optional `_close(assets)` hook, then `_init()` with the new configuration, and rebuilds the DUTs so test cases receive the new assets;
5. logs the change with the admin's username.

Saving is blocked while a run is in progress. The file is rewritten as plain JSON, so comments in a hand-written `station.json` are not kept — use field descriptions instead.

Implement `_close()` if `_init()` opens connections that must be released before they are reopened:

```python
def _close(self, assets: MyAssets) -> None:
    assets.instrument.close()
```

### Setup mode and initialization failures

The tester never exits because of its station configuration or hardware. When `station.json` is missing or invalid, or `_init()` raises (e.g. an instrument is unreachable), the exception is caught and logged with its traceback, and the tester keeps running in **setup mode**:

- Runs are refused — from the UI, from `tester.run()` (raises `RuntimeError("tester not ready: …")`) and from the REST API (`503`, see [Programmatic Control](#9-programmatic-control-no-ui)).
- The web UI shows a full-screen overlay on every page. For a failed `_init()` it reads **Tester initialization failed** with the exception type and message, an expandable traceback, and a **Retry initialization** button for any logged-in operator (useful after powering on an instrument). For a missing or invalid file it shows **Station setup** with per-field errors.
- Admins also get the station settings form in the overlay. Saving a valid configuration re-runs `_init()`; if it succeeds the overlay disappears.
- If the default `admin`/`admin` account is still in use, saving also requires choosing a new admin password.

This applies to headless testers (`ui=False`) as well; check `tester.setup_required` / `tester.setup_error` after construction.

### Traceability

The SHA-256 of `station.json` is stored with every run (`runs.station_config_hash`) and shown as **Station Hash** in the HTML and PDF reports, alongside the `duts.json` **Config Hash**.

Each run also records the **station ID**, the computer's **hostname**, the **framework**, **Python** and **OS** versions (shown in the report's *Test Station* section), any **run metadata** (see [Run Metadata](utilities.md#run-metadata)), and — when the run stopped early — the **stop reason** and the operator who pressed Stop.

If the tester stops during a run (power loss, crash, forced exit), the next start closes that run as **ABORTED**, with the stop reason *Interrupted: the tester stopped during the run*. The results stored up to then are kept, its end time is that of the last stored result, and it is reported and synced like any other run. Its log and attachments are lost, because they are written when a run ends.

Every run also gets a **run UUID** (`runs.run_uuid`), the same in the local and upstream databases, and its start and end times with the station's UTC offset (`runs.started_at` / `runs.ended_at`, ISO 8601). Reports show the offset next to the start time, e.g. *15:04:05 21/12/2026 (UTC+02:00)*. See [Schema Reference](DATABASE_SETUP.md#schema-reference) for the database tables and the schema version.

---

## 4. Writing Test Cases

Each test case is a class that inherits from one of the five result-type base classes (see [Test Result Types](test-result-types.md)). You implement one method: `_execute()`.

```python
from tester.TestResults.NumericTestResult import NumericTestCase
from tester.TestConfig import TestConfig

class SupplyVoltageTest(NumericTestCase):
    def _execute(self, config: TestConfig, assets: MyAssets, run_data: dict) -> float:
        # config.tolerance   → {"min": 3.2, "max": 3.4}
        # config.attr        → merged attr dict (program + suite + test level)
        # config.name        → "3.3V Rail"
        # config.unit        → "V"
        # assets             → typed dataclass from _init()
        # run_data           → plain dict shared across all tests in this run
        return assets.psu.measure_3v3()
```

Rules:
- Return the measured value. The framework calls `result.evaluate()` automatically.
- Raise any exception to mark the test as **ERROR** (the exception message is stored as the comment).
- Call `self.set_comment("note")` to attach a free-text comment to the result.
- Raise `AbortRunException` (imported from `tester.TestUtil`) to stop the entire run gracefully.

### run_data — sharing data between test cases

`run_data` is a plain `dict` created empty at the start of every run and passed to every `_execute()`. Use it to pass data produced by one test to a subsequent test:

```python
class CaptureWaveformTest(PassFailTestCase):
    def _execute(self, config, assets: MyAssets, run_data: dict) -> TestResult.TestEval:
        run_data['waveform'] = assets.scope.capture()   # store for later
        return TestResult.TestEval.PASS

class AnalyseWaveformTest(NumericTestCase):
    def _execute(self, config, assets: MyAssets, run_data: dict) -> float:
        waveform = run_data['waveform']                  # read from earlier test
        return waveform.peak_voltage()
```

Key properties of `run_data`:
- **Fresh each run** — starts as `{}` at the beginning of every run, so data never leaks between runs.
- **Destroyed after run** — set to `None` once the run completes, allowing large objects (waveforms, images) to be garbage-collected.
- **Shared across all suites** — DUT setup, suite setup/cleanup, and DUT cleanup all see the same dict.

### Setup and cleanup test cases

Setup and cleanup use `PassFailTestCase`. If a **suite setup** returns anything other than `PASS`, all test cases in that suite are automatically skipped (but cleanup still runs):

```python
from tester.TestResults.PassFailTestResult import PassFailTestCase
from tester.TestResult import TestResult

class PowerOnSetup(PassFailTestCase):
    def _execute(self, config, assets: MyAssets, run_data: dict) -> TestResult.TestEval:
        if not assets.psu.power_on():
            return TestResult.TestEval.FAIL
        return TestResult.TestEval.PASS

class PowerOffCleanup(PassFailTestCase):
    def _execute(self, config, assets: MyAssets, run_data: dict) -> TestResult.TestEval:
        assets.psu.power_off()
        return TestResult.TestEval.PASS
```

---

## 5. duts.json Reference

`duts.json` is a JSON5 file (comments allowed, trailing commas OK) with a single top-level key `"duts"` containing an array of DUT objects.

Admins can also edit it from the browser with the [DUT Editor](ui.md#dut-editor-dut-editor). The editor writes plain JSON, so `//` comments are not kept; any item can instead carry a `"_comment"` string (shown as **Notes** in the editor), which the framework ignores.

### Full structure

```jsonc
{
  "duts": [
    {
      // --- Identity ---
      "name":        "Board Rev A",          // shown in UI and reports
      "description": "Main controller PCB",
      "product_id":  "PCB-001-A",
      "image":       "./assets/board.png",   // shown in reports (relative to duts.json)

      // --- DUT-level attributes (inherited by all suites/tests) ---
      "attr": { "hw_rev": "A" },

      // --- DUT-level setup / cleanup (optional) ---
      // If setup fails, ALL test suites are skipped.
      "module":  "tests.generic",
      "setup":   "PowerOnSetup",
      "cleanup": "PowerOffCleanup",

      // --- Test suite pool (referenced by programs) ---
      "testsuites": [
        {
          "name":   "Power Rails",
          "module": "tests.power_tests",
          "setup":   "RailsSetup",    // optional
          "cleanup": "RailsCleanup",  // optional
          "attr": { "supply_voltage": 3.3 },
          "decimals": 3,              // optional: default display precision of the suite's numeric tests
          "testcases": [
            {
              "name":      "3.3V Rail",
              "test":      "VoltageTest",
              "module":    "tests.power_tests",  // optional: overrides suite module
              "tolerance": { "min": 3.2, "max": 3.4 },
              "unit":      "V",
              "decimals":  4,       // optional: digits after the point when shown (value and limits); overrides the suite
              "infoonly":  false,   // true → result is always INFOONLY, never PASS/FAIL
              "abortonfailure": false, // true → a FAIL/ERROR stops the run (cleanups still run)
              "skip":      false,   // true → skipped by default
              "attr":      {}       // test-level attr override
            }
          ]
        }
      ],

      // --- Programs ---
      "programs": [
        {
          "name":        "Production",
          "description": "Full production test",
          // JSON Schema for editable attributes shown in the UI
          "attr_schema": {
            "type": "object",
            "properties": {
              "fw_version": { "type": "string", "description": "FW version under test" }
            }
          },
          "attr": { "fw_version": "1.0.0" },
          // Ordered list of suites to run (strings or objects)
          "testsuites": [
            "Power Rails",          // simple: just the suite name
            {                       // object: custom display name + attr override
              "testsuite": "Power Rails",
              "name":      "Power Rails (High Voltage)",
              "attr":      { "supply_voltage": 5.0 }
            },
            {
              "testsuite": "Power Rails",
              "reps":      3         // repeat this suite 3 times (→ Rep#1, Rep#2, Rep#3)
            }
          ]
        }
      ]
    }
  ]
}
```

### Suite path files

For large projects, a test suite can live in its own JSON file and be referenced by path:

```jsonc
// duts.json
"testsuites": [
  { "path": "./suites/power_rails.json" }
]
```

```jsonc
// suites/power_rails.json
{
  "name": "Power Rails",
  "module": "tests.power_tests",
  "testcases": [...]
}
```

---

## 6. Test Programs and Test Suites

### Programs

A program selects an ordered subset of a DUT's suites, optionally customising them:

```jsonc
"programs": [
  {
    "name": "Quick Sanity",
    "testsuites": ["Power Rails"]   // single suite
  },
  {
    "name": "Full Production",
    "testsuites": [
      "Power Rails",
      "Communication",
      "Calibration"
    ]
  }
]
```

The same suite can appear multiple times in one program, with different `attr` overrides or repeated via `reps`.

### Admin-only programs

Set `"admin_only": true` on a program (e.g. calibration or engineering programs) to restrict it to operators with the `admin` role:

```jsonc
{ "name": "Calibration", "admin_only": true, "testsuites": ["Calibration"] }
```

Admin-only programs are hidden from the program list for other operators and cannot be selected or run by them — the backend refuses the run from the UI and returns `403` from the REST API. When an admin logs out while such a program is selected, the tester switches to the first program the next operator may use.

### Program kind (maintenance programs)

Every program has a `kind` that says what it is for. It is stored on each run as `run_kind`, shown on the Runs and Analysis pages (with a filter) and in the run report, and synced upstream unchanged:

| `kind` | Use |
|---|---|
| `production` (default) | Testing units |
| `calibration` | Station calibration |
| `self_test` | Station self-test |
| `verification` | Verification against a reference (golden) unit |

```jsonc
{ "name": "Station Calibration", "kind": "calibration", "admin_only": true, "testsuites": ["Calibration"] }
```

Maintenance programs (every kind except `production`) do not ask for a unit serial number. Set `"require_serial_number": true` to ask for one anyway (for example the serial of a reference unit), or `false` to stop a production program from asking. An `sn_generator` always takes precedence. Programs without `kind` behave exactly as before.

### Calibrations, self-tests and verifications

Declare each station calibration, self-test or reference verification in `duts.json`. Each is performed by an ordinary program of the matching `kind`, and stays valid for a number of days and/or production runs after its last passing run on the station:

```jsonc
"calibrations": [
  { "id": "dmm", "name": "DMM calibration", "kind": "calibration",
    "dut": "Station", "program": "DMM Calibration",
    "valid_days": 90, "lead_days": 7 },
  { "id": "selftest", "name": "Daily self-test", "kind": "self_test",
    "dut": "Station", "program": "Self-test", "valid_days": 1 }
]
```

Programs, test suites and test cases list what they need with `requires`. A program needs its own requirements, those of its suites that have a selected test case, and those of its selected test cases:

```jsonc
{ "name": "Production", "requires": ["selftest"], "testsuites": ["Main"] }
{ "name": "Output voltage", "test": "VoutTest", "requires": ["dmm"] }
```

When a required calibration has expired, failed, or never passed on this station, the dashboard shows why and the run is refused (REST: `403`). Unticking the tests that need it lets the run start. An admin can override for one run with a reason; the override is recorded in the audit history and in the run's report. Every run records the state of the calibrations it used, and the dashboard shows calibrations that are due soon.

Calibrations and self-tests can also be edited in the DUT Editor under **Calibrations & self-tests**, above the tree; each program, suite and test case picks what it needs under **Requires**.

A run started through an override is recorded as made with an invalid calibration and can never pass: if all its tests pass, its result is **INVALID**. Every run report has a **Calibration and Self-test** table with a row for the software release, one row per calibration and one for the station lock. When the tester declares no calibrations, or the program needs none, the section says **No Calibration Required** (the maintenance report says the same when none are declared). Calibration rows show the result at run start (PASS, EXPIRED, FAIL or NOT DONE), the run that last passed it (linked) with its date and operator, and the days or runs that were left. The station lock row shows who locked the station and when, with the manifest hash and note; it has no run or time left. Unlocked or drifted stations still get a warning banner at the top of the report.

The **Maintenance** page shows each calibration and self-test with its remaining days and runs, and the station's maintenance log: calibration, self-test and verification runs, calibration state changes and overrides, and manual entries. Operators add manual entries (component service or replacement, cleaning, instrument swap and so on) with a category, optional asset serial and free text; entries cannot be edited, so a correction is a new entry. The categories are set in `duts.json` (top-level `maintenance_categories`, editable in the DUT Editor under **Calibrations & self-tests**) so every station of the tester offers the same list; without it the built-in defaults are used. **View report (PDF)** prints the status and the log for the selected period; its calibration table matches the run report's, with the operator of each last passing run and the station lock as the last row.

**Faults (out of service).** When an instrument or the fixture is faulty, any logged-in operator reports it under **Faults** on the Maintenance page: the faulty asset, what is wrong, and what it blocks:

- **The whole station**: every run is refused (maintenance programs too; REST `/req/` returns `503`), the dashboard shows a red *Station out of service* banner and the Run button is disabled. There is no override; resolve the fault.
- **Only tests that require a calibration**: the chosen calibration or self-test shows as *Failed* with the fault as the reason, so exactly the tests that `require` it are blocked (an admin can still override one run, which is then INVALID).

Optionally link a calibration or self-test that must pass again after the repair. When it is fixed, anyone records what was done with **Resolve**; a linked calibration then stays *Failed* until its program passes in a run started after the resolution. Reports and resolutions are append-only maintenance log entries (*Fault reported* / *Fault resolved*), and open faults are printed at the top of the maintenance PDF. REST: `POST /api/maintenance/faults` `{asset, description, scope: station|calibration, calibration}`, `POST /api/maintenance/faults/<id>/resolve` `{resolution}`; open faults are in `GET /api/maintenance/log` (`faults`) and `state.tester.faults`.

**Reference (golden) units.** Register each reference unit in `duts.json` with its known value for the tests it checks, and the allowed difference: `max_diff` in the test's unit, or `max_diff_pct` as a percentage of the reference value (set one):

```jsonc
"reference_units": [
  { "serial_number": "SSB-GOLDEN-01", "dut": "Smart Sensor Board", "name": "Golden sensor board #1",
    "references": [
      { "suite": "Golden Unit Check", "test": "Golden Temperature Error", "value": 0.0, "max_diff": 1.2 },
      { "test": "Supply current", "value": 42.0, "max_diff_pct": 5 }
    ] }
]
```

When a program with `kind: "verification"` runs on a registered reference unit (same DUT and serial number), each numeric result that has a reference value is also compared with it, **in addition to** its normal limits. A result outside the allowed difference fails, so the verification fails and the calibration it performs is not renewed. A test with no limits of its own (`infoonly`) is decided by its reference alone. `suite` is optional; without it the reference matches the test in any suite, and a reference naming the suite wins. A reference on a result that is not numeric makes that result ERROR.

When a DUT has reference units, its verification programs only run on one of them: the dashboard offers a **Reference Unit** picker instead of the serial number box, and `run()` refuses any other serial number (`ReferenceUnitError`, a `ValueError`; REST `/req/` returns `400`). DUTs without reference units run verification programs as before. Production, calibration and self-test programs never compare with reference values.

Each verification run on a reference unit stores what was compared (`runs.reference`: the unit, and per test the measured value, reference value, difference, allowed difference and result, plus reference values whose test was not run), synced upstream with the run. Its report has a **Reference Unit** table after the calibration table. Reference units are edited in the DUT Editor under **Calibrations & self-tests**; saving checks that the DUT and every test exist.

Test code reads calibration results, which are the ordinary test results of the last passing calibration run:

```python
from tester.TestUtil import Calibrations

gain = Calibrations().value('dmm', 'Gain CH1')          # measured value
cal = Calibrations().get('dmm')                          # run_id, passed_at, result(), values()
state = Calibrations().status('dmm').state               # ok, due_soon, expired, failed, unknown
```

`example_tester/` has a working setup: a daily self-test and an admin-only PSU calibration on a "Test Station" pseudo-DUT, a golden-unit verification with a registered reference unit, `requires` at program, suite and test-case level, and `VoltageRailTest` (`example_tester/tests/power_tests.py`) correcting its reading with the calibration's results.

### Software release check and station lock

Two separate controls keep results trustworthy:

- **Software release check** (`tester/SoftwareIntegrity.py`). The installer build writes `release-manifest.json` into the application folder: the SHA-256 of every application file (`duts.json`, test modules, assets, dialogs, the manual) and of the bundled `tester` framework, plus the release version, combined into a 16-character **release hash**. The tester compares the installed files with it at startup, every minute and before each run:
  - *verified* - the installation is exactly the release;
  - *modified* - files were changed, added or removed (byte-code caches are ignored). Runs are refused (REST `403`); an administrator may override one run, which is then **INVALID**. The change is logged (*Software modified*, with the files) and logged again as *Software verified* once the release is reinstalled;
  - *development* - no manifest (running from source); runs are allowed and reports say *DEV BUILD*.

  Locking the station cannot clear *modified*: the reference is fixed when the release is built. Every report shows the release and its hash, so stations running the same release show the same hash. The manifest is not signed, so compare release hashes across stations (or in the upstream database) to detect a tampered manifest. Because `duts.json` is part of the release, saving it with the DUT Editor on an installed station makes the station *modified*; ship configuration changes as a new release.
- **Station lock** (`tester/StationLock.py`). An administrator locks the station's own settings (`station.json`) once they are qualified (Maintenance page). Changing them afterwards shows the station as *drifted*; unlock, change and lock again to qualify new settings. The lock does not cover the software. Locks created by earlier versions, which also stored software hashes, are evaluated on `station.json` only.

### Station health and downtime reasons

The tester collects health indicators locally and stores them as daily rollups (`health_daily` table): free disk space on the data drive and the database size (sampled at start-up, after each run and when the panel is opened), the last database backup (each **Download backup** is a `db_backup` maintenance log entry), unhandled exceptions per day (run thread, test code escaping its protection, other threads), and instrument communication errors per day per instrument. **Admin → Station Health** shows them for the last 7 days with warnings (disk below 10 %, no backup or one older than 30 days on SQLite stations, errors today). REST: `GET /api/health` (admin). `tester.health_snapshot()` returns the same JSON-serialisable dict, ready for a fleet heartbeat.

Instrument errors are counted without framework code in your drivers when:

- a driver or test raises `InstrumentError` (the test is ERROR as usual):

  ```python
  from tester.TestUtil import InstrumentError
  raise InstrumentError('dmm', 'no response to *IDN?')
  ```
- a Manual Control reading, action or console command fails (counted under the control's id);
- code reports one directly: `StationHealth().instrument_error('psu', 'over-current trip')` (`from tester.TestUtil import StationHealth`).

**Downtime reason.** Declare the reasons in `duts.json` to have the station ask why it was down:

```jsonc
"downtime_reasons": ["Power loss", "Instrument fault", "Planned maintenance", "Other"]
```

An empty list uses the built-in reasons; without the key the station never asks. The dashboard then asks after an **unclean shutdown** (the process ended without the normal shutdown: a marker file next to the database, `.<db file>.running`, is still there at start-up) and when the station **leaves setup mode**, with the time it was down. Any logged-in operator picks a reason with an optional note, or skips; the answer is a `downtime_reason` maintenance log entry (category = reason, with since, until and duration), synced upstream. REST: `POST /api/health/downtime` `{reason, note}` or `{dismiss: true}`; the open question is in `state.tester.downtime_prompt`. The list is edited in the DUT Editor under **Calibrations & self-tests**. An unclean shutdown is shown on the Health panel whether or not the question is on.

### Retry on failure

Tests, suites and programs can be retried automatically when they end in `FAIL` or `ERROR`. `retry` is the number of **extra** attempts; `retry_delay` (seconds, optional) waits between attempts:

```jsonc
// test case: re-run just this test
{ "name": "Wi-Fi RSSI", "test": "RssiTest", "retry": 2, "retry_delay": 1.0 }

// suite: re-run setup, all test cases and cleanup
{ "name": "Communication", "module": "...", "retry": 1, "testcases": [ ... ] }

// suite entry in a program: overrides the suite's own retry for this program
"testsuites": [ { "testsuite": "Communication", "retry": 2 } ]

// program: re-run DUT setup, every suite and DUT cleanup
{ "name": "Full Production", "retry": 1, "testsuites": [ ... ] }
```

- Only the **final attempt** is stored in the run and the report; the live statistics are rolled back before each new attempt.
- When a test passes after more than one attempt its comment says so (e.g. `Passed on attempt 3 of 3`); if it still fails, `Failed after 3 attempts`. Results of a retried suite or program are annotated with the attempt that was kept (e.g. `Suite 'Communication' attempt 2 of 2`).
- A run stopped by the operator (`ABORTED`) is never retried. `abortonfailure` is evaluated after a test's retries are exhausted; inside a retried suite or program, a new attempt clears it.
- Each program attempt starts with the `run_data` the program started with.

### Suite repetitions

```jsonc
{ "testsuite": "Power Rails", "reps": 5 }
// Generates: Power Rails Rep#1, Power Rails Rep#2, … Rep#5
// Each repetition is independent in the results table.
```

---

## 7. Attributes (attr)

Attributes are arbitrary key-value pairs that flow down through the hierarchy and are merged at each level, with more specific levels winning:

```
test-case attr  <  suite attr  <  program attr  <  per-program ts_attr override
                                                  (+ user edits in UI at runtime)
```

Inside `_execute()`, read attributes from `config.attr`:

```python
def _execute(self, config: TestConfig, assets: dict) -> float:
    fw_version = config.attr.get("fw_version", "unknown")
    supply_v   = config.attr.get("supply_voltage", 3.3)
    ...
```

### Runtime attribute editing

If `attr_schema` is defined on the program, a collapsible form appears in the dashboard UI. The operator can change attribute values before running. Those changes propagate to all tests in the program via the merge chain.

```jsonc
"attr_schema": {
  "type": "object",
  "properties": {
    "fw_version": {
      "type": "string",
      "description": "Firmware version to flash before test"
    },
    "enable_extra_checks": {
      "type": "boolean",
      "description": "Run extended verification steps"
    }
  }
}
```

---

## 8. Skip / Infoonly

Both are set in `duts.json` per test case and can be changed live in the UI.

| Setting | Behaviour |
|---|---|
| `"skip": true` | Test is skipped (result = SKIPPED). Does not affect other tests. |
| `"infoonly": true` | Test always evaluates to INFOONLY regardless of value vs tolerance. Useful for measurements that are logged but not gating. |

When a setup test case fails:
- All test cases in that suite are automatically skipped (result = SKIPPED with a comment).
- Cleanup still runs.

When the DUT-level setup fails:
- Every test suite and all its tests are skipped.

### Stop the run on failure (`abortonfailure`)

Set `"abortonfailure": true` on a test case to stop the run when that test results in FAIL or ERROR (e.g. an over-current check that indicates a short). It is configured in `duts.json` only (not editable in the UI) and applies to test cases, not to setup/cleanup steps.

- All remaining test cases and suites are skipped, with the comment `Run stopped after '<test>' failed`.
- The current suite's cleanup and the DUT-level cleanup still run, so hardware can be powered down safely.
- The run result is the failing test's result (FAIL or ERROR) — not ABORTED, which is reserved for the Stop button and `AbortRunException`.

See the "Idle Current" test in `example_tester/duts.json`.

---

## 9. Programmatic Control (no UI)

Set `ui=False` to use the tester from a script or CI pipeline:

```python
tester = MyTester(ui=False)

# Optional: configure a specific DUT and program
tester.select_dut("Board Rev A")
tester.select_program("Production")

# Optional: set runtime attributes
tester.run_attr["fw_version"] = "2.0.1"

# Run synchronously
tester.run()
tester.wait_for_test_end()

# Inspect results
for result in tester.test_run.test_results:
    print(result.name, result.result.name, result.value)
```

The framework also exposes a REST endpoint for external automation. POST to `/req/` with a JSON body:

```json
{ "cmd": "run", "dut": "Board Rev A", "program": "Production", "serial_number": "SN-1234", "attr": {"fw_version": "2.0.1"} }
```

`serial_number` is the unit under test, stored with the run. It is required for a program that needs a serial number, unless the program has a `default_serial_number`. The tester never fills in one of its own, nor one left over from the dashboard. Leave it out for a program with an `sn_generator`.

When `require_login` is on, send an operator's name and password with every request (HTTP Basic authentication, for example `curl -u op1:secret`). The run is recorded under that operator. A login in a browser at the station does not apply to REST clients. Basic credentials are readable on the network unless the station uses HTTPS (`ssl_cert_file` / `ssl_key_file`).

Returns `200` with a message, or `500` with an error description. Other status codes:

| Code | Meaning |
|---|---|
| `400` | `serial_number` is missing, is not text, is not a registered reference unit, or was sent for a program that generates its own |
| `401` | Login is required and the request has no valid operator credentials |
| `403` | The program is admin-only and the operator is not an admin, or a required calibration is not valid |
| `503` | The tester is not ready (setup mode / initialization failed); the body is the reason, e.g. `Tester initialization failed: ConnectionError: PSU not reachable` |

`GET /req/` returns the tester status as JSON. It responds `200` when the tester can run tests, and `503` when it cannot — the JSON body then includes `"ready": false`, `"setup_reason"` (`missing_config`, `invalid_config` or `init_failed`) and `"error"` with the reason.
