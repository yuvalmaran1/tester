"""PDF and HTML report of a statistical analysis (``tester.Analysis``).

Both formats show the same content; each chart is one reportlab drawing, placed in the PDF
as it is and in the HTML as inline SVG whose colours follow the light/dark theme.
"""
from __future__ import annotations

import base64
import math
import re
from datetime import datetime
from html import escape

from reportlab.graphics import renderSVG
from reportlab.graphics.shapes import Circle, Drawing, Line, PolyLine, Rect, String
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_RIGHT
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.platypus import KeepTogether, Paragraph, Spacer, Table, TableStyle

from .Analysis import fmt, parse_time, pct
from .TestProgram import run_kind_label
from .TestReport import TestReport
from .pdf_page import PdfPage, pdf_text

INK, MUTED, GRID, AXIS = '#172033', '#64748b', '#e2e8f0', '#c2c9d6'
SERIES, SOFT, FAIL, SURFACE = '#4f46e5', '#c7d2fe', '#dc2626', '#ffffff'
#: chart colour → CSS variable in the HTML report
CSS_COLORS = {INK: '--text', MUTED: '--muted', GRID: '--border-soft', AXIS: '--border', SERIES: '--chart-series',
              SOFT: '--chart-soft', FAIL: '--chart-fail', SURFACE: '--surface'}
SEVERITY = {'high': ('High', '#b91c1c', '#fef2f2'), 'medium': ('Medium', '#b45309', '#fffbeb'),
            'info': ('Info', '#1d4ed8', '#eff6ff')}
CSS = """
:root{--chart-series:#4f46e5;--chart-soft:#c7d2fe;--chart-fail:#dc2626;--sev-high:#b91c1c;--sev-medium:#b45309;--sev-info:#1d4ed8}
html[data-theme="dark"]{--chart-series:#818cf8;--chart-soft:#3d4470;--chart-fail:#f87171;--sev-high:#f87171;--sev-medium:#fbbf24;--sev-info:#60a5fa;--muted:#94a3b8}
.finding{border-left:3px solid var(--sev);padding:.25rem 0 .25rem 1rem;margin-bottom:1.1rem}
.finding h3{font-size:.95rem;font-weight:700}
.finding p{font-size:.86rem;color:var(--text-body);max-width:75ch}
.finding .action{color:var(--muted)}
.sev{display:inline-block;font-size:.68rem;font-weight:700;color:var(--sev);margin-right:.5rem;text-transform:uppercase}
.charts{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,430px),1fr));gap:1.5rem}
.chart h4{font-size:.82rem;font-weight:700;margin-bottom:.35rem}
.chart svg{width:100%;height:auto;display:block}
.num{text-align:right!important;font-variant-numeric:tabular-nums;white-space:nowrap}
.test h2{font-size:1.05rem;margin-bottom:.15rem}.test .sub{font-size:.82rem;color:var(--muted);margin-bottom:1rem}
.notes li{margin:.3rem 0 .3rem 1.1rem;font-size:.86rem;color:var(--text-body)}
.test,.finding,.chart{break-inside:avoid}
"""


# ── charts ────────────────────────────────────────────────────────────────────

def _c(hex_color):
    return colors.HexColor(hex_color)


def ticks(lo: float, hi: float, count: int = 5) -> list:
    """Round numbers inside [lo, hi]."""
    if not hi > lo:
        return [lo]
    raw = (hi - lo) / count
    mag = 10 ** math.floor(math.log10(raw))
    step = next(m * mag for m in (1, 2, 2.5, 5, 10) if m * mag >= raw * 0.999)
    first = math.ceil(lo / step - 1e-9)
    return [i * step for i in range(first, math.floor(hi / step + 1e-9) + 1)]


def _tick_text(v, step) -> str:
    digits = max(0, -math.floor(math.log10(step) + 1e-9)) if step else 3
    if step and round(step * 10 ** digits) != round(step * 10 ** digits, 6):
        digits += 1
    return f'{v + 0:.{min(digits, 9)}f}'


def value_range(lo_data, hi_data, limits, margin=0.06) -> tuple:
    """Axis range showing the data and those limits that are close enough to keep it readable."""
    span = hi_data - lo_data or abs(hi_data) * 0.02 or 1.0
    lo, hi, shown = lo_data, hi_data, []
    for limit in limits:
        if limit is not None and lo_data - 6 * span <= limit <= hi_data + 6 * span:
            lo, hi = min(lo, limit), max(hi, limit)
            shown.append(limit)
    pad = (hi - lo or span) * margin
    return lo - pad, hi + pad, shown


class Chart:
    """A drawing with a plot area, value scales and axes."""

    def __init__(self, width, height, x_range, y_range, left=30, right=8, top=8, bottom=20):
        TestReport._register_pdf_fonts()
        self.d = Drawing(width, height)
        self.x0, self.y0 = left, bottom
        self.w, self.h = width - left - right, height - top - bottom
        self.xr, self.yr = x_range, y_range

    def x(self, v):
        return self.x0 + (v - self.xr[0]) / (self.xr[1] - self.xr[0]) * self.w

    def y(self, v):
        return self.y0 + (v - self.yr[0]) / (self.yr[1] - self.yr[0]) * self.h

    def text(self, x, y, s, anchor='middle', color=MUTED, size=6.6, bold=False):
        self.d.add(String(x, y, pdf_text(s), textAnchor=anchor, fontSize=size, fillColor=_c(color),
                          fontName=TestReport.PDF_FONT_BOLD if bold else TestReport.PDF_FONT))

    def line(self, x1, y1, x2, y2, color=AXIS, width=0.6, dash=None):
        self.d.add(Line(x1, y1, x2, y2, strokeColor=_c(color), strokeWidth=width, strokeDashArray=dash))

    def y_axis(self, values=None, label=None):
        values = ticks(*self.yr, 4) if values is None else values
        step = values[1] - values[0] if len(values) > 1 else 0
        for v in values:
            self.line(self.x0, self.y(v), self.x0 + self.w, self.y(v), GRID, 0.5)
            self.text(self.x0 - 4, self.y(v) - 2.3, label(v) if label else _tick_text(v, step), 'end')

    def x_axis(self, values=None, label=None):
        values = ticks(*self.xr, 5) if values is None else values
        step = values[1] - values[0] if len(values) > 1 else 0
        self.line(self.x0, self.y0, self.x0 + self.w, self.y0)
        for v in values:
            self.text(self.x(v), self.y0 - 9, label(v) if label else _tick_text(v, step))

    def limit(self, v, name, decimals, horizontal=False):
        label = f'{name} {fmt(v, decimals)}'
        if horizontal:
            self.line(self.x0, self.y(v), self.x0 + self.w, self.y(v), MUTED, 1.0, [5, 3])
            self.text(self.x0 + self.w, self.y(v) + (2.5 if name == 'max' else -7.5), label, 'end', INK)
        else:
            self.line(self.x(v), self.y0, self.x(v), self.y0 + self.h, MUTED, 1.0, [5, 3])
            self.text(self.x(v), self.y0 + self.h + 2.5, label, 'middle', INK)


def _limits(st) -> list:
    return [(v, n) for v, n in ((st['lo'], 'min'), (st['hi'], 'max')) if v is not None]


def histogram_chart(detail, width=250, height=130):
    bins, st = detail['histogram'], detail['stats']
    if not bins:
        return None
    lo, hi, shown = value_range(bins[0]['x0'], bins[-1]['x1'], (st['lo'], st['hi']))
    top = max(b['count'] for b in bins)
    c = Chart(width, height, (lo, hi), (0, top * 1.05), top=14, bottom=28)
    c.y_axis([t for t in ticks(0, top, 4) if t == int(t)], lambda v: f'{v:.0f}')
    for b in bins:
        if b['count']:
            x1, x2 = c.x(b['x0']), c.x(b['x1'])
            if x2 - x1 < 1.2:
                x1, x2 = (x1 + x2) / 2 - 1, (x1 + x2) / 2 + 1
            c.d.add(Rect(x1 + 0.3, c.y0, max(0.8, x2 - x1 - 0.6), c.y(b['count']) - c.y0,
                         fillColor=_c(SERIES), strokeColor=None))
    for v, name in _limits(st):
        if v in shown:
            c.limit(v, name, st['decimals'])
    c.x_axis()
    c.text(c.x0 + c.w / 2, 4, f"{st['name']} [{st['unit']}]" if st['unit'] else st['name'])
    return c.d


def time_chart(detail, width=250, height=130):
    points, st = [(parse_time(p['t']), p) for p in detail['points']], detail['stats']
    points = [(t.timestamp(), p) for t, p in points if t]
    if len(points) < 2 or points[0][0] == points[-1][0]:
        return None
    values = [p['v'] for _, p in points]
    lo, hi, shown = value_range(min(values), max(values), (st['lo'], st['hi']), 0.1)
    pad = (points[-1][0] - points[0][0]) * 0.02
    c = Chart(width, height, (points[0][0] - pad, points[-1][0] + pad), (lo, hi), left=36, bottom=18)
    c.y_axis()
    for v, name in _limits(st):
        if v in shown:
            c.limit(v, name, st['decimals'], horizontal=True)
    step = max(1, len(points) // 400)
    for i, (t, p) in enumerate(points):
        bad = p['result'] == 'FAIL'
        if bad or i % step == 0:
            c.d.add(Circle(c.x(t), c.y(p['v']), 1.9 if bad else 1.3, fillColor=_c(FAIL if bad else SERIES), strokeColor=None))
    marks = [points[0][0] + (points[-1][0] - points[0][0]) * f for f in (0.05, 0.35, 0.65, 0.95)]
    c.x_axis(marks, lambda v: datetime.fromtimestamp(v).strftime('%d %b %Y' if marks[-1] - marks[0] > 2e7 else '%d %b'))
    return c.d


def group_chart(detail, width=250):
    """Mean of each group, on the range that holds 90 % of its readings."""
    groups, st = [g for g in detail['groups'] if g['n']][-16:], detail['stats']
    if len(groups) < 2:
        return None
    lo, hi, shown = value_range(min(g['p5'] for g in groups), max(g['p95'] for g in groups), (st['lo'], st['hi']))
    left = min(90, max(stringWidth(pdf_text(_short(g['group'], 20)), TestReport.PDF_FONT, 6.6) for g in groups) + 8)
    c = Chart(width, 14 * len(groups) + 44, (lo, hi), (len(groups), 0), left=left, top=14, bottom=28)
    for v in ticks(lo, hi, 5):
        c.line(c.x(v), c.y0, c.x(v), c.y0 + c.h, GRID, 0.5)
    for v, name in _limits(st):
        if v in shown:
            c.limit(v, name, st['decimals'])
    for i, g in enumerate(groups):
        y = c.y(i + 0.5)
        c.text(c.x0 - 5, y - 2.3, _short(g['group'], 20), 'end', INK)
        c.line(c.x(g['p5']), y, c.x(g['p95']), y, SOFT, 5)
        c.d.add(Circle(c.x(g['mean']), y, 2.8, fillColor=_c(SERIES), strokeColor=_c(SURFACE), strokeWidth=1))
    c.x_axis()
    c.text(c.x0 + c.w / 2, 4, 'Dot: average. Bar: range of 90 % of the readings.')
    return c.d


def yield_chart(y, width=250, height=130):
    trend = [g for g in y['trend'] if g['units']]
    if len(trend) < 2:
        return None
    low = min(g['first_pass_yield'] for g in trend)
    base = max(0.0, math.floor((low - 0.02) * 10) / 10)
    c = Chart(width, height, (0, len(trend)), (base, 1.0), left=34, bottom=18, top=12)
    c.y_axis(ticks(base, 1.0, 4), lambda v: f'{v * 100:.0f} %')
    pts = [(c.x(i + 0.5), c.y(g['first_pass_yield'])) for i, g in enumerate(trend)]
    c.d.add(PolyLine([v for p in pts for v in p], strokeColor=_c(SERIES), strokeWidth=1.6, strokeLineJoin=1))
    for x, yy in pts:
        c.d.add(Circle(x, yy, 2.4, fillColor=_c(SERIES), strokeColor=_c(SURFACE), strokeWidth=1))
    every = max(1, math.ceil(len(trend) / 6))
    c.x_axis([i + 0.5 for i in range(0, len(trend), every)], lambda v: trend[int(v)]['group'])
    return c.d


def pareto_chart(pareto, width=250):
    items = pareto[:10]
    if not items:
        return None
    left = min(110, max(stringWidth(pdf_text(_short(p['name'], 24)), TestReport.PDF_FONT, 6.6) for p in items) + 8)
    c = Chart(width, 14 * len(items) + 12, (0, max(p['count'] for p in items)), (len(items), 0), left=left, right=60, bottom=6, top=4)
    for i, p in enumerate(items):
        y = c.y(i + 0.5)
        c.text(c.x0 - 5, y - 2.3, _short(p['name'], 24), 'end', INK)
        c.d.add(Rect(c.x0, y - 4, max(1, c.x(p['count']) - c.x0), 8, fillColor=_c(SERIES), strokeColor=None))
        c.text(c.x(p['count']) + 4, y - 2.3, f"{p['count']} ({pct(p['share'])})", 'start', INK)
    c.line(c.x0, c.y0, c.x0, c.y0 + c.h)
    return c.d


def _short(text, n) -> str:
    text = str(text)
    return text if len(text) <= n else text[:n - 3] + '...'


def _css_rgb(hex_color) -> str:
    v = _c(hex_color)
    return 'rgb(%d%%,%d%%,%d%%)' % (v.red * 100, v.green * 100, v.blue * 100)     # as renderSVG writes it


_svg_count = 0


def to_svg(drawing, label: str) -> str:
    global _svg_count
    _svg_count += 1
    svg = renderSVG.drawToString(drawing)
    svg = svg[svg.index('<svg'):]
    svg = re.sub(r'<title>.*?</title>|<desc>.*?</desc>', '', svg, flags=re.S)
    svg = re.sub(r'\bid="group"', '', svg).replace('id="clip"', f'id="clip{_svg_count}"').replace('#clip)', f'#clip{_svg_count})')
    svg = svg.replace('font-family: VeraSans-Bold', "font-weight:700;font-family:'Vera Sans'") \
             .replace('font-family: VeraSans', "font-family:'Vera Sans'")
    svg = re.sub(r'(<path d="M [^"L]*L [^"L]*) Z"', r'\1"', svg)     # a closed line would hide its dashes
    for color, var in CSS_COLORS.items():
        svg = svg.replace(_css_rgb(color), f'var({var})')
    return svg.replace('<svg ', f'<svg role="img" aria-label="{escape(label, quote=True)}" ', 1)


# ── content shared by both formats ────────────────────────────────────────────

class AnalysisReport:
    TITLE = 'Test Analysis Report'

    def __init__(self, analysis: dict, details: list, station: dict, single: bool = False):
        self.a, self.details, self.single = analysis, details, single
        demo = station.get('demo_mode') or analysis['query']['demo']
        self.station = {**station, 'demo_mode': demo}
        self.generated = datetime.now().strftime('%d %b %Y, %H:%M')
        q = analysis['query']
        self.period = f"{q['start'] or 'First run'} to {q['end'] or datetime.now().strftime('%Y-%m-%d')}"

    def selection_rows(self) -> list:
        q, y = self.a['query'], self.a['yield']
        return [('DUT', q['dut'] or '-'), ('Period', self.period),
                ('Programs', ', '.join(q['programs']) or 'All'), ('Stations', ', '.join(q['stations']) or 'All'),
                ('Run kinds', ', '.join(run_kind_label(k) for k in q['kinds'])),
                ('Counted', 'First result of each unit' if q['mode'] == 'first' else 'All results, retests included'),
                ('Compared by', self.a['group_label']), ('Runs', f"{y['runs']} ({y['units']} finished units)"),
                ('Demo runs', 'Included' if q['demo'] else 'Left out'),
                ('Generated by', f"Station {self.station.get('station_id') or '-'}, "
                                 f"{self.station.get('tester') or ''} {self.station.get('tester_sw_revision') or ''}".strip())]

    def kpis(self) -> list:
        y = self.a['yield']
        high = sum(f['severity'] == 'high' for f in self.a['findings'])

        def p(v):
            return pct(v) if v is not None else '-'
        return [(p(y['first_pass_yield']), 'First-pass yield'), (p(y['final_yield']), 'Final yield'),
                (str(y['units']), 'Units'), (str(y['retested']), 'Units retested'),
                (_duration(y['median_seconds']), 'Typical run time'),
                (f"{len(self.a['findings'])}", f'Findings ({high} high)')]

    TEST_HEAD = ['Test', 'Units', 'Fail', 'Min limit', 'Average', 'Max limit', 'Std dev', 'Ppk', 'Time']

    def test_rows(self) -> list:
        rows, suite = [], None
        for t in self.a['tests']:
            if t['suite'] != suite:
                suite = t['suite']
                rows.append(suite or 'No suite')
            d = t['stat_decimals']
            unit = f" {t['unit']}" if t['unit'] else ''
            rows.append([t['name'], str(t['units']), '-' if t['fail_rate'] is None else pct(t['fail_rate']),
                         fmt(t['lo'], t['decimals']), fmt(t['mean'], d) + (unit if t['mean'] is not None else ''),
                         fmt(t['hi'], t['decimals']), '-' if t['sd'] is None else f"{t['sd']:.3g}",
                         '-' if t['ppk'] is None else f"{t['ppk']:.2f}",
                         '-' if t['seconds'] is None else f"{t['seconds']:.1f} s"])
        return rows

    def group_head(self, detail):
        head = [self.a['group_label'], 'Results', 'Fail', 'Average', 'Std dev', 'Lowest', 'Highest', 'Ppk']
        return head if detail['stats']['n'] else head[:3]

    @staticmethod
    def group_rows(detail) -> list:
        d = detail['stats']['stat_decimals']
        columns = 8 if detail['stats']['n'] else 3
        return [[g['group'], str(g['results']), '-' if g['fail_rate'] is None else pct(g['fail_rate']), fmt(g['mean'], d),
                 '-' if g['sd'] is None else f"{g['sd']:.3g}", fmt(g['min'], d), fmt(g['max'], d),
                 '-' if g['ppk'] is None else f"{g['ppk']:.2f}"][:columns] for g in detail['groups'][-30:]]

    @property
    def yield_head(self):
        return [self.a['group_label'], 'Units', 'First-pass yield', '95 % range', 'Final yield', 'Retested']

    def yield_rows(self) -> list:
        return [[g['group'], str(g['units']), pct(g['first_pass_yield']),
                 f"{pct(g['first_pass_ci'][0])} to {pct(g['first_pass_ci'][1])}", pct(g['final_yield']), str(g['retested'])]
                for g in self.a['yield']['groups'] if g['units']]

    def detail_text(self, detail) -> str:
        s = detail['stats']
        if not s['n']:
            return f"{s['results']} results, {s['failed'] + s['errors']} failed"
        d, unit = s['stat_decimals'], f" {s['unit']}" if s['unit'] else ''
        text = f"{s['n']} readings, average {fmt(s['mean'], d)}{unit}, standard deviation {s['sd']:.3g}"
        text += f", lowest {fmt(s['min'], d)}, highest {fmt(s['max'], d)}"
        if s['ppk'] is not None:
            text += f", Ppk {s['ppk']:.2f} (at least {s['ppk_low']:.2f} with 95 % confidence)"
        return text

    METHOD = [
        'Units are recognised by their serial number. A unit counts once per program for the yield: its first finished run '
        'for the first-pass yield, its last one for the final yield. Aborted runs are left out.',
        'Ppk compares the distance from the average to the nearest limit with three standard deviations, using the total '
        'spread over the whole period. It assumes readings that are roughly normally distributed.',
        'Differences between groups are reported only when chance is an unlikely explanation (1 % false discovery rate over '
        'all comparisons: Welch ANOVA for averages, Brown-Forsythe type test for spread, Fisher exact test for failures) '
        'and when they are large enough to matter.',
        'A finding is a hint where to look, not proof of a cause. Groups can differ in more than one way at the same time.',
        'With automatic retries, only the last attempt of a test is stored. 2D results are counted as passed or failed; '
        'their curves are not analysed.',
    ]

    def charts(self, detail) -> list:
        what = detail['stats']['name']
        out = [('Distribution', histogram_chart(detail), f'Histogram of {what}'),
               ('Readings over time (failed ones in red)' if any(p['result'] == 'FAIL' for p in detail['points'])
                else 'Readings over time', time_chart(detail), f'{what} over time'),
               (f"By {self.a['group_label']}", group_chart(detail), f"{what} by {self.a['group_label']}")]
        return [c for c in out if c[1] is not None]

    def overview_charts(self) -> list:
        y = self.a['yield']
        out = [(f"First-pass yield by {y['trend_by']}", yield_chart(y), 'First-pass yield over time'),
               ('Tests that fail in first runs (share of failed runs)', pareto_chart(self.a['pareto']), 'Failures by test')]
        return [c for c in out if c[1] is not None]

    # ── HTML ──────────────────────────────────────────────────────────────────

    def html(self) -> str:
        st, a = self.station, self.a
        company = st.get('company_name') or ''
        e = escape
        chrome = TestReport.__new__(TestReport)     # only its page furniture is used, there is no run
        logo = chrome._company_logo_html(st.get('company_logo') or '', company)
        favicon = base64.b64encode(TestReport.LOGO_SVG.encode()).decode()
        cls = ' &nbsp;|&nbsp; '.join(f'{label}: {e(str(st[k]))}' for label, k in (
            ('Security Classification', 'security_classification'), ('Corporate Classification', 'corporate_classification')) if st.get(k))

        def table(head, rows, right_from=1):
            def cell(i, v, tag):
                return f'<{tag}{" class=num" if i >= right_from else ""}>{e(str(v))}</{tag}>'
            body = ''.join(f'<tr class="suite-group-row"><td colspan="{len(head)}">{e(r)}</td></tr>' if isinstance(r, str)
                           else f"<tr>{''.join(cell(i, v, 'td') for i, v in enumerate(r))}</tr>" for r in rows)
            return (f"<div class='table-wrapper'><table><thead><tr>{''.join(cell(i, v, 'th') for i, v in enumerate(head))}"
                    f'</tr></thead><tbody>{body}</tbody></table></div>')

        def charts(items):
            inner = ''.join(f'<div class="chart"><h4>{e(t)}</h4>{to_svg(d, label)}</div>' for t, d, label in items)
            return f'<div class="charts">{inner}</div>' if inner else ''

        def card(title, body):
            return f'<div class="card"><div class="card-title">{e(title)}</div>{body}</div>\n' if body else ''

        rows = self.selection_rows()
        info = ''.join('<div>' + ''.join(f'<div class="info-item"><span class="info-label">{e(k)}</span>'
                                         f'<span class="info-value">{e(v)}</span></div>' for k, v in part) + '</div>'
                       for part in (rows[:5], rows[5:]))
        findings = ''.join(
            f'<div class="finding" style="--sev:var(--sev-{f["severity"]})">'
            f'<h3><span class="sev">{SEVERITY[f["severity"]][0]}</span>{e(f["title"])}</h3>'
            f'<p>{e(f["detail"])}</p><p class="action">{e(f["action"])}</p></div>' for f in a['findings'])
        notes = ''.join(f'<li>{e(n)}</li>' for n in a['notes'])
        details = ''.join(f"<div class='card test'><h2>{e(d['stats']['name'])}</h2><p class='sub'>{e(d['stats']['suite'])}. "
                          f"{e(self.detail_text(d))}</p>{charts(self.charts(d))}"
                          + (f"<div style='margin-top:1rem'>{table(self.group_head(d), self.group_rows(d))}</div>" if len(d['groups']) > 1 else '')
                          + '</div>\n' for d in self.details)
        demo = ('<div class="demo-watermark" aria-hidden="true"><div class="demo-watermark-text"><div class="demo-watermark-main">DEMO</div>'
                '<div class="demo-watermark-sub">SIMULATED DATA</div></div></div>') if st.get('demo_mode') else ''
        subtitle = self.TITLE + (f" &middot; Form Version {e(str(st['report_form_version']))}" if st.get('report_form_version') else '')
        yields = '' if self.single else (
            card('Yield', charts(self.overview_charts()))
            + (card(f"Yield by {a['group_label']}", table(self.yield_head, self.yield_rows())) if len(self.yield_rows()) > 1 else ''))
        title = f"Test Analysis - {a['query']['dut']}"
        return (
            f'<!DOCTYPE html>\n<html lang="en" data-theme="{TestReport.DEFAULT_THEME}">\n<head>\n<title>{e(title)}</title>\n'
            '<meta charset="utf-8">\n<meta name="viewport" content="width=device-width, initial-scale=1">\n'
            f'<link rel="icon" type="image/svg+xml" href="data:image/svg+xml;base64,{favicon}">\n'
            f'<style>{TestReport._get_css()}{CSS}</style>\n</head>\n<body>\n{demo}'
            + (f'<div class="classification-bar">{cls}</div>\n' if cls else '') +
            f'<div class="header"><div class="header-inner"><div class="header-brand">{logo}<div class="header-title">'
            + (f'<div class="company-name">{e(company)}</div>' if company else '') +
            f"<h1>{e(a['query']['dut'] or '-')}</h1><p>{subtitle}</p></div></div>"
            f'<div class="header-meta"><div class="meta-item"><strong>Period</strong>{e(self.period)}</div>'
            f'<div class="meta-item"><strong>Generated</strong>{e(self.generated)}</div>{TestReport._theme_toggle_html()}</div>'
            '</div></div>\n<div class="container">\n<div class="stats-grid">'
            + ''.join(f'<div class="stat-card"><div class="stat-number">{e(v)}</div><div class="stat-label">{e(k)}</div></div>'
                      for v, k in self.kpis())
            + '</div>\n' + card('Selection', f'<div class="two-col" style="margin:0">{info}</div>')
            + card('About this data', f'<ul class="notes">{notes}</ul>' if notes else '')
            + card('Findings', findings or '<p>Nothing stands out in this selection.</p>') + yields
            + card('Tests', table(self.TEST_HEAD, self.test_rows())) + details + self._omitted_html()
            + card('How this was calculated', f"<ul class='notes'>{''.join(f'<li>{e(m)}</li>' for m in self.METHOD)}</ul>")
            + (f"<div class='report-footer'>{e(str(st['report_footer']))}</div>\n" if st.get('report_footer') else '')
            + f'</div>\n{TestReport._theme_script_html()}\n</body>\n</html>')

    def omitted_text(self) -> str:
        n = self.a.get('omitted') or 0
        return (f'{n} more tests with findings are not shown in detail. Open them on the Analysis page, or make a report of one test.'
                if n else '')

    def _omitted_html(self) -> str:
        return f'<div class="card"><p>{escape(self.omitted_text())}</p></div>' if self.omitted_text() else ''

    # ── PDF ───────────────────────────────────────────────────────────────────

    def pdf(self) -> bytes:
        page = PdfPage(self.station, self.TITLE, f'PERIOD: {self.period}  |  {self.generated}', self.station.get('company_name') or '')
        width = page.CONTENT_WIDTH - 12     # the text frame has 6 pt padding on each side
        body = ParagraphStyle('AnB', fontName=page.font, fontSize=8, leading=10.4, textColor=_c('#334155'))
        muted = ParagraphStyle('AnM', parent=body, textColor=_c(MUTED))
        small = ParagraphStyle('AnS', parent=body, fontSize=7.2, leading=9)
        number = ParagraphStyle('AnN', parent=small, alignment=TA_RIGHT)
        head = ParagraphStyle('AnTH', parent=small, fontName=page.bold, textColor=colors.white)
        head_n = ParagraphStyle('AnTHN', parent=head, alignment=TA_RIGHT)
        section = ParagraphStyle('AnH', parent=body, fontName=page.bold, fontSize=10, leading=12.5, textColor=_c(SERIES),
                                 spaceBefore=5 * mm, spaceAfter=2 * mm, keepWithNext=1)
        sub = ParagraphStyle('AnH2', parent=body, fontName=page.bold, fontSize=9.2, leading=11.5, textColor=_c(INK))
        cap = ParagraphStyle('AnCap', parent=small, fontName=page.bold, textColor=_c(INK))

        def P(t, style=body):
            return Paragraph(escape(pdf_text(t)), style)

        def table(header, rows, widths):
            data, style = [[P(h, head if i == 0 else head_n) for i, h in enumerate(header)]], [
                ('BACKGROUND', (0, 0), (-1, 0), _c('#1e293b')), ('LINEBELOW', (0, 1), (-1, -1), 0.3, _c('#dbe3ef')),
                ('BOX', (0, 0), (-1, -1), 0.4, _c('#dbe3ef')), ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
                ('TOPPADDING', (0, 0), (-1, -1), 1 * mm), ('BOTTOMPADDING', (0, 0), (-1, -1), 1 * mm),
                ('LEFTPADDING', (0, 0), (-1, -1), 1.6 * mm), ('RIGHTPADDING', (0, 0), (-1, -1), 1.6 * mm)]
            for r in rows:
                if isinstance(r, str):
                    style += [('SPAN', (0, len(data)), (-1, len(data))), ('BACKGROUND', (0, len(data)), (-1, len(data)), _c('#eef2ff'))]
                    data.append([P(r, cap)] + [''] * (len(header) - 1))
                else:
                    data.append([P(v, small if i == 0 else number) for i, v in enumerate(r)])
            total = sum(widths)
            return Table(data, colWidths=[w / total * width for w in widths], repeatRows=1, style=TableStyle(style))

        def chart_grid(items):
            cells = [[P(t, cap), Spacer(1, 1 * mm), d] for t, d, _ in items]
            rows = [cells[i:i + 2] + [''] * (2 - len(cells[i:i + 2])) for i in range(0, len(cells), 2)]
            return Table(rows, colWidths=[width / 2] * 2, style=TableStyle([
                ('VALIGN', (0, 0), (-1, -1), 'TOP'), ('LEFTPADDING', (0, 0), (-1, -1), 0), ('RIGHTPADDING', (0, 0), (-1, -1), 2 * mm),
                ('TOPPADDING', (0, 0), (-1, -1), 1 * mm), ('BOTTOMPADDING', (0, 0), (-1, -1), 2 * mm)]))

        a = self.a
        story = [P(f"{a['query']['dut'] or '-'}" + (f": {self.details[0]['stats']['name']}" if self.single and self.details else ''),
                   ParagraphStyle('AnT', parent=sub, fontSize=13, leading=16)), Spacer(1, 2 * mm)]
        big = ParagraphStyle('AnK', parent=body, fontName=page.bold, fontSize=12.5, leading=15, alignment=TA_CENTER, textColor=_c(INK))
        lab = ParagraphStyle('AnKL', parent=small, fontSize=6.6, leading=8, alignment=TA_CENTER, textColor=_c(MUTED))
        kpis = self.kpis()
        story.append(Table([[P(v, big) for v, _ in kpis], [P(k, lab) for _, k in kpis]], colWidths=[width / len(kpis)] * len(kpis),
                           style=TableStyle([('BACKGROUND', (0, 0), (-1, -1), _c('#f8fafc')), ('BOX', (0, 0), (-1, -1), 0.5, _c('#dbe3ef')),
                                             ('LINEBEFORE', (1, 0), (-1, -1), 0.4, _c('#dbe3ef')), ('TOPPADDING', (0, 0), (-1, 0), 2 * mm),
                                             ('BOTTOMPADDING', (0, 0), (-1, 0), 0), ('TOPPADDING', (0, 1), (-1, 1), 0.5 * mm),
                                             ('BOTTOMPADDING', (0, 1), (-1, 1), 2 * mm)])))
        story.append(Spacer(1, 3 * mm))
        rows = self.selection_rows()
        half = (len(rows) + 1) // 2
        key = ParagraphStyle('AnKey', parent=small, textColor=_c(MUTED))
        story.append(Table([[P(rows[i][0], key), P(rows[i][1], small), P(rows[i + half][0], key), P(rows[i + half][1], small)]
                            for i in range(half)], colWidths=[24 * mm, width / 2 - 24 * mm] * 2, style=TableStyle([
                                ('VALIGN', (0, 0), (-1, -1), 'TOP'), ('LEFTPADDING', (0, 0), (-1, -1), 0),
                                ('TOPPADDING', (0, 0), (-1, -1), 0.8 * mm), ('BOTTOMPADDING', (0, 0), (-1, -1), 0.8 * mm),
                                ('LINEBELOW', (0, 0), (-1, -1), 0.25, _c('#e2e8f0'))])))
        for n in a['notes']:
            story += [Spacer(1, 1.5 * mm), P(f'Note: {n}', muted)]
        story.append(P('Findings', section))
        if not a['findings']:
            story.append(P('Nothing stands out in this selection.'))
        for f in a['findings']:
            label, fg, bg = SEVERITY[f['severity']]
            badge = ParagraphStyle(f'AnSev{label}', parent=small, fontName=page.bold, alignment=TA_CENTER, textColor=_c(fg))
            story.append(KeepTogether([Table([[P(label, badge), [P(f['title'], sub), P(f['detail']), P(f['action'], muted)]]],
                                             colWidths=[18 * mm, width - 18 * mm], style=TableStyle([
                                                 ('VALIGN', (0, 0), (-1, -1), 'TOP'), ('BACKGROUND', (0, 0), (0, 0), _c(bg)),
                                                 ('LINEBELOW', (0, 0), (-1, -1), 0.3, _c('#dbe3ef')),
                                                 ('LEFTPADDING', (1, 0), (1, 0), 3 * mm), ('TOPPADDING', (0, 0), (-1, -1), 1.5 * mm),
                                                 ('BOTTOMPADDING', (0, 0), (-1, -1), 1.8 * mm)]))]))
        if not self.single:
            charts = self.overview_charts()
            if charts:
                story.append(KeepTogether([P('Yield', section), chart_grid(charts)]))
            if len(self.yield_rows()) > 1:
                story += [P(f"Yield by {a['group_label']}", section), table(self.yield_head, self.yield_rows(), [40, 20, 32, 42, 26, 24])]
        story += [P('Tests', section), table(self.TEST_HEAD, self.test_rows(), [46, 14, 15, 18, 26, 18, 18, 13, 15])]
        for i, d in enumerate(self.details):
            block = [P('Tests in detail', section)] if i == 0 else [Spacer(1, 4 * mm)]
            block += [P(f"{d['stats']['name']}  ({d['stats']['suite']})", sub), P(self.detail_text(d), muted)]
            charts = self.charts(d)
            if charts:
                block.append(chart_grid(charts))
            story.append(KeepTogether(block))
            if len(d['groups']) > 1:
                story.append(table(self.group_head(d), self.group_rows(d), [44, 18, 18, 24, 20, 24, 24, 14][:len(self.group_head(d))]))
        if self.omitted_text():
            story += [Spacer(1, 3 * mm), P(self.omitted_text(), muted)]
        story.append(KeepTogether([P('How this was calculated', section)] + [P(m, muted) for m in self.METHOD]))
        return page.build(story, f"{self.TITLE} - {a['query']['dut']}")


def _duration(seconds) -> str:
    if seconds is None:
        return '-'
    if seconds < 100:
        return f'{seconds:.0f} s'
    return f'{int(seconds // 60)} min {int(seconds % 60)} s' if seconds < 6000 else f'{seconds / 3600:.1f} h'
