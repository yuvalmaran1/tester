"""Analysis page back end: runs ``tester.Analysis`` on the database and builds its reports."""
from __future__ import annotations

import csv
import io
import re
from datetime import datetime

from . import Analysis
from .Analysis import AnalysisQuery

MAX_REPORT_TESTS = 20
MAX_CURVES = 30


def _csv_cell(v):
    """Keep spreadsheets from running text that starts like a formula."""
    if isinstance(v, str) and v[:1] in ('=', '+', '-', '@', '\t', '\r'):
        return "'" + v
    return '' if v is None else v


def to_csv(header: list, rows) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(header)
    w.writerows([_csv_cell(v) for v in row] for row in rows)
    return buf.getvalue().encode('utf-8-sig')       # the BOM makes Excel read units like °C correctly


class AnalysisMixin:
    """Handlers return ``(dict, status)``, or ``(content, mimetype, filename)`` for a file."""

    def _analysis_query(self, args) -> AnalysisQuery:
        q = AnalysisQuery.from_args(args)
        if not q.dut:
            options = self.db.db.analysis_options()
            q.dut = options[0]['dut'] if options else ''
        return q

    def _analysis_options_handler(self, args):
        return {'duts': self.db.db.analysis_options(), 'default_period': Analysis.DEFAULT_PERIOD_DAYS}, 200

    def _analysis_handler(self, args):
        q = self._analysis_query(args)
        return Analysis.analyse(*self._load(q)), 200

    def _load(self, q):
        runs, results, since = self.db.db.load_analysis(q)
        return runs, results, q, since[:10]

    def _analysis_test_handler(self, args):
        q = self._analysis_query(args)
        name = args.get('name')
        if not name:
            return {'error': 'name is required'}, 400
        runs, results, _ = self.db.db.load_analysis(q, args.get('suite') or '', name)
        detail = Analysis.test_detail(runs, results, q)
        if detail is None:
            return {'error': f"No results of '{name}' match the selection"}, 404
        if detail['stats']['type'] == 'numeric2d':
            ids = list(dict.fromkeys(r['run_id'] for r in detail['rows']))[:MAX_CURVES]
            detail.update(Analysis.curves(self.db.db.load_curves(ids, args.get('suite') or '', name),
                                          {r['id']: r for r in Analysis.prepare_runs(runs)}))
        return detail, 200

    @staticmethod
    def _analysis_file_name(q, what, ext):
        dut = re.sub(r'[^A-Za-z0-9._-]+', '_', q.dut).strip('_') or 'dut'
        return f"{what}_{dut}_{datetime.now().strftime('%Y%m%d')}.{ext}"

    def _analysis_report_handler(self, args, fmt):
        """The report of the selection; with ``suite``/``name`` only of that test."""
        from .AnalysisReport import AnalysisReport
        q = self._analysis_query(args)
        run_rows, result_rows, _, since = self._load(q)
        analysis = Analysis.analyse(run_rows, result_rows, q, since)
        samples = Analysis.build_samples(Analysis.prepare_runs(run_rows), result_rows, q.mode)
        name = args.get('name')
        if name:
            chosen = [(args.get('suite') or '', name)]
            if chosen[0] not in samples:
                return {'error': f"No results of '{name}' match the selection"}, 404
            analysis['findings'] = [f for f in analysis['findings'] if list(chosen[0]) in f['tests']]
            analysis['tests'] = [t for t in analysis['tests'] if (t['suite'], t['name']) == chosen[0]]
        else:
            chosen = list(dict.fromkeys(tuple(t) for f in analysis['findings'] if f['severity'] != 'info'
                                        for t in f['tests']))
            analysis['omitted'] = max(0, len(chosen) - MAX_REPORT_TESTS)
            chosen = chosen[:MAX_REPORT_TESTS]
        details = [Analysis.sample_detail(samples[k], q) for k in chosen]
        report = AnalysisReport(analysis, details, self._report_station_info(), single=bool(name))
        if fmt == 'pdf':
            return report.pdf(), 'application/pdf', self._analysis_file_name(q, 'analysis', 'pdf')
        return report.html(), 'text/html', self._analysis_file_name(q, 'analysis', 'html')

    def _analysis_csv_handler(self, args):
        """``what=tests`` (default): one row per test. ``what=results``: every single result."""
        q = self._analysis_query(args)
        if args.get('what') == 'results':
            name = args.get('name')
            run_rows, results, _ = self.db.db.load_analysis(q, args.get('suite') or '' if name else None, name or None)
            runs = {r['id']: r for r in Analysis.prepare_runs(run_rows)}
            meta = sorted({k for r in runs.values() for k, v in r['metadata'].items() if Analysis._scalar(v)})
            limits = {}

            def rows():
                for x in results:
                    if not Analysis.is_test(x):
                        continue
                    r = runs[x['run_id']]
                    lo, hi = Analysis._parse_limits(x['tolerance'] or '', limits) if x['result_type'] == 'numeric' else ('', '')
                    value = x['value']
                    if x['result_type'] == 'numeric':
                        try:
                            value = float(value)
                        except (TypeError, ValueError):
                            value = ''
                    yield [r['id'], x['date'], r['serial'], q.dut, r['program'], r['station'], r['operator'], r['version'],
                           r['result'], x['suite'], x['name'], value, x['unit'], lo, hi, x['result'],
                           *(Analysis._scalar(r['metadata'].get(k)) for k in meta)]
            data = to_csv(['run_id', 'time', 'serial_number', 'dut', 'program', 'station', 'operator', 'tester_version',
                           'run_result', 'suite', 'test', 'value', 'unit', 'min', 'max', 'result', *meta], rows())
            return data, 'text/csv', self._analysis_file_name(q, 'results', 'csv')
        cols = ['suite', 'name', 'type', 'unit', 'units', 'results', 'passed', 'failed', 'errors', 'skipped', 'fail_rate',
                'lo', 'hi', 'mean', 'sd', 'min', 'p5', 'median', 'p95', 'max', 'ppk', 'pp', 'seconds']
        tests = Analysis.analyse(*self._load(q))['tests']
        return to_csv(cols, ([t[c] for c in cols] for t in tests)), 'text/csv', self._analysis_file_name(q, 'tests', 'csv')
