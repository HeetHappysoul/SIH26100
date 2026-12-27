"""The officer's review: a grid of every bidder and check, and a workbench for one.

Both are drawn by review.js. This file decides what it may show, and checks
everything it sends back. Nothing the browser sends is trusted.
"""

import base64
from datetime import datetime
from pathlib import Path

import streamlit as st

from bidlens.agent.flow import AuditRecord
from bidlens.decisions import Choice, Decision, DecisionLog
from bidlens.schemas import CheckResult, Evidence
from bidlens.service import TenderRun
from bidlens.web import words
from bidlens.web.parts import Pages, draw_page, page_name, rule_rows, rule_sources

HERE = Path(__file__).parent
GROUPS = {"problems": "problem", "unclear": "look", "notes": "look"}
# When one check has several results, the grid shows the one that matters most.
WORST = ["problem", "look", "passed", "skipped"]


def in_order(run: TenderRun) -> list[AuditRecord]:
    """The bidders with problems first."""
    return sorted(
        run.bidders,
        key=lambda a: (words.ORDER.index(a.report.verdict), a.bidder_id),
    )


def ordered_checks(audit: AuditRecord) -> list[tuple[str, CheckResult]]:
    """Every check with how it is shown. A finding's number is its place here."""
    groups = words.split_checks(audit.report.checks)
    return [
        (GROUPS.get(name, name), check)
        for name, group in groups.items()
        for check in group
    ]


def first_finding(shown: list[tuple[str, CheckResult]], pages: list[Pages]) -> int:
    """What to open first: a finding with a page, else any finding, else any page."""
    flagged = [n for n, (kind, _) in enumerate(shown) if kind in ("problem", "look")]
    with_page = [n for n, found in enumerate(pages) if found]
    both = [n for n in flagged if n in with_page]
    return next(iter([*both, *flagged, *with_page]), 0)


# --- What the screen is given ---


def tender_data(run: TenderRun, label: str) -> dict:
    rules = run.tender.rules
    return {
        "item": rules.item,
        "about": f"Bid {rules.bid_number}. {label}",
        "problems": run.tender.problems,
        "rules": rule_rows(rules),
        "sources": _quotes(rule_sources(rules)),
    }


def bidder_data(
    audit: AuditRecord, pages: list[Pages], decisions: list[Decision], trap: str
) -> dict:
    shown = ordered_checks(audit)
    cells: dict[str, str] = {}
    for kind, check in shown:
        best = cells.get(check.check_id, "skipped")
        cells[check.check_id] = min(best, kind, key=WORST.index)
    name = audit.reading.folder.bidder_name
    return {
        "id": audit.bidder_id,
        "name": name,
        "short": short_name(name),
        "verdict": audit.report.verdict,
        "result": words.VERDICTS[audit.report.verdict][0],
        "flags": words.flag_count(audit),
        "error": audit.reading.error,
        "trap": trap,
        "cells": cells,
        "start": first_finding(shown, pages),
        "findings": [
            {
                "id": check.check_id,
                "name": words.CHECKS.get(check.check_id, "Check"),
                "kind": kind,
                "message": check.message,
                "quotes": _quotes(check.evidence),
                "pages": [page_name(place) for place in found],
            }
            for (kind, check), found in zip(shown, pages, strict=True)
        ],
        "files": file_rows(audit),
        "lookups": lookup_rows(audit),
        "conclusion": audit.investigation.conclusion if audit.investigation else "",
        "decisions": [
            {
                "choice": d.choice,
                "reason": d.reason,
                "when": f"{datetime.fromisoformat(d.created):%d %b %Y, %H:%M} UTC",
                "by": d.recorded_by,
            }
            for d in decisions
        ],
    }


def short_name(name: str) -> str:
    """For the narrow lists. The full name stays at the top of the workbench."""
    if name.isupper():
        name = name.title().replace("Llp", "LLP")
    return name.replace("Private Limited", "Pvt Ltd")


def _quotes(evidence: list[Evidence]) -> list[dict]:
    quotes = []
    for item in evidence:
        place = words.source_name(item.source)
        if item.page:
            place += f", page {item.page}"
        # Only words printed in a document are shown as a quotation.
        printed = ":" not in item.source
        quotes.append({"place": place, "text": item.quote, "printed": printed})
    return quotes


def file_rows(audit: AuditRecord) -> list[tuple[str, str]]:
    """How each file was read, and any value that was thrown away."""
    reading = audit.reading
    rows = [
        (d.source_file, f"{words.DOCUMENTS[d.doc_type]}, {d.page_count} page(s)")
        for d in reading.folder.documents
    ]
    rows += [
        (n, "Not a document BidLens checks") for n in reading.folder.unrecognised_files
    ]
    rows += [(n, "Could not be read") for n in reading.unreadable_files]
    rows += [
        (n, "Scan, read with OCR. Compare the marked words with the picture.")
        for n in reading.scanned_files
    ]
    rows += [
        (item.file, f"BidLens discarded a value for {item.field}: {item.reason}.")
        for item in reading.rejected
    ]
    return rows


def lookup_rows(audit: AuditRecord) -> list[tuple[str, str]]:
    if not audit.investigation:
        return []
    return [
        (f"{e.tool.capitalize()}: {e.argument}", e.outcome)
        for e in audit.investigation.lookups
    ]


# --- What the screen sends back ---


def valid_choice(sent: object, run: TenderRun, pages: dict[str, list[Pages]]):
    """The bidder, finding and page to show, or None if that place doesn't exist."""
    if not isinstance(sent, dict):
        return None
    bidder, finding, place = (sent.get(k) for k in ("bidder", "finding", "place"))
    if bidder not in [a.bidder_id for a in run.bidders]:
        return None
    if type(finding) is not int or not 0 <= finding < len(pages[bidder]):
        return None
    last = max(len(pages[bidder][finding]) - 1, 0)
    if type(place) is not int or not 0 <= place <= last:
        return None
    return {"bidder": bidder, "finding": finding, "place": place}


def record(sent: dict, run: TenderRun, run_id: str, log: DecisionLog, demo: bool):
    """Adds the officer's decision to the log. Raises ValueError with what to fix."""
    audit = next((a for a in run.bidders if a.bidder_id == sent.get("bidder")), None)
    if audit is None:
        raise ValueError("That bidder isn't part of this tender.")
    choice = next((c for c in Choice if c == sent.get("choice")), None)
    reason, name = str(sent.get("reason") or ""), str(sent.get("name") or "")
    # The public demo never keeps a name, whatever the browser sends.
    log.record(run_id, audit, choice, reason[:1000], "" if demo else name[:60])


# --- The screen ---


def draw(data: dict, on_action) -> None:
    # Registered on every run, because each test and session has its own list.
    screen = st.components.v2.component(
        "bidlens_review",
        js=(HERE / "review.js").read_text(encoding="utf-8"),
        css=(HERE / "review.css").read_text(encoding="utf-8"),
    )
    with st.container(key="review"):
        screen(key="review_screen", data=data, on_action_change=on_action)


def page_picture(chosen: dict, pages: Pages) -> dict | None:
    """The page as a picture, with where its marks are."""
    if not pages:
        return None
    place = list(pages)[chosen["place"]]
    page = draw_page(*place, pages[place])
    return {
        **chosen,
        "src": "data:image/png;base64," + base64.b64encode(page.png).decode(),
        "marks": page.marks,
    }
