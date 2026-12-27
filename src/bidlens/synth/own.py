"""One invented company getting its bid ready, for the sample in the bidder's view.

First try:  no PAN card, and last year's turnover certificate with a mistyped PAN.
Second try: both put right. Its two addresses still differ, because it has two sites.
"""

import json
import shutil
from pathlib import Path
from random import Random

from bidlens.portals import PortalData
from bidlens.reading.extract import files_id, load_files
from bidlens.schemas import BidderFolder, DocType

from .certificates import Facts, brochure, render
from .companies import LAKH, CompanyFactory
from .fake_answers import folder_answer
from .tenders import SPECS
from .world import make_draft

OWN = Path("data/own")
TRIES = ("first", "second")
_MARKER = ".bidlens-generated"
_NAMES = {
    DocType.GST_CERTIFICATE: "GST certificate.pdf",
    DocType.PAN_CARD: "PAN card.pdf",
    DocType.UDYAM_CERTIFICATE: "Udyam certificate.pdf",
    DocType.TURNOVER_CERTIFICATE: "Turnover certificate.pdf",
}
_EXTRA = "Company brochure.pdf"


def build_own_bid(out: Path = OWN) -> None:
    """Writes both tries, and what the fake AI answers about them."""
    if out.exists():
        if not (out / _MARKER).exists():
            raise SystemExit(f"{out} was not made by BidLens, so I won't replace it.")
        shutil.rmtree(out)
    out.mkdir(parents=True)
    (out / _MARKER).touch()
    factory = CompanyFactory(Random("own:companies"))
    draft = make_draft(factory, PortalData(), SPECS[0], Random("own:draft"))
    facts = draft.facts
    facts.udyam_address = factory.make(150 * LAKH).address
    right = (facts.turnover, facts.turnover_pan)
    facts.turnover = {
        year: amount - 10 * LAKH
        for year, amount in zip(
            ("2022-23", "2023-24", "2024-25"), facts.turnover.values(), strict=True
        )
    }
    pan = facts.turnover_pan
    facts.turnover_pan = pan[:7] + str((int(pan[7]) + 4) % 10) + pan[8:]
    first = _write(facts, draft.company.name, out / "first", without=DocType.PAN_CARD)
    facts.turnover, facts.turnover_pan = right
    second = _write(facts, draft.company.name, out / "second")
    _write_fake_answers(out, {"first": first, "second": second})


def _write(
    facts: Facts, name: str, folder: Path, without: DocType | None = None
) -> BidderFolder:
    folder.mkdir()
    documents = []
    for doc_type, file in _NAMES.items():
        if doc_type == without:
            continue
        # The same seed both times, so a paper that didn't change is the same file.
        made = render(doc_type, facts, Random(f"own:{doc_type}"))
        (folder / file).write_bytes(made.pdf)
        documents.append(made.document.model_copy(update={"source_file": file}))
    (folder / _EXTRA).write_bytes(brochure(name, Random("own:brochure")))
    documents.sort(key=lambda doc: doc.source_file)
    return BidderFolder(
        bidder_id=folder.name,
        bidder_name=name,
        documents=documents,
        unrecognised_files=[_EXTRA],
    )


def _write_fake_answers(out: Path, folders: dict[str, BidderFolder]) -> None:
    """So the sample files can be uploaded, and tested, without a real AI. They stay
    here, because the 50 practice companies must come out the same every time."""
    answers = {
        files_id(load_files(out / name)[0]): folder_answer(folder)
        for name, folder in folders.items()
    }
    text = json.dumps({"extract": answers}, indent=1)
    (out / "fake_answers.json").write_text(text, encoding="utf-8", newline="\n")
