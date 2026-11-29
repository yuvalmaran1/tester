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

With a company name, the sidebar shows the company name in bold and the tester name beneath it. The logo is drawn at 34×34 px (aspect ratio preserved), so a square image works best. A missing logo file falls back to the framework icon.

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

When `require_login=True` (the default), a login dialog is shown on every page until an operator signs in. The sidebar shows the logged-in operator and a **Log out** button. Logging out returns the station to the login dialog; logging out from the Admin page also navigates back to the Dashboard.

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

## Dashboard (`/`)

The main operator screen. Used to configure and run tests, and monitor live results.

### Control bar

At the top of the page:

**DUT image and selectors** — The active DUT image is shown beside drop-downs for choosing the device type and test program. The framework placeholder is used when the DUT has no image. Both selectors are disabled while a run is in progress.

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
| **Run** (checkbox) | Enable or disable this test case. Toggling a setup/cleanup also enables/disables all tests in that suite. Grey while a run is active. |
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

## Tests (`/test-query`)

A cross-run analysis view for querying and visualising historical test results for specific test cases.

### Filter panel

Select which data to retrieve using multi-select drop-downs:

| Filter | Description |
|---|---|
| **Test Names** | One or more test case names (populated from the database). At least one is required to run a query. |
| **Programs** | Limit results to specific programs. |
| **Devices Under Test** | Limit results to specific DUTs. |
| **Results** | Limit to specific outcomes (PASS, FAIL, ERROR, SKIPPED, ABORTED). |
| **Start Date / End Date** | Date range filter. |

Click **Query Results** to fetch matching records. Click **Clear** to reset all filters.

### Histograms

For each selected test name, a histogram is rendered above the results table (for numeric, bool, string, and passfail types). The histogram shows the distribution of outcomes or values across all matching runs — useful for spotting drift, systematic failures, or margin issues.

### Results table

Below the histograms, a flat table lists every individual test result matching the filters, with columns for Run ID, Program, DUT, Suite, Test Name, Result, Value, Unit, and Timestamp. Numeric2d results include the interactive plot inline.

Results are excluded from setup and cleanup test cases — only regular test cases are shown here.
