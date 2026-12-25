"""One command that scores BidLens against the answer key.

Where the fields come from:
  truth   the answer key. Tests the checks alone.
  regex   regular expressions. The baseline the AI has to beat.
  fake    the fake AI. Tests the plumbing alone.
  gemini  the real AI. The only source of publishable accuracy.
"""

import re
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path

from pydantic import Field

from bidlens.agent.flow import Flow
from bidlens.agent.investigate import Investigation
from bidlens.ai import AIProvider, Usage
from bidlens.ai.fake import FakeProvider
from bidlens.ai.scripts import SCRIPTS
from bidlens.checks.parse import parse_amount, parse_date, parse_year
from bidlens.pdf_text import read_pages
from bidlens.portals import MockPortals
from bidlens.reading.answers import FIELDS
from bidlens.reading.baseline import read_with_regex
from bidlens.reading.extract import (
    FolderReading,
    assemble,
    finish,
    load_files,
    read_with_ai,
)
from bidlens.schemas import (
    BidderFolder,
    BidderReport,
    Extracted,
    ExtractedId,
    Strict,
    TurnoverCertificate,
)
from bidlens.scoring import Rate, Scores, score, show
from bidlens.synth.truth import BidderTruth, GroundTruth, TenderTruth
from bidlens.tender.clauses import split_clauses
from bidlens.tender.retrieval import find_clauses
from bidlens.tender.rules import RULES, TenderReading, read_tender

SOURCES = ("truth", "regex", "fake", "gemini")


class TenderScores(Strict):
    clauses_found: Rate = Field(default_factory=Rate)
    clause_misses: list[str] = Field(default_factory=list)
    rules_correct: Rate = Field(default_factory=Rate)
    rule_misses: list[str] = Field(default_factory=list)
    usage: Usage = Field(default_factory=Usage)


class ReadingScores(Strict):
    fields_correct: Rate = Field(default_factory=Rate)
    fields_by_name: dict[str, Rate] = Field(default_factory=dict)
    field_misses: list[str] = Field(default_factory=list)
    invented_fields: int = 0
    quotes_correct: Rate = Field(default_factory=Rate)
    quotes_lengthened: int = 0
    rejected: int = 0
    usage: Usage = Field(default_factory=Usage)


class RunRecord(Strict):
    """Everything needed to understand or question a result later."""

    created: str
    source: str
    model: str
    split: str
    tender_method: str
    agent: str = "off"
    data: str = "synthetic"
    world_seed: int
    scores: Scores
    reading: ReadingScores | None = None
    tenders: TenderScores | None = None
    reports: list[BidderReport] = Field(default_factory=list)
    readings: list[FolderReading] = Field(default_factory=list)
    tender_readings: list[TenderReading] = Field(default_factory=list)
    investigations: dict[str, Investigation] = Field(default_factory=dict)


@dataclass
class World:
    home: Path
    truth: GroundTruth
    portals: MockPortals

    @classmethod
    def load(cls, home: Path) -> "World":
        if not (home / "ground_truth.json").exists():
            raise SystemExit('No data yet. Run "python -m bidlens build-world" first.')
        portals = MockPortals.from_file(home / "portals.json")
        return cls(home, GroundTruth.load(home), portals)

    @property
    def as_of(self) -> date:
        return date.fromisoformat(self.truth.as_of)

    def bidders(self, split: str) -> list[BidderTruth]:
        return [b for b in self.truth.bidders if split in ("all", b.split)]

    def tenders(self, split: str) -> list[TenderTruth]:
        return [t for t in self.truth.tenders if split in ("all", t.split)]

    def tender_pdf(self, tender_id: str) -> Path:
        return self.home / "tenders" / tender_id / "tender.pdf"

    def folder(self, bidder: BidderTruth) -> Path:
        if bidder.bidder_id == self.truth.adversarial.bidder_id:
            return self.home / "adversarial" / bidder.bidder_id
        return self.home / "tenders" / bidder.tender_id / "bidders" / bidder.bidder_id


# --- Field accuracy ---


def _fields(folder: BidderFolder) -> dict[tuple[str, str], Extracted]:
    """(file, field name) -> value, with turnover rows keyed by their year."""
    found = {}
    for doc in folder.documents:
        for name in FIELDS[doc.doc_type]:
            found[doc.source_file, name] = getattr(doc, name)
        if isinstance(doc, TurnoverCertificate):
            for row in doc.turnover_by_year:
                text = row.financial_year.value or "unread"
                year = parse_year(text) or text  # "FY 2023-24" is "2023-24"
                found[doc.source_file, f"turnover {year}"] = row.amount
    return found


def _core(name: str, value: str) -> str:
    """Two printed extras don't count as a mistake: the title "CA" before an
    accountant's name, and the description after an industry (NIC) code."""
    if name == "ca_name":
        return re.sub(r"^CA\s+", "", value.strip())
    if name == "nic_code":
        return re.sub(r"^(\d+)\b.*", r"\1", value.strip(), flags=re.DOTALL)
    return value


def _same(name: str, truth: Extracted, got: Extracted) -> bool:
    if not got.found:
        return False
    a, b = _core(name, truth.value), _core(name, got.value)
    if isinstance(truth, ExtractedId):
        return a == b
    for parse in (parse_amount, parse_date):
        if parse(a) is not None:
            return parse(a) == parse(b)
    return "".join(a.split()).casefold() == "".join(b.split()).casefold()


def score_reading(
    pairs: list[tuple[BidderTruth, FolderReading]],
) -> ReadingScores:
    scores = ReadingScores()
    for truth, reading in pairs:
        got = _fields(reading.folder)
        wanted = _fields(truth.folder)
        for key, field in wanted.items():
            if not field.found:
                scores.invented_fields += got.get(key, Extracted()).found
                continue
            right = _same(key[1], field, got.get(key, Extracted()))
            name = "turnover" if key[1].startswith("turnover ") else key[1]
            scores.fields_correct.add(right)
            scores.fields_by_name.setdefault(name, Rate()).add(right)
            if not right:
                value = got.get(key, Extracted()).value
                scores.field_misses.append(
                    f"{truth.bidder_id}/{key[0]} {key[1]}: "
                    f"expected {field.value!r}, got {value!r}"
                )
        scores.invented_fields += sum(
            field.found for key, field in got.items() if key not in wanted
        )
        scores.quotes_correct.hits += reading.quotes_correct
        scores.quotes_correct.total += reading.quotes_checked
        scores.quotes_lengthened += reading.quotes_lengthened
        scores.rejected += len(reading.rejected)
        scores.usage += reading.usage
    return scores


# --- Tender accuracy ---


def score_retrieval(
    world: World, split: str, method: str, provider: AIProvider | None = None
) -> TenderScores:
    """Found means every clause that settles the rule, amendments included."""
    scores = TenderScores()
    for tender in world.tenders(split):
        clauses = split_clauses(read_pages(world.tender_pdf(tender.tender_id)))
        found = find_clauses(clauses, method, provider)
        for rule, gold in tender.gold_clauses.items():
            missing = set(gold) - {c.number for c in found[rule]}
            scores.clauses_found.add(not missing)
            if missing:
                text = f"{tender.tender_id} {rule}: missed {sorted(missing)}"
                scores.clause_misses.append(text)
    return scores


def score_rules(scores: TenderScores, truth: TenderTruth, got: TenderReading) -> None:
    for name in RULES:
        expected, value = getattr(truth.rules, name), getattr(got.rules, name)
        if name == "required_docs":
            expected, value = set(expected), set(value)
        scores.rules_correct.add(expected == value)
        if expected != value:
            text = f"{truth.tender_id} {name}: expected {expected}, got {value}"
            scores.rule_misses.append(text)
    scores.usage += got.usage


# --- The run ---


def evaluate(
    world: World,
    split: str,
    source: str,
    provider: AIProvider | None = None,
    tender_method: str = "whole",
    agent: bool = True,
) -> RunRecord:
    """truth and regex use the tender rules from the answer key, so they test one
    thing at a time. fake and gemini read the tender too."""
    record = RunRecord(
        created=datetime.now(UTC).isoformat(timespec="seconds"),
        source=source,
        model=provider.model if provider else "none",
        split=split,
        tender_method=tender_method if provider else "answer key",
        world_seed=world.truth.seed,
        scores=Scores(),
    )
    readings: dict[str, TenderReading] = {}
    if provider:
        record.tenders = score_retrieval(world, split, tender_method, provider)
        for tender in world.tenders(split):
            path = world.tender_pdf(tender.tender_id)
            readings[tender.tender_id] = read_tender(path, provider, tender_method)
            score_rules(record.tenders, tender, readings[tender.tender_id])
        record.tender_readings = list(readings.values())

    planner = None
    if agent:
        # Without an AI, a plain-code planner chooses the lookups.
        planner = provider or FakeProvider({}, SCRIPTS)
    record.agent = planner.model if planner else "off"
    pairs, read_pairs = [], []
    for bidder in world.bidders(split):
        tender = readings.get(bidder.tender_id)
        flow = Flow(
            rules=(tender or world.truth.tender(bidder.tender_id)).rules,
            rule_problems=tender.problems if tender else [],
            portals=world.portals,
            as_of=world.as_of,
            reader=lambda _, b=bidder: _read(world, b, source, provider),
            planner=planner,
        )
        audit = flow.run(world.folder(bidder))
        pairs.append((bidder, audit.report))
        read_pairs.append((bidder, audit.reading))
        if audit.investigation:
            record.investigations[bidder.bidder_id] = audit.investigation
    record.scores = score(pairs)
    record.reports = [report for _, report in pairs]
    if source != "truth":
        record.reading = score_reading(read_pairs)
        record.readings = [reading for _, reading in read_pairs]
    return record


def _read(
    world: World, bidder: BidderTruth, source: str, provider: AIProvider | None
) -> FolderReading:
    if source == "truth":
        return FolderReading(folder=bidder.folder)
    return read_folder(world.folder(bidder), source, provider)


def read_folder(
    folder: Path, source: str, provider: AIProvider | None
) -> FolderReading:
    if source == "regex":
        files, unreadable = load_files(folder)
        reading = assemble(folder.name, files, read_with_regex(files))
        finish(reading, folder, files, unreadable)
        return reading
    if provider is None:
        raise ValueError(f"{source} needs an AI provider")
    return read_with_ai(folder, provider)


_CAUTION = {
    "truth": "Perfect fields from the answer key. This tests the checks only.",
    "regex": "Tender rules come from the answer key. No AI was used.",
    "fake": "FAKE AI. This is a plumbing test and must never be published.",
    "gemini": "Synthetic data. Results on real documents will differ.",
}


def show_record(record: RunRecord) -> str:
    lines = [
        f"\n{record.source} ({record.model}), {record.split} split, tender: "
        f"{record.tender_method}, investigation: {record.agent}",
        show(record.scores),
    ]
    if record.investigations:
        lines.append("  Investigations")
        for bidder_id, found in record.investigations.items():
            lines.append(
                f"        {bidder_id}: {len(found.lookups)} lookup(s). "
                f"{found.conclusion}"
            )
    if reading := record.reading:
        if scans := {r.folder.bidder_id for r in record.readings if r.scanned_files}:
            wrong = {miss.bidder_id for miss in record.scores.misses}
            lines.append(
                f"  Scanned bidders    {len(scans - wrong)}/{len(scans)} correct "
                f"verdicts"
            )
        lines += [
            f"  Fields correct     {reading.fields_correct}",
            f"  Quotes on page     {reading.quotes_correct}",
            f"  Quotes lengthened  {reading.quotes_lengthened}",
            f"  Rejected by code   {reading.rejected}",
            f"  Invented fields    {reading.invented_fields}",
        ]
        lines += [f"        {miss}" for miss in reading.field_misses[:12]]
        if len(reading.field_misses) > 12:
            lines.append(f"        ... and {len(reading.field_misses) - 12} more")
    if tenders := record.tenders:
        lines += [
            f"  Clauses found      {tenders.clauses_found}",
            f"  Tender rules right {tenders.rules_correct}",
            *(f"        {m}" for m in tenders.clause_misses + tenders.rule_misses),
        ]
    if record.source == "gemini" and record.reading and record.tenders:
        count = len(record.reports)
        for name, usage in (
            ("bidder", record.reading.usage),
            ("tender", record.tenders.usage),
        ):
            each = count if name == "bidder" else len(record.tender_readings)
            lines.append(
                f"  Cost per {name}    {usage.calls / each:.1f} calls, "
                f"{(usage.input_tokens + usage.output_tokens) / each:.0f} tokens, "
                f"{usage.seconds / each:.1f} s"
            )
    lines.append(f"  NOTE: {_CAUTION[record.source]}")
    return "\n".join(lines)


def save_record(record: RunRecord, home: Path = Path("results")) -> Path:
    """Only real AI runs land in results/. The rest go to results/local (ignored)."""
    folder = home if record.source == "gemini" else home / "local"
    folder.mkdir(parents=True, exist_ok=True)
    stamp = record.created.replace(":", "").replace("+0000", "Z")
    method = record.tender_method.replace(" ", "-")
    agent = "agent-off" if record.agent == "off" else "agent-on"
    name = f"{stamp}_{record.source}_{record.split}_{method}_{agent}.json"
    path = folder / name
    path.write_text(record.model_dump_json(indent=1), encoding="utf-8", newline="\n")
    return path
