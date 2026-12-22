"""Analysis page back end: endpoints, reports and exports, on both databases."""
import csv
import io
import os

import pytest
from conftest import DUTS_STANDARD, login_client
from fixtures.production_data import seed

from tester import Analysis
from tester.Analysis import AnalysisQuery


@pytest.fixture
def line(make_tester):
    t = make_tester(DUTS_STANDARD, require_login=True, company_name='Acme & Co', security_classification='Restricted',
                    report_footer='Footer text')
    seed(t.db.db, units=120)
    client = t.interface.app.test_client()
    login_client(client, 'admin', 'admin')
    return t, client


PATHS = ['', '/options', '/test?name=Ripple&suite=Power', '/export.csv', '/report.pdf', '/report.html']


def test_login_is_required(line):
    t, _ = line
    for path in PATHS:
        assert t.interface.app.test_client().get('/api/analysis' + path).status_code == 401, path


def test_overview_uses_the_latest_dut_and_filters(line):
    _, client = line
    options = client.get('/api/analysis/options').get_json()
    assert options['duts'][0]['dut'] == 'Widget' and options['duts'][0]['metadata'] == ['batch']
    a = client.get('/api/analysis').get_json()
    assert a['query']['dut'] == 'Widget' and len(a['tests']) == 11 and a['yield']['units'] == 120
    one = client.get('/api/analysis?station=ST-1').get_json()
    both = client.get('/api/analysis?station=ST-1&station=ST-2').get_json()
    assert 0 < one['yield']['runs'] < both['yield']['runs'] == a['yield']['runs']
    assert client.get('/api/analysis?kind=calibration').get_json()['yield']['runs'] == 0
    assert client.get('/api/analysis?period=20').get_json()['yield']['runs'] < a['yield']['runs']
    assert client.get('/api/analysis?period=nonsense').status_code == 400


def test_names_with_commas_can_be_selected(line):
    t, client = line
    with t.db.db._connect() as con:
        con.execute("UPDATE runs SET station_id = 'Lab, 2nd floor' WHERE station_id = 'ST-2'")
        con.commit()
    a = client.get('/api/analysis', query_string={'station': 'Lab, 2nd floor'}).get_json()
    assert a['yield']['runs'] > 0 and [g['group'] for g in a['yield']['groups']] == ['Lab, 2nd floor']


def test_demo_runs_are_left_out_unless_asked_for(line):
    t, client = line
    with t.db.db._connect() as con:
        con.execute("UPDATE runs SET lock_status = 'demo' WHERE run_id <= 10")
        con.commit()
    without = client.get('/api/analysis').get_json()['yield']['runs']
    assert client.get('/api/analysis?demo=1').get_json()['yield']['runs'] == without + 10
    assert client.get('/api/analysis/options').get_json()['duts'][0]['demo_runs'] == 10
    assert 'SIMULATED DATA' in client.get('/api/analysis/report.html?demo=1').get_data(as_text=True)
    assert 'SIMULATED DATA' not in client.get('/api/analysis/report.html').get_data(as_text=True)


def test_one_test_in_detail(line):
    _, client = line
    d = client.get('/api/analysis/test?suite=Power&name=3V3 Rail&group_by=meta:batch').get_json()
    assert [g['group'] for g in d['groups']] == ['A', 'B', 'C', 'D'] and d['stats']['n'] == 120
    assert d['rows'][0]['time'] > d['rows'][-1]['time']
    assert client.get('/api/analysis/test?suite=Power&name=nope').status_code == 404
    assert client.get('/api/analysis/test').status_code == 400


def test_pdf_report(line):
    fitz = pytest.importorskip('fitz')
    _, client = line
    r = client.get('/api/analysis/report.pdf?group_by=meta:batch&download=1')
    assert r.status_code == 200 and r.mimetype == 'application/pdf'
    assert r.headers['Content-Disposition'].startswith('attachment; filename="analysis_Widget_')
    text = ' '.join(page.get_text() for page in fitz.open(stream=r.data))
    for expected in ('Acme & Co', 'Security Classification', 'Footer text', '3V3 Rail differs by batch', 'First-pass yield',
                     'Yield by batch', 'How this was calculated'):
        assert expected in text, expected
    single = client.get('/api/analysis/report.pdf?suite=RF&name=TX Power')
    text = ' '.join(page.get_text() for page in fitz.open(stream=single.data))
    assert 'TX Power has little margin' in text and '3V3 Rail' not in text
    assert client.get('/api/analysis/report.pdf?suite=RF&name=nope').status_code == 404


def test_html_report_escapes_names(line):
    t, client = line
    with t.db.db._connect() as con:
        con.execute("UPDATE results SET name = '<img src=x onerror=alert(1)>' WHERE name = '3V3 Rail'")
        con.commit()
    html = client.get('/api/analysis/report.html?group_by=meta:batch').get_data(as_text=True)
    assert '<img src=x' not in html and '&lt;img src=x' in html
    assert 'Acme &amp; Co' in html and 'toggleReportTheme' in html and '<svg role="img"' in html
    assert 'rgb(30%,27%,89%)' not in html, 'chart colours must follow the theme'


def test_reports_without_any_run(make_tester):
    t = make_tester(DUTS_STANDARD)
    client = t.interface.app.test_client()
    assert client.get('/api/analysis/options').get_json()['duts'] == []
    for path in ('', '/report.pdf', '/report.html', '/export.csv', '/export.csv?what=results'):
        assert client.get('/api/analysis' + path).status_code == 200, path


def test_csv_exports(line):
    t, client = line
    with t.db.db._connect() as con:
        con.execute("UPDATE runs SET serial_number = '=1+1' WHERE run_id = 1")
        con.commit()
    read = lambda r: list(csv.DictReader(io.StringIO(r.data.decode('utf-8-sig'))))  # noqa: E731
    tests = read(client.get('/api/analysis/export.csv'))
    assert len(tests) == 11 and float(next(x for x in tests if x['name'] == '1V8 Rail')['ppk']) > 1.33
    results = read(client.get('/api/analysis/export.csv?what=results'))
    first = next(x for x in results if x['run_id'] == '1' and x['test'] == '3V3 Rail')
    assert first['serial_number'] == "'=1+1" and first['batch'] == 'A' and len(first['value']) > 8     # full precision
    freq = [float(x['value']) for x in results if x['test'] == 'Frequency Error']
    assert min(freq) < 0, 'negative numbers stay numbers'
    only = read(client.get('/api/analysis/export.csv?what=results&suite=Power&name=Ripple'))
    assert {x['test'] for x in only} == {'Ripple'}


def test_real_runs_and_2d_curves(headless_tester):
    """Through the real run path, not seeded rows."""
    t = headless_tester
    t.serial_number = 'SN-1'
    t.run()
    t.wait_for_test_end()
    client = t.interface.app.test_client()
    a = client.get('/api/analysis').get_json()
    assert a['yield']['units'] == 1 and a['yield']['first_pass'] == 0
    assert {x['name']: x['fail_rate'] for x in a['tests']} == {'Pass Test': 0, 'Fail Test': 1}, 'no setup or cleanup steps'
    roles = [r for (r,) in t.db.db._select('SELECT role FROM results ORDER BY result_id')]
    assert roles == ['setup', 'setup', 'testcase', 'testcase', 'cleanup', 'cleanup']
    with t.db.db._connect() as con:     # runs recorded before the role was stored
        con.execute("UPDATE results SET role = 'testcase'")
        con.commit()
    assert len(client.get('/api/analysis').get_json()['tests']) == 2
    rows = [{'run_id': 5, 'tolerance': '{"max": {"x": [0, 1], "y": [2, 3]}}', 'result': 'PASS', 'display': '{"x_unit": "Hz"}',
             'value': '{"x": [0, 0.5, 1], "y": [1, 1, 1]}'}, {'run_id': 6, 'tolerance': '', 'result': 'ERROR', 'display': '', 'value': ''}]
    c = Analysis.curves(rows, {5: {'serial': 'S'}})
    assert len(c['curves']) == 1 and c['curves'][0]['serial'] == 'S'
    assert c['limits'] == {'min': [{'x': 0, 'y': 0}, {'x': 1, 'y': 0}], 'max': [{'x': 0, 'y': 2}, {'x': 1, 'y': 3}], 'x_unit': 'Hz'}


def test_time_per_test_is_its_own(make_tester):
    import copy
    duts = copy.deepcopy(DUTS_STANDARD)
    cases = duts['duts'][0]['testsuites'][0]['testcases']
    cases.insert(0, {'name': 'Slow', 'module': 'fixtures.fast_tests', 'test': 'SlowTest', 'tolerance': {}})
    t = make_tester(duts)
    t.run()
    t.wait_for_test_end()
    seconds = {x['name']: x['seconds'] for x in t.interface.app.test_client().get('/api/analysis').get_json()['tests']}
    assert seconds.pop('Slow') >= 1 and max(seconds.values()) < 0.5


def test_too_many_results_use_the_newest_runs(line, monkeypatch):
    t, client = line
    monkeypatch.setattr(type(t.db.db), 'ANALYSIS_MAX_RESULTS', 300)
    a = client.get('/api/analysis').get_json()
    assert 0 < a['yield']['runs'] <= 28 and any('too many results' in n for n in a['notes'])


@pytest.mark.skipif(not os.environ.get('TESTER_TEST_PG_URL'), reason='TESTER_TEST_PG_URL not set')
def test_postgres_gives_the_same_analysis(line):
    import psycopg2
    from tester.database.postgres_db import PostgreSQLDatabase
    url = os.environ['TESTER_TEST_PG_URL']
    with psycopg2.connect(url) as con, con.cursor() as cur:
        cur.execute('DROP SCHEMA public CASCADE; CREATE SCHEMA public')
    con.close()
    lite, pg = line[0].db.db, PostgreSQLDatabase(url)
    try:
        for table, cols in (('runs', 'run_id, dut, program, tester_ver, start_date, end_date, result, operator, serial_number, '
                                     'station_id, metadata, run_kind, lock_status'),
                            ('results', 'run_id, date, suite, name, tolerance, value, unit, result, result_type, role, display')):
            data = lite._select(f'SELECT {cols} FROM {table} ORDER BY rowid')
            conn = pg._get_connection()
            with conn.cursor() as cur:
                cur.executemany(f"INSERT INTO {table} ({cols}) VALUES ({', '.join(['%s'] * len(data[0]))})", data)
            conn.commit()
            pg._return_connection(conn)
        q = AnalysisQuery(dut='Widget', stations=['ST-1', 'ST-2'], group_by='meta:batch')
        assert Analysis.analyse(*pg.load_analysis(q)[:2], q) == Analysis.analyse(*lite.load_analysis(q)[:2], q)
        assert pg.analysis_options() == lite.analysis_options()
        assert Analysis.test_detail(*pg.load_analysis(q, 'Power', 'Ripple')[:2], q)['stats']['n'] == 120
        assert pg.load_curves([1, 2], 'Power', 'Ripple') == []
    finally:
        pg.close()
