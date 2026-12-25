"""Turns printed text into comparable values: amounts, dates, years, names."""

import re
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum

from rapidfuzz import fuzz

_UNITS = {
    "CR": 10_000_000,
    "CRORE": 10_000_000,
    "CRORES": 10_000_000,
    "LAKH": 100_000,
    "LAKHS": 100_000,
    "LAC": 100_000,
    "LACS": 100_000,
}
_NUMBER = r"\d[\d,]*(?:\.\d+)?"
_CURRENCY = r"(?:RS\.?|INR|RUPEES|₹)?\s*"
_ENDING = r"(?:\s*RUPEES)?(?:\s*ONLY)?(?:\s*/-)?(?:\s*ONLY)?"
_AMOUNT = re.compile(rf"{_CURRENCY}({_NUMBER})\s*([A-Z]+)?{_ENDING}")
_TWO_PARTS = re.compile(
    rf"{_CURRENCY}(\d+)\s*(?:CR|CRORES?)\s*(?:AND\s*)?(\d\d?)\s*(?:LAKHS?|LACS?){_ENDING}"
)
_SMALL = (
    "ZERO ONE TWO THREE FOUR FIVE SIX SEVEN EIGHT NINE TEN ELEVEN TWELVE THIRTEEN "
    "FOURTEEN FIFTEEN SIXTEEN SEVENTEEN EIGHTEEN NINETEEN"
).split()
_TENS = "TWENTY THIRTY FORTY FIFTY SIXTY SEVENTY EIGHTY NINETY".split()
_IN_WORDS = {word: n for n, word in enumerate(_SMALL)}
_IN_WORDS |= {word: n * 10 for n, word in enumerate(_TENS, start=2)}


def parse_amount(text: str) -> int | None:
    """Whole rupees, or None if the text is unclear.

    A small bare number such as "184" may mean 184 lakh, so it is refused.
    """
    # "1.5 Cr (audited)", or the same amount again in words
    match = re.fullmatch(r"(.*\S)\s*\(([A-Za-z -]+)\)\s*(?:/-)?", text.strip())
    if match:
        again = _amount_in_words(match[2])
        amount = parse_amount(match[1])
        # Figures and words that disagree are unclear. So is "2,50,000 (in lakhs)".
        has_unit = _UNITS.keys() & set(match[2].upper().split())
        return amount if again == amount or not (again or has_unit) else None
    text = " ".join(text.upper().rstrip(". ").split())
    if match := _TWO_PARTS.fullmatch(text):
        return int(match[1]) * _UNITS["CRORE"] + int(match[2]) * _UNITS["LAKH"]
    match = _AMOUNT.fullmatch(text)
    if not match:
        return _amount_in_words(text)
    number, unit = Decimal(match[1].replace(",", "")), match[2]
    if unit in (None, "RUPEES", "ONLY"):
        return int(number) if number >= 100_000 else None
    if unit not in _UNITS:
        return None
    return int(number * _UNITS[unit])


def _amount_in_words(text: str) -> int | None:
    """ "Rupees Two Crore Fifty Lakh only" -> 25000000"""
    words = re.sub(r"[-,]", " ", text.upper()).split()
    total = part = 0
    seen_unit = seen_number = False
    for word in words:
        if word in ("RUPEES", "RS", "RS.", "INR", "ONLY", "AND"):
            continue
        if word in _IN_WORDS:
            part, seen_number = part + _IN_WORDS[word], True
        elif word == "HUNDRED" and part:
            part *= 100
        elif word in _UNITS and part:
            total, part, seen_unit = total + part * _UNITS[word], 0, True
        else:
            return None
    # A leftover such as "two crore fifty" is unclear.
    return total if seen_unit and seen_number and not part else None


def find_amounts(line: str) -> list[str]:
    """Every clear amount of money in a line of text, as printed."""
    pattern = (
        r"(?:Rs\.?|INR|₹)?\s*\d[\d,]*(?:\.\d+)?(?:\s*(?:crores?|cr|lakhs?|lacs?)\b)?"
    )
    found = (text.strip() for text in re.findall(pattern, line, re.IGNORECASE))
    return [text for text in found if parse_amount(text) is not None]


def show_rupees(amount: int) -> str:
    if amount >= 10_000_000:
        return f"Rs. {amount / 10_000_000:.2f} crore"
    return f"Rs. {amount / 100_000:.2f} lakh"


_DATE_FORMATS = ("%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d-%b-%Y", "%d %B %Y", "%Y-%m-%d")


def parse_date(text: str) -> date | None:
    for pattern in _DATE_FORMATS:
        try:
            return datetime.strptime(text.strip(), pattern).date()
        except ValueError:
            continue
    return None


def parse_year(text: str) -> int | None:
    """ "FY 2023-24" -> 2023, the calendar year in which it starts."""
    match = re.search(r"(20\d\d)\s*[-–/]\s*(?:20)?(\d\d)(?!\d)", text)
    if not match or (int(match[1]) + 1) % 100 != int(match[2]):
        return None
    return int(match[1])


def financial_year_of(day: date) -> int:
    """The financial year runs from April to March."""
    return day.year if day.month >= 4 else day.year - 1


# --- Company names ---

_WORDS = {"PVT": "PRIVATE", "LTD": "LIMITED", "&": "AND", "CO": "COMPANY"}
_FORMS = ("PRIVATE LIMITED", "LIMITED LIABILITY PARTNERSHIP", "LIMITED", "LLP")


class NameMatch(StrEnum):
    SAME = "same"
    SIMILAR = "similar"
    OTHER_FORM = "other_form"
    DIFFERENT = "different"


def split_name(name: str) -> tuple[str, str]:
    """ "M/s. Kaveri Pvt. Ltd." -> ("KAVERI", "PRIVATE LIMITED")"""
    text = re.sub(r"^\s*M\s*/\s*S\b", " ", name.upper())
    text = re.sub(r"[^A-Z0-9& ]", " ", text)
    text = " ".join(_WORDS.get(word, word) for word in text.split())
    for form in _FORMS:
        if text.endswith(f" {form}"):
            core = text.removesuffix(form).strip()
            return core, "LLP" if form.endswith("PARTNERSHIP") else form
    return text, ""


def compare_names(a: str, b: str) -> NameMatch:
    """Abbreviations are ignored. The legal form is not: an LLP and a private
    limited company with the same words are two separate legal entities."""
    (core_a, form_a), (core_b, form_b) = split_name(a), split_name(b)
    if core_a == core_b:
        return NameMatch.SAME if form_a == form_b else NameMatch.OTHER_FORM
    if form_a == form_b and fuzz.ratio(core_a, core_b) >= 90:
        return NameMatch.SIMILAR
    return NameMatch.DIFFERENT


def same_address(a: str, b: str) -> bool:
    """Same PIN code, and mostly the same words."""
    pins_a, pins_b = (set(re.findall(r"\b\d{6}\b", text)) for text in (a, b))
    if pins_a and pins_b and not pins_a & pins_b:
        return False
    words_a, words_b = (re.sub(r"[^A-Z0-9]+", " ", t.upper()) for t in (a, b))
    return fuzz.token_set_ratio(words_a, words_b) >= 70
