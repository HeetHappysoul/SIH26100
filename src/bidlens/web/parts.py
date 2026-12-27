"""Small pieces of the page that both views use."""

import re
from datetime import datetime
from html import escape
from pathlib import Path

import streamlit as st

from bidlens.checks.parse import show_rupees
from bidlens.page_image import page_with_highlight
from bidlens.schemas import Evidence, TenderRules
from bidlens.web import words


def text(value: str, style: str = "") -> None:
    """Text from documents is shown as text. It can never become markup."""
    st.html(f'<p class="{style}">{escape(value)}</p>')


def plain(value: str) -> str:
    """For messages and labels, which would otherwise read Markdown in the text."""
    return re.sub(r"([\\`*_{}\[\]()#+!|<>~$:])", r"\\\1", value)


def facts(rows: list[tuple[str, str]]) -> None:
    items = "".join(f"<dt>{escape(a)}</dt><dd>{escape(b)}</dd>" for a, b in rows)
    st.html(f'<dl class="bl-facts">{items}</dl>')


def show_evidence(evidence: list[Evidence]) -> None:
    items = ""
    for item in evidence:
        place = words.source_name(item.source)
        if item.page:
            place += f", page {item.page}"
        # Only words printed in a document are shown as a quotation.
        quote = item.quote if ":" in item.source else f"“{item.quote}”"
        items += f"<dt>{escape(place)}</dt><dd>{escape(quote)}</dd>"
    if items:
        st.html(f'<dl class="bl-evidence">{items}</dl>')


@st.dialog("The proof, highlighted", width="large")
def show_pages(pages: dict[tuple[Path, int], list[str]]) -> None:
    for (path, number), quotes in pages.items():
        name = "Tender" if path.name == "tender.pdf" else path.name
        st.image(
            page_with_highlight(path, number, quotes),
            caption=f"{name}, page {number}",
            width="stretch",
        )


def go(view: str, bidder_id: str = "") -> None:
    st.session_state.view = view
    st.session_state.bidder_id = bidder_id


def day(moment: str) -> str:
    when = datetime.fromisoformat(moment)
    return f"{when.day} {when:%B %Y}"


def show_rules(rules: TenderRules) -> None:
    minimum = rules.min_avg_turnover_inr
    rows = [
        ("Quantity", str(rules.quantity or "Not stated"), "quantity"),
        (
            f"Minimum average turnover, {rules.turnover_years} years",
            show_rupees(minimum) if minimum else "Not stated",
            "min_avg_turnover_inr",
        ),
        ("MSEs exempt from turnover", _yes(rules.mse_exempt), "mse_exempt"),
        ("Startups exempt", _yes(rules.startup_exempt), "startup_exempt"),
        (
            "Required documents",
            ", ".join(words.DOCUMENTS[d] for d in rules.required_docs),
            "required_docs",
        ),
        ("Debarred bidders ruled out", _yes(rules.check_debarment), "check_debarment"),
    ]
    facts([(label, value) for label, value, _ in rows])
    evidence = [
        Evidence(source="tender", page=source.page, quote=source.quote)
        for _, _, name in rows
        if (source := rules.sources.get(name))
    ]
    show_evidence(evidence)


def _yes(value: bool) -> str:
    return "Yes" if value else "No"
