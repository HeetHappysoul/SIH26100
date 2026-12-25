"""Compares BidLens' reports with the answer key."""

from pydantic import Field

from bidlens.schemas import BidderReport, Status, Strict, Verdict
from bidlens.synth.truth import BidderTruth


class Rate(Strict):
    """Always shown as a count, because the test set is small."""

    hits: int = 0
    total: int = 0

    def add(self, hit: bool) -> None:
        self.hits += hit
        self.total += 1

    def __str__(self) -> str:
        if not self.total:
            return "no cases"
        percent = 100 * self.hits / self.total
        if percent > 99 and self.hits < self.total:
            return f"{self.hits}/{self.total} (over 99%)"  # never rounded up to 100
        return f"{self.hits}/{self.total} ({percent:.0f}%)"


class Miss(Strict):
    bidder_id: str
    case: str
    note: str
    expected: Verdict
    got: Verdict
    problems: list[str]


class Scores(Strict):
    fault_catch: Rate = Field(default_factory=Rate)
    catch_by_case: dict[str, Rate] = Field(default_factory=dict)
    false_flags: Rate = Field(default_factory=Rate, description="Lower is better.")
    verdicts: Rate = Field(default_factory=Rate)
    misses: list[Miss] = Field(default_factory=list)


def caught(truth: BidderTruth, report: BidderReport) -> bool:
    """The right check has to raise it. Red for the wrong reason doesn't count."""
    raised = {
        c.check_id
        for c in report.checks
        if c.status in (Status.FLAG, Status.UNABLE_TO_VERIFY)
    }
    return bool(raised & set(truth.expected_checks))


def score(pairs: list[tuple[BidderTruth, BidderReport]]) -> Scores:
    scores = Scores()
    for truth, report in pairs:
        if truth.is_fault:
            hit = caught(truth, report)
            scores.fault_catch.add(hit)
            scores.catch_by_case.setdefault(truth.case, Rate()).add(hit)
        else:
            scores.false_flags.add(report.verdict != Verdict.GREEN)
        right = report.verdict == truth.expected_verdict
        scores.verdicts.add(right)
        if not right or (truth.is_fault and not hit):
            scores.misses.append(
                Miss(
                    bidder_id=truth.bidder_id,
                    case=truth.case,
                    note=truth.note,
                    expected=truth.expected_verdict,
                    got=report.verdict,
                    problems=[
                        f"{c.check_id}: {c.message}"
                        for c in report.checks
                        if c.status in (Status.FLAG, Status.UNABLE_TO_VERIFY)
                    ],
                )
            )
    return scores


def show(scores: Scores) -> str:
    lines = [
        f"  Faults caught      {scores.fault_catch}",
        f"  False flags        {scores.false_flags}   (lower is better)",
        f"  Correct verdicts   {scores.verdicts}",
        "  Caught by case     "
        + ", ".join(
            f"{case} {rate.hits}/{rate.total}"
            for case, rate in sorted(
                scores.catch_by_case.items(), key=lambda item: int(item[0][1:])
            )
        ),
    ]
    for miss in scores.misses:
        lines.append(
            f"  WRONG {miss.bidder_id} ({miss.case}, {miss.note}): expected "
            f"{miss.expected}, got {miss.got}"
        )
        lines += [f"        {p}" for p in miss.problems]
    return "\n".join(lines)
