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


def test_categories_come_from_duts_json_not_station_config(make_tester):
    t = make_tester(_duts(maintenance_categories=["Laser service", "Lens cleaning"]))
    assert t.maintenance_categories() == ["Laser service", "Lens cleaning"]
    assert t.add_maintenance_entry({"category": "Laser service", "text": "Lens cleaned"})[1] == ""
    assert t.add_maintenance_entry({"category": "Cleaning", "text": "x"})[1]
    assert not hasattr(t.station_config, "maintenance_categories")

    assert make_tester(_duts()).maintenance_categories()[0] == "Fixture maintenance"   # built-in defaults


def test_invalid_categories_are_reported_by_the_dut_editor_validation():
    from tester.DutConfig import validate_dut_config
    errs = validate_dut_config(_duts(maintenance_categories=["Cleaning", "cleaning"]))
    assert {"path": ["maintenance_categories"],
            "message": "maintenance_categories: duplicate category 'cleaning'"} in errs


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
    pymupdf = pytest.importorskip("pymupdf")
    assert "No Calibration Required" in " ".join(p.get_text() for p in pymupdf.open(stream=pdf, filetype="pdf"))


def test_pdf_calibration_table_has_operator_and_lock_row(tester):
    pymupdf = pytest.importorskip("pymupdf")
    _run(tester, "Self-test", serial="")
    tester.station_lock_state = {"status": "locked", "locked_by": "qa-lead", "locked_at": "2026-12-20T09:49:26",
                                 "manifest_hash": "25b61bc1fc24a948"}
    pdf, _ = tester._maintenance_report_handler({})
    text = " ".join(p.get_text() for p in pymupdf.open(stream=pdf, filetype="pdf"))
    assert "STATION SEAL VERIFIED" not in text
    assert "Station lock" in text and "qa-lead" in text and "2026-12-20 09:49" in text
    assert "OPERATOR" in text and "Administrator" in text       # operator of the passing self-test run
    assert "1/2" in text                                          # CALIBRATIONS OK counts the valid self-test


def test_report_fills_operator_for_runs_recorded_before_it_was_stored(tester):
    _run(tester, "Self-test", serial="")
    cal = _run(tester, "DMM Cal", serial="")
    prod = _run(tester, "Production")
    run = tester.db.get_run(prod.run_id)
    for it in run.calibrations["items"]:
        it.pop("last_pass_operator", None)                        # as stored by older versions
    tester.fill_calibration_operators(run)
    item = next(i for i in run.calibrations["items"] if i["id"] == "dmm")
    assert item["last_pass_run_id"] == cal.run_id and item["last_pass_operator"] == "Administrator"


def test_station_lock_events_bound_to_maintenance_table_and_survive_clear_runs(tester):
    client = tester.interface.app.test_client()
    _run(tester, "Self-test", serial="")
    assert client.post("/api/station/lock", json={"note": "Qualified"}).status_code == 200
    assert client.post("/api/station/unlock", json={"note": "Service"}).status_code == 200
    tester.add_maintenance_entry({"category": "Cleaning", "text": "Cleaned contacts"})

    # All operations are stored in the dedicated maintenance_operations table
    ops = tester.db.list_maintenance_operations(station_id=tester.station_id, limit=100)
    event_types = {op["event_type"] for op in ops}
    assert {"maintenance_run", "locked", "unlocked", "maintenance_entry"}.issubset(event_types)

    # Unified maintenance_log exposes station lock/unlock alongside maintenance entries & runs
    log = tester.maintenance_log()
    log_types = {e["type"] for e in log}
    assert {"maintenance_run", "manual", "station_locked", "station_unlocked"}.issubset(log_types)

    # Clearing test runs/results does NOT delete maintenance_operations
    tester.db.clear_runs()
    log_after_clear = tester.maintenance_log()
    log_types_after = {e["type"] for e in log_after_clear}
    assert {"maintenance_run", "manual", "station_locked", "station_unlocked"}.issubset(log_types_after)


def test_config_history_table_is_dropped(tmp_path):
    import sqlite3
    from tester.TestDB import TestDB

    db_path = tmp_path / "fresh.db"
    con = sqlite3.connect(str(db_path))
    con.execute(
        "CREATE TABLE config_history ("
        "id integer primary key autoincrement, timestamp text not null, station_id text, "
        "operator text, event_type text not null, summary text, details text)"
    )
    con.commit()
    con.close()

    TestDB(str(db_path))

    con = sqlite3.connect(str(db_path))
    tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    con.close()
    assert "maintenance_operations" in tables
    assert "config_history" not in tables
