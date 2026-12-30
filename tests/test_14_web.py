import io
import json
import sqlite3
import tempfile
import zipfile
from contextlib import closing
from datetime import date
from pathlib import Path

import pytest
import streamlit as st
from screen import given, open_bidder, send
from streamlit.testing.v1 import AppTest

import bidlens.synth.hard as hard_module
import bidlens.synth.world as world_module
from bidlens.ai import AIError
from bidlens.ai.fake import FakeProvider
from bidlens.decisions import Choice, DecisionLog, audit_file, evidence_hash
from bidlens.schemas import Verdict
from bidlens.service import run_tender
from bidlens.web import review, words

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


@pytest.fixture
def full_log(tmp_path, tender_run):
    log = DecisionLog(tmp_path / "log.db")
    for reason in ("The first reason.", "The second reason.", "The third reason."):
        log.record("run", tender_run.bidders[0], Choice.CLARIFY, reason)
    return log


def tamper(tmp_path, *commands):
    """What somebody with the file can do: switch the trigger off, then on again."""
    with closing(sqlite3.connect(tmp_path / "log.db")) as db, db:
        triggers = db.execute(
            "SELECT name, sql FROM sqlite_master WHERE type='trigger'"
        )
        for name, sql in triggers.fetchall():
            db.execute(f"DROP TRIGGER {name}")
            commands += (sql,)
        for command in commands:
            db.execute(command)


def test_an_untouched_log_has_no_problems(full_log):
    assert full_log.problems() == full_log.problems(full_log.latest_hash()) == []


@pytest.mark.parametrize(
    ("command", "row"),
    [
        ("UPDATE decisions SET choice='Meets the requirements' WHERE id=2", 2),
        ("UPDATE decisions SET created='2020-01-01' WHERE id=3", 3),
        ("DELETE FROM decisions WHERE id=1", 2),
        ("DELETE FROM decisions WHERE id=2", 3),
    ],
)
def test_a_changed_or_removed_row_is_found(tmp_path, full_log, command, row):
    tamper(tmp_path, command)
    assert full_log.problems() == [
        f"Row {row} was changed, or a row before it was removed."
    ]


def test_the_exported_hash_shows_a_missing_last_row(tmp_path, full_log):
    exported = full_log.latest_hash()
    tamper(tmp_path, "DELETE FROM decisions WHERE id=3")
    assert full_log.problems() == []  # the file alone can't tell
    assert "isn't in this log" in full_log.problems(exported)[0]


def test_the_exported_hash_shows_a_rebuilt_log(tmp_path, tender_run, full_log):
    saved = json.loads(audit_file(tender_run, "run", full_log))["decision_log"]
    assert saved == {"latest_hash": full_log.latest_hash(), "problems": []}
    tamper(
        tmp_path,
        "UPDATE decisions SET reason='A nicer reason.' WHERE id=1",
        "ALTER TABLE decisions DROP COLUMN row_hash",
    )
    rebuilt = DecisionLog(tmp_path / "log.db")  # hashes every row again
    assert rebuilt.problems() == []
    assert "isn't in this log" in rebuilt.problems(saved["latest_hash"])[0]


def test_an_older_log_keeps_its_rows_and_gets_hashes(tmp_path, tender_run, full_log):
    before = full_log.of_run("run")
    tamper(tmp_path, "ALTER TABLE decisions DROP COLUMN row_hash")
    log = DecisionLog(tmp_path / "log.db")
    assert log.of_run("run") == before
    log.record("run", tender_run.bidders[0], Choice.MEETS, REASON)
    assert log.problems() == []
    with (
        closing(sqlite3.connect(tmp_path / "log.db")) as db,
        pytest.raises(sqlite3.IntegrityError),
    ):
        db.execute("UPDATE decisions SET id=9")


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
    saved = json.loads(audit_file(tender_run, "run", log))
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
    shown = given(app)
    assert len(shown["bidders"]) == 12 and shown["chosen"] is None
    assert shown["page"] is None  # no document is drawn until a bidder is open

    first = shown["bidders"][0]["id"]
    app = open_bidder(app, first)
    shown = given(app)
    assert shown["chosen"]["bidder"] == shown["page"]["bidder"] == first
    assert shown["page"]["src"].startswith("data:image/png;base64,")
    assert shown["bidders"][0]["decisions"] == []  # BidLens never suggests one

    app = send(app, "record", bidder=first, choice="", reason=REASON)
    assert "Choose a decision" in given(app)["saved"]["error"]
    app = send(app, "record", bidder=first, choice=Choice.FAILS, reason="no")
    assert "at least 10 characters" in given(app)["saved"]["error"]
    log = DecisionLog(Path("var/bidlens.db"))
    assert log.of_run(app.session_state.run_id) == {}

    app = send(app, "record", bidder=first, choice=Choice.FAILS, reason=REASON)
    assert given(app)["saved"]["error"] == ""
    assert given(app)["bidders"][0]["decisions"][0]["reason"] == REASON
    [[decision]] = log.of_run(app.session_state.run_id).values()
    assert (decision.choice, decision.reason) == (Choice.FAILS, REASON)

    app = send(app, "grid")
    assert given(app)["chosen"] is None and app.get("download_button")
    app = send(app, "home")
    assert "Try with sample tender" in [b.label for b in app.button]


def test_the_screen_keeps_its_place_so_typed_words_are_not_lost(page):
    """If its place on the page moves, the browser builds it again from nothing."""
    app = press(page(), "Try with sample tender")
    app = open_bidder(app, "false_correction")

    def place():
        return [i for i, x in app.main.children.items() if "review_screen" in keys(x)]

    def keys(block):
        inside = getattr(block, "children", {}).values()
        return f"{getattr(block, 'key', '')} " + " ".join(keys(x) for x in inside)

    before = place()
    app = send(app, "record", bidder="false_correction", choice="", reason="")
    assert before and place() == before


@pytest.mark.parametrize(
    "wrong",
    [
        {"bidder": "nobody", "finding": 0, "place": 0},
        {"bidder": "false_correction", "finding": 999, "place": 0},
        {"bidder": "false_correction", "finding": -1, "place": 0},
        {"bidder": "false_correction", "finding": 0, "place": 50},
        {"bidder": "false_correction", "finding": "0", "place": True},
        {"bidder": ["false_correction"], "finding": 0, "place": 0},
        {},
    ],
)
def test_a_place_that_does_not_exist_is_ignored(page, wrong):
    app = send(press(page(), "Try with sample tender"), "open", **wrong)
    assert given(app)["chosen"] is None
    app = send(app, "record", **wrong, choice=Choice.MEETS, reason=REASON)
    ignored = "false_correction" != wrong.get("bidder")
    assert bool(given(app)["saved"]["error"]) == ignored


def test_an_unknown_choice_is_not_recorded(page):
    app = open_bidder(press(page(), "Try with sample tender"), "false_correction")
    bidder = "false_correction"
    app = send(app, "record", bidder=bidder, choice="Approved", reason=REASON)
    assert "Choose a decision" in given(app)["saved"]["error"]


def test_the_grid_shows_the_worst_result_of_every_check(page):
    shown = given(press(page(), "Try with sample tender"))
    columns = {key for key, _ in shown["columns"]}
    for bidder in shown["bidders"]:
        assert set(bidder["cells"]) <= columns
        kinds = set(bidder["cells"].values())
        worst = {"red": "problem", "amber": "look"}.get(bidder["verdict"])
        assert (worst in kinds) if worst else kinds <= {"passed", "skipped", "look"}
        for finding in bidder["findings"]:
            cell = bidder["cells"][finding["id"]]
            assert review.WORST.index(cell) <= review.WORST.index(finding["kind"])


def test_every_page_that_proves_a_problem_can_be_opened(page):
    app = press(page(), "Try with sample tender")
    opened = 0
    for bidder in given(app)["bidders"]:
        for number, finding in enumerate(bidder["findings"]):
            if finding["kind"] != "problem":
                continue
            for place in range(len(finding["pages"])):
                app = open_bidder(app, bidder["id"], number, place)
                assert given(app)["page"]["marks"], (bidder["id"], finding["name"])
                opened += 1
    assert opened > 5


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
    assert "Saved result: read by gemini-" in given(app)["tender"]["about"]


def test_the_forged_certificate_shows_both_figures_and_the_page(page):
    app = open_bidder(press(page(), "Try with sample tender"), "false_correction")
    shown = given(app)
    bidder = next(b for b in shown["bidders"] if b["id"] == "false_correction")
    assert bidder["trap"]
    finding = bidder["findings"][shown["chosen"]["finding"]]
    assert "two figures for" in finding["message"] and "99.00" in finding["message"]
    assert finding["pages"][0] == "turnover, page 1" and shown["page"]["marks"]


def test_uploads_have_no_document_view_because_the_files_are_gone(page):
    app = press(page(), "Try with sample tender")
    app.session_state.source = "upload"
    app = open_bidder(app.run(), "false_correction")
    shown = given(app)
    assert shown["uploaded"] and shown["page"] is None
    assert not any(f["pages"] for b in shown["bidders"] for f in b["findings"])


def test_text_from_documents_cannot_become_markup(page):
    """Names and quotes reach the screen as data, never as part of its code, and
    review.js can only add them to the page as text."""
    app = press(page(), "Try with sample tender")
    nasty = "<img src=x onerror=alert(1)>"
    app.session_state.run.bidders[0].reading.folder.bidder_name = nasty
    app = app.run()
    assert nasty in [b["name"] for b in given(app)["bidders"]]
    [drawn] = app.get("bidi_component")
    assert nasty not in drawn.proto.js_content + drawn.proto.html_content
    assert nasty not in html(app)
    script = (APP.parent / "review.js").read_text(encoding="utf-8")
    for risky in ("innerHTML", "outerHTML", "insertAdjacentHTML", "write(", "eval("):
        assert risky not in script
