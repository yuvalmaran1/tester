"""Station faults: report / resolve, out of service, calibration-scoped blocking and re-test."""
import json

import pytest

from tester.Calibration import CalibrationRequiredError
from tester.Maintenance import StationFaultError
from tests.integration.test_calibration import _duts, _run


@pytest.fixture
def tester(make_tester):
    t = make_tester(_duts())
    _run(t, "Self-test", serial="")
    _run(t, "DMM Cal", serial="")
    return t


def test_station_fault_blocks_every_run_until_resolved(tester):
    fault, err = tester.report_fault({"asset": "DMM SN-1234", "description": "No readings"})
    assert err == "" and fault["open"] and fault["scope"] == "station"
    assert [f["id"] for f in tester.state["tester"]["faults"]] == [fault["id"]]

    for program in ("Production", "Self-test"):               # maintenance programs too
        tester.select_program(program)
        tester.serial_number = "SN-1"
        with pytest.raises(StationFaultError, match="out of service.*DMM SN-1234"):
            tester.run()

    resolved, err, status = tester.resolve_fault(fault["id"], {"resolution": "DMM replaced with SN-5678"})
    assert (err, status) == ("", 200) and not resolved["open"] and resolved["resolution"].startswith("DMM replaced")
    assert tester.state["tester"]["faults"] == []
    assert _run(tester, "Production").result.name == "PASS"

    log = tester.maintenance_log()
    reported = next(e for e in log if e["type"] == "fault_reported")
    closed = next(e for e in log if e["type"] == "fault_resolved")
    assert reported["fault_id"] == fault["id"] and reported["asset"] == "DMM SN-1234"
    assert closed["fault_id"] == fault["id"] and "SN-5678" in closed["text"]


def test_calibration_fault_blocks_dependents_and_needs_a_new_pass_after_resolve(tester):
    fault, err = tester.report_fault({"asset": "DMM", "description": "Drifting", "scope": "calibration",
                                      "calibration": "dmm"})
    assert err == ""
    assert tester.calibration_status["dmm"].state == "failed"
    assert "Fault #" in tester.calibration_status["dmm"].reason

    tester.select_program("Production")
    tester.serial_number = "SN-1"
    with pytest.raises(CalibrationRequiredError):
        tester.run()
    tester._test_execute_state_handler({"test_id": "Main_Uses DMM", "execute": False,
                                        "type": "testcase", "suite": "Main"})
    assert _run(tester, "Production").result.name == "PASS"     # tests not needing the DMM still run

    tester.resolve_fault(fault["id"], {"resolution": "Recalibrated by the lab"})
    assert tester.calibration_status["dmm"].state == "failed"   # must pass again after the repair
    assert "must pass again" in tester.calibration_status["dmm"].reason
    _run(tester, "DMM Cal", serial="")
    assert tester.calibration_status["dmm"].state == "ok"


def test_station_fault_linked_to_calibration_requires_retest(tester):
    fault, _ = tester.report_fault({"asset": "Fixture", "description": "Broken pogo pin", "calibration": "selftest"})
    tester.resolve_fault(fault["id"], {"resolution": "Pin replaced"})
    assert tester.calibration_status["selftest"].state == "failed"
    _run(tester, "Self-test", serial="")
    assert tester.calibration_status["selftest"].state == "ok"


def test_validation_and_resolve_errors(tester):
    assert tester.report_fault({"description": "x"})[1] == "Name the faulty instrument or asset"
    assert tester.report_fault({"asset": "DMM"})[1] == "Describe the fault"
    assert tester.report_fault({"asset": "DMM", "description": "x", "scope": "calibration"})[1].startswith("Pick")
    assert tester.report_fault({"asset": "DMM", "description": "x", "calibration": "nope"})[1] == "Unknown calibration 'nope'"
    fault, _ = tester.report_fault({"asset": "DMM", "description": "x"})
    assert tester.resolve_fault(fault["id"], {"resolution": " "})[2] == 400
    assert tester.resolve_fault(9999, {"resolution": "y"})[2] == 404
    tester.resolve_fault(fault["id"], {"resolution": "y"})
    assert tester.resolve_fault(fault["id"], {"resolution": "y"})[2] == 409


def test_rest_api_pdf_and_faults_survive_restart(make_tester, tester):
    client = tester.interface.app.test_client()
    resp = client.post("/api/maintenance/faults", json={"asset": "PSU", "description": "Output dead"})
    assert resp.status_code == 201
    fid = resp.get_json()["id"]
    assert client.post("/api/maintenance/faults", json={"asset": "PSU"}).status_code == 400
    data = json.loads(client.get("/api/maintenance/log").data)
    assert [f["id"] for f in data["faults"]] == [fid]
    assert any(t["id"] == "fault_reported" for t in data["types"])

    req = client.post("/req/", json={"cmd": "run", "dut": "Board", "program": "Production", "serial_number": "SN-1"})
    assert req.status_code == 503 and b"out of service" in req.data

    pymupdf = pytest.importorskip("pymupdf")
    pdf, _ = tester._maintenance_report_handler({})
    text = " ".join(p.get_text() for p in pymupdf.open(stream=pdf, filetype="pdf"))
    assert f"STATION OUT OF SERVICE - OPEN FAULT #{fid}" in text and "Output dead" in text

    tester._station_faults = None                                 # as after a restart: re-read from the DB
    assert [f["id"] for f in tester.open_faults()] == [fid]
    resp = client.post(f"/api/maintenance/faults/{fid}/resolve", json={"resolution": "Fuse replaced"})
    assert resp.status_code == 200 and resp.get_json()["open"] is False


def test_refresh_picks_up_faults_written_by_another_process(tester):
    assert tester.open_faults() == []
    tester.db.append_maintenance_operation(
        tester.station_id, "other", "fault_reported", "Fault: DMM", {"asset": "DMM", "description": "x",
                                                                     "scope": "calibration", "calibration": "dmm"},
        asset="DMM")
    tester.refresh_calibrations()
    assert tester.calibration_status["dmm"].state == "failed"
    assert [f["asset"] for f in tester.open_faults()] == ["DMM"]


def test_rest_requires_login(make_tester):
    t = make_tester(_duts(), require_login=True)
    t._logout_handler()
    client = t.interface.app.test_client()
    assert client.post("/api/maintenance/faults", json={"asset": "a", "description": "b"}).status_code == 401
    assert client.post("/api/maintenance/faults/1/resolve", json={"resolution": "x"}).status_code == 401
