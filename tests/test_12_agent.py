import json
from datetime import date

import pytest

from bidlens.agent.explain import explain, plain_summary
from bidlens.agent.flow import Flow
from bidlens.agent.investigate import MAX_LOOKUPS
from bidlens.ai import AIError, AIReply, Usage
from bidlens.ai.fake import FakeProvider
from bidlens.ai.scripts import SCRIPTS
from bidlens.evaluation import World, evaluate
from bidlens.portals import MockPortals, PortalData
from bidlens.reading.extract import FolderReading
from bidlens.schemas import (
    BidderReport,
    CheckResult,
    DocType,
    Evidence,
    Severity,
    Status,
    Verdict,
)

CODE_PLANNER = FakeProvider({}, SCRIPTS)


class Planner:
    """Answers with a fixed step, or the next one from a list."""

    name = model = "test-planner"

    def __init__(self, *steps):
        self.steps, self.asked = list(steps), 0

    def ask(self, request):
        step = self.steps[min(self.asked, len(self.steps) - 1)]
        self.asked += 1
        if isinstance(step, Exception):
            raise step
        return AIReply(step, Usage(calls=1))


def lookup(argument, tool="registry"):
    return {"action": "lookup", "tool": tool, "argument": argument, "reason": "test"}


def bidder(truth, note):
    return next(b for b in truth.bidders if b.note == note)


def run(truth, portals, target, planner):
    flow = Flow(
        rules=truth.tender(target.tender_id).rules,
        portals=portals,
        as_of=date.fromisoformat(truth.as_of),
        reader=lambda _: FolderReading(folder=target.folder.model_copy(deep=True)),
        planner=planner,
    )
    return flow.run(target.bidder_id)


def test_investigation_fixes_every_name_change_and_nothing_else(world):
    loaded = World.load(world)
    off = evaluate(loaded, "all", "truth", agent=False)
    on = evaluate(loaded, "all", "truth", agent=True)
    assert off.scores.false_flags.hits == 3
    assert on.scores.misses == []
    changed = [
        b.case
        for b, x, y in zip(loaded.truth.bidders, off.reports, on.reports, strict=True)
        if x.verdict != y.verdict
    ]
    assert changed == ["F8", "F8", "F8"]
    assert set(on.investigations) == {
        b.bidder_id for b in loaded.truth.bidders if b.case in ("F6", "F8")
    }


def test_a_double_rename_needs_two_lookups(truth, portals):
    audit = run(truth, portals, bidder(truth, "f8_twice"), CODE_PLANNER)
    assert len(audit.investigation.lookups) == 2
    assert audit.report.verdict == Verdict.GREEN
    [note] = [c for c in audit.report.checks if c.message.startswith("Note:")]
    assert any(e.source == "portal:registry" for e in note.evidence)


def test_a_planner_that_never_stops_is_stopped(truth, portals):
    target = bidder(truth, "f6")
    planner = Planner(lookup(target.folder.bidder_name.upper()))
    audit = run(truth, portals, target, planner)
    assert planner.asked == len(audit.investigation.lookups) == MAX_LOOKUPS
    assert "already looked up" in audit.investigation.lookups[1].outcome
    assert audit.report.verdict == Verdict.RED


def test_a_planner_cannot_search_for_invented_values(truth, portals):
    planner = Planner(lookup("Some Other Company Limited"))
    audit = run(truth, portals, bidder(truth, "f8"), planner)
    assert all("not in the evidence" in x.outcome for x in audit.investigation.lookups)
    assert audit.report.verdict == Verdict.RED


R = {"reason": "test"}


@pytest.mark.parametrize("answer", [AIError("Gemini is down"), {"action": "approve"}])
def test_a_failed_investigation_leaves_the_flag(truth, portals, answer):
    audit = run(truth, portals, bidder(truth, "f8"), Planner(answer))
    assert audit.report.verdict == Verdict.RED
    assert "stopped" in audit.investigation.conclusion


def test_a_silent_registry_leaves_the_flag(world, truth):
    target = bidder(truth, "f8")
    data = PortalData.model_validate_json((world / "portals.json").read_text("utf-8"))
    [pan_card] = target.folder.of_type(DocType.PAN_CARD)
    names = {target.folder.bidder_name}
    names |= {r.name for r in data.registry.values() if r.renamed_to in names}
    data.timeouts += [f"registry:{form}" for n in names for form in (n, n.upper())]
    assert f"registry:{pan_card.name.value}" in data.timeouts
    audit = run(truth, MockPortals(data), target, CODE_PLANNER)
    assert audit.report.verdict == Verdict.RED


def test_a_name_change_does_not_excuse_a_different_pan(truth, portals):
    """Someone could reuse a renamed company's papers. The PAN has to agree too."""
    target = bidder(truth, "f8").model_copy(deep=True)
    [pan_card] = target.folder.of_type(DocType.PAN_CARD)
    pan_card.pan.value = "ZZZCZ1234Z"
    audit = run(truth, portals, target, CODE_PLANNER)
    assert (
        audit.investigation.conclusion == "The names are linked, but the PANs differ."
    )
    assert audit.report.verdict == Verdict.RED


def test_the_audit_record_survives_a_round_trip(truth, portals):
    audit = run(truth, portals, bidder(truth, "f8"), CODE_PLANNER)
    saved = json.loads(audit.model_dump_json())
    assert saved["report"]["verdict"] == "green"
    assert saved["investigation"]["lookups"][0]["tool"] == "registry"


# --- The written summary ---

REPORT = BidderReport(
    bidder_id="b",
    checks=[
        CheckResult(
            check_id="turnover.minimum",
            status=Status.FLAG,
            severity=Severity.RED,
            message="Average turnover is Rs. 1.32 crore, below Rs. 1.50 crore.",
            evidence=[Evidence(source="a.pdf", page=1, quote="x")],
        ),
        CheckResult(
            check_id="portal.gst",
            status=Status.UNABLE_TO_VERIFY,
            message="The GST portal did not answer.",
        ),
    ],
)


def sentences(*pairs):
    return {"sentences": [{"text": t, "check_ids": ids} for t, ids in pairs]}


SILENT = ("The GST portal gave no answer.", ["portal.gst"])


def test_a_good_ai_summary_is_used():
    good = ("Turnover averages Rs. 1.32 crore, too low.", ["turnover.minimum"])
    summary = explain(REPORT, Planner(sentences(good, SILENT)))
    assert summary.written_by == "test-planner"


@pytest.mark.parametrize(
    "bad",
    [
        ("Turnover averages Rs. 9.99 crore.", ["turnover.minimum"]),
        ("Turnover is low.", ["made.up"]),
        ("Turnover is low.", []),
        ("Turnover is low, so reject this bidder.", ["turnover.minimum"]),
        ("The portal is down.", ["portal.gst"]),
    ],
    ids=["new number", "unknown check", "no source", "decides", "omits a problem"],
)
def test_a_bad_ai_summary_is_replaced(bad):
    summary = explain(REPORT, Planner(sentences(bad, SILENT)))
    assert summary.text == plain_summary(REPORT).text
    assert summary.written_by == "code"


def test_a_clean_bidder_needs_no_ai_summary(truth, portals):
    planner = Planner(AIError("should not be called"))
    clean = bidder(truth, "clean")
    report = run(truth, portals, clean, None).report
    assert explain(report, planner).text == "Every check passed."
    assert planner.asked == 0


# --- Giving up too early ---


@pytest.mark.parametrize("start", ["main", "odd"])
def test_the_ai_cannot_stop_while_a_name_is_unexplained(truth, portals, start):
    """Blind test 2: the AI stopped after one lookup on a company renamed twice."""
    target = bidder(truth, "f8_twice")
    seen = run(truth, portals, target, CODE_PLANNER).investigation
    first = seen.main_name if start == "main" else seen.other_names[0]
    planner = Planner(lookup(first), {"action": "stop"} | R)
    audit = run(truth, portals, target, planner)
    assert "Code went on" in audit.investigation.lookups[1].reason
    assert audit.report.verdict == Verdict.GREEN


def test_going_on_does_not_clear_another_companys_papers(truth, portals):
    planner = Planner({"action": "stop"} | R)
    audit = run(truth, portals, bidder(truth, "f6"), planner)
    assert len(audit.investigation.lookups) == 1
    assert audit.report.verdict == Verdict.RED
