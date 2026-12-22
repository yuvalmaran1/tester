# Reports

Reports can be generated as self-contained HTML or as PDF. HTML reports include interactive Plotly charts and embedded attachment downloads. PDF reports provide a portable, printable summary with traceability metadata, program attributes, and the complete result table.

---

## Generating a Report

### From the UI

After a run completes, **HTML** and **PDF** download buttons appear in the dashboard control bar.

On the **Runs** page (`/results`), every row has a view and a download button. View opens the report in a new browser tab; Download saves it locally.

### Programmatically

```python
from tester.TestReport import TestReport

# If you have a TestRun object (e.g. after calling tester.wait_for_test_end()):
report = TestReport(tester.test_run)
html_string = report.generate()
with open("./my_report.html", "w", encoding="utf-8") as f:
    f.write(html_string)

# Or save directly:
report = TestReport(tester.test_run, path="./my_report.html")
report.generate()

# Generate PDF bytes:
pdf_bytes = TestReport(tester.test_run).generate_pdf()
with open("./my_report.pdf", "wb") as f:
    f.write(pdf_bytes)
```

### From the database

```python
from tester.TestDB import TestDB
from tester.TestReport import TestReport

db = TestDB("./results.db")
run = db.get_run(run_id=42)
html = TestReport(run).generate()
pdf = TestReport(run).generate_pdf()
```

The HTTP API exposes `/get_report_pdf` for the latest run and `/generate_report_pdf/<id>` for a historical run.

---

## Report Contents

### Header

The report header shows:
- Framework name and the tester application version
- Framework (library) version recorded when the run executed
- Date and time the report was generated

The run's start time is shown with the station's UTC offset (e.g. *UTC+02:00*) when the run recorded one (runs made with framework schema version 1 or later).

### Summary statistics

Six stat cards across the top:
- **Overall Result** — PASS / FAIL / ERROR / ABORTED (colour-coded)
- **Tests Executed** — total count
- **Passed** — count of PASS results
- **Failed** — count of FAIL results
- **Errors** — count of ERROR results
- **Duration** — HH:MM:SS elapsed time

### Device Under Test

DUT name, description, product ID, and the DUT image (embedded as base64; falls back to the framework default image if not found).

### Test Program

Program name, description, start time, and duration. If the operator modified skip states before running, a **Modified** badge appears next to the program name. If the run stopped early, a **Stopped** row shows the reason (operator Stop with the operator's name, a test raising `AbortRunException`, an `abortonfailure` test failing, or an unhandled exception).

### Test Station

Station ID, hostname, tester application version, framework version, Python version and operating system of the station that executed the run.

### Calibration and Self-test

The software release, each declared calibration's state at run start and the station lock (see the user guide, *Calibrations, self-tests and verifications*). Says *No Calibration Required* when none applies.

### Reference Unit

Only for verification runs on a registered reference (golden) unit: the unit's name and serial number, then one row per compared test with the measured value, reference value, difference, allowed difference and result. Reference values whose test was not run are listed as *NOT RUN*. Omitted for other runs.

### Program Attributes

If the program has `attr` values, they are shown in a two-column table (Attribute / Value). These represent the parameter values that were active during the run (e.g. firmware version under test).

### Run Metadata

Key/value data recorded with `RunMetadata` (e.g. instrument serial numbers and calibration dates) — see [Run Metadata](utilities.md#run-metadata). Omitted when empty.

### Detailed Test Results

Results are grouped under full-width **Suite** header rows, each displaying its deduced suite-level result badge aligned in the **Result** column:

| Column | Description |
|---|---|
| **Time** | Elapsed time from run start |
| **Name** | Test case name |
| **Min** | Lower tolerance bound (or expected value for string/bool) |
| **Value** | Measured value |
| **Max** | Upper tolerance bound |
| **Unit** | Engineering unit |
| **Result** | Colour-coded badge |
| **Comment** | Free-text comment from the test case |

Numbers in Min / Value / Max are printed with the test's `decimals` when set (the PDF keeps trailing zeros, e.g. `3.300`); otherwise as measured. The full-precision value is stored in the database either way.

For **Numeric2d** test cases, a chart is rendered inline in the row immediately below the test result. HTML reports use an interactive Plotly chart; PDF reports use a printable vector chart in the same table position. Both show the measured curve (green) against min tolerance (blue dashed) and max tolerance (red dashed), with a shaded band between the limits. The axis labels use `x_decimals` / `decimals`.

### Attachments section

Download buttons are shown for:
- **tester.log** — the full framework log for this run (always present)
- **attachments.zip** — any files attached via `TestAttachment` (only present if attachments exist)

Both are embedded as base64 data-URIs so they download without a server.

---

## Report Appearance

The interactive HTML report opens in light mode and has a dark/light toggle button in the header (charts switch colours too; the button is hidden when printing). The PDF uses the same information hierarchy in a light, print-oriented layout: report header, six summary cards, side-by-side DUT and program panels, program attributes, colour-coded results, and page footers with run identity and page number. Both formats embed the same Vera Sans font family and use a matching type scale.

Result colours are preserved in both formats:

| Result | Colour |
|---|---|
| PASS | Green `#10b981` |
| INCOMPLETE | Orange `#f97316` |
| FAIL | Red `#ef4444` |
| ERROR | Amber `#f59e0b` |
| INFOONLY | Blue `#60a5fa` |
| SKIPPED | Slate `#64748b` |
| ABORTED | Purple `#a78bfa` |

The HTML report is fully responsive and renders on mobile screens. The PDF uses **portrait A4** pages: all summary, DUT, program, station, classification, and traceability information fits neatly on Page 1, and **Detailed Test Results** start cleanly on Page 2 with dynamically sized legal footers so notice text never overlaps page numbers.

---

## Test Analysis Report

The Analysis page makes a report about many runs instead of one, as PDF or HTML, for the current selection or for one test. It uses the same company logo, classification, form version, footer text and demo watermark as the run report, and the HTML version has the same light/dark switch. It is one self-contained file and needs no internet connection.

It contains the selection (device, period, programs, stations, what was counted), yield figures, notes about the data, findings, yield over time and by group, the statistics of every test, charts of the tests with findings of high or medium priority (20 at most), and how the numbers were calculated.

| Endpoint (login required) | Returns |
|---|---|
| `GET /api/analysis/report.pdf`, `GET /api/analysis/report.html` | The report. `download=1` downloads it instead of showing it. |
| `GET /api/analysis/export.csv` | One row per test, or every result with `what=results`. |

Query parameters: `dut` (default: the one tested last), `period` (days or `all`, default 90) or `start` / `end` (`YYYY-MM-DD`), `program`, `station` and `kind` (repeat for several), `group_by` (`station`, `program`, `version`, `operator`, `day`, `week`, `month`, `serial`, `meta:<key>`), `serial_prefix`, `mode` (`first` or `all`), `demo=1`, and `suite` + `name` for one test. Example, a weekly report made by a script:

```bash
curl -u user:password "http://station:5050/api/analysis/report.pdf?dut=Widget&period=7&group_by=meta:batch" -o weekly.pdf
```
