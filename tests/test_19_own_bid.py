"""The bidder's view: a to-do list, a second check, and nothing left on the disk."""

import re
import tempfile
from collections import Counter
from datetime import date
from pathlib import Path

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

import bidlens.samples as samples_module
import bidlens.synth.hard as hard_module
import bidlens.synth.own as own_module
import bidlens.synth.world as world_module
from bidlens.ai import get_provider
from bidlens.ai.fake import FakeProvider
from bidlens.own_bid import check_own_bid, find_mentions, read_own_tender
from bidlens.pdf_text import quote_on_page, read_pages
from bidlens.samples import SampleData, load_own, run_own_sample, tender_file
from bidlens.schemas import Status
from bidlens.settings import Settings
from bidlens.synth.own import TRIES
from bidlens.todo import Kind, as_text, compare, steps_for, summary
from bidlens.uploads import MAX_PAPERS, BadUpload, save_papers

APP = Path(__file__).parent.parent / "src" / "bidlens" / "web" / "app.py"
AS_OF = date(2026, 12, 1)
PDF = b"%PDF-1.7 anything"


@pytest.fixture(scope="module")
def own(world, tmp_path_factory):
    home = tmp_path_factory.mktemp("own")
    SampleData.prepare(world, home / "hard", home / "own")
    return home / "own"


@pytest.fixture(scope="module")
def provider(world, own):
    return FakeProvider.from_file(
        world / "fake_answers.json", own / "fake_answers.json"
    )


@pytest.fixture(scope="module")
def tries(world, own, provider):
    return run_own_sample(provider, AS_OF, world, own)


@pytest.fixture(scope="module")
def every_company(world, truth, provider):
    """All 50 companies of the synthetic world, each checking its own papers."""
    lists = []
    for tender in truth.tenders:
        home = world / "tenders" / tender.tender_id
        read = read_own_tender(home / "tender.pdf", provider)
        for company in truth.bidders:
            if company.tender_id == tender.tender_id:
                papers = home / "bidders" / company.bidder_id
                bid = check_own_bid(read, papers, provider, AS_OF)
                lists.append((company, bid, steps_for(bid)))
    return lists


def titles(steps, *kinds):
    return [s.title for s in steps if s.kind in (kinds or tuple(Kind))]


# --- The list ---


def test_the_sample_shows_three_problems_and_then_none(tries):
    first, second = (steps_for(tries[name]) for name in TRIES)
    assert titles(first, Kind.FIX) == [
        "Add your PAN card",
        "Your turnover certificate shows a different PAN",
        "Your turnover certificate isn't complete",
    ]
    assert titles(second, Kind.FIX) == []
    progress = compare(first, second)
    assert progress.gone == titles(first, Kind.FIX) and progress.new == []


# What the papers alone can show, for each planted fault. The others need a real
# portal (F3, F4, F5, F10, F11, F13), so they must end up under "check yourself".
SEEN_IN_THE_PAPERS = {
    "f1": "The GSTIN on your GST certificate looks wrong",
    "f2": "shows a different PAN",
    "f6": "Your turnover certificate shows a different company name",
    "f6_legal_form": "Your turnover certificate shows a different company name",
    "f9": "Your turnover is below the minimum",
    "f9_trader": "Your turnover is below the minimum",
    "f12_turnover": "Add your turnover certificate",
    "f12_pan": "Add your PAN card",
}


def test_every_fault_visible_in_the_papers_is_on_the_list(every_company):
    met = set()
    for company, _, steps in every_company:
        if wanted := SEEN_IN_THE_PAPERS.get(company.note):
            met.add(company.note)
            assert any(wanted in t for t in titles(steps, Kind.FIX, Kind.LOOK)), (
                company.bidder_id,
                titles(steps),
            )
    assert met == set(SEEN_IN_THE_PAPERS)


def test_an_honest_company_is_never_told_to_fix_something(every_company):
    wrong = {
        company.bidder_id: titles(steps, Kind.FIX)
        for company, _, steps in every_company
        if company.case in ("clean", "F7") and titles(steps, Kind.FIX)
    }
    assert wrong == {}


def test_bidlens_never_pretends_to_have_asked_a_portal(every_company):
    for _, bid, steps in every_company:
        for check in bid.audit.report.checks:
            if check.check_id.startswith("portal.") or check.check_id == "debarment":
                assert check.status != Status.PASS
        shown = " ".join(
            [s.found for s in steps] + [e.source for s in steps for e in s.evidence]
        )
        assert "portal" not in shown.lower() and "registry" not in shown.lower()


def test_nothing_that_failed_a_check_is_left_off_the_list(every_company):
    for company, bid, steps in every_company:
        open_checks = [
            c
            for c in bid.audit.report.checks
            if c.status in (Status.FLAG, Status.UNABLE_TO_VERIFY)
        ]
        found = [s.found for s in steps if s.kind != Kind.SELF]
        for check in open_checks:
            if check.check_id.startswith("portal.") or check.check_id == "debarment":
                assert titles(steps, Kind.SELF)
            elif check.check_id == "turnover.minimum":
                assert any("turnover" in t.lower() for t in titles(steps))
            else:
                assert check.message in found, company.bidder_id


def test_the_list_speaks_to_the_bidder_and_promises_nothing(every_company):
    for _, bid, steps in every_company:
        assert len(set(titles(steps))) <= len(steps)
        words = as_text(bid, steps).lower()
        for word in ("officer", "you qualify", "eligible", "approved", "you will win"):
            assert word not in words, word
        assert "the buyer decides" in words and "forgery" in words


def test_the_summary_counts_what_is_on_the_list(every_company):
    seen = Counter()
    for _, _, steps in every_company:
        fix = len(titles(steps, Kind.FIX))
        line = summary(steps)
        assert line.startswith(f"{fix} thing") if fix else line.startswith("Nothing")
        seen[bool(fix)] += 1
    assert min(seen.values()) > 5


def test_other_papers_are_found_with_a_quote_from_their_page(world, truth):
    pages = ["Scope of work.", "Upload a cancelled cheque; the EMD is Rs. 5,000. End."]
    found = {m.paper: m for m in find_mentions(pages)}
    assert set(found) == {"Bank papers", "Bid security (EMD)"}
    assert found["Bid security (EMD)"].quote == "the EMD is Rs. 5,000."
    for gap in (" ", "\n", ""):  # text with no sentence, and hardly a space
        [mention] = find_mentions(["1" * 400 + f"-{gap}EMD{gap}-" + "2" * 400])
        assert "EMD" in mention.quote and len(mention.quote) < 310
    assert find_mentions(["Our item demand and permits are listed here."]) == []
    for tender in truth.tenders:
        text = read_pages(tender_file(tender.tender_id, world))
        for mention in find_mentions(text):
            assert quote_on_page(mention.quote, mention.page, text)


# --- Uploaded papers ---


@pytest.mark.parametrize(
    ("files", "message"),
    [
        ([], "at least one"),
        ([("a.pdf", PDF), ("A.PDF", PDF)], "Two files"),
        ([("a.exe", PDF)], "plain name"),
        ([("a:b.pdf", PDF)], "plain name"),
        ([(".pdf\x00.pdf", PDF)], "plain name"),
        ([(f"{n}.pdf", PDF) for n in range(MAX_PAPERS + 1)], "up to"),
        ([("a.pdf", b"not a pdf")], "a.pdf"),
    ],
)
def test_bad_papers_are_refused(tmp_path, files, message):
    with pytest.raises(BadUpload, match=message):
        save_papers(files, tmp_path / "papers")


def test_a_paper_cannot_be_written_outside_its_folder(world, tmp_path):
    data = tender_file("tender_1", world).read_bytes()
    given = [("../../a.pdf", data), ("C:\\Windows\\b.pdf", data)]
    save_papers(given, tmp_path / "x" / "papers")
    kept = sorted(p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*.pdf"))
    assert kept == ["x/papers/a.pdf", "x/papers/b.pdf"]


def test_answers_about_uploads_are_not_kept_on_the_disk(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    settings = Settings(ai="gemini", gemini_api_key="not-a-real-key")
    provider = get_provider(settings, tmp_path, remember=False)
    assert provider._cache_path("anything") is None
    provider._save(None, {"value": "copied from a paper"})
    assert list(tmp_path.rglob("*")) == []
    assert get_provider(settings, tmp_path)._cache_path("anything") is not None


# --- The saved sample ---


@pytest.mark.parametrize("name", TRIES)
def test_the_saved_sample_matches_todays_code(name, tries, world, own):
    """The AI may quote more or less of a line, so the quotes are checked apart."""
    saved = load_own(name)
    assert saved.ai_model.startswith("gemini-")
    now = [(s.kind, s.title, s.found) for s in steps_for(tries[name])]
    assert [(s.kind, s.title, s.found) for s in steps_for(saved)] == now
    assert saved.tender.mentions == tries[name].tender.mentions
    for check in saved.audit.report.checks:
        for item in check.evidence:
            if ":" in item.source:
                continue
            paper = own / name / item.source
            path = tender_file("tender_1", world) if item.source == "tender" else paper
            assert quote_on_page(item.quote, item.page, read_pages(path))


def test_an_edited_sample_is_refused(tmp_path, monkeypatch):
    text = (samples_module.SAVED / "own_first.json").read_text(encoding="utf-8")
    edited = text.replace('"verdict": "red"', '"verdict": "green"', 1)
    assert edited != text
    (tmp_path / "own_x.json").write_text(edited, encoding="utf-8")
    monkeypatch.setattr(samples_module, "SAVED", tmp_path)
    with pytest.raises(ValueError, match="was changed"):
        load_own("x")


# --- The page ---


@pytest.fixture
def page(world, own, tmp_path, monkeypatch):
    monkeypatch.setattr(world_module, "WORLD", world)
    monkeypatch.setattr(hard_module, "HARD", tmp_path / "hard")
    monkeypatch.setattr(own_module, "OWN", tmp_path / "own")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    st.cache_resource.clear()
    st.cache_data.clear()
    for name in ("BIDLENS_AI", "BIDLENS_UPLOADS", "GEMINI_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    return lambda: press(
        AppTest.from_file(str(APP), default_timeout=30).run(), "Check my own bid"
    )


def press(app, label):
    app = next(b for b in app.button if b.label == label).click().run()
    assert not app.exception
    assert not [e for e in app.error if "Something went wrong" in e.value]
    return app


def labels(app):
    return [b.label for b in app.button]


def html(app):
    return " ".join(str(item.value) for item in app.get("html") if item.value)


def test_from_the_sample_to_a_second_check(page):
    app = press(page(), "Check the sample bid")
    assert app.header[0].value == "3 things to fix, 1 to look at"
    assert "Saved result: read by gemini-" in html(app)
    press(app, "See it in the document")
    app = press(app, "Check the corrected papers")
    assert app.header[0].value == "Nothing to fix, 1 to look at"
    assert "Since your last check" in html(app)
    assert sum("Off the list" in m.value for m in app.markdown) == 3
    assert "Check the corrected papers" not in labels(app)
    app = press(app, "Start over")
    assert "Check the sample bid" in labels(app) and not app.header


def test_the_document_panel_follows_the_finding_you_choose(page):
    app = press(page(), "Check the sample bid")

    def marked():
        blocks, keys = [app.main], ""
        while blocks:
            block = blocks.pop()
            keys += str(block.proto)
            blocks += [b for b in block.children.values() if hasattr(b, "children")]
        return set(re.findall(r"finding_(\d+)_on", keys))

    buttons = [b for b in app.button if b.label == "See it in the document"]
    assert marked() == {buttons[0].key.removeprefix("own_page_")}
    app = buttons[1].click().run()
    assert not app.exception
    assert marked() == {buttons[1].key.removeprefix("own_page_")}


def add_papers(app, folder, tender=None):
    if tender:
        app.file_uploader[0].set_value(("tender.pdf", tender, "application/pdf"))
    files = [
        (p.name, p.read_bytes(), "application/pdf") for p in sorted(folder.iterdir())
    ]
    app.file_uploader[-1].set_value(files)
    return press(app, "Check my papers" if tender else "Check again")


def test_a_company_can_upload_fix_and_check_again(page, world, own, tmp_path):
    tender = tender_file("tender_1", world).read_bytes()
    app = add_papers(page(), own / "first", tender)
    assert app.header[0].value == "3 things to fix, 1 to look at"
    assert "See it in the document" not in labels(app)  # the files are gone
    assert len(app.file_uploader) == 1  # the tender isn't asked for again
    app = add_papers(app, own / "second")
    assert app.header[0].value == "Nothing to fix, 1 to look at"
    assert list(tmp_path.glob("bidlens-*")) == []


def test_a_bad_upload_gets_a_message_and_no_list(page, own, tmp_path):
    app = press(page(), "Check my papers")
    assert "Add the tender and your papers first" in app.error[0].value
    app = add_papers(page(), own / "first", b"%PDF-1.7 damaged")
    assert len(app.error) == 1 and "own_checks" not in app.session_state
    assert list(tmp_path.glob("bidlens-*")) == []


def test_the_public_demo_takes_no_papers_but_shows_the_sample(page, monkeypatch):
    monkeypatch.setenv("BIDLENS_DEMO", "on")
    app = page()
    assert not app.file_uploader and "takes no files" in html(app)
    app = press(press(app, "Check the sample bid"), "Check the corrected papers")
    assert not app.file_uploader


def test_a_file_name_cannot_become_markup(page):
    app = press(page(), "Check the sample bid")
    nasty = "<img src=x onerror=alert(1)>"
    bid = app.session_state.own_checks[0]
    bid.tender.reading.rules.item = nasty
    app = app.run()
    shown = html(app)
    assert "&lt;img src=x" in shown and "<img src=x" not in shown


def test_the_officers_view_is_still_the_first_thing_on_the_page(page):
    app = press(page(), "Review bidders")
    bar = ["Review bidders", "Check my own bid"]
    assert labels(app)[:3] == [*bar, "Try with sample tender"]
