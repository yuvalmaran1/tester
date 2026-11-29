"""
paths.py
========
Locations of a tester's files, independent of how it was started.

* ``app_dir()``  — read-only program files (the tester script, ``duts.json``, test
  modules, assets). Replaced on every upgrade.
* ``data_dir()`` — writable, per-station data (``station.json``, the SQLite database,
  logs). Preserved across upgrades and uninstalls.

When running from source both resolve to the folder of the started script. The
installer's launcher sets ``TESTER_APP_DIR`` / ``TESTER_DATA_DIR`` (program files and
``C:\\ProgramData\\<app_id>``)::

    from tester.paths import app_path, data_path

    cfg = TesterConfig(
        duts_file=app_path("duts.json"),
        station_config_file=data_path("station.json"),
        db_config=data_path("TestDB.db"),
        log_dir=data_path("logs"),
        ...
    )
"""
import os
import sys
from pathlib import Path

APP_DIR_ENV = "TESTER_APP_DIR"
DATA_DIR_ENV = "TESTER_DATA_DIR"


def app_dir() -> Path:
    env = os.environ.get(APP_DIR_ENV)
    if env:
        return Path(env)
    main = sys.argv[0] if sys.argv and sys.argv[0] not in ("", "-c") else ""
    return Path(main).resolve().parent if main else Path.cwd()


def data_dir() -> Path:
    env = os.environ.get(DATA_DIR_ENV)
    path = Path(env) if env else app_dir()
    path.mkdir(parents=True, exist_ok=True)
    return path


def app_path(*parts) -> str:
    return str(app_dir().joinpath(*parts))


def data_path(*parts) -> str:
    return str(data_dir().joinpath(*parts))
