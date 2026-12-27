"""The sample tenders on the web page, with results saved from real Gemini runs.

Saving them means a visitor sees real AI output at once, without a key and without
using the free limit. Each file says which model made it and when.
"""

import json
from dataclasses import dataclass
from datetime import date
from functools import cache
from pathlib import Path

from bidlens.ai import AIProvider
from bidlens.own_bid import OwnBid, check_own_bid, read_own_tender
from bidlens.portals import MockPortals
from bidlens.scans import Line, Word, rows, scanned_pages
from bidlens.service import TenderRun, run_tender
from bidlens.synth.hard import HARD, HardCase, build_hard_cases
from bidlens.synth.own import OWN, TRIES, build_own_bid
from bidlens.synth.truth import GroundTruth
from bidlens.synth.world import WORLD, build_world

SAVED = Path(__file__).parent / "web" / "saved"


@dataclass(frozen=True)
class Sample:
    key: str
    title: str
    about: str


SAMPLES = [
    Sample(
        "hard",
        "Twelve tricky bidders",
        "Forged figures, scans, hidden orders to the AI",
    ),
    Sample("tender_1", "Gate valves", "10 bidders, 26-page tender"),
    Sample("tender_2", "Pump sets", "10 bidders, 27-page tender"),
]


@dataclass
class SampleData:
    """The generated files behind the samples. The same seed gives the same files."""

    truth: GroundTruth
    portals: MockPortals
    hard_portals: MockPortals
    traps: dict[str, HardCase]

    @classmethod
    def prepare(
        cls, world: Path = WORLD, hard: Path = HARD, own: Path = OWN
    ) -> "SampleData":
        if not (world / "fake_answers.json").exists():
            build_world(world)
        build_own_bid(own)
        cases, hard_portals = build_hard_cases(hard)
        return cls(
            truth=GroundTruth.load(world),
            portals=MockPortals.from_file(world / "portals.json"),
            hard_portals=hard_portals,
            traps={case.name: case for case in cases},
        )


def tender_file(key: str, world: Path = WORLD) -> Path:
    tender = "tender_1" if key == "hard" else key
    return world / "tenders" / tender / "tender.pdf"


def bidder_folder(key: str, bidder_id: str, world: Path = WORLD, hard=HARD) -> Path:
    if key == "hard":
        return hard / bidder_id
    return world / "tenders" / key / "bidders" / bidder_id


def run_sample(
    key: str, provider: AIProvider, data: SampleData, world: Path = WORLD, **options
) -> TenderRun:
    if key == "hard":
        folders = [case.folder for case in data.traps.values()]
    else:
        home = world / "tenders" / key / "bidders"
        folders = sorted(p for p in home.iterdir() if p.is_dir())
    return run_tender(
        tender_file(key, world),
        folders,
        provider,
        data.hard_portals if key == "hard" else data.portals,
        date.fromisoformat(data.truth.as_of),
        **options,
    )


def load_saved(key: str) -> TenderRun | None:
    path = SAVED / f"{key}.json"
    if not path.exists():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    # A verdict can't be loaded, only calculated. A saved one that differs from the
    # calculation means the file was edited.
    saved = [bidder["report"].pop("verdict") for bidder in data["bidders"]]
    run = TenderRun.model_validate_json(json.dumps(data))
    if saved != [bidder.report.verdict for bidder in run.bidders]:
        raise ValueError(f"{path.name} was changed after it was saved.")
    return run


def run_own_sample(
    provider: AIProvider, as_of: date, world: Path = WORLD, own: Path = OWN
) -> dict[str, OwnBid]:
    tender = read_own_tender(tender_file("tender_1", world), provider)
    return {name: check_own_bid(tender, own / name, provider, as_of) for name in TRIES}


def load_own(name: str) -> OwnBid | None:
    path = SAVED / f"own_{name}.json"
    if not path.exists():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    saved = data["audit"]["report"].pop("verdict")
    bid = OwnBid.model_validate_json(json.dumps(data))
    if saved != bid.audit.report.verdict:
        raise ValueError(f"{path.name} was changed after it was saved.")
    return bid


# --- Where the words are on the sample scans ---
# Reading a scan again only to mark a quote takes many seconds, so it is done once.

SCAN_WORDS = SAVED / "scan_words.json"


def _scan_key(path: Path, page: int) -> str:
    return f"{path.parent.name}/{path.name}, page {page}"


def save_scan_words(world: Path = WORLD, hard: Path = HARD, own: Path = OWN) -> int:
    files = [f for home in (world / "tenders", hard, own) for f in home.rglob("*.pdf")]
    found = {
        _scan_key(path, page): [
            [
                [word.text, [[round(n, 4) for n in xy] for xy in word.corners]]
                for word in line
            ]
            for line in rows(path, page)
        ]
        for path in sorted(files)
        for page in scanned_pages(path)
    }
    lines = (f"{json.dumps(key)}: {json.dumps(found[key])}" for key in found)
    text = "{\n" + ",\n".join(lines) + "\n}\n"
    SCAN_WORDS.write_text(text, encoding="utf-8", newline="\n")
    return len(found)


@cache
def _saved_scan_words() -> dict:
    return json.loads(SCAN_WORDS.read_text(encoding="utf-8"))


def scan_words(path: Path, page: int) -> list[Line] | None:
    """The words of a sample scan, or None if this page isn't one."""
    lines = _saved_scan_words().get(_scan_key(path, page))
    return lines and [[Word(text, corners) for text, corners in line] for line in lines]
