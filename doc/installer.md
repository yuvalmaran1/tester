# Windows Installer

`tester.package` turns a tester into a self-contained, **offline** Windows installer. Every tester built on the framework gets the same installation layout, launcher window and upgrade behaviour.

## What gets installed

| Location | Contents | On upgrade | On uninstall |
|---|---|---|---|
| `C:\Program Files\<name>\` | Embedded Python, all Python packages, the tester's files (`app\`), bundled CLI tools (`tools\`), `app.ico`, `launcher.py` | Replaced (old `python\`/`app\`/`tools\` are deleted first) | Removed |
| `C:\ProgramData\<app_id>\` | `station.json`, database, `logs\` (writable by operators) | Kept | Kept |

- Nothing is downloaded at install time; the station can be offline.
- Start-menu (and optional desktop / *Start when Windows starts*) shortcuts open the **launcher window**. It runs the tester in the background and shows its status: *Starting…*, *Ready*, *Running a test…*, *Not ready: \<reason\>* (e.g. initialization failed) or *Stopped: \<error\>*. Its buttons are **Open in browser**, **Open data folder** and **Exit**.
- The browser opens automatically when the tester is up. Starting the shortcut again only opens the browser; only one copy runs per station.
- Closing the browser leaves the tester running; **Exit** stops it (with a warning if a run is in progress).
- Output that would go to a console is written to `C:\ProgramData\<app_id>\logs\<app_id>.log`.

## Preparing a tester

### 1. Use `app_path()` / `data_path()`

Program files are read-only and replaced on every upgrade, so anything the tester writes must go to the data folder:

```python
from tester.paths import app_path, data_path

cfg = TesterConfig(
    duts_file=app_path("duts.json"),                # shipped with the release
    company_logo=app_path("assets", "logo.svg"),
    station_config_file=data_path("station.json"),  # per station, survives upgrades
    db_config=data_path("TestDB.db"),
    log_dir=data_path("logs"),
    ...
)
```

When the tester runs from source, both resolve to the folder of the started script, so nothing changes during development. Relative paths in `duts.json` (DUT images, dialog markdown) keep working: the launcher starts the tester with the program folder as working directory.

### 2. Add `requirements.txt`

Everything the tester imports, including the framework itself, pinned to a release:

```text
tester @ git+https://github.com/yuvalmaran1/tester@v1.1.0
pyvisa==1.14.1
```

### 3. Add `installer.json` (JSON5, next to the tester script)

```jsonc
{
    "name": "Smart Sensor Board Tester",
    "app_id": "SmartSensorBoardTester",
    "publisher": "Example Corp",
    "entry": "example_tester.py",
    "requirements": "requirements.txt",
    "exclude": ["scratch/**"],
    "data_files": ["station.json"],
    "network": "local",
    "port": 5050
}
```

| Field | Default | Description |
|---|---|---|
| `name` | *required* | Display name: window title, Start menu, *Apps & features* |
| `app_id` | *required* | Stable identifier (letters, digits, `_ . -`): data folder name and upgrade key. **Never change it** — a new `app_id` installs a second, separate application |
| `entry` | *required* | The tester script, run as `__main__` |
| `publisher` | `""` | Shown in *Apps & features* |
| `version` | — | Installer version; normally given with `--version` or `TESTER_VERSION` |
| `requirements` | — | pip requirements file installed into the bundle |
| `include` | `["**/*"]` | Glob patterns (relative to `installer.json`) of files to install |
| `exclude` | `[]` | Extra patterns to leave out. Always excluded: `__pycache__`, `*.pyc`, `*.db`, `.git`, `.venv`, `logs/`, `build/`, `dist/`, `installer.json`, `requirements*.txt` |
| `data_files` | `[]` | Copied to the data folder **only if not already there** (e.g. a default `station.json`). Omit `station.json` to have each station configured from the [setup screen](user-guide.md#setup-mode-and-initialization-failures) on first start |
| `tools` | `[]` | External CLI tools (`{name, url, extract}`) downloaded at build time, extracted into `{app}\tools`, and prepended to `PATH` by `launcher.py` (e.g. `probe-rs.exe`) |
| `network` | `"local"` | `"local"`: only this PC can open the UI (listens on `127.0.0.1`, no firewall rule). `"lan"`: other machines can reach the UI and REST API (listens on `0.0.0.0`, adds an inbound firewall rule for `port`) |
| `port` | `5050` | Web UI port |
| `icon` | default tester icon | `.ico` or `.png` file for the installer, Start Menu/Desktop shortcuts, and startup window (`.png` is auto-converted to multi-size `.ico`; omits to use `tester/Assets/app.ico`). Set `TesterConfig.app_icon` for the browser favicon (`/favicon.ico` and `/icon.svg`). |
| `python_version` | build Python | Embedded CPython version; must have the same minor version as the Python running the build |
| `manual` | — | Generate a PDF user manual; see [User manual](#user-manual) |

Use `"lan"` only when other machines need the tester (an MES driving the REST API, remote viewing). Login is currently station-wide, so anyone who can reach the port acts as the logged-in operator.

## User manual

Add a `manual` section to `installer.json` to generate a PDF user manual with every build. It is installed next to the tester, gets a Start-menu shortcut, and is linked as **User manual** in the web UI's side bar (served at `/manual`).

```jsonc
"manual": {
    "title": "Smart Sensor Board Tester - User Manual",          // optional
    "duts": "duts.json",                                        // default
    "station_config": "example_tester:SensorBoardStationConfig", // module:Class, optional
    "chapters": ["manual/fixture-setup.md"],                    // optional
    "logo": "assets/logo.png"                                   // optional, PNG/JPG
}
```

The manual contains:

1. A title page (name, version, publisher, date) and a table of contents; the PDF also has bookmarks.
2. The framework's standard operator chapters: starting the tester, logging in, running a test (including why Run may be blocked), calibration, self-tests and station maintenance (Dashboard status, Maintenance page and log, reporting and resolving faults), results and reports (including the Calibration and Self-test section), what to do when the tester is not ready.
3. The tester's own `chapters`, in order (e.g. fixture set-up, safety, daily checks).
4. **Devices and test programs**, generated from `duts.json`: the declared calibrations and self-tests (kind, performing program, validity, `description`, and what requires each) and the maintenance log categories, then each DUT with its image, its programs (kind, admin-only, retry and required calibrations noted), and every test suite with each test's limits, unit and flags (information only, stops the run on failure, retries, required calibrations). Write calibration `description`s for operators — they appear in the manual.
5. **Station settings**, generated from the `StationConfig` model: title, description, default and allowed values of every setting (secrets are not shown).
6. Administration (operators, station settings, station lock, calibration override, manual controls, clearing the database, DUT editor) and troubleshooting chapters, including the data folder location.

## Release manifest

Every build writes `release-manifest.json` into the installed application folder with the SHA-256 of each application file and of the bundled `tester` framework, and a **release hash** that identifies the release. The build fails if the framework is not bundled or if the staged tester does not verify against its own manifest (smoke test). On a station, any change to an installed file shows the software as *modified* and blocks runs until the release is reinstalled; see [Software release check and station lock](user-guide.md#software-release-check-and-station-lock). The release hash is printed by the build and shown on every report.

Write chapters in this markdown subset: `#`/`##`/`###` headings (each `#` starts a new page), paragraphs, `-` and `1.` lists, `**bold**`, `*italic*`, `` `code` ``, `> note` paragraphs, `|` tables and `![caption](image.png)` images (paths relative to the chapter file; PNG, JPG or SVG). Give `StationConfig` fields a `title` and `description` (`pydantic.Field`) so the settings table is readable.

Build only the manual — for example to review it — with:

```bash
python -m tester.package manual installer.json --version 1.2.0 --output dist/user-manual.pdf
```

## Building

Requirements: Windows, a python.org CPython of the version to bundle (with Tcl/Tk), and [Inno Setup 6](https://jrsoftware.org/isinfo.php).

```bash
pip install -r requirements.txt        # from the tester's folder; includes the framework
python -m tester.package build installer.json --version 1.2.0
```

The setup file is written to `dist\<app_id>-<version>-setup.exe`; with a `manual` section the PDF is also written to `dist\<app_id>-<version>-user-manual.pdf`. Options:

| Option | Description |
|---|---|
| `--version` | Installer version (else `TESTER_VERSION`, else `installer.json`, else `0.0.0`) |
| `--output` | Output folder (default `dist`) |
| `--cache` | Download cache (default `~\.cache\tester-package`) |
| `--python-zip` | Local embeddable Python zip, for builds without internet |
| `--iscc` | Path to `ISCC.exe` (else `ISCC` environment variable, `PATH` or the default install folders) |
| `--no-compile` | Stage the files and generate the `.iss` script only |

Every build **smoke-tests the bundle**: it starts the bundled tester (with the default `data_files`) on a free port and fails unless the web UI answers. A warning is printed if the tester is not ready with the default data.

## Releasing from GitHub

A reusable workflow builds the installer on `windows-latest` and attaches it to the release of the pushed tag. In the tester's repository:

```yaml
# .github/workflows/release.yml
name: Release
on:
  push:
    tags: ["v*.*.*"]
permissions:
  contents: write
jobs:
  release:
    runs-on: ubuntu-latest
    steps:
      - run: gh release create "$GITHUB_REF_NAME" --repo "$GITHUB_REPOSITORY" --generate-notes
        env:
          GH_TOKEN: ${{ github.token }}
  installer:
    needs: release
    uses: yuvalmaran1/tester/.github/workflows/build-installer.yml@v1.1.0
    with:
      installer-config: installer.json   # default
      python-version: "3.13"             # default
      release: true
```

The installer version is the tag without its leading `v`. The release gets `<app_id>-<version>-setup.exe` and, if `installer.json` has a `manual` section, `<app_id>-<version>-user-manual.pdf`. Without `release: true` both are only uploaded as a workflow artifact. The calling repository must be able to read this repository's workflows (public repository, or [shared access](https://docs.github.com/en/actions/sharing-automations/sharing-actions-and-workflows-with-your-organization)).

This repository's own release builds `example_tester/installer.json` the same way.

## Silent install and uninstall

```powershell
<app_id>-<version>-setup.exe /VERYSILENT /SUPPRESSMSGBOXES /NORESTART
& "C:\Program Files\<name>\unins000.exe" /VERYSILENT /SUPPRESSMSGBOXES /NORESTART
```

Both need administrator rights. Remove `C:\ProgramData\<app_id>` manually to also delete station data.

## Environment variables

Set by the launcher; can also be used when running a tester from source.

| Variable | Default | Description |
|---|---|---|
| `TESTER_APP_DIR` | script folder | Returned by `app_path()` |
| `TESTER_DATA_DIR` | script folder | Returned by `data_path()` |
| `TESTER_PORT` | `5050` | Web server port |
| `TESTER_HOST` | `0.0.0.0` | Web server listen address |
