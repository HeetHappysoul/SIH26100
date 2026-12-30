"""Reads scanned pages with an offline OCR engine. Nothing leaves this computer.

OCR can misread a digit, and "1.43 Cr" read as "143 Cr" could make a bad bidder look
fine. So every scan is read twice, at two sizes. A number that both readings don't
agree on is replaced by [unclear], and a person has to look at it. A page with several
of them isn't used at all.
"""

import hashlib
import json
import logging
import math
import re
from collections import Counter
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from statistics import median
from threading import Lock

import pypdfium2 as pdfium
from PIL import Image

UNCLEAR = "[unclear]"
SIZES = (2000, 1500)  # the longest side of the picture, in pixels, for each reading
PICTURE_SHARE = 0.5  # a page mostly covered by a picture is a scan
_MOST_UNCLEAR = 2  # more than this on one page, and none of it is trusted
_VERSION = "3"

# PDFium can crash if two threads use it, and each visitor has their own thread.
PDFIUM = Lock()
_OCR = Lock()

# Only commands that handle synthetic data set this. Uploads are never kept.
CACHE: Path | None = None


@dataclass
class Word:
    """A piece of printed text, and where it is as a share of the page (0 to 1)."""

    text: str
    corners: list[tuple[float, float]]


type Line = list[Word]


# --- Which pages are scans? ---


def scanned_pages(path: Path) -> list[int]:
    """Pages without text, or mostly covered by a picture. The hidden text layer that
    some scanners add isn't trusted, because it can differ from what is visible."""
    with PDFIUM:
        document = pdfium.PdfDocument(path)
        try:
            return [n for n, page in enumerate(document, start=1) if _is_scan(page)]
        finally:
            document.close()


def _is_scan(page: pdfium.PdfPage) -> bool:
    area, covered = page.get_width() * page.get_height(), 0.0
    for picture in page.get_objects(filter=[pdfium.raw.FPDF_PAGEOBJ_IMAGE]):
        left, bottom, right, top = picture.get_bounds()
        covered += max(0.0, right - left) * max(0.0, top - bottom)
    if covered >= PICTURE_SHARE * area:
        return True
    has_text = bool(page.get_textpage().get_text_range().strip())
    return not has_text and any(True for _ in page.get_objects())


# --- Reading ---


def read_scan(path: Path, number: int) -> str:
    """The page as text, one printed row per line. Empty if it is too poor to trust."""
    kept = _cache_file(path, number)
    if kept and kept.exists():
        return json.loads(kept.read_text(encoding="utf-8"))
    first, second = (rows(path, number, size) for size in SIZES)
    text = agreed(first, second)
    # A long item list may have a few more gaps than a certificate.
    if text.count(UNCLEAR) > max(_MOST_UNCLEAR, len(_NUMBER.findall(text)) // 10):
        text = ""
    if kept:
        kept.parent.mkdir(parents=True, exist_ok=True)
        kept.write_text(json.dumps(text), encoding="utf-8")
    return text


def _cache_file(path: Path, number: int) -> Path | None:
    return cache_file(path, f"{number}-v{_VERSION}")


def cache_file(path: Path, what: str) -> Path | None:
    if CACHE is None:
        return None
    key = hashlib.sha256(path.read_bytes()).hexdigest()
    return CACHE / f"{key}-{what}.json"


def rows(path: Path, number: int, size: int = SIZES[0]) -> list[Line]:
    picture = _picture(path, number, size)
    return _into_rows(_recognise(picture), picture.width, picture.height)


def _picture(path: Path, number: int, size: int) -> Image.Image:
    with PDFIUM:
        document = pdfium.PdfDocument(path)
        try:
            page = document[number - 1]
            scale = size / max(page.get_width(), page.get_height())
            return page.render(scale=scale).to_pil().convert("RGB")
        finally:
            document.close()


@cache
def _engine():
    from rapidocr import RapidOCR  # slow to load, and only scans need it

    logging.getLogger("RapidOCR").setLevel(logging.ERROR)
    # Four threads are as fast as all of them, and leave room for other visitors.
    threads = {"EngineConfig.onnxruntime.intra_op_num_threads": 4}
    return RapidOCR(params={"Global.log_level": "error", **threads})


def _recognise(picture: Image.Image) -> list[tuple[str, list[tuple[float, float]]]]:
    import numpy as np

    with _OCR:
        found = _engine()(np.asarray(picture)[:, :, ::-1])  # it expects BGR colours
    if not found.txts:
        return []
    return [
        (text.strip(), [(float(x), float(y)) for x, y in box])
        for text, box in zip(found.txts, found.boxes, strict=True)
        if text.strip()
    ]


def read_line(picture: Image.Image) -> str:
    """One printed line. Quick, because its place is already known."""
    import numpy as np

    if 0 in picture.size:
        return ""
    with _OCR:
        found = _engine().recognize_txt([np.asarray(picture)[:, :, ::-1]])
    return found.txts[0].strip()


def _into_rows(found, width: int, height: int) -> list[Line]:
    """OCR returns loose pieces of text. Put pieces on the same printed row together,
    after undoing the small tilt that a scanner adds."""
    if not found:
        return []
    tilts = [
        math.atan2(box[1][1] - box[0][1], box[1][0] - box[0][0])
        for text, box in found
        if len(text) >= 8
    ]
    tilt = median(tilts) if tilts else 0.0
    pieces = []
    for text, box in found:
        x = sum(point[0] for point in box) / 4
        y = sum(point[1] for point in box) / 4
        tall = math.dist(box[0], box[3])
        level = y * math.cos(tilt) - x * math.sin(tilt)
        corners = [(px / width, py / height) for px, py in box]
        pieces.append((level, tall, box[0][0], Word(text, corners)))
    pieces.sort(key=lambda piece: piece[0])
    grouped: list[list] = []
    for piece in pieces:
        if grouped and piece[0] - grouped[-1][-1][0] < 0.5 * min(
            piece[1], grouped[-1][-1][1]
        ):
            grouped[-1].append(piece)
        else:
            grouped.append([piece])
    return [
        [piece[3] for piece in sorted(group, key=lambda piece: piece[2])]
        for group in grouped
    ]


def as_text(line: Line) -> str:
    return " ".join(word.text for word in line)


# --- Do the two readings agree? ---

_NUMBER = re.compile(
    r"[A-Za-z0-9]*\d[A-Za-z0-9]*(?:[.,/-]+[A-Za-z0-9]*\d[A-Za-z0-9]*)*"
)


def _numbers(line: Line) -> list[str]:
    """Everything with a digit in it: amounts, dates, years and IDs."""
    return _NUMBER.findall(as_text(line))


def _same_characters(line: Line) -> str:
    """The row without its spaces, because OCR often misses one: "8.2Turnover". A
    space between two digits stays, because "1 43" and "143" are different numbers."""
    return re.sub(r"(?<![\d.,])\s+|\s+(?![\d.,])", "", as_text(line))


def agreed(first: list[Line], second: list[Line]) -> str:
    """The first reading, with every number that the second one doesn't confirm
    replaced by [unclear]. A row that only the second one saw is added as unclear."""
    same = Counter(map(_same_characters, first)) & Counter(
        map(_same_characters, second)
    )
    left = Counter(same)
    others = []  # rows of the second reading that the first one doesn't have
    for line in second:
        if left[_same_characters(line)] > 0:
            left[_same_characters(line)] -= 1
        else:
            others.append(line)
    confirmed = Counter(n for line in others for n in _numbers(line))
    lines, seen = [], 0
    for line in first:
        if same[_same_characters(line)] > 0:
            same[_same_characters(line)] -= 1
            lines.append(as_text(line))
            continue
        seen += len(_numbers(line))

        def keep(match: re.Match) -> str:
            if confirmed[match[0]] > 0:
                confirmed[match[0]] -= 1
                return match[0]
            return UNCLEAR

        lines.append(_NUMBER.sub(keep, as_text(line)))
    if sum(len(_numbers(line)) for line in others) > seen:
        lines.append(UNCLEAR)  # the second reading found a number the first missed
    return "\n".join(lines)
