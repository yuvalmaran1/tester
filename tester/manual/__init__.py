"""
tester.manual
=============
Generates a tester's PDF user manual from:

* the framework's standard operator and administrator chapters (``content.py``),
* the tester's own data: DUTs, programs, suites and test limits from ``duts.json``
  and the station settings from its ``StationConfig`` model,
* optional hand-written markdown chapters (fixture set-up, safety, ...).

Normally built by ``python -m tester.package`` from the ``manual`` section of
``installer.json``; see ``doc/installer.md``.
"""
import datetime
import html
import importlib
import re
import sys
from pathlib import Path
from typing import List, Optional

import pyjson5 as json
from pydantic import BaseModel, ConfigDict, Field
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (Image, KeepTogether, ListFlowable, ListItem, PageBreak, Paragraph,
                                SimpleDocTemplate, Spacer, Table, TableStyle)
from reportlab.platypus.tableofcontents import TableOfContents

from . import content
from ..TestProgram import run_kind_label
from ..pdf_images import svg_drawing

MANUAL_FILE = "user-manual.pdf"
ACCENT = colors.HexColor("#4f46e5")
MUTED = colors.HexColor("#64748b")
BORDER = colors.HexColor("#cbd5e1")
HEADER_BG = colors.HexColor("#eef2ff")
PAGE_W, PAGE_H = A4
MARGIN = 20 * mm
TEXT_W = PAGE_W - 2 * MARGIN


class ManualConfig(BaseModel):
    """``manual`` section of ``installer.json``. Paths are relative to ``installer.json``."""
    model_config = ConfigDict(extra='forbid')

    title: Optional[str] = Field(None, description="Title page heading (default: '<name> User Manual')")
    duts: Optional[str] = Field("duts.json", description="duts.json documented in the 'Devices and test programs' chapter")
    station_config: Optional[str] = Field(
        None, description="'module:Class' of the tester's StationConfig subclass, documented in 'Station settings'")
    chapters: List[str] = Field(default_factory=list,
                                description="Markdown chapters added after the operator chapters")
    logo: Optional[str] = Field(None, description="Image shown on the title page")


# ── Styles ────────────────────────────────────────────────────────────────────

def _styles():
    base = getSampleStyleSheet()
    body = ParagraphStyle("Body", parent=base["BodyText"], fontName="Helvetica", fontSize=10, leading=14,
                          spaceAfter=6)
    return {
        "body": body,
        "small": ParagraphStyle("Small", parent=body, fontSize=8.5, leading=11, spaceAfter=0),
        "cell_head": ParagraphStyle("CellHead", parent=body, fontName="Helvetica-Bold", fontSize=8.5,
                                    leading=11, spaceAfter=0),
        "note": ParagraphStyle("Note", parent=body, backColor=HEADER_BG, borderPadding=(6, 8, 6, 8),
                               borderColor=ACCENT, borderWidth=0, leftIndent=8, rightIndent=8,
                               spaceBefore=4, spaceAfter=10),
        "h1": ParagraphStyle("H1", parent=base["Heading1"], fontName="Helvetica-Bold", fontSize=18, leading=22,
                             textColor=ACCENT, spaceBefore=0, spaceAfter=10),
        "h2": ParagraphStyle("H2", parent=base["Heading2"], fontName="Helvetica-Bold", fontSize=13, leading=17,
                             spaceBefore=12, spaceAfter=6),
        "h3": ParagraphStyle("H3", parent=base["Heading3"], fontName="Helvetica-Bold", fontSize=11, leading=14,
                             spaceBefore=8, spaceAfter=4),
        "caption": ParagraphStyle("Caption", parent=body, fontSize=8.5, textColor=MUTED, alignment=TA_CENTER),
        "title": ParagraphStyle("Title", parent=body, fontName="Helvetica-Bold", fontSize=26, leading=32,
                                alignment=TA_CENTER, textColor=ACCENT, spaceAfter=12),
        "subtitle": ParagraphStyle("Subtitle", parent=body, fontSize=12, leading=16, alignment=TA_CENTER,
                                   textColor=MUTED),
        "toc_title": ParagraphStyle("TocTitle", parent=base["Heading1"], fontName="Helvetica-Bold", fontSize=18,
                                    textColor=ACCENT, spaceAfter=12),
    }


def _text(value) -> str:
    """Escape text for reportlab markup; the standard fonts only cover Windows-1252."""
    text = html.escape(str(value), quote=False)
    return text.encode("cp1252", errors="replace").decode("cp1252")


def _inline(text: str) -> str:
    """Markdown inline formatting -> reportlab paragraph markup."""
    out = _text(text)
    out = re.sub(r"`([^`]+)`", r'<font face="Courier">\1</font>', out)
    out = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", out)
    out = re.sub(r"(?<![*\w])\*([^*]+)\*(?!\*)", r"<i>\1</i>", out)
    return out


# ── Building blocks ───────────────────────────────────────────────────────────

class _Heading(Paragraph):
    """Heading paragraph that is listed in the table of contents and PDF outline."""

    def __init__(self, text, style, level):
        super().__init__(_inline(text), style)
        self.toc_level = level
        self.toc_text = re.sub(r"<[^>]+>", "", _inline(text))


def _table(rows, styles, col_widths=None, header=True):
    if not rows:
        return Spacer(1, 0)
    cols = max(len(r) for r in rows)
    rows = [list(r) + [""] * (cols - len(r)) for r in rows]
    if col_widths is None:
        weights = [max(4, min(40, max(len(re.sub(r"<[^>]+>", "", str(r[c]))) for r in rows))) for c in range(cols)]
        col_widths = [TEXT_W * w / sum(weights) for w in weights]
    cells = [[Paragraph(str(v), styles["cell_head"] if header and i == 0 else styles["small"]) for v in row]
             for i, row in enumerate(rows)]
    t = Table(cells, colWidths=col_widths, repeatRows=1 if header else 0, hAlign="LEFT")
    style = [("GRID", (0, 0), (-1, -1), 0.5, BORDER),
             ("VALIGN", (0, 0), (-1, -1), "TOP"),
             ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]
    if header:
        style.append(("BACKGROUND", (0, 0), (-1, 0), HEADER_BG))
    t.setStyle(TableStyle(style))
    return t


def _image(path: Path, styles, caption="", max_w=TEXT_W, max_h=110 * mm, plain=False):
    if not path.is_file():
        return Paragraph(_text(f"[missing image: {path.name}]"), styles["small"])
    if path.suffix.lower() == ".svg":
        img = svg_drawing(str(path), max_w, max_h, upscale=False)
        if img is None:
            print(f"[tester.manual] warning: cannot read SVG image {path}", file=sys.stderr)
            return Paragraph(_text(f"[unsupported image: {path.name}]"), styles["small"])
        if plain:
            return img
        parts = [img] + ([Paragraph(_inline(caption), styles["caption"])] if caption else [])
        return KeepTogether(parts + [Spacer(1, 4)])
    try:
        img = Image(str(path))
    except Exception as e:
        # reportlab reads raster images (PNG, JPG, GIF, BMP); SVG goes through svglib above
        print(f"[tester.manual] warning: cannot use image {path} ({type(e).__name__}); use PNG, JPG or SVG",
              file=sys.stderr)
        return Paragraph(_text(f"[unsupported image: {path.name}]"), styles["small"])
    scale = min(max_w / img.imageWidth, max_h / img.imageHeight, 1.0)
    img.drawWidth, img.drawHeight = img.imageWidth * scale, img.imageHeight * scale
    if plain:  # e.g. inside a table cell, where KeepTogether cannot be laid out
        return img
    parts = [img] + ([Paragraph(_inline(caption), styles["caption"])] if caption else [])
    return KeepTogether(parts + [Spacer(1, 4)])


def markdown_flowables(text: str, styles, base_dir: Path = Path("."), replacements=None, first_page_break=True):
    """Convert the supported markdown subset to flowables (``#`` starts a new chapter page)."""
    for key, value in (replacements or {}).items():
        text = text.replace(key, value)
    flow, para, items, table = [], [], [], []
    list_kind = None
    first_h1 = True

    def flush():
        nonlocal para, items, table, list_kind
        if para:
            flow.append(Paragraph(_inline(" ".join(para)), styles["body"]))
        if items:
            flow.append(ListFlowable(
                [ListItem(Paragraph(_inline(i), styles["body"]), leftIndent=14) for i in items],
                bulletType="1" if list_kind == "ol" else "bullet", start=1 if list_kind == "ol" else None,
                bulletFormat="%s." if list_kind == "ol" else None,
                leftIndent=14, bulletFontSize=8 if list_kind == "ul" else 10))
        if table:
            rows = [r for r in table if not re.fullmatch(r"\|?[\s:|-]+\|?", r)]
            flow.append(_table([[_inline(c.strip()) for c in r.strip().strip("|").split("|")] for r in rows], styles))
            flow.append(Spacer(1, 6))
        para, items, table, list_kind = [], [], [], None

    for raw in text.splitlines():
        line = raw.rstrip()
        heading = re.match(r"^(#{1,3})\s+(.*)", line)
        if heading:
            flush()
            level = len(heading.group(1))
            if level == 1 and (first_page_break or not first_h1):
                flow.append(PageBreak())
            first_h1 = first_h1 and level != 1
            flow.append(_Heading(heading.group(2), styles[f"h{level}"], level - 1))
        elif m := re.match(r"^!\[(.*?)\]\((.*?)\)\s*$", line):
            flush()
            flow.append(_image((base_dir / m.group(2)).resolve(), styles, m.group(1)))
        elif line.startswith("|"):
            if para or items:
                flush()
            table.append(line)
        elif m := re.match(r"^\s*[-*]\s+(.*)", line):
            if list_kind != "ul":
                flush()
            list_kind = "ul"
            items.append(m.group(1))
        elif m := re.match(r"^\s*\d+[.)]\s+(.*)", line):
            if list_kind != "ol":
                flush()
            list_kind = "ol"
            items.append(m.group(1))
        elif line.startswith(">"):
            flush()
            flow.append(Paragraph(_inline(line.lstrip("> ")), styles["note"]))
        elif not line.strip():
            flush()
        elif items and raw.startswith((" ", "\t")):
            items[-1] += " " + line.strip()
        else:
            if table:
                flush()
            para.append(line.strip())
    flush()
    return flow


# ── Generated reference chapters ──────────────────────────────────────────────

def _limits(tol) -> str:
    if not isinstance(tol, dict) or not tol:
        return "-"
    if "expected" in tol:
        return f"= {tol['expected']}"
    lo, hi = tol.get("min"), tol.get("max")
    if isinstance(lo, list) or isinstance(hi, list):
        n = len(lo) if isinstance(lo, list) else len(hi)
        return f"limit curve ({n} points)"
    if lo is not None and hi is not None:
        return f"{lo} to {hi}"
    if lo is not None:
        return f">= {lo}"
    if hi is not None:
        return f"<= {hi}"
    return ", ".join(f"{k}={v}" for k, v in tol.items())


def _test_notes(tc: dict, cal_names: dict | None = None) -> str:
    notes = []
    if tc.get("infoonly"):
        notes.append("information only")
    if tc.get("abortonfailure"):
        notes.append("stops the run if it fails")
    if tc.get("retry"):
        notes.append(f"retried up to {tc['retry']}x")
    if tc.get("skip"):
        notes.append("skipped by default")
    if tc.get("requires"):
        notes.append(_needs(tc["requires"], cal_names))
    return ", ".join(notes)


def _needs(requires, cal_names: dict | None) -> str:
    ids = [requires] if isinstance(requires, str) else list(requires or [])
    return "needs " + " and ".join((cal_names or {}).get(i, i) for i in ids)


def _validity(cal: dict) -> str:
    parts = []
    if cal.get("valid_days") is not None:
        parts.append(f"{cal['valid_days']:g} day{'' if cal['valid_days'] == 1 else 's'}")
    if cal.get("valid_runs") is not None:
        parts.append(f"{cal['valid_runs']} production run{'' if cal['valid_runs'] == 1 else 's'}")
    text = " or ".join(parts)
    soon = []
    if cal.get("lead_days"):
        soon.append(f"{cal['lead_days']:g} days")
    if cal.get("lead_runs"):
        soon.append(f"{cal['lead_runs']} runs")
    if soon:
        text += f" (due soon {' / '.join(soon)} before)"
    return text


def _calibration_users(data: dict, cal_id: str) -> list[str]:
    users = []
    for dut in data.get("duts", []):
        for prog in dut.get("programs", []):
            if cal_id in (prog.get("requires") or []):
                users.append(f"program {prog.get('name', '')}")
        for suite in dut.get("testsuites", []):
            if cal_id in (suite.get("requires") or []):
                users.append(f"suite {suite.get('name', '')}")
            users += [f"test {tc.get('name', '')}" for tc in suite.get("testcases", [])
                      if cal_id in (tc.get("requires") or [])]
    return users


def calibrations_flowables(data: dict, styles):
    """Calibrations / self-tests / verifications declared in duts.json, and the maintenance log categories."""
    from ..Maintenance import DEFAULT_MAINTENANCE_CATEGORIES
    cals = data.get("calibrations") or []
    flow = [_Heading("Calibrations and self-tests", styles["h2"], 1)]
    if not cals:
        flow.append(Paragraph("This tester declares no calibrations or self-tests: no test depends on station "
                              "maintenance, and reports show <b>No Calibration Required</b>.", styles["body"]))
    else:
        flow.append(Paragraph(
            "Station maintenance that must be valid before the tests that need it can run. Each is performed by "
            "the program shown and stays valid for the period shown after it last passed on the station "
            "(see <i>Calibration, self-tests and station maintenance</i>).", styles["body"]))
        rows = [["Name", "Kind", "Performed by", "Valid for", "Needed by"]]
        for c in cals:
            users = _calibration_users(data, c.get("id"))
            rows.append([f"<b>{_text(c.get('name') or c.get('id', ''))}</b>"
                         + (f"<br/>{_text(c['description'])}" if c.get("description") else ""),
                         _text(run_kind_label(c.get("kind") or "calibration")),
                         _text(f"{c.get('program', '')} ({c.get('dut', '')})"),
                         _text(_validity(c)), _text(", ".join(users) or "-")])
        flow.append(_table(rows, styles, col_widths=[0.24 * TEXT_W, 0.12 * TEXT_W, 0.2 * TEXT_W,
                                                     0.2 * TEXT_W, 0.24 * TEXT_W]))
    cats = data.get("maintenance_categories") or list(DEFAULT_MAINTENANCE_CATEGORIES)
    flow += [Spacer(1, 6), Paragraph("<b>Maintenance log categories:</b> " + _text(", ".join(cats)) + ".",
                                     styles["body"])]
    return flow


def duts_flowables(duts_path: Path, styles):
    data = json.loads(duts_path.read_text(encoding="utf-8-sig"))
    cal_names = {c.get("id"): c.get("name") or c.get("id") for c in data.get("calibrations") or []}
    flow = [PageBreak(), _Heading("Devices and test programs", styles["h1"], 0),
            Paragraph("The devices this tester can test, their test programs, and every test with its limits. "
                      "A unit passes a test when the measured value is within the limits shown.", styles["body"])]
    flow += calibrations_flowables(data, styles)
    for dut in data.get("duts", []):
        flow.append(_Heading(dut.get("name", "Device"), styles["h2"], 1))
        info = [["Description", _text(dut.get("description", ""))],
                ["Part Number", _text(dut.get("part_number") or dut.get("product_id", ""))]]
        if dut.get("revision"):
            info.append(["Revision", _text(dut.get("revision", ""))])
        image = (duts_path.parent / dut["image"]) if dut.get("image") else None
        info_table = _table(info, styles, col_widths=[30 * mm, TEXT_W - 30 * mm - (50 * mm if image else 0)],
                            header=False)
        if image and image.is_file():
            flow.append(Table([[info_table, _image(image, styles, max_w=45 * mm, max_h=40 * mm, plain=True)]],
                              colWidths=[TEXT_W - 50 * mm, 50 * mm],
                              style=[("VALIGN", (0, 0), (-1, -1), "TOP")], hAlign="LEFT"))
        else:
            flow.append(info_table)
        flow.append(Spacer(1, 6))

        suites = {s.get("name"): s for s in dut.get("testsuites", [])}
        rows = [["Program", "Description", "Test suites", "Notes"]]
        for prog in dut.get("programs", []):
            names = []
            for entry in prog.get("testsuites", []):
                if isinstance(entry, str):
                    names.append(entry)
                else:
                    label = entry.get("name") or entry.get("testsuite")
                    names.append(f"{label} (x{entry['reps']})" if entry.get("reps", 1) > 1 else label)
            notes = []
            if prog.get("kind") and prog.get("kind") != "production":
                notes.append(f"station maintenance ({run_kind_label(prog['kind']).lower()})")
            if prog.get("admin_only"):
                notes.append("administrators only")
            if prog.get("retry"):
                notes.append(f"repeated up to {prog['retry']}x on failure")
            if prog.get("requires"):
                notes.append(_needs(prog["requires"], cal_names))
            rows.append([f"<b>{_text(prog.get('name', ''))}</b>", _text(prog.get("description", "")),
                         _text(", ".join(names)), _text(", ".join(notes))])
        flow += [Paragraph("<b>Test programs</b>", styles["body"]),
                 _table(rows, styles, col_widths=[0.2 * TEXT_W, 0.36 * TEXT_W, 0.28 * TEXT_W, 0.16 * TEXT_W]),
                 Spacer(1, 6)]

        for suite in suites.values():
            parts = [_Heading(f"Test suite: {suite.get('name', '')}", styles["h3"], 2)]
            if suite.get("retry"):
                parts.append(Paragraph(_text(f"The whole suite is repeated up to {suite['retry']} times if a test fails."),
                                       styles["small"]))
            if suite.get("requires"):
                parts.append(Paragraph(_text(f"Every test in this suite {_needs(suite['requires'], cal_names)}."),
                                       styles["small"]))
            rows = [["Test", "Limits", "Unit", "Notes"]]
            for tc in suite.get("testcases", []):
                rows.append([_text(tc.get("name", "")), _text(_limits(tc.get("tolerance"))),
                             _text(tc.get("unit", "")), _text(_test_notes(tc, cal_names))])
            parts.append(_table(rows, styles, col_widths=[0.38 * TEXT_W, 0.22 * TEXT_W, 0.1 * TEXT_W, 0.3 * TEXT_W]))
            # Keep short suites on one page; long ones may break (the header row repeats)
            flow += [KeepTogether(parts)] if len(rows) < 12 else parts
            flow.append(Spacer(1, 4))
    return flow


def load_station_class(spec: Optional[str], project: Path):
    from ..StationConfig import StationConfig
    if not spec:
        return StationConfig
    module_name, _, class_name = spec.partition(":")
    sys.path.insert(0, str(project))
    try:
        return getattr(importlib.import_module(module_name), class_name)
    finally:
        sys.path.remove(str(project))


def station_flowables(station_cls, styles):
    from ..StationConfig import station_schema
    schema = station_schema(station_cls)
    flow = [PageBreak(), _Heading("Station settings", styles["h1"], 0),
            Paragraph("Each station has its own settings (instrument addresses, ports and similar). "
                      "They are entered by an administrator on the <b>Station Settings</b> page "
                      "or on the setup screen of a new installation.", styles["body"])]
    rows = [["Setting", "Description", "Default", "Allowed values"]]
    for name, prop in schema.get("properties", {}).items():
        while "$ref" in prop:
            prop = schema.get("$defs", {}).get(prop["$ref"].split("/")[-1], {})
        allowed = []
        if "enum" in prop:
            allowed.append(", ".join(str(v) for v in prop["enum"]))
        for key, label in (("minimum", ">="), ("exclusiveMinimum", ">"), ("maximum", "<="), ("exclusiveMaximum", "<")):
            if key in prop:
                allowed.append(f"{label} {prop[key]}")
        if "pattern" in prop:
            allowed.append(f"format {prop['pattern']}")
        secret = prop.get("format") == "password" or prop.get("writeOnly")
        field = station_cls.model_fields.get(name)
        default = "-" if secret or field is None or field.is_required() else field.get_default(call_default_factory=True)
        rows.append([f"<b>{_text(prop.get('title', name))}</b>",
                     _text(prop.get("description", "") + (" (secret, not displayed)" if secret else "")),
                     _text(default), _text("; ".join(allowed))])
    flow.append(_table(rows, styles, col_widths=[0.24 * TEXT_W, 0.4 * TEXT_W, 0.16 * TEXT_W, 0.2 * TEXT_W]))
    return flow


# ── Document ──────────────────────────────────────────────────────────────────

class _ManualDoc(SimpleDocTemplate):
    def __init__(self, path, title, **kw):
        super().__init__(str(path), pagesize=A4, leftMargin=MARGIN, rightMargin=MARGIN,
                         topMargin=MARGIN + 6 * mm, bottomMargin=MARGIN, title=title, **kw)
        self.manual_title = title
        self._heading_count = 0

    def afterFlowable(self, flowable):
        if isinstance(flowable, _Heading):
            self._heading_count += 1
            key = f"h{self._heading_count}"
            self.canv.bookmarkPage(key)
            # the outline takes plain text; the contents page takes paragraph markup
            self.canv.addOutlineEntry(html.unescape(flowable.toc_text), key, level=flowable.toc_level,
                                      closed=flowable.toc_level > 0)
            if flowable.toc_level < 2:
                self.notify("TOCEntry", (flowable.toc_level, flowable.toc_text, self.page, key))

    def handle_documentBegin(self):
        self._heading_count = 0
        super().handle_documentBegin()


def _page_decorations(canvas, doc):
    if doc.page == 1:
        return
    canvas.saveState()
    canvas.setFont("Helvetica", 8)
    canvas.setFillColor(MUTED)
    canvas.drawString(MARGIN, PAGE_H - MARGIN + 2 * mm, _text(doc.manual_title))
    canvas.drawRightString(PAGE_W - MARGIN, MARGIN - 8 * mm, f"Page {doc.page}")
    canvas.setStrokeColor(BORDER)
    canvas.line(MARGIN, PAGE_H - MARGIN, PAGE_W - MARGIN, PAGE_H - MARGIN)
    canvas.restoreState()


def build_manual(project: Path, output: Path, *, name: str, version: str, publisher: str = "",
                 config: Optional[ManualConfig] = None, url: str = "http://127.0.0.1:5050/",
                 data_dir: str = "the data folder") -> Path:
    """Write the user manual PDF to ``output`` and return its path."""
    config = config or ManualConfig()
    project, output = Path(project), Path(output)
    styles = _styles()
    title = config.title or f"{name} User Manual"
    replacements = {"%NAME%": name, "%URL%": url, "%DATA_DIR%": data_dir}

    story = [Spacer(1, 45 * mm)]
    if config.logo:
        story += [_image(project / config.logo, styles, max_w=60 * mm, max_h=35 * mm), Spacer(1, 10 * mm)]
    story += [Paragraph(_text(title), styles["title"]),
              Paragraph(_text(f"Version {version}"), styles["subtitle"])]
    if publisher:
        story.append(Paragraph(_text(publisher), styles["subtitle"]))
    story += [Spacer(1, 6), Paragraph(datetime.date.today().strftime("%d %B %Y"), styles["subtitle"])]

    toc = TableOfContents()
    toc.levelStyles = [ParagraphStyle("TOC0", fontName="Helvetica-Bold", fontSize=11, leading=16, leftIndent=0),
                       ParagraphStyle("TOC1", fontName="Helvetica", fontSize=10, leading=14, leftIndent=12)]
    story += [PageBreak(), Paragraph("Contents", styles["toc_title"]), toc]

    for chapter in content.OPERATOR_CHAPTERS:
        story += markdown_flowables(chapter, styles, replacements=replacements)
    for rel in config.chapters:
        path = project / rel
        story += markdown_flowables(path.read_text(encoding="utf-8-sig"), styles, base_dir=path.parent,
                                    replacements=replacements)
    if config.duts and (project / config.duts).is_file():
        story += duts_flowables(project / config.duts, styles)
    story += station_flowables(load_station_class(config.station_config, project), styles)
    for chapter in content.ADMIN_CHAPTERS:
        story += markdown_flowables(chapter, styles, replacements=replacements)

    output.parent.mkdir(parents=True, exist_ok=True)
    doc = _ManualDoc(output, title, author=publisher, subject=f"{name} {version}")
    doc.multiBuild(story, onFirstPage=_page_decorations, onLaterPages=_page_decorations)
    return output
