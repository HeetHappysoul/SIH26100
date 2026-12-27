"""The web page shows saved AI results. These tests keep them honest."""

from io import BytesIO

import pytest
from PIL import Image, ImageChops

import bidlens.samples as samples_module
from bidlens.agent.flow import Flow
from bidlens.page_image import marked_page, page_with_highlight
from bidlens.pdf_text import quote_on_page, read_pages
from bidlens.reading.answers import FolderAnswer
from bidlens.reading.extract import assemble, finish, load_files
from bidlens.samples import (
    SAMPLES,
    SampleData,
    bidder_folder,
    load_saved,
    scan_words,
    tender_file,
)
from bidlens.scans import UNCLEAR, read_scan, scanned_pages
from bidlens.schemas import Verdict

SAVED = [s.key for s in SAMPLES if load_saved(s.key)]


@pytest.fixture(scope="module")
def data(world, tmp_path_factory):
    home = tmp_path_factory.mktemp("samples")
    hard = home / "hard"
    return SampleData.prepare(world, hard, home / "own"), world, hard


def test_only_the_quote_is_highlighted(world):
    pdf = world / "tenders" / "tender_1" / "tender.pdf"
    line = next(x for x in read_pages(pdf)[0].splitlines() if "Quantity" in x)
    plain, marked = (
        Image.open(BytesIO(page_with_highlight(pdf, 1, quotes)))
        for quotes in ([], [line])
    )
    left, top, right, bottom = ImageChops.difference(plain, marked).getbbox()
    assert right - left > 100 and bottom - top < 60
    missing = Image.open(BytesIO(page_with_highlight(pdf, 1, ["not on this page"])))
    assert ImageChops.difference(plain, missing).getbbox() is None


def careful_enough(again, saved) -> bool:
    """OCR reads the same scan slightly differently on Windows and Linux. That may
    only make a scan's result more careful: "needs a closer look", and never green."""
    return bool(
        saved.reading.scanned_files
        and (again.reading.unclear_files or again.reading.unreadable_files)
        and again.report.verdict == Verdict.AMBER
    )


@pytest.mark.parametrize("key", SAVED)
def test_saved_results_come_from_a_real_model_and_every_quote_is_on_its_page(key, data):
    _, world, hard = data
    run = load_saved(key)
    assert run.ai_model.startswith("gemini-")
    for audit in run.bidders:
        for check in audit.report.checks:
            for item in check.evidence:
                if ":" in item.source:
                    continue
                folder = bidder_folder(key, audit.bidder_id, world, hard)
                tender = item.source == "tender"
                path = tender_file(key, world) if tender else folder / item.source
                pages = read_pages(path)
                for number in scanned_pages(path):
                    pages[number - 1] = read_scan(path, number)
                seen = pages[item.page - 1]
                if item.page in scanned_pages(path) and (not seen or UNCLEAR in seen):
                    continue  # this computer reads the scan less well: careful_enough
                assert quote_on_page(item.quote, item.page, pages)


@pytest.mark.parametrize("key", SAVED)
def test_saved_results_are_what_todays_code_makes_of_the_saved_ai_answers(key, data):
    """Nobody can edit a saved verdict by hand, or change the code and forget it."""
    samples, world, hard = data
    run = load_saved(key)
    for audit in run.bidders:

        def reread(folder, audit=audit):
            files, unreadable = load_files(folder)
            answer = FolderAnswer.model_validate(audit.reading.raw_answer)
            reading = assemble(folder.name, files, answer)
            finish(reading, folder, files, unreadable)
            return reading

        if audit.investigation:
            continue  # its lookups were chosen by the AI
        flow = Flow(
            rules=run.tender.rules,
            rule_problems=run.tender.problems,
            portals=samples.hard_portals if key == "hard" else samples.portals,
            as_of=run.as_of,
            reader=reread,
        )
        again = flow.run(bidder_folder(key, audit.bidder_id, world, hard))
        if again.report != audit.report:
            assert careful_enough(again, audit)


@pytest.mark.skipif(not SAVED, reason="no saved run yet")
def test_an_edited_verdict_is_refused(tmp_path, monkeypatch):
    text = (samples_module.SAVED / f"{SAVED[0]}.json").read_text(encoding="utf-8")
    edited = text.replace('"verdict": "red"', '"verdict": "green"', 1)
    (tmp_path / "x.json").write_text(edited, encoding="utf-8")
    monkeypatch.setattr(samples_module, "SAVED", tmp_path)
    with pytest.raises(ValueError, match="was changed"):
        load_saved("x")


def test_no_saved_hard_case_is_wrongly_green(data):
    run = load_saved("hard")
    if run is None:
        pytest.skip("no saved run yet")
    for audit in run.bidders:
        expected = data[0].traps[audit.bidder_id].expected
        if audit.report.verdict == Verdict.GREEN:
            assert expected == Verdict.GREEN


def test_no_sample_scan_has_to_be_read_again_while_someone_waits(data):
    _, world, hard = data
    scans = [
        (path, page)
        for home in (world / "tenders", hard, hard.parent / "own")
        for path in home.rglob("*.pdf")
        for page in scanned_pages(path)
    ]
    assert scans and all(scan_words(path, page) for path, page in scans)


def test_the_saved_words_mark_the_same_place_as_reading_the_scan_again(data):
    path = data[2] / "scan_low" / "turnover.pdf"
    [audit] = [a for a in load_saved("hard").bidders if a.bidder_id == "scan_low"]
    quotes = [
        e.quote
        for check in audit.report.checks
        for e in check.evidence
        if e.source == "turnover.pdf"
    ]
    saved = marked_page(path, 1, quotes, scan_words(path, 1)).marks
    assert saved == pytest.approx(marked_page(path, 1, quotes).marks, abs=0.02)
