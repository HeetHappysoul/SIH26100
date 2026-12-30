"""A page that shows one value and stores another is never green."""

import io
from datetime import date

import pytest
from fpdf import FPDF
from pypdf import PdfReader, PdfWriter
from pypdf.generic import RectangleObject

from bidlens.checks import Case, run_checks
from bidlens.evaluation import read_folder
from bidlens.schemas import Severity
from bidlens.synth.hard import _paste, _places, build_hard_cases
from bidlens.tender.rules import load_tender
from bidlens.visible import _same, differences


@pytest.fixture(scope="module")
def hard(tmp_path_factory):
    cases, portals = build_hard_cases(tmp_path_factory.mktemp("v") / "hard")
    return {case.name: case for case in cases}, portals


@pytest.fixture(scope="module")
def certificate(hard):
    """An honest one that says 155 Lakh for 2025-26."""
    return (hard[0]["five_years"].folder / "turnover.pdf").read_bytes()


def look(tmp_path, pdf: bytes):
    path = tmp_path / "turnover.pdf"
    path.write_bytes(pdf)
    return [(d.stored, d.shown) for d in differences(path)]


def cover(pdf, old, new):
    return _paste(pdf, [(new, _places(pdf, [old])[0])])


def draw_on(pdf, draw) -> bytes:
    layer = FPDF(unit="pt", format="A4")
    layer.add_page()
    layer.set_font("Helvetica", size=11)
    draw(layer)
    return change(
        pdf,
        lambda page: page.merge_page(PdfReader(io.BytesIO(layer.output())).pages[0]),
    )


def change(pdf, edit) -> bytes:
    writer, out = PdfWriter(clone_from=io.BytesIO(pdf)), io.BytesIO()
    edit(writer.pages[0])
    writer.write(out)
    return out.getvalue()


# --- The two traps, through the whole check ---


def flags(truth, portals, folder):
    reading = read_folder(folder, "regex", None)
    case = Case(
        folder=reading.folder,
        rules=truth.tender("tender_1").rules,
        portals=portals,
        as_of=date(2026, 12, 1),
        differences=reading.differences,
    )
    return [c for c in run_checks(case) if c.check_id == "documents.visible"]


@pytest.mark.parametrize("name", ["covered_amounts", "small_scan"])
def test_a_covered_or_corrected_amount_goes_to_the_officer(truth, hard, name):
    [found] = flags(truth, hard[1], hard[0][name].folder)
    assert found.severity == Severity.AMBER
    assert "0.10 Cr" in found.message
    assert found.evidence[0].source == "turnover.pdf"


@pytest.mark.parametrize(
    ("old", "new", "flagged"),
    [
        ("Velentu Electricals", "Moxara Traders", True),  # BidLens uses the name
        ("REAL DOCUMENT", "REAL", False),  # as when a stamp covers part of a heading
    ],
)
def test_words_only_matter_where_they_are_used(
    tmp_path, truth, hard, certificate, old, new, flagged
):
    (tmp_path / "turnover.pdf").write_bytes(cover(certificate, old, new))
    assert len(differences(tmp_path / "turnover.pdf")) == 1
    assert bool(flags(truth, hard[1], tmp_path)) is flagged


# --- Other ways to show one thing and store another ---


@pytest.mark.parametrize(
    ("old", "new"),
    [("155 Lakh", "165 Lakh"), ("155 Lakh", "155 Crore"), ("2024-25", "2023-24")],
)
def test_one_covered_digit_or_unit_is_noticed(tmp_path, certificate, old, new):
    assert look(tmp_path, cover(certificate, old, new)) == [(old, new)]


@pytest.mark.parametrize("ink", [255, 250, 225])
def test_text_too_faint_for_a_person_is_noticed(tmp_path, certificate, ink):
    def draw(layer):
        layer.set_text_color(ink)
        layer.text(60, 500, "Turnover for FY 2025-26: 990 Lakh")

    found = look(tmp_path, draw_on(certificate, draw))
    assert found == [("Turnover for FY 2025-26: 990 Lakh", "")]


def test_an_amount_beyond_the_edge_of_the_page_is_noticed(tmp_path, certificate):
    _, top, _, _ = _places(certificate, ["155 Lakh"])[0]

    def crop(page):
        width, height = page.mediabox.right, page.mediabox.top
        page.cropbox = RectangleObject((0, float(height) - top - 2, width, height))

    stored = [stored for stored, _ in look(tmp_path, change(certificate, crop))]
    assert "155 Lakh" in stored


# --- Honest pages stay quiet ---


@pytest.mark.parametrize("turn", [0, 90, 270])
def test_an_honest_page_is_quiet_also_when_turned(tmp_path, certificate, turn):
    assert look(tmp_path, change(certificate, lambda page: page.rotate(turn))) == []


def test_a_letterhead_and_a_stamp_are_no_reason_to_worry(tmp_path, certificate):
    pictures = [
        ("Invented & Associates\nPune 411001. Phone 020 5550 1234", (40, 14, 300, 30)),
        ("FRN 012345W  M. No. 098765\nPune 14-08-2026", (380, 600, 180, 34)),
    ]
    assert look(tmp_path, _paste(certificate, pictures, 8)) == []


@pytest.mark.parametrize(
    ("stored", "seen", "same"),
    [
        ("Pune, 411026", "Pune, 41 1026", True),  # OCR added a space
        ("PAN FYYCI0833M", "PAN FYYCl0833M", True),  # a capital I looks like an l
        ("Name of the Entity", "Name of the Entlty", True),
        ("Rs. 1.50 Cr", "Rs. 15.0 Cr", False),
        ("The bidder is debarred", "The bidder is not debarred", False),
        ("-", "", True),
        ("Turnover", "", False),
    ],
)
def test_what_counts_as_the_same(stored, seen, same):
    assert _same(stored, seen) is same


def test_a_tender_with_a_covered_limit_has_to_be_read_by_the_officer(
    tmp_path, certificate
):
    path = tmp_path / "tender.pdf"
    path.write_bytes(cover(certificate, "155 Lakh", "165 Lakh"))
    _, problems = load_tender(path)
    assert any("Read the tender yourself" in p and "165 Lakh" in p for p in problems)
