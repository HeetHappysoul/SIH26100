"""Blind tests 2 and 3: each has 30 new bidders on 3 new tenders.

A test stops being blind once its mistakes have been fixed. So for each new one the code
was frozen first (tags benchmark-freeze-2 and -3). After that, a separate AI agent that
was not shown BidLens's code wrote the wording file. The figures, the mix of planted
cases and the choice of scanned bidders were fixed in this file before the freeze.

In test 3, four bidders of each tender send scans instead of text PDFs. The agent also
chose how poor each tender's scanner is, within SCANNER_LIMITS.
"""

import json
from dataclasses import dataclass
from pathlib import Path
from random import Random

from .companies import LAKH
from .scanner import Look, scan_pdf
from .tenders import GST, PAN, TURNOVER, TenderSpec
from .truth import GroundTruth
from .world import PLAN, build_world

BLIND = {2: Path("data/blind"), 3: Path("data/blind_3")}
HERE = Path(__file__).parent
# From a normal office scanner to a rough one, but still readable for a person.
SCANNER_LIMITS = {
    "dpi": (120, 200),
    "tilt": (0.3, 2.0),
    "blur": (0.3, 0.8),
    "noise": (4, 18),
    "paper": (225, 250),
    "ink": (20, 60),
    "quality": (40, 80),
}

_FACTS_2 = [
    {
        "tender_id": "tender_6",
        "bid_number": "GEM/2026/B/7200006",
        "quantity": 320,
        "min_turnover": 420 * LAKH,
        "mse_exempt": True,
        "startup_exempt": True,
        "required": [GST, PAN, TURNOVER],
        "amends": "startup_exempt",
    },
    {
        "tender_id": "tender_7",
        "bid_number": "GEM/2026/B/7200007",
        "quantity": 1500,
        "min_turnover": 95 * LAKH,
        "mse_exempt": True,
        "startup_exempt": False,
        "required": [GST, PAN, TURNOVER],
        "amends": "mse_exempt",
    },
    {
        "tender_id": "tender_8",
        "bid_number": "GEM/2026/B/7200008",
        "quantity": 60,
        "min_turnover": 275 * LAKH,
        "mse_exempt": False,
        "startup_exempt": False,
        "required": [GST, PAN, TURNOVER],
        "amends": "min_avg_turnover_inr",
    },
]
_FACTS_3 = [
    {
        "tender_id": "tender_9",
        "bid_number": "GEM/2026/B/7300009",
        "quantity": 45,
        "min_turnover": 640 * LAKH,
        "mse_exempt": False,
        "startup_exempt": False,
        "required": [GST, PAN, TURNOVER],
        "amends": "min_avg_turnover_inr",
    },
    {
        "tender_id": "tender_10",
        "bid_number": "GEM/2026/B/7300010",
        "quantity": 2200,
        "min_turnover": 135 * LAKH,
        "mse_exempt": True,
        "startup_exempt": False,
        "required": [GST, PAN, TURNOVER],
        "amends": "mse_exempt",
    },
    {
        "tender_id": "tender_11",
        "bid_number": "GEM/2026/B/7300011",
        "quantity": 18,
        "min_turnover": 310 * LAKH,
        "mse_exempt": True,
        "startup_exempt": True,
        "required": [GST, PAN, TURNOVER],
        "amends": "startup_exempt",
    },
]


@dataclass(frozen=True)
class BlindTest:
    seed: int
    facts: list[dict]
    # Which tender of the first test each one copies its mix of planted cases from.
    same_mix_as: dict[str, str]
    wording: Path
    scanned_per_tender: int = 0


TESTS = {
    2: BlindTest(
        seed=26102,
        facts=_FACTS_2,
        same_mix_as={
            "tender_6": "tender_3",
            "tender_7": "tender_4",
            "tender_8": "tender_5",
        },
        wording=HERE / "blind_wording.json",
    ),
    3: BlindTest(
        seed=26103,
        facts=_FACTS_3,
        same_mix_as={
            "tender_9": "tender_5",
            "tender_10": "tender_4",
            "tender_11": "tender_3",
        },
        wording=HERE / "blind_wording_3.json",
        scanned_per_tender=4,
    ),
}


def build_blind_world(
    number: int = 2, out: Path | None = None, wording: dict | None = None
) -> GroundTruth:
    test, out = TESTS[number], out or BLIND[number]
    wording = wording or json.loads(test.wording.read_text(encoding="utf-8"))
    specs = [
        TenderSpec(split="test", **facts, **wording["tenders"][facts["tender_id"]])
        for facts in test.facts
    ]
    plans = {new: PLAN[old] for new, old in test.same_mix_as.items()}
    truth = build_world(out, test.seed, specs, plans, wording["labels"])
    if test.scanned_per_tender:
        for tender_id, look in wording["scanners"].items():
            _scan_some(out / "tenders" / tender_id / "bidders", test, Look(**look))
    return truth


def _scan_some(bidders: Path, test: BlindTest, look: Look) -> None:
    """Replace every PDF of a few bidders with a scan. The answer key stays the same."""
    rng = Random(f"{test.seed}:{bidders.parent.name}:scans")
    folders = sorted(bidders.iterdir())
    for folder in rng.sample(folders, test.scanned_per_tender):
        for path in sorted(folder.glob("*.pdf")):
            path.write_bytes(scan_pdf(path.read_bytes(), rng, look))
