"""Unit tests for program/run kinds (production, calibration, self_test, verification)."""
import copy
import json

import pytest

from tester.DutConfig import get_duts_schema, validate_dut_config
from tester.TestProgram import (DEFAULT_RUN_KIND, RUN_KINDS, TestProgram, parse_run_kind,
                                run_kind_label)
from tester.TestRun import TestRun
from tests.conftest import DUTS_STANDARD


def _program(**extra):
    return TestProgram.from_dict({"name": "P", "testsuites": [], **extra}, [])


def test_parse_run_kind_defaults_to_production():
    assert parse_run_kind(None) == DEFAULT_RUN_KIND == "production"
    assert parse_run_kind("") == "production"


@pytest.mark.parametrize("kind", RUN_KINDS)
def test_parse_run_kind_accepts_every_kind(kind):
    assert parse_run_kind(kind) == kind
    assert parse_run_kind(kind.upper()) == kind


def test_parse_run_kind_rejects_unknown():
    with pytest.raises(ValueError, match="invalid program kind"):
        parse_run_kind("maintenance")


def test_program_kind_default_and_parsed():
    assert _program().kind == "production"
    assert not _program().is_maintenance
    cal = _program(kind="calibration")
    assert cal.kind == "calibration" and cal.is_maintenance


def test_program_with_invalid_kind_fails_to_load():
    with pytest.raises(ValueError):
        _program(kind="bogus")


def test_serial_input_defaults_by_kind():
    assert _program().needs_serial_input is True
    for kind in ("calibration", "self_test", "verification"):
        assert _program(kind=kind).needs_serial_input is False


def test_require_serial_number_overrides_kind_default():
    assert _program(kind="verification", require_serial_number=True).needs_serial_input is True
    assert _program(require_serial_number=False).needs_serial_input is False


def test_sn_generator_always_hides_serial_input():
    p = _program(kind="calibration", require_serial_number=True)
    p.sn_generator = object()
    assert p.needs_serial_input is False


def test_run_kind_label():
    assert run_kind_label("self_test") == "Self-test"
    assert run_kind_label("") == "Production"
    assert run_kind_label(None) == "Production"


def test_test_run_kind_defaults_and_from_program():
    assert TestRun({}, {}, {"name": "x"}).run_kind == "production"
    assert TestRun({}, {}, {"name": "x", "kind": "calibration"}).run_kind == "calibration"


def _run_dict(**extra):
    d = {
        "tester": "T", "tester_ver": "1", "dut": "D", "dut_desc": "", "dut_product_id": "",
        "dut_image": "", "program": "P", "program_desc": "",
        "start_date": "2026-01-01 10:00:00.000000", "end_date": "2026-01-01 10:01:00.000000",
        "result": "PASS", "log": [], "attachment": None,
    }
    d.update(extra)
    return d


def test_test_run_from_dict_reads_run_kind_and_defaults_legacy_rows():
    assert TestRun.from_dict(_run_dict(run_kind="self_test"), []).run_kind == "self_test"
    assert TestRun.from_dict(_run_dict(run_kind=None), []).run_kind == "production"
    assert TestRun.from_dict(_run_dict(), []).run_kind == "production"


def test_schema_declares_kind_and_require_serial_number():
    schema = get_duts_schema()
    text = json.dumps(schema)
    assert '"calibration"' in text and '"self_test"' in text and '"verification"' in text
    assert "require_serial_number" in text


def test_dut_config_validation_of_kind():
    good = copy.deepcopy(DUTS_STANDARD)
    good["duts"][0]["programs"][0]["kind"] = "calibration"
    assert not [e for e in validate_dut_config(good) if "kind" in e["message"]]

    bad = copy.deepcopy(DUTS_STANDARD)
    bad["duts"][0]["programs"][0]["kind"] = "maintenance"
    assert any("invalid kind" in e["message"] for e in validate_dut_config(bad))

    bad_sn = copy.deepcopy(DUTS_STANDARD)
    bad_sn["duts"][0]["programs"][0]["require_serial_number"] = "yes"
    assert any("require_serial_number" in e["message"] for e in validate_dut_config(bad_sn))
