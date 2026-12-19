"""Station maintenance log and printable maintenance report.

The log is assembled from what the station database already holds, so nothing is
recorded twice:

* **Maintenance runs**: every calibration, self-test and verification run
  (``runs.run_kind`` other than ``production``) on this station.
* **Calibration events**: validity state changes and admin overrides
  (``config_history`` event types ``calibration_state``, ``calibration_override``,
  ``calibration_override_used``).
* **Manual entries**: procedures logged by operators with a category, such as
  component service or replacement (``config_history`` event type
  ``maintenance_entry``). ``config_history`` is append-only and synced upstream,
  so manual entries are never edited or deleted: a correction is a new entry
  that references the one it corrects.
"""
from __future__ import annotations

import io
from datetime import datetime

MANUAL_EVENT = 'maintenance_entry'
CAL_EVENTS = {
    'calibration_state': 'calibration_state',
    'calibration_override': 'calibration_override',
    'calibration_override_used': 'override_used',
}
ENTRY_TYPES = ('maintenance_run', 'manual', 'calibration_state', 'calibration_override', 'override_used')
TYPE_LABELS = {
    'maintenance_run': 'Maintenance run',
    'manual': 'Manual entry',
    'calibration_state': 'Calibration state',
    'calibration_override': 'Override granted',
    'override_used': 'Override used',
}
KIND_LABELS = {'calibration': 'Calibration', 'self_test': 'Self-test', 'verification': 'Verification'}
MAX_TEXT = 2000


def _norm_time(value) -> str:
    """'YYYY-mm-dd HH:MM:SS' from a DB date string or ISO timestamp."""
    s = str(value or '').replace('T', ' ')
    return s[:19]


def _result_name(value) -> str:
    return str(value or '').rsplit('.', 1)[-1].upper()


def build_log(db, station_id: str, start: str = '', end: str = '', types=None, category: str = '') -> list[dict]:
    """Maintenance log entries of *station_id*, newest first.

    *start* / *end* are ``YYYY-MM-DD`` dates (inclusive); *types* limits entry types.
    """
    lo = f"{start} 00:00:00" if start else ''
    hi = f"{end} 23:59:59" if end else ''
    want = set(types or ENTRY_TYPES)
    out: list[dict] = []

    if 'maintenance_run' in want and not category:
        for r in db.get_maintenance_runs(station_id, lo, hi):
            kind = r.get('run_kind') or ''
            result = _result_name(r.get('result'))
            out.append({
                'id': f"run-{r['run_id']}", 'time': _norm_time(r.get('start_date')), 'type': 'maintenance_run',
                'type_label': TYPE_LABELS['maintenance_run'], 'kind': kind,
                'category': KIND_LABELS.get(kind, kind), 'title': f"{r.get('program', '')} ({r.get('dut', '')})",
                'text': f"{KIND_LABELS.get(kind, kind)} run #{r['run_id']}: {result}",
                'result': result, 'operator': r.get('operator') or '', 'run_id': r['run_id'], 'asset': '',
            })

    for h in db.list_config_history(station_id=station_id, limit=100000):
        etype = h.get('event_type')
        t = _norm_time(h.get('timestamp'))
        if (lo and t < lo) or (hi and t > hi):
            continue
        details = h.get('details') or {}
        if etype == MANUAL_EVENT and 'manual' in want:
            if category and details.get('category') != category:
                continue
            out.append({
                'id': f"entry-{h['id']}", 'entry_id': h['id'], 'time': t, 'type': 'manual',
                'type_label': TYPE_LABELS['manual'], 'category': details.get('category', ''),
                'title': details.get('category', ''), 'text': details.get('text', ''),
                'asset': details.get('asset', ''), 'corrects': details.get('corrects'),
                'operator': h.get('operator') or '', 'run_id': None, 'result': '',
            })
        elif etype in CAL_EVENTS and CAL_EVENTS[etype] in want and not category:
            typ = CAL_EVENTS[etype]
            out.append({
                'id': f"event-{h['id']}", 'time': t, 'type': typ, 'type_label': TYPE_LABELS[typ],
                'category': details.get('name') or details.get('program') or '', 'title': h.get('summary', ''),
                'text': h.get('summary', ''), 'operator': h.get('operator') or '',
                'run_id': details.get('last_pass_run_id') if typ == 'calibration_state' else None,
                'result': details.get('state', '') if typ == 'calibration_state' else '', 'asset': '',
            })
    out.sort(key=lambda e: (e['time'], e['id']), reverse=True)
    return out


def validate_entry(data: dict, categories: list[str]) -> tuple[dict | None, str]:
    """Check a manual entry; returns (details, '') or (None, error)."""
    data = data or {}
    category = str(data.get('category') or '').strip()
    text = str(data.get('text') or '').strip()
    asset = str(data.get('asset') or '').strip()[:200]
    corrects = data.get('corrects')
    if category not in categories:
        return None, f"Unknown category '{category}'"
    if not text:
        return None, 'Describe what was done'
    if len(text) > MAX_TEXT:
        return None, f'Text is longer than {MAX_TEXT} characters'
    details = {'category': category, 'text': text, 'asset': asset}
    if corrects not in (None, ''):
        try:
            details['corrects'] = int(corrects)
        except (TypeError, ValueError):
            return None, 'corrects must be the id of an earlier entry'
    return details, ''


# ── PDF ─────────────────────────────────────────────────────────────────────

_PDF_REPLACE = {'\u2192': '->', '\u2190': '<-', '\u2014': '-', '\u2013': '-', '\u00b7': '-'}


def _pdf_text(value) -> str:
    """Text safe for the bundled PDF font (no arrows or other glyphs it lacks)."""
    s = str(value if value is not None else '')
    for a, b in _PDF_REPLACE.items():
        s = s.replace(a, b)
    return s

def render_pdf(*, entries: list[dict], calibrations: list[dict], station: dict, start: str = '',
               end: str = '', company_name: str = '') -> bytes:
    """Printable station maintenance report (A4 landscape)."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    from xml.sax.saxutils import escape

    from .TestReport import TestReport
    TestReport._register_pdf_fonts()
    font, bold = TestReport.PDF_FONT, TestReport.PDF_FONT_BOLD

    body = ParagraphStyle('b', fontName=font, fontSize=8.5, leading=11)
    small = ParagraphStyle('s', parent=body, fontSize=7.5, leading=9.5, textColor=colors.HexColor('#526077'))
    h1 = ParagraphStyle('h1', fontName=bold, fontSize=18, leading=22, spaceAfter=4)
    h2 = ParagraphStyle('h2', fontName=bold, fontSize=11.5, leading=15, spaceBefore=8, spaceAfter=4)
    def P(t, st=body):
        return Paragraph(escape(_pdf_text(t)), st)

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4), leftMargin=14 * mm, rightMargin=14 * mm,
                            topMargin=12 * mm, bottomMargin=12 * mm,
                            title=f"Maintenance report {station.get('station_id', '')}")
    width = doc.width
    period = f"{start or 'first record'} to {end or 'today'}"
    story = [
        P(f"Station maintenance report: {station.get('station_id', '')}", h1),
        P(' · '.join(p for p in (company_name, station.get('tester', ''), f"host {station.get('hostname', '')}",
                                  f"period {period}",
                                  f"generated {datetime.now().strftime('%Y-%m-%d %H:%M')}") if p), small),
        Spacer(1, 4 * mm),
    ]

    def table(head, rows, widths, highlight=None):
        data = [[Paragraph(f"<b>{escape(h)}</b>", body) for h in head]] + \
               [[c if hasattr(c, 'wrap') else P(c) for c in row] for row in rows]
        t = Table(data, colWidths=[w * width for w in widths], repeatRows=1)
        style = [
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#eef1f6')),
            ('LINEBELOW', (0, 0), (-1, -1), 0.3, colors.HexColor('#d3d8e2')),
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('TOPPADDING', (0, 0), (-1, -1), 3), ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
        ]
        for i, color in (highlight or {}).items():
            style.append(('TEXTCOLOR', (0, i + 1), (-1, i + 1), colors.HexColor(color)))
        t.setStyle(TableStyle(style))
        return t

    story.append(P('Calibration and self-test status', h2))
    if calibrations:
        rows, hl = [], {}
        for i, c in enumerate(calibrations):
            days = c.get('days_remaining')
            remaining = ', '.join(p for p in (
                (f"{days:.1f} days" if days is not None and days >= 0 else
                 (f"expired {abs(days):.1f} days ago" if days is not None else '')),
                (f"{c['runs_remaining']} runs" if c.get('runs_remaining') is not None else '')) if p) or '-'
            rows.append([c.get('name', ''), c.get('kind_label', c.get('kind', '')), c.get('state_label', ''),
                         f"#{c['last_pass_run_id']}" if c.get('last_pass_run_id') else '-',
                         str(c.get('last_pass_at') or '-')[:16], str(c.get('valid_until') or '-')[:16], remaining])
            if c.get('state') in ('expired', 'failed', 'unknown'):
                hl[i] = '#b91c1c'
            elif c.get('state') == 'due_soon':
                hl[i] = '#b45309'
        story.append(table(['Item', 'Kind', 'State', 'Last pass run', 'Passed', 'Valid until', 'Remaining'],
                           rows, [0.22, 0.11, 0.11, 0.1, 0.15, 0.15, 0.16], hl))
    else:
        story.append(P('No calibrations or self-tests are declared for this station.', small))

    story.append(P(f"Maintenance log ({len(entries)} entries)", h2))
    if entries:
        rows, hl = [], {}
        for i, e in enumerate(entries):
            text = e.get('text', '')
            if e.get('asset'):
                text += f" [asset: {e['asset']}]"
            if e.get('corrects'):
                text += f" (corrects entry {e['corrects']})"
            rows.append([e.get('time', '')[:16], e.get('type_label', ''), e.get('category', ''),
                         P(text), e.get('operator', '')])
            if e.get('result') in ('FAIL', 'ERROR', 'expired', 'failed'):
                hl[i] = '#b91c1c'
        story.append(table(['Time', 'Type', 'Category / item', 'Details', 'Operator'], rows,
                           [0.12, 0.12, 0.18, 0.44, 0.14], hl))
    else:
        story.append(P('No maintenance recorded in this period.', small))

    def footer(canvas, d):
        canvas.saveState()
        canvas.setFont(font, 7)
        canvas.setFillColor(colors.HexColor('#7a869a'))
        canvas.drawRightString(d.pagesize[0] - 14 * mm, 7 * mm, f"Page {d.page}")
        canvas.drawString(14 * mm, 7 * mm, f"Maintenance report {station.get('station_id', '')}")
        canvas.restoreState()

    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return buf.getvalue()
