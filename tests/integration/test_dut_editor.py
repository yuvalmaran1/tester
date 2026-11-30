"""DUT editor backend: loading, class discovery, validation and saving of duts.json."""
import copy
import json
from pathlib import Path

import pytest

from conftest import DUTS_STANDARD, MinimalTester


def _capture(t):
    t.events = []
    capture = lambda name, data=None, *a, **kw: t.events.append((name, data))
    t.interface.emit_event = capture
    t.interface.reply_event = capture
    return t


def _last(t, name):
    return next(d for n, d in reversed(t.events) if n == name)


def _save(t, config, config_hash=None):
    t._save_dut_config_handler({'config': config, 'config_hash': config_hash})
    return _last(t, 'save_dut_config_result')


@pytest.fixture
def tester(make_tester):
    return _capture(make_tester(DUTS_STANDARD))


def test_get_dut_config_returns_file_content_and_hash(tester):
    tester._get_dut_config_handler()
    payload = _last(tester, 'dut_config')
    assert payload['editable'] is True
    assert payload['config'] == DUTS_STANDARD
    assert payload['config_hash'] == tester.config_hash


def test_catalog_lists_referenced_and_unreferenced_classes_without_importing(tester):
    # Importing this file would raise; it must be found by static analysis only
    (tester.duts_path / 'extra_tests.py').write_text(
        "from tester.TestResults.NumericTestResult import NumericTestCase\n"
        "raise RuntimeError('must not be imported')\n"
        "class BaseRail(NumericTestCase):\n    pass\n"
        "class RailTest(BaseRail):\n    def _execute(self, config, assets, run_data):\n        return 1.0\n"
    )
    tester._get_test_catalog_handler()
    catalog = _last(tester, 'test_catalog')
    assert catalog['fixtures.fast_tests']['FastPassTest'] == 'passfail'
    assert catalog['fixtures.fast_tests']['AttrReadTest'] == 'string'
    assert catalog['extra_tests'] == {'RailTest': 'numeric'}


def test_save_writes_backup_and_reloads_duts(tester):
    config = copy.deepcopy(DUTS_STANDARD)
    config['duts'][0]['programs'].append({'name': 'Second', 'testsuites': ['Suite1'], '_comment': 'note'})
    tester._get_dut_config_handler()
    res = _save(tester, config, _last(tester, 'dut_config')['config_hash'])

    assert res['success'] is True, res
    assert json.loads(Path(tester.config.duts_file).read_text()) == config
    assert len(res['backups']) == 1
    assert json.loads(Path(res['backups'][0]).read_text()) == DUTS_STANDARD
    assert [p.name for p in tester.active_dut.programs] == ['Test Program', 'Second']
    assert res['config_hash'] == tester.config_hash


def test_save_rejects_invalid_config_with_item_path(tester):
    config = copy.deepcopy(DUTS_STANDARD)
    config['duts'][0]['testsuites'][0]['testcases'][1]['test'] = 'NoSuchTest'
    config['duts'][0]['programs'][0]['testsuites'] = ['Suite1', 'Missing']
    before = Path(tester.config.duts_file).read_text()

    res = _save(tester, config)

    assert res['success'] is False
    paths = [e['path'] for e in res['errors']]
    assert ['duts', 0, 'testsuites', 0, 'testcases', 1] in paths
    assert ['duts', 0, 'programs', 0, 'testsuites', 1] in paths
    assert Path(tester.config.duts_file).read_text() == before


def test_save_refuses_when_file_changed_on_disk(tester):
    tester._get_dut_config_handler()
    loaded_hash = _last(tester, 'dut_config')['config_hash']
    Path(tester.config.duts_file).write_text(json.dumps(DUTS_STANDARD, indent=2))

    res = _save(tester, DUTS_STANDARD, loaded_hash)

    assert res['success'] is False and res['conflict'] is True


def test_save_refused_while_running_or_for_non_admin(make_tester):
    t = _capture(make_tester(DUTS_STANDARD))
    t.running = True
    assert _save(t, DUTS_STANDARD)['success'] is False
    t.running = False

    t2 = _capture(make_tester(DUTS_STANDARD, require_login=True))
    assert _save(t2, DUTS_STANDARD)['error'] == 'Admin access required'
    t2._get_dut_config_handler()
    assert not any(n == 'dut_config' for n, _ in t2.events)


def test_external_suite_file_is_inlined_and_written_back(make_tester, tmp_path):
    suite_file = tmp_path / 'suite1.json'
    suite_file.write_text(json.dumps(DUTS_STANDARD['duts'][0]['testsuites'][0]))
    duts = copy.deepcopy(DUTS_STANDARD)
    duts['duts'][0]['testsuites'] = [{'path': str(suite_file)}]
    t = _capture(make_tester(duts))

    t._get_dut_config_handler()
    config = _last(t, 'dut_config')['config']
    suite = config['duts'][0]['testsuites'][0]
    assert suite['_file'] == str(suite_file) and suite['name'] == 'Suite1'

    suite['testcases'].pop()
    assert _save(t, config)['success'] is True
    assert json.loads(Path(t.config.duts_file).read_text())['duts'][0]['testsuites'] == [{'path': str(suite_file)}]
    assert [tc['name'] for tc in json.loads(suite_file.read_text())['testcases']] == ['Pass Test']
    assert len(t.active_program.testsuites[0].testcases) == 1


def test_code_defined_duts_are_read_only(make_tester):
    class CodeTester(MinimalTester):
        def populate_duts(self, d):
            return super().populate_duts(DUTS_STANDARD)

    t = _capture(make_tester(DUTS_STANDARD))
    t.__class__ = CodeTester
    t._get_dut_config_handler()
    assert _last(t, 'dut_config')['editable'] is False
    assert _save(t, DUTS_STANDARD)['success'] is False
