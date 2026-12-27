"""A company checks its own papers before it bids.

The reading and the checks are the ones the officer's view uses. What differs is the
answer: a list of things to do, not a colour. BidLens has no real government portals,
so here it never pretends to have looked anything up.
"""

import re
from datetime import UTC, date, datetime
from pathlib import Path

from pydantic import Field

from bidlens.agent.flow import AuditRecord, Flow
from bidlens.ai import AIProvider
from bidlens.portals import PortalReply, PortalResult
from bidlens.reading.extract import read_with_ai
from bidlens.schemas import Strict
from bidlens.tender.rules import TenderReading, load_tender, read_tender_pages


class NoPortals:
    """Every lookup says "no answer", which the checks never treat as a pass."""

    @staticmethod
    def _silent(portal: str, query: str) -> PortalReply:
        return PortalReply(portal=portal, query=query, result=PortalResult.UNAVAILABLE)

    def gst(self, gstin: str) -> PortalReply:
        return self._silent("gst", gstin)

    def udyam(self, udyam_number: str) -> PortalReply:
        return self._silent("udyam", udyam_number)

    def registry(self, name: str) -> PortalReply:
        return self._silent("registry", name)

    def debarment(self, pan: str) -> PortalReply:
        return self._silent("debarment", pan)


# Papers that BidLens can't check, and the words that give them away. Plain code finds
# them, so nothing is guessed: each one comes with the sentence and its page.
OTHER_PAPERS = {
    "Bid security (EMD)": r"(?i:bid security|earnest money)|\bEMD\b",
    "Manufacturer's authorisation (OEM)": r"\bOEM\b|(?i:manufacturer'?s? authori[sz])",
    "Make in India declaration": r"(?i:local content|make in india)",
    "Land border declaration": r"(?i:land border)",
    "Past experience": r"(?i:past (experience|performance)|years?' experience"
    r"|years? of experience|experience (certificate|criteri))",
    "Quality certificate (ISO or BIS)": r"\bISO[ :-]?\d{4,5}|\bBIS\b|\bISI mark",
    "Income tax returns": r"(?i:income[- ]tax return)|\bITRs?\b",
    "Audited accounts": r"(?i:audited (balance|account|financial)|balance sheet)",
    "EPF or ESI registration": r"\bEPFO?\b|\bESIC?\b|(?i:provident fund)",
    "Bank papers": r"(?i:cancelled cheque|solvency)",
    "Signed declaration": r"(?i:\bundertaking\b|\baffidavit|self[- ]declaration"
    r"|integrity pact)",
    "Deviation statement": r"(?i:deviation (statement|sheet))",
}


class Mention(Strict):
    paper: str
    page: int = Field(ge=1)
    quote: str


class OwnTender(Strict):
    """Kept between checks, so the tender is uploaded and read only once."""

    reading: TenderReading
    mentions: list[Mention] = Field(default_factory=list)


class OwnBid(Strict):
    created: str
    ai_model: str
    as_of: date
    tender: OwnTender
    audit: AuditRecord


def find_mentions(pages: list[str]) -> list[Mention]:
    """The first sentence in the tender that names each other paper."""
    found = []
    for paper, pattern in OTHER_PAPERS.items():
        for number, page in enumerate(pages, start=1):
            if match := re.search(pattern, page):
                quote = _sentence(page, match.start(), match.end())
                found.append(Mention(paper=paper, page=number, quote=quote))
                break
    return found


# "Rs." and "No." end with a full stop, but not with the sentence.
_END = r"(?<!\bRs)(?<!\bNo)[.;]"


def _sentence(page: str, start: int, end: int, most: int = 300) -> str:
    """The sentence around a match. Tables have none, so there it is a few words."""
    before = [m.end() for m in re.finditer(rf"{_END}\s|:\s", page[:start])]
    after = re.search(rf"{_END}(?=\s|$)", page[end:])
    first = before[-1] if before else 0
    last = end + after.end() if after else len(page)
    # Too long: cut at a space, so that no word or number is broken.
    if start - first > most // 2:
        gap = re.search(r"\s", page[start - most // 2 : start])
        first = start - most // 2 + gap.end() if gap else start
    if last - end > most // 2:
        gaps = [m.start() for m in re.finditer(r"\s", page[end : end + most // 2])]
        last = end + gaps[-1] if gaps else end
    return " ".join(page[first:last].split())


def read_own_tender(path: Path, provider: AIProvider) -> OwnTender:
    pages, gaps = load_tender(path)
    reading = read_tender_pages(pages, gaps, provider, "whole")
    return OwnTender(reading=reading, mentions=find_mentions(pages))


def check_own_bid(
    tender: OwnTender, papers: Path, provider: AIProvider, as_of: date
) -> OwnBid:
    """An AI failure is raised, not shown as a list: half a list would mislead."""
    flow = Flow(
        rules=tender.reading.rules,
        rule_problems=tender.reading.problems,
        portals=NoPortals(),
        as_of=as_of,
        reader=lambda folder: read_with_ai(folder, provider),
    )
    return OwnBid(
        created=datetime.now(UTC).isoformat(timespec="seconds"),
        ai_model=provider.model,
        as_of=as_of,
        tender=tender,
        audit=flow.run(papers),
    )
