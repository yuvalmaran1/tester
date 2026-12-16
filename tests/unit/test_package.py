"""Installer builder (tester.package), user manual and desktop launcher helpers."""
import json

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


# ?? User manual ???????????????????????????????????????????????????????????????

def test_manual_contains_operator_chapters_custom_chapter_and_tester_data(tmp_path):
    pymupdf = pytest.importorskip("pymupdf")
    from tester.manual import ManualConfig, build_manual
    (tmp_path / "duts.json").write_text(json.dumps({"duts": [{
        "name": "Board X", "description": "desc", "product_id": "PX-1",
        "programs": [{"name": "Calib", "admin_only": True, "retry": 1, "testsuites": ["Rails"]}],
        "testsuites": [{"name": "Rails", "retry": 2, "testcases": [
            {"name": "3V3", "unit": "V", "tolerance": {"min": 3.2, "max": 3.4}, "abortonfailure": True},
            {"name": "FW", "tolerance": {"expected": "1.2"}, "retry": 3}]}],
    }]}))
    (tmp_path / "chapter.md").write_text("# Fixture & safety\n\n1. Wear **ESD** strap\n\n> careful\n")

    pdf = build_manual(tmp_path, tmp_path / "out" / "manual.pdf", name="Rig", version="2.0",
                       config=ManualConfig(chapters=["chapter.md"]))

    doc = pymupdf.open(pdf)
    text = " ".join(page.get_text() for page in doc).replace("\n", " ")
    chapters = [t for level, t, _ in doc.get_toc() if level == 1]
    assert chapters[0] == "Starting the tester" and chapters[-1] == "Troubleshooting"
    assert chapters.index("Fixture & safety") < chapters.index("Devices and test programs")
    for expected in ("Rig User Manual", "Version 2.0", "3.2 to 3.4", "= 1.2", "stops the run if it fails",
                     "retried up to 3x", "administrators only", "repeated up to 1x on failure", "UI theme"):
        assert expected in text, expected


def test_manual_route_and_state(make_tester, tmp_path, monkeypatch):
    t = make_tester()
    assert t.state["tester"]["has_manual"] is False
    assert t.interface.app.test_client().get("/manual").status_code == 404

    (tmp_path / "user-manual.pdf").write_bytes(b"%PDF-1.4 test")
    monkeypatch.setenv("TESTER_APP_DIR", str(tmp_path))
    t._update_tester(emit=False)

    response = t.interface.app.test_client().get("/manual")
    assert t.state["tester"]["has_manual"] is True
    assert response.status_code == 200 and response.mimetype == "application/pdf"


def test_installer_shortcut_for_manual(tmp_path):
    from tester.manual import ManualConfig
    with_manual = render_iss(_cfg(manual=ManualConfig()), "1.0", tmp_path, tmp_path, None, False)
    without = render_iss(_cfg(), "1.0", tmp_path, tmp_path, None, False)

    assert "User Manual\"; Filename: \"{app}\\app\\user-manual.pdf\"" in with_manual
    assert "User Manual" not in without


def test_desktop_lock_recovers_from_unresponsive_zombie_pid(tmp_path, monkeypatch):
    from tester import desktop

    lock_path = tmp_path / "app.lock"
    pid_path = tmp_path / "app.pid"
    pid_path.write_text("99999\n", encoding="ascii")

    # Simulate first lock attempt failing (held by zombie), then succeeding after taskkill
    attempts = {"n": 0}
    killed = []

    class FakeLock:
        def __init__(self, path):
            attempts["n"] += 1
            if attempts["n"] == 1:
                raise OSError("locked")
            self.path = path

        def close(self):
            pass

    monkeypatch.setattr(desktop, "InstanceLock", FakeLock)
    monkeypatch.setattr(desktop, "probe", lambda url, timeout=2.0: (None, None))
    monkeypatch.setattr(desktop, "_terminate_pid_tree", lambda pid: killed.append(pid) or True)

    lock = desktop._acquire_lock_or_recover(lock_path, pid_path, "http://127.0.0.1:5050/")
    assert lock is not None
    assert killed == [99999]
    assert int(pid_path.read_text(encoding="ascii").strip()) > 0


def test_desktop_main_always_calls_os_exit_on_window_exception(tmp_path, monkeypatch):
    from tester import desktop

    exited = []
    monkeypatch.setenv("TESTER_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(desktop, "redirect_output", lambda p: None)
    monkeypatch.setattr(desktop, "run_window", lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("boom")))
    monkeypatch.setattr(desktop.os, "_exit", lambda code: exited.append(code))

    desktop.main(tmp_path / "entry.py", "App", "TestApp", argv=[])
    assert exited == [1]
    assert not (tmp_path / "TestApp.pid").exists()
