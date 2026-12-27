import io
import json
import sqlite3
import tempfile
import zipfile
from datetime import date
from pathlib import Path

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

import bidlens.synth.hard as hard_module
import bidlens.synth.world as world_module
from bidlens.ai import AIError
from bidlens.ai.fake import FakeProvider
from bidlens.decisions import Choice, DecisionLog, audit_file, evidence_hash
from bidlens.schemas import Verdict
from bidlens.service import run_tender
from bidlens.web import words

APP = Path(__file__).parent.parent / "src" / "bidlens" / "web" / "app.py"
REASON = "The registry record settles this."


@pytest.fixture(scope="module")
def tender_run(world, truth, portals):
    home = world / "tenders" / "tender_1"
    provider = FakeProvider.from_file(world / "fake_answers.json")
    folders = sorted((home / "bidders").iterdir())
    return run_tender(home / "tender.pdf", folders, provider, portals, _as_of(truth))


def _as_of(truth):
    return date.fromisoformat(truth.as_of)


# --- The decision log ---


def test_decisions_are_added_and_never_replaced(tmp_path, tender_run):
    log, audit = DecisionLog(tmp_path / "log.db"), tender_run.bidders[0]
    log.record("run", audit, Choice.CLARIFY, REASON)
    log.record("run", audit, Choice.FAILS, REASON, "HD")
    history = log.of_run("run")[audit.bidder_id]
    assert [d.choice for d in history] == [Choice.CLARIFY, Choice.FAILS]
    assert history[0].evidence_sha256 == evidence_hash(audit)
    assert log.of_run("someone else's run") == {}


@pytest.mark.parametrize("sql", ["DELETE FROM decisions", "UPDATE decisions SET id=9"])
def test_the_database_itself_refuses_changes(tmp_path, tender_run, sql):
    path = tmp_path / "log.db"
    log = DecisionLog(path)
    log.record("run", tender_run.bidders[0], Choice.MEETS, REASON)
    db = sqlite3.connect(path)
    with pytest.raises(sqlite3.IntegrityError, match="cannot be"):
        db.execute(sql)
    db.close()


@pytest.mark.parametrize(
    ("choice", "reason"), [(None, REASON), (Choice.MEETS, "  ok  "), (Choice.MEETS, "")]
)
def test_a_decision_needs_a_choice_and_a_reason(tmp_path, tender_run, choice, reason):
    log = DecisionLog(tmp_path / "log.db")
    with pytest.raises(ValueError):
        log.record("run", tender_run.bidders[0], choice, reason)
    assert log.of_run("run") == {}


def test_the_audit_file_holds_findings_evidence_and_decisions(tmp_path, tender_run):
    log, audit = DecisionLog(tmp_path / "log.db"), tender_run.bidders[0]
    log.record("run", audit, Choice.CLARIFY, REASON)
    saved = json.loads(audit_file(tender_run, "run", log.of_run("run")))
    assert saved["ai_model"] == "fixed-answers"
    assert len(saved["bidders"]) == 10
    first = saved["bidders"][0]
    assert first["officer_decisions"][0]["reason"] == REASON
    assert first["officer_decisions"][0]["evidence_sha256"] == first["evidence_sha256"]
    assert all(b["officer_decisions"] == [] for b in saved["bidders"][1:])
    flags = [
        c
        for b in saved["bidders"]
        for c in b["report"]["checks"]
        if c["status"] == "flag"
    ]
    assert flags and all(f["evidence"] for f in flags)


# --- One bidder failing ---


def test_one_failed_bidder_is_amber_and_the_rest_continue(world, truth, portals):
    class Flaky(FakeProvider):
        extracted = 0

        def ask(self, request):
            if request.task == "extract":
                self.extracted += 1
                if self.extracted == 1:
                    raise AIError("The AI is busy.")
            return super().ask(request)

    home = world / "tenders" / "tender_1"
    provider = Flaky.from_file(world / "fake_answers.json")
    folders = sorted((home / "bidders").iterdir())[:3]
    run = run_tender(home / "tender.pdf", folders, provider, portals, _as_of(truth))
    assert run.bidders[0].report.verdict == Verdict.AMBER
    assert words.headline(run.bidders[0]) == "The AI is busy."
    assert [a.reading.error for a in run.bidders[1:]] == ["", ""]


# --- Wording ---


def test_every_check_has_a_plain_name(tender_run):
    used = {c.check_id for a in tender_run.bidders for c in a.report.checks}
    assert used <= set(words.CHECKS)


def test_bidlens_never_words_a_verdict_as_a_decision():
    labels = " ".join(label for label, _, _ in words.VERDICTS.values()).lower()
    for word in ("approve", "reject", "qualif", "eligible", "pass"):
        assert word not in labels


# --- The page ---


@pytest.fixture
def page(world, tmp_path, monkeypatch):
    """The real page, on the test world, in an empty folder with no .env."""
    monkeypatch.setattr(world_module, "WORLD", world)
    monkeypatch.setattr(hard_module, "HARD", tmp_path / "hard")
    monkeypatch.chdir(tmp_path)
    st.cache_resource.clear()  # shared objects must not leak between tests
    st.cache_data.clear()
    for name in ("BIDLENS_AI", "BIDLENS_UPLOADS", "GEMINI_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    return lambda: AppTest.from_file(str(APP), default_timeout=30).run()


def press(app, label):
    button = next(b for b in app.button if b.label == label)
    app = button.click().run()
    assert not app.exception
    assert not [e for e in app.error if "Something went wrong" in e.value]
    return app


def html(app):
    return " ".join(str(item.value) for item in app.get("html") if item.value)


def test_from_first_click_to_recorded_decision(page):
    app = press(page(), "Try with sample tender")
    opens = [b.label for b in app.button if b.label.startswith("Open bidder")]
    assert len(opens) == len(set(opens)) == 12

    app = press(app, "Open bidder 1")
    assert app.radio[0].value is None  # BidLens never suggests a decision
    app = press(app, "Record decision")
    assert "Choose a decision" in app.error[0].value

    app.radio[0].set_value(Choice.FAILS)
    app.text_area[0].set_value(REASON)
    app = press(app, "Record decision")
    assert not app.error
    log = DecisionLog(Path("var/bidlens.db"))
    [[decision]] = log.of_run(app.session_state.run_id).values()
    assert (decision.choice, decision.reason) == (Choice.FAILS, REASON)


def test_two_visitors_do_not_see_each_others_decisions(page):
    first = press(page(), "Try with sample tender")
    second = press(page(), "Try with sample tender")
    assert first.session_state.run_id != second.session_state.run_id


def test_uploads_can_be_switched_off(page, monkeypatch):
    assert "Check your own files" in [s.value for s in page().subheader]
    monkeypatch.setenv("BIDLENS_UPLOADS", "off")
    app = page()
    assert "Check your own files" not in [s.value for s in app.subheader]
    assert not app.file_uploader


def upload(app, tender, bidders):
    app.file_uploader[0].set_value(("tender.pdf", tender, "application/pdf"))
    app.file_uploader[1].set_value(("bidders.zip", bidders, "application/zip"))
    return press(app, "Check these bidders")


def zipped(folder):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for path in folder.rglob("*.pdf"):
            archive.write(path, path.relative_to(folder))
    return buffer.getvalue()


@pytest.fixture
def temp_home(tmp_path, monkeypatch):
    """Where uploads are unpacked, so a test can see that nothing is left."""
    home = tmp_path / "temp"
    home.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(home))
    return home


def test_an_upload_gives_results_and_leaves_no_files(page, world, temp_home):
    home = world / "tenders" / "tender_1"
    tender = (home / "tender.pdf").read_bytes()
    app = upload(page(), tender, zipped(home / "bidders"))
    assert len(app.session_state.run.bidders) == 10
    assert list(temp_home.glob("bidlens-*")) == []


@pytest.mark.parametrize("broken", ["tender", "bidders", "unknown"])
def test_a_bad_upload_gets_a_message_and_leaves_no_files(
    page, world, temp_home, broken
):
    home = world / "tenders" / "tender_1"
    tender = (home / "tender.pdf").read_bytes()
    bidders = zipped(home / "bidders")
    if broken == "tender":
        tender = b"%PDF-1.7 this is damaged"
    elif broken == "bidders":
        bidders = b"not a zip"
    else:  # a real PDF that the fake AI has no answer for
        tender = next((home / "bidders").rglob("*.pdf")).read_bytes()
    app = upload(page(), tender, bidders)
    assert len(app.error) == 1 and "run" not in app.session_state
    print(app.error[0].value)
    assert list(temp_home.glob("bidlens-*")) == []


def test_the_sample_needs_no_live_ai_and_says_who_read_it(page, monkeypatch):
    monkeypatch.setenv("BIDLENS_AI", "gemini")  # and there is no key
    app = page()
    assert "were read by gemini-" in html(app) and "saved" in html(app)
    app = press(app, "Try with sample tender")
    assert "Saved result: read by gemini-" in html(app)


def test_the_forged_certificate_shows_both_figures_and_the_page(page):
    app = press(page(), "Try with sample tender")
    app.session_state.view = "bidder"
    app.session_state.bidder_id = "false_correction"
    app = app.run()
    assert "The trap" in app.info[0].value
    assert "two figures for" in html(app) and "99.00" in html(app)
    app = press(app, "See it in the document")


def test_uploads_have_no_document_view_because_the_files_are_gone(page):
    app = press(page(), "Try with sample tender")
    app.session_state.source = "upload"
    app = press(app, "Open bidder 1")
    assert "See it in the document" not in [b.label for b in app.button]


def test_text_from_documents_cannot_become_markup(page):
    app = press(page(), "Try with sample tender")
    nasty = "<img src=x onerror=alert(1)>"
    app.session_state.run.bidders[0].reading.folder.bidder_name = nasty
    app.session_state.view = "results"
    app = app.run()
    assert not app.exception
    shown = json.dumps([str(e.proto) for e in app.get("html")])
    assert "&lt;img src=x" in shown
    assert "<img src=x" not in shown
