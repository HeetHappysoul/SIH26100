"""One bidder, start to finish, as a LangGraph graph.

    read -> check -> (investigate, up to 3 times) -> decide

Reading and planning may use AI. Checking and deciding never do.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from bidlens.ai import AIProvider
from bidlens.checks import Case, run_checks
from bidlens.portals import Portals
from bidlens.reading.extract import FolderReading
from bidlens.schemas import BidderReport, CheckResult, Strict, TenderRules

from . import investigate
from .explain import Summary, explain
from .investigate import Investigation

type Reader = Callable[[Path], FolderReading]


class State(TypedDict, total=False):
    folder: Path
    reading: FolderReading
    case: Case
    checks: list[CheckResult]
    investigation: Investigation | None
    report: BidderReport
    summary: Summary


class AuditRecord(Strict):
    """Everything behind one verdict, so it can be questioned months later."""

    bidder_id: str
    created: str
    as_of: date
    rules: TenderRules
    rule_problems: list[str]
    reading: FolderReading
    report: BidderReport
    investigation: Investigation | None
    summary: Summary


@dataclass
class Flow:
    rules: TenderRules
    portals: Portals
    as_of: date
    reader: Reader
    rule_problems: list[str] = field(default_factory=list)
    planner: AIProvider | None = None  # None turns the investigation off
    writer: AIProvider | None = None  # None writes the summary with plain code

    def __post_init__(self) -> None:
        graph = StateGraph(State)
        graph.add_node("read", self._read)
        graph.add_node("check", self._check)
        graph.add_node("investigate", self._investigate)
        graph.add_node("decide", self._decide)
        graph.add_edge(START, "read")
        graph.add_edge("read", "check")
        graph.add_conditional_edges("check", self._route, ["investigate", "decide"])
        graph.add_conditional_edges(
            "investigate", self._route, ["investigate", "decide"]
        )
        graph.add_edge("decide", END)
        self._graph = graph.compile()

    def _read(self, state: State) -> State:
        return {"reading": self.reader(state["folder"])}

    def _check(self, state: State) -> State:
        reading = state["reading"]
        case = Case(
            folder=reading.folder,
            rules=self.rules,
            portals=self.portals,
            as_of=self.as_of,
            rule_problems=self.rule_problems,
            unreadable_files=reading.unreadable_files,
            scanned_files=reading.scanned_files,
            unclear_files=reading.unclear_files,
            differences=reading.differences,
        )
        checks = run_checks(case)
        unclear = None
        if self.planner:
            unclear = investigate.start(case, checks, self.planner.model)
        return {"case": case, "checks": checks, "investigation": unclear}

    @staticmethod
    def _route(state: State) -> str:
        unclear = state["investigation"]
        return "investigate" if unclear and not unclear.finished else "decide"

    def _investigate(self, state: State) -> State:
        unclear = state["investigation"].model_copy(deep=True)
        investigate.next_lookup(unclear, state["case"], self.planner)
        return {"investigation": unclear}

    def _decide(self, state: State) -> State:
        checks, unclear = state["checks"], state["investigation"]
        if unclear:
            unclear = unclear.model_copy(deep=True)
            checks = investigate.settle(unclear, state["case"], checks)
        report = BidderReport(
            bidder_id=state["reading"].folder.bidder_id, checks=checks
        )
        return {
            "investigation": unclear,
            "report": report,
            "summary": explain(report, self.writer),
        }

    def run(self, folder: Path) -> AuditRecord:
        final = self._graph.invoke({"folder": folder})
        return AuditRecord(
            bidder_id=final["report"].bidder_id,
            created=datetime.now(UTC).isoformat(timespec="seconds"),
            as_of=self.as_of,
            rules=self.rules,
            rule_problems=self.rule_problems,
            reading=final["reading"],
            report=final["report"],
            investigation=final["investigation"],
            summary=final["summary"],
        )
