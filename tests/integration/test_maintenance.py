"""Maintenance log: maintenance runs, calibration events, manual entries, REST and PDF report."""
import json

import pytest

from tests.integration.test_calibration import _duts, _run


@pytest.fixture
def tester(make_tester):
    return make_tester(_duts())


def test_log_merges_runs_events_and_manual_entries(tester):
    _run(tester, "Self-test", serial="")
    cal = _run(tester, "DMM Cal", serial="")
    _run(tester, "Production")                     # production runs are not maintenance
    rec, err = tester.add_maintenance_entry({"category": "Component service or replacement",
                                             "text": "Replaced relay K3 on fixture", "asset": "FX-12"})
    assert err == "" and rec["event_type"] == "maintenance_entry"

    log = tester.maintenance_log()
    types = [e["type"] for e in log]
    assert types.count("maintenance_run") == 2
    assert "manual" in types and "calibration_state" in types
    run_entry = next(e for e in log if e["type"] == "maintenance_run" and e["run_id"] == cal.run_id)
    assert run_entry["kind"] == "calibration" and run_entry["result"] == "PASS"
    manual = next(e for e in log if e["type"] == "manual")
    assert manual["asset"] == "FX-12" and manual["operator"] == "Administrator"
    assert [e["time"] for e in log] == sorted((e["time"] for e in log), reverse=True)

    only_manual = tester.maintenance_log(types=["manual"])
    assert [e["type"] for e in only_manual] == ["manual"]
    assert tester.maintenance_log(category="Cleaning") == []
    assert tester.maintenance_log(start="2000-01-01", end="2000-01-02") == []


def test_manual_entry_validation_and_corrections(tester):
    assert tester.add_maintenance_entry({"category": "Nope", "text": "x"})[1].startswith("Unknown category")
    assert tester.add_maintenance_entry({"category": "Cleaning", "text": "  "})[1] == "Describe what was done"
    first, _ = tester.add_maintenance_entry({"category": "Cleaning", "text": "Cleaned pogo bed"})
    fix, err = tester.add_maintenance_entry({"category": "Cleaning", "text": "Also cleaned the clamp",
                                             "corrects": first["id"]})
    assert err == ""
    entries = {e["entry_id"]: e for e in tester.maintenance_log(types=["manual"])}
    assert entries[fix["id"]]["corrects"] == first["id"]
    assert entries[first["id"]]["text"] == "Cleaned pogo bed"    # never edited


def test_custom_categories_from_station_config(tester):
    tester.station_config.maintenance_categories = ["Laser service"]
    assert tester.maintenance_categories() == ["Laser service"]
    assert tester.add_maintenance_entry({"category": "Laser service", "text": "Lens cleaned"})[1] == ""
    assert tester.add_maintenance_entry({"category": "Cleaning", "text": "x"})[1]


def test_rest_api_and_pdf(tester):
    client = tester.interface.app.test_client()
    _run(tester, "DMM Cal", serial="")
    resp = client.post("/api/maintenance/entries", json={"category": "Cleaning", "text": "Cleaned fixture"})
    assert resp.status_code == 201
    assert client.post("/api/maintenance/entries", json={"category": "x", "text": "y"}).status_code == 400

    data = json.loads(client.get("/api/maintenance/log").data)
    assert "Cleaning" in data["categories"] and data["entries"]
    assert {c["id"] for c in data["calibration"]["calibrations"]} == {"dmm", "selftest"}
    data = json.loads(client.get("/api/maintenance/log?types=manual").data)
    assert {e["type"] for e in data["entries"]} == {"manual"}

    pdf = client.get("/api/maintenance/report.pdf?download=1")
    assert pdf.status_code == 200 and pdf.data.startswith(b"%PDF")
    assert "attachment" in pdf.headers["Content-Disposition"]
    assert client.get("/maintenance").status_code == 200


def test_rest_requires_login(make_tester):
    t = make_tester(_duts(), require_login=True)
    t._logout_handler()
    client = t.interface.app.test_client()
    assert client.get("/api/maintenance/log").status_code == 401
    assert client.post("/api/maintenance/entries", json={"category": "Cleaning", "text": "x"}).status_code == 401
    assert client.get("/api/maintenance/report.pdf").status_code == 401


def test_pdf_without_calibrations(headless_tester):
    pdf, name = headless_tester._maintenance_report_handler({})
    assert pdf.startswith(b"%PDF") and name.endswith(".pdf")
