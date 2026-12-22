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
RUN_EVENT = 'maintenance_run'
FAULT_REPORTED = 'fault_reported'
FAULT_RESOLVED = 'fault_resolved'
FAULT_SCOPES = ('station', 'calibration')


class StationFaultError(RuntimeError):
    """Raised by ``Tester.run()`` while a whole-station fault is open (station out of service)."""

    def __init__(self, message: str, faults: list[dict]):
        super().__init__(message)
        self.faults = faults
CAL_EVENTS = {
    'calibration_state': 'calibration_state',
    'calibration_override': 'calibration_override',
    'calibration_override_used': 'override_used',
}
STATION_EVENTS = {
    'locked': 'station_locked',
    'unlocked': 'station_unlocked',
    'drift_detected': 'drift_detected',
    'software_modified': 'software_modified',
    'software_verified': 'software_verified',
    'station_config_updated': 'station_config',
    'dut_config_updated': 'dut_config',
    'db_backup': 'db_backup',
}
ENTRY_TYPES = (
    'maintenance_run',
    'manual',
    'fault_reported',
    'fault_resolved',
    'calibration_state',
    'calibration_override',
    'override_used',
    'station_locked',
    'station_unlocked',
    'drift_detected',
    'software_modified',
    'software_verified',
    'station_config',
    'dut_config',
    'db_backup',
    'downtime',
)
TYPE_LABELS = {
    'maintenance_run': 'Maintenance run',
    'manual': 'Manual entry',
    'fault_reported': 'Fault reported',
    'fault_resolved': 'Fault resolved',
    'calibration_state': 'Calibration state',
    'calibration_override': 'Override granted',
    'override_used': 'Override used',
    'station_locked': 'Station locked',
    'station_unlocked': 'Station unlocked',
    'drift_detected': 'Drift detected',
    'software_modified': 'Software modified',
    'software_verified': 'Software verified',
    'station_config': 'Station config',
    'dut_config': 'DUT config',
    'db_backup': 'Database backup',
    'downtime': 'Downtime',
}
KIND_LABELS = {'calibration': 'Calibration', 'self_test': 'Self-test', 'verification': 'Verification'}
MAX_TEXT = 2000

# Used when duts.json has no top-level ``maintenance_categories`` list.
DEFAULT_MAINTENANCE_CATEGORIES = (
    'Fixture maintenance', 'Pogo pins or contacts', 'Cleaning', 'Instrument swap or repair',
    'Component service or replacement', 'Cable or adapter replacement', 'Software or configuration',
    'Calibration note', 'Downtime reason', 'Other',
)


def parse_maintenance_categories(doc: dict | None) -> list[str]:
    """The ``maintenance_categories`` list of a duts.json document ([] when absent).

    Kept in duts.json, not station.json, so every station of a tester offers the same categories.
    """
    items = (doc or {}).get('maintenance_categories')
    if items is None:
        return []
    if not isinstance(items, list):
        raise ValueError("'maintenance_categories' must be a list of names")
    cats, seen = [], set()
    for item in items:
        name = item.strip() if isinstance(item, str) else ''
        if not name:
            raise ValueError("maintenance_categories: every category needs a name")
        if name.lower() in seen:
            raise ValueError(f"maintenance_categories: duplicate category '{name}'")
        seen.add(name.lower())
        cats.append(name)
    return cats


def _norm_time(value) -> str:
    """'YYYY-mm-dd HH:MM:SS' from a DB date string or ISO timestamp."""
    s = str(value or '').replace('T', ' ')
    return s[:19]


def _result_name(value) -> str:
    return str(value or '').rsplit('.', 1)[-1].upper()


def build_log(db, station_id: str, start: str = '', end: str = '', types=None, category: str = '') -> list[dict]:
    """Unified station & maintenance log for *station_id*, newest first.

    Reads from the dedicated ``maintenance_operations`` table (independent of
    ``runs``/``results``) and backfills any legacy non-production runs not yet
    recorded there.
    """
    lo = f"{start} 00:00:00" if start else ''
    hi = f"{end} 23:59:59" if end else ''
    want = set(types or ENTRY_TYPES)
    out: list[dict] = []
    seen_run_ids: set[int] = set()

    ops = (
        db.list_maintenance_operations(station_id=station_id, limit=100000)
        if hasattr(db, 'list_maintenance_operations')
        else db.list_config_history(station_id=station_id, limit=100000)
    )
    for h in ops:
        etype = h.get('event_type')
        t = _norm_time(h.get('timestamp'))
        if (lo and t < lo) or (hi and t > hi):
            continue
        details = h.get('details') or {}
        if etype == RUN_EVENT and 'maintenance_run' in want and not category:
            kind = details.get('kind') or ''
            result = _result_name(h.get('result') or details.get('result'))
            run_id = h.get('run_id') or details.get('run_id')
            if run_id is not None:
                seen_run_ids.add(int(run_id))
            out.append({
                'id': f"run-{run_id}" if run_id is not None else f"op-{h['id']}",
                'time': t, 'type': 'maintenance_run',
                'type_label': TYPE_LABELS['maintenance_run'], 'kind': kind,
                'category': h.get('category') or KIND_LABELS.get(kind, kind),
                'title': f"{details.get('program', '')} ({details.get('dut', '')})".strip(' ()'),
                'text': h.get('summary') or f"{KIND_LABELS.get(kind, kind)} run #{run_id}: {result}",
                'result': result, 'operator': h.get('operator') or '', 'run_id': run_id, 'asset': '',
            })
        elif etype == MANUAL_EVENT and 'manual' in want:
            cat = h.get('category') or details.get('category', '')
            if category and cat != category:
                continue
            out.append({
                'id': f"entry-{h['id']}", 'entry_id': h['id'], 'time': t, 'type': 'manual',
                'type_label': TYPE_LABELS['manual'], 'category': cat,
                'title': cat, 'text': details.get('text', '') or h.get('summary', ''),
                'asset': h.get('asset') or details.get('asset', ''),
                'corrects': h.get('corrects_id') if h.get('corrects_id') is not None else details.get('corrects'),
                'operator': h.get('operator') or '', 'run_id': None, 'result': '',
            })
        elif etype == FAULT_REPORTED and 'fault_reported' in want and not category:
            scope = details.get('scope', 'station')
            out.append({
                'id': f"fault-{h['id']}", 'entry_id': h['id'], 'fault_id': h['id'], 'time': t,
                'type': 'fault_reported', 'type_label': TYPE_LABELS['fault_reported'],
                'category': 'Fault',
                'title': h.get('summary', ''), 'text': f"Fault #{h['id']}: {_fault_text(details)}",
                'asset': h.get('asset') or details.get('asset', ''), 'scope': scope,
                'calibration': details.get('calibration', ''),
                'operator': h.get('operator') or '', 'run_id': None, 'result': 'failed',
            })
        elif etype == FAULT_RESOLVED and 'fault_resolved' in want and not category:
            fid = h.get('corrects_id') if h.get('corrects_id') is not None else details.get('fault_id')
            out.append({
                'id': f"fault-resolved-{h['id']}", 'entry_id': h['id'], 'fault_id': fid, 'time': t,
                'type': 'fault_resolved', 'type_label': TYPE_LABELS['fault_resolved'],
                'category': 'Fault',
                'title': h.get('summary', ''),
                'text': f"Fault #{fid} resolved: {details.get('resolution', '')}",
                'asset': h.get('asset') or details.get('asset', ''),
                'operator': h.get('operator') or '', 'run_id': None, 'result': '',
            })
        elif etype == 'downtime_reason' and 'downtime' in want:
            reason = details.get('reason', '') or ''
            if category and reason != category:
                continue
            dur = details.get('duration_s')
            span = f" ({_duration_text(dur)} down)" if isinstance(dur, (int, float)) and dur >= 0 else ''
            out.append({
                'id': f"downtime-{h['id']}", 'entry_id': h['id'], 'time': t, 'type': 'downtime',
                'type_label': TYPE_LABELS['downtime'], 'category': reason or 'No reason given',
                'title': reason or 'No reason given',
                'text': (h.get('summary', '') or '') + span,
                'operator': h.get('operator') or '', 'run_id': None, 'asset': '',
                'result': '' if reason else 'failed',
            })
        elif etype in CAL_EVENTS and CAL_EVENTS[etype] in want and not category:
            typ = CAL_EVENTS[etype]
            out.append({
                'id': f"event-{h['id']}", 'time': t, 'type': typ, 'type_label': TYPE_LABELS[typ],
                'category': details.get('name') or details.get('program') or h.get('category', ''),
                'title': h.get('summary', ''), 'text': h.get('summary', ''),
                'operator': h.get('operator') or '',
                'run_id': details.get('last_pass_run_id') if typ == 'calibration_state' else None,
                'result': details.get('state', '') if typ == 'calibration_state' else '', 'asset': '',
            })
        elif etype in STATION_EVENTS and STATION_EVENTS[etype] in want and not category:
            typ = STATION_EVENTS[etype]
            cf = details.get('changed_files') or {}
            file_tags = [
                *(f"M {f}" for f in (cf.get('modified') or [])),
                *(f"+ {f}" for f in (cf.get('added') or [])),
                *(f"- {f}" for f in (cf.get('removed') or [])),
            ]
            out.append({
                'id': f"station-{h['id']}", 'time': t, 'type': typ, 'type_label': TYPE_LABELS[typ],
                'category': 'Station', 'title': h.get('summary', ''), 'text': h.get('summary', ''),
                'operator': h.get('operator') or '', 'run_id': None,
                'result': 'failed' if typ in ('drift_detected', 'software_modified') else '', 'asset': '',
                'changed_files': file_tags,
            })

    # Backfill any legacy non-production runs that predate maintenance_operations
    if 'maintenance_run' in want and not category:
        for r in db.get_maintenance_runs(station_id, lo, hi):
            if int(r['run_id']) in seen_run_ids:
                continue
            kind = r.get('run_kind') or ''
            result = _result_name(r.get('result'))
            out.append({
                'id': f"run-{r['run_id']}", 'time': _norm_time(r.get('start_date')), 'type': 'maintenance_run',
                'type_label': TYPE_LABELS['maintenance_run'], 'kind': kind,
                'category': KIND_LABELS.get(kind, kind), 'title': f"{r.get('program', '')} ({r.get('dut', '')})",
                'text': f"{KIND_LABELS.get(kind, kind)} run #{r['run_id']}: {result}",
                'result': result, 'operator': r.get('operator') or '', 'run_id': r['run_id'], 'asset': '',
            })

    out.sort(key=lambda e: (e['time'], e['id']), reverse=True)
    return out


def _duration_text(seconds) -> str:
    seconds = int(seconds)
    if seconds < 3600:
        return f"{max(1, seconds // 60)} min"
    if seconds < 86400:
        return f"{seconds / 3600:.1f} h"
    return f"{seconds / 86400:.1f} days"


def _fault_text(details: dict) -> str:
    where = ('whole station' if details.get('scope', 'station') == 'station'
             else f"tests requiring {details.get('calibration_name') or details.get('calibration')}")
    return f"{details.get('description', '')} (blocks {where})"


def collect_faults(ops) -> list[dict]:
    """Every fault reported on a station, oldest first, with its resolution if any.

    *ops* are maintenance_operations rows (``db.list_maintenance_operations``).
    """
    faults, by_id = [], {}
    for h in sorted(ops, key=lambda o: o['id']):
        details = h.get('details') or {}
        if h.get('event_type') == FAULT_REPORTED:
            f = {
                'id': h['id'], 'reported_at': _norm_time(h.get('timestamp')), 'reported_by': h.get('operator') or '',
                'asset': h.get('asset') or details.get('asset', ''), 'description': details.get('description', ''),
                'scope': details.get('scope', 'station'), 'calibration': details.get('calibration', ''),
                'calibration_name': details.get('calibration_name', ''),
                'open': True, 'resolved_at': '', 'resolved_by': '', 'resolution': '', 'after_run_id': 0,
            }
            faults.append(f)
            by_id[f['id']] = f
        elif h.get('event_type') == FAULT_RESOLVED:
            fid = h.get('corrects_id') if h.get('corrects_id') is not None else details.get('fault_id')
            f = by_id.get(fid)
            if f is not None and f['open']:
                f.update(open=False, resolved_at=_norm_time(h.get('timestamp')),
                         resolved_by=h.get('operator') or '', resolution=details.get('resolution', ''),
                         after_run_id=int(details.get('after_run_id') or 0))
    return faults


def validate_fault(data: dict, calibrations: dict) -> tuple[dict | None, str]:
    """Check a fault report; *calibrations* maps declared calibration ids to names."""
    data = data or {}
    description = str(data.get('description') or '').strip()
    asset = str(data.get('asset') or '').strip()[:200]
    scope = str(data.get('scope') or 'station').strip()
    calibration = str(data.get('calibration') or '').strip()
    if not asset:
        return None, 'Name the faulty instrument or asset'
    if not description:
        return None, 'Describe the fault'
    if len(description) > MAX_TEXT:
        return None, f'Description is longer than {MAX_TEXT} characters'
    if scope not in FAULT_SCOPES:
        return None, f"Unknown scope '{scope}'"
    if calibration and calibration not in calibrations:
        return None, f"Unknown calibration '{calibration}'"
    if scope == 'calibration' and not calibration:
        return None, 'Pick the calibration or self-test whose tests the fault blocks'
    details = {'description': description, 'asset': asset, 'scope': scope, 'calibration': calibration}
    if calibration:
        details['calibration_name'] = calibrations[calibration]
    return details, ''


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
    """Printable station maintenance report (A4 portrait, styled to match TestReport)."""
    import os
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_CENTER, TA_LEFT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.pdfgen import canvas as pdfcanvas
    from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    from xml.sax.saxutils import escape

    from .TestReport import TestReport
    from .pdf_images import PdfLogo
    TestReport._register_pdf_fonts()
    font, bold = TestReport.PDF_FONT, TestReport.PDF_FONT_BOLD

    sec_cls = str(station.get('security_classification') or '')
    corp_cls = str(station.get('corporate_classification') or '')
    has_classification = bool(sec_cls or corp_cls)
    report_footer = str(station.get('report_footer') or '')
    is_demo = bool(station.get('demo_mode'))
    company_logo_path = str(station.get('company_logo') or '')
    tester_name = str(station.get('tester') or 'Tester')
    station_id_str = str(station.get('station_id') or '-')
    generated = datetime.now().strftime('%d %b %Y, %H:%M')
    period = f"{start or 'First record'} to {end or 'Today'}"

    content_width = 186 * mm

    body = ParagraphStyle('MntBody', fontName=font, fontSize=8.0, leading=9.8, textColor=colors.HexColor('#334155'))
    compact_val = ParagraphStyle('MntVal', parent=body, fontSize=7.4, leading=9.0, textColor=colors.HexColor('#1e293b'))
    label_style = ParagraphStyle('MntLbl', parent=body, fontName=bold, fontSize=7.0, leading=8.6,
                                 textColor=colors.HexColor('#64748b'), uppercase=True)
    heading_style = ParagraphStyle('MntH', parent=body, fontName=bold, fontSize=8.0, leading=9.8,
                                   textColor=colors.HexColor('#4f46e5'))
    section_heading = ParagraphStyle('MntSH', parent=heading_style, fontSize=9.0, leading=11,
                                     spaceBefore=0, spaceAfter=2 * mm)
    table_header = ParagraphStyle('MntTH', parent=body, fontName=bold, fontSize=7.8, leading=9.6,
                                  textColor=colors.white, alignment=TA_CENTER)
    small = ParagraphStyle('MntSmall', parent=body, fontSize=7.5, leading=9.5, textColor=colors.HexColor('#64748b'))
    footer_style = ParagraphStyle('MntFooter', parent=body, fontSize=6.2, leading=7.4,
                                  textColor=colors.HexColor('#64748b'), alignment=TA_LEFT)

    def P(t, st=body):
        return Paragraph(escape(_pdf_text(t)), st)

    footer_para = None
    footer_h = 0.0
    if report_footer:
        footer_para = Paragraph(escape(_pdf_text(report_footer)), footer_style)
        _, footer_h = footer_para.wrap(content_width, 40 * mm)
    footer_bottom = 3.5 * mm
    footer_meta_y = (footer_bottom + footer_h + 2.0 * mm) if footer_para is not None else 5.5 * mm
    footer_line_y = (footer_meta_y + 3.4 * mm) if footer_para is not None else 9.0 * mm
    bottom_margin = (footer_line_y + 3.0 * mm) if footer_para is not None else 14 * mm

    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=12 * mm,
        rightMargin=12 * mm,
        topMargin=(28 * mm if has_classification else 25 * mm),
        bottomMargin=bottom_margin,
        title=f"Maintenance Report - {tester_name} ({station_id_str})",
        author=company_name or tester_name,
    )

    logo = PdfLogo.load(company_logo_path, 38 * mm, 9.5 * mm)

    subtitle_parts = ["Station Maintenance Report"]
    if station.get('report_form_version'):
        subtitle_parts.append(f"Form Version {station['report_form_version']}")
    header_subtitle = "  |  ".join(subtitle_parts)

    def pill(text, fg, bg):
        st = ParagraphStyle(f"Pill_{text}", parent=label_style, fontName=bold, fontSize=7.0, leading=8.5,
                            alignment=TA_CENTER, textColor=colors.HexColor(fg))
        return Table([[P(text, st)]], style=TableStyle([
            ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor(bg)),
            ('BOX', (0, 0), (-1, -1), 0.5, colors.HexColor(fg)),
            ('LEFTPADDING', (0, 0), (-1, -1), 3),
            ('RIGHTPADDING', (0, 0), (-1, -1), 3),
            ('TOPPADDING', (0, 0), (-1, -1), 1),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 1),
        ]))

    def info_panel(title, rows):
        inner_width = content_width - 7 * mm
        mid = (len(rows) + 1) // 2
        left_rows, right_rows = rows[:mid], rows[mid:]
        grid_rows = []
        for idx in range(mid):
            ll, lv = left_rows[idx]
            if idx < len(right_rows):
                rl, rv = right_rows[idx]
                rc = [P(rl.upper(), label_style), P(rv, compact_val)]
            else:
                rc = ['', '']
            grid_rows.append([P(ll.upper(), label_style), P(lv, compact_val), '', rc[0], rc[1]])
        col_w = (inner_width - 4 * mm) / 2.0
        lbl_w = 29 * mm
        val_w = col_w - lbl_w
        inner = Table(grid_rows, colWidths=[lbl_w, val_w, 4 * mm, lbl_w, val_w], style=TableStyle([
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('LEFTPADDING', (0, 0), (-1, -1), 0),
            ('RIGHTPADDING', (0, 0), (-1, -1), 1 * mm),
            ('TOPPADDING', (0, 0), (-1, -1), 0.7 * mm),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 0.7 * mm),
            ('LINEBELOW', (0, 0), (1, -1), 0.25, colors.HexColor('#e2e8f0')),
            ('LINEBELOW', (3, 0), (4, -1), 0.25, colors.HexColor('#e2e8f0')),
        ]))
        return Table([[P(title.upper(), heading_style)], [inner]], colWidths=[content_width], style=TableStyle([
            ('BACKGROUND', (0, 0), (-1, -1), colors.white),
            ('BOX', (0, 0), (-1, -1), 0.6, colors.HexColor('#dbe3ef')),
            ('LEFTPADDING', (0, 0), (-1, -1), 3.5 * mm),
            ('RIGHTPADDING', (0, 0), (-1, -1), 3.5 * mm),
            ('TOPPADDING', (0, 0), (-1, 0), 1.4 * mm),
            ('BOTTOMPADDING', (0, 0), (-1, 0), 0.5 * mm),
            ('TOPPADDING', (0, 1), (-1, 1), 0.5 * mm),
            ('BOTTOMPADDING', (0, 1), (-1, 1), 1.8 * mm),
        ]))

    story = []

    # Station Lock / Demo status banner
    lock_status = str(station.get('lock_status') or '')
    lock_details = station.get('lock_details') or {}
    for f in station.get('open_faults') or []:
        whole = f.get('scope') == 'station'
        fg, bg, border = (('#991b1b', '#fef2f2', '#dc2626') if whole else ('#92400e', '#fffbeb', '#d97706'))
        f_title = ParagraphStyle(f"MFT{f['id']}", parent=body, fontName=bold, fontSize=8.8, leading=10.5,
                                 textColor=colors.HexColor(fg))
        f_body = ParagraphStyle(f"MFB{f['id']}", parent=body, fontSize=7.6, leading=9.5, textColor=colors.HexColor(fg))
        title = (f"STATION OUT OF SERVICE - OPEN FAULT #{f['id']}" if whole
                 else f"OPEN FAULT #{f['id']} - BLOCKS TESTS REQUIRING {(f.get('calibration_name') or f.get('calibration') or '').upper()}")
        story.extend([
            Table([[[
                Paragraph(escape(_pdf_text(title)), f_title),
                Paragraph(escape(_pdf_text(f"{f.get('asset', '')}: {f.get('description', '')} "
                                           f"(reported by {f.get('reported_by') or 'unknown'} at "
                                           f"{str(f.get('reported_at', ''))[:16]})")), f_body),
            ]]], colWidths=[content_width], style=TableStyle([
                ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor(bg)),
                ('BOX', (0, 0), (-1, -1), 1.2, colors.HexColor(border)),
                ('LEFTPADDING', (0, 0), (-1, -1), 3.5 * mm), ('RIGHTPADDING', (0, 0), (-1, -1), 3.5 * mm),
                ('TOPPADDING', (0, 0), (-1, -1), 1.8 * mm), ('BOTTOMPADDING', (0, 0), (-1, -1), 1.8 * mm),
            ])),
            Spacer(1, 2.5 * mm),
        ])
    if is_demo:
        b_title = ParagraphStyle('MBT', parent=body, fontName=bold, fontSize=8.8, leading=10.5, textColor=colors.HexColor('#991b1b'))
        b_body = ParagraphStyle('MBB', parent=body, fontSize=7.6, leading=9.5, textColor=colors.HexColor('#7f1d1d'))
        story.extend([
            Table([[[
                Paragraph('DEMO MODE - SIMULATED STATION', b_title),
                Paragraph('This maintenance report was generated while the station was running in Demo Mode.', b_body),
            ]]], colWidths=[content_width], style=TableStyle([
                ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#fef2f2')),
                ('BOX', (0, 0), (-1, -1), 1.2, colors.HexColor('#dc2626')),
                ('LEFTPADDING', (0, 0), (-1, -1), 3.5 * mm), ('RIGHTPADDING', (0, 0), (-1, -1), 3.5 * mm),
                ('TOPPADDING', (0, 0), (-1, -1), 1.8 * mm), ('BOTTOMPADDING', (0, 0), (-1, -1), 1.8 * mm),
            ])),
            Spacer(1, 2.5 * mm),
        ])
    elif lock_status == 'drifted':
        devs = lock_details.get('deviations') or []
        dev_text = '; '.join(str(d) for d in devs) if devs else 'Configuration or files changed since lock'
        b_title = ParagraphStyle('MLRT', parent=body, fontName=bold, fontSize=8.8, leading=10.5, textColor=colors.HexColor('#991b1b'))
        b_body = ParagraphStyle('MLRB', parent=body, fontSize=7.6, leading=9.5, textColor=colors.HexColor('#7f1d1d'))
        story.extend([
            Table([[[
                Paragraph('STATION CONFIGURATION DEVIATION DETECTED', b_title),
                Paragraph(escape(_pdf_text(dev_text)), b_body),
            ]]], colWidths=[content_width], style=TableStyle([
                ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#fef2f2')),
                ('BOX', (0, 0), (-1, -1), 1.2, colors.HexColor('#dc2626')),
                ('LEFTPADDING', (0, 0), (-1, -1), 3.5 * mm), ('RIGHTPADDING', (0, 0), (-1, -1), 3.5 * mm),
                ('TOPPADDING', (0, 0), (-1, -1), 1.8 * mm), ('BOTTOMPADDING', (0, 0), (-1, -1), 1.8 * mm),
            ])),
            Spacer(1, 2.5 * mm),
        ])
    elif lock_status == 'unlocked':
        u_style = ParagraphStyle('MLU', parent=body, fontSize=7.8, leading=9.6, textColor=colors.HexColor('#92400e'))
        story.extend([
            Table([[Paragraph(
                '<b>STATION UNLOCKED</b> - Station is not currently sealed by an administrator.', u_style
            )]], colWidths=[content_width], style=TableStyle([
                ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#fffbeb')),
                ('BOX', (0, 0), (-1, -1), 0.8, colors.HexColor('#d97706')),
                ('LEFTPADDING', (0, 0), (-1, -1), 3.5 * mm), ('RIGHTPADDING', (0, 0), (-1, -1), 3.5 * mm),
                ('TOPPADDING', (0, 0), (-1, -1), 1.6 * mm), ('BOTTOMPADDING', (0, 0), (-1, -1), 1.6 * mm),
            ])),
            Spacer(1, 2.5 * mm),
        ])

    # Summary KPI strip
    cal_valid = sum(1 for c in calibrations if c.get('state') in ('ok', 'due_soon'))
    run_cnt = sum(1 for e in entries if e.get('type') == 'maintenance_run')
    manual_cnt = sum(1 for e in entries if e.get('type') == 'manual')
    station_cnt = sum(1 for e in entries if e.get('type') in ('station_locked', 'station_unlocked', 'drift_detected', 'software_modified', 'software_verified', 'station_config', 'dut_config'))
    lock_label = {'locked': 'LOCKED', 'unlocked': 'UNLOCKED', 'drifted': 'DRIFTED'}.get(lock_status, 'N/A')
    lock_color = {'locked': '#059669', 'unlocked': '#d97706', 'drifted': '#dc2626'}.get(lock_status, '#64748b')
    stat_items = [
        (lock_label, 'STATION LOCK', lock_color),
        (f"{cal_valid}/{len(calibrations)}" if calibrations else '-', 'CALIBRATIONS OK', '#059669' if (calibrations and cal_valid == len(calibrations)) else '#d97706'),
        (len(entries), 'LOG ENTRIES', '#4f46e5'),
        (run_cnt, 'MAINT. RUNS', '#0891b2'),
        (manual_cnt, 'MANUAL LOGS', '#0284c7'),
        (station_cnt, 'STATION EVENTS', '#7c3aed'),
    ]
    stat_card_w = (content_width - 5 * 1.5 * mm) / 6.0
    stat_cells = []
    for val, lbl, col in stat_items:
        vs = ParagraphStyle(f"SV_{lbl}", parent=body, fontName=bold, fontSize=12.0, leading=14.0,
                            alignment=TA_CENTER, textColor=colors.HexColor(col))
        ls = ParagraphStyle(f"SL_{lbl}", parent=label_style, fontSize=5.8, leading=7.2, alignment=TA_CENTER)
        stat_cells.append(Table([[P(val, vs)], [P(lbl, ls)]], colWidths=[stat_card_w], style=TableStyle([
            ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#f8fafc')),
            ('BOX', (0, 0), (-1, -1), 0.5, colors.HexColor('#dbe3ef')),
            ('LEFTPADDING', (0, 0), (-1, -1), 1 * mm), ('RIGHTPADDING', (0, 0), (-1, -1), 1 * mm),
            ('TOPPADDING', (0, 0), (-1, 0), 1.8 * mm), ('BOTTOMPADDING', (0, 0), (-1, 0), 0.4 * mm),
            ('TOPPADDING', (0, 1), (-1, 1), 0.2 * mm), ('BOTTOMPADDING', (0, 1), (-1, 1), 1.6 * mm),
        ])))
    story.append(Table([stat_cells], colWidths=[content_width / 6.0] * 6, style=TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('LEFTPADDING', (0, 0), (-1, -1), 0.75 * mm), ('RIGHTPADDING', (0, 0), (-1, -1), 0.75 * mm),
        ('TOPPADDING', (0, 0), (-1, -1), 0), ('BOTTOMPADDING', (0, 0), (-1, -1), 0),
    ])))
    story.append(Spacer(1, 3.5 * mm))

    # Test Station Info Panel
    st_rows = [
        ('Station ID', station_id_str),
        ('Hostname', station.get('hostname') or '-'),
        ('Report Period', period),
        ('Generated', generated),
    ]
    if station.get('tester_part_number'):
        st_rows.append(('Tester P/N', station['tester_part_number']))
    if station.get('tester_revision'):
        st_rows.append(('Tester Revision', station['tester_revision']))
    if station.get('station_serial_number'):
        st_rows.append(('Station S/N', station['station_serial_number']))
    if station.get('tester_sw_name'):
        st_rows.append(('Software Name', station['tester_sw_name']))
    if station.get('tester_sw_part_number'):
        st_rows.append(('Software P/N', station['tester_sw_part_number']))
    if station.get('tester_sw_revision') or station.get('tester_version'):
        st_rows.append(('Tester Version', station.get('tester_sw_revision') or station.get('tester_version')))
    if station.get('framework_version'):
        st_rows.append(('Framework Version', station['framework_version']))
    if station.get('python_version'):
        st_rows.append(('Python', station['python_version']))
    if station.get('os'):
        st_rows.append(('OS', station['os']))
    story.append(info_panel('Test Station', st_rows))
    story.append(Spacer(1, 4 * mm))

    def styled_table(head, rows, col_widths, highlight=None):
        data = [[P(h, table_header) for h in head]] + [
            [c if hasattr(c, 'wrap') else P(c, compact_val) for c in row] for row in rows
        ]
        t = Table(data, colWidths=col_widths, repeatRows=1)
        style = [
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#1e293b')),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
            ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor('#f8fafc')]),
            ('GRID', (0, 0), (-1, -1), 0.35, colors.HexColor('#dbe3ef')),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('LEFTPADDING', (0, 0), (-1, -1), 2 * mm),
            ('RIGHTPADDING', (0, 0), (-1, -1), 2 * mm),
            ('TOPPADDING', (0, 0), (-1, -1), 1.6 * mm),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 1.6 * mm),
        ]
        for idx, bg in (highlight or {}).items():
            style.append(('BACKGROUND', (0, idx + 1), (-1, idx + 1), colors.HexColor(bg)))
        t.setStyle(TableStyle(style))
        return t

    # Calibration & Self-test table (same as the run report; the station lock is its last row)
    story.append(TestReport.pdf_qualification_panel(
        TestReport.qualification_rows(calibrations, lock_status, lock_details, station.get('software')),
        P, label_style, heading_style, body, content_width, show_required=False,
        status='' if calibrations else TestReport.NO_CALIBRATION_REQUIRED,
    ))

    # Start Maintenance & Station Log on Page 2 cleanly
    story.append(PageBreak())
    story.append(P(f"Maintenance & Station Log ({len(entries)} entries)", section_heading))
    if entries:
        log_rows, log_hl = [], {}
        type_colors = {
            'maintenance_run': ('#4f46e5', '#eef2ff'),
            'manual': ('#0284c7', '#f0f9ff'),
            'fault_reported': ('#dc2626', '#fef2f2'),
            'fault_resolved': ('#059669', '#ecfdf5'),
            'calibration_state': ('#d97706', '#fffbeb'),
            'calibration_override': ('#e11d48', '#fff1f2'),
            'override_used': ('#e11d48', '#fff1f2'),
            'station_locked': ('#059669', '#ecfdf5'),
            'station_unlocked': ('#d97706', '#fffbeb'),
            'drift_detected': ('#dc2626', '#fef2f2'),
            'software_modified': ('#dc2626', '#fef2f2'),
            'software_verified': ('#059669', '#ecfdf5'),
            'station_config': ('#4f46e5', '#eef2ff'),
            'dut_config': ('#0284c7', '#f0f9ff'),
            'db_backup': ('#059669', '#ecfdf5'),
            'downtime': ('#d97706', '#fffbeb'),
        }
        for i, e in enumerate(entries):
            text = e.get('text', '')
            if e.get('asset'):
                text += f" [asset: {e['asset']}]"
            if e.get('corrects'):
                text += f" (corrects #{e['corrects']})"
            if e.get('changed_files'):
                text += f" [{', '.join(e['changed_files'])}]"
            fg, bg = type_colors.get(e.get('type', ''), ('#475569', '#f1f5f9'))
            log_rows.append([
                e.get('time', '')[:16],
                pill(e.get('type_label', e.get('type', '')), fg, bg),
                e.get('category', '') or '-',
                P(text, compact_val),
                e.get('operator', '') or '-',
            ])
            if e.get('result') in ('FAIL', 'ERROR', 'expired', 'failed') or e.get('type') in ('drift_detected', 'software_modified'):
                log_hl[i] = '#fef2f2'
        story.append(styled_table(
            ['Time', 'Type', 'Category / Item', 'Details', 'Operator'],
            log_rows,
            [26 * mm, 29 * mm, 30 * mm, 78 * mm, 23 * mm],
            log_hl,
        ))
    else:
        story.append(P('No maintenance or station events recorded in this period.', small))

    def add_page_chrome(canvas, d):
        canvas.saveState()
        page_w, page_h = A4
        header_top = page_h - 6.0 * mm
        if has_classification:
            cls_parts = [
                f"{prefix}: {val}"
                for prefix, val in (
                    ('Security Classification', sec_cls),
                    ('Corporate Classification', corp_cls),
                )
                if val
            ]
            canvas.setFillColor(colors.HexColor('#475569'))
            canvas.setFont(font, 7.6)
            canvas.drawCentredString(page_w / 2.0, page_h - 7.5 * mm, '   |   '.join(cls_parts))
            header_top = page_h - 10.5 * mm

        header_h = 11.5 * mm
        header_line_y = header_top - header_h
        text_x = d.leftMargin
        if logo is not None:
            logo_y = header_line_y + (header_h - logo.height) / 2.0 + 0.6 * mm
            logo.draw(canvas, d.leftMargin, logo_y)
            text_x = d.leftMargin + logo.width + 3.5 * mm

        canvas.setFillColor(colors.HexColor('#111827'))
        canvas.setFont(bold, 11.5)
        canvas.drawString(text_x, header_top - 4.8 * mm, _pdf_text(tester_name))
        canvas.setFillColor(colors.HexColor('#64748b'))
        canvas.setFont(font, 7.4)
        sub_line = f"{company_name}  |  {header_subtitle}" if company_name else header_subtitle
        canvas.drawString(text_x, header_top - 8.8 * mm, _pdf_text(sub_line))

        right_x = page_w - d.rightMargin
        canvas.setFillColor(colors.HexColor('#334155'))
        canvas.setFont(bold, 7.2)
        canvas.drawRightString(right_x, header_top - 4.2 * mm, _pdf_text(f"STATION: {station_id_str}"))
        canvas.setFillColor(colors.HexColor('#64748b'))
        canvas.setFont(font, 7.2)
        canvas.drawRightString(right_x, header_top - 8.4 * mm, _pdf_text(f"PERIOD: {period}  |  {generated}"))

        canvas.setStrokeColor(colors.HexColor('#4f46e5'))
        canvas.setLineWidth(1.3)
        canvas.line(d.leftMargin, header_line_y, right_x, header_line_y)

        canvas.setStrokeColor(colors.HexColor('#dbe3ef'))
        canvas.setLineWidth(0.5)
        canvas.line(d.leftMargin, footer_line_y, page_w - d.rightMargin, footer_line_y)
        canvas.setFillColor(colors.HexColor('#64748b'))
        canvas.setFont(font, 7.6)
        left_parts = [p for p in (company_name, tester_name, f"Station {station_id_str}") if p]
        canvas.drawString(d.leftMargin, footer_meta_y, '  |  '.join(left_parts))
        canvas.drawRightString(page_w - d.rightMargin, footer_meta_y, f"Page {d.page}")
        if footer_para is not None:
            footer_para.drawOn(canvas, d.leftMargin, footer_bottom)
        canvas.restoreState()

    class _DemoOverlayCanvas(pdfcanvas.Canvas):
        def showPage(self):
            if is_demo:
                page_w, page_h = A4
                self.saveState()
                self.translate(page_w / 2.0, page_h / 2.0)
                self.rotate(35)
                if hasattr(self, 'setFillAlpha'):
                    self.setFillAlpha(0.18)
                self.setFillColor(colors.HexColor('#dc2626'))
                self.setFont(bold, 72)
                self.drawCentredString(0, 8 * mm, 'DEMO')
                self.setFont(bold, 18)
                self.drawCentredString(0, -10 * mm, 'SIMULATED STATION')
                self.restoreState()
            super().showPage()

    doc.build(story, onFirstPage=add_page_chrome, onLaterPages=add_page_chrome, canvasmaker=_DemoOverlayCanvas)
    return buf.getvalue()
