"""Turns the checks into things to do before submitting. Plain code, no AI.

The list tells a bidder which paper to replace and who issues it. It never says how
to change one, because the same advice would help somebody polish a forgery.
"""

from enum import StrEnum

from pydantic import Field

from bidlens.own_bid import OwnBid
from bidlens.schemas import (
    CheckResult,
    DocType,
    Evidence,
    Severity,
    Status,
    Strict,
)


class Kind(StrEnum):
    FIX = "fix"  # the buyer will see a problem
    LOOK = "look"  # may be fine, a person has to judge
    SELF = "self"  # BidLens can't look it up


class Step(Strict):
    kind: Kind
    title: str = Field(description="Stays the same between two checks of one bid.")
    found: str
    do: str
    link: str = ""
    evidence: list[Evidence] = Field(default_factory=list)


PAPERS = {
    DocType.GST_CERTIFICATE: "GST certificate",
    DocType.PAN_CARD: "PAN card",
    DocType.UDYAM_CERTIFICATE: "Udyam certificate",
    DocType.TURNOVER_CERTIFICATE: "turnover certificate",
}
_ISSUER = {
    DocType.GST_CERTIFICATE: "Download it from the GST portal after you log in.",
    DocType.PAN_CARD: "Scan the company's own PAN card, not a director's.",
    DocType.UDYAM_CERTIFICATE: "Print it from the Udyam portal.",
    DocType.TURNOVER_CERTIFICATE: "Ask your chartered accountant for it.",
}
_WRONG_ID = (
    "Compare it with the original. If the original is wrong too, ask whoever issued "
    "it for a corrected paper."
)
# check_id -> (title, advice). {doc} is the paper that differs from the others.
_ADVICE = {
    "documents.visible": (
        "What your {doc} shows isn't what the file stores",
        "Don't edit this file. Replace it with the original from whoever issued it.",
    ),
    "gstin.format": (
        "The GSTIN on your {doc} looks wrong",
        "Download the certificate again from the GST portal and use that copy.",
    ),
    "pan.format": ("The PAN on your {doc} looks wrong", _WRONG_ID),
    "udyam.format": (
        "The Udyam number on your {doc} looks wrong",
        "Print the certificate again from the Udyam portal and use that copy.",
    ),
    "pan.gstin_match": (
        "Your {doc} shows a different PAN",
        "Find out which paper is wrong, then ask whoever issued it for a corrected "
        "one. A buyer will read two PANs as two companies.",
    ),
    "name.match": (
        "Your {doc} shows a different company name",
        "Every paper should carry the exact registered name. Ask whoever issued it for "
        "a corrected one. If the company changed its name, add the official proof.",
    ),
    "address.match": (
        "Your GST and Udyam addresses differ",
        "That is fine if both are your sites. If you moved, update the registration "
        "that is out of date.",
    ),
}
_SELF = {
    "portal.gst": (
        "Check that your GST registration is active",
        "Search for your GSTIN on the GST portal. The status should be Active, and the "
        "name should match your papers.",
        "https://services.gst.gov.in/services/searchtp",
    ),
    "portal.udyam": (
        "Check your Udyam registration",
        "Look up your number on the Udyam portal. The name, size and activity should "
        "match your certificate.",
        "https://udyamregistration.gov.in/Udyam_Verify.aspx",
    ),
    "debarment": (
        "Confirm that no public body has debarred you",
        "Buyers search debarment lists by PAN. If you were ever debarred, check that "
        "the ban has ended.",
        "",
    ),
}
_CLEAR_COPY = (
    "Open the file and look. If it isn't easy to read, replace it with the original "
    "PDF, or scan it again straight and in good light."
)


def steps_for(bid: OwnBid) -> list[Step]:
    """Everything to do, most urgent first. The same step is never listed twice."""
    steps: dict[tuple[str, str], Step] = {}
    checks = bid.audit.report.checks
    asked_for = {
        paper
        for paper in PAPERS.values()
        for c in checks
        if c.check_id == "documents.required"
        and c.status == Status.FLAG
        and f"asks for a {paper}" in c.message
    }
    for check in checks:
        if check.status in (Status.PASS, Status.NOT_APPLICABLE):
            continue
        step = _step(check, bid, asked_for)
        if step:
            steps.setdefault((step.title, step.found), step)
    order = list(Kind)
    return sorted(steps.values(), key=lambda step: order.index(step.kind))


def _step(check: CheckResult, bid: OwnBid, asked_for: set[str]) -> Step | None:
    if check.check_id in _SELF:
        title, do, link = _SELF[check.check_id]
        printed = [e for e in check.evidence if ":" not in e.source][:1]
        return Step(
            kind=Kind.SELF,
            title=title,
            found="BidLens can't look this up.",
            do=do,
            link=link,
            evidence=[e for e in printed if e.source != "tender"],
        )
    if check.check_id == "turnover.minimum":
        return _turnover(check, bid, asked_for)
    if check.check_id == "documents.required":
        return _missing(check)
    kind = Kind.FIX if check.severity == Severity.RED else Kind.LOOK
    if check.check_id == "tender.rules":
        title = "Read this part of the tender yourself"
        do = "BidLens isn't sure of this rule, so it may have missed something."
    elif check.check_id in _ADVICE and check.status == Status.FLAG:
        title, do = _ADVICE[check.check_id]
        title = title.format(doc=_paper_behind(check, bid))
    else:
        title, do = "Something in your papers is hard to read", _CLEAR_COPY
    return _made(kind, title, do, check)


def _made(kind: Kind, title: str, do: str, check: CheckResult, found="") -> Step:
    # The list of files received helps an officer. The bidder knows what they sent.
    evidence = [e for e in check.evidence if not e.source.startswith("folder:")]
    found = found or check.message
    return Step(kind=kind, title=title, found=found, do=do, evidence=evidence)


def _paper_behind(check: CheckResult, bid: OwnBid) -> str:
    """The last paper quoted is the one that was compared with the others."""
    kinds = {d.source_file: d.doc_type for d in bid.audit.reading.folder.documents}
    files = [e.source for e in check.evidence if e.source in kinds]
    return PAPERS[kinds[files[-1]]] if files else "paper"


def _missing(check: CheckResult) -> Step:
    for doc_type, paper in PAPERS.items():
        if f"asks for a {paper}" in check.message or f"No {paper}" in check.message:
            title = f"Add your {paper}"
            return _made(Kind.FIX, title, _ISSUER[doc_type], check)
    title = "Replace a file that can't be read"
    do = "Save it again as an ordinary PDF with no password, or use a clearer scan."
    return _made(Kind.FIX, title, do, check)


NO_ANSWER = "The MSE exemption can't be checked: no portal answer."


def _turnover(check: CheckResult, bid: OwnBid, asked_for: set[str]) -> Step | None:
    paper = PAPERS[DocType.TURNOVER_CERTIFICATE]
    message, years = check.message, bid.tender.reading.rules.turnover_years
    if "no turnover certificate" in message:
        if paper in asked_for:
            return None  # already on the list as a missing paper
        advice = _ISSUER[DocType.TURNOVER_CERTIFICATE]
        return _made(Kind.FIX, f"Add your {paper}", advice, check)
    if "below the minimum" in message:
        title = "Your turnover is below the minimum"
        if check.severity == Severity.RED:
            do = (
                "Check the figures with your accountant. If they are right, you don't "
                "meet this rule, so ask the buyer before you spend more on this bid."
            )
            return _made(Kind.FIX, title, do, check)
        do = (
            "Read the exemption clause and add the proof it asks for. If it isn't "
            "clear, ask the buyer before the closing date."
        )
        found = message.replace(
            NO_ANSWER,
            "This tender exempts some Micro and Small Enterprises, but BidLens can't "
            "confirm that you are one.",
        )
        return _made(Kind.LOOK, title, do, check, found)
    span = "financial year" if years == 1 else f"{years} financial years"
    do = (
        "Ask your chartered accountant for a new certificate with one clear figure for "
        f"each of the last {span}."
    )
    unread = "could not be read" in message or "unclear" in message
    kind = Kind.LOOK if unread else Kind.FIX
    return _made(kind, "Your turnover certificate isn't complete", do, check)


def summary(steps: list[Step]) -> str:
    """Never "you qualify": the buyer decides that, and BidLens checks four papers."""
    fix = sum(step.kind == Kind.FIX for step in steps)
    look = sum(step.kind == Kind.LOOK for step in steps)
    parts = []
    if fix:
        parts.append("1 thing to fix" if fix == 1 else f"{fix} things to fix")
    if look:
        parts.append("1 to look at" if look == 1 else f"{look} to look at")
    if not parts:
        return "Nothing to fix in the papers BidLens checked"
    if not fix:
        return f"Nothing to fix, {parts[0]}"
    return ", ".join(parts)


class Progress(Strict):
    gone: list[str] = Field(default_factory=list)
    new: list[str] = Field(default_factory=list)


def compare(before: list[Step], now: list[Step]) -> Progress:
    """What left the list since the last check, and what is new on it."""

    def titles(steps: list[Step]) -> list[str]:
        return list(dict.fromkeys(s.title for s in steps if s.kind != Kind.SELF))

    old, new = titles(before), titles(now)
    return Progress(
        gone=[title for title in old if title not in new],
        new=[title for title in new if title not in old],
    )


HEADINGS = {
    Kind.FIX: "Fix before you submit",
    Kind.LOOK: "Take a look",
    Kind.SELF: "Check these yourself",
}
FORGERY = (
    "Always get a corrected paper from whoever issued it. A certificate you change "
    "yourself is a forgery, and it can get you debarred."
)
LIMITS = (
    "BidLens checks four papers: GST certificate, PAN card, Udyam certificate and "
    "turnover certificate. The buyer decides whether a bid is accepted."
)


def as_text(bid: OwnBid, steps: list[Step]) -> str:
    """The list as plain text, to send to an accountant or a colleague."""
    rules = bid.tender.reading.rules
    lines = [f"Bid {rules.bid_number}: {rules.item}", summary(steps), ""]
    for kind, heading in HEADINGS.items():
        chosen = [step for step in steps if step.kind == kind]
        if not chosen:
            continue
        lines += [heading.upper()]
        for step in chosen:
            lines += [f"[ ] {step.title}", f"    {step.found}", f"    {step.do}"]
            lines += [f"    {step.link}"] if step.link else []
        lines += [""]
    if bid.tender.mentions:
        lines += ["THE TENDER ALSO MENTIONS"]
        lines += [f"[ ] {m.paper} (page {m.page})" for m in bid.tender.mentions]
        lines += [""]
    return "\n".join([*lines, FORGERY, LIMITS, ""])
