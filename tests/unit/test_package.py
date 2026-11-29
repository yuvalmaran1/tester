"""Installer builder (tester.package) and desktop launcher helpers."""
import pytest
from pydantic import ValidationError

from tester.desktop import describe
from tester.package import InstallerConfig, collect_files, numeric_version, render_iss


def _cfg(**kw):
    return InstallerConfig(**{"name": "My Tester", "app_id": "MyTester", "entry": "my_tester.py", **kw})


def test_collect_files_applies_defaults_excludes_and_data_files(tmp_path):
    for rel in ["my_tester.py", "duts.json", "station.json", "tests/a.py", "tests/__pycache__/a.pyc",
                "TestDB.db", "requirements.txt", "installer.json", "dist/old.exe", "notes/skip.md"]:
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text("x")

    files = collect_files(tmp_path, _cfg(data_files=["station.json"], exclude=["notes/**"]))

    assert files == ["duts.json", "my_tester.py", "tests/a.py"]


@pytest.mark.parametrize("version,expected", [("1.2.3", "1.2.3.0"), ("v2.0.1-rc1", "2.0.1.1"), ("dev", "0.0.0.0")])
def test_numeric_version(version, expected):
    assert numeric_version(version) == expected


def test_app_id_is_validated():
    with pytest.raises(ValidationError):
        _cfg(app_id="my tester")
    with pytest.raises(ValidationError):
        _cfg(mode="service")  # unknown keys are rejected


def test_iss_escapes_values_and_is_stable_across_versions(tmp_path):
    cfg = _cfg(name='Rig {A} "B"', port=5071)

    v1 = render_iss(cfg, "1.0.0", tmp_path, tmp_path, None, has_data=True)
    v2 = render_iss(cfg, "1.1.0", tmp_path, tmp_path, None, has_data=False)

    assert 'AppName=Rig {{A} ""B""' in v1
    assert "localport" not in v1  # default network: local, no firewall rule
    assert "onlyifdoesntexist uninsneveruninstall" in v1 and "onlyifdoesntexist" not in v2
    app_id_line = [line for line in v1.splitlines() if line.startswith("AppId=")]
    assert app_id_line == [line for line in v2.splitlines() if line.startswith("AppId=")]
    # literal braces in the PowerShell uninstall command must be escaped for Inno Setup
    assert "Where-Object {{ $_.Path" in v1


def test_lan_network_adds_firewall_rule_and_local_only_removes_it(tmp_path):
    lan = render_iss(_cfg(network="lan", port=5071), "1.0.0", tmp_path, tmp_path, None, False)
    local = render_iss(_cfg(port=5071), "1.0.0", tmp_path, tmp_path, None, False)

    assert "firewall add rule" in lan and "localport=5071" in lan
    assert "firewall add rule" not in local
    assert "firewall delete rule" in local  # cleans up a rule from an earlier 'lan' install


@pytest.mark.parametrize("alive,error,code,body,expected", [
    (True, None, None, None, ("Starting…", "info")),
    (True, None, 200, {}, ("Ready", "ok")),
    (True, None, 200, {"running": True}, ("Running a test…", "ok")),
    (True, None, 503, {"error": "Tester initialization failed: X"}, ("Not ready: Tester initialization failed: X", "warn")),
    (False, "OSError: port in use", None, None, ("Stopped: OSError: port in use", "error")),
])
def test_desktop_status_text(alive, error, code, body, expected):
    assert describe(alive, error, code, body or {}) == expected
