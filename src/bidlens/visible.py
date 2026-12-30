"""Compares the text stored in a PDF with what a person sees on the page.

A PDF can store one amount and show another: under a small white picture, in white
ink, or in a font that draws other letters. BidLens reads the stored text, but the
officer sees the page. So each stored line is also read as a picture. Where the two
differ, BidLens doesn't choose. It shows both to the officer.
"""

import json
import re
from collections import Counter
from ctypes import c_float
from difflib import SequenceMatcher
from math import degrees
from pathlib import Path

import numpy as np
import pypdfium2 as pdfium
from PIL import Image
from pydantic import Field

from bidlens.scans import (
    _NUMBER,
    PDFIUM,
    SIZES,
    as_text,
    cache_file,
    read_line,
    rows,
    scanned_pages,
)
from bidlens.schemas import Strict

_SLIPS = 4  # letters missing or extra in a line. One wrong letter counts as two.
_MOSTLY = 0.7
_FAINT = 60  # shades of grey, out of 255
_UNIT = re.compile(r"iakhs?|iacs?|crores?|cr(?![a-z])|\bnot\b")  # after _fold
# Pictures are often a letterhead or a stamp. Only these are worth the officer's time,
# not a phone number: money, a year, a decimal number, an ID.
_IMPORTANT = re.compile(
    r"\b(rs|inr|turnover|iakhs?|crores?|cr)\b|\d{4}-\d\d|\d[.,]\d"
    r"|\d{2}[a-z]{5}\d{4}|[a-z]{5}\d{4}[a-z]|udyam"
)
_GAP = 14  # points. A wider gap starts another cell of a table.
type Box = tuple[int, int, int, int]  # left, top, right, bottom


class Difference(Strict):
    file: str
    page: int = Field(ge=1)
    stored: str  # empty: only a picture on the page shows this
    shown: str
    few_words: bool = False  # most of the line is as stored, and no number differs

    def touches(self, value: str) -> bool:
        """Is this value printed on the line, or the line a part of the value?"""
        line, value = _plain(self.stored), _plain(value)
        return bool(value) and (value in line or line in value)

    def in_words(self) -> str:
        where = f"{self.file}, page {self.page}"
        if not self.stored:
            return (
                f'A picture on {where} shows "{self.shown}". The text stored in the '
                "file doesn't say this."
            )
        if not self.shown:
            return f'{where} stores the text "{self.stored}", but it can\'t be seen.'
        return (
            f'{where} shows "{self.shown}", but the text stored in the file says '
            f'"{self.stored}".'
        )


def differences(path: Path) -> list[Difference]:
    kept = cache_file(path, "visible-v2")  # only for commands on synthetic data
    if kept and kept.exists():
        found = json.loads(kept.read_text(encoding="utf-8"))
        return [Difference(file=path.name, **d) for d in found]
    found = _compare(path)
    if kept:
        kept.parent.mkdir(parents=True, exist_ok=True)
        text = json.dumps([d.model_dump(exclude={"file"}) for d in found])
        kept.write_text(text, encoding="utf-8")
    return found


def _compare(path: Path) -> list[Difference]:
    scans, found = scanned_pages(path), []
    with PDFIUM:
        document = pdfium.PdfDocument(path)
        count = len(document)
        document.close()
    for number in range(1, count + 1):
        if number in scans:
            continue  # its stored text is never used
        lines, pictures = _look(path, number, SIZES[0])
        doubtful = [n for n, (text, seen) in enumerate(lines) if not _same(text, seen)]
        if doubtful:  # look again at another size, so one slip of the OCR isn't enough
            again, _ = _look(path, number, SIZES[1])
            doubtful = [n for n in doubtful if not _same(*again[n])]
        for n in doubtful:
            stored, shown = lines[n]
            found.append(
                Difference(
                    file=path.name,
                    page=number,
                    stored=stored,
                    shown=shown,
                    few_words=_few_words(stored, shown),
                )
            )
        if pictures and not doubtful:
            found += _only_in_pictures(path, number, [text for text, _ in lines])
    return found


def _look(path: Path, number: int, size: int) -> tuple[list[tuple[str, str]], bool]:
    """Each stored line with what is visible in its place, and whether the page also
    holds pictures."""
    with PDFIUM:
        document = pdfium.PdfDocument(path)
        try:
            page = document[number - 1]
            words = page.get_textpage()
            page.set_rotation(_upright(words))
            drawn = page.render(scale=size / max(page.get_size()))
            picture = drawn.to_pil().convert("L")
            lines = _stored_lines(words, drawn.get_posconv(page), size / 842)
            pictures = _has_pictures(page)
        finally:
            document.close()
    edge, found = round(size / 400), []
    for text, (left, top, right, bottom) in lines:
        crop = (left - edge, top - edge, right + edge, bottom + edge)
        found.append((text, read_line(_without_faint(picture.crop(crop)))))
    return found, pictures


def _upright(words: pdfium.PdfTextPage) -> int:
    """How far to turn the page so that most of its text can be read normally."""
    turns = Counter(
        round(degrees(pdfium.raw.FPDFText_GetCharAngle(words, index)) / 90) * 90 % 360
        for index in range(words.count_chars())
    )
    return turns.most_common(1)[0][0] if turns else 0


def _without_faint(line: Image.Image) -> Image.Image:
    """OCR can read almost white ink on white paper. A person can't, so it goes."""
    grey = np.asarray(line).astype(int)
    if not grey.size:
        return line
    paper = int(np.median(grey))
    clear = np.where(abs(grey - paper) < _FAINT, paper, grey)
    return Image.fromarray(clear.astype(np.uint8)).convert("RGB")


def _stored_lines(words, position, scale: float) -> list[tuple[str, Box]]:
    """Stored text by printed line. Cells far apart in a table count as two."""
    lines: list[list] = []
    gap = _GAP * scale
    for index in range(words.count_chars()):
        char = words.get_text_range(index, 1)
        if not char.strip():
            if lines and char == " ":
                lines[-1][0] += " "
            continue
        x1, y1, x2, y2 = words.get_charbox(index)
        corners = position.to_bitmap(x1, y1), position.to_bitmap(x2, y2)
        (left, right), (top, bottom) = map(sorted, zip(*corners, strict=True))
        if lines:
            last = lines[-1]
            level = top < last[4] and bottom > last[2]
            if level and -gap < left - last[3] < gap:
                last[0] += char
                last[2], last[4] = min(last[2], top), max(last[4], bottom)
                last[3] = max(last[3], right)
                continue
        lines.append([char, left, top, right, bottom])
    return [(text.strip(), tuple(box)) for text, *box in lines]


def _same(stored: str, seen: str) -> bool:
    """Numbers and IDs must match exactly. In words, OCR may slip on a letter or two."""
    first, second = _plain(stored), _plain(seen)
    if _numbers(stored) != _numbers(seen):
        return first == second  # only a space differs: "41 1026"
    if len(first) < 3:
        return True  # a dash or a bullet says nothing
    match = SequenceMatcher(None, first, second, autojunk=False)
    alike = 2 * sum(block.size for block in match.get_matching_blocks())
    return len(first) + len(second) - alike <= min(_SLIPS, len(first) // 2)


def _few_words(stored: str, seen: str) -> bool:
    """A stamp over a heading does this. So does a new company name."""
    if _numbers(stored) != _numbers(seen):
        return False
    match = SequenceMatcher(None, _plain(stored), _plain(seen), autojunk=False)
    return match.ratio() >= _MOSTLY


def _numbers(text: str) -> Counter:
    """Everything that changes an amount: also its unit, and the word "not"."""
    folded = _fold(text)
    return Counter(map(_fold, _NUMBER.findall(text))) + Counter(_UNIT.findall(folded))


def _plain(text: str) -> str:
    return re.sub(r"[^a-z0-9.]", "", _fold(text)).strip(".")


def _fold(text: str) -> str:
    """In many fonts a capital I and a small l are the same stroke."""
    return text.casefold().replace("l", "i")


def _only_in_pictures(path: Path, number: int, stored: list[str]) -> list[Difference]:
    """Rows that show a number the stored text doesn't have, such as a stamp or a
    small scan with a correction."""
    left, found = _numbers("\n".join(stored)), []
    together = _plain(" ".join(stored))
    for line in rows(path, number):
        text = as_text(line)
        extra = _numbers(text) - left
        left -= _numbers(text)
        if extra and _IMPORTANT.search(_fold(text)) and _plain(text) not in together:
            found.append(Difference(file=path.name, page=number, stored="", shown=text))
    return found


def _has_pictures(page: pdfium.PdfPage) -> bool:
    """Anything besides text and straight lines, which are the borders of tables. A
    drawn shape counts, because letters can be drawn too."""
    if pdfium.raw.FPDFPage_GetAnnotCount(page):
        return True
    text, path = pdfium.raw.FPDF_PAGEOBJ_TEXT, pdfium.raw.FPDF_PAGEOBJ_PATH
    return any(
        thing.type != text and not (thing.type == path and _straight(thing))
        for thing in page.get_objects()
        if thing.type != pdfium.raw.FPDF_PAGEOBJ_FORM  # a box around other things
    )


def _straight(shape: pdfium.PdfObject) -> bool:
    raw, last = pdfium.raw, None
    for index in range(raw.FPDFPath_CountSegments(shape)):
        segment = raw.FPDFPath_GetPathSegment(shape, index)
        if raw.FPDFPathSegment_GetType(segment) == raw.FPDF_SEGMENT_BEZIERTO:
            return False
        x, y = c_float(), c_float()
        raw.FPDFPathSegment_GetPoint(segment, x, y)
        moved = raw.FPDFPathSegment_GetType(segment) == raw.FPDF_SEGMENT_MOVETO
        if last and not moved and x.value != last[0] and y.value != last[1]:
            return False
        last = (x.value, y.value)
    return True
