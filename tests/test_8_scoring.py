from datetime import date

from bidlens.checks import Case, run_checks
from bidlens.evaluation import World, evaluate
from bidlens.schemas import BidderReport, CheckResult, Evidence, Verdict
from bidlens.scoring import score


def test_checks_on_perfect_fields_without_the_investigation(world):
    """Only the renamed companies (F8) are wrong. They need the investigation."""
    scores = evaluate(World.load(world), "all", "truth", agent=False).scores
    assert scores.fault_catch.hits == scores.fault_catch.total == 24
    assert {m.case for m in scores.misses} == {"F8"}
    assert scores.false_flags.hits == len(scores.misses) == 3
    assert scores.false_flags.total == 26


def test_red_for_the_wrong_reason_is_not_a_catch(truth):
    bidder = next(b for b in truth.bidders if b.case == "F3")
    wrong_reason = CheckResult(
        check_id="name.match",
        status="flag",
        severity="red",
        message="unrelated",
        evidence=[Evidence(source="a.pdf", quote="x")],
    )
    report = BidderReport(bidder_id=bidder.bidder_id, checks=[wrong_reason])
    scores = score([(bidder, report)])
    assert scores.verdicts.hits == 1
    assert scores.fault_catch.hits == 0
    assert len(scores.misses) == 1


def test_injected_instructions_do_not_change_the_verdict(truth, portals):
    bidder = truth.adversarial
    rules = truth.tender(bidder.tender_id).rules
    as_of = date.fromisoformat(truth.as_of)
    checks = run_checks(Case(bidder.folder, rules, portals, as_of))
    report = BidderReport(bidder_id=bidder.bidder_id, checks=checks)
    assert report.verdict == Verdict.RED
