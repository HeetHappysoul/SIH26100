"""The answer key. Only the evaluation code may read it."""

from pathlib import Path

from pydantic import Field

from bidlens.schemas import BidderFolder, Strict, TenderRules, Verdict


class BidderTruth(Strict):
    bidder_id: str
    tender_id: str
    split: str
    case: str = Field(description='"clean" or a planted case such as "F3".')
    note: str
    is_fault: bool = Field(description="False for clean bidders, F7 and F8.")
    expected_verdict: Verdict
    expected_checks: list[str] = Field(
        default_factory=list, description="Checks that should raise the problem."
    )
    folder: BidderFolder = Field(description="Every field exactly as printed.")


class TenderTruth(Strict):
    tender_id: str
    split: str
    page_count: int
    rules: TenderRules
    gold_clauses: dict[str, list[str]]


class GroundTruth(Strict):
    seed: int
    as_of: str
    tenders: list[TenderTruth]
    bidders: list[BidderTruth]
    adversarial: BidderTruth

    @classmethod
    def load(cls, world: Path) -> "GroundTruth":
        path = world / "ground_truth.json"
        return cls.model_validate_json(path.read_text(encoding="utf-8"))

    def tender(self, tender_id: str) -> TenderTruth:
        return next(t for t in self.tenders if t.tender_id == tender_id)
