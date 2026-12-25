"""Draws a PDF page with the quoted words highlighted, so anyone can check a flag."""

from io import BytesIO
from pathlib import Path
from threading import Lock

import pypdfium2 as pdfium
from PIL import Image, ImageDraw

from bidlens.pdf_text import find_spans

SCALE = 1.6
_YELLOW = (255, 214, 10, 95)
# PDFium can crash if two threads use it, and each visitor has their own thread.
_ONE_AT_A_TIME = Lock()


def page_with_highlight(path: Path, page_number: int, quotes: list[str]) -> bytes:
    """The page as a PNG, with every quote marked."""
    with _ONE_AT_A_TIME:
        return _draw(path, page_number, quotes)


def _draw(path: Path, page_number: int, quotes: list[str]) -> bytes:
    document = pdfium.PdfDocument(path)
    try:
        page = document[page_number - 1]
        picture = page.render(scale=SCALE).to_pil().convert("RGBA")
        words = page.get_textpage()
        text = words.get_text_range()
        found = [find_spans(quote, text)[:1] for quote in quotes]
        layer = Image.new("RGBA", picture.size, (0, 0, 0, 0))
        draw = ImageDraw.Draw(layer)
        height = page.get_height()
        for start, end in (span for spans in found for span in spans):
            for left, bottom, right, top in _lines(words, start, end):
                box = (left - 1.5, height - top - 1.5, right + 1.5, height - bottom + 2)
                draw.rectangle([value * SCALE for value in box], fill=_YELLOW)
        out = BytesIO()
        Image.alpha_composite(picture, layer).convert("RGB").save(out, "PNG")
        return out.getvalue()
    finally:
        document.close()


def _lines(words, start: int, end: int) -> list[tuple[float, float, float, float]]:
    """One box for each printed line that the quote covers."""
    lines: list[list[float]] = []
    for index in range(start, end):
        left, bottom, right, top = words.get_charbox(index)
        if right <= left or top <= bottom:
            continue  # spaces and line breaks have no size
        if lines and bottom < lines[-1][3] and top > lines[-1][1]:
            last = lines[-1]
            last[0], last[1] = min(last[0], left), min(last[1], bottom)
            last[2], last[3] = max(last[2], right), max(last[3], top)
        else:
            lines.append([left, bottom, right, top])
    return [tuple(line) for line in lines]
