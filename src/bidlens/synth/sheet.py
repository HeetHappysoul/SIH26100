"""A small PDF writer that remembers where it printed each value.

That memory becomes the answer key, so the key can't drift from the PDFs.
"""

from datetime import UTC, date, datetime
from random import Random

from fpdf import FPDF

from bidlens.pdf_text import MARK
from bidlens.schemas import Extracted

_FIXED_TIME = datetime(2026, 12, 1, tzinfo=UTC)  # same input, same bytes


class Sheet(FPDF):
    def __init__(
        self,
        rng: Random,
        body_size: int = 10,
        other_labels: dict[str, str] | None = None,
    ):
        super().__init__(format="A4")
        self.rng = rng
        self.other_labels = other_labels or {}
        self.body_size = body_size
        self.font_name = rng.choice(["Helvetica", "Times"])
        self.found: dict[str, Extracted] = {}
        self.set_creation_date(_FIXED_TIME)
        self.set_margins(18, 16)
        self.set_auto_page_break(True, 18)
        self.add_page()

    def _mark(self) -> None:
        self.set_font("Helvetica", "B", 12)
        self.set_text_color(190, 30, 30)
        self.cell(0, 6, MARK, align="C", new_x="LMARGIN", new_y="NEXT")
        self.set_text_color(0, 0, 0)

    def header(self) -> None:
        self._mark()
        self.ln(4)

    def footer(self) -> None:
        self.set_y(-14)
        self._mark()

    def body_font(self, bold: bool = False) -> None:
        self.set_font(self.font_name, "B" if bold else "", self.body_size)

    def title_line(self, text: str) -> None:
        self.set_font(self.font_name, "B", self.body_size + 4)
        self.multi_cell(0, 8, text, align="C", new_x="LMARGIN", new_y="NEXT")
        self.ln(2)

    def remember(self, key: str | None, value: str, quote: str) -> None:
        if key:
            self.found[key] = Extracted(value=value, page=self.page_no(), quote=quote)

    def line_of(self, text: str, key: str | None = None, value: str = "") -> None:
        """A sentence or line. `value` is the part of it that matters."""
        self.body_font()
        self.multi_cell(0, 6.2, text, align="L", new_x="LMARGIN", new_y="NEXT")
        self.remember(key, value, text)

    def pair(self, label: str, value: str, key: str | None, style: str) -> None:
        if label in self.other_labels and self.rng.random() < 0.5:
            label = self.other_labels[label]
        if style == "table":
            self.keep_together(8)
            self.body_font(bold=True)
            self.cell(80, 8, label, border=1)
            self.body_font()
            self.multi_cell(
                0, 8, value, border=1, align="L", new_x="LMARGIN", new_y="NEXT"
            )
            self.remember(key, value, f"{label} {value}")
        elif style == "stacked":
            self.keep_together(14)
            self.body_font(bold=True)
            self.cell(0, 6, label.upper(), new_x="LMARGIN", new_y="NEXT")
            self.body_font()
            self.multi_cell(0, 6, value, new_x="LMARGIN", new_y="NEXT")
            self.ln(1.5)
            self.remember(key, value, f"{label.upper()} {value}")
        else:
            self.keep_together(8)
            self.line_of(f"{label}: {value}", key, value)

    def row(self, cells: list[str], widths: list[int], bold: bool = False) -> None:
        self.keep_together(8)
        self.body_font(bold)
        for text, width in zip(cells, widths, strict=True):
            self.cell(width, 8, text, border=1)
        self.ln(8)

    def keep_together(self, height: float) -> None:
        """Start a new page first if a value would otherwise split across two."""
        if self.will_page_break(height * 2):
            self.add_page()

    def to_bytes(self) -> bytes:
        return bytes(self.output())


def group_indian(amount: int) -> str:
    """18400000 -> 1,84,00,000"""
    text = str(amount)
    head, tail = text[:-3], text[-3:]
    parts = []
    while head:
        parts.insert(0, head[-2:])
        head = head[:-2]
    return ",".join([*parts, tail])


def show_amount(amount: int, style: str) -> str:
    if style == "crore":
        return f"Rs. {amount / 10_000_000:.2f} Cr"
    if style == "lakh":
        return f"{amount / 100_000:g} Lakh"
    if style == "grouped":
        return f"INR {group_indian(amount)}"
    return str(amount)


AMOUNT_STYLES = ("crore", "lakh", "grouped", "plain")


def show_date(value: date, style: str) -> str:
    if style == "slash":
        return value.strftime("%d/%m/%Y")
    if style == "month":
        return value.strftime("%d-%b-%Y")
    if style == "long":
        return f"{value.day} {value.strftime('%B %Y')}"
    return value.strftime("%d.%m.%Y")


DATE_STYLES = ("slash", "month", "long", "dot")
