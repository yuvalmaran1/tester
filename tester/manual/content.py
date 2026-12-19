"""Standard operator chapters included in every tester's user manual.

Markdown subset understood by ``tester.manual``: ``#``/``##``/``###`` headings,
paragraphs, ``-`` and ``1.`` lists, ``**bold**``, ``*italic*``, `` `code` ``,
``![caption](image.png)``, ``> note`` paragraphs and ``|`` tables. ``%NAME%``,
``%URL%`` and ``%DATA_DIR%`` are replaced with the tester's values.
"""

STARTING = """\
# Starting the tester

Start **%NAME%** from the Start menu (or the desktop shortcut). A small window opens showing the tester name, version number, and status while the tester runs in the background:

- **Starting...** - the tester is loading.
- **Ready** - tests can be run.
- **Running a test...** - a test run is in progress.
- **Not ready: ...** - the tester cannot run tests yet; the reason is shown (see *When the tester is not ready*).
- **Stopped: ...** - the tester stopped because of an error. Note the message and see *Troubleshooting*.

The web interface opens in the browser automatically once the tester is up. Use the window's buttons to:

- **Open in browser** - open the interface again (%URL%).
- **Open data folder** - open the folder with the station settings, database and log files.
- **Exit** - cleanly stop the tester and close hardware connections (equivalent to **Exit Application** in the web sidebar). You are warned if a test run is in progress.

> Closing the browser does not stop the tester. Starting the shortcut again while the tester is running only opens the browser.
"""

LOGIN = """\
# Logging in

When the interface opens, log in with the user name and password you received from your administrator. Your name is shown at the bottom of the side bar and is recorded with every test run.

Use **Log out** in the side bar when you leave the station. The next operator must log in before tests can be run.

> On a new installation the administrator account is **admin** with password **admin**. The administrator is asked to change it during station setup.
"""

RUNNING = """\
# Running a test

The **Dashboard** page is used to run tests.

1. Select the **Device Under Test** and the **Test Program** at the top of the page.
2. Scan or type the **Unit Serial Number** of the unit being tested (not needed if the program assigns serial numbers automatically).
3. If the program has settings (the **Program Attributes** panel), check or change them.
4. Administrators may optionally clear the check box of individual tests or an entire test suite to skip them. Click a suite header row to collapse or expand its test cases.
5. Press **Run**.

During the run the results table groups tests under collapsible suite headers, showing each suite's aggregate result badge alongside each test's measured value, limits, and result. The progress bar shows how many tests are done, and the counters show how many passed, failed, had an error or were skipped. Press **Stop** to abort the run.

Some tests ask for an action (for example connecting a cable or entering a value). A dialog appears in the browser - follow the instructions and press the requested button. The test waits until you answer.

## Results

| Result | Meaning |
|---|---|
| PASS | The value is within its limits (and for a full run, all required tests executed and passed). |
| INCOMPLETE | No test failed, errored, or aborted, but an administrator modified skip selections before running; not a full acceptance pass. |
| INVALID | The run was started, through an administrator override, while a calibration or self-test it requires was not valid; it can never count as a pass. |
| FAIL | The value is outside its limits. |
| ERROR | The test could not be completed (for example an instrument did not answer). |
| SKIPPED | The test was not run (cleared by an administrator, disabled by configuration, or skipped after an earlier failure). |
| INFOONLY | The value is recorded for information only and does not affect the result. |
| ABORTED | The run was stopped. |

The run passes only if no test failed, had an error, or was aborted, and no tests were manually skipped by the operator. Some tests are retried automatically after a failure; the comment then says on which attempt the test passed.
"""

RESULTS = """\
# Results and reports

Every run is saved with the serial number, the operator, the test station, the date, all results and the run log.

- The **Runs** page lists all runs. Open a run to view its report, or download it as HTML or PDF. If a run was stopped early, hover over its result to see why.
- The **Tests** page shows the values of one or more tests across many runs, with a histogram - useful to see trends and how close units are to their limits. You can filter by test station.

PDF reports use a portrait A4 layout with all summary, DUT, program, and station traceability metadata on page 1 and suite-grouped detailed test results starting on page 2. Each report shows a **Config Hash**, **Station Hash**, Station Lock verification status (or Demo Mode watermark when run in Demo Mode), and the software/framework versions that ran the test.
"""

NOT_READY = """\
# When the tester is not ready

If the station settings are missing or invalid, or the tester cannot connect to its hardware, every page shows a full-screen message and tests cannot be run.

- **Tester initialization failed** - the tester could not initialize its hardware. The message shows the reason; **Show details** shows the technical details. Check that the instruments are switched on and connected, then press **Retry initialization**.
- **Station setup** - the station has not been configured yet, or its settings are invalid. An administrator must log in and enter the station settings.

If retrying does not help, call your administrator.
"""

ADMIN = """\
# Administration

Operators with the **admin** role see an **Admin Panel** link in the side bar.

## Operators

Add operators, change their name or role, deactivate or delete them, and set new passwords. The account you are logged in with cannot be deleted.

## Station settings and Demo Mode

The **Station Settings** page in the side bar shows the settings of this station (see the *Station settings* chapter for their meaning). **Save and apply** checks the values, keeps a backup of the previous settings in the data folder and reconnects the hardware. Settings cannot be changed while a test is running or while the station is locked. Enabling **Demo mode** runs the tester with simulated hardware (when supported by the tester) and watermarks all reports as `DEMO`.

## Station lock

The **Station Lock** page lets an administrator seal the station's active files, versions, and configuration hashes. While locked, station settings and DUT edits are blocked, and every report is stamped as verified (or flags any detected drift).

## Manual controls

Administrators see a **Manual Control** section in the side bar for directly operating bench instruments (such as power supplies, debug probes, or DUT consoles) when no automated run is in progress.

## Clearing the database

**Clear Database** (in the *Danger Zone*) permanently deletes all runs and results. Operator accounts are kept. Type **DELETE** to confirm. Make a copy of the data folder first if the results may still be needed.

## Admin-only programs

Some programs (for example calibration) can only be run by administrators; they are not shown to other operators.

## DUT Editor

Administrators also see a **DUT Editor** entry in the side bar. It shows the products (DUTs), their test suites, test cases and programs as a tree on the left; select an item to change it on the right. Use the **Add**, delete and move buttons above the tree, or drag items to reorder them — drag a test suite onto a program to add it to that program. Changes are only used after **Save & Apply**, which checks the configuration, keeps a backup of the previous one and reloads the programs. Items with a red mark have errors that must be fixed first. The editor cannot be used while a test is running.
"""

TROUBLESHOOTING = """\
# Troubleshooting

| Problem | What to do |
|---|---|
| The browser does not open | Press **Open in browser** in the tester window, or open %URL% manually. |
| The window shows *Stopped* | Note the message, press **Open data folder** and send the file in the *logs* folder to your administrator. Then start the tester again. |
| *Tester initialization failed* | Check the instruments and cables, press **Retry initialization**. An administrator should check the station settings. |
| A test always shows ERROR | Open the run log on the Dashboard for the reason, and check the instrument used by the test. |
| Forgotten password | An administrator can set a new password in the Admin Panel. |

## Data folder

All station data is kept in **%DATA_DIR%**:

- *station.json* - the station settings (with backups of earlier versions),
- *TestDB.db* - the test results database,
- *logs* - log files.

This folder is kept when the tester is upgraded or uninstalled. Back it up regularly.
"""

OPERATOR_CHAPTERS = [STARTING, LOGIN, RUNNING, RESULTS, NOT_READY]
ADMIN_CHAPTERS = [ADMIN, TROUBLESHOOTING]
