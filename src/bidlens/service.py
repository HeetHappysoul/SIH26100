"""Checks one tender and its bidders. The command line and web page both use this."""

from collections.abc import Callable
from datetime import UTC, date, datetime
from pathlib import Path

from pydantic import Field

from bidlens.agent.flow import AuditRecord, Flow
from bidlens.ai import AIError, AIProvider
from bidlens.portals import Portals
from bidlens.reading.extract import FolderReading, read_with_ai
from bidlens.schemas import BidderFolder, Strict
from bidlens.tender.rules import TenderReading, read_tender


class TenderRun(Strict):
    created: str
    ai_model: str
    as_of: date
    tender: TenderReading
    bidders: list[AuditRecord] = Field(default_factory=list)


def _read_or_explain(folder: Path, provider: AIProvider) -> FolderReading:
    """One unreadable bidder must not stop the others, and must not look clean."""
    try:
        return read_with_ai(folder, provider)
    except AIError as error:
        return FolderReading(
            folder=BidderFolder(bidder_id=folder.name, bidder_name=folder.name),
            unreadable_files=sorted(p.name for p in folder.iterdir()),
            error=str(error),
        )


def run_tender(
    tender_pdf: Path,
    folders: list[Path],
    provider: AIProvider,
    portals: Portals,
    as_of: date,
    search: str = "whole",
    explain: bool = False,
    on_progress: Callable[[int, int], None] = lambda done, total: None,
) -> TenderRun:
    tender = read_tender(tender_pdf, provider, search)
    flow = Flow(
        rules=tender.rules,
        rule_problems=tender.problems,
        portals=portals,
        as_of=as_of,
        reader=lambda folder: _read_or_explain(folder, provider),
        planner=provider,
        writer=provider if explain else None,
    )
    run = TenderRun(
        created=datetime.now(UTC).isoformat(timespec="seconds"),
        ai_model=provider.model,
        as_of=as_of,
        tender=tender,
    )
    on_progress(0, len(folders))
    for done, folder in enumerate(folders, start=1):
        run.bidders.append(flow.run(folder))
        on_progress(done, len(folders))
    return run
