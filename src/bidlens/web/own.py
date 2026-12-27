"""The bidder's view: one company checks its own papers, fixes them, checks again."""

import tempfile
import zipfile
from datetime import date
from html import escape
from io import BytesIO
from pathlib import Path

import streamlit as st

from bidlens.ai import AIError, get_provider
from bidlens.own_bid import OwnBid, OwnTender, check_own_bid, read_own_tender
from bidlens.pdf_text import UnreadablePDF
from bidlens.samples import load_own, run_own_sample, tender_file
from bidlens.schemas import Evidence, Status
from bidlens.settings import load_settings
from bidlens.synth.own import TRIES
from bidlens.todo import (
    FORGERY,
    HEADINGS,
    LIMITS,
    Kind,
    Step,
    as_text,
    compare,
    steps_for,
    summary,
)
from bidlens.uploads import MAX_PAPERS, BadUpload, check_pdf, save_papers
from bidlens.web import words
from bidlens.web.parts import (
    Pages,
    chosen_finding,
    day,
    facts,
    finding_box,
    forget_pick,
    pick,
    plain,
    rule_rows,
    rule_sources,
    show_evidence,
    show_viewer,
    text,
)

CLOSING = date(2026, 12, 1)
RUN_IT = "https://github.com/HeetHappysoul/SIH26100#try-it-in-two-minutes"


def own_screen(world: Path, own: Path) -> None:
    st.title("Check your own bid")
    checks: list[OwnBid] = st.session_state.get("own_checks", [])
    if checks:
        show_result(checks, world, own)
    else:
        start(world, own)


def _keep(bid: OwnBid, source: str) -> None:
    st.session_state.own_checks = [*st.session_state.get("own_checks", []), bid]
    st.session_state.own_source = source
    forget_pick()


def _start_over() -> None:
    st.session_state.own_checks = []
    forget_pick()


# --- Before the first check ---


def start(world: Path, own: Path) -> None:
    text(
        "See what is missing or wrong in your papers before the buyer does.", "bl-lead"
    )
    sample, papers = st.columns(2, gap="medium")
    with sample, st.container(border=True, key="panel_own_sample"):
        st.subheader("See how it works")
        text(
            "The sample is an invented company bidding for gate valves. Some of its "
            "papers aren't ready."
        )
        if st.button("Check the sample bid", type="primary"):
            open_sample(TRIES[0], world, own)
    with papers, st.container(border=True, key="panel_own_papers"):
        st.subheader("Check your own papers")
        own_papers(world, own)


def own_papers(world: Path, own: Path) -> None:
    if load_settings().uploads != "on":
        text(
            "This public demo takes no files. To check your own papers, run BidLens on "
            "your computer."
        )
        st.link_button("How to run it", RUN_IT, icon=":material/code:")
        return
    if load_settings().ai == "fake":
        st.info(
            "No live AI is connected, so BidLens can read only the sample papers. "
            "Download and unzip them to see how an upload works.",
            icon=":material/info:",
        )
    st.download_button(
        "Sample tender and papers (ZIP)",
        sample_papers(world, own),
        "bidlens-sample-bid.zip",
        icon=":material/download:",
    )
    upload_form(None, world, own)


def open_sample(name: str, world: Path, own: Path) -> None:
    """A saved result from real Gemini, or fixed answers if there is none yet."""
    bid = load_own(name)
    if bid is None:
        settings = load_settings().model_copy(update={"ai": "fake"})
        provider = get_provider(settings, world, own=own)
        bid = run_own_sample(provider, CLOSING, world, own)[name]
    _keep(bid, name)
    st.rerun()


@st.cache_data(show_spinner=False)
def sample_papers(world: Path, own: Path) -> bytes:
    buffer = BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.write(tender_file("tender_1", world), "tender.pdf")
        for name in TRIES:
            for path in sorted((own / name).glob("*.pdf")):
                archive.write(path, f"{name} try/{path.name}")
    return buffer.getvalue()


def upload_form(tender: OwnTender | None, world: Path, own: Path) -> None:
    """The tender is asked for once. After that only its rules are kept."""
    number = len(st.session_state.get("own_checks", []))
    if load_settings().ai != "fake":
        st.warning(
            "Use made-up papers only. Google may use content sent to its free tier to "
            "improve its products.",
            icon=":material/warning:",
        )
    # A new key each time, so the form doesn't offer files that are already deleted.
    with st.form(f"own_{number}", border=False):
        pdf = None
        if tender is None:
            pdf = st.file_uploader("The tender (PDF, up to 10 MB)", type="pdf")
        papers = st.file_uploader(
            f"All your papers for this bid (up to {MAX_PAPERS} PDFs)",
            type="pdf",
            accept_multiple_files=True,
        )
        known = st.session_state.own_checks[-1].as_of if number else CLOSING
        as_of = st.date_input("Bid closing date", known)
        label = "Check again" if tender else "Check my papers"
        sent = st.form_submit_button(label, type="primary" if tender else "secondary")
    text(
        "Your files are deleted as soon as the check finishes. The list stays until "
        "you close this page.",
        "bl-muted",
    )
    if not sent:
        return
    if not papers or (tender is None and pdf is None):
        need = "your papers" if tender else "the tender and your papers"
        st.error(f"Add {need} first.", icon=":material/error:")
        return
    try:
        with st.spinner("Reading your papers. A scan takes a few seconds a page."):
            run_upload(pdf, papers, tender, as_of, world, own)
    except (BadUpload, AIError, UnreadablePDF) as error:
        st.error(plain(str(error)), icon=":material/error:")
    else:
        st.rerun()


def run_upload(
    pdf, papers, tender: OwnTender | None, as_of: date, world: Path, own: Path
) -> None:
    # Nothing copied out of these files may stay on the disk either.
    provider = get_provider(load_settings(), world, remember=False, own=own)
    # Everything uploaded is deleted when this block ends, even after an error.
    with tempfile.TemporaryDirectory(prefix="bidlens-") as temporary:
        home = Path(temporary)
        given = [(paper.name, paper.getvalue()) for paper in papers]
        folder = save_papers(given, home / "papers")
        if tender is None:
            check_pdf(pdf.getvalue(), pdf.name)
            (home / "tender.pdf").write_bytes(pdf.getvalue())
            tender = read_own_tender(home / "tender.pdf", provider)
        bid = check_own_bid(tender, folder, provider, as_of)
    _keep(bid, "upload")


# --- The list ---


def show_result(checks: list[OwnBid], world: Path, own: Path) -> None:
    bid, steps = checks[-1], steps_for(checks[-1])
    rules = bid.tender.reading.rules
    st.header(summary(steps))
    st.html(
        f'<p class="bl-line">{escape(rules.item)}. Bid {escape(rules.bid_number)}.</p>'
        f'<p class="bl-muted">{escape(_read_by(bid))}</p>'
    )
    # The order they are listed in, so a step's number is its place on the page.
    steps = [step for kind in HEADINGS for step in steps if step.kind == kind]
    found = [pages_behind(step.evidence, world, own) for step in steps]
    chosen = chosen_finding(found)
    todo, side = st.columns([5, 6], gap="medium")
    with todo:
        if len(checks) > 1:
            show_progress(steps_for(checks[-2]), steps)
        show_list(bid, steps, found, chosen)
    with todo if chosen is not None else side:
        check_again(checks, world, own)
    if chosen is not None:
        with side:
            show_viewer(found[chosen], chosen)


def show_list(
    bid: OwnBid, steps: list[Step], found: list[Pages], chosen: int | None
) -> None:
    number = 0
    for kind, heading in HEADINGS.items():
        listed = [step for step in steps if step.kind == kind]
        if not listed:
            continue
        st.subheader(f"{heading} ({len(listed)})")
        if kind == Kind.FIX:
            text(FORGERY, "bl-muted")
        for step in listed:
            show_step(step, number, found[number], chosen)
            number += 1
    show_mentions(bid)
    with st.expander("What BidLens found in order"):
        show_passed(bid)
    with st.expander("Rules read from this tender"):
        facts(rule_rows(bid.tender.reading.rules))
        show_evidence(rule_sources(bid.tender.reading.rules))
    text(LIMITS, "bl-muted")
    with st.container(horizontal=True):
        st.download_button(
            "Download this list",
            as_text(bid, steps),
            "bidlens-to-do.txt",
            "text/plain",
            icon=":material/download:",
        )
        st.button("Start over", on_click=_start_over, icon=":material/restart_alt:")


def _read_by(bid: OwnBid) -> str:
    if bid.ai_model == "fixed-answers":
        return f"Checked on {day(bid.created)} with fixed sample answers, not an AI."
    saved = "" if st.session_state.own_source == "upload" else "Saved result: "
    who = f"{saved}read by {bid.ai_model} on {day(bid.created)}."
    return who[0].upper() + who[1:]


def show_progress(before: list[Step], now: list[Step]) -> None:
    progress = compare(before, now)
    with st.container(border=True, key="panel_progress"):
        st.html("<strong>Since your last check</strong>")
        if not progress.gone and not progress.new:
            text("Nothing on the list has changed.")
        for title in progress.gone:
            st.markdown(f":material/check_circle: Off the list: {plain(title)}")
        for title in progress.new:
            st.markdown(f":material/add_circle: New: {plain(title)}")


def show_step(step: Step, number: int, pages: Pages, chosen: int | None) -> None:
    with finding_box(number, chosen):
        st.html(
            f"<strong>{escape(step.title)}</strong>"
            f'<p class="bl-line">{escape(step.found)}</p>'
            f'<p class="bl-do">{escape(step.do)}</p>'
        )
        show_evidence(step.evidence)
        with st.container(horizontal=True):
            if step.link:
                st.link_button(
                    "Open the portal", step.link, icon=":material/open_in_new:"
                )
            if pages:
                st.button(
                    "See it in the document",
                    key=f"own_page_{number}",
                    icon=":material/description:",
                    on_click=pick,
                    args=(number,),
                )


def pages_behind(evidence: list[Evidence], world: Path, own: Path) -> Pages:
    """Uploads are deleted, so only the sample's pages can still be shown."""
    source = st.session_state.own_source
    pages: Pages = {}
    if source == "upload":
        return pages
    for item in evidence:
        if ":" in item.source or not item.page:
            continue
        paper = own / source / item.source
        path = tender_file("tender_1", world) if item.source == "tender" else paper
        if path.exists():
            pages.setdefault((path, item.page), []).append(item.quote)
    return pages


def show_mentions(bid: OwnBid) -> None:
    mentions = bid.tender.mentions
    if not mentions:
        return
    with st.expander(f"The tender also mentions ({len(mentions)})"):
        text(
            "BidLens can't check these. Read each part of the tender and decide "
            "whether you need it. There may be others."
        )
        for mention in mentions:
            st.html(f"<strong>{escape(mention.paper)}</strong>")
            show_evidence(
                [Evidence(source="tender", page=mention.page, quote=mention.quote)]
            )


def show_passed(bid: OwnBid) -> None:
    good = [c for c in bid.audit.report.checks if c.status == Status.PASS]
    if not good:
        text("Nothing yet.")
        return
    facts([(words.CHECKS.get(c.check_id, "Check"), c.message) for c in good])


# --- Checking again ---


def check_again(checks: list[OwnBid], world: Path, own: Path) -> None:
    source = st.session_state.own_source
    if source == TRIES[0]:
        with st.container(border=True, key="panel_again"):
            st.subheader("Fixed something?")
            text(
                "In the sample, the company adds its PAN card and gets a new turnover "
                "certificate from its accountant."
            )
            if st.button("Check the corrected papers", type="primary"):
                open_sample(TRIES[1], world, own)
    elif source == "upload" and load_settings().uploads == "on":
        with st.container(border=True, key="panel_again"):
            st.subheader("Fixed something?")
            text(
                "Add all your papers again, with the corrected ones. BidLens deleted "
                "the earlier files, but it remembers the tender's rules."
            )
            upload_form(checks[-1].tender, world, own)
