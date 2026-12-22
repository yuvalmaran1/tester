"""tester.Analysis: the maths, and whether findings match what is really in the data."""
import numpy as np
import pytest
from fixtures.production_data import seed
from werkzeug.datastructures import MultiDict

from tester import Analysis
from tester.Analysis import AnalysisQuery
from tester.database.sqlite_db import SQLiteDatabase


def analyse(tmp_path, query=None, **kwargs):
    db = SQLiteDatabase(str(tmp_path / f"a{len(list(tmp_path.iterdir()))}.db"))
    seed(db, **kwargs)
    q = query or AnalysisQuery(dut='Widget')
    runs, results, since = db.load_analysis(q)
    return Analysis.analyse(runs, results, q, since)


def titles(analysis, *severities):
    return {f['title'] for f in analysis['findings'] if not severities or f['severity'] in severities}


def rows(*units, limits='{"min": 0, "max": 10}', kind='numeric', step_minutes=60):
    """Run and result rows for [(serial, value, result), ...], one test 'T' in suite 'S'."""
    runs, results = [], []
    for i, (serial, value, result) in enumerate(units):
        t = f'2026-01-{1 + i * step_minutes // 1440:02d} {i * step_minutes // 60 % 24:02d}:{i * step_minutes % 60:02d}:00.000000'
        runs.append({'run_id': i + 1, 'program': 'P', 'station_id': 'A', 'serial_number': serial, 'result': result,
                     'start_date': t, 'end_date': t, 'metadata': '{}'})
        results.append({'run_id': i + 1, 'date': t, 'suite': 'S', 'name': 'T', 'tolerance': limits, 'value': str(value),
                        'unit': 'V', 'result': result, 'result_type': kind, 'role': 'testcase', 'display': '{}'})
    return runs, results


# Reference values from SciPy 1.x (f.sf, t.sf * 2, fisher_exact, ttest_ind(equal_var=False), proportion_ci)
def test_distributions_match_reference_values():
    assert Analysis.f_sf(3.5, 2, 30) == pytest.approx(0.04303214154, abs=1e-9)
    assert Analysis.t_sf2(2.5, 20) == pytest.approx(0.02123354544, abs=1e-9)
    assert Analysis.fisher_greater(8, 20, 5, 80) == pytest.approx(0.00046546145, abs=1e-9)
    assert Analysis.wilson(95, 100) == pytest.approx((0.88824953, 0.97845632), abs=1e-6)
    assert Analysis.benjamini_hochberg([0.01, 0.04, 0.03, 0.5]) == pytest.approx([0.04, 0.0533333, 0.0533333, 0.5], abs=1e-6)


def test_capability():
    c = Analysis.capability(np.array([4.0, 5.0, 6.0]), 0, 8)      # mean 5, sd 1
    assert c['ppk'] == pytest.approx(1.0) and c['pp'] == pytest.approx(8 / 6)
    assert Analysis.capability(np.array([4.0, 5.0, 6.0]), None, 8)['pp'] is None
    assert Analysis.capability(np.array([0.1 + 0.2] * 30), 0, 1)['ppk'] is None       # no spread


def test_finds_the_planted_problems(tmp_path):
    a = analyse(tmp_path)
    assert titles(a, 'high', 'medium') == {
        'Button often passes when tested again', 'Button causes most failures', 'Idle Current drifts up',
        'Idle Current has little margin', 'TX Power has little margin', '3V3 Rail differs by batch',
        'Ripple varies more in one station', 'Frequency Error: 1 unusual unit passed',
        'Temperature Sensor always reads the same'}
    assert '5V Rail and 5V Loaded measure the same thing' in titles(a, 'info')
    never = next(f for f in a['findings'] if f['kind'] == 'never_failed')
    assert ['IO', 'Flash ID'] in never['tests']
    assert ['Power', '3V3 Rail'] not in never['tests'], 'a test with an open finding is no candidate for less testing'
    assert 'cannot tell' in never['action']
    shift = next(f for f in a['findings'] if f['kind'] == 'group_shift')
    assert shift['evidence']['dimension'] == 'meta:batch' and shift['evidence']['group'] == 'C'


@pytest.mark.parametrize('rng_seed', range(8))
def test_a_healthy_line_raises_no_alarm(tmp_path, rng_seed):
    assert titles(analyse(tmp_path, faults=False, rng_seed=rng_seed), 'high', 'medium') == set()


def test_batches_from_the_serial_number(tmp_path):
    q = AnalysisQuery(dut='Widget', serial_prefix=1, group_by='serial')
    a = analyse(tmp_path, q)
    assert [g['group'] for g in a['yield']['groups']] == ['A', 'B', 'C', 'D']
    assert 'Serial number prefix' in a['compared']


def test_a_unit_counts_once_with_its_first_result():
    runs, results = rows(('X1', 20, 'FAIL'), ('X1', 5, 'PASS'), ('X2', 5, 'PASS'), ('', 5, 'PASS'), ('0000', 5, 'PASS'))
    a = Analysis.analyse(runs, results, AnalysisQuery(dut='D'))
    assert (a['yield']['units'], a['yield']['first_pass'], a['yield']['final_pass'], a['yield']['retested']) == (4, 3, 4, 1)
    assert (a['tests'][0]['results'], a['tests'][0]['failed']) == (4, 1)
    everything = Analysis.analyse(runs, results, AnalysisQuery(dut='D', mode='all'))
    assert everything['tests'][0]['results'] == 5
    assert any('no serial number' in n for n in a['notes'])


def test_aborted_and_skipped_results_do_not_count():
    runs, results = rows(('A', 5, 'ABORTED'), ('A', 5, 'PASS'), ('B', 5, 'PASS'), ('C', 5, 'PASS'))
    results[-1]['result'] = 'SKIPPED'
    a = Analysis.analyse(runs, results, AnalysisQuery(dut='D'))
    assert a['yield']['units'] == 3 and a['yield']['first_pass_yield'] == 1
    assert a['tests'][0]['results'] == 2 and a['tests'][0]['skipped'] == 1


def test_missing_limit_that_counts_as_zero_is_reported():
    runs, results = rows(*[(f'U{i}', -0.1, 'FAIL') for i in range(3)], limits='{"max": 1}')
    a = Analysis.analyse(runs, results, AnalysisQuery(dut='D'))
    assert 'T fails because its minimum is not set' in titles(a, 'high')


def test_changed_limits_are_reported_and_the_latest_used():
    runs, results = rows(*[(f'U{i}', 5 + i % 3, 'PASS') for i in range(6)])
    for r in results[3:]:
        r['tolerance'] = '{"min": 1, "max": 9}'
    a = Analysis.analyse(runs, results, AnalysisQuery(dut='D'))
    assert 'T: limits changed in this period' in titles(a) and a['tests'][0]['hi'] == 9


def test_strange_data_does_not_break_the_analysis():
    runs, results = rows(('A', 'nan', 'PASS'), ('B', 'inf', 'FAIL'), ('C', '', 'ERROR'), ('D', 5, 'PASS'))
    results[0]['tolerance'], results[0]['display'], runs[1]['metadata'] = 'broken', 'broken', '[1]'
    a = Analysis.analyse(runs, results, AnalysisQuery(dut='D'))
    assert a['tests'][0]['n'] == 1 and a['tests'][0]['failed'] == 1
    empty = Analysis.analyse([], [], AnalysisQuery(dut='D'))
    assert empty['tests'] == [] and empty['findings'] == [] and empty['yield']['first_pass_yield'] is None


def test_detail_keeps_failures_when_thinning_out():
    runs, results = rows(*[(f'U{i}', 20 if i == 777 else 5 + (i % 7) / 10, 'FAIL' if i == 777 else 'PASS')
                           for i in range(4000)], step_minutes=5)
    d = Analysis.test_detail(runs, results, AnalysisQuery(dut='D'))
    assert d['points_total'] == 4000 and len(d['points']) <= Analysis.MAX_POINTS
    assert any(p['result'] == 'FAIL' for p in d['points'])
    assert sum(b['count'] for b in d['histogram']) == 4000 and d['rows_total'] == 4000


@pytest.mark.parametrize('args', [{'kind': 'x'}, {'start': '1.1.2026'}, {'period': '0'}, {'mode': 'best'},
                                  {'group_by': 'colour'}, {'group_by': 'serial'}, {'serial_prefix': '-1'},
                                  {'start': '2026-02-01', 'end': '2026-01-01'}])
def test_invalid_queries_are_refused(args):
    with pytest.raises(ValueError):
        AnalysisQuery.from_args(MultiDict(args))
