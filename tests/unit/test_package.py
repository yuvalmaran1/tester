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
    (True, None, 200, {"software": {"state": "modified"}},
     ("Software modified: not the released version - runs are blocked", "warn")),
    (True, None, 200, {"software": {"state": "development"}}, ("Ready (development build)", "ok")),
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
        "programs": [{"name": "Calib", "admin_only": True, "retry": 1, "testsuites": ["Rails"]},
                     {"name": "Prod", "requires": ["st"], "testsuites": ["Rails"]},
                     {"name": "Self", "kind": "self_test", "testsuites": ["Rails"]}],
        "testsuites": [{"name": "Rails", "retry": 2, "testcases": [
            {"name": "3V3", "unit": "V", "tolerance": {"min": 3.2, "max": 3.4}, "abortonfailure": True},
            {"name": "FW", "tolerance": {"expected": "1.2"}, "retry": 3}]}],
    }], "calibrations": [{"id": "st", "name": "Morning check", "kind": "self_test", "dut": "Board X",
                          "program": "Self", "valid_days": 1, "valid_runs": 500, "lead_runs": 50}],
        "maintenance_categories": ["Pogo pins", "Laser service"]}))
    (tmp_path / "chapter.md").write_text("# Fixture & safety\n\n1. Wear **ESD** strap\n\n> careful\n")

    pdf = build_manual(tmp_path, tmp_path / "out" / "manual.pdf", name="Rig", version="2.0",
                       config=ManualConfig(chapters=["chapter.md"]))

    doc = pymupdf.open(pdf)
    text = " ".join(page.get_text() for page in doc).replace("\n", " ")
    chapters = [t for level, t, _ in doc.get_toc() if level == 1]
    assert chapters[0] == "Starting the tester" and chapters[-1] == "Troubleshooting"
    assert chapters.index("Fixture & safety") < chapters.index("Devices and test programs")
    for expected in ("Rig User Manual", "Version 2.0", "3.2 to 3.4", "= 1.2", "stops the run if it fails",
                     "retried up to 3x", "administrators only", "repeated up to 1x on failure", "UI theme",
                     "Reporting a faulty instrument", "needs Morning check", "1 day or 500 production runs",
                     "due soon 50 runs before", "program Prod", "Pogo pins, Laser service"):
        assert expected in text, expected
    assert chapters.index("Calibration, self-tests and station maintenance") < chapters.index("Results and reports")


def test_manual_without_calibrations_says_none_required(tmp_path):
    pymupdf = pytest.importorskip("pymupdf")
    from tester.manual import build_manual
    (tmp_path / "duts.json").write_text(json.dumps({"duts": [{"name": "B", "programs": [], "testsuites": []}]}))
    text = " ".join(p.get_text() for p in pymupdf.open(build_manual(tmp_path, tmp_path / "m.pdf", name="R", version="1")))
    assert "No Calibration Required" in text.replace("\n", " ") and "Fixture maintenance" in text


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


def test_desktop_main_calls_os_exit_when_window_closes(tmp_path, monkeypatch):
    from tester import desktop
    from tester.Tester import Tester

    exited = []
    on_close_called = []

    def fake_run_window(entry, name, url, data_dir, log_path, on_close=None):
        assert on_close is not None
        on_close_called.append(True)
        on_close()

    monkeypatch.setenv("TESTER_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(desktop, "redirect_output", lambda p: None)
    monkeypatch.setattr(desktop, "run_window", fake_run_window)
    monkeypatch.setattr(Tester, "_active_instance", None)
    monkeypatch.setattr(desktop.os, "_exit", lambda code: exited.append(code))

    desktop.main(tmp_path / "entry.py", "App", "TestApp", argv=[])
    assert on_close_called == [True]
    assert exited == [0]
    assert not (tmp_path / "TestApp.pid").exists()


def test_desktop_main_uses_active_tester_shutdown_path(tmp_path, monkeypatch):
    from tester import desktop
    from tester.Tester import Tester

    shutdown_called = []

    class FakeTester:
        def _perform_process_exit(self):
            shutdown_called.append(True)

    monkeypatch.setenv("TESTER_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(desktop, "redirect_output", lambda p: None)
    monkeypatch.setattr(desktop, "run_window", lambda *a, **kw: None)
    monkeypatch.setattr(Tester, "_active_instance", FakeTester())

    desktop.main(tmp_path / "entry.py", "App", "TestApp", argv=[])
    assert shutdown_called == [True]


def test_desktop_read_entry_version(tmp_path):
    from tester import desktop

    entry = tmp_path / "my_tester.py"
    entry.write_text('# comment\n__version__ = "2.4.1"\n', encoding="utf-8")
    assert desktop._read_entry_version(entry) == "2.4.1"
    assert desktop._read_entry_version(tmp_path / "missing.py") == ""


def test_bundle_tools_extracts_matching_executable_from_zip(tmp_path, monkeypatch):
    import zipfile
    from tester import package

    zip_path = tmp_path / "cache" / "tools" / "probe-rs-probe-rs-tools.zip"
    zip_path.parent.mkdir(parents=True)
    with zipfile.ZipFile(zip_path, "w") as z:
        z.writestr("probe-rs-tools/probe-rs.exe", b"MZ-fake-probe-rs")
        z.writestr("probe-rs-tools/README.txt", b"readme")

    monkeypatch.setattr(package, "_download", lambda url, dest: zip_path)
    tool = package.ToolAsset(
        name="probe-rs",
        url="https://example.invalid/probe-rs-tools.zip",
        extract=["**/probe-rs.exe", "probe-rs.exe"],
    )
    out_dir = tmp_path / "tools"
    staged = package.bundle_tools([tool], out_dir, tmp_path / "cache")

    assert [p.name for p in staged] == ["probe-rs.exe"]
    assert (out_dir / "probe-rs.exe").read_bytes() == b"MZ-fake-probe-rs"
    assert not (out_dir / "README.txt").exists()


def test_resolve_icon_uses_default_or_converts_png(tmp_path):
    from PIL import Image
    from tester import package

    # Default falls back to bundled tester Assets/app.ico
    default_ico = package.resolve_icon(_cfg(), tmp_path, tmp_path / "stage")
    assert default_ico is not None
    assert default_ico.is_file()
    assert default_ico.suffix == ".ico"

    # Custom PNG is converted into stage/app.ico
    png_path = tmp_path / "custom.png"
    Image.new("RGBA", (64, 64), (16, 185, 129, 255)).save(png_path)
    converted = package.resolve_icon(_cfg(icon="custom.png"), tmp_path, tmp_path / "stage")
    assert converted == tmp_path / "stage" / "app.ico"
    assert converted.is_file()


def test_app_icon_favicon_route_default_and_custom(make_tester, tmp_path):
    # Default serves the framework SVG icon
    t_default = make_tester()
    client = t_default.interface.app.test_client()
    r1 = client.get("/favicon.ico")
    r2 = client.get("/icon.svg")
    assert r1.status_code == 200 and r1.mimetype == "image/svg+xml"
    assert r2.status_code == 200 and r2.mimetype == "image/svg+xml"

    # Custom app_icon serves the user-provided file on both routes
    custom_icon = tmp_path / "custom.png"
    custom_icon.write_bytes(b"\x89PNG\r\n\x1a\nfake")
    t_custom = make_tester(app_icon=str(custom_icon))
    client2 = t_custom.interface.app.test_client()
    r3 = client2.get("/favicon.ico")
    r4 = client2.get("/icon.svg")
    assert r3.status_code == 200 and r3.data == b"\x89PNG\r\n\x1a\nfake"
    assert r4.status_code == 200 and r4.data == b"\x89PNG\r\n\x1a\nfake"

