"""The officer's decisions, in a log that can be added to but not changed."""

import hashlib
import json
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path

from bidlens.agent.flow import AuditRecord
from bidlens.schemas import Strict
from bidlens.service import TenderRun

MIN_REASON = 10
_SCHEMA = """
CREATE TABLE IF NOT EXISTS decisions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    bidder_id TEXT NOT NULL,
    choice TEXT NOT NULL,
    reason TEXT NOT NULL,
    recorded_by TEXT NOT NULL,
    bidlens_result TEXT NOT NULL,
    evidence_sha256 TEXT NOT NULL,
    created TEXT NOT NULL
);
CREATE TRIGGER IF NOT EXISTS decisions_no_update BEFORE UPDATE ON decisions
BEGIN SELECT RAISE(ABORT, 'decisions cannot be changed'); END;
CREATE TRIGGER IF NOT EXISTS decisions_no_delete BEFORE DELETE ON decisions
BEGIN SELECT RAISE(ABORT, 'decisions cannot be deleted'); END;
"""


class Choice(StrEnum):
    MEETS = "Meets the requirements"
    FAILS = "Does not meet the requirements"
    CLARIFY = "Ask the bidder to clarify"


class Decision(Strict):
    bidder_id: str
    choice: Choice
    reason: str
    recorded_by: str
    bidlens_result: str
    evidence_sha256: str
    created: str


def evidence_hash(audit: AuditRecord) -> str:
    """Ties a decision to the exact evidence the officer saw."""
    return hashlib.sha256(audit.model_dump_json().encode()).hexdigest()


class DecisionLog:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self._path = path.resolve()
        with closing(self._connect()) as db:
            db.executescript(_SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self._path, timeout=10)

    def record(
        self,
        run_id: str,
        audit: AuditRecord,
        choice: Choice | None,
        reason: str,
        recorded_by: str = "",
    ) -> Decision:
        """A second decision is a new line. The first one stays in the log."""
        if choice is None:
            raise ValueError("Choose a decision first.")
        reason = reason.strip()
        if len(reason) < MIN_REASON:
            raise ValueError(
                f"Write a reason of at least {MIN_REASON} characters. An auditor may "
                "read it later."
            )
        decision = Decision(
            bidder_id=audit.bidder_id,
            choice=choice,
            reason=reason,
            recorded_by=recorded_by.strip(),
            bidlens_result=audit.report.verdict,
            evidence_sha256=evidence_hash(audit),
            created=datetime.now(UTC).isoformat(timespec="seconds"),
        )
        row = {"run_id": run_id, **decision.model_dump(mode="json")}
        names = ", ".join(row)
        marks = ", ".join(f":{name}" for name in row)
        with closing(self._connect()) as db, db:
            db.execute(f"INSERT INTO decisions ({names}) VALUES ({marks})", row)
        return decision

    def of_run(self, run_id: str) -> dict[str, list[Decision]]:
        """Decisions by bidder, oldest first."""
        fields = ", ".join(Decision.model_fields)
        query = f"SELECT {fields} FROM decisions WHERE run_id = ? ORDER BY id"
        found: dict[str, list[Decision]] = {}
        with closing(self._connect()) as db:
            for row in db.execute(query, (run_id,)):
                values = dict(zip(Decision.model_fields, row, strict=True))
                decision = Decision(**values)
                found.setdefault(decision.bidder_id, []).append(decision)
        return found


def audit_file(run: TenderRun, run_id: str, decided: dict[str, list[Decision]]) -> str:
    """Everything BidLens found, plus what the officer decided and why."""
    record = {
        "note": "Synthetic data and mock portals. BidLens flags; the officer decides.",
        "run_id": run_id,
        **run.model_dump(mode="json", exclude={"bidders"}),
        "bidders": [
            {
                **audit.model_dump(mode="json"),
                "evidence_sha256": evidence_hash(audit),
                "officer_decisions": [
                    d.model_dump(mode="json") for d in decided.get(audit.bidder_id, [])
                ],
            }
            for audit in run.bidders
        ],
    }
    return json.dumps(record, indent=1, ensure_ascii=False)
