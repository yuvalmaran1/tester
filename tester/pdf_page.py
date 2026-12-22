"""Page layout shared by the printable reports: classification, header with the company logo,
footer text, page numbers and the demo watermark."""
import io
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas as pdfcanvas
from reportlab.platypus import Paragraph, SimpleDocTemplate

from .pdf_images import PdfLogo

_PDF_REPLACE = {'\u2192': '->', '\u2190': '<-', '\u2014': '-', '\u2013': '-', '\u00b7': '-'}


def pdf_text(value) -> str:
    """Text safe for the bundled PDF font (no arrows or other glyphs it lacks)."""
    s = str(value if value is not None else '')
    for a, b in _PDF_REPLACE.items():
        s = s.replace(a, b)
    return s


class PdfPage:
    """A4 portrait page for a report about the station *station* (``Tester._report_station_info()``)."""

    CONTENT_WIDTH = 186 * mm

    def __init__(self, station: dict, subtitle: str, right_line: str, company_name: str = ''):
        from .TestReport import TestReport
        TestReport._register_pdf_fonts()
        self.font, self.bold = TestReport.PDF_FONT, TestReport.PDF_FONT_BOLD
        self.company_name = company_name
        self.tester_name = str(station.get('tester') or 'Tester')
        self.station_id = str(station.get('station_id') or '-')
        self.right_line = right_line
        self.demo = bool(station.get('demo_mode'))
        self.classification = '   |   '.join(
            f'{label}: {station[key]}' for label, key in (('Security Classification', 'security_classification'),
                                                          ('Corporate Classification', 'corporate_classification'))
            if station.get(key))
        if station.get('report_form_version'):
            subtitle += f"  |  Form Version {station['report_form_version']}"
        self.subtitle = f'{company_name}  |  {subtitle}' if company_name else subtitle
        self.logo = PdfLogo.load(str(station.get('company_logo') or ''), 38 * mm, 9.5 * mm)

        self.footer = None
        self.footer_bottom = 3.5 * mm
        self.footer_meta_y, self.footer_line_y, self.bottom_margin = 5.5 * mm, 9.0 * mm, 14 * mm
        if station.get('report_footer'):
            style = ParagraphStyle('PageFooter', fontName=self.font, fontSize=6.2, leading=7.4,
                                   textColor=colors.HexColor('#64748b'), alignment=TA_LEFT)
            self.footer = Paragraph(escape(pdf_text(station['report_footer'])), style)
            _, height = self.footer.wrap(self.CONTENT_WIDTH, 40 * mm)
            self.footer_meta_y = self.footer_bottom + height + 2.0 * mm
            self.footer_line_y = self.footer_meta_y + 3.4 * mm
            self.bottom_margin = self.footer_line_y + 3.0 * mm

    def build(self, story: list, title: str) -> bytes:
        buf = io.BytesIO()
        doc = SimpleDocTemplate(
            buf, pagesize=A4, leftMargin=12 * mm, rightMargin=12 * mm,
            topMargin=(28 * mm if self.classification else 25 * mm), bottomMargin=self.bottom_margin,
            title=title, author=self.company_name or self.tester_name)
        bold, demo = self.bold, self.demo

        class DemoOverlayCanvas(pdfcanvas.Canvas):
            def showPage(self):
                if demo:
                    page_w, page_h = A4
                    self.saveState()
                    self.translate(page_w / 2.0, page_h / 2.0)
                    self.rotate(35)
                    self.setFillAlpha(0.18)
                    self.setFillColor(colors.HexColor('#dc2626'))
                    self.setFont(bold, 72)
                    self.drawCentredString(0, 8 * mm, 'DEMO')
                    self.setFont(bold, 18)
                    self.drawCentredString(0, -10 * mm, 'SIMULATED STATION')
                    self.restoreState()
                super().showPage()

        doc.build(story, onFirstPage=self._chrome, onLaterPages=self._chrome, canvasmaker=DemoOverlayCanvas)
        return buf.getvalue()

    def _chrome(self, canvas, d):
        canvas.saveState()
        page_w, page_h = A4
        header_top = page_h - 6.0 * mm
        if self.classification:
            canvas.setFillColor(colors.HexColor('#475569'))
            canvas.setFont(self.font, 7.6)
            canvas.drawCentredString(page_w / 2.0, page_h - 7.5 * mm, self.classification)
            header_top = page_h - 10.5 * mm

        header_h = 11.5 * mm
        header_line_y = header_top - header_h
        text_x = d.leftMargin
        if self.logo is not None:
            self.logo.draw(canvas, d.leftMargin, header_line_y + (header_h - self.logo.height) / 2.0 + 0.6 * mm)
            text_x = d.leftMargin + self.logo.width + 3.5 * mm

        canvas.setFillColor(colors.HexColor('#111827'))
        canvas.setFont(self.bold, 11.5)
        canvas.drawString(text_x, header_top - 4.8 * mm, pdf_text(self.tester_name))
        canvas.setFillColor(colors.HexColor('#64748b'))
        canvas.setFont(self.font, 7.4)
        canvas.drawString(text_x, header_top - 8.8 * mm, pdf_text(self.subtitle))

        right_x = page_w - d.rightMargin
        canvas.setFillColor(colors.HexColor('#334155'))
        canvas.setFont(self.bold, 7.2)
        canvas.drawRightString(right_x, header_top - 4.2 * mm, pdf_text(f'STATION: {self.station_id}'))
        canvas.setFillColor(colors.HexColor('#64748b'))
        canvas.setFont(self.font, 7.2)
        canvas.drawRightString(right_x, header_top - 8.4 * mm, pdf_text(self.right_line))

        canvas.setStrokeColor(colors.HexColor('#4f46e5'))
        canvas.setLineWidth(1.3)
        canvas.line(d.leftMargin, header_line_y, right_x, header_line_y)

        canvas.setStrokeColor(colors.HexColor('#dbe3ef'))
        canvas.setLineWidth(0.5)
        canvas.line(d.leftMargin, self.footer_line_y, right_x, self.footer_line_y)
        canvas.setFillColor(colors.HexColor('#64748b'))
        canvas.setFont(self.font, 7.6)
        left = [p for p in (self.company_name, self.tester_name, f'Station {self.station_id}') if p]
        canvas.drawString(d.leftMargin, self.footer_meta_y, '  |  '.join(left))
        canvas.drawRightString(right_x, self.footer_meta_y, f'Page {d.page}')
        if self.footer is not None:
            self.footer.drawOn(canvas, d.leftMargin, self.footer_bottom)
        canvas.restoreState()
