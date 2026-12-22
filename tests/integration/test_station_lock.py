"""Integration tests for station configuration/version locking, drift detection, and audit history."""
from __future__ import annotations

import pathlib

import pytest

from tester.Operator import hash_password
from tester.TestReport import TestReport
from tests.conftest import login_client


def test_station_lock_lifecycle_drift_deduplication_and_reports(make_tester, tmp_path):
    pymupdf = pytest.importorskip("pymupdf")
    tester = make_tester(require_login=True)
    client = tester.interface.app.test_client()

    # Create a non-admin operator and log in as operator
    tester.db.add_operator("op1", "Operator One", hash_password("secret"), "operator")
    tester._login_handler({"username": "op1", "password": "secret"})
    login_client(client, "op1", "secret")

    # Fresh station is unlocked; non-admin can read lock status but cannot lock/unlock/view history
    resp = client.get("/api/station/lock")
    assert resp.status_code == 200
    assert resp.get_json()["status"] == "unlocked"
    assert client.post("/api/station/lock", json={"note": "nope"}).status_code == 403
    assert client.post("/api/station/unlock", json={}).status_code == 403
    assert client.get("/api/station/history").status_code == 403

    # Run while unlocked -> allowed, stamped UNLOCKED in run & HTML/PDF reports
    tester.serial_number = "SN-UNLOCKED"
    tester.run()
    tester.wait_for_test_end()
    unlocked_run = tester.db.get_run(tester.test_run.run_id)
    assert unlocked_run.lock_status == "unlocked"
    report = TestReport(unlocked_run)
    html = report._generate_html_string(None)
    assert "UNQUALIFIED / UNLOCKED STATION" in html
    pdf_doc = pymupdf.open(stream=report.generate_pdf(), filetype="pdf")
    pdf_text = " ".join(page.get_text() for page in pdf_doc)
    assert "UNQUALIFIED / UNLOCKED STATION" in pdf_text

    # Log in as admin and lock the station
    tester._login_handler({"username": "admin", "password": "admin"})
    login_client(client)
    resp = client.post("/api/station/lock", json={"note": "Qualified Rev B"})
    assert resp.status_code == 200
    lock_body = resp.get_json()
    assert lock_body["status"] == "locked"
    assert lock_body["locked_by"] == "admin"
    assert lock_body["note"] == "Qualified Rev B"

    # While locked, in-UI station config save is blocked
    save_results = []
    tester.interface.reply_event = lambda evt, payload: save_results.append((evt, payload))
    tester._save_station_config_handler({"values": {}})
    assert save_results[-1][1]["success"] is False
    assert "locked" in save_results[-1][1]["error"].lower()

    # Run while locked -> sealed report
    tester.serial_number = "SN-LOCKED"
    tester.run()
    tester.wait_for_test_end()
    locked_run = tester.db.get_run(tester.test_run.run_id)
    assert locked_run.lock_status == "locked"
    locked_report = TestReport(locked_run)
    locked_html = locked_report._generate_html_string(None)
    assert "STATION SEAL VERIFIED" not in locked_html
    assert "Station lock" in locked_html and "note: Qualified Rev B" in locked_html
    locked_pdf = " ".join(p.get_text() for p in pymupdf.open(stream=locked_report.generate_pdf(), filetype="pdf"))
    assert "Station lock" in locked_pdf and "STATION SEAL VERIFIED" not in locked_pdf

    # Changing application code is NOT a lock deviation: the software is checked against its
    # release (tester.SoftwareIntegrity), which a station lock cannot re-seal
    app_dir = pathlib.Path(tester.config.duts_file).resolve().parent
    (app_dir / "tampered_driver.py").write_text("# modified locally\n", encoding="utf-8")
    assert client.get("/api/station/lock").get_json()["status"] == "locked"

    # Changing station.json outside the UI drifts the lock; repeated evaluations record ONE drift entry
    station_file = pathlib.Path(tester.config.station_config_file)
    station_file.write_text(station_file.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    resp1 = client.get("/api/station/lock")
    resp2 = client.get("/api/station/lock")
    assert resp1.get_json()["status"] == "drifted"
    assert resp1.get_json()["deviations"] == ["station.json modified"]
    assert resp2.get_json()["status"] == "drifted"

    hist = client.get("/api/station/history").get_json()["entries"]
    drift_entries = [e for e in hist if e["event_type"] == "drift_detected"]
    assert len(drift_entries) == 1
    assert drift_entries[0]["details"]["changed_configs"] == ["station.json"]

    # A second distinct change logs a second drift_detected entry
    station_file.write_text(station_file.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    client.get("/api/station/lock")
    hist2 = client.get("/api/station/history").get_json()["entries"]
    assert len([e for e in hist2 if e["event_type"] == "drift_detected"]) == 2

    # Run while drifted -> allowed, stamped CONFIGURATION DEVIATION in HTML and PDF reports
    tester.serial_number = "SN-DRIFTED"
    tester.run()
    tester.wait_for_test_end()
    drifted_run = tester.db.get_run(tester.test_run.run_id)
    assert drifted_run.lock_status == "drifted"
    drift_report = TestReport(drifted_run)
    drift_html = drift_report._generate_html_string(None)
    assert "CONFIGURATION DEVIATION — DO NOT ACCEPT DUT" in drift_html
    assert "station.json modified" in drift_html
    drift_pdf = pymupdf.open(stream=drift_report.generate_pdf(), filetype="pdf")
    drift_pdf_text = " ".join(page.get_text() for page in drift_pdf)
    assert "CONFIGURATION DEVIATION" in drift_pdf_text

    # Admin unlocks -> recorded in history, status returns to unlocked
    unlock_resp = client.post("/api/station/unlock", json={"note": "Maintenance"})
    assert unlock_resp.status_code == 200
    assert unlock_resp.get_json()["status"] == "unlocked"
    hist3 = client.get("/api/station/history").get_json()["entries"]
    assert hist3[0]["event_type"] == "unlocked"
    assert "Maintenance" in hist3[0]["summary"]


def test_shutdown_endpoint_auth_and_running_guard(make_tester, monkeypatch):
    tester = make_tester(require_login=True)
    client = tester.interface.app.test_client()

    # Unauthenticated -> 403
    assert client.post("/api/app/shutdown", json={}).status_code == 403

    tester._login_handler({"username": "admin", "password": "admin"})
    login_client(client)

    # Running without force -> 409
    tester.running = True
    try:
        assert client.post("/api/app/shutdown", json={}).status_code == 409
    finally:
        tester.running = False

    # Stub timer so test doesn't exit pytest process
    scheduled = []
    monkeypatch.setattr(tester, "_perform_process_exit", lambda: scheduled.append(True))

    class _FakeTimer:
        def __init__(self, delay, fn):
            self.delay = delay
            self.fn = fn
            self.daemon = False

        def start(self):
            # Only the shutdown timer fires at once. The patch is global, and a periodic timer of
            # another tester that fired at once would schedule itself again for ever.
            if self.fn is tester._perform_process_exit:
                self.fn()

        def cancel(self):
            pass

    monkeypatch.setattr("threading.Timer", _FakeTimer)
    resp = client.post("/api/app/shutdown", json={})
    assert resp.status_code == 200
    assert resp.get_json()["success"] is True
    assert scheduled == [True]
