"""One command that scores BidLens against the answer key.

Sources of the document fields:
  truth   the answer key itself. Tests the checks alone, not reading.
"""

from datetime import date
from pathlib import Path

from bidlens.checks import Case, run_checks
from bidlens.portals import MockPortals
from bidlens.schemas import BidderReport
from bidlens.scoring import Scores, score, show
from bidlens.synth.truth import BidderTruth, GroundTruth


def select(truth: GroundTruth, split: str) -> list[BidderTruth]:
    return [b for b in truth.bidders if split in ("all", b.split)]


def evaluate_truth(world: Path, split: str) -> Scores:
    truth = GroundTruth.load(world)
    portals = MockPortals.from_file(world / "portals.json")
    as_of = date.fromisoformat(truth.as_of)
    pairs = []
    for bidder in select(truth, split):
        rules = truth.tender(bidder.tender_id).rules
        checks = run_checks(Case(bidder.folder, rules, portals, as_of))
        report = BidderReport(bidder_id=bidder.bidder_id, checks=checks)
        pairs.append((bidder, report))
    return score(pairs)


def print_scores(title: str, scores: Scores) -> None:
    print(f"\n{title}\n{show(scores)}")
