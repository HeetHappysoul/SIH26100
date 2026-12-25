"""Extraction with regular expressions only: the bar the AI has to beat.

It knows every label used in the development split. The test split also has labels it
has never seen, as real documents would.
"""

import re

from .answers import DocumentAnswer, FieldAnswer, FolderAnswer, TurnoverRowAnswer
from .extract import Files

# Checked in this order against the first page.
_TYPES = [
    ("udyam_certificate", r"udyam"),
    ("gst_certificate", r"goods and services tax|gst registration"),
    ("turnover_certificate", r"turnover"),
    ("pan_card", r"permanent account number|pan card"),
]
_LABELS = {
    "gst_certificate": {
        "gstin": r"registration number|gstin|gst identification no",
        "legal_name": r"legal name",
        "trade_name": r"trade name, if any",
        "constitution": r"constitution of business",
        "address": r"address of principal place of business",
        "date_of_liability": r"date of liability",
        "valid_to": r"valid until",
        "registration_type": r"type of registration",
    },
    "pan_card": {
        "pan": r"permanent account number|pan",
        "name": r"name",
        "date_of_incorporation": r"date of (?:incorporation / )?formation",
    },
    "udyam_certificate": {
        "udyam_number": r"udyam registration number",
        "enterprise_name": r"name of enterprise",
        "major_activity": r"major activity",
        "address": r"official address of enterprise",
        "date_of_registration": r"date of udyam registration",
    },
    "turnover_certificate": {
        "company_name": r"name of the entity",
        "pan": r"pan",
        "udin": r"udin",
        "date_of_issue": r"date of issue",
    },
}
_VALUES = {
    "gstin": r"\d{2}\w{13}",
    "pan": r"[A-Za-z]{5}\d{4}[A-Za-z]",
    "address": r"\S.*(?:\n.*)?\d{6}",  # may run on to a second line, up to the PIN
}
_YEAR = r"20\d\d-\d\d"
_ROW = re.compile(
    rf"^.*?(?P<year>{_YEAR}).*?(?P<amount>(?:Rs\.?|INR)?\s*\d[\d,.]*\d"
    r"(?:\s*(?:Cr|Crore|Lakh|Lakhs))?).*$",
    re.IGNORECASE | re.MULTILINE,
)


def read_with_regex(files: Files) -> FolderAnswer:
    return FolderAnswer(documents=[_read(name, pages) for name, pages in files.items()])


def _read(name: str, pages: list[str]) -> DocumentAnswer:
    first = pages[0].lower()
    doc_type = next((t for t, words in _TYPES if re.search(words, first)), "other")
    answer = DocumentAnswer(file=name, doc_type=doc_type)
    for number, text in enumerate(pages, start=1):
        for field, label in _LABELS.get(doc_type, {}).items():
            value = _VALUES.get(field, r"\S.*")
            pattern = rf"^[ \t]*(?:{label})[ \t]*[:\s][ \t]*({value})$"
            match = re.search(pattern, text, re.IGNORECASE | re.MULTILINE)
            if match and field not in {f.name for f in answer.fields}:
                _add(answer, field, match[1], number, match[0])
        if doc_type == "udyam_certificate":
            match = re.search(rf"^({_YEAR})\s+(Micro|Small|Medium)$", text, re.M)
            if match:
                _add(answer, "classification_year", match[1], number, match[0])
                _add(answer, "enterprise_type", match[2], number, match[0])
            match = re.search(r"^(\d{5}) \D.*$", text, re.M)
            if match:
                _add(answer, "nic_code", match[1], number, match[0])
        if doc_type == "turnover_certificate":
            _read_turnover(answer, text, number)
    return answer


def _read_turnover(answer: DocumentAnswer, text: str, page: int) -> None:
    for pattern, field in (
        (r"turnover of (.+?) from", "company_name"),
        (r"holds PAN (\w+)", "pan"),
        (r"CA (.+?), Membership", "ca_name"),
        (r"Membership No\. (\d+)", "ca_membership_no"),
    ):
        match = re.search(pattern, text)
        if match and field not in {f.name for f in answer.fields}:
            _add(answer, field, match[1], page, match[0])
    for row in _ROW.finditer(text):
        answer.turnover_rows.append(
            TurnoverRowAnswer(
                financial_year=row["year"],
                amount=row["amount"].strip(),
                page=page,
                quote=row[0],
            )
        )


def _add(answer: DocumentAnswer, name: str, value: str, page: int, quote: str) -> None:
    answer.fields.append(
        FieldAnswer(name=name, value=value.strip(), page=page, quote=quote)
    )
