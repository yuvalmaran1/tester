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

Your login applies to the browser you are using. Another browser or PC connected to the same tester asks for its own login.

When the interface opens, log in with the user name and password you received from your administrator. Your name is shown at the bottom of the side bar and is recorded with every test run.

Use **Log out** in the side bar when you leave the station. The next operator must log in before tests can be run.

> On a new installation the administrator account is **admin** with password **admin**. The administrator is asked to change it during station setup.
"""

RUNNING = """\
# Running a test

The **Dashboard** page is used to run tests.

1. Select the **Device Under Test** and the **Test Program** at the top of the page.
2. Scan or type the **Unit Serial Number** of the unit being tested. It is not needed when the program assigns serial numbers automatically, or for station maintenance programs (calibrations, self-tests and verifications) unless they ask for one.
3. If the program has settings (the **Program Attributes** panel), check or change them.
4. Administrators may optionally clear the check box of individual tests or an entire test suite to skip them. Click a suite header row to collapse or expand its test cases.
5. Press **Run**.

During the run the results table groups tests under collapsible suite headers, showing each suite's aggregate result badge alongside each test's measured value, limits, and result. The progress bar shows how many tests are done, and the counters show how many passed, failed, had an error or were skipped. Press **Stop** to abort the run.

Some tests ask for an action (for example connecting a cable or entering a value). A dialog appears in the browser - follow the instructions and press the requested button. The test waits until you answer.

## Warning banners

A banner at the top of every page warns when results from this station must not be used to accept units:

| Banner | Meaning |
|---|---|
| **SOFTWARE MODIFIED - NOT THE RELEASED VERSION** (red) | Files of the installation were changed. Runs are blocked; call your administrator. |
| **CONFIGURATION DEVIATION - DO NOT ACCEPT DUT** (red) | The station settings changed after the station was locked. |
| **STATION UNLOCKED - NOT FOR DUT ACCEPTANCE** (amber) | The station settings have not been locked (qualified). |
| **DEMO MODE - SIMULATED HARDWARE - NOT FOR DUT ACCEPTANCE** (red) | The tester runs without real instruments. |
| **DEVELOPMENT BUILD - NOT A RELEASED INSTALLATION** (amber, thin) | The tester is not running from a released installation (engineering use only). |

## When Run is not available

The **Run** button is disabled, and a message above the results table says why, when:

- **Serial number required** - enter the unit serial number.
- **Run blocked** - a calibration or self-test the program needs has expired, failed, or has not been done on this station; run the calibration or self-test program it names (see *Calibration, self-tests and station maintenance*), or ask an administrator. It is also blocked when the installed software has been modified (it is not the released version): call your administrator.
- **Station out of service** - a fault has been reported on the station (for example a faulty instrument). No tests can run until the fault is resolved on the **Maintenance** page.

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

The run passes only if no test failed, had an error, or was aborted, and no tests were manually skipped by the operator. Some tests are retried automatically after a failure; the comment then says on which attempt the test passed. When a run stops early, the reason is recorded (stopped by the operator, a test that stops the run on failure, or an error). A run that was cut off because the tester stopped (power loss or crash) is recorded as ABORTED with the reason *Interrupted* when the tester starts again; the results stored up to that point are kept.
"""

MAINTENANCE = """\
# Calibration, self-tests and station maintenance

Some tests can only be trusted when the station itself has been checked. The tester keeps track of three kinds of station maintenance, each performed by an ordinary test program:

| Kind | Purpose |
|---|---|
| Calibration | Calibrating a station instrument or fixture (for example measuring a power supply's error). |
| Self-test | A quick check that the instruments and fixture work, often required once a day. |
| Verification | Testing a reference (golden) unit to confirm the station measures correctly. |

For a verification, pick the **Reference Unit** from the list where the serial number is usually entered. The station compares each result with the value known for that unit, as well as with the normal limits; a result too far from it fails, and the verification fails with it. Units that are not registered as reference units cannot be used. The run report lists every compared value in its **Reference Unit** table.

Each one stays valid for a number of days and/or production runs after its program last **passed on this station**. The programs and tests that need it are blocked once it expires, fails, or has never been done. The calibrations and self-tests of this tester, and what needs them, are listed in the *Devices and test programs* chapter.

## Status on the Dashboard

Below the serial number, the Dashboard shows the state of every calibration and self-test: how many days or runs are left, and which ones the selected program needs. A calibration that is **due soon** is shown in amber - plan to repeat it. When one the program needs is not valid, the run is blocked and the message names it.

To renew a calibration or self-test, select the device and program that performs it (named in the message and in the *Devices and test programs* chapter) and run it. When it passes, the blocked programs can run again. Calibration programs may be restricted to administrators.

## The Maintenance page

The **Maintenance** page in the side bar shows:

- **Faults** - open faults, and the form to report a new one (see below).
- **Calibration and self-test** - one card per calibration and self-test with its state, last pass, expiry and runs left.
- **Add a maintenance entry** - record work done on the station: pick a category, describe what was done, and optionally enter the serial of the instrument or fixture. Entries are recorded with your name and the time and cannot be changed; to correct one, add a new entry.
- **Maintenance log** - everything that happened on the station, newest first: calibration, self-test and verification runs, calibration state changes, administrator overrides, faults, manual entries, station lock events, software checks, downtime reasons and database backups. Filter it by type, category and date.

**View report (PDF)** prints the station status and the log for the selected period.

## Reporting a faulty instrument

When an instrument or the fixture is faulty, report it so nobody tests with it:

1. Open the **Maintenance** page.
2. Under **Faults**, enter the faulty instrument or asset (for example *DMM SN-1234*) and what is wrong.
3. Choose what it blocks: **the whole station** (out of service - no test can run) or **only tests that require a calibration** (pick the calibration or self-test that depends on the instrument).
4. Optionally pick a calibration or self-test that must pass again after the repair.
5. Press **Report fault**.

The Dashboard then shows the fault in red and refuses the affected runs. When the instrument is repaired or replaced, enter what was done next to the fault and press **Resolve**. If a calibration or self-test was linked, run it again: the blocked tests are released once it passes. Both the report and the resolution stay in the maintenance log.

## Why was the station down?

On some testers the Dashboard asks why the station was down: after the tester did not shut down normally (for example a power cut or a crash), and when the station comes back from *setup required*. Pick the reason from the list, add a note if it helps, and press **Save**. If you do not know, press **Skip**. Either way the answer goes to the maintenance log, with how long the station was down.
"""

RESULTS = """\
# Results and reports

Every run is saved with the serial number, the operator, the test station, the date, all results and the run log.

- The **Runs** page lists all runs. Filter the columns by device, program, kind (production, calibration, self-test, verification), serial number, operator, station or result. Open a run to view its report, or download it as HTML or PDF. If a run was stopped early, hover over its result to see why.
- The **Analysis** page shows the yield and the statistics of all tests of a device over many runs, and lists what stands out: a batch or station that differs, a reading that drifts, a test with little margin or one that only passes when repeated. Click a test to see its readings. **PDF report** and **HTML report** at the top save the current view. Findings show where to look; they do not prove a cause.

PDF reports use a portrait A4 layout with all summary, DUT, program, and station traceability metadata on page 1 and suite-grouped detailed test results starting on page 2. Each report shows a **Config Hash**, **Station Hash**, and the software/framework versions that ran the test.

## Calibration and Self-test section

Every report has a **Calibration and Self-test** table showing the state of the station when the run started:

- A **Software release** row: the released version and its release hash (PASS when the installation was unchanged, MODIFIED when it was not, DEV BUILD when not installed from a release).
- One row per calibration and self-test, with its result (PASS, EXPIRED, FAIL or NOT DONE), whether this program required it, the run that last passed it with its date and operator, and the days or runs that were left.
- A **Station lock** row showing who locked the station and when.
- When the tester has no calibrations, or the program needs none, the section says **No Calibration Required**.

A run that was allowed through an administrator override is marked **INVALID** with the reason. Reports of runs on an unlocked or changed (drifted) station carry a warning banner at the top, and runs in Demo Mode are watermarked *DEMO*; such results must not be used to accept units.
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

At the top of the **Maintenance** page an administrator can lock (seal) this station's settings once they have been verified, with an optional qualification note. While locked, station settings and DUT edits are blocked. Every report lists the lock in its *Calibration and Self-test* table; if the settings change after locking, the station is shown as drifted and reports carry a warning that their results must not be used to accept units. Unlock, change, and lock again to qualify new settings. Lock, unlock and drift events appear in the maintenance log.

The lock covers only the station settings. The tester software itself - the tests, their limits and the framework - is checked against the released version (see *Software release* below), and locking cannot approve a changed installation.

## Software release

The tester checks that the installed software is exactly the version that was released and installed. The **Maintenance** page shows the result:

- **Software release ... verified** - the installation is unchanged. Its *release hash* is printed on every report; all stations running the same release show the same hash.
- **Software modified** - files of the installation were changed. Runs are blocked and the changed files are listed. Reinstall the released version; an administrator can override one run, which is then **INVALID**.
- **Development build** - the tester is not running from an installation (engineering use only).

## Calibration override

When a run is blocked because a required calibration is not valid, an administrator can press **Override once...** on the Dashboard and enter a reason. Only the next run of the selected program is allowed. That run is marked **INVALID** - it can never pass - and the override, with its reason and the administrator's name, is recorded in the maintenance log and in the run report. A fault that puts the whole station out of service cannot be overridden; resolve it instead.

## Manual controls

Administrators see a **Manual Control** section in the side bar for directly operating bench instruments (such as power supplies, debug probes, or DUT consoles) when no automated run is in progress.

## Station health

The **Station Health** section of the Admin Panel shows free disk space on the data drive, the database size and schema version, the last database backup, unhandled software exceptions, and instrument communication errors, today and for each of the last 7 days, with the last error of each instrument. Warnings at the top point out low disk space, a missing or old backup, and errors today. **Download backup** (under *Database Operations*) is recorded as the station's last backup.

## Clearing the database

**Clear Database** (in the *Danger Zone*) permanently deletes all runs and results. Operator accounts and the maintenance log are kept. Because calibrations and self-tests are valid only from their last passing run, they all become *Never done* and must be run again before production. Type **DELETE** to confirm. Make a copy of the data folder first if the results may still be needed.

## Admin-only programs

Some programs (for example calibration) can only be run by administrators; they are not shown to other operators.

## DUT Editor

Administrators also see a **DUT Editor** entry in the side bar. It shows the products (DUTs), their test suites, test cases and programs as a tree on the left; select an item to change it on the right. Use the **Add**, delete and move buttons above the tree, or drag items to reorder them — drag a test suite onto a program to add it to that program. Changes are only used after **Save & Apply**, which checks the configuration, keeps a backup of the previous one and reloads the programs. Items with a red mark have errors that must be fixed first. The editor cannot be used while a test is running.

**Calibrations & self-tests**, above the tree, lists the station calibrations, self-tests and verifications: the program that performs each, and how many days and/or production runs a pass stays valid (with an optional *due soon* warning). Programs, suites and test cases choose what they need under **Requires**. **Reference units** lists the golden units: their serial number, device, and the known value and allowed difference (absolute, or a percentage of the value) for each test they check. The same section holds the **Maintenance log categories** offered when adding a maintenance entry; they are part of the tester configuration, so every station offers the same list.

> The DUT configuration is part of the tester software. Saving it with the editor on an installed station shows the software as *modified* and blocks runs, and an upgrade replaces it. Use the editor on an engineering station; ship changes as a new tester release.
"""

TROUBLESHOOTING = """\
# Troubleshooting

| Problem | What to do |
|---|---|
| The browser does not open | Press **Open in browser** in the tester window, or open %URL% manually. |
| The window shows *Stopped* | Note the message, press **Open data folder** and send the file in the *logs* folder to your administrator. Then start the tester again. |
| *Tester initialization failed* | Check the instruments and cables, press **Retry initialization**. An administrator should check the station settings. |
| A test always shows ERROR | Open the run log on the Dashboard for the reason, and check the instrument used by the test. |
| *Run blocked* naming a calibration | Run the calibration or self-test named in the message (Dashboard, or the *Calibration and self-test* cards on the Maintenance page). If it is restricted to administrators, call one. |
| *Run blocked: Installed software differs from release* | Files of the installation were changed. Reinstall the released version of the tester (the station data is kept). |
| *Station out of service* | An open fault blocks the station. See it under **Faults** on the Maintenance page; once the instrument is repaired, resolve the fault and repeat any calibration it names. |
| A calibration shows *Failed* although it passed recently | A fault linked to it is open, or was resolved after its last pass - run it again. |
| Forgotten password | An administrator can set a new password in the Admin Panel. |

## Data folder

All station data is kept in **%DATA_DIR%**:

- *station.json* - the station settings (with backups of earlier versions),
- *TestDB.db* - the test results database, including the maintenance log,
- *logs* - log files.

This folder is kept when the tester is upgraded or uninstalled. Back it up regularly. When a new version changes the database layout, the previous database is first copied to *TestDB.pre-migration-<date>.bak* in the same folder.
"""

OPERATOR_CHAPTERS = [STARTING, LOGIN, RUNNING, MAINTENANCE, RESULTS, NOT_READY]
ADMIN_CHAPTERS = [ADMIN, TROUBLESHOOTING]
