"""Statistics over many runs: yield, capability, differences between groups, and findings.

Pure functions: they get plain rows (see ``DatabaseInterface.load_analysis``) and return
plain dicts, used by the Analysis page, the REST API and the reports (``AnalysisReport``).
They always work on the full stored values; rounding is only for display.

How results are counted
    * A *test* is one (suite, name) of one DUT.
    * By default each unit counts once per test, with its first result: retests of failing
      units would otherwise count several times. ``mode='all'`` counts every result.
    * A *unit* is a serial number. Runs without one count as separate units.
    * Skipped and aborted results are not measurements and are left out.
"""
from __future__ import annotations

import json
import math
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta

import numpy as np
import pyjson5

from .TestProgram import RUN_KINDS

DEFAULT_PERIOD_DAYS = 90
MIN_GROUP = 5            # results a group needs before it is compared
MAX_GROUPS = 40          # more distinct values than this is an identifier, not a group
MIN_CAPABILITY = 20      # results needed for a capability finding
NEVER_FAILED_UNITS = 100
SIGNIFICANCE = 0.01      # after correction for the number of comparisons
NO_SERIAL = ('', '0000')
FINISHED = ('PASS', 'FAIL', 'ERROR')
BAD = ('FAIL', 'ERROR')
SEVERITIES = ('high', 'medium', 'info')
NO_GROUP = '(none)'
# Runs recorded before results carried their role: these names are fixed by the framework
STEPS = ('Setup', 'Cleanup')


def is_test(row: dict) -> bool:
    """False for the setup and cleanup steps of a DUT or suite."""
    return (row.get('role') or 'testcase') == 'testcase' and row['name'] not in STEPS


# ── query ─────────────────────────────────────────────────────────────────────

@dataclass
class AnalysisQuery:
    dut: str = ''
    programs: list = field(default_factory=list)
    stations: list = field(default_factory=list)
    kinds: list = field(default_factory=lambda: ['production'])
    start: str = ''            # YYYY-MM-DD, inclusive
    end: str = ''
    mode: str = 'first'        # 'first' result of each unit, or 'all'
    group_by: str = 'station'  # see group_label(): station, program, week, serial, meta:<key> …
    serial_prefix: int = 0     # characters of the serial number that identify a batch
    demo: bool = False         # include runs made in demo mode

    GROUPS = ('station', 'program', 'version', 'operator', 'day', 'week', 'month', 'serial')

    @classmethod
    def from_args(cls, args) -> 'AnalysisQuery':
        """From query arguments (werkzeug MultiDict); ValueError when one is not valid."""
        q = cls()
        q.dut = (args.get('dut') or '').strip()
        q.programs = [v for v in args.getlist('program') if v]
        q.stations = [v for v in args.getlist('station') if v]
        q.kinds = [v for v in args.getlist('kind') if v] or ['production']
        for k in q.kinds:
            if k not in RUN_KINDS:
                raise ValueError(f"unknown run kind '{k}'")
        for name in ('start', 'end'):
            value = (args.get(name) or '').strip()
            if value:
                try:
                    datetime.strptime(value, '%Y-%m-%d')
                except ValueError:
                    raise ValueError(f"{name} must be a date like 2026-01-31") from None
            setattr(q, name, value)
        if q.start and q.end and q.start > q.end:
            raise ValueError('start is after end')
        period = (args.get('period') or '').strip()
        if period and period != 'all':
            if not period.isdigit() or not 1 <= int(period) <= 36500:
                raise ValueError("period must be a number of days or 'all'")
        if not q.start and not q.end and period != 'all':
            days = int(period or DEFAULT_PERIOD_DAYS)
            q.start = (datetime.now() - timedelta(days=days)).strftime('%Y-%m-%d')
        q.mode = args.get('mode') or 'first'
        if q.mode not in ('first', 'all'):
            raise ValueError("mode must be 'first' or 'all'")
        prefix = (args.get('serial_prefix') or '0').strip()
        if not prefix.isdigit() or int(prefix) > 64:
            raise ValueError('serial_prefix must be a whole number from 0 to 64')
        q.serial_prefix = int(prefix)
        q.group_by = args.get('group_by') or 'station'
        if q.group_by not in cls.GROUPS and not q.group_by.startswith('meta:'):
            raise ValueError(f"unknown group_by '{q.group_by}'")
        if q.group_by == 'serial' and not q.serial_prefix:
            raise ValueError('group_by=serial needs serial_prefix')
        q.demo = str(args.get('demo') or '').lower() in ('1', 'true', 'yes')
        return q


def group_label(dim: str) -> str:
    return {'station': 'Station', 'program': 'Program', 'version': 'Tester version', 'operator': 'Operator',
            'day': 'Day', 'week': 'Week', 'month': 'Month', 'serial': 'Serial number prefix',
            }.get(dim, dim[5:] if dim.startswith('meta:') else dim)


def group_value(run: dict, dim: str, serial_prefix: int = 0) -> str:
    """The group *run* belongs to for dimension *dim* ('' when it has none)."""
    if dim == 'station':
        return run['station'] or ''
    if dim == 'program':
        return run['program'] or ''
    if dim == 'version':
        return run['version'] or ''
    if dim == 'operator':
        return run['operator'] or ''
    if dim == 'serial':
        return run['serial'][:serial_prefix] if serial_prefix and run['serial'] not in NO_SERIAL else ''
    if dim.startswith('meta:'):
        return _scalar(run['metadata'].get(dim[5:]))
    if run['time'] is None:
        return ''
    if dim == 'day':
        return run['time'].strftime('%Y-%m-%d')
    if dim == 'week':
        y, w, _ = run['time'].isocalendar()
        return f'{y}-W{w:02d}'
    return run['time'].strftime('%Y-%m')


def _scalar(v) -> str:
    return str(v).strip() if isinstance(v, (str, int, float, bool)) else ''


# ── distributions (no scipy at run time) ──────────────────────────────────────

def betainc(a: float, b: float, x: float) -> float:
    """Regularised incomplete beta function I_x(a, b) (continued fraction, Lentz)."""
    if x <= 0:
        return 0.0
    if x >= 1:
        return 1.0
    if x > (a + 1) / (a + b + 2):
        return 1.0 - betainc(b, a, 1 - x)
    front = math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b)
                     + a * math.log(x) + b * math.log1p(-x)) / a
    tiny = 1e-300
    c, d = 1.0, 1.0 - (a + b) * x / (a + 1)
    d = 1.0 / (d if abs(d) > tiny else tiny)
    h = d
    for m in range(1, 500):
        for num in (m * (b - m) * x / ((a + 2 * m - 1) * (a + 2 * m)),
                    -(a + m) * (a + b + m) * x / ((a + 2 * m) * (a + 2 * m + 1))):
            d = 1.0 + num * d
            d = 1.0 / (d if abs(d) > tiny else tiny)
            c = 1.0 + num / c
            c = c if abs(c) > tiny else tiny
            h *= d * c
        if abs(d * c - 1.0) < 1e-12:
            break
    return min(1.0, front * h)


def f_sf(f: float, d1: float, d2: float) -> float:
    """P(F > f)."""
    if not f > 0:
        return 1.0
    return betainc(d2 / 2, d1 / 2, d2 / (d2 + d1 * f))


def t_sf2(t: float, dof: float) -> float:
    """Two-sided p-value of a t statistic."""
    return betainc(dof / 2, 0.5, dof / (dof + t * t))


def welch_anova(groups: list) -> float:
    """p-value for 'all groups have the same mean', without assuming equal spread."""
    k = len(groups)
    n = np.array([len(g) for g in groups], float)
    means = np.array([np.mean(g) for g in groups])
    variances = np.array([np.var(g, ddof=1) for g in groups])
    # Identical readings give no spread at all: use a sliver of the overall one instead of 0
    floor = max(float(np.mean(variances)) * 1e-3, float(np.var(means)) * 1e-6, 1e-300)
    w = n / np.maximum(variances, floor)
    grand = float(np.sum(w * means) / np.sum(w))
    num = float(np.sum(w * (means - grand) ** 2)) / (k - 1)
    lam = float(np.sum((1 - w / np.sum(w)) ** 2 / (n - 1)))
    den = 1 + 2 * (k - 2) / (k * k - 1) * lam
    dof2 = (k * k - 1) / (3 * lam) if lam > 0 else 1e9
    return f_sf(num / den, k - 1, dof2)


def fisher_greater(a: int, n1: int, b: int, n2: int) -> float:
    """P(at least *a* of the a+b failures fall in the first group) if both fail equally often."""
    total, fails = n1 + n2, a + b

    def lc(n, k):
        return math.lgamma(n + 1) - math.lgamma(k + 1) - math.lgamma(n - k + 1)
    base = lc(total, fails)
    return min(1.0, sum(math.exp(lc(n1, i) + lc(n2, fails - i) - base)
                        for i in range(a, min(n1, fails) + 1) if fails - i <= n2))


def benjamini_hochberg(p_values: list) -> list:
    """p-values corrected for the number of comparisons (false discovery rate)."""
    m = len(p_values)
    out = [1.0] * m
    low = 1.0
    for rank, i in reversed(list(enumerate(sorted(range(m), key=lambda j: p_values[j]), 1))):
        low = min(low, p_values[i] * m / rank)
        out[i] = low
    return out


def wilson(k: int, n: int) -> tuple:
    """95 % confidence interval of the proportion k/n."""
    if not n:
        return (0.0, 1.0)
    z = 1.959964
    p = k / n
    mid = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return (0.0 if k == 0 else max(0.0, mid - half), 1.0 if k == n else min(1.0, mid + half))


# ── numbers ───────────────────────────────────────────────────────────────────

def _num(v):
    return None if v is None or not math.isfinite(v) else float(v)


def fmt(v, decimals=None) -> str:
    if v is None:
        return '-'
    return f'{v:.{decimals}f}' if decimals is not None else f'{v:.5g}'


def pct(x: float) -> str:
    """A share as a percentage that never rounds a real difference away to 0 % or 100 %."""
    v = x * 100
    if v in (0, 100):
        return f'{v:.0f} %'
    if v > 99.9 or v < 0.1:
        return '> 99.9 %' if v > 50 else '< 0.1 %'
    return f'{v:.1f} %'


def _stat_decimals(decimals, sd) -> int | None:
    """Digits that keep the spread visible in means and limits, at least the configured ones."""
    if not sd:
        return decimals
    need = min(9, max(0, 1 - math.floor(math.log10(sd))))
    return max(need, decimals or 0)


def capability(values: np.ndarray, lo, hi) -> dict:
    """Mean, spread and Ppk (capability from the total spread) against the limits *lo* / *hi*."""
    n = len(values)
    out = {'n': n, 'mean': None, 'sd': None, 'min': None, 'max': None, 'median': None, 'p5': None, 'p95': None,
           'ppk': None, 'pp': None, 'ppk_low': None}
    if not n:
        return out
    mean = float(np.mean(values))
    sd = float(np.std(values, ddof=1)) if n > 1 else 0.0
    if sd < 1e-12 * max(1e-12, abs(mean)):
        sd = 0.0        # identical readings (floating point leftovers)
    p5, median, p95 = (float(v) for v in np.percentile(values, [5, 50, 95]))
    out.update(mean=mean, sd=sd, min=float(np.min(values)), max=float(np.max(values)), median=median, p5=p5, p95=p95)
    if sd > 0 and n >= 2:
        sides = [(hi - mean) / (3 * sd)] if hi is not None else []
        if lo is not None:
            sides.append((mean - lo) / (3 * sd))
        if sides:
            ppk = min(sides)
            out['ppk'] = ppk
            # Lower 95 % bound: with few units the true capability can be a good deal worse
            out['ppk_low'] = ppk - 1.645 * math.sqrt(1 / (9 * n) + ppk * ppk / (2 * (n - 1)))
        if len(sides) == 2:
            out['pp'] = (hi - lo) / (6 * sd)
    return out


def histogram(values: np.ndarray) -> list:
    if not len(values):
        return []
    lo, hi = float(np.min(values)), float(np.max(values))
    if hi - lo <= 1e-12 * max(abs(lo), abs(hi), 1e-300):
        return [{'x0': lo, 'x1': hi, 'count': len(values)}]
    q25, q75 = np.percentile(values, [25, 75])
    width = 2 * (q75 - q25) / len(values) ** (1 / 3) if q75 > q25 else 0
    bins = int(min(40, max(8, math.ceil((hi - lo) / width) if width > 0 else 12)))
    counts, edges = np.histogram(values, bins=bins)
    return [{'x0': float(edges[i]), 'x1': float(edges[i + 1]), 'count': int(c)} for i, c in enumerate(counts)]


# ── samples ───────────────────────────────────────────────────────────────────

class Obs:
    """One result of one test."""
    __slots__ = ('run', 'value', 'result', 'lo', 'hi')

    def __init__(self, run, value, result, lo, hi):
        self.run, self.value, self.result, self.lo, self.hi = run, value, result, lo, hi


class Sample:
    """Every result of one test in the period, oldest first."""

    def __init__(self, suite, name):
        self.suite, self.name = suite, name
        self.unit, self.type, self.decimals = '', '', None
        self.infoonly = False
        self.all: list[Obs] = []
        self.skipped = 0
        self.seconds: list[float] = []
        self.counted: list[Obs] = []       # first result of each unit, or all of them
        self.limits: list = []             # distinct (lo, hi) in order of appearance
        self._arrays = None

    @property
    def key(self) -> list:
        return [self.suite, self.name]

    def numeric(self) -> list:
        return [o for o in self.counted if o.value is not None and o.result != 'ERROR']

    def values(self) -> np.ndarray:
        if self._arrays is None:
            self._arrays = np.array([o.value for o in self.numeric()], float)
        return self._arrays

    def current_limits(self) -> tuple:
        for o in reversed(self.all):
            if o.lo is not None or o.hi is not None:
                return o.lo, o.hi
        return None, None


def _parse_limits(text: str, cache: dict) -> tuple:
    if text not in cache:
        try:
            tol = pyjson5.loads(text) if text else {}
        except Exception:
            tol = {}
        pair = []
        for key in ('min', 'max'):
            v = tol.get(key) if isinstance(tol, dict) else None
            pair.append(float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None)
        cache[text] = tuple(pair)
    return cache[text]


def parse_time(text):
    try:
        return datetime.fromisoformat(str(text)[:26])
    except ValueError:
        return None


def prepare_runs(rows: list) -> list:
    """Database rows → run dicts, oldest first, with their unit."""
    runs = []
    for r in rows:
        meta = r.get('metadata')
        if isinstance(meta, str):
            try:
                meta = json.loads(meta)
            except ValueError:
                meta = {}
        meta = {k: v for k, v in meta.items() if not k.startswith(('_', 'calibration'))} \
            if isinstance(meta, dict) else {}
        serial = str(r.get('serial_number') or '').strip()
        runs.append({
            'id': r['run_id'], 'program': r.get('program') or '', 'station': r.get('station_id') or '',
            'version': r.get('tester_ver') or '', 'operator': r.get('operator') or '', 'serial': serial,
            'unit': ('sn', serial) if serial not in NO_SERIAL else ('run', r['run_id']),
            'result': r.get('result') or '', 'time': parse_time(r.get('start_date')),
            'end': parse_time(r.get('end_date')), 'start_date': str(r.get('start_date') or ''),
            'metadata': meta, 'modified': bool(r.get('program_modified')),
        })
    runs.sort(key=lambda r: (r['time'] or datetime.min, r['id']))
    return runs


def build_samples(runs: list, rows: list, mode: str = 'first') -> dict:
    """Result rows (in the order they were recorded) → {(suite, name): Sample}."""
    by_run = defaultdict(list)
    for row in rows:
        by_run[row['run_id']].append(row)
    samples: dict = {}
    limits_cache: dict = {}
    for run in runs:
        # A result carries the time its test started: it took until the next one started, or the run ended
        steps = by_run.get(run['id'], [])
        starts = [parse_time(row['date']) for row in steps] + [run['end']]
        for i, row in enumerate(steps):
            seconds = (starts[i + 1] - starts[i]).total_seconds() if starts[i] and starts[i + 1] else None
            if not is_test(row):
                continue
            key = (row['suite'] or '', row['name'] or '')
            s = samples.get(key)
            if s is None:
                s = samples[key] = Sample(*key)
            result = row['result']
            if result == 'SKIPPED':
                s.skipped += 1
                continue
            if result not in ('PASS', 'FAIL', 'ERROR', 'INFOONLY'):
                continue
            s.type = row['result_type'] or s.type
            s.unit = row['unit'] or s.unit
            s.infoonly = result == 'INFOONLY'
            if row.get('display'):
                try:
                    s.decimals = json.loads(row['display']).get('decimals')
                except (ValueError, AttributeError):
                    pass
            value, lo, hi = None, None, None
            if s.type == 'numeric':
                try:
                    value = _num(float(row['value']))
                except (TypeError, ValueError):
                    value = None
                lo, hi = _parse_limits(row['tolerance'] or '', limits_cache)
                if (lo, hi) != (None, None) and (lo, hi) not in s.limits:
                    s.limits.append((lo, hi))
            if seconds is not None and 0 <= seconds < 86400:
                s.seconds.append(seconds)
            s.all.append(Obs(run, value, result, lo, hi))
    for s in samples.values():
        if mode == 'all':
            s.counted = s.all
        else:
            seen = set()
            for o in s.all:
                if o.run['unit'] not in seen:
                    seen.add(o.run['unit'])
                    s.counted.append(o)
    return {k: s for k, s in samples.items() if s.all or s.skipped}


# ── summary per test ──────────────────────────────────────────────────────────

def test_stats(s: Sample) -> dict:
    results = Counter(o.result for o in s.counted)
    judged = results['PASS'] + results['FAIL'] + results['ERROR']
    lo, hi = s.current_limits()
    cap = capability(s.values(), lo, hi)
    out = {
        'suite': s.suite, 'name': s.name, 'type': s.type, 'unit': s.unit, 'infoonly': s.infoonly,
        'decimals': s.decimals, 'stat_decimals': _stat_decimals(s.decimals, cap['sd']),
        'results': len(s.counted), 'units': len({o.run['unit'] for o in s.counted}),
        'passed': results['PASS'], 'failed': results['FAIL'], 'errors': results['ERROR'], 'skipped': s.skipped,
        'fail_rate': (results['FAIL'] + results['ERROR']) / judged if judged else None,
        'lo': lo, 'hi': hi, 'seconds': float(np.median(s.seconds)) if s.seconds else None,
    }
    out.update({k: v for k, v in cap.items() if k != 'n'})
    out['n'] = cap['n']
    return out


def _group_obs(obs: list, dim: str, prefix: int) -> dict:
    groups = defaultdict(list)
    for o in obs:
        groups[group_value(o.run, dim, prefix) or NO_GROUP].append(o)
    return groups


def group_stats(s: Sample, dim: str, prefix: int = 0) -> list:
    """The test's statistics for each group of *dim*, in name (= time) order."""
    lo, hi = s.current_limits()
    out = []
    for name, obs in sorted(_group_obs(s.counted, dim, prefix).items()):
        values = np.array([o.value for o in obs if o.value is not None and o.result != 'ERROR'], float)
        bad = sum(o.result in BAD for o in obs)
        judged = sum(o.result != 'INFOONLY' for o in obs)
        out.append({'group': name, 'results': len(obs), 'failed': bad,
                    'fail_rate': bad / judged if judged else None, **capability(values, lo, hi)})
    return out


# ── yield ─────────────────────────────────────────────────────────────────────

def _histories(runs: list) -> dict:
    """{(program, unit): finished runs, oldest first}: a unit goes through each program on its own."""
    out = defaultdict(list)
    for r in runs:
        if r['result'] in FINISHED:
            out[(r['program'], r['unit'])].append(r)
    return out


def _yield_of(histories) -> dict:
    n = len(histories)
    first = sum(h[0]['result'] == 'PASS' for h in histories)
    final = sum(h[-1]['result'] == 'PASS' for h in histories)
    return {'units': n, 'first_pass': first, 'final_pass': final,
            'first_pass_yield': first / n if n else None, 'final_yield': final / n if n else None,
            'first_pass_ci': list(wilson(first, n)), 'retested': sum(len(h) > 1 for h in histories)}


def yield_stats(runs: list, group_by: str = 'station', prefix: int = 0) -> dict:
    histories = _histories(runs)
    out = _yield_of(list(histories.values()))
    counts = Counter(r['result'] or 'UNKNOWN' for r in runs)
    durations = [(r['end'] - r['time']).total_seconds() for r in runs
                 if r['end'] and r['time'] and r['result'] in FINISHED and r['end'] >= r['time']]
    times = [r['time'] for r in runs if r['time']]
    span = (max(times) - min(times)).days if times else 0
    bucket = 'day' if span <= 21 else 'week' if span <= 200 else 'month'

    def split(dim):
        groups = defaultdict(list)
        for h in histories.values():
            groups[group_value(h[0], dim, prefix) or NO_GROUP].append(h)
        return [{'group': g, **_yield_of(hs)} for g, hs in sorted(groups.items())]
    out.update(runs=len(runs), results=dict(counts), median_seconds=float(np.median(durations)) if durations else None,
               no_serial=sum(r['serial'] in NO_SERIAL for r in runs),
               programs=split('program'), groups=split(group_by), trend_by=bucket, trend=split(bucket))
    return out


def failure_pareto(runs: list, samples: dict) -> list:
    """Which tests stop units on their first run, most frequent first."""
    first = {h[0]['id'] for h in _histories(runs).values() if h[0]['result'] in BAD}
    out = []
    for s in samples.values():
        n = sum(1 for o in s.all if o.result in BAD and o.run['id'] in first)
        if n:
            out.append({'suite': s.suite, 'name': s.name, 'count': n, 'share': n / len(first)})
    return sorted(out, key=lambda x: (-x['count'], x['suite'], x['name']))


# ── findings ──────────────────────────────────────────────────────────────────

def _finding(kind, severity, title, detail, action, tests=(), score=0.0, **evidence) -> dict:
    return {'kind': kind, 'severity': severity, 'title': title, 'detail': detail, 'action': action,
            'tests': [list(t) for t in tests], 'score': float(score), 'evidence': evidence}


def comparison_dimensions(runs: list, prefix: int) -> list:
    """Dimensions that split these runs in 2 to MAX_GROUPS groups; findings look at each of them."""
    dims = ['station', 'program', 'version'] + (['serial'] if prefix else [])
    dims += [f'meta:{k}' for k in sorted({k for r in runs for k in r['metadata']})]
    out = []
    for dim in dims:
        values = {group_value(r, dim, prefix) for r in runs} - {''}
        if 2 <= len(values) <= MAX_GROUPS:
            out.append(dim)
    return out


def _compare_groups(s: Sample, dim: str, prefix: int, trend: dict | None = None) -> dict | None:
    """Do the averages (or the spread) of the test differ between the groups of *dim*?

    With *trend* (a drift) its line is taken out first: batches follow each other in time,
    so every drift would otherwise show up as a difference between batches too.
    """
    def reading(o):
        if trend is None or o.run['time'] is None:
            return o.value
        return o.value - trend['slope'] * (o.run['time'] - trend['t0']).total_seconds() / 86400
    named = [(g, np.array([reading(o) for o in obs], float)) for g, obs in _group_obs(s.numeric(), dim, prefix).items()
             if g != NO_GROUP and len(obs) >= MIN_GROUP]
    if len(named) < 2:
        return None
    named.sort(key=lambda x: x[0])
    arrays = [a for _, a in named]
    n = sum(len(a) for a in arrays)
    values = np.concatenate(arrays)
    within_ss = sum(float(np.sum((a - a.mean()) ** 2)) for a in arrays)
    total_ss = float(np.sum((values - values.mean()) ** 2))
    if total_ss <= 0:
        return None
    k = len(arrays)
    explained = 1 - (within_ss / max(1, n - k)) / (total_ss / (n - 1))
    means = np.array([a.mean() for a in arrays])
    away = [abs(means[i] - np.mean(np.delete(means, i))) for i in range(k)]
    odd = int(np.argmax(away))
    others = np.concatenate([a for i, a in enumerate(arrays) if i != odd])
    spreads = np.array([a.std(ddof=1) for a in arrays])
    wide = int(np.argmax(spreads))
    rest = float(np.median(np.delete(spreads, wide)))
    return {
        'dim': dim, 'explained': explained, 'p': welch_anova(arrays),
        'group': named[odd][0], 'mean': float(means[odd]), 'others': float(others.mean()),
        'diff': float(means[odd] - others.mean()), 'within': math.sqrt(within_ss / max(1, n - k)),
        'n_group': len(arrays[odd]), 'n_others': len(others),
        'p_spread': welch_anova([np.abs(a - np.median(a)) for a in arrays]) if spreads.max() > 0 else 1.0,
        'wide_group': named[wide][0], 'wide_sd': float(spreads[wide]), 'rest_sd': rest,
    }


def _group_findings(samples: dict, runs: list, dims: list, prefix: int, drifting: set) -> list:
    comparisons = [(s, c) for s in samples.values() if s.type == 'numeric'
                   for trend in (_drift(s) if (s.suite, s.name) in drifting else None,)
                   for c in (_compare_groups(s, d, prefix, trend) for d in dims) if c]
    q_mean = benjamini_hochberg([c['p'] for _, c in comparisons])
    q_spread = benjamini_hochberg([c['p_spread'] for _, c in comparisons])
    shifted, spread = defaultdict(list), defaultdict(list)
    for (s, c), qm, qs in zip(comparisons, q_mean, q_spread):
        lo, hi = s.current_limits()
        width = hi - lo if lo is not None and hi is not None and hi > lo else None
        share = abs(c['diff']) / width if width else None
        sds = abs(c['diff']) / c['within'] if c['within'] > 0 else math.inf
        if qm <= SIGNIFICANCE and ((share is not None and share >= 0.1 and sds >= 0.5) or sds >= 3
                                   or (share is None and sds >= 1)):
            shifted[(s.suite, s.name)].append({**c, 'q': qm, 'share': share, 'sds': sds})
        ratio = c['wide_sd'] / c['rest_sd'] if c['rest_sd'] > 0 else math.inf
        if qs <= SIGNIFICANCE and ratio >= 2 and (width is None or 6 * c['wide_sd'] >= 0.2 * width):
            spread[(s.suite, s.name)].append({**c, 'q': qs, 'ratio': ratio})
    out = []
    for key, cs in shifted.items():
        # The same units often differ by station and by batch: report what explains most, name the rest
        cs.sort(key=lambda c: -c['explained'])
        c, s = cs[0], samples[key]
        d = _stat_decimals(s.decimals, min(x for x in (c['within'], abs(c['diff'])) if x > 0))
        severity = 'high' if (c['share'] or 0) >= 0.25 else 'medium' if c['share'] is None or c['share'] >= 0.1 else 'info'
        what = group_label(c['dim'])
        detail = (f"{what} {c['group']} averages {fmt(c['mean'], d)} {s.unit}".rstrip()
                  + f", the others {fmt(c['others'], d)} {s.unit}".rstrip()
                  + f" ({c['n_group']} and {c['n_others']} results).")
        if c['share'] is not None:
            detail += f" The difference is {pct(c['share'])} of the limit range."
        if len(cs) > 1:
            detail += f" It also shows by {', '.join(group_label(x['dim']).lower() if not x['dim'].startswith('meta:') else group_label(x['dim']) for x in cs[1:])}."
        action = ('Compare the stations: fixture, cabling, instrument calibration.' if c['dim'] == 'station'
                  else 'Check what changed in the test between these versions.' if c['dim'] == 'version'
                  else 'Check whether both programs measure under the same conditions.' if c['dim'] == 'program'
                  else 'Check what changed in the units: component lots, assembly, revision.')
        out.append(_finding('group_shift', severity, f"{s.name} differs by {what if c['dim'].startswith('meta:') else what.lower()}", detail, action, [key],
                            score=(c['share'] or 0) * 10 + min(c['sds'], 10), dimension=c['dim'], group=c['group'],
                            difference=c['diff'], share_of_limits=c['share'], p=c['q']))
    for key, cs in spread.items():
        cs.sort(key=lambda c: -c['ratio'])
        c, s = cs[0], samples[key]
        what = group_label(c['dim'])
        times = f"{c['ratio']:.1f} times" if math.isfinite(c['ratio']) else 'far more than'
        out.append(_finding('group_spread', 'medium', f"{s.name} varies more in one {what if c['dim'].startswith('meta:') else what.lower()}",
                            f"In {what} {c['wide_group']} the standard deviation is {c['wide_sd']:.3g} {s.unit}".rstrip()
                            + f", {times} the usual {c['rest_sd']:.3g}.",
                            'Look for a loose contact or unstable setup if it is a station, or mixed parts if it is a batch.',
                            [key], score=min(c['ratio'], 20), dimension=c['dim'], group=c['wide_group'], p=c['q']))
    # Failures: compare the group that fails most with the rest
    checks = []
    subjects = [(s, [(o.run, o.result in BAD) for o in s.counted if o.result != 'INFOONLY']) for s in samples.values()]
    subjects.append((None, [(h[0], h[0]['result'] in BAD) for h in _histories(runs).values()]))
    for s, marks in subjects:
        fails = sum(bad for _, bad in marks)
        if fails < 5:
            continue
        for dim in dims:
            groups = defaultdict(lambda: [0, 0])
            for run, bad in marks:
                g = group_value(run, dim, prefix)
                if g:
                    groups[g][0] += bad
                    groups[g][1] += 1
            usable = {g: v for g, v in groups.items() if v[1] >= MIN_GROUP}
            if len(usable) < 2:
                continue
            worst = max(usable, key=lambda g: usable[g][0] / usable[g][1])
            a, n1 = usable[worst]
            b = sum(v[0] for g, v in usable.items() if g != worst)
            n2 = sum(v[1] for g, v in usable.items() if g != worst)
            checks.append((s, dim, worst, a, n1, b, n2, min(1.0, fisher_greater(a, n1, b, n2) * len(usable))))
    best = {}
    for check, q in zip(checks, benjamini_hochberg([c[-1] for c in checks])):
        s, dim, worst, a, n1, b, n2, _ = check
        if q > SIGNIFICANCE or a / n1 < 2 * b / n2 or a / n1 - b / n2 < 0.02:
            continue
        key = (s.suite, s.name) if s else None
        if key not in best or q < best[key][1]:
            best[key] = (check, q)
    for key, ((s, dim, worst, a, n1, b, n2, _), q) in best.items():
        what = group_label(dim)
        subject = f'{s.name} fails' if s else 'Units fail the first run'
        out.append(_finding('group_failures', 'high', f"{subject} more often for one {what if dim.startswith('meta:') else what.lower()}",
                            f"{what} {worst}: {a} of {n1} failed ({pct(a / n1)}). Others: {b} of {n2} ({pct(b / n2)}).",
                            'Check the station and its fixture before blaming the units.' if dim == 'station'
                            else 'Look at the failing units of this group first.',
                            [key] if key else [], score=20 * (a / n1 - b / n2), dimension=dim, group=worst, p=q))
    return out


def _drift(s: Sample):
    obs = [o for o in s.numeric() if o.run['time']]
    if len(obs) < 20:
        return None
    t0 = obs[0].run['time']
    x = np.array([(o.run['time'] - t0).total_seconds() / 86400 for o in obs])
    y = np.array([o.value for o in obs])
    span = float(x[-1])
    if span < 3 or np.ptp(y) == 0:
        return None
    # Ranks decide whether there is a trend (a few odd readings must not); the line gives its size
    rx, ry = _ranks(x), _ranks(y)
    rho = float(np.corrcoef(rx, ry)[0, 1])
    if abs(rho) >= 1:
        rho = math.copysign(1 - 1e-12, rho)
    p = t_sf2(rho * math.sqrt((len(x) - 2) / (1 - rho * rho)), len(x) - 2)
    slope, start = np.polyfit(x, y, 1)
    residual = float(np.std(y - (slope * x + start), ddof=2))
    return {'t0': t0, 'p': p, 'rho': rho, 'slope': float(slope), 'change': float(slope * span), 'span': span,
            'start': float(start), 'now': float(start + slope * span), 'residual': residual}


def _ranks(a: np.ndarray) -> np.ndarray:
    _, inverse, counts = np.unique(a, return_inverse=True, return_counts=True)
    ends = np.cumsum(counts)
    return ((ends - counts + 1 + ends) / 2)[inverse]


def _drift_findings(samples: dict) -> list:
    found = [(s, d) for s in samples.values() if s.type == 'numeric' for d in (_drift(s),) if d]
    out = []
    for (s, d), q in zip(found, benjamini_hochberg([d['p'] for _, d in found])):
        lo, hi = s.current_limits()
        width = hi - lo if lo is not None and hi is not None and hi > lo else None
        share = abs(d['change']) / width if width else None
        sds = abs(d['change']) / d['residual'] if d['residual'] > 0 else math.inf
        if q > SIGNIFICANCE or abs(d['rho']) < 0.3 or not (sds >= 1 and (share is None or share >= 0.1) or sds >= 3):
            continue
        dec = _stat_decimals(s.decimals, abs(d['change']))
        detail = (f"The average went from {fmt(d['start'], dec)} to {fmt(d['now'], dec)} {s.unit}".rstrip()
                  + f" in {d['span']:.0f} days.")
        limit = hi if d['slope'] > 0 else lo
        days = (limit - d['now']) / d['slope'] if limit is not None and d['slope'] else None
        close = days is not None and 0 <= days <= 2 * d['span']
        if close:
            detail += f" At this rate the average reaches the {'maximum' if d['slope'] > 0 else 'minimum'} in about {days:.0f} days."
        out.append(_finding('drift', 'high' if close or (share or 0) >= 0.25 else 'medium' if share is None or share >= 0.1 else 'info',
                            f"{s.name} drifts {'up' if d['slope'] > 0 else 'down'}", detail,
                            'Check the instrument and the fixture with a reference unit. If they are stable, the units changed.',
                            [s.key], score=(share or 0) * 10 + min(sds, 10), change=d['change'], days=d['span'],
                            days_to_limit=days if close else None, p=q))
    return out


def _capability_findings(samples: dict, stats: dict) -> list:
    out = []
    for key, s in samples.items():
        st = stats[key]
        if s.type != 'numeric' or s.infoonly:
            continue
        lo, hi, n = st['lo'], st['hi'], st['n']
        d = st['stat_decimals']
        if st['ppk'] is not None and n >= MIN_CAPABILITY and st['ppk'] < 1.33:
            side = 'maximum' if lo is None or (hi is not None and hi - st['mean'] < st['mean'] - lo) else 'minimum'
            detail = (f"Ppk is {st['ppk']:.2f} (1.33 or more is the usual goal). The average {fmt(st['mean'], d)} {s.unit}".rstrip()
                      + f" with a standard deviation of {st['sd']:.3g} is close to the {side}.")
            centred = st['pp'] is not None and st['pp'] >= 1.33
            out.append(_finding('capability', 'high' if st['ppk'] < 1.0 else 'medium', f"{s.name} has little margin", detail,
                                (f"The spread is fine (Pp {st['pp']:.2f}): move the average towards {fmt((lo + hi) / 2, d)}, "
                                 'or check that the limits are centred correctly.') if centred
                                else 'Reduce the spread, or check whether the limits are tighter than the requirement.',
                                [key], score=10 * (1.33 - st['ppk']), ppk=st['ppk'], pp=st['pp']))
        elif st['pp'] is not None and st['pp'] >= 5 and st['ppk'] >= 1.67 and n >= 50:
            near = st['mean'] - 6 * st['sd'], st['mean'] + 6 * st['sd']
            out.append(_finding('wide_limits', 'info', f"{s.name}: limits are very wide",
                                f"Normal units use only {pct(1 / st['pp'])} of the limit range, so one that is far from normal "
                                f"still passes. Six standard deviations either side is {fmt(near[0], d)} to {fmt(near[1], d)} {s.unit}".rstrip() + '.',
                                'If the limits do not come from a requirement, consider tighter ones or a warning level.',
                                [key], score=st['pp'], pp=st['pp']))
        # A missing limit counts as 0 when results are evaluated
        implicit = [o for o in s.counted if o.result == 'FAIL' and o.value is not None
                    and ((o.lo is None and o.value < 0) or (o.hi is None and o.lo is not None and o.value > 0 and o.value >= o.lo))]
        if implicit:
            side = 'minimum' if implicit[-1].lo is None else 'maximum'
            out.append(_finding('missing_limit', 'high', f"{s.name} fails because its {side} is not set",
                                f"{len(implicit)} results failed although no {side} is configured: a missing limit counts as 0.",
                                f"Set the {side} of this test in the DUT editor.", [key], score=len(implicit)))
        if n >= 20 and st['sd'] == 0:
            out.append(_finding('constant', 'medium', f"{s.name} always reads the same",
                                f"All {n} results are exactly {fmt(st['mean'], s.decimals)} {s.unit}".rstrip() + '.',
                                'Check that the test really measures. A real reading varies, unless it is a count or is rounded in the code.',
                                [key], score=1))
        if len(s.limits) > 1:
            shown = ', then '.join(f'{fmt(a, s.decimals)} to {fmt(b, s.decimals)}' for a, b in s.limits[-3:])
            out.append(_finding('limits_changed', 'info', f"{s.name}: limits changed in this period",
                                f"{len(s.limits)} sets of limits were used, last: {shown} {s.unit}".rstrip()
                                + '. The statistics use the latest ones.',
                                'Look at the time since the change on its own if the pass rate matters.', [key]))
    return out


def _outlier_findings(samples: dict) -> list:
    out = []
    for s in samples.values():
        values = s.values()
        if s.type != 'numeric' or len(values) < 30:
            continue
        median = float(np.median(values))
        sigma = 1.4826 * float(np.median(np.abs(values - median)))
        if sigma <= 0:
            continue
        odd = [o for o in s.numeric() if o.result == 'PASS' and abs(o.value - median) > 6 * sigma]
        if not odd or len(odd) > max(1, 0.02 * len(values)):
            continue        # many of them: that is the distribution, not outliers
        odd.sort(key=lambda o: -abs(o.value - median))
        d = _stat_decimals(s.decimals, sigma)
        listed = '; '.join(f"{o.run['serial'] if o.run['serial'] not in NO_SERIAL else 'no serial'} "
                           f"(run {o.run['id']}): {fmt(o.value, d)}" for o in odd[:5])
        out.append(_finding('outlier', 'medium', f"{s.name}: {len(odd)} unusual unit{'s' if len(odd) > 1 else ''} passed",
                            f"Typical is {fmt(median, d)} {s.unit}".rstrip() + f". Far from it, but within the limits: {listed}"
                            + (f' and {len(odd) - 5} more' if len(odd) > 5 else '') + '.',
                            'These units pass, but something is different about them: inspect them before they ship.',
                            [s.key], score=min(20, abs(odd[0].value - median) / sigma / 2), runs=[o.run['id'] for o in odd[:50]]))
    return out


def _retest_findings(runs: list, samples: dict, stats: dict) -> list:
    out = []
    for key, s in samples.items():
        history = defaultdict(list)
        for o in s.all:
            if o.run['serial'] not in NO_SERIAL:
                history[(o.run['program'], o.run['unit'])].append(o)
        repeated = [h for h in history.values() if len(h) > 1]
        retested = [h for h in repeated if any(o.result in BAD for o in h[:-1])]
        recovered = sum(h[-1].result == 'PASS' for h in retested)
        if recovered >= 3 and recovered >= 0.3 * len(retested):
            out.append(_finding('flaky', 'high' if recovered >= 10 else 'medium', f"{s.name} often passes when tested again",
                                f"{recovered} of {len(retested)} units that failed it and were tested again then passed.",
                                'If they were not repaired in between, suspect contacts, settling time or limits close to the measurement noise.',
                                [key], score=recovered, recovered=recovered, retested=len(retested)))
        lo, hi = stats[key]['lo'], stats[key]['hi']
        if s.type == 'numeric' and lo is not None and hi is not None and hi > lo:
            steps = [abs(b.value - a.value) for h in repeated for a, b in zip(h, h[1:])
                     if a.value is not None and b.value is not None]
            if len(steps) >= 10:
                # Median based, so that a few repaired units do not count as measurement noise
                noise = 1.4826 * float(np.median(steps)) / math.sqrt(2)
                share = 6 * noise / (hi - lo)
                if share > 0.3:
                    out.append(_finding('repeatability', 'medium', f"{s.name}: the measurement itself varies a lot",
                                        f"Testing the same unit again changes the reading by a standard deviation of {noise:.3g} {s.unit}".rstrip()
                                        + f", which uses {pct(min(share, 1))} of the limit range (below 30 % is the usual goal).",
                                        'Average more readings, wait longer for settling, or improve the contact.',
                                        [key], score=10 * share, share=share, pairs=len(steps)))
    return out


def _process_findings(runs: list, samples: dict, stats: dict, pareto: list) -> list:
    out = []
    failed_units = sum(h[0]['result'] in BAD for h in _histories(runs).values())
    for p in pareto[:3]:
        if p['count'] >= 5 and p['share'] >= 0.3:
            out.append(_finding('top_failure', 'high', f"{p['name']} causes most failures" if p['share'] > 0.5 else f"{p['name']} is a main cause of failures",
                                f"It failed in {p['count']} of the {failed_units} first runs that failed ({pct(p['share'])}).",
                                'Fixing this one test or its cause improves the yield most.', [(p['suite'], p['name'])],
                                score=10 + 10 * p['share'], share=p['share']))
    for key, s in samples.items():
        st = stats[key]
        total = len(s.counted)
        if st['errors'] >= 3 and st['errors'] >= 0.02 * total:
            out.append(_finding('errors', 'medium', f"{s.name} ends in errors",
                                f"{st['errors']} of {total} results ({pct(st['errors'] / total)}) are ERROR: the test could not finish.",
                                'This points at the station or the test code, not at the units. See the run log.', [key],
                                score=20 * st['errors'] / total))
        if s.skipped >= 5 and s.skipped >= 0.2 * (s.skipped + len(s.all)):
            out.append(_finding('skipped', 'info', f"{s.name} is often skipped",
                                f"It was skipped in {s.skipped} of {s.skipped + len(s.all)} runs.",
                                'Make sure units are not shipped without it, or remove it from the program.', [key], score=1))
    return out


def _never_failed_findings(samples: dict, stats: dict, problems: set) -> list:
    out = []
    solid = [k for k, st in stats.items() if k not in problems and not st['infoonly'] and st['units'] >= NEVER_FAILED_UNITS
             and not any(o.result in BAD for o in samples[k].all)
             and (samples[k].type != 'numeric' or (st['ppk'] is not None and st['ppk'] >= 1.67))]
    if solid:
        solid.sort(key=lambda k: -(stats[k]['seconds'] or 0))
        total = sum(st['seconds'] or 0 for st in stats.values())
        spent = sum(stats[k]['seconds'] or 0 for k in solid)
        least = min(stats[k]['units'] for k in solid)
        listed = ', '.join(f"{stats[k]['name']} ({stats[k]['seconds'] or 0:.1f} s)" for k in solid[:6])
        out.append(_finding('never_failed', 'info', f"{len(solid)} test{'s have' if len(solid) > 1 else ' has'} never failed",
                            f"In at least {least} units, with good margin: {listed}"
                            + (f' and {len(solid) - 6} more' if len(solid) > 6 else '') + '.'
                            + (f" Together they take about {spent:.0f} s, {pct(spent / total)} of the test time." if total and spent >= 1 else '')
                            + f" The true failure rate can still be up to {pct(1 - 0.05 ** (1 / least))}.",
                            'Candidates to review, for example to test only a sample of units. These numbers cannot tell '
                            'whether a requirement, a standard or safety calls for the test.', solid, score=spent))
    return out


def _redundancy_findings(samples: dict, stats: dict) -> list:
    """Pairs of tests that tell the same story."""
    numeric = [s for k, s in samples.items() if s.type == 'numeric' and stats[k]['n'] >= 30 and stats[k]['sd']]
    out = []
    if len(numeric) >= 2:
        runs = {}
        for s in numeric:
            for o in s.numeric():
                runs.setdefault(o.run['id'], len(runs))
        x = np.zeros((len(runs), len(numeric)))
        have = np.zeros_like(x)
        for j, s in enumerate(numeric):
            st = stats[(s.suite, s.name)]
            for o in s.numeric():
                x[runs[o.run['id']], j] = (o.value - st['mean']) / st['sd']
                have[runs[o.run['id']], j] = 1
        n = have.T @ have
        sx, sxx, sxy = x.T @ have, (x * x).T @ have, x.T @ x
        with np.errstate(divide='ignore', invalid='ignore'):
            cov = sxy - sx * sx.T / n
            r = cov / np.sqrt((sxx - sx * sx / n) * (sxx.T - sx.T * sx.T / n))
        pairs = [(abs(r[i, j]), i, j) for i in range(len(numeric)) for j in range(i + 1, len(numeric))
                 if n[i, j] >= 30 and np.isfinite(r[i, j]) and abs(r[i, j]) >= 0.95]
        for strength, i, j in sorted(pairs, reverse=True)[:10]:
            a, b = numeric[i], numeric[j]
            out.append(_finding('redundant', 'info', f"{a.name} and {b.name} measure the same thing",
                                f"Across {int(n[i, j])} units one predicts the other almost exactly (correlation {r[i, j]:.3f}).",
                                'One of them may be enough. Keep both if they check different failure modes.',
                                [a.key, b.key], score=strength, correlation=float(r[i, j])))
    # A test whose failures always come together with those of an earlier test
    failed = {k: {o.run['id'] for o in s.all if o.result in BAD} for k, s in samples.items()}
    order = {k: i for i, k in enumerate(samples)}
    done = {frozenset((tuple(f['tests'][0]), tuple(f['tests'][1]))) for f in out}
    for b, fb in failed.items():
        if len(fb) < 5:
            continue
        for a, fa in failed.items():
            if a != b and order[a] < order[b] and fb <= fa and frozenset((a, b)) not in done:
                out.append(_finding('covered', 'info', f"{samples[b].name} never fails on its own",
                                    f"In all {len(fb)} runs where it failed, {samples[a].name} had failed too.",
                                    'It may add no information, or it may only be a consequence of the first failure.',
                                    [b, a], score=0.5))
                break
    return out


def find_all(runs: list, samples: dict, stats: dict, pareto: list, dims: list, prefix: int = 0) -> list:
    drifts = _drift_findings(samples)
    drifting = {tuple(f['tests'][0]) for f in drifts}
    found = (drifts + _group_findings(samples, runs, dims, prefix, drifting) + _capability_findings(samples, stats) + _outlier_findings(samples)
             + _retest_findings(runs, samples, stats) + _process_findings(runs, samples, stats, pareto)
             + _redundancy_findings(samples, stats))
    # A test with an open problem is not a candidate for less testing
    problems = {tuple(t) for f in found if f['severity'] != 'info' for t in f['tests']}
    found += _never_failed_findings(samples, stats, problems)
    found.sort(key=lambda f: (SEVERITIES.index(f['severity']), -f['score'], f['title']))
    return found


# ── results for the page, the API and the reports ─────────────────────────────

def notes_for(runs: list, samples: dict, dims: list, query: AnalysisQuery, truncated: str = '') -> list:
    """What the reader has to know about the data behind the numbers."""
    notes = []
    if truncated:
        notes.append(f'There are too many results for one analysis. Only runs since {truncated} are included.')
    missing = sum(r['serial'] in NO_SERIAL for r in runs)
    if missing:
        notes.append(f'{missing} of {len(runs)} runs have no serial number. Each counts as a separate unit, '
                     'so retests of those units cannot be recognised.')
    modified = sum(r['modified'] for r in runs)
    if modified:
        notes.append(f'{modified} runs used a program that was modified on the dashboard. Their measurements are included, '
                     'but not their yield unless they failed.')
    units = len({r['unit'] for r in runs})
    if runs and units < 30:
        notes.append(f'Only {units} units: most findings need at least 20 to 30.')
    if runs and not any(d.startswith('meta:') or d == 'serial' for d in dims):
        notes.append('No batch information was found. To compare batches, enter how many characters of the serial number '
                     'identify the batch, or record it with RunMetadata().set("batch", ...).')
    return notes


def analyse(run_rows: list, result_rows: list, query: AnalysisQuery, truncated: str = '') -> dict:
    runs = prepare_runs(run_rows)
    samples = build_samples(runs, result_rows, query.mode)
    stats = {k: test_stats(s) for k, s in samples.items()}
    pareto = failure_pareto(runs, samples)
    dims = comparison_dimensions(runs, query.serial_prefix)
    return {
        'query': vars(query).copy(), 'group_label': group_label(query.group_by),
        'yield': yield_stats(runs, query.group_by, query.serial_prefix),
        'tests': list(stats.values()), 'pareto': pareto,
        'findings': find_all(runs, samples, stats, pareto, dims, query.serial_prefix),
        'compared': [group_label(d) for d in dims],
        'notes': notes_for(runs, samples, dims, query, truncated),
    }


MAX_POINTS = 1500
MAX_ROWS = 1000


def test_detail(run_rows: list, result_rows: list, query: AnalysisQuery) -> dict | None:
    """Everything about one test; *result_rows* holds only its results."""
    runs = prepare_runs(run_rows)
    samples = build_samples(runs, result_rows, query.mode)
    if not samples:
        return None
    return sample_detail(next(iter(samples.values())), query)


def curves(rows: list, runs: dict, points: int = 300) -> dict:
    """2D results, newest first, thinned out to *points* each, with the latest limits."""
    out, limits = [], {}
    for row in rows:
        try:
            value, tol = pyjson5.loads(row['value']), pyjson5.loads(row['tolerance'] or '{}')
            x, y = list(value['x']), list(value['y'])
        except Exception:
            continue
        n = min(len(x), len(y))
        step = max(1, math.ceil(n / points))
        run = runs.get(row['run_id'], {})
        out.append({'run_id': row['run_id'], 'serial': run.get('serial', ''), 'result': row['result'],
                    'points': [{'x': x[i], 'y': y[i]} for i in range(0, n, step)]})
        if not limits and x:
            for name in ('min', 'max'):
                t = tol.get(name, 0) if isinstance(tol, dict) else 0
                if isinstance(t, dict):
                    limits[name] = [{'x': a, 'y': b} for a, b in zip(t.get('x', []), t.get('y', []))]
                else:
                    limits[name] = [{'x': min(x), 'y': t}, {'x': max(x), 'y': t}]
            try:
                limits['x_unit'] = json.loads(row['display'] or '{}').get('x_unit') or ''
            except ValueError:
                limits['x_unit'] = ''
    return {'curves': out, 'limits': limits}


def sample_detail(s: Sample, query: AnalysisQuery) -> dict:
    stats = test_stats(s)
    stats['seconds'] = None         # needs the neighbouring results; the overview has it
    obs = s.numeric()
    keep = obs
    if len(obs) > MAX_POINTS:       # thin out the middle, never the failures and extremes
        order = sorted(range(len(obs)), key=lambda i: obs[i].value)
        must = set(order[:50] + order[-50:]) | {i for i, o in enumerate(obs) if o.result == 'FAIL'}
        step = math.ceil(len(obs) / (MAX_POINTS - 100))
        keep = [o for i, o in enumerate(obs) if i in must or i % step == 0]
    rows = [{'run_id': o.run['id'], 'time': o.run['start_date'], 'serial': o.run['serial'], 'station': o.run['station'],
             'program': o.run['program'], 'operator': o.run['operator'], 'group': group_value(o.run, query.group_by, query.serial_prefix),
             'value': o.value, 'result': o.result} for o in reversed(s.counted)]
    return {
        'stats': stats, 'group_label': group_label(query.group_by), 'histogram': histogram(s.values()),
        'points': [{'t': o.run['start_date'], 'v': o.value, 'run_id': o.run['id'], 'serial': o.run['serial'],
                    'result': o.result} for o in keep],
        'points_total': len(obs), 'groups': group_stats(s, query.group_by, query.serial_prefix),
        'rows': rows[:MAX_ROWS], 'rows_total': len(rows),
    }
