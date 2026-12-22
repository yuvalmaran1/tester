<p align="center">
  <img src="tester/Assets/logo.svg" alt="Tester" width="80" />
</p>

<h1 align="center">Tester Framework</h1>

<p align="center">
  A Python framework for building Hardware-in-the-Loop (HiL) test stations with a built-in web UI.
</p>

<p align="center">
  <a href="https://github.com/yuvalmaran1/tester/actions/workflows/tests.yml">
    <img src="https://github.com/yuvalmaran1/tester/actions/workflows/tests.yml/badge.svg" alt="Tests" />
  </a>
  <img src="https://img.shields.io/badge/python-3.10%2B-3776ab?logo=python&logoColor=white" alt="Python 3.10+" />
  <img src="https://img.shields.io/badge/license-MIT-22c55e" alt="License: MIT" />
</p>

---

## What It Is

The Tester Framework provides the scaffolding for production and lab test stations. You bring your hardware communication code; the framework handles test execution, result persistence, pass/fail evaluation, reporting, and a live web interface — all out of the box.

**Typical use cases:**
- End-of-line production testers (PCB functional tests, firmware validation, calibration)
- Lab regression suites for embedded hardware
- Any scenario requiring a repeatable, structured test sequence with a live operator UI and historical data

**Main features:**
- **Test execution** — numeric, string, boolean, pass/fail and X/Y (2-D) results with tolerances, retries, abort-on-failure, operator dialogs and attachments; display precision per test (`decimals` / `x_decimals`).
- **Traceability** — every run stores serial number, operator, station, software versions, configuration hashes, run kind and stop reason; HTML/PDF reports.
- **Calibrations, self-tests and verifications** — declared in `duts.json` with validity in days and/or runs; tests that require them are blocked until they pass (with an audited admin override).
- **Maintenance** — faults that take the station out of service, a maintenance log with manual entries, and a printable maintenance report.
- **Station integrity** — station-settings lock with drift detection, and a software release check that blocks runs on modified installations.
- **Reference units, station health and downtime reasons** for fleet monitoring; optional upstream sync to a central PostgreSQL database.
- **Analysis** — yield, capability and group comparisons across runs, with PDF/HTML reports.
- **Tools** — DUT editor for `duts.json`, manual instrument control, and a Windows offline installer with a generated PDF user manual.

## Concepts

| Term | What it is |
|---|---|
| **DUT** (Device Under Test) | The physical hardware being tested — e.g. a PCB revision or product variant. Holds the list of test suites available for that device and optional DUT-level setup/cleanup steps. |
| **Test Suite** | A named, reusable group of test cases, with optional setup and cleanup steps that run before and after the group. A suite encapsulates one logical area of testing (e.g. *Power Rails*, *Connectivity*). |
| **Test Case** | A single measurement or check. You subclass one of the built-in types (`NumericTestCase`, `StringTestCase`, `BoolTestCase`, …), implement `_execute()`, and return the measured value. The framework evaluates it against the declared tolerance and records PASS / FAIL / ERROR. |
| **Program** | An ordered selection of test suites drawn from a DUT's suite library. One DUT can have multiple programs for different workflows — e.g. *Quick Sanity* (two suites, ~30 s) and *Full Production* (all suites, ~3 min). |
| **Run** | A single execution of a program against a DUT. Each run is persisted in the database with its results, timestamps, operator, serial number, station ID, software versions and config hash. |
| **Assets** | The dictionary returned by `Tester._init()` — instrument handles, database connections, calibration data, etc. Passed to every test case at execution time. |

```
DUT  ──┬── Test Suite A  ──┬── setup
       │                   ├── Test Case 1
       │                   ├── Test Case 2
       │                   └── cleanup
       └── Test Suite B  ── …

Program  ──── ordered subset of the DUT's suites ────► Run
```

## Installation

Install a released version (wheel attached to a [GitHub Release](https://github.com/yuvalmaran1/tester/releases)):

```bash
pip install https://github.com/yuvalmaran1/tester/releases/download/v1.2.0/tester-1.2.0-py3-none-any.whl
```

In a `requirements.txt`, pin it the same way:

```text
tester @ https://github.com/yuvalmaran1/tester/releases/download/v1.2.0/tester-1.2.0-py3-none-any.whl
```

Or install straight from the repository (uses the committed frontend build):

```bash
pip install git+ssh://git@github.com/yuvalmaran1/tester.git@v1.2.0
```

Or for development (editable install from the repo root):

```bash
pip install -e .
```

### Publishing a release

Push a version tag; the `Release` workflow builds the wheel/sdist with the tag's version, runs the tests, attaches the files to a GitHub Release, and also attaches the example tester's Windows installer (see [Windows Installer](doc/installer.md)). CI does not build the frontend, so run `npm run build` in `tester-frontend/` and commit `tester/frontend/` before tagging:

```bash
git tag v1.2.0
git push origin v1.2.0
```

## Quick Start

### 1. Define your station configuration

Create `station.json` with the hardware-specific values for this bench:
```json
{ "serial_port": "COM3", "ip_address": "192.168.1.100" }
```

### 2. Subclass `Tester`

```python
# my_tester.py
from tester import Tester, TesterConfig
from tester.StationConfig import StationConfig

class MyStationConfig(StationConfig):
    serial_port: str = "COM1"
    ip_address: str = "127.0.0.1"

class MyTester(Tester):
    def __init__(self):
        cfg = TesterConfig(
            name="My Tester",
            version="1.0.0",
            db_config="./results.db",
            setup_file="./station.json",
            duts_file="./duts.json",
            station_config_file="./station.json",
            station_config_class=MyStationConfig,
        )
        super().__init__(cfg)

    def _init(self, station_config: MyStationConfig) -> dict:
        # Open hardware connections; return them as the assets dict
        return {
            "instrument": MyInstrument(station_config.serial_port),
        }

if __name__ == "__main__":
    MyTester()   # starts web UI on http://localhost:5050
```

### 3. Write a test case

```python
# tests/my_tests.py
from tester.TestResults.NumericTestResult import NumericTestCase
from tester.TestConfig import TestConfig

class VoltageTest(NumericTestCase):
    def _execute(self, config: TestConfig, assets: dict) -> float:
        return assets["instrument"].measure_voltage()
```

### 4. Define DUTs and programs in `duts.json`

```json
{
  "duts": [{
    "name": "Board Rev A",
    "programs": [{"name": "Production", "testsuites": ["Power"]}],
    "testsuites": [{
      "name": "Power",
      "module": "tests.my_tests",
      "testcases": [{
        "name": "3.3V Rail",
        "test": "VoltageTest",
        "tolerance": {"min": 3.2, "max": 3.4},
        "unit": "V"
      }]
    }]
  }]
}
```

Open `http://localhost:5050` — select the DUT, select the program, press **Run**.

## Documentation

| Document | Contents |
|---|---|
| [User Guide](doc/user-guide.md) | Subclassing Tester, `duts.json` reference, writing test cases, calibrations, faults, software release check |
| [Test Result Types](doc/test-result-types.md) | All five result types with full examples |
| [Utilities](doc/utilities.md) | Dialogs, file attachments, comments, logging |
| [User Interface](doc/ui.md) | Dashboard, runs, analysis, maintenance, admin pages, DUT editor, banners |
| [Manual Instrument Control](doc/manual-control.md) | Plugin API for operating ATE drivers manually from the web UI and REST API |
| [Reports](doc/reports.md) | Generating HTML reports and what they contain |
| [Windows Installer](doc/installer.md) | Packaging a tester as an offline installer with a launcher window and PDF user manual; release workflow |
| [Architecture](doc/architecture.md) | Class hierarchy, state management, database, frontend |
| [Database Setup](doc/DATABASE_SETUP.md) | SQLite and PostgreSQL/Supabase configuration |
