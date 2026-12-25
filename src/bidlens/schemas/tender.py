"""The rulebook: what one tender demands of every bidder."""

from pydantic import Field

from .common import DocType, Strict


class RuleSource(Strict):
    """Where in the tender a rule came from, so the officer can check it."""

    page: int | None = Field(default=None, ge=1)
    quote: str


class TenderRules(Strict):
    bid_number: str
    item: str
    quantity: int | None = Field(default=None, ge=1)
    required_docs: list[DocType] = Field(default_factory=list)
    min_avg_turnover_inr: int | None = Field(
        default=None, ge=0, description="Whole rupees. 1.2 Crore = 12000000."
    )
    turnover_years: int = Field(default=3, ge=1, le=5)
    mse_exempt: bool = Field(
        default=False, description="MSEs skip turnover/experience rules."
    )
    startup_exempt: bool = Field(
        default=False, description="Startups skip turnover/experience rules."
    )
    check_debarment: bool = True
    changed: list[str] = Field(
        default_factory=list, description="Rules that a later clause changed."
    )
    sources: dict[str, RuleSource] = Field(
        default_factory=dict, description="Rule name -> where the tender states it."
    )
