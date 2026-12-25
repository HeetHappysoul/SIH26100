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
