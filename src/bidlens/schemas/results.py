"""What the checks produce, and what the officer finally sees."""

from enum import StrEnum
from typing import Annotated

from pydantic import Field, StringConstraints, computed_field, model_validator

from .common import Strict


class Status(StrEnum):
    PASS = "pass"
    FLAG = "flag"
    UNABLE_TO_VERIFY = "unable_to_verify"
    NOT_APPLICABLE = "not_applicable"


class Severity(StrEnum):
    RED = "red"
    AMBER = "amber"


class Verdict(StrEnum):
    GREEN = "green"
    AMBER = "amber"
    RED = "red"


NonBlank = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class Evidence(Strict):
    source: NonBlank = Field(description='A file name, or a portal like "portal:gst".')
    page: int | None = Field(default=None, ge=1)
    quote: NonBlank


class CheckResult(Strict):
    check_id: str = Field(description='Dotted id, e.g. "gst.checksum".')
    status: Status
    severity: Severity | None = None
    message: str
    evidence: list[Evidence] = Field(default_factory=list)
    rule_ref: str | None = Field(
        default=None, description="Which tender rule demanded this."
    )

    @model_validator(mode="after")
    def _consistent(self):
        if self.status == Status.FLAG and self.severity is None:
            raise ValueError("a FLAG must have a severity")
        if self.status != Status.FLAG and self.severity is not None:
            raise ValueError("only a FLAG can have a severity")
        if self.status in (Status.PASS, Status.FLAG) and not self.evidence:
            raise ValueError(f"a {self.status.value} result must carry evidence")
        return self


class BidderReport(Strict):
    bidder_id: str
    checks: list[CheckResult] = Field(default_factory=list)

    @computed_field
    @property
    def verdict(self) -> Verdict:
        """Computed by code from the checks. Nobody sets it, not even the LLM."""
        if all(c.status == Status.NOT_APPLICABLE for c in self.checks):
            return Verdict.AMBER  # nothing checked is not "safe"
        if any(
            c.status == Status.FLAG and c.severity == Severity.RED for c in self.checks
        ):
            return Verdict.RED
        if any(
            c.status == Status.UNABLE_TO_VERIFY
            or (c.status == Status.FLAG and c.severity == Severity.AMBER)
            for c in self.checks
        ):
            return Verdict.AMBER
        return Verdict.GREEN
