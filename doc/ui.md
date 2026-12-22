# User Interface

The web UI is served by the Flask backend on port 5050. It has three pages reachable via the top navigation bar.

## Company branding

The top-left corner of the sidebar shows the framework icon and the tester name by default. To show your company instead, set a name and/or a logo image (PNG, JPG or SVG; paths are relative to the working directory, like `duts_file`):

```python
cfg = TesterConfig(
	# ...
	company_name="Acme Corp",
	company_logo="./assets/company_logo.png",
)
```

With a company name, the sidebar shows the company name in bold and the tester name beneath it. The logo is drawn at 34×34 px (aspect ratio preserved), so a square image works best. A missing logo file falls back to the framework icon. The same logo heads the HTML and PDF run reports (SVG is drawn as vector graphics in the PDF through `svglib`).

## HTTPS

Report links are relative to the current UI address. If the UI is opened over plain HTTP, PDF downloads are also transferred over HTTP and browsers may warn that the file was loaded over an insecure connection. A link change cannot secure that transfer; the server itself must use TLS.

For direct TLS, configure a certificate and its private key together:

```python
cfg = TesterConfig(
	# ...
	ssl_cert_file="./certificates/station.crt",
	ssl_key_file="./certificates/station.key",
)
```

Then open `https://<station-address>:5050`. The certificate must be trusted by the client and include the station hostname or IP address in its Subject Alternative Name. Configuring only one of the two files raises an error at startup.

For production stations, terminating TLS at a managed reverse proxy such as nginx or IIS is recommended. The proxy serves HTTPS to browsers and forwards HTTP/WebSocket traffic to `http://127.0.0.1:5050`; in that setup, leave the two application TLS settings unset.

---

## Login and logout

When `require_login=True` (the default), a login dialog is shown on every page until an operator signs in. The login belongs to that browser: its tabs share it, while other browsers and other PCs log in for themselves. Runs, results, reports and the log are only sent to a browser that is logged in. Everybody logs in again after the tester restarts. The selected DUT, program and serial number belong to the station and are the same on every browser. The sidebar shows the logged-in operator and a **Log out** button. Logging out returns that browser to the login dialog; logging out from the Admin page also navigates back to the Dashboard.

## Admin panel (`/admin`)

Visible to operators with the `admin` role via the **Admin Panel** link in the sidebar. Admins can add, edit, deactivate and delete operators and reset passwords.

### Station settings

A form for this station's `station.json`, generated from the tester's `StationConfig` model. **Save and apply** validates the values, backs up the previous file, writes the new one and re-initializes the hardware. See [Station Configuration](user-guide.md#3-station-configuration).

### Not-ready overlay (setup / initialization failed)

While the tester cannot run tests, every page is covered by a full-screen overlay (shown even before login, with the login dialog on top):

- **Tester initialization failed** — `_init()` raised. Shows the exception type and message, an expandable traceback, and a **Retry initialization** button for logged-in operators.
- **Station setup** — `station.json` is missing or invalid; shows the reason and per-field errors.

Admins additionally get the station settings form in the overlay; other operators are told to get an admin. On a fresh install, saving also requires replacing the default `admin` password. Runs are refused until the tester is ready. See [Setup mode](user-guide.md#setup-mode-and-initialization-failures).

### Clear database

The **Danger Zone** section at the bottom of the admin panel has a **Clear Database** button. It permanently deletes all test runs and their results (including report and traceability data); operator accounts are kept. A warning dialog requires typing `DELETE` before the action is enabled. The backend also rejects the request unless it comes from a logged-in admin, includes the `DELETE` confirmation, and no run is in progress. The action is written to the log with the admin's username.

---

## DUT Editor (`/dut-editor`)

An admin-only page (a **DUT Editor** entry appears in the sidebar for admins) for editing `duts.json` as a tree.

- **Left — tree.** DUT → setup/cleanup, the **Test Suites** library (suite → setup, test cases, cleanup) and **Programs** (program → SN generator, suite references). Icons show the item type; test cases are iconed by their result type (Numeric, String, Bool, Pass/Fail, Numeric 2D). Badges mark `abortonfailure` (STOP), `infoonly` (INFO), `skip` (SKIP), retries (↻n), repetitions (×n), attribute overrides, admin-only programs and suites stored in their own file (FILE). An amber dot marks unsaved changes, a red/amber `!` validation errors/warnings. The filter box searches names, classes and modules.
- **Top bar.** **Add ▾** (context-aware: test case / setup / cleanup in a suite, suite reference / SN generator in a program, suite / program / DUT), Duplicate, Delete, Move up/down, Undo/Redo, Expand/Collapse all. The same actions are on the right-click menu. Shortcuts: Ctrl+Z / Ctrl+Y, Ctrl+D, Del, Alt+↑/↓, arrow keys to navigate and expand/collapse.
- **Drag & drop.** Drag test cases to reorder them or move them to another suite; drag suites, programs, suite references and DUTs to reorder them. Dropping a **library suite onto a program** adds a reference to it (the suite stays in the library). Hold **Ctrl** to copy instead of move. Invalid targets are highlighted red.
- **Right — editor.** A form for the selected item. Test case classes are picked from the classes the backend discovers; the class's result type selects the limits editor (min/max with a range preview, expected string/bool, per-point 2D limits or raw JSON for custom result types). Attribute tables show inherited attributes in italics. Renaming a suite updates every program reference to it. Every item has a **Notes** field, saved as `"_comment"`.
- **Saving.** Edits are a draft until **Save & Apply**. Errors (unknown class, duplicate names, missing suite, min > max, …) block saving; the status bar counts errors/warnings and clicking it jumps to them. The backend re-validates by importing every class and building every program, keeps a timestamped backup of `duts.json` (and of any suite file), writes the new file(s), reloads the DUTs and logs the change. The new config hash applies to following runs. **Import…/Export** load or download a `duts.json` into/from the draft.

The editor is read-only while a run is in progress, and when the tester builds its DUTs in code (`populate_duts()` overridden). Saving is refused if `duts.json` was changed on disk after the editor loaded it. Saving writes plain JSON: `//` comments of a JSON5 file are not kept (the dialog warns about this and the original stays in the backup) — use the Notes fields instead.

---

## Manual Control (`/controls`)

When a tester registers one or more [`ManualControl`](manual-control.md) plugins in `_init()`, a collapsible **Manual Control** section appears in the sidebar with a sub-button for each component visible to the current operator (admin-only by default).

Selecting a component opens `/controls?device=<id>`, which renders:

- **Group tabs** (when the component organizes readings/actions into groups)
- **Live Readings** — metric cards with engineering units, a **Refresh** button, and an **Auto-refresh** toggle
- **Actions** — schema-driven JSONForms inputs, optional confirmation dialogs for dangerous operations, and formatted results (scalar, key/value table, or JSON)
- **Raw Console** — optional interactive command/reply log for SCPI, serial, or RTT consoles

All manual controls are automatically disabled while a test run is in progress. See [Manual Instrument Control](manual-control.md) for how to register your drivers.

---

## Dashboard (`/`)

The main operator screen. Used to configure and run tests, and monitor live results.

### Control bar

At the top of the page:

**DUT image and selectors** — The active DUT image is shown beside drop-downs for choosing the device type and test program. Clicking the DUT thumbnail opens a full-size image overlay. The framework placeholder is used when the DUT has no image. Both selectors are disabled while a run is in progress.

**Unit Serial Number** — Programs without a serial-number generator accept a scanned or manually entered serial number. When an administrator is logged in and the program has no configured default, the field uses `0000` as a development placeholder. Operators must still enter the real unit serial number.

**Run / Stop button** — Starts the selected program. Turns into a Stop button while running; clicking Stop injects a graceful abort that marks the current test as ABORTED and skips the rest.

**Reload button** (circular arrow) — Re-reads `duts.json` and reinitialises all DUT definitions without restarting the server. Useful when editing test configuration during development. Disabled while a run is active.

**Report button** — Appears after a run completes. Downloads the HTML report for the most recent run. (See [Reports](reports.md).)

**Statistics row** — Live counters for Done/Total, Pass, Fail, Error, Skipped, Aborted, with a progress bar and elapsed time. The status text below the bar shows the name of the currently executing test case.

**Program Attributes panel** (collapsible) — If the selected program defines an `attr_schema`, its form is expanded automatically. The operator can collapse it or change attribute values (e.g. firmware version, test mode flags) before pressing Run. Changes take effect on the next run. The panel is read-only while a run is in progress.

### Results table

Below the control bar, a table shows one row per test case in the current program. Columns:

| Column | Description |
|---|---|
| **Run** (checkbox) | Admin-only. Enable or disable this test case. Toggling a setup/cleanup also enables/disables all tests in that suite. Disabled for non-admin operators and while a run is active. |
| **Time** | Elapsed time from run start when the test completed. Blank until the test executes. |
| **Suite** | The test suite this test belongs to. |
| **Test Name** | The test case name. A pulsing dot marks the currently running test. |
| **Min / Value / Max** | Tolerance bounds and measured value. For Numeric2d tests these show `-----` / `--See Plot--` / `-----`. |
| **Unit** | Engineering unit. |
| **Result** | Colour-coded badge: PASS (green), FAIL (red), ERROR (amber), SKIPPED (grey), INFOONLY (blue), ABORTED (purple). |
| **Comment** | Any comment set by the test case. |

For Numeric2d tests, an interactive chart is rendered in an expandable row directly below the test result, showing the measured curve against min/max tolerance bands.

### Framework Log modal

The floating button (bottom right) opens the log modal. It shows the live framework log — all `TestLogger` output from the current (or last) run, streaming in real time. Useful for debugging test cases without needing to attach a terminal. The log auto-scrolls to the bottom as new entries arrive.

### Test Dialog

If a test case calls `self.dialog.display(...)`, a modal appears and blocks the test until the operator responds. `display_non_blocking(...)` opens the same dialog without blocking; submitted responses leave it visible so the test can update its instructions, controls, and progress before calling `close()`. Both modes support JSON Schema forms and configurable buttons.

### Offline overlay

If the browser loses connection to the backend, a full-screen overlay appears ("Backend Disconnected") and blocks interaction until the connection is restored.

---

## Runs (`/results`)

A historical view of all recorded test runs, sorted newest first.

**Table columns:**

| Column | Description |
|---|---|
| — | Expand button — opens the full results table for that run inline (not currently implemented; expands are shown in reports). |
| **ID** | Auto-incremented run ID from the database. |
| **Device** | DUT name. |
| **Program** | Program name. A "Modified" badge appears if the operator changed skip states before running. |
| **Start Time** | Date and time the run started. |
| **Duration** | Total run time (HH:MM:SS). |
| **Result** | Colour-coded badge for the overall run outcome. |

Each row provides report actions:
- **View Report** — Opens the HTML report for that run in a new browser tab.
- **Download HTML** — Downloads the interactive report as a self-contained file.
- **Download PDF** — Downloads the printable PDF report.

Click **Refresh** (top right) to reload the list.

---

## Analysis (`/test-query`)

Yield, statistics and findings across many runs of one device. The page opens with the device tested last and the last 90 days; nothing has to be selected first. The selection is part of the address, so a view can be bookmarked or sent to a colleague, and the browser's Back button works.

### Selection

| Field | Description |
|---|---|
| **Device** | One DUT at a time: statistics of different products do not mix. |
| **Period** | A preset or your own dates. |
| **Programs / Stations** | Nothing checked means all. |
| **Compare by** | Splits the yield and each test's readings: station, program, tester version, operator, day, week, month, serial number prefix, or any value recorded with `RunMetadata` (for example `batch`). |
| **More options → Batch** | How many of the first characters of the serial number identify the batch. |
| **More options → Count** | *First result of each unit* (default): retests of failing units do not distort the statistics. *All results* counts everything. |
| **More options → Run kinds** | Production runs only, unless you choose others. |
| **More options → Include demo runs** | Runs made in demo mode are left out unless this is checked. |

Runs without a serial number count as separate units, so their retests cannot be recognised.

### Findings

The page looks for the following by itself and lists the most important first. Each finding says what was seen and what to check; **Show …** opens the test.

| Finding | Reported when |
|---|---|
| Differs by batch / station / program / version | The averages differ, chance is an unlikely explanation, and the difference is at least 10 % of the limit range or three standard deviations. |
| Varies more in one group | One group's standard deviation is at least twice the usual one. |
| Fails more often for one group | At least twice the failure rate of the others (tests and first-pass yield). |
| Drifts up / down | The readings follow a trend over the period. When it applies, the days until the average reaches the limit are estimated. |
| Little margin | Ppk is below 1.33 (below 1.0: high). If the spread would allow more, it says that the average is off centre. |
| Often passes when tested again | At least three units, and 30 % of the retested ones, failed the test and then passed it. |
| The measurement itself varies a lot | Testing the same unit again changes the reading by more than 30 % of the limit range. |
| Unusual unit passed | A passing reading is far from all others (more than six robust standard deviations). |
| Causes most failures, ends in errors, often skipped | Where to start, station problems, and untested units. |
| Always reads the same | Every reading is identical: the test may not measure at all. |
| Limit not set, limits changed, limits very wide | Hints about the configuration. A missing limit counts as 0. |
| Never failed | No failure in at least 100 units, with good margin, and how much time these tests take. **Candidates to review only:** the data cannot tell whether a requirement, a standard or safety calls for a test. |
| Measure the same thing, never fails on its own | Two tests that always agree. |

Findings are hints where to look, not proof of a cause. Most need at least 20 to 30 units, and groups need 5 results each.

To compare batches, record the batch with each run:

```python
from tester.TestUtil import RunMetadata
RunMetadata().set("batch", "2026-31")
```

### Yield and tests

*First-pass yield* is the share of units whose first finished run passed; *final yield* uses their last run. A unit counts once per program, and aborted runs are left out. The range in small print shows how far the true yield may be from the measured one.

The table lists every test. Click a column title to sort, for example **Ppk** for the least margin or **Time** for the slowest test. *Within limits* shows where the readings lie between the limits.

### One test

Click a test for its histogram with the limits, its readings over time (click one to open that run's report), a comparison of the groups and the single results. 2D tests show their latest 30 curves with the limits.

### Reports and exports

**PDF report** and **HTML report** contain the current selection: yield, findings, all tests, and charts of the tests with findings (see [Reports](reports.md#test-analysis-report)). Opened from a test, they cover only that test. **Statistics (CSV)** has one row per test and **All results (CSV)** every single result with full precision, for Excel or other tools.

Setup and cleanup steps are not included. With automatic retries only the last attempt is stored.
