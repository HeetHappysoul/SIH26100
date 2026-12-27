"""Small pieces of the page that both views use."""

import hashlib
import re
from datetime import datetime
from html import escape
from pathlib import Path

import streamlit as st

from bidlens.checks.parse import show_rupees
from bidlens.page_image import MarkedPage, marked_page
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
    items, last = "", ""
    for item in evidence:
        place = words.source_name(item.source)
        if item.page:
            place += f", page {item.page}"
        # Only words printed in a document are shown as a quotation.
        quote = item.quote if ":" in item.source else f"“{item.quote}”"
        if place != last:  # several quotes from one page share its name
            items += f"<dt>{escape(place)}</dt>"
        items += f"<dd>{escape(quote)}</dd>"
        last = place
    if items:
        st.html(f'<dl class="bl-evidence">{items}</dl>')


Pages = dict[tuple[Path, int], list[str]]


@st.cache_data(show_spinner=False, max_entries=60)
def draw_page(path: Path, number: int, quotes: list[str]) -> MarkedPage:
    return marked_page(path, number, quotes)


def pick(number: int) -> None:
    """Show this finding's page in the document panel."""
    st.session_state.picked = number
    _move_to("panel_viewer")


def forget_pick() -> None:
    st.session_state.picked = None
    st.session_state.move = ("", 0)


def _move_to(key: str) -> None:
    # The count makes a second click on the same finding a new move.
    _, count = st.session_state.get("move", ("", 0))
    st.session_state.move = (key, count + 1)


def finding_box(number: int, chosen: int | None):
    """A bordered box. The one shown in the document panel is marked."""
    on = "_on" if number == chosen else ""
    return st.container(border=True, key=f"finding_{number}{on}")


def chosen_finding(found: list[Pages]) -> int | None:
    """The finding the visitor picked, or else the first one with a page."""
    picked = st.session_state.get("picked")
    if picked is not None and picked < len(found) and found[picked]:
        return picked
    return next((n for n, pages in enumerate(found) if pages), None)


def show_viewer(pages: Pages, number: int) -> None:
    """The document beside the findings, scrolled to the highlighted words."""
    places = list(pages)
    with st.container(border=True, key="panel_viewer"):
        with st.container(key="viewer_back"):
            st.button(
                "Back to the finding",
                icon=":material/arrow_upward:",
                on_click=_move_to,
                args=(f"finding_{number}_on",),
            )
        place = places[0]
        if len(places) > 1:
            names = [_page_name(p) for p in places]
            shown = st.segmented_control(
                "Document",
                range(len(places)),
                default=0,
                format_func=lambda n: plain(names[n]),
                # Another finding has other pages, so it needs its own control.
                key=f"pages_{_short_hash(str(places))}",
                label_visibility="collapsed",
            )
            place = places[shown or 0]
        else:
            text(_page_name(place), "bl-name")
        with st.spinner("Opening the page. A scan takes a few seconds."):
            page = draw_page(*place, pages[place])
        with st.container(key="viewer_page"):
            st.image(page.png, width="stretch")
        text(
            "Marked in yellow: the words this finding relies on."
            if page.marks
            else "BidLens couldn't mark the words on this page. Look for the quote.",
            "bl-muted",
        )
    _scroll(page.marks[0] if page.marks else 0.0, place)


def _short_hash(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()[:12]


def _page_name(place: tuple[Path, int]) -> str:
    path, number = place
    name = "Tender" if path.name == "tender.pdf" else path.stem
    return f"{name}, page {number}"


def _scroll(top: float, place: tuple[Path, int]) -> None:
    """Bring the marked words into sight. On a phone the panel is below the findings,
    so the page itself moves too."""
    target, count = st.session_state.get("move", ("", 0))
    mark = _short_hash(f"{place} {top}")
    # Streamlit runs a script again only when its text changes. So typing a reason
    # does not scroll the document back.
    st.html(
        f"""<script>
        (() => {{ // {mark} {count}
          let tries = 0;
          const run = () => {{
            const pane = document.querySelector(".st-key-viewer_page");
            const image = pane?.querySelector("img");
            if (!image?.complete || !image.naturalHeight) {{
              if (tries++ < 60) setTimeout(run, 100);
              return;
            }}
            pane.scrollTop = {top:.4f} * image.clientHeight - pane.clientHeight / 3;
            if ("{target}" && innerWidth <= 640)
              document.querySelector(".st-key-{target}")?.scrollIntoView();
          }};
          setTimeout(run, 50);
        }})();
        </script>""",
        unsafe_allow_javascript=True,
    )


def go(view: str, bidder_id: str = "") -> None:
    st.session_state.view = view
    st.session_state.bidder_id = bidder_id
    forget_pick()


def day(moment: str) -> str:
    when = datetime.fromisoformat(moment)
    return f"{when.day} {when:%B %Y}"


RULE_FIELDS = (
    "quantity",
    "min_avg_turnover_inr",
    "mse_exempt",
    "startup_exempt",
    "required_docs",
    "check_debarment",
)


def show_rules(rules: TenderRules) -> None:
    minimum = rules.min_avg_turnover_inr
    rows = [
        ("Quantity", str(rules.quantity or "Not stated")),
        (
            f"Minimum average turnover, {rules.turnover_years} years",
            show_rupees(minimum) if minimum else "Not stated",
        ),
        ("MSEs exempt from turnover", _yes(rules.mse_exempt)),
        ("Startups exempt", _yes(rules.startup_exempt)),
        (
            "Required documents",
            ", ".join(words.DOCUMENTS[d] for d in rules.required_docs),
        ),
        ("Debarred bidders ruled out", _yes(rules.check_debarment)),
    ]
    facts(rows)


def show_rule_sources(rules: TenderRules) -> None:
    evidence = [
        Evidence(source="tender", page=source.page, quote=source.quote)
        for name in RULE_FIELDS
        if (source := rules.sources.get(name))
    ]
    show_evidence(evidence)


def _yes(value: bool) -> str:
    return "Yes" if value else "No"
