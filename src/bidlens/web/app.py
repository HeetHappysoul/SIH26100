"""The web page. Start it with: python -m bidlens web

This file holds the officer's view. The bidder's own check is in own.py.
"""

import base64
import logging
import tempfile
import uuid
import zipfile
from datetime import date
from io import BytesIO
from pathlib import Path

import streamlit as st

from bidlens.ai import AIError, get_provider
from bidlens.decisions import Choice, DecisionLog, audit_file
from bidlens.page_image import crop_to_marks
from bidlens.pdf_text import UnreadablePDF
from bidlens.samples import (
    SAMPLES,
    SampleData,
    bidder_folder,
    load_saved,
    run_sample,
    tender_file,
)
from bidlens.schemas import Evidence, Verdict
from bidlens.service import TenderRun, run_tender
from bidlens.settings import load_settings
from bidlens.synth.hard import HARD
from bidlens.synth.own import OWN
from bidlens.synth.world import WORLD
from bidlens.uploads import (
    MAX_BIDDERS,
    BadUpload,
    check_pdf,
    unpack_bidders,
)
from bidlens.web import review, words
from bidlens.web.own import own_screen
from bidlens.web.parts import (
    Pages,
    day,
    draw_page,
    go,
    plain,
    text,
)
from bidlens.web.style import STYLE

EXAMPLE = "false_correction"  # the bidder shown on the first screen
LOG_PATH = Path("var/bidlens.db")
REPO = "https://github.com/HeetHappysoul/SIH26100"

# --- Setup shared by every visitor ---


@st.cache_resource(show_spinner="Preparing the sample data")
def sample_data() -> SampleData:
    return SampleData.prepare(WORLD, HARD, OWN)


@st.cache_resource
def decision_log() -> DecisionLog:
    return DecisionLog(LOG_PATH)


@st.cache_data(show_spinner=False)
def sample_zip(tender_id: str) -> bytes:
    buffer = BytesIO()
    home = WORLD / "tenders" / tender_id / "bidders"
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(home.rglob("*.pdf")):
            archive.write(path, path.relative_to(home).as_posix())
    return buffer.getvalue()


# --- Small display helpers ---


def verdict_badge(verdict: Verdict) -> None:
    label, icon, colour = words.VERDICTS[verdict]
    st.badge(label, icon=icon, color=colour)


def pages_behind(evidence: list[Evidence], bidder_id: str, source: str) -> Pages:
    """The document pages that prove a check. Uploads are deleted, so only samples
    can still be shown."""
    pages: Pages = {}
    if source == "upload":
        return pages
    for item in evidence:
        if ":" in item.source or not item.page:
            continue  # a portal's answer has no page
        folder = bidder_folder(source, bidder_id, WORLD, HARD)
        path = (
            tender_file(source, WORLD)
            if item.source == "tender"
            else folder / item.source
        )
        if path.exists():
            pages.setdefault((path, item.page), []).append(item.quote)
    return pages


def start_at_top(screen: str) -> None:
    """Streamlit keeps the old scroll position when the screen changes.

    Something is always drawn here. If this place were sometimes missing, everything
    below would move up, and Streamlit would rebuild the review screen and lose what
    the officer was typing.
    """
    if st.session_state.get("last_screen") == screen:
        st.empty()
        return
    st.session_state.last_screen = screen
    # The comment makes each script new, so the browser runs it again.
    st.html(
        "<script>document.querySelector('[data-testid=\"stMain\"]')"
        f"?.scrollTo(0, 0); // {uuid.uuid4().hex}\n</script>",
        unsafe_allow_javascript=True,
    )


# --- Running a check ---


def start_run(run: TenderRun, source: str) -> None:
    st.session_state.run = run
    st.session_state.run_id = uuid.uuid4().hex
    st.session_state.source = source
    st.session_state.chosen = st.session_state.saved = None
    go("results")


def show_progress():
    bar = st.progress(0.0, "Reading the tender. A scan takes a few seconds a page.")

    def move(done: int, total: int) -> None:
        bar.progress(done / total, f"Checked {done} of {total} bidders")
        if done == total:
            bar.empty()

    return move


def open_sample(key: str) -> None:
    """A saved result from real Gemini, or fixed answers if there is none yet."""
    run = load_saved(key)
    if run is None:
        settings = load_settings().model_copy(update={"ai": "fake"})
        provider = get_provider(settings, WORLD)
        run = run_sample(
            key, provider, sample_data(), WORLD, on_progress=show_progress()
        )
    start_run(run, key)


def run_upload(tender, bidders, as_of: date) -> None:
    provider = get_provider(load_settings(), WORLD, remember=False)
    tender_data = tender.getvalue()
    check_pdf(tender_data, tender.name)
    # Everything uploaded is deleted when this block ends, even after an error.
    with tempfile.TemporaryDirectory(prefix="bidlens-") as temporary:
        home = Path(temporary)
        (home / "tender.pdf").write_bytes(tender_data)
        folders = unpack_bidders(bidders.getvalue(), home / "bidders")
        run = run_tender(
            home / "tender.pdf",
            folders,
            provider,
            sample_data().portals,
            as_of,
            on_progress=show_progress(),
        )
    start_run(run, "upload")


# --- Screens ---


def home_screen() -> None:
    sample_data()
    saved = {sample.key: load_saved(sample.key) for sample in SAMPLES}
    start, example = st.columns([6, 5], gap="large")
    with start:
        st.title("Check every bidder against the tender")
        text(
            "BidLens reads each bidder's documents and shows the proof for every flag. "
            "The officer makes the decision.",
            "bl-lead",
        )
        sample_form(saved)
    with example:
        show_example(saved["hard"])
    if load_settings().uploads == "on":
        st.divider()
        upload_form()


def sample_form(saved: dict[str, TenderRun | None]) -> None:
    # The fixed answers don't cover the tricky bidders, so those need a saved run.
    shown = {s.key: s for s in SAMPLES if saved[s.key] or s.key != "hard"}
    with st.container(border=True, key="panel_sample"):
        choice = st.radio(
            "Sample tender",
            list(shown),
            format_func=lambda key: shown[key].title,
            captions=[sample.about for sample in shown.values()],
        )
        if st.button("Try with sample tender", type="primary"):
            try:
                open_sample(choice)
            except AIError as error:
                st.error(plain(str(error)), icon=":material/error:")
            else:
                st.rerun()
    note = "The companies, documents and government portals are all invented. "
    if run := saved[choice]:
        note += (
            f"The documents were read by {run.ai_model} on {day(run.created)}, and "
            "the results were saved, so they open at once."
        )
    else:
        note += (
            "Sample results use fixed answers, not a live AI, so they don't show how "
            "accurate BidLens is."
        )
    text(note, "bl-muted")


def show_example(run: TenderRun | None) -> None:
    """One real finding from the saved sample, with the strip of the page behind it."""
    audit = next((a for a in run.bidders if a.bidder_id == EXAMPLE), None) if run else 0
    if not audit:
        return
    check = words.main_check(audit)
    pages = pages_behind(check.evidence, EXAMPLE, "hard") if check else {}
    place = next((p for p in pages if p[0] != tender_file("hard", WORLD)), None)
    if place is None:
        return
    with st.container(border=True, key="panel_example"):
        text("A finding from the first sample", "bl-muted")
        verdict_badge(audit.report.verdict)
        text(audit.reading.folder.bidder_name, "bl-name")
        text(check.message)
        strip = base64.b64encode(crop_to_marks(draw_page(*place, pages[place])))
        st.html(
            '<img class="bl-crop" alt="The certificate, with the words behind this '
            f'finding marked in yellow" src="data:image/png;base64,{strip.decode()}">'
        )


def upload_form() -> None:
    settings = load_settings()
    st.subheader("Check your own files")
    if settings.ai == "fake":
        st.info(
            "No live AI is connected, so BidLens can read only the sample files. "
            "Download them below to see how an upload works.",
            icon=":material/info:",
        )
    else:
        st.warning(
            "Use synthetic files only. Google may use content sent to its free tier to "
            "improve its products. The portals here are mock ones, so real companies "
            "will show as not found.",
            icon=":material/warning:",
        )
    with st.container(horizontal=True):
        pdf = tender_file("tender_1", WORLD)
        st.download_button(
            "Sample tender (PDF)", pdf.read_bytes(), "tender.pdf", key="get_tender"
        )
        st.download_button(
            "Sample bidders (ZIP)",
            sample_zip("tender_1"),
            "bidders.zip",
            key="get_bidders",
        )
    with st.form("upload", border=False):
        tender = st.file_uploader("Tender (PDF, up to 10 MB)", type="pdf")
        bidders = st.file_uploader(
            f"Bidders (ZIP, up to 25 MB and {MAX_BIDDERS} bidders)",
            type="zip",
            help="Put each bidder's PDFs in their own folder, then zip the folders.",
        )
        as_of = st.date_input("Bid closing date", date(2026, 12, 1))
        sent = st.form_submit_button("Check these bidders")
    text(
        "Uploaded files are deleted as soon as the check finishes. The results stay "
        "until you close this page.",
        "bl-muted",
    )
    if not sent:
        return
    if not tender or not bidders:
        st.error("Add both a tender PDF and a bidder ZIP.", icon=":material/error:")
        return
    try:
        run_upload(tender, bidders, as_of)
    except (BadUpload, AIError, UnreadablePDF) as error:
        st.error(plain(str(error)), icon=":material/error:")
    else:
        st.rerun()


def run_label(run: TenderRun) -> str:
    if run.ai_model == "fixed-answers":
        return f"Checked on {day(run.created)} with fixed sample answers, not an AI."
    kind = "Saved result" if st.session_state.source != "upload" else "Result"
    return f"{kind}: read by {run.ai_model} on {day(run.created)}."


def review_screen() -> None:
    """The grid, or the workbench once a bidder is open."""
    run: TenderRun = st.session_state.run
    source, run_id = st.session_state.source, st.session_state.run_id
    decided = decision_log().of_run(run_id)
    pages = {
        audit.bidder_id: [
            pages_behind(check.evidence, audit.bidder_id, source)
            for _, check in review.ordered_checks(audit)
        ]
        for audit in run.bidders
    }
    traps = sample_data().traps if source == "hard" else {}
    bidders = [
        review.bidder_data(
            audit,
            pages[audit.bidder_id],
            decided.get(audit.bidder_id, []),
            traps[audit.bidder_id].trap if traps else "",
        )
        for audit in review.in_order(run)
    ]
    chosen = review.valid_choice(st.session_state.get("chosen"), run, pages)

    def act() -> None:
        sent = st.session_state.review_screen.action or {}
        kind = sent.get("kind")
        if kind == "home":
            go("home")
        elif kind == "grid":
            go("results")
        elif kind == "open" and (place := review.valid_choice(sent, run, pages)):
            st.session_state.view = "bidder"
            st.session_state.chosen = place
        elif kind == "record":
            save_decision(sent, run)

    picture = None
    if chosen and st.session_state.view == "bidder":
        found = pages[chosen["bidder"]][chosen["finding"]]
        picture = review.page_picture(chosen, found)
    review.draw(
        {
            "run": run_id,
            "chosen": chosen if st.session_state.view == "bidder" else None,
            "tender": review.tender_data(run, run_label(run)),
            "columns": check_columns(run),
            "bidders": bidders,
            "page": picture,
            "choices": list(Choice),
            "saved": st.session_state.get("saved"),
            "demo": load_settings().demo == "on",
            "uploaded": source == "upload",
        },
        act,
    )
    if st.session_state.view == "results":
        with st.container(key="download"):
            st.download_button(
                "Download the audit record (JSON)",
                audit_file(run, run_id, decision_log()),
                f"bidlens-{run.tender.rules.bid_number.replace('/', '-')}.json",
                "application/json",
                icon=":material/download:",
            )


def check_columns(run: TenderRun) -> list[tuple[str, str]]:
    """The checks that were made for at least one bidder."""
    used = {check.check_id for a in run.bidders for check in a.report.checks}
    return [(key, name) for key, name in words.CHECKS.items() if key in used]


def save_decision(sent: dict, run: TenderRun) -> None:
    demo, message = load_settings().demo == "on", ""
    try:
        review.record(sent, run, st.session_state.run_id, decision_log(), demo)
    except ValueError as error:
        message = str(error)
    number = (st.session_state.get("saved") or {}).get("number", 0) + 1
    st.session_state.saved = {
        "number": number,
        "bidder": sent.get("bidder"),
        "error": message,
    }


def top_bar(view: str) -> None:
    demo = "_demo" if load_settings().demo == "on" else ""
    with st.container(
        horizontal=True, vertical_alignment="center", key=f"topbar{demo}"
    ):
        with st.container(key="brand", width="content"):
            st.html('<p class="bl-brand">Bid<span>Lens</span></p>')
        own = view == "own"
        for label, target, on in [
            ("Review bidders", "home", not own),
            ("Check my own bid", "own", own),
        ]:
            with st.container(key="nav_on" if on else "nav_off", width="content"):
                st.button(label, type="tertiary", on_click=go, args=(target,))
        st.space("stretch")
        with st.container(key="topbar_marks", horizontal=True, width="content"):
            st.badge("Synthetic data", icon=":material/science:", color="gray")
            if not own:  # that view asks no portal at all
                st.badge("Mock portals", icon=":material/lan:", color="gray")


def footer() -> None:
    with st.container(key="footer", horizontal=True, vertical_alignment="center"):
        text(
            "Every company and document here is invented. BidLens never approves or "
            "rejects a bidder.",
            "bl-muted",
        )
        st.space("stretch")
        st.link_button(
            "Code and test results on GitHub",
            REPO,
            icon=":material/code:",
            type="tertiary",
        )


def screen_slot(view: str):
    """A place on the page for this screen, with every other screen's place emptied.

    Otherwise Streamlit leaves the old screen up while a slow page loads.
    """
    chosen = None
    for place in ("home", "own", "review"):
        if place == view:
            chosen = st.container()
        else:
            st.empty()
    return chosen


def main() -> None:
    st.set_page_config(
        page_title="BidLens", page_icon=":material/fact_check:", layout="wide"
    )
    st.html(STYLE)
    view = st.session_state.get("view", "home")
    if view in ("results", "bidder"):
        view = "review" if "run" in st.session_state else "home"
    top_bar(view)
    checks = len(st.session_state.get("own_checks", []))
    start_at_top(f"{st.session_state.get('view')} {checks}")
    with screen_slot(view):
        if view == "own":
            sample_data()
            own_screen(WORLD, OWN)
        elif view == "home":
            home_screen()
        else:
            review_screen()
    if st.session_state.get("view") != "bidder":  # the workbench fills the window
        footer()


def run_page() -> None:
    try:
        main()
    except Exception:  # the visitor gets a clear message, the log gets the details
        logging.getLogger(__name__).exception("The page failed")
        st.error(
            "Something went wrong and nothing was saved. Reload the page to start "
            "again.",
            icon=":material/error:",
        )


if __name__ == "__main__":
    run_page()
