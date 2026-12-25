"""The officer's web page. Start it with: python -m bidlens web"""

import itertools
import logging
import re
import tempfile
import uuid
import zipfile
from datetime import date, datetime
from html import escape
from io import BytesIO
from pathlib import Path

import streamlit as st

from bidlens.agent.flow import AuditRecord
from bidlens.ai import AIError, get_provider
from bidlens.checks.parse import show_rupees
from bidlens.decisions import Choice, DecisionLog, audit_file
from bidlens.page_image import page_with_highlight
from bidlens.pdf_text import UnreadablePDF
from bidlens.samples import (
    SAMPLES,
    SampleData,
    bidder_folder,
    load_saved,
    run_sample,
    tender_file,
)
from bidlens.schemas import CheckResult, Evidence, Verdict
from bidlens.service import TenderRun, run_tender
from bidlens.settings import load_settings
from bidlens.synth.hard import HARD
from bidlens.synth.world import WORLD
from bidlens.uploads import (
    MAX_BIDDERS,
    BadUpload,
    check_pdf,
    unpack_bidders,
)
from bidlens.web import words

LOG_PATH = Path("var/bidlens.db")
REPO = "https://github.com/HeetHappysoul/SIH26100"
STYLE = """
<style>
  .block-container { max-width: 1080px; padding-top: 3.5rem; }
  .stButton button, .stDownloadButton button, .stFormSubmitButton button,
  [data-testid="stFileUploader"] section button { min-height: 44px; }
  .stForm .stRadio [role="radiogroup"] label { min-height: 44px; align-items: center; }
  .bl-lead { font-size: 1.125rem; line-height: 1.6; color: #34414F;
    max-width: 62ch; margin: 0; }
  .bl-muted { color: #465361; margin: 0; }
  .bl-name { font-weight: 600; margin: 0; overflow-wrap: anywhere; }
  .bl-evidence { border-left: 3px solid #CBD3DB; padding: 0 0 0 .875rem;
    margin: .75rem 0 0; }
  .bl-evidence dt { font-size: .9375rem; color: #465361; margin: 0; }
  .bl-evidence dd { margin: .125rem 0 .75rem; overflow-wrap: anywhere; }
  .bl-evidence dd:last-child { margin-bottom: 0; }
  .bl-facts { display: grid; margin: 0; gap: .25rem 1.5rem;
    grid-template-columns: max-content 1fr; }
  .bl-facts dt { color: #465361; }
  .bl-facts dd { margin: 0; font-weight: 500; overflow-wrap: anywhere; }
  .bl-reason { margin: .125rem 0 0; }
  [class*="st-key-row_"] { border-top: 1px solid #CBD3DB; padding: 1rem 0 .5rem; }
  [data-testid="stCaptionContainer"], [data-testid="stCaptionContainer"] p,
  [data-testid="stWidgetLabel"] p { color: #465361; opacity: 1; }
  @media (max-width: 640px) {
    .bl-facts { grid-template-columns: 1fr; gap: 0; }
    .bl-facts dd { margin-bottom: .625rem; }
  }
</style>
"""


# --- Setup shared by every visitor ---


@st.cache_resource(show_spinner="Preparing the sample data")
def sample_data() -> SampleData:
    return SampleData.prepare(WORLD, HARD)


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


def text(value: str, style: str = "") -> None:
    """Text from documents is shown as text. It can never become markup."""
    st.html(f'<p class="{style}">{escape(value)}</p>')


def plain(value: str) -> str:
    """For messages and labels, which would otherwise read Markdown in the text."""
    return re.sub(r"([\\`*_{}\[\]()#+!|<>~$:])", r"\\\1", value)


def verdict_badge(verdict: Verdict) -> None:
    label, icon, colour = words.VERDICTS[verdict]
    st.badge(label, icon=icon, color=colour)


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


def show_check(check: CheckResult, bidder_id: str, number: int) -> None:
    with st.container(border=True):
        st.html(f"<strong>{escape(words.CHECKS.get(check.check_id, 'Check'))}</strong>")
        text(check.message)
        show_evidence(check.evidence)
        pages = pages_behind(check.evidence, bidder_id)
        if pages and st.button(
            "See it in the document",
            key=f"page_{number}",
            icon=":material/description:",
        ):
            show_pages(pages)


def pages_behind(
    evidence: list[Evidence], bidder_id: str
) -> dict[tuple[Path, int], list[str]]:
    """The document pages that prove a check. Uploads are deleted, so only samples
    can still be shown."""
    source, pages = st.session_state.source, {}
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


def start_at_top(screen: str) -> None:
    """Streamlit keeps the old scroll position when the screen changes."""
    if st.session_state.get("last_screen") == screen:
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
    provider = get_provider(load_settings(), WORLD)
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
    st.title("BidLens")
    text(
        "Checks each bidder's documents against the tender and shows the proof for "
        "every flag. The officer makes the decision.",
        "bl-lead",
    )
    saved = {sample.key: load_saved(sample.key) for sample in SAMPLES}
    # The fixed answers don't cover the tricky bidders, so those need a saved run.
    shown = {s.key: s for s in SAMPLES if saved[s.key] or s.key != "hard"}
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
            f"The documents were read by {run.ai_model} on {_day(run.created)}, and "
            "the results were saved, so they open at once."
        )
    else:
        note += (
            "Sample results use fixed answers, not a live AI, so they don't show how "
            "accurate BidLens is."
        )
    text(note, "bl-muted")
    st.link_button("Code and test results on GitHub", REPO, icon=":material/code:")
    if load_settings().uploads == "on":
        st.divider()
        upload_form()


def _day(moment: str) -> str:
    when = datetime.fromisoformat(moment)
    return f"{when.day} {when:%B %Y}"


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
        return f"Checked on {_day(run.created)} with fixed sample answers, not an AI."
    kind = "Saved result" if st.session_state.source != "upload" else "Result"
    return f"{kind}: read by {run.ai_model} on {_day(run.created)}."


def results_screen() -> None:
    run: TenderRun = st.session_state.run
    rules = run.tender.rules
    decided = decision_log().of_run(st.session_state.run_id)
    st.button(
        "Check another tender",
        icon=":material/arrow_back:",
        on_click=go,
        args=("home",),
    )
    st.title("Bidders")
    text(f"{rules.item}. Bid {rules.bid_number}.", "bl-lead")
    text(run_label(run), "bl-muted")
    for problem in run.tender.problems:
        st.warning(
            f"Check the tender yourself. {plain(problem)}", icon=":material/warning:"
        )

    counts = {v: sum(a.report.verdict == v for a in run.bidders) for v in words.ORDER}
    names = {v: f"{words.VERDICTS[v][0]} ({counts[v]})" for v in words.ORDER}
    only = st.segmented_control(
        "Show",
        [v for v in words.ORDER if counts[v]],
        format_func=names.get,
        selection_mode="multi",
        help="Choose one or more. With none chosen, every bidder is shown.",
    )

    with st.expander("Rules read from this tender"):
        show_rules(run)

    order = sorted(
        run.bidders,
        key=lambda a: (words.ORDER.index(a.report.verdict), a.bidder_id),
    )
    for place, audit in enumerate(order, start=1):
        if only and audit.report.verdict not in only:
            continue
        bidder_row(place, audit, decided.get(audit.bidder_id, []))
    st.divider()
    st.download_button(
        "Download the audit record (JSON)",
        audit_file(run, st.session_state.run_id, decided),
        f"bidlens-{rules.bid_number.replace('/', '-')}.json",
        "application/json",
        icon=":material/download:",
    )


def bidder_row(place: int, audit: AuditRecord, decisions: list) -> None:
    with st.container(key=f"row_{place}"):
        left, right = st.columns([7, 2], vertical_alignment="center")
        with left, st.container(gap="xsmall"):
            with st.container(horizontal=True, vertical_alignment="center"):
                verdict_badge(audit.report.verdict)
                text(words.count_text(words.flag_count(audit)), "bl-muted")
            name = escape(audit.reading.folder.bidder_name)
            lines = f'<p class="bl-name">{name}</p>'
            lines += f'<p class="bl-reason">{escape(words.headline(audit))}</p>'
            if decisions:
                choice = escape(decisions[-1].choice)
                lines += f'<p class="bl-muted">Your decision: {choice}</p>'
            st.html(lines)
        with right:
            # The number keeps each button's name different for screen readers.
            st.button(
                f"Open bidder {place}",
                key=f"open_{place}",
                width="stretch",
                on_click=go,
                args=("bidder", audit.bidder_id),
            )


def show_rules(run: TenderRun) -> None:
    rules = run.tender.rules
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


def bidder_screen() -> None:
    run: TenderRun = st.session_state.run
    audit = next(
        (a for a in run.bidders if a.bidder_id == st.session_state.bidder_id), None
    )
    if audit is None:
        go("results")
        st.rerun()
    st.button(
        "All bidders", icon=":material/arrow_back:", on_click=go, args=("results",)
    )
    text_title = escape(audit.reading.folder.bidder_name)
    st.html(f"<h1>{text_title}</h1>")
    verdict_badge(audit.report.verdict)
    if st.session_state.source == "hard":
        trap = sample_data().traps[audit.bidder_id].trap
        st.info(plain(f"The trap: {trap}"), icon=":material/visibility:")
    if audit.reading.error:
        st.error(plain(audit.reading.error), icon=":material/error:")
    checks, decision = st.columns([5, 3], gap="large")
    with checks:
        show_checks(audit)
        show_background(audit)
    with decision:
        decision_form(audit)


def show_checks(audit: AuditRecord) -> None:
    numbers = itertools.count()
    groups = words.split_checks(audit.report.checks)
    sections = [
        ("problems", "Problems"),
        ("unclear", "Needs a closer look"),
        ("notes", "Notes"),
    ]
    for name, title in sections:
        if groups[name]:
            st.subheader(f"{title} ({len(groups[name])})")
            for check in groups[name]:
                show_check(check, audit.bidder_id, next(numbers))
    if not any(groups[name] for name, _ in sections):
        text("Every check passed. The proof is below.", "bl-lead")
    if groups["passed"]:
        with st.expander(f"Passed checks ({len(groups['passed'])})"):
            for check in groups["passed"]:
                show_check(check, audit.bidder_id, next(numbers))
    if groups["skipped"]:
        with st.expander(f"Checks that didn't apply ({len(groups['skipped'])})"):
            for check in groups["skipped"]:
                show_check(check, audit.bidder_id, next(numbers))


def show_background(audit: AuditRecord) -> None:
    reading, found = audit.reading, audit.investigation
    with st.expander("Files and how they were read"):
        rows = [
            (d.source_file, f"{words.DOCUMENTS[d.doc_type]}, {d.page_count} page(s)")
            for d in reading.folder.documents
        ]
        rows += [
            (n, "Not a document BidLens checks")
            for n in reading.folder.unrecognised_files
        ]
        rows += [(n, "Could not be read") for n in reading.unreadable_files]
        rows += [
            (n, "Scan, read with OCR. Compare the marked words with the picture.")
            for n in reading.scanned_files
        ]
        facts(rows)
        for item in reading.rejected:
            text(
                f"BidLens discarded a value for {item.field} in {item.file}: "
                f"{item.reason}.",
                "bl-muted",
            )
    if found:
        with st.expander(f"Extra lookups ({len(found.lookups)})"):
            text(found.conclusion)
            facts(
                [
                    (
                        f"Registry: {e.argument}"
                        if e.tool == "registry"
                        else f"{e.tool}: {e.argument}",
                        e.outcome,
                    )
                    for e in found.lookups
                ]
            )


def decision_form(audit: AuditRecord) -> None:
    log, run_id = decision_log(), st.session_state.run_id
    st.subheader("Your decision")
    past = log.of_run(run_id).get(audit.bidder_id, [])
    for entry in past:
        with st.container(border=True):
            st.html(f"<strong>{escape(entry.choice)}</strong>")
            text(entry.reason)
            by = f" by {entry.recorded_by}" if entry.recorded_by else ""
            when = datetime.fromisoformat(entry.created)
            text(f"Recorded{by} on {when:%d %b %Y, %H:%M} UTC", "bl-muted")
    if past:
        text("A new decision is added below the earlier one. Nothing is erased.")
    demo = load_settings().demo == "on"
    if demo:
        text(
            "This is a public demo. Please don't type personal details. Decisions are "
            "erased when the demo restarts.",
            "bl-muted",
        )
    with st.form(f"decision_{audit.bidder_id}", clear_on_submit=False):
        choice = st.radio("Decision", list(Choice), index=None)
        reason = st.text_area(
            "Reason", help="An auditor may read this later.", max_chars=1000
        )
        name = ""
        if not demo:
            name = st.text_input("Your name or initials (optional)", max_chars=60)
        sent = st.form_submit_button("Record decision", type="primary")
    if sent:
        try:
            log.record(run_id, audit, choice, reason, name)
        except ValueError as error:
            st.error(plain(str(error)), icon=":material/error:")
        else:
            st.toast("Decision recorded.", icon=":material/check_circle:")
            st.rerun()


def main() -> None:
    st.set_page_config(page_title="BidLens", page_icon=":material/fact_check:")
    st.html(STYLE)
    with st.container(horizontal=True):
        st.badge("Synthetic data", icon=":material/science:", color="gray")
        st.badge("Mock portals", icon=":material/lan:", color="gray")
    view = st.session_state.get("view", "home")
    start_at_top(f"{view} {st.session_state.get('bidder_id', '')}")
    if view == "home" or "run" not in st.session_state:
        home_screen()
    elif view == "results":
        results_screen()
    else:
        bidder_screen()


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
