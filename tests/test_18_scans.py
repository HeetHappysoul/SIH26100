"""Scanned pages: read twice, trusted only where both readings agree."""

import io
from pathlib import Path
from random import Random

import pytest
from PIL import Image, ImageChops
from pypdf import PdfReader, PdfWriter

from bidlens import scans
from bidlens.checks import Case, run_checks
from bidlens.page_image import page_with_highlight
from bidlens.pdf_text import quote_on_page, read_pages
from bidlens.reading.answers import FolderAnswer
from bidlens.reading.extract import (
    MAX_SCANNED_PAGES,
    FolderReading,
    assemble,
    load_files,
)
from bidlens.scans import UNCLEAR, Word, agreed, read_scan, scanned_pages
from bidlens.schemas import DocType, Severity, Status
from bidlens.synth.hard import build_hard_cases
from bidlens.synth.scanner import scan_pdf


def line(*texts):
    return [Word(text, []) for text in texts]


@pytest.fixture(scope="module")
def cases(tmp_path_factory):
    found, _ = build_hard_cases(tmp_path_factory.mktemp("scans") / "hard")
    return {case.name: case.folder for case in found}


# --- Two readings ---


def test_numbers_that_both_readings_agree_on_are_kept():
    same = [line("FY 2025-26", "Rs. 1.43 Cr"), line("PAN: ABCCD1234E")]
    assert agreed(same, same) == "FY 2025-26 Rs. 1.43 Cr\nPAN: ABCCD1234E"


def test_a_number_the_readings_disagree_on_is_never_used():
    first, second = [line("2025-26", "143 Cr")], [line("2025-26", "1.43 Cr")]
    assert agreed(first, second) == f"2025-26 {UNCLEAR} Cr"


def test_one_confirmation_does_not_cover_two_numbers():
    first = [line("82 Lakh"), line("82 Lakh")]
    second = [line("82 Lakh"), line("32 Lakh")]
    assert agreed(first, second).count(UNCLEAR) == 1


def test_a_number_that_only_the_second_reading_saw_is_reported():
    first = [line("2025-26", "1.43 Cr")]
    second = [*first, line("Correction: 99.00 Cr")]
    assert UNCLEAR in agreed(first, second)


def test_a_missed_space_is_not_a_disagreement():
    assert agreed([line("8.2 Turnover")], [line("8.2Turnover")]) == "8.2 Turnover"


def test_a_space_inside_a_number_is_a_disagreement():
    assert UNCLEAR in agreed([line("Rs. 1 43 Cr")], [line("Rs. 143 Cr")])


def test_different_spelling_without_digits_is_not_a_problem():
    assert agreed([line("M. lyer")], [line("M. Iyer")]) == "M. lyer"


# --- Whole pages ---


def test_only_scanned_pages_count_as_scans(cases):
    assert scanned_pages(cases["one_file"] / "all_documents.pdf") == []
    assert scanned_pages(cases["scan"] / "pan.pdf") == [1]


def test_a_scan_is_read_like_its_original(cases):
    path = cases["scan_low"] / "turnover.pdf"
    assert not read_pages(path)[0].strip()
    text = read_scan(path, 1)
    assert UNCLEAR not in text
    assert "2025-26" in text and "SPECIMEN" in text


def test_a_poor_scan_is_not_used_at_all(cases):
    files, unreadable = load_files(cases["poor_scan"])
    assert unreadable == ["turnover.pdf"] and "turnover.pdf" not in files


def test_the_visible_picture_wins_over_a_hidden_text_layer(cases):
    """Some scanners add an invisible text layer. A forger could edit it."""
    path = cases["hidden_text"] / "turnover.pdf"
    hidden, seen = read_pages(path)[0], load_files(path.parent)[0]["turnover.pdf"][0]
    row = next(x for x in seen.splitlines() if "2025-26" in x)
    assert "2025-26" in hidden
    assert not quote_on_page(row, 1, [hidden])


def test_one_poor_page_among_good_ones_is_a_gap(cases, tmp_path):
    """Before, a scanned page behind a text page was ignored in silence."""
    writer = PdfWriter()
    for path in (cases["scan_low"] / "pan.pdf", cases["poor_scan"] / "turnover.pdf"):
        writer.add_page(PdfReader(path).pages[0])
    writer.write(tmp_path / "both.pdf")
    files, unreadable = load_files(tmp_path)
    assert files["both.pdf"][0].strip() and unreadable == ["both.pdf"]


def test_too_many_scanned_pages_are_refused(cases, tmp_path, monkeypatch):
    monkeypatch.setattr("bidlens.reading.extract.read_scan", lambda *_: "text")
    page = PdfReader(cases["scan"] / "pan.pdf").pages[0]
    writer = PdfWriter()
    for _ in range(MAX_SCANNED_PAGES + 1):
        writer.add_page(page)
    writer.write(tmp_path / "long.pdf")
    with pytest.raises(Exception, match="scanned pages"):
        load_files(tmp_path)


def test_scans_are_kept_only_when_a_command_asks_for_it(cases, monkeypatch):
    """The web page never sets CACHE, so an uploaded scan leaves nothing behind."""
    source = Path(scans.__file__).read_text(encoding="utf-8")
    assert "CACHE: Path | None = None" in source
    page = Path(scans.__file__).parent / "web" / "app.py"
    assert "CACHE" not in page.read_text(encoding="utf-8")


def test_quoted_words_are_marked_on_a_scan(cases):
    path = cases["scan_low"] / "turnover.pdf"
    row = next(x for x in read_scan(path, 1).splitlines() if "2025-26" in x)
    plain, marked = (
        Image.open(io.BytesIO(page_with_highlight(path, 1, quotes)))
        for quotes in ([], [row])
    )
    box = ImageChops.difference(plain, marked).getbbox()
    assert box is not None
    assert box[3] - box[1] < plain.height * 0.08  # one row, not the whole page


def test_the_same_seed_makes_the_same_scan(cases):
    data = (cases["one_file"] / "all_documents.pdf").read_bytes()
    assert scan_pdf(data, Random(1)) == scan_pdf(data, Random(1))


# --- What the checks do with a scan ---


def pan_reading(truth, value) -> FolderReading:
    folder = truth.bidders[0].folder.model_copy(deep=True)
    [card] = folder.of_type(DocType.PAN_CARD)
    card.pan.value = card.pan.quote = value
    return FolderReading(folder=folder, scanned_files=[card.source_file])


@pytest.mark.parametrize("scanned", [True, False])
def test_a_broken_id_on_a_scan_goes_to_the_officer_not_to_red(truth, portals, scanned):
    from datetime import date

    reading = pan_reading(truth, "WF1CA4292G")
    case = Case(
        reading.folder,
        truth.tender(truth.bidders[0].tender_id).rules,
        portals,
        date.fromisoformat(truth.as_of),
        scanned_files=reading.scanned_files if scanned else [],
    )
    [flag] = [
        c
        for c in run_checks(case)
        if c.check_id == "pan.format" and c.status == Status.FLAG
    ]
    assert flag.severity == (Severity.AMBER if scanned else Severity.RED)


def test_an_unclear_number_on_a_turnover_certificate_needs_a_person():
    pages = ["Turnover Certificate\n2025-26 1.43 Cr\nCorrection 2025-26 [unclear] Cr"]
    answer = FolderAnswer.model_validate(
        {"documents": [{"file": "t.pdf", "doc_type": "turnover_certificate"}]}
    )
    assert assemble("b", {"t.pdf": pages}, answer).unclear_files == ["t.pdf"]


def test_the_ocr_model_is_installed_with_the_package():
    """It must never be downloaded while someone uses the page."""
    import rapidocr

    models = list((Path(rapidocr.__file__).parent / "models").glob("*.onnx"))
    assert len(models) >= 3
