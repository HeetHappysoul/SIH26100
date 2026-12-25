"""Data contracts shared by every part of BidLens."""

from .common import DocType, Extracted, ExtractedId, Strict
from .documents import (
    BidderDocument,
    BidderFolder,
    GSTCertificate,
    PANCard,
    TurnoverCertificate,
    UdyamCertificate,
    YearAmount,
)
from .results import BidderReport, CheckResult, Evidence, Severity, Status, Verdict
from .tender import RuleSource, TenderRules

__all__ = [
    "BidderDocument",
    "BidderFolder",
    "BidderReport",
    "CheckResult",
    "DocType",
    "Evidence",
    "Extracted",
    "ExtractedId",
    "GSTCertificate",
    "PANCard",
    "RuleSource",
    "Severity",
    "Status",
    "Strict",
    "TenderRules",
    "TurnoverCertificate",
    "UdyamCertificate",
    "Verdict",
    "YearAmount",
]
