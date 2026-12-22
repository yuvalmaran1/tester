import mimetypes
import os
from importlib.metadata import version
import plotly.graph_objects as go
import plotly.offline
from collections import Counter
from .TestRun import TestRun
from .TestProgram import run_kind_label
from .pdf_images import PdfLogo
import pathlib
from datetime import datetime, timedelta
import tempfile
import base64
from html import escape as html_escape
import io
import json
import math
import unicodedata
from xml.sax.saxutils import escape

import reportlab
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.graphics.shapes import Drawing, Circle, Line, Polygon, PolyLine, Rect, String
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas as pdfcanvas
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image, PageBreak


class TestReport:
    LOGO_PATH = pathlib.Path(__file__).parent.resolve().joinpath('Assets').joinpath('tester.png')
    DUT_IMAGE_PATH = pathlib.Path(__file__).parent.resolve().joinpath('Assets').joinpath('dut.png')

    # Inline SVG logo — chip/IC with test waveform, indigo gradient
    LOGO_SVG = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" fill="none"'
        ' class="logo" aria-hidden="true">'
        '<defs>'
        '<linearGradient id="rpt_bg" x1="0" y1="0" x2="1" y2="1">'
        '<stop offset="0%" stop-color="#6366f1"/>'
        '<stop offset="100%" stop-color="#4338ca"/>'
        '</linearGradient>'
        '<linearGradient id="rpt_wave" x1="0" y1="0" x2="1" y2="0">'
        '<stop offset="0%" stop-color="#a5b4fc"/>'
        '<stop offset="100%" stop-color="#e0e7ff"/>'
        '</linearGradient>'
        '</defs>'
        '<rect x="14" y="14" width="36" height="36" rx="5" fill="url(#rpt_bg)"/>'
        '<rect x="20" y="20" width="24" height="24" rx="2" fill="#0d1117" opacity="0.5"/>'
        '<rect x="6"  y="21" width="8" height="3" rx="1.5" fill="#818cf8"/>'
        '<rect x="6"  y="28" width="8" height="3" rx="1.5" fill="#818cf8"/>'
        '<rect x="6"  y="35" width="8" height="3" rx="1.5" fill="#818cf8"/>'
        '<rect x="6"  y="42" width="8" height="3" rx="1.5" fill="#818cf8"/>'
        '<rect x="50" y="21" width="8" height="3" rx="1.5" fill="#818cf8"/>'
        '<rect x="50" y="28" width="8" height="3" rx="1.5" fill="#818cf8"/>'
        '<rect x="50" y="35" width="8" height="3" rx="1.5" fill="#818cf8"/>'
        '<rect x="50" y="42" width="8" height="3" rx="1.5" fill="#818cf8"/>'
        '<rect x="21" y="6"  width="3" height="8" rx="1.5" fill="#818cf8"/>'
        '<rect x="28" y="6"  width="3" height="8" rx="1.5" fill="#818cf8"/>'
        '<rect x="35" y="6"  width="3" height="8" rx="1.5" fill="#818cf8"/>'
        '<rect x="42" y="6"  width="3" height="8" rx="1.5" fill="#818cf8"/>'
        '<rect x="21" y="50" width="3" height="8" rx="1.5" fill="#818cf8"/>'
        '<rect x="28" y="50" width="3" height="8" rx="1.5" fill="#818cf8"/>'
        '<rect x="35" y="50" width="3" height="8" rx="1.5" fill="#818cf8"/>'
        '<rect x="42" y="50" width="3" height="8" rx="1.5" fill="#818cf8"/>'
        '<polyline points="22,32 24,32 25,26 27,38 29,26 31,38 33,26 35,38 36,32 42,32"'
        ' stroke="url(#rpt_wave)" stroke-width="2"'
        ' stroke-linecap="round" stroke-linejoin="round"/>'
        '</svg>'
    )

    # Same SVG as base64 data URI for the tab favicon
    _FAVICON_B64 = None  # lazily computed

    # Dark colour palette — mirrors the frontend
    RESULT_COLORS = {
        'PASS':     {'color': '#10b981', 'bg': 'rgba(16,185,129,0.15)',   'border': 'rgba(16,185,129,0.3)'},
        'FAIL':     {'color': '#ef4444', 'bg': 'rgba(239,68,68,0.15)',    'border': 'rgba(239,68,68,0.3)'},
        'ERROR':      {'color': '#f59e0b', 'bg': 'rgba(245,158,11,0.15)',   'border': 'rgba(245,158,11,0.3)'},
        'INCOMPLETE': {'color': '#f97316', 'bg': 'rgba(249,115,22,0.15)',   'border': 'rgba(249,115,22,0.3)'},
        'INVALID':    {'color': '#e11d48', 'bg': 'rgba(225,29,72,0.15)',    'border': 'rgba(225,29,72,0.35)'},
        'INFOONLY':   {'color': '#60a5fa', 'bg': 'rgba(96,165,250,0.15)',   'border': 'rgba(96,165,250,0.3)'},
        'SKIPPED':  {'color': '#64748b', 'bg': 'rgba(100,116,139,0.15)', 'border': 'rgba(100,116,139,0.3)'},
        'ABORTED':  {'color': '#a78bfa', 'bg': 'rgba(167,139,250,0.15)', 'border': 'rgba(167,139,250,0.3)'},
        'UNKNOWN':  {'color': '#64748b', 'bg': 'rgba(100,116,139,0.15)', 'border': 'rgba(100,116,139,0.3)'},
    }
    DEFAULT_PALETTE = {'color': '#818cf8', 'bg': 'rgba(129,140,248,0.15)', 'border': 'rgba(129,140,248,0.3)'}

    # Plotly layout overrides per HTML report theme (applied with Plotly.relayout on toggle)
    DEFAULT_THEME = 'light'
    PLOT_THEMES = {
        'light': {
            'paper_bgcolor': '#ffffff',
            'plot_bgcolor': '#f8fafc',
            'font.color': '#526077',
            'legend.font.color': '#526077',
            'title.font.color': '#172033',
            'xaxis.gridcolor': '#e2e8f0',
            'xaxis.zerolinecolor': '#cbd5e1',
            'yaxis.gridcolor': '#e2e8f0',
            'yaxis.zerolinecolor': '#cbd5e1',
        },
        'dark': {
            'paper_bgcolor': '#161b2e',
            'plot_bgcolor': '#0d1117',
            'font.color': '#94a3b8',
            'legend.font.color': '#94a3b8',
            'title.font.color': '#e2e8f0',
            'xaxis.gridcolor': '#1e2d40',
            'xaxis.zerolinecolor': '#2d3748',
            'yaxis.gridcolor': '#1e2d40',
            'yaxis.zerolinecolor': '#2d3748',
        },
    }
    PDF_FONT = "VeraSans"
    PDF_FONT_BOLD = "VeraSans-Bold"

    CLASSIFICATION_COLORS = {
        'Public':       ('#059669', '#ecfdf5'),
        'Unclassified': ('#059669', '#ecfdf5'),
        'Internal':     ('#2563eb', '#eff6ff'),
        'Confidential': ('#d97706', '#fffbeb'),
        'Restricted':   ('#d97706', '#fffbeb'),
        'Secret':       ('#dc2626', '#fef2f2'),
        'Top-Secret':   ('#991b1b', '#fee2e2'),
    }

    def __init__(self, run: TestRun, path: str = None, config=None) -> None:
        self.run = run
        self.path = path
        self.config = config

    def _report_info(self) -> dict:
        meta = getattr(self.run, 'metadata', None) or {}
        stored = meta.get('_report_info') if isinstance(meta, dict) else {}
        if not isinstance(stored, dict):
            stored = {}
        cfg = self.config
        def pick(key, cfg_attr=None):
            val = stored.get(key)
            if val:
                return str(val)
            if cfg is not None:
                cval = getattr(cfg, cfg_attr or key, None)
                if cval:
                    return str(cval)
            return ''

        return {
            'company_name': pick('company_name'),
            'company_logo': str(getattr(cfg, 'company_logo', '') or '') if cfg is not None else '',
            'dut_revision': pick('dut_revision'),
            'tester_part_number': pick('tester_part_number'),
            'tester_revision': pick('tester_revision'),
            'station_serial_number': pick('station_serial_number'),
            'tester_sw_name': pick('tester_sw_name'),
            'tester_sw_part_number': pick('tester_sw_part_number'),
            'tester_sw_revision': pick('tester_sw_revision'),
            'config_name': pick('config_name'),
            'config_part_number': pick('config_part_number'),
            'config_revision': pick('config_revision'),
            'report_form_version': pick('report_form_version'),
            'corporate_classification': pick('corporate_classification'),
            'security_classification': pick('security_classification'),
            'report_footer': pick('report_footer'),
            'demo_mode': bool(
                stored.get('demo_mode')
                or getattr(self.run, 'lock_status', '') == 'demo'
                or (cfg is not None and getattr(cfg, 'demo_mode', False))
            ),
        }

    def _public_metadata(self) -> dict:
        meta = getattr(self.run, 'metadata', None)
        if not isinstance(meta, dict):
            return {}
        return {k: v for k, v in meta.items() if k != '_report_info'}

    def _classification_colors(self, label: str):
        return self.CLASSIFICATION_COLORS.get(label, ('#475569', '#f1f5f9'))

    def _company_logo_html(self, logo_path: str, company_name: str) -> str:
        if logo_path and os.path.isfile(logo_path):
            mime, _ = mimetypes.guess_type(logo_path)
            if not mime:
                mime = 'image/svg+xml' if logo_path.lower().endswith('.svg') else 'image/png'
            b64 = self._encode_image(logo_path)
            if b64:
                alt = html_escape(company_name or 'Company Logo')
                return f'<img src="data:{mime};base64,{b64}" class="company-logo" alt="{alt}">'
        return TestReport.LOGO_SVG

    def generate(self) -> str:
        html_content = self._generate_html_string(None)
        if self.path:
            with open(self.path, 'w', encoding='utf-8') as f:
                f.write(html_content)
        return html_content

    def generate_pdf(self) -> bytes:
        """Generate a light, print-oriented counterpart to the HTML report."""
        self._register_pdf_fonts()
        info = self._report_info()
        report_footer = info['report_footer']
        sec_cls = info['security_classification']
        corp_cls = info['corporate_classification']
        has_classification = bool(sec_cls or corp_cls)
        styles = getSampleStyleSheet()
        content_width = 186 * mm
        half_width = 91 * mm
        col_gap = 4 * mm
        footer_style = ParagraphStyle(
            "ReportFooter",
            parent=styles["BodyText"],
            fontName=self.PDF_FONT,
            fontSize=6.2,
            leading=7.4,
            textColor=colors.HexColor("#64748b"),
            alignment=TA_LEFT,
        )
        footer_para = None
        footer_h = 0.0
        if report_footer:
            footer_para = Paragraph(escape(self._pdf_safe_text(report_footer)), footer_style)
            _, footer_h = footer_para.wrap(content_width, 40 * mm)
        footer_bottom = 3.5 * mm
        footer_meta_y = (footer_bottom + footer_h + 2.0 * mm) if footer_para is not None else 5.5 * mm
        footer_line_y = (footer_meta_y + 3.4 * mm) if footer_para is not None else 9.0 * mm
        bottom_margin = (footer_line_y + 3.0 * mm) if footer_para is not None else 14 * mm

        output = io.BytesIO()
        document = SimpleDocTemplate(
            output,
            pagesize=A4,
            rightMargin=12 * mm,
            leftMargin=12 * mm,
            topMargin=(28 * mm if has_classification else 25 * mm),
            bottomMargin=bottom_margin,
            title=f"Test Report - {self.run.tester}",
            author=info['company_name'] or "Tester",
        )
        title_style = ParagraphStyle(
            "ReportTitle",
            parent=styles["Title"],
            fontName=self.PDF_FONT_BOLD,
            fontSize=15,
            leading=18,
            alignment=TA_LEFT,
            textColor=colors.HexColor("#111827"),
            spaceAfter=1 * mm,
        )
        body_style = ParagraphStyle(
            "ReportBody",
            parent=styles["BodyText"],
            fontName=self.PDF_FONT,
            fontSize=8.0,
            leading=9.8,
            textColor=colors.HexColor("#334155"),
        )
        compact_value_style = ParagraphStyle(
            "ReportCompactValue",
            parent=body_style,
            fontSize=7.4,
            leading=9.0,
            textColor=colors.HexColor("#1e293b"),
        )
        hash_value_style = ParagraphStyle(
            "ReportHashValue",
            parent=compact_value_style,
            fontSize=6.6,
            leading=8.2,
            textColor=colors.HexColor("#475569"),
        )
        label_style = ParagraphStyle(
            "ReportLabel",
            parent=body_style,
            fontName=self.PDF_FONT_BOLD,
            fontSize=7.0,
            leading=8.6,
            textColor=colors.HexColor("#64748b"),
            uppercase=True,
        )
        table_header_style = ParagraphStyle(
            "TableHeader",
            parent=body_style,
            fontName=self.PDF_FONT_BOLD,
            fontSize=8.0,
            leading=9.8,
            textColor=colors.white,
            alignment=TA_CENTER,
        )
        heading_style = ParagraphStyle(
            "ReportHeading",
            parent=styles["Heading2"],
            fontName=self.PDF_FONT_BOLD,
            fontSize=8.0,
            leading=9.8,
            textColor=colors.HexColor("#4f46e5"),
            spaceBefore=1 * mm,
            spaceAfter=1 * mm,
        )
        section_heading_style = ParagraphStyle(
            "ReportSectionHeading",
            parent=heading_style,
            fontSize=9.0,
            leading=11,
            spaceBefore=0,
            spaceAfter=2 * mm,
        )

        def paragraph(value, style=body_style):
            return Paragraph(escape(self._pdf_safe_text(value)), style)

        def result_badge(result_name):
            badge_style = ParagraphStyle(
                f"ResultBadge{result_name}",
                parent=label_style,
                fontName=self.PDF_FONT_BOLD,
                fontSize=7.8,
                leading=9.5,
                alignment=TA_CENTER,
                textColor=colors.HexColor(self._pdf_result_color(result_name)),
            )
            return Table(
                [[paragraph(result_name, badge_style)]],
                colWidths=[18 * mm],
                style=TableStyle([
                    ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor(self._pdf_result_background(result_name))),
                    ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor(self._pdf_result_color(result_name))),
                    ("LEFTPADDING", (0, 0), (-1, -1), 2),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 2),
                    ("TOPPADDING", (0, 0), (-1, -1), 1),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 1),
                ]),
            )

        def _value_paragraph(label, value):
            text = str(value) if value is not None else ""
            if "hash" in label.lower() and len(text) > 24:
                return paragraph(text, hash_value_style)
            return paragraph(text, compact_value_style)

        def info_panel(title, rows, side_content=None, panel_width=content_width, columns=1):
            inner_width = panel_width - 7 * mm
            if columns == 2 and not side_content:
                mid = (len(rows) + 1) // 2
                left_rows = rows[:mid]
                right_rows = rows[mid:]
                grid_rows = []
                for idx in range(mid):
                    ll, lv = left_rows[idx]
                    if idx < len(right_rows):
                        rl, rv = right_rows[idx]
                        r_cells = [paragraph(rl.upper(), label_style), _value_paragraph(rl, rv)]
                    else:
                        r_cells = ["", ""]
                    grid_rows.append([
                        paragraph(ll.upper(), label_style),
                        _value_paragraph(ll, lv),
                        "",
                        r_cells[0],
                        r_cells[1],
                    ])
                col_w = (inner_width - 4 * mm) / 2.0
                lbl_w = 27 * mm
                val_w = col_w - lbl_w
                body = Table(
                    grid_rows,
                    colWidths=[lbl_w, val_w, 4 * mm, lbl_w, val_w],
                    style=TableStyle([
                        ("VALIGN", (0, 0), (-1, -1), "TOP"),
                        ("LEFTPADDING", (0, 0), (-1, -1), 0),
                        ("RIGHTPADDING", (0, 0), (-1, -1), 1 * mm),
                        ("TOPPADDING", (0, 0), (-1, -1), 0.7 * mm),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 0.7 * mm),
                        ("LINEBELOW", (0, 0), (1, -1), 0.25, colors.HexColor("#e2e8f0")),
                        ("LINEBELOW", (3, 0), (4, -1), 0.25, colors.HexColor("#e2e8f0")),
                    ]),
                )
            else:
                info_rows = [
                    [paragraph(label.upper(), label_style), _value_paragraph(label, value)]
                    for label, value in rows
                ]
                if side_content:
                    img_col = 38 * mm
                    text_col = inner_width - img_col - 2 * mm
                    info_widths = [29 * mm, text_col - 29 * mm]
                else:
                    info_widths = [32 * mm, inner_width - 32 * mm]
                info_table = Table(info_rows, colWidths=info_widths, style=TableStyle([
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 0),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 1 * mm),
                    ("TOPPADDING", (0, 0), (-1, -1), 0.7 * mm),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 0.7 * mm),
                    ("LINEBELOW", (0, 0), (-1, -1), 0.25, colors.HexColor("#e2e8f0")),
                ]))
                if side_content:
                    body = Table(
                        [[info_table, side_content]],
                        colWidths=[inner_width - 38 * mm, 38 * mm],
                        style=TableStyle([
                            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                            ("ALIGN", (1, 0), (1, 0), "CENTER"),
                            ("LEFTPADDING", (0, 0), (-1, -1), 0),
                            ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                            ("TOPPADDING", (0, 0), (-1, -1), 0),
                            ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
                        ]),
                    )
                else:
                    body = info_table
            panel_rows = [[paragraph(title.upper(), heading_style)], [body]]
            return Table(panel_rows, colWidths=[panel_width], style=TableStyle([
                ("BACKGROUND", (0, 0), (-1, -1), colors.white),
                ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#dbe3ef")),
                ("LEFTPADDING", (0, 0), (-1, -1), 3.5 * mm),
                ("RIGHTPADDING", (0, 0), (-1, -1), 3.5 * mm),
                ("TOPPADDING", (0, 0), (-1, 0), 1.4 * mm),
                ("BOTTOMPADDING", (0, 0), (-1, 0), 0.5 * mm),
                ("TOPPADDING", (0, 1), (-1, 1), 0.5 * mm),
                ("BOTTOMPADDING", (0, 1), (-1, 1), 1.8 * mm),
            ]))

        duration = self._format_duration(self.run.start_date, self.run.end_date)
        generated = self.run.end_date.strftime("%d %b %Y, %H:%M") if self.run.end_date else ""
        run_id_str = str(self.run.run_id or "-")
        station_id_str = getattr(self.run, "station_id", "") or getattr(self.run, "hostname", "") or "-"
        company_name = info['company_name']
        company_logo_path = info['company_logo']
        logo = PdfLogo.load(company_logo_path, 38 * mm, 9.5 * mm)
        subtitle_parts = ["Test Execution Report"]
        if info['report_form_version']:
            subtitle_parts.append(f"Form Version {info['report_form_version']}")
        header_subtitle = "  |  ".join(subtitle_parts)

        stats_count = Counter(result.result.name for result in self.run.test_results)
        stat_items = [
            (self.run.result.name, "OVERALL RESULT", self._pdf_result_color(self.run.result.name)),
            (len(self.run.test_results), "TESTS EXECUTED", "#4f46e5"),
            (stats_count.get("PASS", 0), "PASSED", "#059669"),
            (stats_count.get("FAIL", 0), "FAILED", "#dc2626"),
            (stats_count.get("ERROR", 0), "ERRORS", "#d97706"),
            (duration, "DURATION", "#0891b2"),
        ]
        stat_cells = []
        stat_card_w = (content_width - 5 * 1.5 * mm) / 6.0
        for value, label, color in stat_items:
            value_style = ParagraphStyle(
                f"StatValue{label}", parent=title_style, alignment=TA_CENTER,
                fontSize=12.5, leading=14.5, spaceAfter=0, textColor=colors.HexColor(color),
            )
            stat_cells.append(Table(
                [[paragraph(value, value_style)], [paragraph(label, ParagraphStyle(
                    f"StatLabel{label}", parent=label_style, alignment=TA_CENTER, fontSize=5.8, leading=7.2,
                ))]],
                colWidths=[stat_card_w],
                style=TableStyle([
                    ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#f8fafc")),
                    ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#dbe3ef")),
                    ("LEFTPADDING", (0, 0), (-1, -1), 1 * mm),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 1 * mm),
                    ("TOPPADDING", (0, 0), (-1, 0), 1.8 * mm),
                    ("BOTTOMPADDING", (0, 0), (-1, 0), 0.4 * mm),
                    ("TOPPADDING", (0, 1), (-1, 1), 0.2 * mm),
                    ("BOTTOMPADDING", (0, 1), (-1, 1), 1.6 * mm),
                ]),
            ))
        stats = Table([stat_cells], colWidths=[content_width / 6.0] * 6, style=TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 0.75 * mm),
            ("RIGHTPADDING", (0, 0), (-1, -1), 0.75 * mm),
            ("TOPPADDING", (0, 0), (-1, -1), 0),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
        ]))

        serial_number = getattr(self.run, "serial_number", "") or "-"
        operator = getattr(self.run, "operator", "") or "-"
        config_hash = getattr(self.run, "config_hash", "") or "-"
        station_hash = getattr(self.run, "station_config_hash", "") or "-"
        started = self.run.start_date.strftime("%H:%M:%S  %d/%m/%Y") if self.run.start_date else "-"
        if self.run.start_date and self._utc_offset_label():
            started += f"  ({self._utc_offset_label()})"
        dut_image_path = self.run.dut_image if os.path.isfile(self.run.dut_image) else self.DUT_IMAGE_PATH
        dut_image = self._pdf_image(dut_image_path, max_width=36 * mm, max_height=28 * mm)
        dut_rows = [
            ("Name", self.run.dut),
            ("Description", self.run.dut_desc),
            ("Part Number", self.run.dut_product_id),
        ]
        if info['dut_revision']:
            dut_rows.append(("Revision", info['dut_revision']))
        dut_rows.append(("Serial Number", serial_number))
        dut_panel = info_panel("Device Under Test", dut_rows, side_content=dut_image, panel_width=content_width)

        program_rows = [
            ("Program", self.run.program),
            ("Description", self.run.program_desc),
            ("Kind", run_kind_label(getattr(self.run, 'run_kind', ''))),
            ("Start Time", started),
            ("Operator", operator),
        ]
        if info['config_name']:
            cfg_meta = info['config_name']
            extras = [p for p in (info['config_part_number'], f"Rev {info['config_revision']}" if info['config_revision'] else "") if p]
            if extras:
                cfg_meta = f"{cfg_meta} ({', '.join(extras)})"
            program_rows.append(("Configuration", cfg_meta))
        elif info['config_part_number'] or info['config_revision']:
            extras = [p for p in (info['config_part_number'], f"Rev {info['config_revision']}" if info['config_revision'] else "") if p]
            program_rows.append(("Configuration", ", ".join(extras)))
        program_rows.extend([
            ("Config Hash", config_hash),
            ("Station Hash", station_hash),
        ])
        program_panel = info_panel("Test Program", program_rows, panel_width=content_width)

        fw_ver = getattr(self.run, "framework_version", "") or "-"
        station_panel = info_panel(
            "Test Station",
            self._station_rows(self.run.tester_ver or "-", fw_ver),
            panel_width=content_width,
            columns=2,
        )
        abort_reason = getattr(self.run, "abort_reason", "")
        stopped_panel = None
        if abort_reason:
            stopped_panel = info_panel(
                "Run Stopped",
                [
                    ("Reason", abort_reason),
                    ("Stopped By", getattr(self.run, "aborted_by", "") or "-"),
                ],
                panel_width=content_width,
                columns=2,
            )

        story = []

        lock_status = getattr(self.run, "lock_status", "") or ""
        lock_details = getattr(self.run, "lock_details", None) or {}
        is_demo = bool(info.get('demo_mode'))
        if is_demo:
            banner_title = ParagraphStyle(
                "DemoBannerTitle", parent=body_style, fontName=self.PDF_FONT_BOLD,
                fontSize=8.8, leading=10.5, textColor=colors.HexColor("#991b1b"),
            )
            banner_body = ParagraphStyle(
                "DemoBannerBody", parent=body_style, fontSize=7.6, leading=9.5,
                textColor=colors.HexColor("#7f1d1d"),
            )
            banner = Table(
                [[[
                    Paragraph("DEMO MODE — SIMULATED HARDWARE — NOT FOR DUT ACCEPTANCE", banner_title),
                    Paragraph(
                        "This run was executed in Demo Mode without real test hardware or a physical DUT. "
                        "Results are simulated and MUST NOT be used for formal DUT acceptance.",
                        banner_body,
                    ),
                ]]],
                colWidths=[content_width],
                style=TableStyle([
                    ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#fef2f2")),
                    ("BOX", (0, 0), (-1, -1), 1.2, colors.HexColor("#dc2626")),
                    ("LEFTPADDING", (0, 0), (-1, -1), 3.5 * mm),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 3.5 * mm),
                    ("TOPPADDING", (0, 0), (-1, -1), 1.8 * mm),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 1.8 * mm),
                ]),
            )
            story.extend([banner, Spacer(1, 2.5 * mm)])
        elif lock_status == "drifted":
            devs = lock_details.get("deviations") or []
            dev_text = "; ".join(str(d) for d in devs) if devs else "Configuration or files changed since lock"
            banner_title = ParagraphStyle(
                "LockBannerRedTitle", parent=body_style, fontName=self.PDF_FONT_BOLD,
                fontSize=8.8, leading=10.5, textColor=colors.HexColor("#991b1b"),
            )
            banner_body = ParagraphStyle(
                "LockBannerRedBody", parent=body_style, fontSize=7.6, leading=9.5,
                textColor=colors.HexColor("#7f1d1d"),
            )
            banner = Table(
                [[[
                    Paragraph("CONFIGURATION DEVIATION — DO NOT ACCEPT DUT", banner_title),
                    Paragraph(
                        f"Station was sealed by {escape(lock_details.get('locked_by') or 'admin')} "
                        f"({escape(lock_details.get('locked_at') or '-')}), but drifted: {escape(dev_text)}",
                        banner_body,
                    ),
                ]]],
                colWidths=[content_width],
                style=TableStyle([
                    ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#fef2f2")),
                    ("BOX", (0, 0), (-1, -1), 1.2, colors.HexColor("#dc2626")),
                    ("LEFTPADDING", (0, 0), (-1, -1), 3.5 * mm),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 3.5 * mm),
                    ("TOPPADDING", (0, 0), (-1, -1), 1.8 * mm),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 1.8 * mm),
                ]),
            )
            story.extend([banner, Spacer(1, 2.5 * mm)])
        elif lock_status == "unlocked":
            banner_title = ParagraphStyle(
                "LockBannerAmberTitle", parent=body_style, fontName=self.PDF_FONT_BOLD,
                fontSize=8.8, leading=10.5, textColor=colors.HexColor("#92400e"),
            )
            banner_body = ParagraphStyle(
                "LockBannerAmberBody", parent=body_style, fontSize=7.6, leading=9.5,
                textColor=colors.HexColor("#78350f"),
            )
            banner = Table(
                [[[
                    Paragraph("UNQUALIFIED / UNLOCKED STATION — NOT FOR DUT ACCEPTANCE", banner_title),
                    Paragraph(
                        "This station was not locked by an administrator when this run executed. "
                        "Results may not be used for formal DUT acceptance.",
                        banner_body,
                    ),
                ]]],
                colWidths=[content_width],
                style=TableStyle([
                    ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#fffbeb")),
                    ("BOX", (0, 0), (-1, -1), 1.0, colors.HexColor("#d97706")),
                    ("LEFTPADDING", (0, 0), (-1, -1), 3.5 * mm),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 3.5 * mm),
                    ("TOPPADDING", (0, 0), (-1, -1), 1.8 * mm),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 1.8 * mm),
                ]),
            )
            story.extend([banner, Spacer(1, 2.5 * mm)])

        story.extend([
            stats, Spacer(1, 3.5 * mm),
            dut_panel, Spacer(1, 3.5 * mm),
            program_panel, Spacer(1, 3.5 * mm),
            station_panel,
        ])

        if stopped_panel is not None:
            story.extend([Spacer(1, 3 * mm), stopped_panel])

        cal_panel = self._pdf_calibration_panel(paragraph, label_style, heading_style, body_style, content_width)
        if cal_panel is not None:
            story.extend([Spacer(1, 3 * mm), cal_panel])
        ref_panel = self._pdf_reference_panel(paragraph, label_style, heading_style, body_style, content_width)
        if ref_panel is not None:
            story.extend([Spacer(1, 3 * mm), ref_panel])

        extra_panels = []
        if self.run.program_attr:
            extra_panels.append((
                "Program Attributes",
                [(str(k), str(v)) for k, v in self.run.program_attr.items()],
            ))
        metadata = self._public_metadata()
        if metadata:
            extra_panels.append((
                "Run Metadata",
                [(str(k), self._metadata_value_str(v)) for k, v in metadata.items()],
            ))
        for title_ex, rows_ex in extra_panels:
            cols_ex = 2 if len(rows_ex) > 2 else 1
            story.extend([
                Spacer(1, 3 * mm),
                info_panel(title_ex, rows_ex, panel_width=content_width, columns=cols_ex),
            ])

        # Start Detailed Test Results cleanly on a new page, grouped by suite
        story.append(PageBreak())
        story.append(Paragraph("Detailed Test Results", section_heading_style))
        suite_header_style = ParagraphStyle(
            "SuiteGroupHeader",
            parent=body_style,
            fontName=self.PDF_FONT_BOLD,
            fontSize=8.0,
            leading=10.0,
            textColor=colors.HexColor("#3730a3"),
        )
        suite_results_map = self._suite_results_map(
            [r.to_dict() for r in self.run.test_results]
        )
        result_rows = [[paragraph(value, table_header_style) for value in (
            "Time", "Name", "Min", "Value", "Max", "Unit", "Result", "Comment"
        )]]
        suite_row_indices = []
        result_row_indices = []
        plot_row_indices = []
        current_suite = None
        for result in self.run.test_results:
            result_dict = result.to_dict()
            suite_name = (result_dict.get("Suite") or "").strip()
            if suite_name and suite_name != current_suite:
                current_suite = suite_name
                suite_eval = suite_results_map.get(suite_name, "")
                suite_row_indices.append(len(result_rows))
                result_rows.append([
                    paragraph(suite_name, suite_header_style),
                    "", "", "", "", "",
                    result_badge(suite_eval) if suite_eval else "",
                    "",
                ])
            elapsed = ""
            if self.run.start_date and result.date:
                elapsed = str(timedelta(seconds=max(0, int((result.date - self.run.start_date).total_seconds()))))
            result_row_indices.append(len(result_rows))
            result_rows.append([
                paragraph(elapsed),
                paragraph(result_dict["Name"]),
                paragraph(self._pdf_display_value(result_dict["Min"], result_dict.get("Decimals"))),
                paragraph(self._pdf_display_value(result_dict["Value"], result_dict.get("Decimals"))),
                paragraph(self._pdf_display_value(result_dict["Max"], result_dict.get("Decimals"))),
                paragraph(result_dict["Unit"]),
                result_badge(result_dict["Result"]),
                paragraph(result_dict["Comment"]),
            ])
            if result.result_type == "numeric2d" and getattr(result, "plot_data", None):
                plot_row_indices.append(len(result_rows))
                result_rows.append([
                    self._pdf_plot_drawing(result.plot_data, result.result.name, width=content_width, height=58 * mm),
                    "", "", "", "", "", "", "",
                ])
        result_table = Table(
            result_rows,
            colWidths=[14 * mm, 44 * mm, 15 * mm, 21 * mm, 15 * mm, 12 * mm, 19 * mm, 46 * mm],
            repeatRows=1,
        )
        result_style = self._pdf_table_style()
        for row_index in suite_row_indices:
            result_style.add("SPAN", (0, row_index), (5, row_index))
            result_style.add("BACKGROUND", (0, row_index), (-1, row_index), colors.HexColor("#eef2ff"))
            result_style.add("VALIGN", (0, row_index), (-1, row_index), "MIDDLE")
            result_style.add("ALIGN", (6, row_index), (6, row_index), "CENTER")
            result_style.add("LINEABOVE", (0, row_index), (-1, row_index), 0.6, colors.HexColor("#c7d2fe"))
            result_style.add("LINEBELOW", (0, row_index), (-1, row_index), 0.6, colors.HexColor("#c7d2fe"))
            result_style.add("TOPPADDING", (0, row_index), (-1, row_index), 1.4 * mm)
            result_style.add("BOTTOMPADDING", (0, row_index), (-1, row_index), 1.4 * mm)
            result_style.add("LEFTPADDING", (0, row_index), (0, row_index), 2.5 * mm)
        for row_index in result_row_indices:
            result_style.add("VALIGN", (0, row_index), (-1, row_index), "MIDDLE")
        for row_index in plot_row_indices:
            result_style.add("SPAN", (0, row_index), (-1, row_index))
            result_style.add("BACKGROUND", (0, row_index), (-1, row_index), colors.HexColor("#f8fafc"))
            result_style.add("LEFTPADDING", (0, row_index), (-1, row_index), 0)
            result_style.add("RIGHTPADDING", (0, row_index), (-1, row_index), 0)
            result_style.add("TOPPADDING", (0, row_index), (-1, row_index), 3 * mm)
            result_style.add("BOTTOMPADDING", (0, row_index), (-1, row_index), 3 * mm)
        result_table.setStyle(result_style)
        story.append(result_table)

        def add_page_chrome(canvas, doc):
            canvas.saveState()
            page_w, page_h = A4
            content_w = page_w - doc.leftMargin - doc.rightMargin

            # Top classification header on every page (plain text, commercial + secrecy)
            header_top = page_h - 6.0 * mm
            if has_classification:
                cls_parts = [
                    f"{prefix}: {val}"
                    for prefix, val in (
                        ("Security Classification", sec_cls),
                        ("Corporate Classification", corp_cls),
                    )
                    if val
                ]
                canvas.setFillColor(colors.HexColor("#475569"))
                canvas.setFont(self.PDF_FONT, 7.6)
                canvas.drawCentredString(page_w / 2.0, page_h - 7.5 * mm, "   |   ".join(cls_parts))
                header_top = page_h - 10.5 * mm

            # Running header on every page: company logo, tester title, and traceability metadata
            header_h = 11.5 * mm
            header_line_y = header_top - header_h
            text_x = doc.leftMargin
            if logo is not None:
                logo_y = header_line_y + (header_h - logo.height) / 2.0 + 0.6 * mm
                logo.draw(canvas, doc.leftMargin, logo_y)
                text_x = doc.leftMargin + logo.width + 3.5 * mm

            canvas.setFillColor(colors.HexColor("#111827"))
            canvas.setFont(self.PDF_FONT_BOLD, 11.5)
            canvas.drawString(text_x, header_top - 4.8 * mm, self._pdf_safe_text(self.run.tester))
            canvas.setFillColor(colors.HexColor("#64748b"))
            canvas.setFont(self.PDF_FONT, 7.4)
            sub_line = f"{company_name}  |  {header_subtitle}" if company_name else header_subtitle
            canvas.drawString(text_x, header_top - 8.8 * mm, self._pdf_safe_text(sub_line))

            right_x = page_w - doc.rightMargin
            dut_pn_sn = " / ".join(p for p in (self.run.dut_product_id, serial_number) if p and p != "-") or "-"
            canvas.setFillColor(colors.HexColor("#334155"))
            canvas.setFont(self.PDF_FONT_BOLD, 7.2)
            canvas.drawRightString(
                right_x,
                header_top - 4.2 * mm,
                self._pdf_safe_text(f"RUN ID: {run_id_str}  |  STATION: {station_id_str}"),
            )
            canvas.setFillColor(colors.HexColor("#64748b"))
            canvas.setFont(self.PDF_FONT, 7.2)
            canvas.drawRightString(
                right_x,
                header_top - 8.4 * mm,
                self._pdf_safe_text(f"DUT: {dut_pn_sn}  |  {generated}"),
            )

            canvas.setStrokeColor(colors.HexColor("#4f46e5"))
            canvas.setLineWidth(1.3)
            canvas.line(doc.leftMargin, header_line_y, right_x, header_line_y)

            canvas.setStrokeColor(colors.HexColor("#dbe3ef"))
            canvas.setLineWidth(0.5)
            canvas.line(doc.leftMargin, footer_line_y, page_w - doc.rightMargin, footer_line_y)
            canvas.setFillColor(colors.HexColor("#64748b"))
            canvas.setFont(self.PDF_FONT, 7.6)
            left_parts = [p for p in (company_name, self.run.tester, self.run.dut, serial_number) if p]
            canvas.drawString(doc.leftMargin, footer_meta_y, "  |  ".join(left_parts))
            canvas.drawRightString(page_w - doc.rightMargin, footer_meta_y, f"Page {doc.page}")
            if footer_para is not None:
                footer_para.drawOn(canvas, doc.leftMargin, footer_bottom)

            canvas.restoreState()

        font_bold = self.PDF_FONT_BOLD

        class _DemoOverlayCanvas(pdfcanvas.Canvas):
            def showPage(self):
                if is_demo:
                    page_w, page_h = A4
                    self.saveState()
                    self.translate(page_w / 2.0, page_h / 2.0)
                    self.rotate(35)
                    if hasattr(self, "setFillAlpha"):
                        self.setFillAlpha(0.18)
                    self.setFillColor(colors.HexColor("#dc2626"))
                    self.setFont(font_bold, 72)
                    self.drawCentredString(0, 8 * mm, "DEMO")
                    self.setFont(font_bold, 18)
                    self.drawCentredString(0, -10 * mm, "SIMULATED RUN — NOT FOR ACCEPTANCE")
                    self.restoreState()
                super().showPage()

        document.build(
            story,
            onFirstPage=add_page_chrome,
            onLaterPages=add_page_chrome,
            canvasmaker=_DemoOverlayCanvas,
        )
        return output.getvalue()

    def _pdf_calibration_panel(self, paragraph, label_style, heading_style, body_style, width):
        """PDF "Calibration and Self-test" panel: status line plus one row per calibration and the station lock."""
        cal = getattr(self.run, 'calibrations', None) or {}
        rows = self._qualification_rows()
        return self.pdf_qualification_panel(rows, paragraph, label_style, heading_style, body_style, width,
                                            status=self._calibration_status_line(),
                                            status_alert=bool(cal.get('invalid')))

    @classmethod
    def pdf_qualification_panel(cls, rows, paragraph, label_style, heading_style, body_style, width,
                                status='', status_alert=False, show_required=True):
        """The "Calibration and Self-test" panel for a PDF story (run report and maintenance report).

        *rows* come from :meth:`qualification_rows`; *paragraph(text, style)* makes an escaped Paragraph.
        """
        inner = width - 7 * mm
        dash = lambda v: '-' if v in (None, '') else str(v)
        small = ParagraphStyle("CalDetail", parent=body_style, fontSize=6.4, leading=7.8,
                               textColor=colors.HexColor("#64748b"))

        def badge(text, palette):
            style = ParagraphStyle(f"CalBadge{text}", parent=label_style, fontName=cls.PDF_FONT_BOLD,
                                   fontSize=7.0, leading=8.6, alignment=TA_CENTER,
                                   textColor=colors.HexColor(cls._pdf_result_color(palette)))
            return Table([[paragraph(text, style)]], colWidths=[19 * mm], style=TableStyle([
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor(cls._pdf_result_background(palette))),
                ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor(cls._pdf_result_color(palette))),
                ("LEFTPADDING", (0, 0), (-1, -1), 1), ("RIGHTPADDING", (0, 0), (-1, -1), 1),
                ("TOPPADDING", (0, 0), (-1, -1), 1), ("BOTTOMPADDING", (0, 0), (-1, -1), 1),
            ]))

        heads = ["Item", "Kind", "Required", "Result", "Run", "Date", "Operator", "Remaining"]
        fixed = [18 * mm, 16 * mm, 21 * mm, 10 * mm, 27 * mm, 22 * mm, 26 * mm]
        if not show_required:
            del heads[2], fixed[1]
        table_rows = [[paragraph(h.upper(), label_style) for h in heads]]
        for r in rows:
            item = [paragraph(r['item'], body_style)] + ([paragraph(r['detail'], small)] if r['detail'] else [])
            cells = [
                item, paragraph(dash(r['kind']), body_style), paragraph(r['required'], body_style),
                badge(r['result'], r['palette']),
                paragraph(f"#{r['run_id']}" if r['run_id'] else '-', body_style),
                paragraph(dash(r['date']), body_style), paragraph(dash(r['operator']), body_style),
                paragraph(dash(r['remaining']), body_style),
            ]
            if not show_required:
                del cells[2]
            table_rows.append(cells)
        cal_table = Table(table_rows, colWidths=[inner - sum(fixed)] + fixed, repeatRows=1, style=TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 1 * mm),
            ("TOPPADDING", (0, 0), (-1, -1), 0.7 * mm), ("BOTTOMPADDING", (0, 0), (-1, -1), 0.7 * mm),
            ("LINEBELOW", (0, 0), (-1, -1), 0.25, colors.HexColor("#e2e8f0")),
        ]))
        content = []
        if status:
            status_style = ParagraphStyle(
                "CalStatus", parent=body_style, fontSize=7.4, leading=9.2,
                fontName=cls.PDF_FONT_BOLD if status_alert else body_style.fontName,
                textColor=colors.HexColor("#be123c" if status_alert else "#526077"))
            content.append([paragraph(status, status_style)])
        if rows:
            content.append([cal_table])
        return Table([[paragraph("CALIBRATION AND SELF-TEST", heading_style)]] + content,
                     colWidths=[width], style=TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), colors.white),
            ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#dbe3ef")),
            ("LEFTPADDING", (0, 0), (-1, -1), 3.5 * mm), ("RIGHTPADDING", (0, 0), (-1, -1), 3.5 * mm),
            ("TOPPADDING", (0, 0), (-1, -1), 0.6 * mm), ("BOTTOMPADDING", (0, 0), (-1, -1), 0.8 * mm),
            ("TOPPADDING", (0, 0), (-1, 0), 1.4 * mm), ("BOTTOMPADDING", (0, -1), (-1, -1), 1.8 * mm),
        ]))

    @staticmethod
    def _pdf_result_color(result_name):
        return {
            "PASS": "#059669",
            "FAIL": "#dc2626",
            "ERROR": "#d97706",
            "INCOMPLETE": "#ea580c",
            "INVALID": "#be123c",
            "INFOONLY": "#2563eb",
            "SKIPPED": "#64748b",
            "ABORTED": "#7c3aed",
        }.get(result_name, "#64748b")

    @staticmethod
    def _pdf_result_background(result_name):
        return {
            "PASS": "#ecfdf5",
            "FAIL": "#fef2f2",
            "ERROR": "#fffbeb",
            "INCOMPLETE": "#fff7ed",
            "INVALID": "#fff1f2",
            "INFOONLY": "#eff6ff",
            "SKIPPED": "#f1f5f9",
            "ABORTED": "#f5f3ff",
        }.get(result_name, "#f1f5f9")

    @staticmethod
    def _pdf_display_value(value, decimals=None):
        if value is None or value == "":
            return ""
        text = str(value)
        try:
            number = float(text)
        except (TypeError, ValueError):
            return text
        if decimals is not None:
            return f"{number:.{decimals}f}"     # the test's configured precision (keeps trailing zeros)
        return f"{number:.6g}"

    @classmethod
    def _pdf_plot_drawing(cls, plot_data, result_name, width=246 * mm, height=68 * mm):
        cls._register_pdf_fonts()
        points = plot_data.get("points", [])
        samples = []
        for point in points:
            try:
                sample = tuple(float(point[key]) for key in ("x", "min", "value", "max"))
            except (KeyError, TypeError, ValueError):
                continue
            if all(math.isfinite(value) for value in sample):
                samples.append(sample)

        drawing = Drawing(width, height)
        drawing.add(Rect(0, 0, width, height, rx=3, ry=3,
                         fillColor=colors.white, strokeColor=colors.HexColor("#dbe3ef"), strokeWidth=0.6))
        if not samples:
            drawing.add(String(width / 2, height / 2, "No plot data available",
                               textAnchor="middle", fontName=cls.PDF_FONT, fontSize=9,
                               fillColor=colors.HexColor("#64748b")))
            return drawing

        left, right, bottom, top = 15 * mm, 5 * mm, 11 * mm, 8 * mm
        plot_width = width - left - right
        plot_height = height - bottom - top
        x_values = [sample[0] for sample in samples]
        y_values = [value for sample in samples for value in sample[1:]]
        x_min, x_max = min(x_values), max(x_values)
        y_min, y_max = min(y_values), max(y_values)
        if x_min == x_max:
            x_min, x_max = x_min - 0.5, x_max + 0.5
        if y_min == y_max:
            y_min, y_max = y_min - 0.5, y_max + 0.5
        y_padding = (y_max - y_min) * 0.08
        y_min, y_max = y_min - y_padding, y_max + y_padding

        def x_coord(value):
            return left + ((value - x_min) / (x_max - x_min)) * plot_width

        def y_coord(value):
            return bottom + ((value - y_min) / (y_max - y_min)) * plot_height

        drawing.add(Rect(left, bottom, plot_width, plot_height,
                         fillColor=colors.HexColor("#f8fafc"), strokeColor=None))
        for index in range(6):
            fraction = index / 5
            x = left + fraction * plot_width
            y = bottom + fraction * plot_height
            drawing.add(Line(x, bottom, x, bottom + plot_height,
                             strokeColor=colors.HexColor("#e2e8f0"), strokeWidth=0.35))
            drawing.add(Line(left, y, left + plot_width, y,
                             strokeColor=colors.HexColor("#e2e8f0"), strokeWidth=0.35))
            drawing.add(String(x, bottom - 3.5 * mm,
                               cls._pdf_display_value(x_min + fraction * (x_max - x_min), plot_data.get("x_decimals")),
                               textAnchor="middle", fontName=cls.PDF_FONT, fontSize=7,
                               fillColor=colors.HexColor("#64748b")))
            drawing.add(String(left - 2 * mm, y - 1.5,
                               cls._pdf_display_value(y_min + fraction * (y_max - y_min), plot_data.get("decimals")),
                               textAnchor="end", fontName=cls.PDF_FONT, fontSize=7,
                               fillColor=colors.HexColor("#64748b")))

        minimum = [(x_coord(sample[0]), y_coord(sample[1])) for sample in samples]
        measured = [(x_coord(sample[0]), y_coord(sample[2])) for sample in samples]
        maximum = [(x_coord(sample[0]), y_coord(sample[3])) for sample in samples]
        band_points = [coordinate for point in maximum + list(reversed(minimum)) for coordinate in point]
        drawing.add(Polygon(band_points, fillColor=colors.HexColor("#e0e7ff"), strokeColor=None))
        drawing.add(PolyLine([coordinate for point in minimum for coordinate in point],
                             strokeColor=colors.HexColor("#6366f1"), strokeWidth=0.8,
                             strokeDashArray=[3, 2]))
        drawing.add(PolyLine([coordinate for point in maximum for coordinate in point],
                             strokeColor=colors.HexColor("#dc2626"), strokeWidth=0.8,
                             strokeDashArray=[3, 2]))
        measured_color = colors.HexColor(cls._pdf_result_color(result_name))
        drawing.add(PolyLine([coordinate for point in measured for coordinate in point],
                             strokeColor=measured_color, strokeWidth=1.5))
        if len(measured) <= 60:
            for x, y in measured:
                drawing.add(Circle(x, y, 1.2, fillColor=measured_color, strokeColor=colors.white, strokeWidth=0.35))

        drawing.add(Line(left, bottom, left + plot_width, bottom,
                         strokeColor=colors.HexColor("#94a3b8"), strokeWidth=0.6))
        drawing.add(Line(left, bottom, left, bottom + plot_height,
                         strokeColor=colors.HexColor("#94a3b8"), strokeWidth=0.6))
        xlabel = cls._pdf_safe_text(plot_data.get("xlabel", "X"))
        ylabel = cls._pdf_safe_text(plot_data.get("ylabel", "Y"))
        drawing.add(String(left + plot_width / 2, 1.5 * mm, xlabel,
                           textAnchor="middle", fontName=cls.PDF_FONT_BOLD, fontSize=8,
                           fillColor=colors.HexColor("#475569")))
        drawing.add(String(2.5 * mm, bottom + plot_height / 2, ylabel,
                           textAnchor="middle", fontName=cls.PDF_FONT_BOLD, fontSize=8,
                           fillColor=colors.HexColor("#475569"), angle=90))

        legend_y = height - 4.5 * mm
        legend_x = width - 57 * mm
        for label, color, dash in (
            ("Min", "#6366f1", [3, 2]),
            ("Max", "#dc2626", [3, 2]),
            ("Measured", cls._pdf_result_color(result_name), None),
        ):
            drawing.add(Line(legend_x, legend_y, legend_x + 7 * mm, legend_y,
                             strokeColor=colors.HexColor(color), strokeWidth=1.2,
                             strokeDashArray=dash))
            drawing.add(String(legend_x + 8 * mm, legend_y - 2, label,
                               fontName=cls.PDF_FONT, fontSize=7,
                               fillColor=colors.HexColor("#475569")))
            legend_x += 19 * mm

        return drawing

    @classmethod
    def _register_pdf_fonts(cls):
        if cls.PDF_FONT in pdfmetrics.getRegisteredFontNames():
            return
        font_dir = pathlib.Path(reportlab.__file__).parent / "fonts"
        pdfmetrics.registerFont(TTFont(cls.PDF_FONT, font_dir / "Vera.ttf"))
        pdfmetrics.registerFont(TTFont(cls.PDF_FONT_BOLD, font_dir / "VeraBd.ttf"))

    @staticmethod
    def _pdf_image(image_path, max_width, max_height):
        try:
            width, height = ImageReader(str(image_path)).getSize()
            scale = min(max_width / width, max_height / height, 1)
            return Image(str(image_path), width=width * scale, height=height * scale)
        except (OSError, TypeError, ValueError):
            return None

    @staticmethod
    def _pdf_safe_text(value):
        text = str(value if value is not None else "")
        while text and unicodedata.category(text[0]).startswith("M"):
            text = text[1:]
        return text

    @staticmethod
    def _pdf_table_style():
        return TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#4f46e5")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTNAME", (0, 0), (-1, 0), TestReport.PDF_FONT_BOLD),
            ("LINEBELOW", (0, 1), (-1, -1), 0.25, colors.HexColor("#dbe3ef")),
            ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#dbe3ef")),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 2.5),
            ("RIGHTPADDING", (0, 0), (-1, -1), 2.5),
            ("TOPPADDING", (0, 0), (-1, -1), 2),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
        ])

    # ------------------------------------------------------------------ helpers

    def _get_result_palette(self, result_name):
        return self.RESULT_COLORS.get(result_name, self.DEFAULT_PALETTE)

    def _plot_layout(self, height=380):
        theme = self.PLOT_THEMES[self.DEFAULT_THEME]
        return dict(
            template='plotly_white',
            paper_bgcolor=theme['paper_bgcolor'],
            plot_bgcolor=theme['plot_bgcolor'],
            font=dict(family='Vera Sans', color=theme['font.color'], size=11),
            height=height,
            margin=dict(l=64, r=32, t=36, b=64),
            showlegend=True,
            legend=dict(
                orientation='h', yanchor='bottom', y=1.02,
                xanchor='right', x=1,
                bgcolor='rgba(0,0,0,0)',
                font=dict(family='Vera Sans', color=theme['legend.font.color']),
            ),
        )

    def _scatter_trace(self, x, y, name, color, dash=None, fill=None, fillcolor=None, marker_size=4):
        line = dict(color=color, width=2)
        if dash:
            line['dash'] = dash
        kw = dict(x=x, y=y, mode='lines+markers', name=name, line=line,
                  marker=dict(size=marker_size, color=color))
        if dash:
            kw['mode'] = 'lines'
        if fill:
            kw['fill'] = fill
            kw['fillcolor'] = fillcolor
        return go.Scatter(**kw)

    def _axis_style(self, title, standoff=10, decimals=None):
        theme = self.PLOT_THEMES[self.DEFAULT_THEME]
        style = dict(title=title, title_standoff=standoff,
                     gridcolor=theme['xaxis.gridcolor'], zerolinecolor=theme['xaxis.zerolinecolor'])
        if decimals is not None:
            style.update(tickformat=f'.{decimals}f', hoverformat=f'.{decimals}f')
        return style

    # --------------------------------------------------------------- plot HTML

    def _generate_numeric2d_plots_html(self, numeric2d_plots):
        if not numeric2d_plots:
            return ''

        html = '<div class="card"><div class="card-title">2D Test Results</div>'
        for plot in numeric2d_plots:
            plot_data = plot['data']
            plot_name = plot['name']
            points = plot_data.get('points', [])
            if not points:
                continue

            x = [p['x'] for p in points]
            y = [p['value'] for p in points]
            lo = [p.get('min') for p in points]
            hi = [p.get('max') for p in points]

            fig = go.Figure()
            if any(lo) and any(hi):
                fig.add_trace(self._scatter_trace(x, lo, 'Min', '#818cf8', dash='dash'))
                fig.add_trace(self._scatter_trace(x, hi, 'Max', '#ef4444', dash='dash',
                                                  fill='tonexty', fillcolor='rgba(99,102,241,0.06)'))
            fig.add_trace(self._scatter_trace(x, y, 'Measured', '#10b981'))

            fig.update_layout(
                **self._plot_layout(380),
                title=dict(text=plot_name,
                           font=dict(color=self.PLOT_THEMES[self.DEFAULT_THEME]['title.font.color'], size=13)),
                xaxis=self._axis_style(plot_data.get('xlabel', 'X'), decimals=plot_data.get('x_decimals')),
                yaxis=self._axis_style(plot_data.get('ylabel', 'Y'), decimals=plot_data.get('decimals')),
            )
            div_id = f'plot_{plot_name.replace(" ", "_")}'
            html += f'<div style="margin-bottom:1.5rem">{fig.to_html(include_plotlyjs=False, div_id=div_id)}</div>'

        html += '</div>'
        return html

    def _generate_single_plot_html(self, plot_name, plot_data):
        points = plot_data.get('points', [])
        if not points:
            return ''

        x = [p['x'] for p in points]
        y = [p['value'] for p in points]
        lo = [p.get('min') for p in points]
        hi = [p.get('max') for p in points]

        fig = go.Figure()
        if any(lo) and any(hi):
            fig.add_trace(self._scatter_trace(x, lo, 'Min', '#818cf8', dash='dash'))
            fig.add_trace(self._scatter_trace(x, hi, 'Max', '#ef4444', dash='dash',
                                              fill='tonexty', fillcolor='rgba(99,102,241,0.06)'))
        fig.add_trace(self._scatter_trace(x, y, 'Measured', '#10b981', marker_size=3))

        fig.update_layout(
            **self._plot_layout(260),
            xaxis=self._axis_style(plot_data.get('xlabel', 'X'), 8, decimals=plot_data.get('x_decimals')),
            yaxis=self._axis_style(plot_data.get('ylabel', 'Y'), 8, decimals=plot_data.get('decimals')),
        )
        div_id = f'inline_{plot_name.replace(" ", "_")}'
        return f'<div class="plot-wrap">{fig.to_html(include_plotlyjs=False, div_id=div_id)}</div>'

    # --------------------------------------------------------------- table HTML

    @staticmethod
    def _deduce_suite_result(results: list[str]) -> str:
        """Deduce an aggregate result for a suite using the same precedence as TestRun."""
        seen = {str(r).strip().upper() for r in results if r}
        if not seen:
            return ''
        if 'ABORTED' in seen:
            return 'ABORTED'
        if 'FAIL' in seen:
            return 'FAIL'
        if 'ERROR' in seen:
            return 'ERROR'
        if 'PASS' in seen:
            return 'PASS'
        if seen == {'SKIPPED'}:
            return 'SKIPPED'
        if 'INFOONLY' in seen:
            return 'INFOONLY'
        return ''

    @classmethod
    def _suite_results_map(cls, rows: list[dict]) -> dict[str, str]:
        grouped: dict[str, list[str]] = {}
        for row in rows:
            suite = str(row.get('Suite') or '').strip()
            if suite:
                grouped.setdefault(suite, []).append(row.get('Result', ''))
        return {suite: cls._deduce_suite_result(vals) for suite, vals in grouped.items()}

    def _generate_table_html(self, tests_results, colormap=None, numeric2d_plots=None):
        if not tests_results:
            return '<p style="color:var(--muted);padding:1rem">No test results available</p>'

        CENTER_COLS = {'Time', 'Min', 'Value', 'Max', 'Unit', 'Result'}
        MONO_COLS   = {'Time', 'Min', 'Value', 'Max'}
        SKIP_COLS   = {'PlotData', 'ResultType', 'X_Unit', 'Suite', 'Decimals', 'RawValue'}

        columns = [c for c in tests_results[0].keys() if c not in SKIP_COLS]
        suite_results_map = self._suite_results_map(tests_results)
        result_col_idx = columns.index('Result') if 'Result' in columns else -1

        html = '<div class="table-wrapper"><table><thead><tr>'
        for col in columns:
            cls = ' class="text-center"' if col in CENTER_COLS else ''
            html += f'<th{cls}>{col}</th>'
        html += '</tr></thead><tbody>'

        current_suite = None
        for result in tests_results:
            suite_name = str(result.get('Suite') or '').strip()
            if suite_name and suite_name != current_suite:
                current_suite = suite_name
                suite_eval = suite_results_map.get(suite_name, '')
                if result_col_idx >= 0 and suite_eval:
                    p = self._get_result_palette(suite_eval)
                    badge = (
                        f'<span class="badge" style="color:{p["color"]};'
                        f'background:{p["bg"]};border:1px solid {p["border"]}">'
                        f'{suite_eval}</span>'
                    )
                    trailing = len(columns) - result_col_idx - 1
                    trailing_td = f'<td colspan="{trailing}"></td>' if trailing > 0 else ''
                    html += (
                        f'<tr class="suite-group-row">'
                        f'<td colspan="{result_col_idx}">{html_escape(suite_name)}</td>'
                        f'<td class="text-center">{badge}</td>'
                        f'{trailing_td}</tr>'
                    )
                else:
                    html += (
                        f'<tr class="suite-group-row">'
                        f'<td colspan="{len(columns)}">{html_escape(suite_name)}</td>'
                        f'</tr>'
                    )
            is_numeric2d = result.get('ResultType') == 'numeric2d' and 'PlotData' in result
            html += '<tr>'
            for col in columns:
                classes = []
                if col in CENTER_COLS:
                    classes.append('text-center')
                if col in MONO_COLS:
                    classes.append('text-mono')
                cls = f' class="{" ".join(classes)}"' if classes else ''

                if col == 'Result':
                    val = result[col]
                    p = self._get_result_palette(val)
                    html += (f'<td class="text-center"><span class="badge" '
                             f'style="color:{p["color"]};background:{p["bg"]};border:1px solid {p["border"]}">'
                             f'{val}</span></td>')
                else:
                    html += f'<td{cls}>{result.get(col, "")}</td>'
            html += '</tr>'

            if is_numeric2d:
                plot_data = result.get('PlotData')
                if plot_data and 'points' in plot_data:
                    plot_html = self._generate_single_plot_html(result['Name'], plot_data)
                    html += f'<tr class="plot-row"><td colspan="{len(columns)}">{plot_html}</td></tr>'

        html += '</tbody></table></div>'
        return html

    # ----------------------------------------------------------- attachments

    def _generate_attachments_html(self):
        dl_svg = ('<svg width="13" height="13" viewBox="0 0 24 24" fill="currentColor">'
                  '<path d="M5 20h14v-2H5zM19 9h-4V3H9v6H5l7 7z"/></svg>')
        html = ''

        temp_dir = tempfile.TemporaryDirectory()
        log_filename = os.path.join(temp_dir.name, 'tester.log')
        with open(log_filename, 'w', encoding='utf-8') as f:
            f.writelines(self.run.log)
        with open(log_filename, 'r', encoding='utf-8') as f:
            log_b64 = base64.b64encode(f.read().encode()).decode()
        html += (f'<a href="data:text/plain;base64,{log_b64}" download="tester.log" '
                 f'class="btn-download">{dl_svg} tester.log</a>')

        if self.run.attachment_exists():
            attach_filename = os.path.join(temp_dir.name, 'attachments.zip')
            with open(attach_filename, 'wb') as f:
                f.write(self.run.get_attachment())
            with open(attach_filename, 'rb') as f:
                attach_b64 = base64.b64encode(f.read()).decode()
            html += (f'<a href="data:application/zip;base64,{attach_b64}" download="attachments.zip" '
                     f'class="btn-download">{dl_svg} attachments.zip</a>')

        return html

    # ------------------------------------------------------- program sections

    def _generate_lock_banner_html(self):
        info = self._report_info()
        if info.get('demo_mode'):
            return (
                '<div style="background:#fef2f2;border:2px solid #dc2626;color:#991b1b;'
                'border-radius:10px;padding:1rem 1.25rem;margin-bottom:1.25rem">'
                '<div style="font-weight:800;font-size:1rem;letter-spacing:.02em">'
                '&#9888; DEMO MODE — SIMULATED HARDWARE — NOT FOR DUT ACCEPTANCE</div>'
                '<div style="font-size:.85rem;margin-top:.25rem;color:#7f1d1d">'
                'This run was executed in Demo Mode without real hardware or a physical DUT. '
                'Results are simulated and must not be used for formal DUT acceptance.</div>'
                '</div>\n'
            )
        lock_status = getattr(self.run, 'lock_status', '') or ''
        details = getattr(self.run, 'lock_details', None) or {}
        if lock_status == 'drifted':
            devs = details.get('deviations') or []
            items = ''.join(f'<li>{escape(str(d))}</li>' for d in devs)
            dev_block = f'<ul style="margin:.45rem 0 0 1.25rem;font-size:.82rem">{items}</ul>' if items else ''
            return (
                '<div style="background:#fef2f2;border:2px solid #dc2626;color:#991b1b;'
                'border-radius:10px;padding:1rem 1.25rem;margin-bottom:1.25rem">'
                '<div style="font-weight:800;font-size:1rem;letter-spacing:.02em">'
                '&#9888; CONFIGURATION DEVIATION — DO NOT ACCEPT DUT</div>'
                f'<div style="font-size:.85rem;margin-top:.25rem;color:#7f1d1d">'
                f'Station was locked by <strong>{escape(details.get("locked_by") or "admin")}</strong> '
                f'({escape(details.get("locked_at") or "—")}), but changes were detected since lock:</div>'
                f'{dev_block}</div>\n'
            )
        if lock_status == 'unlocked':
            return (
                '<div style="background:#fffbeb;border:2px solid #d97706;color:#92400e;'
                'border-radius:10px;padding:1rem 1.25rem;margin-bottom:1.25rem">'
                '<div style="font-weight:800;font-size:1rem;letter-spacing:.02em">'
                '&#9888; UNQUALIFIED / UNLOCKED STATION — NOT FOR DUT ACCEPTANCE</div>'
                '<div style="font-size:.85rem;margin-top:.25rem;color:#78350f">'
                'This station was not locked by an administrator when this run executed. '
                'Even passing results must not be used for formal DUT acceptance.</div>'
                '</div>\n'
            )
        return ''

    def _get_program_modification_indicator(self):
        if not hasattr(self.run, 'program_modified') or not self.run.program_modified:
            return ''
        return '<span class="modified-badge">Modified</span>'

    def _generate_program_attributes_html(self):
        if not hasattr(self.run, 'program_attr') or not self.run.program_attr:
            return ''

        rows = ''.join(f'<tr><td>{k}</td><td>{v}</td></tr>'
                       for k, v in self.run.program_attr.items())
        return (
            '<div class="card">'
            '<div class="card-title">Program Attributes</div>'
            '<div class="table-wrapper">'
            '<table class="attr-table">'
            '<thead><tr><th>Attribute</th><th>Value</th></tr></thead>'
            f'<tbody>{rows}</tbody>'
            '</table></div></div>'
        )

    def _generate_stopped_html(self):
        reason = getattr(self.run, 'abort_reason', '')
        if not reason:
            return ''
        by = getattr(self.run, 'aborted_by', '')
        text = html_escape(reason + (f' ({by})' if by else ''))
        return (f'<div class="info-item"><span class="info-label">Stopped</span>'
                f'<span class="info-value">{text}</span></div>')

    def _station_rows(self, tester_ver, fw_ver):
        info = self._report_info()
        rows = [
            ('Station ID', getattr(self.run, 'station_id', '') or '—'),
            ('Hostname', getattr(self.run, 'hostname', '') or '—'),
        ]
        if info['tester_part_number']:
            rows.append(('Tester P/N', info['tester_part_number']))
        if info['tester_revision']:
            rows.append(('Tester Revision', info['tester_revision']))
        if info['station_serial_number']:
            rows.append(('Station S/N', info['station_serial_number']))
        if info['tester_sw_name']:
            rows.append(('Software Name', info['tester_sw_name']))
        if info['tester_sw_part_number']:
            rows.append(('Software P/N', info['tester_sw_part_number']))
        if info['tester_sw_revision']:
            rows.append(('Software Revision', info['tester_sw_revision']))
        rows.extend([
            ('Tester Version', tester_ver),
            ('Framework Version', fw_ver),
        ])
        if info['report_form_version']:
            rows.append(('Form Version', info['report_form_version']))
        rows.extend([
            ('Python', getattr(self.run, 'python_version', '') or '—'),
            ('OS', getattr(self.run, 'os', '') or '—'),
        ])
        return rows

    def _generate_station_html(self, tester_ver, fw_ver):
        items = ''.join(
            f'<div class="info-item"><span class="info-label">{label}</span>'
            f'<span class="info-value">{html_escape(str(value))}</span></div>'
            for label, value in self._station_rows(tester_ver, fw_ver)
        )
        return f'<div class="card"><div class="card-title">Test Station</div>{items}</div>'

    # ------------------------------------------------------ calibration section

    def _calibration_items(self) -> list:
        return list(((getattr(self.run, 'calibrations', None) or {}).get('items')) or [])

    # Calibration state -> (result label, palette key used for its colours)
    CAL_RESULTS = {
        'ok': ('PASS', 'PASS'),
        'due_soon': ('PASS', 'PASS'),
        'expired': ('EXPIRED', 'FAIL'),
        'failed': ('FAIL', 'FAIL'),
        'unknown': ('NOT DONE', 'SKIPPED'),
        'undeclared': ('UNDECLARED', 'FAIL'),
    }
    LOCK_RESULTS = {
        'locked': ('PASS', 'PASS'),
        'drifted': ('DRIFTED', 'FAIL'),
        'unlocked': ('UNLOCKED', 'ERROR'),
    }
    NO_CALIBRATION_REQUIRED = 'No Calibration Required'

    @staticmethod
    def _cal_remaining(item) -> str:
        parts = []
        days = item.get('days_remaining')
        if days is not None:
            parts.append(f"{days:.1f} days" if days >= 0 else f"expired {abs(days):.1f} days ago")
        if item.get('runs_remaining') is not None:
            parts.append(f"{item['runs_remaining']} runs")
        if parts and item.get('state') == 'due_soon':
            parts.append('due soon')
        return ', '.join(parts) or '-'

    def _calibration_status_line(self) -> str:
        cal = getattr(self.run, 'calibrations', None) or {}
        if cal.get('invalid'):
            ov = cal.get('override') or {}
            names = ', '.join(b.get('name', b.get('id', '')) for b in ov.get('blockers', []))
            return (f"INVALID: run started by override although not valid: {names}. "
                    f"Override by {ov.get('by', '')}: {ov.get('reason', '')}")
        if cal.get('required'):
            return "All required calibrations were valid at run start"
        return self.NO_CALIBRATION_REQUIRED

    def _qualification_rows(self) -> list:
        return self.qualification_rows(self._calibration_items(), getattr(self.run, 'lock_status', '') or '',
                                       getattr(self.run, 'lock_details', None) or {},
                                       getattr(self.run, 'software', None) or {})

    SOFTWARE_RESULTS = {
        'verified': ('PASS', 'PASS'),
        'modified': ('MODIFIED', 'FAIL'),
        'development': ('DEV BUILD', 'ERROR'),
    }

    @classmethod
    def qualification_rows(cls, items, lock_status='', lock_details=None, software=None) -> list:
        """Rows of the "Calibration and Self-test" table: the software release, each calibration,
        then the station lock.

        *items* are calibration status dicts (``CalibrationStatus.to_dict()``); *software* is the
        release check (``SoftwareIntegrity.check``). Each row: item, detail, kind, required,
        result, palette, run_id, date, operator, remaining.
        """
        rows = []
        sw = software or {}
        if sw.get('state') in cls.SOFTWARE_RESULTS:
            result, palette = cls.SOFTWARE_RESULTS[sw['state']]
            detail = [f"release hash {sw['release_hash']}"] if sw.get('release_hash') else []
            if sw['state'] == 'development':
                detail.append('not a released installation')
            detail += list(sw.get('deviations') or [])[:5]
            rows.append({
                'item': f"Software release {sw.get('version') or ''}".strip(), 'detail': ' · '.join(detail),
                'kind': 'Release', 'required': '-', 'result': result, 'palette': palette,
                'run_id': None, 'date': '', 'operator': '', 'remaining': '-',
            })
        for it in items:
            state = it.get('state', '')
            result, palette = cls.CAL_RESULTS.get(state, (str(state).upper() or 'UNKNOWN', 'UNKNOWN'))
            rows.append({
                'item': it.get('name', it.get('id', '')),
                'detail': it.get('summary', '') if state == 'undeclared' else '',
                'kind': it.get('kind_label', it.get('kind', '')),
                'required': 'Yes' if it.get('required') else 'No',
                'result': result, 'palette': palette,
                'run_id': it.get('last_pass_run_id'),
                'date': str(it.get('last_pass_at') or '')[:16],
                'operator': it.get('last_pass_operator', ''),
                'remaining': cls._cal_remaining(it),
            })
        if lock_status in cls.LOCK_RESULTS:
            details = lock_details or {}
            result, palette = cls.LOCK_RESULTS[lock_status]
            detail = []
            if details.get('manifest_hash'):
                detail.append(f"manifest {details['manifest_hash']}")
            if details.get('note'):
                detail.append(f"note: {details['note']}")
            if lock_status == 'drifted':
                detail.extend(str(d) for d in details.get('deviations') or [])
            locked = lock_status != 'unlocked'
            rows.append({
                'item': 'Station lock', 'detail': ' · '.join(detail), 'kind': 'Station seal',
                'required': '-', 'result': result, 'palette': palette, 'run_id': None,
                'date': str(details.get('locked_at') or '').replace('T', ' ')[:16] if locked else '',
                'operator': details.get('locked_by', '') if locked else '',
                'remaining': '-',
            })
        return rows

    def _generate_calibration_html(self):
        cal = getattr(self.run, 'calibrations', None) or {}
        rows = self._qualification_rows()
        e = lambda v: html_escape(str(v if v not in (None, '') else '-'))
        body = ''
        for r in rows:
            run_cell = f'<a href="/show_report/{int(r["run_id"])}">#{int(r["run_id"])}</a>' if r['run_id'] else '-'
            p = self._get_result_palette(r['palette'])
            badge = (f'<span class="badge" style="color:{p["color"]};background:{p["bg"]};'
                     f'border:1px solid {p["border"]}">{html_escape(r["result"])}</span>')
            detail = (f'<div style="font-size:.75rem;color:var(--text-secondary, #526077)">'
                      f'{html_escape(r["detail"])}</div>' if r['detail'] else '')
            body += (
                f'<tr><td>{e(r["item"])}{detail}</td><td>{e(r["kind"])}</td><td>{e(r["required"])}</td>'
                f'<td class="text-center">{badge}</td><td>{run_cell}</td><td>{e(r["date"])}</td>'
                f'<td>{e(r["operator"])}</td><td>{e(r["remaining"])}</td></tr>'
            )
        status = self._calibration_status_line()
        status_style = ('color:#e11d48;font-weight:600' if cal.get('invalid')
                        else 'color:var(--text-secondary, #526077)')
        return (
            '<div class="card">'
            '<div class="card-title">Calibration and Self-test</div>'
            + (f'<p style="margin:0 0 8px;{status_style}">{html_escape(status)}</p>' if status else '')
            + ('<div class="table-wrapper"><table class="attr-table">'
               '<thead><tr><th>Item</th><th>Kind</th><th>Required</th><th class="text-center">Result</th>'
               '<th>Run</th><th>Date</th><th>Operator</th><th>Remaining</th></tr></thead>'
               f'<tbody>{body}</tbody></table></div>' if body else '')
            + '</div>'
        )

    def _utc_offset_label(self) -> str:
        """'UTC+02:00' from the run's recorded start time; '' for runs recorded without one."""
        raw = getattr(self.run, 'started_at', '') or ''
        try:
            off = datetime.fromisoformat(raw).utcoffset() if raw else None
        except ValueError:
            return ''
        if off is None:
            return ''
        mins = int(off.total_seconds() // 60)
        sign = '+' if mins >= 0 else '-'
        return f"UTC{sign}{abs(mins) // 60:02d}:{abs(mins) % 60:02d}"

    # ------------------------------------------------------- reference unit

    @staticmethod
    def _ref_num(v) -> str:
        if v is None or v == '':
            return '-'
        try:
            return f"{float(v):.6g}"
        except (TypeError, ValueError):
            return str(v)

    def _reference_rows(self) -> list:
        """Rows of the "Reference Unit" table: one per compared test, then those not run."""
        ref = getattr(self.run, 'reference', None) or {}
        rows = []
        for c in ref.get('checks', []):
            unit = c.get('unit') or ''
            diff = c.get('diff')
            rows.append({
                'suite': c.get('suite', ''), 'test': c.get('test', ''),
                'value': self._ref_num(c.get('value')) + (f" {unit}" if c.get('value') is not None and unit else ''),
                'reference': self._ref_num(c.get('reference')) + (f" {unit}" if unit else ''),
                'diff': '-' if diff is None else f"{diff:+.6g}",
                'allowed': c.get('allowed_str') or self._ref_num(c.get('allowed')),
                'result': 'PASS' if c.get('ok') else ('ERROR' if c.get('note') else 'FAIL'),
            })
        for n in ref.get('not_run', []):
            rows.append({'suite': n.get('suite') or '-', 'test': n.get('test', ''), 'value': '-',
                         'reference': '-', 'diff': '-', 'allowed': '-', 'result': 'NOT RUN'})
        return rows

    def _reference_status_line(self) -> str:
        ref = getattr(self.run, 'reference', None) or {}
        if not ref:
            return ''
        label = ref.get('name') or ref.get('serial_number', '')
        sn = ref.get('serial_number', '')
        checks = ref.get('checks', [])
        failed = sum(1 for c in checks if not c.get('ok'))
        head = f"{label} (serial {sn})" if label != sn else f"Serial {sn}"
        text = (f"{head}: {len(checks) - failed} of {len(checks)} reference values within the allowed difference"
                if checks else f"{head}: no reference value was compared")
        if ref.get('not_run'):
            text += f"; {len(ref['not_run'])} not run"
        return text

    def _generate_reference_html(self):
        ref = getattr(self.run, 'reference', None) or {}
        if not ref:
            return ''
        e = lambda v: html_escape(str(v if v not in (None, '') else '-'))
        body = ''
        for r in self._reference_rows():
            palette = r['result'] if r['result'] in ('PASS', 'FAIL', 'ERROR') else 'SKIPPED'
            p = self._get_result_palette(palette)
            badge = (f'<span class="badge" style="color:{p["color"]};background:{p["bg"]};'
                     f'border:1px solid {p["border"]}">{html_escape(r["result"])}</span>')
            body += (f'<tr><td>{e(r["suite"])}</td><td>{e(r["test"])}</td><td>{e(r["value"])}</td>'
                     f'<td>{e(r["reference"])}</td><td>{e(r["diff"])}</td><td>{e(r["allowed"])}</td>'
                     f'<td class="text-center">{badge}</td></tr>')
        failed = any(not c.get('ok') for c in ref.get('checks', []))
        status_style = 'color:#e11d48;font-weight:600' if failed else 'color:var(--text-secondary, #526077)'
        return (
            '<div class="card">'
            '<div class="card-title">Reference Unit</div>'
            f'<p style="margin:0 0 8px;{status_style}">{html_escape(self._reference_status_line())}</p>'
            + ('<div class="table-wrapper"><table class="attr-table">'
               '<thead><tr><th>Suite</th><th>Test</th><th>Measured</th><th>Reference</th>'
               '<th>Difference</th><th>Allowed</th><th class="text-center">Result</th></tr></thead>'
               f'<tbody>{body}</tbody></table></div>' if body else '')
            + '</div>'
        )

    def _pdf_reference_panel(self, paragraph, label_style, heading_style, body_style, width):
        """PDF "Reference Unit" panel, or None for runs that did not use a reference unit."""
        ref = getattr(self.run, 'reference', None) or {}
        if not ref:
            return None
        inner = width - 7 * mm
        heads = ["Suite", "Test", "Measured", "Reference", "Difference", "Allowed", "Result"]
        fixed = [30 * mm, 30 * mm, 22 * mm, 30 * mm, 18 * mm]
        rows = [[paragraph(h.upper(), label_style) for h in heads]]
        for r in self._reference_rows():
            palette = r['result'] if r['result'] in ('PASS', 'FAIL', 'ERROR') else 'SKIPPED'
            style = ParagraphStyle(f"RefRes{palette}", parent=label_style, fontName=self.PDF_FONT_BOLD,
                                   fontSize=7.0, leading=8.6, alignment=TA_CENTER,
                                   textColor=colors.HexColor(self._pdf_result_color(palette)))
            rows.append([paragraph(r['suite'], body_style), paragraph(r['test'], body_style),
                         paragraph(r['value'], body_style), paragraph(r['reference'], body_style),
                         paragraph(r['diff'], body_style), paragraph(r['allowed'], body_style),
                         paragraph(r['result'], style)])
        free = (inner - sum(fixed)) / 2
        table = Table(rows, colWidths=[free, free] + fixed, repeatRows=1, style=TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 1 * mm),
            ("TOPPADDING", (0, 0), (-1, -1), 0.7 * mm), ("BOTTOMPADDING", (0, 0), (-1, -1), 0.7 * mm),
            ("LINEBELOW", (0, 0), (-1, -1), 0.25, colors.HexColor("#e2e8f0")),
        ]))
        failed = any(not c.get('ok') for c in ref.get('checks', []))
        status_style = ParagraphStyle(
            "RefStatus", parent=body_style, fontSize=7.4, leading=9.2,
            fontName=self.PDF_FONT_BOLD if failed else body_style.fontName,
            textColor=colors.HexColor("#be123c" if failed else "#526077"))
        content = [[paragraph(self._reference_status_line(), status_style)]]
        if len(rows) > 1:
            content.append([table])
        return Table([[paragraph("REFERENCE UNIT", heading_style)]] + content, colWidths=[width],
                     style=TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), colors.white),
            ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#dbe3ef")),
            ("LEFTPADDING", (0, 0), (-1, -1), 3.5 * mm), ("RIGHTPADDING", (0, 0), (-1, -1), 3.5 * mm),
            ("TOPPADDING", (0, 0), (-1, -1), 0.6 * mm), ("BOTTOMPADDING", (0, 0), (-1, -1), 0.8 * mm),
            ("TOPPADDING", (0, 0), (-1, 0), 1.4 * mm), ("BOTTOMPADDING", (0, -1), (-1, -1), 1.8 * mm),
        ]))

    @staticmethod
    def _metadata_value_str(value):
        if isinstance(value, str):
            return value
        return json.dumps(value, default=str)

    def _generate_metadata_html(self):
        metadata = self._public_metadata()
        if not metadata:
            return ''
        rows = ''.join(
            f'<tr><td>{html_escape(str(k))}</td><td>{html_escape(self._metadata_value_str(v))}</td></tr>'
            for k, v in metadata.items()
        )
        return (
            '<div class="card">'
            '<div class="card-title">Run Metadata</div>'
            '<div class="table-wrapper">'
            '<table class="attr-table">'
            '<thead><tr><th>Key</th><th>Value</th></tr></thead>'
            f'<tbody>{rows}</tbody>'
            '</table></div></div>'
        )

    # --------------------------------------------------------------- utilities

    def _format_duration(self, start_date, end_date):
        if not start_date or not end_date:
            return '--:--:--'
        try:
            s = (end_date - start_date).total_seconds()
            if s < 0:
                return '--:--:--'
            return f'{int(s // 3600):02d}:{int((s % 3600) // 60):02d}:{int(s % 60):02d}'
        except Exception:
            return '--:--:--'

    def _get_overall_result_color(self, result_name):
        return self._get_result_palette(result_name)['color']

    def _encode_image(self, image_path):
        try:
            with open(image_path, 'rb') as f:
                return base64.b64encode(f.read()).decode()
        except Exception:
            return ''

    def _get_result_color(self, result_name):
        return self._get_result_palette(result_name)['color']

    # ------------------------------------------------------------------ CSS

    @classmethod
    def _get_css(cls):
        # Plain string — no f-string escaping needed for CSS braces.
        font_dir = pathlib.Path(reportlab.__file__).parent / "fonts"
        regular = base64.b64encode((font_dir / "Vera.ttf").read_bytes()).decode()
        bold = base64.b64encode((font_dir / "VeraBd.ttf").read_bytes()).decode()
        font_faces = (
            f"@font-face{{font-family:'Vera Sans';src:url(data:font/ttf;base64,{regular}) "
            "format('truetype');font-weight:400;font-style:normal}\n"
            f"@font-face{{font-family:'Vera Sans';src:url(data:font/ttf;base64,{bold}) "
            "format('truetype');font-weight:700;font-style:normal}\n"
        )
        return font_faces + """
:root{
  --bg:#eef1f6;--surface:#ffffff;--surface-2:#e0e7ff;
  --border:#c9d2de;--border-soft:#e2e8f0;
  --text:#172033;--text-body:#334155;--muted:#4b5a70;
  --primary:#4f46e5;--primary-text:#4f46e5;--primary-strong:#4338ca;
  --primary-hover:rgba(79,70,229,.08);--btn-border:rgba(79,70,229,.35);
  --header-from:#ffffff;--header-to:#e0e7ff;
  color-scheme:light}
html[data-theme="dark"]{
  --bg:#0d1117;--surface:#161b2e;--surface-2:#1a2035;
  --border:#2d3748;--border-soft:rgba(45,55,72,.6);
  --text:#e2e8f0;--text-body:#cbd5e1;--muted:#64748b;
  --primary:#6366f1;--primary-text:#818cf8;--primary-strong:#a5b4fc;
  --primary-hover:rgba(99,102,241,.15);--btn-border:rgba(99,102,241,.4);
  --header-from:#161b2e;--header-to:#1a1f3a;
  color-scheme:dark}
*,*::before,*::after{box-sizing:border-box;margin:0;padding:0}
body{font-family:'Vera Sans',sans-serif;
     background:var(--bg);color:var(--text);line-height:1.6;font-size:15px}
a{color:var(--primary-text);text-decoration:none}

/* ── Header ── */
.header{background:linear-gradient(135deg,var(--header-from) 0%,var(--header-to) 100%);
        border-bottom:1px solid var(--border);padding:1.25rem 2rem}
.header-inner{max-width:1400px;margin:0 auto;display:flex;align-items:center;
              justify-content:space-between;flex-wrap:wrap;gap:1rem}
.header-brand{display:flex;align-items:center;gap:1rem}
.logo{height:44px;width:44px;flex-shrink:0}
.header-title h1{font-size:1.375rem;font-weight:700;color:var(--text);letter-spacing:-0.01em}
.header-title p{font-size:.8125rem;color:var(--muted);margin-top:2px}
.header-meta{display:flex;gap:2rem;flex-wrap:wrap}
.meta-item{font-size:.8rem;color:var(--muted);line-height:1.5}
.meta-item strong{color:var(--primary-strong);font-weight:600;display:block}

/* ── Container ── */
.container{max-width:1400px;margin:0 auto;padding:1.75rem 2rem}

/* ── Card ── */
.card{background:var(--surface);border:1px solid var(--border);border-radius:10px;
      padding:1.5rem;margin-bottom:1.5rem}
.card-title{font-size:.72rem;font-weight:700;text-transform:uppercase;
            letter-spacing:.08em;color:var(--primary);margin-bottom:1.25rem}

/* ── Stats ── */
.stats-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(148px,1fr));
            gap:1rem;margin-bottom:1.5rem}
.stat-card{background:var(--surface);border:1px solid var(--border);
           border-left:3px solid var(--accent,#6366f1);
           border-radius:8px;padding:1.25rem;text-align:center}
.stat-number{font-size:1.625rem;font-weight:700;
             color:var(--accent,#6366f1);line-height:1.2;
             word-break:break-word}
.stat-label{font-size:.6875rem;font-weight:600;text-transform:uppercase;
            letter-spacing:.07em;color:var(--muted);margin-top:.375rem}

/* ── Two-col ── */
.two-col{display:grid;grid-template-columns:1fr 1fr;gap:1.5rem;margin-bottom:1.5rem}

/* ── Info items ── */
.info-item{display:flex;justify-content:space-between;align-items:flex-start;
           padding:.5625rem 0;border-bottom:1px solid var(--border-soft);
           font-size:.875rem;gap:1rem}
.info-item:last-child{border-bottom:none}
.info-label{color:var(--muted);font-weight:500;flex-shrink:0}
.info-value{color:var(--text-body);font-weight:500;text-align:right}

/* ── DUT image ── */
.dut-layout{display:flex;gap:1.5rem;align-items:flex-start}
.dut-info{flex:1;min-width:0}
.dut-image{width:110px;height:110px;object-fit:contain;border-radius:8px;
           border:1px solid var(--border);background:var(--bg);display:block;flex-shrink:0}

/* ── Table ── */
.table-wrapper{overflow-x:auto}
table{width:100%;border-collapse:collapse;font-size:.8375rem}
thead th{background:var(--surface-2);color:var(--primary-text);font-weight:600;text-transform:uppercase;
         letter-spacing:.06em;font-size:.7rem;padding:.875rem 1rem;
         text-align:left;border-bottom:2px solid var(--border);white-space:nowrap}
tbody td{padding:.6875rem 1rem;border-bottom:1px solid var(--border-soft);
         color:var(--text-body);vertical-align:middle}
tbody tr:hover td{background:var(--primary-hover)}
.text-center{text-align:center!important}
.text-mono{font-family:'Courier New',monospace;font-size:.8rem}
.plot-row td{background:var(--bg)!important;padding:0!important;
             border-bottom:1px solid var(--border-soft)}
.plot-wrap{padding:.75rem;background:var(--bg)}

/* ── Badge ── */
.badge{display:inline-block;padding:.2rem .625rem;border-radius:9999px;
       font-size:.7rem;font-weight:700;text-transform:uppercase;
       letter-spacing:.05em}

/* ── Download buttons ── */
.btn-download{display:inline-flex;align-items:center;gap:.5rem;
              padding:.5rem 1rem;background:var(--surface-2);
              border:1px solid var(--btn-border);border-radius:7px;
              color:var(--primary-text);font-size:.8375rem;font-weight:600;
              margin:.25rem .5rem .25rem 0;
              transition:background .15s,color .15s}
.btn-download:hover{background:var(--primary-hover);color:var(--primary-strong)}

/* ── Attributes table ── */
.attr-table{width:100%;border-collapse:collapse;font-size:.8375rem}
.attr-table thead th{background:var(--surface-2);color:var(--primary-text);font-weight:600;
                     font-size:.7rem;text-transform:uppercase;
                     letter-spacing:.06em;padding:.75rem 1rem;
                     border-bottom:2px solid var(--border);text-align:left}
.attr-table td{padding:.5625rem 1rem;border-bottom:1px solid var(--border-soft);
               vertical-align:top}
.attr-table td:first-child{color:var(--primary-text);font-weight:600;
                           width:30%;white-space:nowrap}
.attr-table td:last-child{font-family:monospace;color:var(--text-body);word-break:break-all}

/* ── Modified indicator ── */
.modified-badge{display:inline-flex;align-items:center;gap:.25rem;
                padding:.15rem .5rem;border-radius:4px;
                background:rgba(245,158,11,.12);color:#f59e0b;
                border:1px solid rgba(245,158,11,.3);
                font-size:.7rem;font-weight:700;margin-left:.5rem;
                vertical-align:middle;text-transform:uppercase;
                letter-spacing:.04em}

/* ── Theme toggle ── */
.theme-toggle{display:inline-flex;align-items:center;justify-content:center;
              width:36px;height:36px;border-radius:8px;cursor:pointer;align-self:center;
              background:var(--surface);border:1px solid var(--border);
              color:var(--muted);transition:background .15s,color .15s}
.theme-toggle:hover{background:var(--primary-hover);color:var(--primary-text)}
.theme-toggle .icon-sun{display:none}
html[data-theme="dark"] .theme-toggle .icon-sun{display:block}
html[data-theme="dark"] .theme-toggle .icon-moon{display:none}
@media print{.theme-toggle{display:none}}

/* ── Company logo, classifications, footer ── */
.suite-group-row td{background:var(--primary-hover);color:var(--primary-text);
                    font-weight:700;font-size:.8rem;letter-spacing:.03em;
                    padding:.45rem .85rem;border-top:1px solid var(--border);
                    border-bottom:1px solid var(--border)}
.company-logo{height:44px;width:auto;max-width:160px;object-fit:contain;display:block;flex-shrink:0}
html[data-theme="dark"] .company-logo{background:rgba(255,255,255,0.95);padding:6px 10px;border-radius:8px}
.company-name{font-size:.75rem;font-weight:700;text-transform:uppercase;
              letter-spacing:.08em;color:var(--primary-text);margin-bottom:.125rem}
.classification-bar{padding:.35rem 1.5rem;text-align:center;font-size:.75rem;
                    color:var(--muted);background:var(--surface);
                    border-bottom:1px solid var(--border);letter-spacing:.02em}
.report-footer{margin-top:1.5rem;padding:1rem 1.25rem;border-top:1px solid var(--border);
               font-size:.75rem;line-height:1.5;color:var(--muted)}
.demo-watermark{position:fixed;inset:0;pointer-events:none;z-index:9999;
                display:flex;flex-direction:column;align-items:center;justify-content:center;
                overflow:hidden;user-select:none}
.demo-watermark-text{transform:rotate(-30deg);text-align:center;color:rgba(220,38,38,0.14);
                     font-weight:800;letter-spacing:.12em;line-height:1.1}
.demo-watermark-main{font-size:clamp(4rem,14vw,9rem)}
.demo-watermark-sub{font-size:clamp(1rem,2.8vw,2rem);margin-top:.5rem}
@media print{.demo-watermark{position:fixed}}

/* ── Responsive ── */
@media(max-width:900px){
  .two-col{grid-template-columns:1fr}
}
@media(max-width:768px){
  .header{padding:1rem}
  .container{padding:1rem}
  .header-meta{gap:1rem}
  .stats-grid{grid-template-columns:repeat(2,1fr)}
  .dut-layout{flex-direction:column}
  .dut-image{width:100%;height:auto;max-height:140px}
}
"""

    # --------------------------------------------------------- theme toggle

    @staticmethod
    def _theme_toggle_html():
        moon = ('<svg class="icon-moon" width="18" height="18" viewBox="0 0 24 24" fill="none" '
                'stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">'
                '<path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"/></svg>')
        sun = ('<svg class="icon-sun" width="18" height="18" viewBox="0 0 24 24" fill="none" '
               'stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">'
               '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41'
               'M2 12h2M20 12h2M4.93 19.07l1.41-1.41M17.66 6.34l1.41-1.41"/></svg>')
        return (f'<button type="button" id="theme-toggle" class="theme-toggle" '
                f'title="Switch to dark mode" aria-label="Switch to dark mode" '
                f'onclick="toggleReportTheme()">{moon}{sun}</button>')

    @classmethod
    def _theme_script_html(cls):
        return (
            '<script>(function(){'
            f'var PLOT_THEMES={json.dumps(cls.PLOT_THEMES)};'
            'function applyTheme(mode){'
            'document.documentElement.setAttribute("data-theme",mode);'
            'var next=mode==="dark"?"light":"dark";'
            'var btn=document.getElementById("theme-toggle");'
            'if(btn){btn.title="Switch to "+next+" mode";btn.setAttribute("aria-label",btn.title);}'
            'if(window.Plotly){document.querySelectorAll(".js-plotly-plot").forEach(function(el){'
            'window.Plotly.relayout(el,PLOT_THEMES[mode]);});}'
            '}'
            'window.toggleReportTheme=function(){'
            'applyTheme(document.documentElement.getAttribute("data-theme")==="dark"?"light":"dark");};'
            '})();</script>'
        )

    # --------------------------------------------------------------- main HTML

    def _generate_html_string(self, app):
        # ---- Process test results ----
        tests_results = [t.to_dict() for t in self.run.test_results]
        numeric2d_plots = []
        for result in tests_results:
            result['Time'] = str(timedelta(seconds=(result['Time'] - self.run.start_date).seconds))
            if 'PlotData' in result and result.get('ResultType') == 'numeric2d':
                plot_data = result['PlotData']
                if plot_data and 'points' in plot_data:
                    numeric2d_plots.append({'name': result['Name'], 'data': plot_data})
            else:
                result.pop('PlotData', None)

        duration  = self._format_duration(self.run.start_date, self.run.end_date)
        num_tests = len(self.run.test_results)
        stats_count   = Counter([t.result.name for t in self.run.test_results])
        overall_color = self._get_overall_result_color(self.run.result.name)

        # ---- Sub-sections ----
        table_html       = self._generate_table_html(tests_results, numeric2d_plots=numeric2d_plots)
        attrs_html       = self._generate_program_attributes_html()
        attachments_html = self._generate_attachments_html()
        modified_ind     = self._get_program_modification_indicator()

        # ---- Report info & branding ----
        info = self._report_info()
        company_name = info['company_name']
        logo_html = self._company_logo_html(info['company_logo'], company_name)
        company_name_html = (f'<div class="company-name">{html_escape(company_name)}</div>'
                             if company_name else '')
        subtitle_parts = ['Test Execution Report']
        if info['report_form_version']:
            subtitle_parts.append(f'Form Version {html_escape(info["report_form_version"])}')
        subtitle_html = ' &middot; '.join(subtitle_parts)

        classification_items = [
            f'{cls_label}: {html_escape(cls_val)}'
            for cls_label, cls_val in (
                ('Security Classification', info['security_classification']),
                ('Corporate Classification', info['corporate_classification']),
            )
            if cls_val
        ]
        classification_html = (
            f'<div class="classification-bar">{" &nbsp;|&nbsp; ".join(classification_items)}</div>\n'
            if classification_items else ''
        )

        dut_rev_html = (
            f'<div class="info-item"><span class="info-label">Revision</span>'
            f'<span class="info-value text-mono">{html_escape(info["dut_revision"])}</span></div>'
            if info['dut_revision'] else ''
        )
        config_name_html = (
            f'<div class="info-item"><span class="info-label">Config Name</span>'
            f'<span class="info-value">{html_escape(info["config_name"])}</span></div>'
            if info['config_name'] else ''
        )
        config_pn_html = (
            f'<div class="info-item"><span class="info-label">Config P/N</span>'
            f'<span class="info-value text-mono">{html_escape(info["config_part_number"])}</span></div>'
            if info['config_part_number'] else ''
        )
        config_rev_html = (
            f'<div class="info-item"><span class="info-label">Config Revision</span>'
            f'<span class="info-value text-mono">{html_escape(info["config_revision"])}</span></div>'
            if info['config_revision'] else ''
        )
        footer_html = (
            f'<div class="report-footer">{html_escape(info["report_footer"])}</div>\n'
            if info['report_footer'] else ''
        )
        demo_watermark_html = (
            '<div class="demo-watermark" aria-hidden="true">'
            '<div class="demo-watermark-text">'
            '<div class="demo-watermark-main">DEMO</div>'
            '<div class="demo-watermark-sub">SIMULATED RUN &mdash; NOT FOR ACCEPTANCE</div>'
            '</div></div>\n'
            if info.get('demo_mode') else ''
        )

        dut_img_path = self.run.dut_image if os.path.isfile(self.run.dut_image) else TestReport.DUT_IMAGE_PATH
        dut_b64 = self._encode_image(dut_img_path)
        dut_img_html = (f'<img src="data:image/png;base64,{dut_b64}" class="dut-image" alt="DUT">'
                        if dut_b64 else '')

        # ---- Framework version (as recorded at run time; older runs fall back to installed) ----
        fw_ver = getattr(self.run, 'framework_version', '')
        if not fw_ver:
            try:
                fw_ver = version('tester')
            except Exception:
                fw_ver = 'N/A'

        tester_ver = self.run.tester_ver if self.run.tester_ver else 'N/A'
        generated  = self.run.end_date.strftime('%d %b %Y, %H:%M') if self.run.end_date else 'run in progress'
        serial_number = getattr(self.run, 'serial_number', '') or '—'
        config_hash = getattr(self.run, 'config_hash', '') or '—'
        config_hash_display = (config_hash[:16] + '…') if len(config_hash) > 16 else config_hash
        station_hash = getattr(self.run, 'station_config_hash', '') or '—'
        station_hash_display = (station_hash[:16] + '…') if len(station_hash) > 16 else station_hash

        # ---- Stats cards ----
        stat_items = [
            (self.run.result.name, 'Overall Result', overall_color),
            (num_tests,                     'Tests Executed', '#818cf8'),
            (stats_count.get('PASS',  0),   'Passed',         '#10b981'),
            (stats_count.get('FAIL',  0),   'Failed',         '#ef4444'),
            (stats_count.get('ERROR', 0),   'Errors',         '#f59e0b'),
            (duration,                       'Duration',       '#06b6d4'),
        ]
        stats_html = ''.join(
            f'<div class="stat-card" style="--accent:{color}">'
            f'<div class="stat-number">{val}</div>'
            f'<div class="stat-label">{label}</div></div>'
            for val, label, color in stat_items
        )

        tester_name  = self.run.tester
        program_name = self.run.program
        program_desc = self.run.program_desc
        dut_name     = self.run.dut
        dut_desc     = self.run.dut_desc
        dut_pid      = self.run.dut_product_id
        start_str    = self.run.start_date.strftime('%H:%M:%S  %d/%m/%Y')
        if self._utc_offset_label():
            start_str += f'  ({self._utc_offset_label()})'
        dur_str      = self._format_duration(self.run.start_date, self.run.end_date)
        operator_str = getattr(self.run, 'operator', '') or '—'
        lock_banner_html = self._generate_lock_banner_html()
        stopped_html = self._generate_stopped_html()
        station_html = self._generate_station_html(tester_ver, fw_ver)
        metadata_html = self._generate_metadata_html()
        calibration_html = self._generate_calibration_html()
        reference_html = self._generate_reference_html()

        css = self._get_css()

        # ---- Assemble HTML (split around plotly_js to avoid f-string brace conflicts) ----
        # Favicon: inline SVG as base64 data URI so it works in the standalone file
        svg_bytes = TestReport.LOGO_SVG.encode('utf-8')
        favicon_b64 = base64.b64encode(svg_bytes).decode()
        favicon_link = f'<link rel="icon" type="image/svg+xml" href="data:image/svg+xml;base64,{favicon_b64}">'

        head = (
            f'<!DOCTYPE html>\n'
            f'<html lang="en" data-theme="{self.DEFAULT_THEME}">\n'
            f'<head>\n'
            f'<title>Test Report \u2014 {tester_name}</title>\n'
            f'<meta charset="utf-8">\n'
            f'<meta name="viewport" content="width=device-width, initial-scale=1">\n'
            f'{favicon_link}\n'
            f'<script>'
        )

        rest = (
            f'</script>\n'
            f'<style>{css}</style>\n'
            f'</head>\n'
            f'<body>\n'
            f'{demo_watermark_html}'
            f'{classification_html}'

            # ── Header ──
            f'<div class="header"><div class="header-inner">'
            f'<div class="header-brand">'
            f'{logo_html}'
            f'<div class="header-title">'
            f'{company_name_html}'
            f'<h1>{tester_name}</h1>'
            f'<p>{subtitle_html}</p>'
            f'</div></div>'
            f'<div class="header-meta">'
            f'<div class="meta-item"><strong>Framework</strong>{fw_ver}</div>'
            f'<div class="meta-item"><strong>Tester</strong>{tester_ver}</div>'
            f'<div class="meta-item"><strong>Generated</strong>{generated}</div>'
            f'{self._theme_toggle_html()}'
            f'</div>'
            f'</div></div>\n'

            # ── Body ──
            f'<div class="container">\n'
            f'{lock_banner_html}'

            # Stats
            f'<div class="stats-grid">{stats_html}</div>\n'

            # DUT + Program
            f'<div class="two-col">'

            # DUT card
            f'<div class="card" style="margin-bottom:0">'
            f'<div class="card-title">Device Under Test</div>'
            f'<div class="dut-layout">'
            f'<div class="dut-info">'
            f'<div class="info-item"><span class="info-label">Name</span>'
            f'<span class="info-value">{dut_name}</span></div>'
            f'<div class="info-item"><span class="info-label">Description</span>'
            f'<span class="info-value">{dut_desc}</span></div>'
            f'<div class="info-item"><span class="info-label">Part Number</span>'
            f'<span class="info-value">{dut_pid}</span></div>'
            f'{dut_rev_html}'
            f'<div class="info-item"><span class="info-label">Serial Number</span>'
            f'<span class="info-value text-mono">{serial_number}</span></div>'
            f'</div>'
            f'{dut_img_html}'
            f'</div></div>'

            # Program card
            f'<div class="card" style="margin-bottom:0">'
            f'<div class="card-title">Test Program {modified_ind}</div>'
            f'<div class="info-item"><span class="info-label">Program</span>'
            f'<span class="info-value">{program_name}</span></div>'
            f'<div class="info-item"><span class="info-label">Description</span>'
            f'<span class="info-value">{program_desc}</span></div>'
            f'<div class="info-item"><span class="info-label">Kind</span>'
            f'<span class="info-value">{run_kind_label(getattr(self.run, "run_kind", ""))}</span></div>'
            f'<div class="info-item"><span class="info-label">Start Time</span>'
            f'<span class="info-value text-mono">{start_str}</span></div>'
            f'<div class="info-item"><span class="info-label">Duration</span>'
            f'<span class="info-value text-mono">{dur_str}</span></div>'
            f'<div class="info-item"><span class="info-label">Operator</span>'
            f'<span class="info-value">{operator_str}</span></div>'
            f'{config_name_html}'
            f'{config_pn_html}'
            f'{config_rev_html}'
            f'<div class="info-item"><span class="info-label">Config Hash</span>'
            f'<span class="info-value text-mono" style="font-size:0.75rem">{config_hash_display}</span></div>'
            f'<div class="info-item"><span class="info-label">Station Hash</span>'
            f'<span class="info-value text-mono" style="font-size:0.75rem">{station_hash_display}</span></div>'
            f'{stopped_html}'
            f'</div>'

            f'</div>\n'  # end .two-col

            # Station
            f'{station_html}\n'

            # Attributes
            f'{attrs_html}\n'

            # Calibration state at run start
            f'{calibration_html}\n'

            # Reference unit comparison (verification runs)
            f'{reference_html}\n'

            # Run metadata
            f'{metadata_html}\n'

            # Results table
            f'<div class="card">'
            f'<div class="card-title">Detailed Test Results</div>'
            f'{table_html}'
            f'</div>\n'


            # Attachments
            f'<div class="card">'
            f'<div class="card-title">Attachments</div>'
            f'{attachments_html}'
            f'</div>\n'

            f'{footer_html}'

            f'</div>\n'  # end .container
            f'{self._theme_script_html()}\n'
            f'</body>\n'
            f'</html>'
        )

        plotly_js = plotly.offline.get_plotlyjs()
        return head + plotly_js + rest
