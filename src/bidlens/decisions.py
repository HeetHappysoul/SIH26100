"""The officer's decisions, in a log where a later change shows.

The database refuses changes, but whoever holds the file can switch that off. So each
row also carries a hash of itself and the row before it: change or remove one, and the
hashes after it no longer fit. Somebody could still rebuild every hash. That is why the
latest one is also in the exported audit file, which is kept somewhere else.
"""

import hashlib
import json
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path

from bidlens.agent.flow import AuditRecord
from bidlens.schemas import Strict
from bidlens.service import TenderRun

MIN_REASON = 10
START = "0" * 64  # stands before the first row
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
    created TEXT NOT NULL,
    row_hash TEXT NOT NULL
);
"""
_TRIGGERS = """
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


def _row_hash(before: str, row: dict[str, str]) -> str:
    text = json.dumps([before, row], sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(text.encode()).hexdigest()


class DecisionLog:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self._path = path.resolve()
        with closing(self._connect()) as db:
            db.executescript(_SCHEMA)
            self._add_hashes(db)
            db.executescript(_TRIGGERS)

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
        query = f"INSERT INTO decisions ({names}, row_hash) VALUES ({marks}, :row_hash)"
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")  # nobody else adds a row in between
            row["row_hash"] = _row_hash(self._latest(db), row)
            db.execute(query, row)
        return decision

    @staticmethod
    def _latest(db: sqlite3.Connection) -> str:
        query = "SELECT row_hash FROM decisions ORDER BY id DESC LIMIT 1"
        found = db.execute(query).fetchone()
        return found[0] if found else START

    @staticmethod
    def _rows(db: sqlite3.Connection) -> Iterator[tuple[int, str, dict[str, str]]]:
        names = ["run_id", *Decision.model_fields]
        query = f"SELECT id, row_hash, {', '.join(names)} FROM decisions ORDER BY id"
        for number, row_hash, *values in db.execute(query).fetchall():
            yield number, row_hash, dict(zip(names, values, strict=True))

    def _add_hashes(self, db: sqlite3.Connection) -> None:
        """Once, for a log that was started before rows had hashes."""
        columns = [column[1] for column in db.execute("PRAGMA table_info(decisions)")]
        if "row_hash" in columns:
            return
        with db:
            db.execute("DROP TRIGGER IF EXISTS decisions_no_update")
            db.execute(
                "ALTER TABLE decisions ADD COLUMN row_hash TEXT NOT NULL DEFAULT ''"
            )
            before = START
            for number, _, row in self._rows(db):
                before = _row_hash(before, row)
                change = "UPDATE decisions SET row_hash = ? WHERE id = ?"
                db.execute(change, (before, number))

    def latest_hash(self) -> str:
        with closing(self._connect()) as db:
            return self._latest(db)

    def problems(self, exported: str = START) -> list[str]:
        """What no longer fits. Rows missing from the end, or a log that was rebuilt,
        only show with the hash from an audit file that was exported earlier."""
        found, before, seen = [], START, {START}
        with closing(self._connect()) as db:
            for number, row_hash, row in self._rows(db):
                if row_hash != _row_hash(before, row):
                    found.append(
                        f"Row {number} was changed, or a row before it was removed."
                    )
                before = row_hash
                seen.add(row_hash)
        if exported not in seen:
            found.append(
                "The hash in the audit file isn't in this log. Rows were removed, or "
                "the log was rebuilt."
            )
        return found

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


def audit_file(run: TenderRun, run_id: str, log: DecisionLog) -> str:
    """Everything BidLens found, plus what the officer decided and why."""
    decided = log.of_run(run_id)
    record = {
        "note": "Synthetic data and mock portals. BidLens flags; the officer decides.",
        "run_id": run_id,
        "decision_log": {
            "latest_hash": log.latest_hash(),
            "problems": log.problems(),
        },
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
