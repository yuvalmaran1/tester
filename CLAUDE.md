# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Git Workflow

- **Never push directly to `main`.** All changes go through a branch + pull request.
- For each new user request, create a dedicated branch (`git checkout -b feature/<short-name>` or `fix/<short-name>`), make the changes there, and open a PR against `main` when done.
- Follow-up changes to an in-progress request stay on the same branch — do not open a new branch for every commit in a conversation.
- After opening a PR, return the PR URL to the user.

## Repository Overview

This is a **Hardware-in-the-Loop (HiL) test framework** consisting of:
- **`tester/`** — Python package (the framework itself)
- **`tester-frontend/`** — Next.js 13 frontend source
- **`tester/frontend/`** — Built frontend output (served by Flask; never edit directly)
- **`example_tester/`** — Reference implementation showing how to use the framework
- **`tests/`** — pytest suite for the backend

## Commands

### Backend

```bash
# Install backend in editable mode (run from repo root)
pip install -e .

# Run all tests
pytest

# Run a single test file
pytest tests/unit/test_test_run.py

# Run a single test by name
pytest tests/integration/test_tester.py::test_run_pass

# Run the example tester (starts Flask UI on http://localhost:5050)
cd example_tester && python example_tester.py
```

### Frontend

All commands run from `tester-frontend/`:

```bash
npm install          # install dependencies
npm run build        # production build → outputs to tester/frontend/
npm run dev          # dev server (hot reload, for frontend-only work)
npm run lint         # ESLint
```

**After any frontend source change**, you must `npm run build` for the Flask server to serve the new version. The Next.js config (`next.config.js`) sets `distDir: '../tester/frontend'` and `output: 'export'`, so the build writes directly into the Python package's static directory.

### Releases

Installers: `python -m tester.package build <installer.json>` (`tester/package/`) builds an offline Inno Setup installer (embedded Python + deps + Tcl/Tk, launcher window `tester/desktop.py`); PDF user manual from the `manual` section (`tester/manual/`: standard chapters in `content.py` + generated DUT/station reference + tester chapters), served at `/manual`; data goes to `tester.paths.data_path()` (ProgramData when installed). Reusable workflow: `.github/workflows/build-installer.yml`. See `doc/installer.md`.

Pushing a `vX.Y.Z` tag runs `.github/workflows/release.yml`: it builds the wheel/sdist with `TESTER_VERSION` taken from the tag (read by `setup.py`), runs the tests, and attaches `dist/*` to a GitHub Release. CI does **not** build the frontend — the committed `tester/frontend/` output is packaged as-is, so always rebuild and commit it locally after frontend changes.

## Architecture

### Python Backend (`tester/`)

The framework is used by subclassing `Tester` and implementing `_init()`:

```python
class MyTester(Tester):
    def _init(self, station_config: StationConfig) -> dict:
        # Open hardware connections here; return an assets dict
        return {"instrument": MyInstrument(station_config.serial_port)}
```

**Key class hierarchy:**

```
Tester (ABC)
  ├── RunExecutorMixin    — test execution logic (run threading, skip tracking)
  └── StateManagerMixin  — UI state building and Socket.IO emission

Dut               — loaded from duts.json; owns TestPrograms and TestSuites
TestProgram       — ordered list of TestSuite references with attr merging
TestSuite         — setup + list[TestCase] + cleanup
TestCase (ABC)    — implement _execute(); return value is auto-evaluated
TestResult (ABC)  — wraps value + tolerance; implements _evaluate()
TestRun           — in-progress run state; written to DB on completion
                    - `serial_number` — unit serial number entered by the operator before the run (stored in DB, shown in report and run list)
                    - `config_hash` — SHA-256 of `duts.json` at run time (stored in DB, shown in report; use to verify which test limits were active)
                    - `station_config_hash` — SHA-256 of `station.json` at run time (stored in DB, shown in report)
                    - `station_id`, `hostname`, `framework_version`, `python_version`, `os` — station/environment captured at run start
                    - `metadata` — free-form dict recorded via `RunMetadata` (JSON in DB, table in report)
                    - `abort_reason` / `aborted_by` — why the run stopped early and which operator pressed Stop
```

**TestCase types** (in `tester/TestResults/`): each pairs a `TestCase` subclass with a `TestResult` subclass:
- `NumericTestResult` / `NumericTestCase` — min/max tolerance
- `StringTestResult` / `StringTestCase` — exact string match
- `BoolTestResult` / `BoolTestCase` — boolean expected value
- `PassFailTestResult` / `PassFailTestCase` — pass/fail with no measurement
- `Numeric2dTestResult` / `Numeric2dTestCase` — X/Y array with per-point tolerance (renders a plot in the UI)

Display precision: `decimals` (value/limits, Y axis) and `x_decimals` on test cases (suite value = default) — `TestConfig`, `format_number()`; display only (full value stored/evaluated, `to_dict()["RawValue"]` for statistics), persisted per result in `results.display` (schema v3) and passed to plots via `plot_data`.

**Configuration files** (all JSON5-compatible via `pyjson5`):
- `duts.json` — defines DUTs, test suites, programs, and their relationships
- `setup.json` / `station.json` — station-specific hardware config, validated against a `StationConfig` Pydantic model
- `TesterConfig` dataclass — wires everything together; `db_config` is either a file path (SQLite) or a PostgreSQL connection string; optional `company_name` / `company_logo` brand the UI sidebar (logo served at `/company_logo`)

**Attribute (`attr`) merge chain** (later wins):
```
TestCase defaults → TestSuite.attr → TestProgram.attr → per-program ts_attr override → run_attr (user edits)
```
`config.attr` is available inside `_execute()` on every test case.

**Database abstraction** (`tester/database/`): `DatabaseFactory` returns either `SQLiteDatabase` or `PostgreSQLDatabase` based on whether `db_config` starts with `postgresql://`. Both implement `DatabaseInterface`.

**Server** (`TesterIf`): Flask + Flask-SocketIO (threading mode) on port 5050. Socket.IO events carry live state (`tester`, `run`, `state`, `log`, etc.). The `TesterRequest` enum defines all event names.

### Frontend (`tester-frontend/`)

Next.js 13 App Router with `output: 'export'` (static export). All pages are client components (`'use client'`).

**Pages:**
- `/` (`app/page.jsx`) — live dashboard: DUT/program selector, run controls, test result table, log modal
- `/results` (`app/results/page.jsx`) — historical run browser
- `/test-query` (`app/test-query/page.jsx`) — yield, statistics and findings across runs, with reports
- `/admin` (`app/admin/page.jsx`) — operators, station settings, clear database (admin only)
- `/dut-editor` (`app/dut-editor/page.jsx`) — tree editor for `duts.json` (admin only). Pure logic (duts.json ↔ model, drop rules, validation) lives in `components/dut-editor/treeModel.js`; the backend side (class discovery, validation, save with backup) is `tester/DutConfig.py` plus the `get_dut_config` / `get_test_catalog` / `save_dut_config` handlers in `Tester`
- `/controls` (`app/controls/page.jsx`) — schema-driven manual instrument control UI (`?device=<id>`), backed by `tester/ManualControl.py` and `/api/controls*` endpoints (admin only by default)

New pages also need a Flask route in `TesterIf._add_endpoints()` that renders the exported `<page>.html`.

**Key components:**
- `socket.jsx` — Socket.IO client singleton + `SocketContext`
- `contexts/ConnectionContext.jsx` — `ConnectionProvider` wraps the app; exposes `useConnection()` for live tester state
- `components/Providers.jsx` — MUI ThemeProvider
- `components/NavBar.jsx` — navigation + live tester name
- `components/TestResultRow.jsx` — single row in the run table, includes execute checkbox and `ResultPlot`
- `components/TestDialog.jsx` — modal dialog driven by backend (JSONForms for dynamic inputs)

**Important:** Every component file that uses React hooks or browser APIs must have `'use client'` as its first line. The static export does not support server components with client-side interactivity.

**Socket.IO state flow**: On connect, the backend emits the full `state` object. Subsequent updates emit targeted slices (`tester`, `run`, `active_program`, etc.) which are merged into `ConnectionContext` state.

## Test Structure

Tests live in `tests/`. The `conftest.py` provides:
- `headless_tester` fixture — pre-built `MinimalTester` (SQLite in `tmp_path`, `ui=False`)
- `make_tester(duts_data)` factory fixture — for custom DUT configurations
- Several `DUTS_*` constants for common test scenarios

`tests/fixtures/fast_tests.py` contains lightweight `TestCase` implementations (instant pass/fail/slow) used by integration tests. The `tests/` directory is added to `sys.path` by `conftest.py` so `duts.json` module references like `"module": "fixtures.fast_tests"` resolve correctly.

## Traceability

The following fields are automatically recorded with every test run for ISO 9001 compliance:

- **Serial number** (`runs.serial_number`): the unit-under-test serial number. Set via the "Unit Serial Number" input in the dashboard UI, or programmatically via `tester.serial_number = 'SN-xxx'` before calling `run()`. Shown in the HTML report and the runs list. Hidden in the UI when a generator is active.
- **Config hash** (`runs.config_hash`): SHA-256 of `duts.json` at the moment the run starts. Computed automatically; shown (truncated) in the HTML report. Use it to verify that two runs used identical test limits and sequences.
- **Station config hash** (`runs.station_config_hash`): SHA-256 of `station.json` at run time; shown as "Station Hash" in reports. Changes whenever an admin saves Station Settings.
- **Station ID** (`runs.station_id`): `StationConfig.station_id` (built-in field in `station.json`), or `socket.gethostname()` when blank — see `Tester.station_id`. Shown in reports and the runs list, filterable on the Runs and Analysis pages (`/get_available_stations`, `stations` query param). Needed when several stations share one PostgreSQL database.
- **Environment** (`runs.hostname`, `framework_version`, `python_version`, `os`): captured by `Tester.environment_info()` at run start; shown in the report's "Test Station" section.
- **Run metadata** (`runs.metadata`, JSON text): `tester.TestUtil.RunMetadata` singleton. `set()`/`update()` while no run is active (e.g. in `_init()`) → station-level, copied into every run and cleared before each `_init()`; while a run executes → that run only. Non-JSON values are stored as `str()`.
- **Run kind** (`runs.run_kind`): the program's `kind` in `duts.json` — `production` (default), `calibration`, `self_test` or `verification` (`tester/TestProgram.py` `RUN_KINDS`; frontend copy in `tester-frontend/app/runKinds.js`). Legacy rows with no value read as `production`. Shown on Results/Analysis (filter: `kinds` query param) and in reports; synced upstream unchanged. Maintenance kinds hide the serial input unless the program sets `require_serial_number: true` (`TestProgram.needs_serial_input`).
- **Run identity and time** (`runs.run_uuid`, `runs.started_at`, `runs.ended_at`): `TestRun.start()` sets a uuid4 and ISO 8601 local time with UTC offset (`TestRun.iso_local`); `end()` sets `ended_at`. Same uuid locally and upstream; `_PostgresUpstreamAdapter.push_run` links a run already upstream by `run_uuid` (`db.find_run_by_uuid`) instead of inserting a duplicate. Legacy rows read as ''. Reports show the offset next to the start time (`TestReport._utc_offset_label`). `start_date`/`end_date` stay naive local text — don't change their format, many readers parse it.
- **Stop reason** (`runs.abort_reason`, `runs.aborted_by`): "Stopped by operator" + operator name, "Aborted by test '<name>': <AbortRunException message>", "Stopped after '<name>' failed (abortonfailure)", or "Unhandled exception: …". Empty when the run completed.
- **Interrupted runs**: `Tester._finalize_interrupted_runs()` (start-up) → `db.finalize_interrupted_runs(station_id)` closes this station's runs with no `end_date` as ABORTED (`INTERRUPTED_REASON`). `TestRun.end_date` is None while a run is in progress, so readers must allow for it.

New run columns go in `DatabaseInterface.RUN_TRACE_COLS` (auto-migrated in both backends); those that change during a run also go in `RUN_END_TRACE_COLS` so `update_run_end()` rewrites them. Also add them to `RUNS_COLS_DEF` / `RUNS_COLS` in both backends.

**Schema version** (`schema_version` table, one row): `DatabaseInterface.SCHEMA_VERSION`. Bump it for every table/column/index change and add a row to the history in `doc/DATABASE_SETUP.md` ("Schema Reference"), which documents the tables for upstream readers (the fleet monitor). `_schema_version_to_store()` never lowers a newer stored version (an older station keeps working; `schema_status()` → `newer`; PostgreSQL uses `GREATEST`). Indexes: `DatabaseInterface.INDEXES` (created only when their columns exist). Upstream state from the last sync: `UpstreamSyncManager.status()['upstream_schema']`. PostgreSQL tests in `tests/integration/test_fleet_readiness.py` run when `TESTER_TEST_PG_URL` points at a scratch DB (its public schema is dropped).

## Sync and run ids

- Run ids are never reused (`clear_runs()` keeps the id sequence in both backends): the sync ledger, faults and the maintenance log refer to them.
- `_PostgresUpstreamAdapter.push_run` recognises a run by `run_uuid`, and a ledger entry only counts when it is the same run (`_same_run`). A run that is upstream with fewer results than locally was cut off and gets its results again. `UpstreamSyncManager._missed_run_ids()` re-checks earlier runs on the first sync after start-up.

## Logins and access

- `tester/Sessions.py`: one login per browser, keyed by the `tester_session` cookie (set by `TesterIf._begin_session` / `_send_session_cookie`). REST clients use HTTP Basic credentials per request.
- `Tester.current_operator` is a property: the requesting session inside a request, whoever started the run in the run thread, the embedding code's operator elsewhere. With `require_login=False` it is always admin. Never cache it in shared state.
- `self.state` is built once for the station. `emit_event` / `reply_event` pass `TesterIf.PERSONAL_EVENTS` through `Tester._personalise()` for each receiver; put anything that depends on the operator there. Answers to one browser (login result, operator list, configuration) use `reply_event`, never `emit_event`.
- New endpoints that return runs, results or station data: `_add_endpoint(..., login=True)` (401), or check `_is_authenticated()` / `_is_admin()` in the handler.
- REST runs take their serial from `_set_rest_serial()`, which refuses rather than invents one.
- Tests: `login_client(client, user, password)` in `conftest.py` for HTTP, `Browser` in `tests/integration/test_access.py` for cookie + socket. Calling `t._login_handler()` directly logs in the embedding code only, not HTTP clients. Test a feature through the interface its users have, and assert on the stored run.

## Calibrations, self-tests and verifications

- Declared in `duts.json` under top-level `calibrations` (`tester/Calibration.py`): `id`, `name`, `kind` (`calibration` | `self_test` | `verification`, must match the performing program's `kind`), `dut` + `program` that perform it, `valid_days` and/or `valid_runs`, optional `lead_days` / `lead_runs` (due soon).
- Validity is computed from the last PASS run of that program **on this station** (`db.get_program_runs`); FAIL/ERROR after it → `failed`; `valid_runs` counts production runs since (`db.count_runs_since`). States: `ok`, `due_soon`, `expired`, `failed`, `unknown`.
- `requires: [ids]` on programs, suites and test cases (`TestConfig.requires`, `TestSuite.requires`, `TestProgram.requires`); `required_calibrations(program)` bubbles them up from selected tests only. A program never blocks on the calibration it performs.
- `CalibrationMixin` (`tester/CalibrationManager.py`): `refresh_calibrations()` (init, after each run, on reload, every `CALIBRATION_REFRESH_S`), state changes → `calibration_state` table + `config_history` (`calibration_state`). `run()` raises `CalibrationRequiredError` (a `PermissionError`; REST 403) via `_check_calibrations_for_run()`. Admin one-run override: socket `calibration_override` {reason} / {cancel}, recorded as `calibration_override` / `calibration_override_used` history and in run metadata. Each run stores `calibration:<id>` summaries in `runs.metadata`.
- A run whose required calibrations were not valid (only possible through the admin override) is recorded with `runs.calibrations.invalid = true` and can never PASS: `TestRun.evaluate()` turns PASS/INCOMPLETE into `TestEval.INVALID`. `runs.calibrations` (JSON, in `RUN_TRACE_COLS`/`RUN_JSON_COLS`) holds every declared calibration's state at run start (state, required flag, last pass run id and operator, valid until, days/runs remaining, override); the HTML/PDF report shows it, plus the software release (`runs.software`) and the station lock, as the "Calibration and Self-test" table (`TestReport._qualification_rows()`).
- Software release check (`tester/SoftwareIntegrity.py`): `tester.package` build writes `release-manifest.json` (sha256 of app files + bundled framework, `release_hash` incl. version); `refresh_software()` (startup, `refresh_calibrations()`, before each run) sets `software_status` verified/modified/development, logs `software_modified`/`software_verified`. Modified → blocker `id: software` in `_calibration_blockers()` (same override → INVALID path). The station lock (`StationLock.compute_manifest`) seals only `station.json`; never re-add software to it, or locking would legitimise modified code.
- Maintenance log (`tester/Maintenance.py`, `/maintenance` page): built from maintenance runs (`db.get_maintenance_runs`), calibration events in `config_history`, and manual operator entries (`config_history` event `maintenance_entry`, append-only, synced upstream; corrections reference the earlier entry). Categories: top-level `maintenance_categories` in `duts.json` (`Maintenance.parse_maintenance_categories`, defaults `Maintenance.DEFAULT_MAINTENANCE_CATEGORIES`; not in station.json so stations cannot differ). REST: `GET /api/maintenance/log`, `POST /api/maintenance/entries`, `GET /api/maintenance/report.pdf` (reportlab).
- Faults (out of service): maintenance events `fault_reported` / `fault_resolved` (resolution references the fault via `corrects_id` and stores `after_run_id`); `Maintenance.collect_faults` rebuilds them, `CalibrationMixin.station_faults()` caches per station and is re-read on every `refresh_calibrations()`. Scope `station` → `run()` raises `Maintenance.StationFaultError` (REST 503, no override); a linked calibration is forced `failed` while open and until a passing run with id > `after_run_id` (`_apply_faults`). REST `POST /api/maintenance/faults`, `POST /api/maintenance/faults/<id>/resolve` (any logged-in operator); state `state.tester.faults`; dashboard `FaultBanner`, Maintenance page `FaultsPanel`.
- Reference (golden) units (`tester/ReferenceUnits.py`): top-level `reference_units` in `duts.json` (`serial_number`, `dut`, `name`, `references: [{suite?, test, value, max_diff | max_diff_pct}]`). Only `kind: verification` runs compare: `RunExecutorMixin._start_reference_checks()` picks the unit by DUT + serial at run start, `_apply_reference_check()` runs after every test case execution (inside `_execute_test_case_once`, so retries re-check) and `check_result()` fails PASS/INFOONLY results outside the allowed difference (INFOONLY within it → PASS; non-numeric → ERROR). When the DUT has reference units, `run()` refuses other serials (`ReferenceUnitError`, a `ValueError`; REST `/req/` 400; checked in `run()` unless an `sn_generator` supplies the serial, then at run start). Stored in `runs.reference` (JSON, `RUN_TRACE_COLS`/`RUN_END_TRACE_COLS`/`RUN_JSON_COLS`: unit, `checks`, `failed`, `not_run`); report "Reference Unit" table (`TestReport._reference_rows()`, HTML + PDF). State: `state.program.reference_units` (dashboard picker). Validation: `DutConfig._check_reference_units` and `treeModel.validate`; editor `ReferenceUnits` in `NodeEditor.jsx` (under `CAL_KEY`).
- DUT editor: "Calibrations & self-tests" (pseudo key `CAL_KEY`) edits the top-level list (`CalibrationsEditor` in `NodeEditor.jsx`, checks in `treeModel.validate`); `requires` is picked from declared ids.
- Results API for test code: `tester.TestUtil.Calibrations().get(id).value('Test name', suite=None)` — the ordinary test results of the last passing run. REST: `GET /api/calibrations`, `GET /api/calibrations/<id>/results`. State: `state.tester.calibration` (`calibration_snapshot()`, also for a future heartbeat). Tests: inject a clock with `tester._calibration_clock`.

## Station health and downtime

- `tester/StationHealth.py`: `HealthMixin` (in `Tester`), `StationHealth` singleton (provider = tester; also exported from `TestUtil`), `InstrumentError(instrument, message)`. Daily rollups in `health_daily` (both backends: `health_add` counters, `health_set` gauges, `list_health_daily`, `database_size_bytes`). Metrics: `exceptions` (sources `run` from `_run`'s handler, `test` from `_execute_test_case_once`, `thread` via a chained `threading.excepthook`), `instrument_errors` (from `TestCase.execute` on `InstrumentError`, `ManualControl` failures via `_count_instrument_error`, or direct calls), gauges `disk_free_bytes` / `db_size_bytes` (start-up, after each run, on snapshot). Health writes never raise into a run.
- `health_snapshot()` → JSON for `GET /api/health` (admin), the Admin `HealthPanel`, and a future heartbeat. Last backup = newest `db_backup` maintenance event (written by `_download_db_backup_handler`).
- Downtime: opt-in via top-level `downtime_reasons` in `duts.json` (`parse_downtime_reasons`: absent → off, `[]` → `DEFAULT_DOWNTIME_REASONS`, also in `treeModel.js`). Triggers: unclean shutdown (marker `.<db>.running` next to a SQLite DB, else `data_path('.tester.running')`; removed by atexit and `_perform_process_exit`) and leaving setup mode (`_enter_setup` / `_clear_setup` → `_note_setup_entered/cleared`). One open question (`downtime_prompt`, in `state.tester`); `answer_downtime()` / `POST /api/health/downtime` writes a `downtime_reason` maintenance event (log type `downtime`). Dashboard `DowntimePrompt`; DUT editor `DowntimeReasons` card (`NameList`, shared with maintenance categories).

## Analysis page

- A result's `date` is when its test started; its duration is the time to the next result. `TestCase.set_role()` marks setup/cleanup steps (`results.role`); older rows are recognised by name (`Analysis.is_test`).
- `tester/Analysis.py`: pure functions over rows from `DatabaseInterface.load_analysis(AnalysisQuery)` (both backends through `_select`, `?` placeholders). `analyse()` → yield, `test_stats`, pareto, findings, notes; `test_detail()` → one test. Tests are keyed by (suite, name) within one DUT; units by serial (`''`/`0000` → each run its own unit); default is each unit's first result. No scipy: distributions are implemented there and checked against SciPy values in `tests/unit/test_analysis.py`.
- Findings (`find_all`) must stay quiet on healthy data: comparisons go through `benjamini_hochberg` over all tests and dimensions *and* need a minimum effect size. After changing one, run `tests/unit/test_analysis.py` (planted problems + healthy lines from `tests/fixtures/production_data.py`). Never word a finding as proof, or a test as "not required".
- `AnalysisMixin` (`tester/AnalysisManager.py`): handlers for `/api/analysis*` (`TesterIf._analysis_endpoint`, login required, `ValueError` → 400), CSV exports (`_csv_cell` defuses formulas).
- `tester/AnalysisReport.py`: PDF and HTML from the same data; charts are reportlab drawings, inlined as SVG in HTML with colours mapped to CSS variables (`CSS_COLORS`; use only those colours in charts). `tester/pdf_page.py` (`PdfPage`) is the shared page chrome of the maintenance and analysis PDFs; `_report_station_info()` supplies its data.
- Frontend: `app/test-query/page.jsx` (view state lives in the URL: `readView` / `viewParams`), `components/analysis/` (`charts`, `ui`, `TestDetail`, `format`).

## Station Configuration UI

- `StationConfig` subclasses drive the Admin → Station Settings form via `model_json_schema()`; use `pydantic.Field(title=..., description=...)` and `SecretStr` for secrets. File helpers live in `tester/StationConfig.py`.
- A missing/invalid `station.json` or a failing `_init()` never raises (any `ui` setting): the tester enters setup mode (`setup_required`, `setup_reason` = missing_config/invalid_config/init_failed, `setup_error`, `setup_detail` traceback). Runs are refused; REST `/req/` returns 503 with the reason; `retry_init` socket event re-runs `_init()`.
- `retry`/`retry_delay` on test cases (TestConfig), suites, program suite entries and programs: automatic re-run after FAIL/ERROR (`RunExecutorMixin._execute_test_case` / `_execute_with_retry`). Inside a retried scope DB writes are held in `_pending_results` so only the final attempt is stored; always persist results via `_record_result()`.
- Programs with `admin_only: true` are filtered from `state['programs']` for non-admins and refused by `run()` (PermissionError) and REST (403).
- Saving backs up the old file, writes atomically, calls `_close(assets)` then `_init()`, and rebuilds DUTs (`_rebuild_duts()`, shared with the Reload handler).

### Serial Number Generator

When the serial number is assigned automatically (e.g. from a database counter or barcode scanner), declare a `StringTestCase` subclass in `duts.json` under the program:

```json
"sn_generator": {
    "module": "my_module",
    "test": "MySnGenerator"
}
```

The class must subclass `StringTestCase` and return the serial number string from `_execute()`. It is instantiated once at DUT-load time and re-used across runs (so instance-level state like counters persists). Before each run the framework calls `execute()` and reads `result.value` as the serial number. When a generator is present, the manual serial number input is hidden in the UI.

See `example_tester/sn_generators.py` for a reference implementation.

## Adding a New Test Case Type

1. Create a file in `tester/TestResults/` with paired `XxxTestCase(TestCase)` and `XxxTestResult(TestResult)` classes
2. Implement `_evaluate()`, `_min_str()`, `_max_str()`, `_value_str()`, `value_from_str()`, and `result_type` on the result class
3. Export from `tester/TestResults/__init__.py`
4. Add deserialization in `TestResultFactory`
