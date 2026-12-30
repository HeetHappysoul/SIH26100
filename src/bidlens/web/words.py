"""The wording an officer sees. Kept apart from the page so it can be tested."""

from bidlens.agent.flow import AuditRecord
from bidlens.schemas import CheckResult, Severity, Status, Verdict

# Verdict -> (words, icon, colour). Colour is never the only signal.
VERDICTS = {
    Verdict.RED: ("Problem found", ":material/error:", "red"),
    Verdict.AMBER: ("Needs a closer look", ":material/warning:", "orange"),
    Verdict.GREEN: ("No problems found", ":material/check_circle:", "green"),
}
ORDER = [Verdict.RED, Verdict.AMBER, Verdict.GREEN]

CHECKS = {
    "tender.rules": "Reading the tender",
    "documents.required": "Required documents",
    "documents.scan": "Unclear scan",
    "documents.visible": "Visible text",
    "gstin.format": "GSTIN format",
    "pan.format": "PAN format",
    "udyam.format": "Udyam number format",
    "pan.gstin_match": "PAN across documents",
    "name.match": "Company name across documents",
    "address.match": "Address across documents",
    "portal.gst": "GST registration status",
    "portal.udyam": "Udyam registration",
    "portal.udyam_class": "Enterprise size",
    "turnover.minimum": "Average turnover",
    "debarment": "Debarment list",
}
DOCUMENTS = {
    "gst_certificate": "GST certificate",
    "pan_card": "PAN card",
    "udyam_certificate": "Udyam certificate",
    "turnover_certificate": "Turnover certificate",
}
_PORTALS = {
    "gst": "Mock GST portal",
    "udyam": "Mock Udyam portal",
    "registry": "Mock company registry",
    "debarment": "Mock debarment list",
}


def source_name(source: str) -> str:
    kind, _, rest = source.partition(":")
    if kind == "portal":
        return _PORTALS.get(rest, "Mock portal")
    if kind == "folder":
        return "Bidder's folder"
    return "Tender" if source == "tender" else source


def split_checks(checks: list[CheckResult]) -> dict[str, list[CheckResult]]:
    """Problems first, then gaps, notes and passes."""
    groups: dict[str, list[CheckResult]] = {
        name: [] for name in ("problems", "unclear", "notes", "passed", "skipped")
    }
    for check in checks:
        if check.status == Status.FLAG and check.severity == Severity.RED:
            groups["problems"].append(check)
        elif check.status in (Status.FLAG, Status.UNABLE_TO_VERIFY):
            groups["unclear"].append(check)
        elif check.status == Status.NOT_APPLICABLE:
            groups["skipped"].append(check)
        elif check.message.startswith("Note:"):
            groups["notes"].append(check)
        else:
            groups["passed"].append(check)
    return groups


def main_check(audit: AuditRecord) -> CheckResult | None:
    """The check that matters most, or None when every check passed."""
    groups = split_checks(audit.report.checks)
    listed = [*groups["problems"], *groups["unclear"], *groups["notes"]]
    return listed[0] if listed else None


def headline(audit: AuditRecord) -> str:
    """One line on why the bidder has its colour."""
    if audit.reading.error:
        return audit.reading.error
    check = main_check(audit)
    return check.message if check else "Every check passed."


def flag_count(audit: AuditRecord) -> int:
    groups = split_checks(audit.report.checks)
    return len(groups["problems"]) + len(groups["unclear"])


def count_text(number: int) -> str:
    if number == 0:
        return "No flags"
    return "1 flag" if number == 1 else f"{number} flags"
