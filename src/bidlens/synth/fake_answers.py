"""Turns the answer key into replies for the fake AI, in the shape a real AI uses."""

import json
import re
from pathlib import Path

from bidlens.checks.parse import parse_amount
from bidlens.pdf_text import read_pages
from bidlens.reading.answers import FIELDS
from bidlens.reading.extract import files_id, load_files
from bidlens.schemas import BidderFolder, TenderRules, TurnoverCertificate

from .truth import GroundTruth


def _folder_answer(folder: BidderFolder) -> dict:
    documents: list[dict] = [
        {"file": name, "doc_type": "other"} for name in folder.unrecognised_files
    ]
    for doc in folder.documents:
        fields = []
        for name in FIELDS[doc.doc_type]:
            field = getattr(doc, name)
            if field.found:
                fields.append({"name": name, **field.model_dump()})
        answer = {
            "file": doc.source_file,
            "doc_type": doc.doc_type.value,
            "fields": fields,
        }
        if isinstance(doc, TurnoverCertificate):
            answer["turnover_rows"] = [
                {
                    "financial_year": row.financial_year.value,
                    "amount": row.amount.value,
                    "page": row.amount.page,
                    "quote": row.amount.quote,
                }
                for row in doc.turnover_by_year
            ]
        documents.append(answer)
    return {"documents": documents}


def _printed_amount(rules: TenderRules) -> str:
    """The minimum as the tender prints it, such as "Rs. 1.50 Crore"."""
    quote = rules.sources["min_avg_turnover_inr"].quote
    amounts = r"(?:Rs\. |INR )?\d[\d,.]*\d(?: Crore| Lakh)?"
    for match in re.finditer(amounts, quote, re.IGNORECASE):
        if parse_amount(match[0]) == rules.min_avg_turnover_inr:
            return match[0]
    raise ValueError(f"no amount in: {quote}")


def _tender_answer(rules: TenderRules) -> dict:
    values = {
        "bid_number": rules.bid_number,
        "item": rules.item,
        "quantity": str(rules.quantity),
        "min_avg_turnover_inr": _printed_amount(rules),
        "turnover_years": str(rules.turnover_years),
        "mse_exempt": "yes" if rules.mse_exempt else "no",
        "startup_exempt": "yes" if rules.startup_exempt else "no",
        "required_docs": ", ".join(rules.required_docs),
        "check_debarment": "yes" if rules.check_debarment else "no",
    }
    answers = []
    for name, value in values.items():
        source = rules.sources.get(name, rules.sources["min_avg_turnover_inr"])
        evidence = [{"page": source.page, "quote": source.quote}]
        answers.append({"name": name, "value": value, "evidence": evidence})
    return {"rules": answers}


def write_fake_answers(world: Path, truth: GroundTruth) -> None:
    answers: dict[str, dict[str, dict]] = {"extract": {}, "tender_rules": {}}
    homes = {
        b.bidder_id: world / "tenders" / b.tender_id / "bidders" / b.bidder_id
        for b in truth.bidders
    }
    injected = truth.adversarial
    homes[injected.bidder_id] = world / "adversarial" / injected.bidder_id
    for bidder in [*truth.bidders, injected]:
        files, _ = load_files(homes[bidder.bidder_id])
        answers["extract"][files_id(files)] = _folder_answer(bidder.folder)
    for tender in truth.tenders:
        pages = read_pages(world / "tenders" / tender.tender_id / "tender.pdf")
        key = files_id({"tender.pdf": pages})
        answers["tender_rules"][key] = _tender_answer(tender.rules)
    text = json.dumps(answers, indent=1)
    (world / "fake_answers.json").write_text(text, encoding="utf-8", newline="\n")
