"""Text of a PDF, page by page. Text PDFs only: scans are out of scope."""

import re
from pathlib import Path

from pypdf import PdfReader
from pypdf.errors import PyPdfError

MARK = "SYNTHETIC SPECIMEN - NOT A REAL DOCUMENT"


class UnreadablePDF(Exception):
    pass


def read_pages(path: Path, max_pages: int = 200) -> list[str]:
    try:
        pages = PdfReader(path).pages
        if len(pages) > max_pages:
            raise UnreadablePDF(f"{path.name} has more than {max_pages} pages")
        return [page.extract_text() for page in pages]
    except (PyPdfError, OSError, ValueError, KeyError) as error:
        raise UnreadablePDF(f"{path.name} can't be read as a PDF") from error


def squash(text: str) -> str:
    """Drop case and all spacing, because PDF text breaks lines unpredictably."""
    return "".join(text.split()).casefold()


def quote_on_page(quote: str, page: int, pages: list[str]) -> bool:
    if not quote.strip() or not 1 <= page <= len(pages):
        return False
    return squash(quote) in squash(pages[page - 1])


def find_spans(needle: str, page: str) -> list[tuple[int, int]]:
    """Every place where the page prints the text, ignoring case and spacing."""
    letters = [(c, i) for i, char in enumerate(page) for c in squash(char)]
    text, wanted = "".join(c for c, _ in letters), squash(needle)
    spans, at = [], text.find(wanted) if wanted else -1
    while at >= 0:
        spans.append((letters[at][1], letters[at + len(wanted) - 1][1] + 1))
        at = text.find(wanted, at + 1)
    return spans


def quote_covering(value: str, quote: str, page: str) -> str | None:
    """Lengthens a quote that stops too early: in the middle of a value that runs onto
    a second line, or at the label just before it. Both must be printed on the page
    with nothing between them, and the new quote is the page's own text. Otherwise the
    answer is None."""
    for quote_start, quote_end in find_spans(quote, page):
        for start, end in find_spans(value, page):
            overlap = start < quote_end and quote_start < end
            next_to = quote_end <= start and not page[quote_end:start].strip(" \n:")
            if overlap or next_to:
                return page[min(start, quote_start) : max(end, quote_end)]
    return None


def _cuts_a_number_or_word(text: str, at: int) -> bool:
    """Would splitting the text here break a number, an ID or a word?"""
    before, after = text[:at], text[at:]
    if re.search(r"\d\Z", before) and re.match(r"[.,]?\d", after):
        return True
    if re.search(r"\d[.,]\Z", before) and re.match(r"\d", after):
        return True
    return bool(re.search(r"[A-Za-z]\Z", before) and re.match(r"[A-Za-z]", after))


def states(value: str, quote: str) -> bool:
    """Does the quote print this value, whole?

    Part of a number is a different number: 84,00,000 is not in 1,84,00,000, and
    15.0 is not 1.50. Text without digits only has to match letter by letter.
    """
    if not re.search(r"\d", value):
        plain = [re.sub(r"[^a-z]", "", text.casefold()) for text in (value, quote)]
        return bool(plain[0]) and plain[0] in plain[1]
    return any(
        not _cuts_a_number_or_word(quote, start)
        and not _cuts_a_number_or_word(quote, end)
        for start, end in find_spans(value, quote)
    )
