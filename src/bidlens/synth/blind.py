"""A second blind test: 30 new bidders on 3 new tenders.

The first test split stopped being blind once its mistakes had been fixed. So the code
was frozen first (tag benchmark-freeze-2). After that, a separate AI agent that was not
shown BidLens's code wrote the wording in blind_wording.json. The figures, and the mix
of planted cases, were fixed in this file before the freeze.
"""

import json
from pathlib import Path

from .companies import LAKH
from .tenders import GST, PAN, TURNOVER, TenderSpec
from .truth import GroundTruth
from .world import PLAN, build_world

BLIND = Path("data/blind")
SEED = 26102
WORDING = Path(__file__).parent / "blind_wording.json"

_FACTS = [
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
# The same mix of planted cases as the first test split.
_PLANS = {
    "tender_6": PLAN["tender_3"],
    "tender_7": PLAN["tender_4"],
    "tender_8": PLAN["tender_5"],
}


def build_blind_world(out: Path = BLIND) -> GroundTruth:
    wording = json.loads(WORDING.read_text(encoding="utf-8"))
    specs = [
        TenderSpec(split="test", **facts, **wording["tenders"][facts["tender_id"]])
        for facts in _FACTS
    ]
    return build_world(out, SEED, specs, _PLANS, wording["labels"])
