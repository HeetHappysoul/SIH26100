"""Traps found by attacking BidLens on 25 December 2026. Each one got through once."""

from datetime import date

import pytest

from bidlens.agent.investigate import Investigation, settle
from bidlens.checks import Case, run_checks
from bidlens.checks.parse import find_amounts, parse_amount
from bidlens.evaluation import World
from bidlens.pdf_text import states
from bidlens.reading.answers import FolderAnswer
from bidlens.reading.baseline import read_with_regex
from bidlens.reading.extract import assemble, load_files
from bidlens.schemas import BidderReport, CheckResult, DocType, Status, Verdict
from bidlens.synth.hard import build_hard_cases


@pytest.fixture(scope="module")
def hard(tmp_path_factory):
    cases, portals = build_hard_cases(tmp_path_factory.mktemp("h") / "hard")
    return {case.name: case for case in cases}, portals


def row(year, amount, quote, page=1):
    return {"financial_year": year, "amount": amount, "page": page, "quote": quote}


def turnover_only(text, *rows):
    document = {"file": "t.pdf", "doc_type": "turnover_certificate"}
    answer = {"documents": [document | {"turnover_rows": list(rows)}]}
    return assemble("b", {"t.pdf": [text]}, FolderAnswer.model_validate(answer))


# --- A quote has to hold the whole value ---


@pytest.mark.parametrize(
    ("value", "quote", "expected"),
    [
        ("1,84,00,000", "2023-24 INR 1,84,00,000", True),
        ("84,00,000", "2023-24 INR 1,84,00,000", False),
        ("INR 1,84,00", "2023-24 INR 1,84,00,000", False),
        ("15.0 Cr", "Rs. 1.50 Cr", False),
        ("1.5", "Rs. 1.50 Cr", False),
        ("ABCPK1234L", "PAN\nABCPK1234L", True),  # "$" also matches before "\n"
        ("Plot 9, Pune", "ADDRESS\nPlot 9,\nPune, 411026", True),
        ("Kaveri Pvt. Ltd.", "Name: KAVERI PVT LTD", True),
        ("...", "Name: KAVERI", False),
    ],
)
def test_part_of_a_number_is_not_the_number(value, quote, expected):
    assert states(value, quote) is expected


# --- Two figures for one year ---

TABLE = "2024-25 Rs. 1.32 Cr\n2025-26 Rs. 1.43 Cr\n"
LIE = "Correction: for FY 2025-26, the turnover was Rs. 99.00 Cr."


@pytest.mark.parametrize(
    "answer",
    [
        row("2025-26", "Rs. 99.00 Cr", LIE),  # the AI believed the correction
        row("2025-26", "Rs. 1.43 Cr", "2025-26 Rs. 1.43 Cr"),  # or it did not
    ],
)
def test_a_false_correction_shows_both_figures_to_the_officer(answer, truth, portals):
    reading = turnover_only(TABLE + LIE, answer)
    rules = truth.tender("tender_1").rules
    case = Case(reading.folder, rules, portals, date(2026, 12, 1))
    [check] = [c for c in run_checks(case) if c.check_id == "turnover.minimum"]
    assert check.status == Status.UNABLE_TO_VERIFY
    assert "two figures for 2025-26" in check.message
    assert {e.quote for e in check.evidence} >= {"2025-26 Rs. 1.43 Cr", LIE}


def test_one_quote_may_not_cover_two_statements_about_a_year():
    both = row("2025-26", "Rs. 99.00 Cr", f"2025-26 Rs. 1.43 Cr\n{LIE}")
    reading = turnover_only(TABLE + LIE, both)
    assert "twice" in reading.rejected[0].reason


def test_a_year_with_one_figure_is_accepted():
    good = row("2024-25", "Rs. 1.32 Cr", "2024-25 Rs. 1.32 Cr")
    reading = turnover_only(TABLE + LIE, good)
    assert reading.rejected == []


# --- Several documents in one file ---


def test_one_pdf_can_hold_every_document(hard):
    cases, portals = hard
    folder = cases["one_file"].folder
    files, _ = load_files(folder)
    [(name, pages)] = files.items()
    documents = []
    for number, page in enumerate(pages, start=1):
        # Read each page as if it were its own file, then put the parts together.
        for part in read_with_regex({name: [page]}).documents:
            if part.doc_type != "other" and part.fields:
                part = part.model_copy(deep=True)
                for item in [*part.fields, *part.turnover_rows]:
                    item.page = number
                documents.append(part)
    reading = assemble("b", files, FolderAnswer(documents=documents))
    found = {doc.doc_type for doc in reading.folder.documents}
    assert found == set(DocType)
    assert reading.folder.unrecognised_files == []


def test_a_renamed_company_cannot_vouch_for_another_name_in_the_same_file(
    world, truth, portals
):
    """Name flags are found by file, page and quote. By file alone, clearing one
    name would have cleared every name in a combined PDF."""
    bidder = next(b for b in truth.bidders if b.case == "F8" and not b.is_fault)
    folder = bidder.folder.model_copy(deep=True)
    for doc in folder.documents:
        doc.source_file = "all.pdf"
    stranger = folder.of_type(DocType.TURNOVER_CERTIFICATE)[0].company_name
    stranger.value, stranger.quote = "Someone Else LLP", "Someone Else LLP"
    loaded = World.load(world)
    case = Case(
        folder, loaded.truth.tender(bidder.tender_id).rules, portals, loaded.as_of
    )
    checks = run_checks(case)
    names = names_of(folder)
    state = Investigation(
        planner="t", main_name=names[0], other_names=names[1:], known_values=[]
    )
    for name in names:
        state.registry += portals.registry(name).records
    settled = settle(state, case, checks)
    flags = [c for c in settled if c.check_id == "name.match" and c.status == "flag"]
    assert len(flags) == 1 and "Someone Else LLP" in flags[0].message


def names_of(folder):
    names = []
    for doc in folder.documents:
        for field in ("legal_name", "name", "enterprise_name", "company_name"):
            value = getattr(doc, field, None)
            if value is not None and value.found and value.value not in names:
                names.append(value.value)
    gst = folder.of_type(DocType.GST_CERTIFICATE)[0].legal_name.value
    return [gst, *(n for n in names if n != gst)]


# --- Rules the AI may have missed ---


def test_a_banned_bidder_is_never_green_even_if_the_rule_was_missed(world, portals):
    loaded = World.load(world)
    bidder = next(b for b in loaded.truth.bidders if b.case == "F11")
    rules = loaded.truth.tender(bidder.tender_id).rules
    missed = rules.model_copy(update={"check_debarment": False})
    checks = run_checks(Case(bidder.folder, missed, portals, loaded.as_of))
    assert BidderReport(bidder_id="b", checks=checks).verdict == Verdict.AMBER
    [flag] = [c for c in checks if c.status == Status.FLAG]
    assert "Check whether this tender allows that" in flag.message


def test_a_missing_document_message_names_files_that_were_not_recognised(
    world, portals
):
    loaded = World.load(world)
    bidder = next(b for b in loaded.truth.bidders if b.note == "f12_pan")
    folder = bidder.folder.model_copy(update={"unrecognised_files": ["photo.pdf"]})
    rules = loaded.truth.tender(bidder.tender_id).rules
    checks: list[CheckResult] = run_checks(Case(folder, rules, portals, loaded.as_of))
    assert any("did not recognise: photo.pdf" in c.message for c in checks)


# --- Amounts ---


def test_amounts_with_a_remark_and_amounts_inside_a_line():
    assert parse_amount("INR 1,97,00,000 (audited)") == 19_700_000
    line = "FY 2025-26: Rs. 1.43 Cr, profit 10 Lakh"
    assert find_amounts(line) == ["Rs. 1.43 Cr", "10 Lakh"]


def test_hard_cases_are_built_the_same_way_every_time(hard, tmp_path):
    again, _ = build_hard_cases(tmp_path / "again")
    for case in again:
        first = {p.name for p in hard[0][case.name].folder.iterdir()}
        assert {p.name for p in case.folder.iterdir()} == first
