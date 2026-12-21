"""Software integrity: installed software vs its release manifest; station lock covers station.json only."""
import pytest

from tester import SoftwareIntegrity as SI
from tester.Calibration import CalibrationRequiredError
from tester.StationLock import compute_manifest, evaluate_lock


@pytest.fixture
def release(tmp_path):
    app, fw = tmp_path / "app", tmp_path / "fw"
    (app / "tests").mkdir(parents=True)
    (fw / "sub").mkdir(parents=True)
    (app / "duts.json").write_text('{"duts": []}')
    (app / "tests" / "power.py").write_text("LIMIT = 3.3\n")
    (app / "tests" / "__pycache__").mkdir()
    (app / "tests" / "__pycache__" / "power.cpython-314.pyc").write_bytes(b"x")
    (fw / "sub" / "core.py").write_text("X = 1\n")
    SI.write_manifest(app, version="1.8.1", app_id="Rig", fw_dir=fw)
    return app, fw


def test_check_verified_modified_and_development(release, tmp_path):
    app, fw = release
    ok = SI.check(app, fw)
    assert ok["state"] == "verified" and ok["version"] == "1.8.1" and len(ok["release_hash"]) == 16

    (app / "tests" / "__pycache__" / "other.pyc").write_bytes(b"y")       # byte-code caches are ignored
    assert SI.check(app, fw)["state"] == "verified"

    (app / "tests" / "power.py").write_text("LIMIT = 9.9\n")
    (app / "tests" / "extra.py").write_text("")
    (fw / "sub" / "core.py").unlink()
    bad = SI.check(app, fw)
    assert bad["state"] == "modified" and bad["release_hash"] == ok["release_hash"]
    assert bad["changed_files"] == {"modified": ["tests/power.py"], "added": ["tests/extra.py"],
                                    "removed": ["framework/sub/core.py"]}
    assert "3 file(s) changed" in bad["reason"]

    assert SI.check(tmp_path / "no-release", fw)["state"] == "development"


def test_editing_the_manifest_is_detected(release):
    import json
    app, fw = release
    text = (app / SI.MANIFEST_FILE).read_text()
    (app / SI.MANIFEST_FILE).write_text(text.replace('1.8.1', '1.8.2'))      # claim a different release
    assert SI.check(app, fw)["state"] == "modified"

    m = json.loads(text)
    m["app"]["tests/power.py"] = "0" * 64                       # pretend an edited file was released
    (app / SI.MANIFEST_FILE).write_text(json.dumps(m))
    assert SI.check(app, fw)["state"] == "modified"             # release hash no longer matches its file list


def test_old_locks_with_software_hashes_do_not_drift(tmp_path):
    station = tmp_path / "station.json"
    station.write_text("{}")
    old_sealed = {"duts_hash": "a", "station_hash": compute_manifest(station_file=station)["station_hash"],
                  "tester_version": "1.0", "files": {"x.py": "b"}}
    status = evaluate_lock({"locked": True, "manifest": old_sealed}, compute_manifest(station_file=station))
    assert status["status"] == "locked"


def test_modified_software_blocks_runs_even_when_locked(make_tester, tmp_path, monkeypatch):
    app = tmp_path / "installed"
    app.mkdir()
    (app / "tests.py").write_text("ok\n")
    SI.write_manifest(app, version="2.0.0")
    monkeypatch.setenv("TESTER_APP_DIR", str(app))
    t = make_tester()
    t.refresh_calibrations()
    assert t.state["tester"]["software"]["state"] == "verified"
    t.serial_number = "SN-1"
    t.run()
    t.wait_for_test_end()
    assert t.db.get_run(t.test_run.run_id).software["state"] == "verified"

    (app / "tests.py").write_text("changed limits\n")
    t._lock_station_handler({"note": "trying to re-seal"})
    with pytest.raises(CalibrationRequiredError, match="differs from release 2.0.0"):
        t.run()
    log = t.maintenance_log()
    assert any(e["type"] == "software_modified" and "tests.py" in " ".join(e.get("changed_files") or [])
               for e in log)

    t._calibration_override_handler({"reason": "Engineering trial"})
    t.serial_number = "SN-2"
    t.run()
    t.wait_for_test_end()
    run = t.db.get_run(t.test_run.run_id)
    assert run.calibrations["invalid"] and run.result.name != "PASS" and run.software["state"] == "modified"
    from tester.TestReport import TestReport
    rows = {r["item"]: r for r in TestReport(run)._qualification_rows()}
    assert rows["Software release 2.0.0"]["result"] == "MODIFIED"
    assert "file modified: tests.py" in rows["Software release 2.0.0"]["detail"]

    (app / "tests.py").write_text("ok\n")                       # released file restored
    t.refresh_calibrations()
    assert t.software_status["state"] == "verified"
    assert any(e["type"] == "software_verified" for e in t.maintenance_log())
