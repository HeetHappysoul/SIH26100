"""Text of a PDF, page by page. Text PDFs only: scans are out of scope."""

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


def _spans(needle: str, page: str) -> list[tuple[int, int]]:
    """Every place where the page prints the text, ignoring case and spacing."""
    letters = [(c, i) for i, char in enumerate(page) for c in squash(char)]
    text, wanted = "".join(c for c, _ in letters), squash(needle)
    spans, at = [], text.find(wanted) if wanted else -1
    while at >= 0:
        spans.append((letters[at][1], letters[at + len(wanted) - 1][1] + 1))
        at = text.find(wanted, at + 1)
    return spans


def quote_covering(value: str, quote: str, page: str) -> str | None:
    """Lengthens a quote that stops in the middle of the value, as happens when a
    value runs onto a second line. Both must be printed on the page and overlap, and
    the new quote is the page's own text. Otherwise the answer is None."""
    for quote_start, quote_end in _spans(quote, page):
        for start, end in _spans(value, page):
            if start < quote_end and quote_start < end:
                return page[min(start, quote_start) : max(end, quote_end)]
    return None
