"""Splits a tender into numbered clauses and remembers the page of every line."""

import re
from dataclasses import dataclass, field

from bidlens.pdf_text import MARK

_CLAUSE = re.compile(r"^(\d{1,2}\.\d{1,2})\s+([A-Z].*)$")
_HEADING = re.compile(r"^(Section \d+|Schedule [A-Z]|Annexure [A-Z\d]+):")


@dataclass
class Clause:
    number: str
    title: str
    lines: list[tuple[int, str]] = field(default_factory=list)  # (page, text)

    @property
    def text(self) -> str:
        return " ".join([self.title, *(text for _, text in self.lines)])

    def for_ai(self) -> str:
        """The clause with a page marker wherever the page changes."""
        parts, page = [f"[Clause {self.number}] {self.title}"], None
        for number, text in self.lines:
            if number != page:
                parts.append(f"--- PAGE {number} ---")
                page = number
            parts.append(text)
        return "\n".join(parts)


def split_clauses(pages: list[str]) -> list[Clause]:
    """Schedules have no numbered clauses, so each of their pages is one chunk."""
    clauses: list[Clause] = []
    schedule = ""
    for page, text in enumerate(pages, start=1):
        if schedule:
            clauses.append(Clause(f"{schedule} p.{page}", schedule))
        for line in text.splitlines():
            line = line.strip()
            if not line or line == MARK:
                continue
            heading, start = _HEADING.match(line), _CLAUSE.match(line)
            if heading:
                schedule = "" if heading[1].startswith("Section") else heading[1]
                if clauses and not clauses[-1].lines:
                    clauses.pop()  # the previous schedule ended on the page before
                if schedule:
                    clauses.append(Clause(f"{schedule} p.{page}", line))
            elif start and not schedule:
                clauses.append(Clause(start[1], start[2], [(page, start[2])]))
            elif clauses:
                clauses[-1].lines.append((page, line))
    return clauses
