"""Images for reportlab PDFs: raster files (PNG, JPG, ...) and SVG (through svglib)."""
from __future__ import annotations

import os

from reportlab.graphics import renderPDF
from reportlab.lib.utils import ImageReader


def svg_drawing(path: str, max_w: float, max_h: float, upscale: bool = True):
    """The SVG at *path* as a reportlab Drawing scaled to fit *max_w* x *max_h*, or None.

    The Drawing is also a flowable, so it can go straight into a story.
    """
    try:
        from svglib.svglib import svg2rlg
        drawing = svg2rlg(str(path))
    except Exception:
        return None
    if drawing is None or not drawing.width or not drawing.height:
        return None
    scale = min(max_w / drawing.width, max_h / drawing.height)
    if not upscale:
        scale = min(scale, 1.0)
    drawing.scale(scale, scale)
    drawing.width, drawing.height = drawing.width * scale, drawing.height * scale
    return drawing


class PdfLogo:
    """A logo scaled to fit a box, drawn onto a canvas (page headers)."""

    def __init__(self, image, width: float, height: float):
        self._image = image
        self.width = width
        self.height = height

    @classmethod
    def load(cls, path: str, max_w: float, max_h: float) -> 'PdfLogo | None':
        if not path or not os.path.isfile(path):
            return None
        if path.lower().endswith('.svg'):
            drawing = svg_drawing(path, max_w, max_h)
            return cls(drawing, drawing.width, drawing.height) if drawing is not None else None
        try:
            reader = ImageReader(path)
            w, h = reader.getSize()
        except Exception:
            return None
        if not w or not h:
            return None
        scale = min(max_w / w, max_h / h)
        return cls(reader, w * scale, h * scale)

    def draw(self, canvas, x: float, y: float):
        if isinstance(self._image, ImageReader):
            canvas.drawImage(self._image, x, y, width=self.width, height=self.height, mask='auto')
        else:
            renderPDF.draw(self._image, canvas, x, y)
