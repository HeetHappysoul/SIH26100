"""Draws a PDF page with the quoted words highlighted, so anyone can check a flag."""

from dataclasses import dataclass
from io import BytesIO
from pathlib import Path

import pypdfium2 as pdfium
from PIL import Image, ImageDraw

from bidlens.pdf_text import find_spans
from bidlens.scans import PDFIUM, UNCLEAR, Line, rows, scanned_pages

SCALE = 1.6
_YELLOW = (255, 214, 10, 95)


@dataclass(frozen=True)
class MarkedPage:
    png: bytes
    # Where the marks start and end, as parts of the page height. None: no marks.
    marks: tuple[float, float] | None


def page_with_highlight(path: Path, page_number: int, quotes: list[str]) -> bytes:
    """The page as a PNG, with every quote marked."""
    return marked_page(path, page_number, quotes).png


def crop_to_marks(page: MarkedPage, margin: float = 0.07) -> bytes:
    """Only the strip of the page around the marks."""
    if page.marks is None:
        return page.png
    picture = Image.open(BytesIO(page.png))
    top = max(0.0, page.marks[0] - margin) * picture.height
    bottom = min(1.0, page.marks[1] + margin) * picture.height
    out = BytesIO()
    picture.crop((0, int(top), picture.width, int(bottom))).save(out, "PNG")
    return out.getvalue()


def marked_page(
    path: Path, page_number: int, quotes: list[str], scan: list[Line] | None = None
) -> MarkedPage:
    """`scan` is where the words are, if this scanned page has been read before."""
    if scan is not None or page_number in scanned_pages(path):
        lines = scan if scan is not None else rows(path, page_number)
        with PDFIUM:
            return _draw(path, page_number, quotes, lines)
    with PDFIUM:
        return _draw(path, page_number, quotes)


def _draw(
    path: Path, page_number: int, quotes: list[str], scan: list[Line] | None = None
) -> MarkedPage:
    document = pdfium.PdfDocument(path)
    try:
        page = document[page_number - 1]
        picture = page.render(scale=SCALE).to_pil().convert("RGBA")
        layer = Image.new("RGBA", picture.size, (0, 0, 0, 0))
        draw = ImageDraw.Draw(layer)
        if scan is not None:
            for corners in _words_quoted(scan, quotes):
                spots = [(x * picture.width, y * picture.height) for x, y in corners]
                draw.polygon(spots, fill=_YELLOW)
            quotes = []
        words = page.get_textpage()
        text = words.get_text_range()
        found = [find_spans(quote, text)[:1] for quote in quotes]
        height = page.get_height()
        for start, end in (span for spans in found for span in spans):
            for left, bottom, right, top in _lines(words, start, end):
                box = (left - 1.5, height - top - 1.5, right + 1.5, height - bottom + 2)
                draw.rectangle([value * SCALE for value in box], fill=_YELLOW)
        out = BytesIO()
        Image.alpha_composite(picture, layer).convert("RGB").save(out, "PNG")
        box = layer.getchannel("A").getbbox()
        marks = (box[1] / picture.height, box[3] / picture.height) if box else None
        return MarkedPage(out.getvalue(), marks)
    finally:
        document.close()


def _words_quoted(lines: list[Line], quotes: list[str]) -> list[list]:
    """Where the quoted words are on a scan. OCR gives the place of each piece of
    text, not of each letter, so the whole piece is marked."""
    text, places = "", []
    for line in lines:
        for word in line:
            places.append((len(text), len(text) + len(word.text), word.corners))
            text += word.text + " "
        text = text[:-1] + "\n"
    marked = []
    for quote in quotes:
        for start, end in find_spans(quote.replace(UNCLEAR, ""), text)[:1]:
            marked += [c for a, b, c in places if a < end and start < b]
    return marked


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
