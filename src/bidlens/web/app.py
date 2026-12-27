"""The web page. Start it with: python -m bidlens web

This file holds the officer's view. The bidder's own check is in own.py.
"""

import base64
import logging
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
from bidlens.schemas import CheckResult, Evidence, Verdict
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
from bidlens.web import words
from bidlens.web.own import own_screen
from bidlens.web.parts import (
    Pages,
    chosen_finding,
    day,
    draw_page,
    facts,
    finding_box,
    go,
    pick,
    plain,
    show_evidence,
    show_rule_sources,
    show_rules,
    show_viewer,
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


def show_check(
    check: CheckResult, pages: Pages, number: int, chosen: int | None
) -> None:
    with finding_box(number, chosen):
        st.html(f"<strong>{escape(words.CHECKS.get(check.check_id, 'Check'))}</strong>")
        text(check.message)
        show_evidence(check.evidence)
        if pages:
            st.button(
                "See it in the document",
                key=f"page_{number}",
                icon=":material/description:",
                on_click=pick,
                args=(number,),
            )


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


def in_order(run: TenderRun) -> list[AuditRecord]:
    """The bidders with problems first."""
    return sorted(
        run.bidders,
        key=lambda a: (words.ORDER.index(a.report.verdict), a.bidder_id),
    )


def results_screen() -> None:
    run: TenderRun = st.session_state.run
    rules = run.tender.rules
    decided = decision_log().of_run(st.session_state.run_id)
    st.button(
        "Check another tender",
        icon=":material/arrow_back:",
        type="tertiary",
        on_click=go,
        args=("home",),
    )
    st.html(f"<h1>{escape(rules.item)}</h1>")
    text(f"Bid {rules.bid_number}. {run_label(run)}", "bl-muted")
    for problem in run.tender.problems:
        st.warning(
            f"Check the tender yourself. {plain(problem)}", icon=":material/warning:"
        )

    table, side = st.columns([7, 3], gap="medium")
    with table:
        counts = {
            v: sum(a.report.verdict == v for a in run.bidders) for v in words.ORDER
        }
        names = {v: f"{words.VERDICTS[v][0]} ({counts[v]})" for v in words.ORDER}
        only = st.segmented_control(
            "Show",
            [v for v in words.ORDER if counts[v]],
            format_func=names.get,
            selection_mode="multi",
            help="Choose one or more. With none chosen, every bidder is shown.",
        )
        with st.container(border=True, key="panel_table"):
            st.html(
                '<div class="bl-head" aria-hidden="true"><span>Bidder</span>'
                "<span>Main finding</span><span>Result</span><span></span></div>"
            )
            for place, audit in enumerate(in_order(run), start=1):
                if not only or audit.report.verdict in only:
                    bidder_row(place, audit, decided.get(audit.bidder_id, []))
    with side:
        with st.container(border=True, key="panel_progress"):
            done, total = len(decided), len(run.bidders)
            st.subheader("Your decisions")
            st.progress(done / total, f"{done} of {total} bidders decided")
            st.download_button(
                "Download the audit record (JSON)",
                audit_file(run, st.session_state.run_id, decided),
                f"bidlens-{rules.bid_number.replace('/', '-')}.json",
                "application/json",
                icon=":material/download:",
            )
        with st.container(border=True, key="panel_rules"):
            st.subheader("What the tender asks for")
            show_rules(rules)
            with st.expander("Where the tender says so"):
                show_rule_sources(rules)


def bidder_row(place: int, audit: AuditRecord, decisions: list) -> None:
    with st.container(key=f"row_{place}"):
        name, finding, result, action = st.columns(
            [3, 5, 2.3, 1.7], vertical_alignment="center"
        )
        with name:
            lines = escape(audit.reading.folder.bidder_name)
            lines = f'<p class="bl-name">{lines}</p>'
            if decisions:
                choice = escape(decisions[-1].choice)
                lines += f'<p class="bl-muted">Your decision: {choice}</p>'
            st.html(lines)
        with finding:
            text(words.headline(audit))
        with result, st.container(gap="xxsmall"):
            verdict_badge(audit.report.verdict)
            text(words.count_text(words.flag_count(audit)), "bl-muted")
        with action:
            # The number keeps each button's name different for screen readers.
            st.button(
                f"Open bidder {place}",
                key=f"open_{place}",
                type="tertiary",
                on_click=go,
                args=("bidder", audit.bidder_id),
            )


def bidder_screen() -> None:
    run: TenderRun = st.session_state.run
    order = in_order(run)
    ids = [a.bidder_id for a in order]
    if st.session_state.bidder_id not in ids:
        go("results")
        st.rerun()
    place = ids.index(st.session_state.bidder_id)
    audit = order[place]
    bidder_heading(audit, place, ids)

    groups = words.split_checks(audit.report.checks)
    checks = [check for group in groups.values() for check in group]
    source = st.session_state.source
    found = [pages_behind(c.evidence, audit.bidder_id, source) for c in checks]
    chosen = chosen_finding(found)
    findings, side = st.columns([5, 6], gap="medium")
    with findings:
        if source == "hard":
            trap = sample_data().traps[audit.bidder_id].trap
            st.info(plain(f"The trap: {trap}"), icon=":material/visibility:")
        if audit.reading.error:
            st.error(plain(audit.reading.error), icon=":material/error:")
        show_checks(audit, groups, found, chosen)
    # Uploaded files are gone by now, so the decision takes the document's place.
    with side if chosen is None else findings:
        decision_form(audit)
    if chosen is not None:
        with side:
            show_viewer(found[chosen], chosen)


def bidder_heading(audit: AuditRecord, place: int, ids: list[str]) -> None:
    with st.container(horizontal=True, vertical_alignment="center"):
        st.button(
            "All bidders",
            icon=":material/arrow_back:",
            type="tertiary",
            on_click=go,
            args=("results",),
        )
        st.space("stretch")
        text(f"Bidder {place + 1} of {len(ids)}", "bl-muted")
        st.button(
            "Previous",
            icon=":material/chevron_left:",
            disabled=place == 0,
            on_click=go,
            args=("bidder", ids[place - 1]),
        )
        st.button(
            "Next",
            icon=":material/chevron_right:",
            icon_position="right",
            disabled=place == len(ids) - 1,
            on_click=go,
            args=("bidder", ids[(place + 1) % len(ids)]),
        )
    st.html(f"<h1>{escape(audit.reading.folder.bidder_name)}</h1>")
    with st.container(horizontal=True, vertical_alignment="center"):
        verdict_badge(audit.report.verdict)
        text(words.count_text(words.flag_count(audit)), "bl-muted")


def show_checks(
    audit: AuditRecord,
    groups: dict[str, list[CheckResult]],
    found: list[Pages],
    chosen: int | None,
) -> None:
    """Each check keeps its number from the full list, whichever tab it is in."""
    starts, number = {}, 0
    for name, group in groups.items():
        starts[name] = number
        number += len(group)

    def show_group(name: str) -> None:
        for place, check in enumerate(groups[name], start=starts[name]):
            show_check(check, found[place], place, chosen)

    sections = [
        ("problems", "Problems"),
        ("unclear", "Needs a closer look"),
        ("notes", "Notes"),
    ]
    listed = sum(len(groups[name]) for name, _ in sections)
    findings, passed, background = st.tabs(
        [f"Findings ({listed})", f"Passed ({len(groups['passed'])})", "Files"]
    )
    with findings:
        for name, title in sections:
            if groups[name]:
                st.subheader(f"{title} ({len(groups[name])})")
                show_group(name)
        if not listed:
            text("Every check passed. The proof is in the Passed tab.")
    with passed:
        if not groups["passed"]:
            text("No check has passed.")
        show_group("passed")
        if groups["skipped"]:
            st.subheader(f"Didn't apply ({len(groups['skipped'])})")
            show_group("skipped")
    with background:
        show_background(audit)


def show_background(audit: AuditRecord) -> None:
    reading, found = audit.reading, audit.investigation
    with st.container(border=True, key="panel_files"):
        st.subheader("How each file was read")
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
        with st.container(border=True, key="panel_lookups"):
            st.subheader(f"Extra lookups ({len(found.lookups)})")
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
    with st.container(border=True, key="panel_decision"):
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
                "This is a public demo. Please don't type personal details. Decisions "
                "are erased when the demo restarts.",
                "bl-muted",
            )
        with st.form(
            f"decision_{audit.bidder_id}", clear_on_submit=False, border=False
        ):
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

    Otherwise Streamlit leaves the old screen up while a slow page loads, and one
    bidder's document could stand beside another bidder's findings. Neighbouring
    bidders use different places for the same reason.
    """
    places = ["home", "own", "results", "bidder 0", "bidder 1"]
    if view == "bidder":
        ids = [a.bidder_id for a in in_order(st.session_state.run)]
        bidder = st.session_state.bidder_id
        view = f"bidder {ids.index(bidder) % 2 if bidder in ids else 0}"
    chosen = None
    for place in places:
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
    if view in ("results", "bidder") and "run" not in st.session_state:
        view = "home"
    top_bar(view)
    checks = len(st.session_state.get("own_checks", []))
    start_at_top(f"{view} {st.session_state.get('bidder_id', '')} {checks}")
    with screen_slot(view):
        if view == "own":
            sample_data()
            own_screen(WORLD, OWN)
        elif view == "home":
            home_screen()
        elif view == "results":
            results_screen()
        else:
            bidder_screen()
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
