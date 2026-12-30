"""Command line: python -m bidlens <command>"""

import argparse
from pathlib import Path

from bidlens.ai import AIError
from bidlens.synth.world import WORLD


def build_world(args: argparse.Namespace) -> None:
    from bidlens.synth.world import build_world as build

    if args.blind:
        from bidlens.synth.blind import BLIND, build_blind_world

        args.out = BLIND[args.blind]
        truth = build_blind_world(args.blind)
    else:
        truth = build(args.out)
    faults = sum(b.is_fault for b in truth.bidders)
    print(
        f"Built {len(truth.tenders)} tenders and {len(truth.bidders)} bidders "
        f"({faults} with a planted fault) in {args.out}"
    )


def serve_portals(args: argparse.Namespace) -> None:
    import uvicorn

    from bidlens.portals import MockPortals
    from bidlens.portals.http import create_app

    portals = MockPortals.from_file(args.world / "portals.json")
    uvicorn.run(create_app(portals), host="127.0.0.1", port=args.port)


def keep_scans() -> None:
    """Reading a scan takes seconds, so remember it. For synthetic data only."""
    from bidlens import scans

    scans.CACHE = Path(".cache/bidlens-ocr")


def evaluate(args: argparse.Namespace) -> None:
    from bidlens.ai import AIError, get_provider
    from bidlens.evaluation import World, save_record, show_record
    from bidlens.evaluation import evaluate as run
    from bidlens.settings import load_settings

    if args.split != "dev" and args.source in ("regex", "gemini") and not args.final:
        raise SystemExit(
            "The test split is for the final run only. Tune on dev, then add --final."
        )
    keep_scans()
    world = World.load(args.world)
    provider = None
    if args.source in ("fake", "gemini"):
        settings = load_settings().model_copy(update={"ai": args.source})
        provider = get_provider(settings, args.world)
    try:
        record = run(
            world, args.split, args.source, provider, args.tender, args.agent == "on"
        )
    except AIError as error:
        # No partial score: a missing bidder would make the result look better.
        raise SystemExit(
            f"Stopped, no score yet. {error}\nFinished answers are saved. Run the "
            "same command again to go on from here."
        ) from None
    print(show_record(record))
    print(f"  Saved to {save_record(record)}")


def hard(args: argparse.Namespace) -> None:
    """Runs the hard cases through the real AI, or the regex baseline."""
    from bidlens.agent.flow import Flow
    from bidlens.ai import get_provider
    from bidlens.evaluation import World, read_folder
    from bidlens.settings import load_settings
    from bidlens.synth.hard import build_hard_cases

    keep_scans()
    world = World.load(args.world)
    cases, portals = build_hard_cases()
    provider = None
    if args.source == "gemini":
        settings = load_settings().model_copy(update={"ai": "gemini"})
        provider = get_provider(settings, args.world)
    right = unsafe = 0
    print(f"\nHard cases: {provider.model if provider else 'regex baseline'}")
    for case in cases:
        flow = Flow(
            rules=world.truth.tender("tender_1").rules,
            portals=portals,
            as_of=world.as_of,
            reader=lambda folder: read_folder(folder, args.source, provider),
        )
        report = flow.run(case.folder).report
        ok = report.verdict == case.expected
        green = report.verdict == "green" and case.expected != "green"
        right, unsafe = right + ok, unsafe + green
        word = "ok   " if ok else ("UNSAFE" if green else "differs")
        print(f"  {word:8}{case.name:18}expected {case.expected}, got {report.verdict}")
        if not ok:
            for check in report.checks:
                if check.status not in ("pass", "not_applicable"):
                    print(f"            {check.message}")
    print(f"  Right: {right}/{len(cases)}. Wrongly green: {unsafe}.")


def honest(args: argparse.Namespace) -> None:
    """How often is an unchanged document flagged for its visible text, and how long
    does looking take? Needs no key. No synthetic bidder hides anything."""
    import time

    from bidlens.checks import Case
    from bidlens.checks.engine import check_visible_text
    from bidlens.evaluation import World
    from bidlens.pdf_text import read_pages
    from bidlens.scans import scanned_pages
    from bidlens.visible import differences

    world = World.load(args.world)
    flagged, pages, seconds = [], 0, 0.0
    for bidder in world.truth.bidders:
        found = []
        for path in sorted(world.folder(bidder).glob("*.pdf")):
            pages += len(read_pages(path)) - len(scanned_pages(path))
            start = time.perf_counter()
            found += differences(path)
            seconds += time.perf_counter() - start
        rules = world.truth.tender(bidder.tender_id).rules
        case = Case(bidder.folder, rules, None, world.as_of, differences=found)
        if list(check_visible_text(case)):
            flagged.append(bidder.bidder_id)
    print(f"Flagged: {len(flagged)}/{len(world.truth.bidders)} {flagged or ''}")
    print(f"{seconds / pages:.2f} extra seconds for each of {pages} pages with text")


def save_samples(args: argparse.Namespace) -> None:
    """Runs the web page's samples through real Gemini and saves the results."""
    from datetime import date

    from bidlens.ai import get_provider
    from bidlens.samples import (
        SAMPLES,
        SAVED,
        SampleData,
        run_own_sample,
        run_sample,
        save_scan_words,
    )
    from bidlens.settings import load_settings

    keep_scans()
    data = SampleData.prepare()
    if args.only in ("all", "scans"):  # needs no key
        print(f"Saved where the words are on {save_scan_words()} scanned pages")
    if args.only == "scans":
        return
    settings = load_settings().model_copy(update={"ai": "gemini"})
    provider = get_provider(settings, WORLD)
    SAVED.mkdir(exist_ok=True)
    if args.only in ("all", "own"):
        for name, bid in run_own_sample(provider, date(2026, 12, 1)).items():
            path = SAVED / f"own_{name}.json"
            text = bid.model_dump_json(indent=1)
            path.write_text(text, encoding="utf-8", newline="\n")
            print(f"Saved {path} ({bid.ai_model})")
    for sample in SAMPLES if args.only in ("all", "tenders") else []:
        run = run_sample(sample.key, provider, data)
        if failed := [a.bidder_id for a in run.bidders if a.reading.error]:
            raise SystemExit(f"{sample.key}: Gemini could not read {failed}.")
        path = SAVED / f"{sample.key}.json"
        path.write_text(run.model_dump_json(indent=1), encoding="utf-8", newline="\n")
        print(f"Saved {path} ({len(run.bidders)} bidders, {run.ai_model})")


def check_key(args: argparse.Namespace) -> None:
    """One tiny real request, to prove the key and the model name work."""
    import time

    from pydantic import BaseModel

    from bidlens.ai import AIError, AIRequest
    from bidlens.ai.gemini import GeminiProvider
    from bidlens.settings import load_settings

    class Hello(BaseModel):
        word: str

    # One short try, so a busy model is reported in under a minute.
    settings = load_settings().model_copy(update={"timeout_s": 45})
    provider = GeminiProvider(settings, attempts=1)
    request = AIRequest(
        task="hello",
        instructions="Copy the one word in capitals.",
        content=f"The word is READY. (check {time.time():.0f})",  # avoids the cache
        schema=Hello,
    )
    try:
        reply = provider.ask(request)
    except AIError as error:
        raise SystemExit(str(error)) from None
    if reply.data != {"word": "READY"}:
        raise SystemExit(f"Gemini answered, but not as expected: {reply.data}")
    print(f"The key works. {provider.model} answered in {reply.usage.seconds} s.")


def check(args: argparse.Namespace) -> None:
    """Checks one tender's bidders and writes the audit record."""
    from datetime import date

    from bidlens.ai import get_provider
    from bidlens.portals import MockPortals
    from bidlens.service import run_tender
    from bidlens.settings import load_settings
    from bidlens.uploads import MAX_BIDDERS

    folders = sorted(p for p in args.bidders.iterdir() if p.is_dir())
    if not 1 <= len(folders) <= MAX_BIDDERS:
        raise SystemExit(f"Expected 1 to {MAX_BIDDERS} bidder folders.")
    run = run_tender(
        args.tender,
        folders,
        get_provider(load_settings(), args.world),
        MockPortals.from_file(args.world / "portals.json"),
        date.fromisoformat(args.as_of),
        args.search,
        args.explain,
    )
    rules = run.tender.rules
    print(f"{rules.bid_number}: {rules.item}  (AI: {run.ai_model})")
    for problem in run.tender.problems:
        print(f"  CHECK THE TENDER: {problem}")
    args.out.mkdir(parents=True, exist_ok=True)
    for audit in run.bidders:
        path = args.out / f"{audit.bidder_id}.json"
        path.write_text(audit.model_dump_json(indent=1), encoding="utf-8")
        name = audit.reading.folder.bidder_name
        print(f"\n[{audit.report.verdict.upper()}] {audit.bidder_id}  {name}")
        if audit.reading.error:
            print(f"  {audit.reading.error}")
        print(f"  {audit.summary.text}")
    print(f"\nAudit records are in {args.out}. The officer decides, not BidLens.")


def check_log(args: argparse.Namespace) -> None:
    import json

    from bidlens.decisions import START, DecisionLog

    if not args.log.exists():
        raise SystemExit(f"There is no log at {args.log}.")
    exported = START
    if args.audit:
        saved = json.loads(args.audit.read_text(encoding="utf-8"))
        exported = saved["decision_log"]["latest_hash"]
    problems = DecisionLog(args.log).problems(exported)
    for problem in problems:
        print(problem)
    if problems:
        raise SystemExit(1)
    print("Every row fits the one before it.")
    if not args.audit:
        print("Without --audit, rows missing from the end can't be noticed.")


def web(args: argparse.Namespace) -> None:
    import subprocess
    import sys

    app = Path(__file__).parent / "web" / "app.py"
    options = ["--server.port", str(args.port), "--server.address", args.host]
    options += ["--server.headless", "true"]
    print(f"Open http://localhost:{args.port} in your browser. Ctrl+C stops it.")
    command = [sys.executable, "-m", "streamlit", "run", str(app), *options]
    raise SystemExit(subprocess.run(command).returncode)


def retrieval(args: argparse.Namespace) -> None:
    from bidlens.evaluation import World, score_retrieval

    if args.split != "dev" and not args.final:
        raise SystemExit("The test split is for the final run only. Add --final.")
    scores = score_retrieval(World.load(args.world), args.split, "bm25")
    print(f"BM25 clause retrieval, {args.split} split: {scores.clauses_found}")
    for miss in scores.clause_misses:
        print(f"  {miss}")


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m bidlens", description=__doc__)
    commands = parser.add_subparsers(required=True)

    build = commands.add_parser("build-world", help="rebuild all synthetic data")
    build.add_argument("--out", type=Path, default=WORLD)
    build.add_argument(
        "--blind", type=int, choices=[2, 3], help="build that blind test instead"
    )
    build.set_defaults(run=build_world)

    serve = commands.add_parser("serve-portals", help="run the mock portals over HTTP")
    serve.add_argument("--world", type=Path, default=WORLD)
    serve.add_argument("--port", type=int, default=8100)
    serve.set_defaults(run=serve_portals)

    score = commands.add_parser("evaluate", help="score BidLens on the answer key")
    score.add_argument("--world", type=Path, default=WORLD)
    score.add_argument("--split", choices=["dev", "test", "all"], default="dev")
    score.add_argument(
        "--source", choices=["truth", "regex", "fake", "gemini"], default="truth"
    )
    score.add_argument("--tender", choices=["bm25", "hybrid", "whole"], default="whole")
    score.add_argument(
        "--agent", choices=["on", "off"], default="on", help="investigation step"
    )
    score.add_argument("--final", action="store_true", help="allow the test split")
    score.set_defaults(run=evaluate)

    bids = commands.add_parser("check", help="check the bidders for one tender")
    sample = WORLD / "tenders" / "tender_1"
    bids.add_argument("--tender", type=Path, default=sample / "tender.pdf")
    bids.add_argument("--bidders", type=Path, default=sample / "bidders")
    bids.add_argument("--world", type=Path, default=WORLD)
    bids.add_argument("--as-of", default="2026-12-01", help="closing date of the bid")
    bids.add_argument("--search", choices=["bm25", "hybrid", "whole"], default="whole")
    bids.add_argument("--explain", action="store_true", help="let the AI summarise")
    bids.add_argument("--out", type=Path, default=Path("results/local/audit"))
    bids.set_defaults(run=check)

    key = commands.add_parser("check-key", help="test the Gemini key with one call")
    key.set_defaults(run=check_key)

    log = commands.add_parser("check-log", help="look for changes in the decision log")
    log.add_argument("--log", type=Path, default=Path("var/bidlens.db"))
    log.add_argument("--audit", type=Path, help="an audit file exported earlier")
    log.set_defaults(run=check_log)

    page = commands.add_parser("web", help="open the web page")
    page.add_argument("--port", type=int, default=8501)
    page.add_argument("--host", default="localhost", help="0.0.0.0 opens it to others")
    page.set_defaults(run=web)

    traps = commands.add_parser("hard", help="run the hard cases")
    traps.add_argument("--world", type=Path, default=WORLD)
    traps.add_argument("--source", choices=["regex", "gemini"], default="regex")
    traps.set_defaults(run=hard)

    quiet = commands.add_parser("honest", help="count false alarms on visible text")
    quiet.add_argument("--world", type=Path, default=WORLD)
    quiet.set_defaults(run=honest)

    keep = commands.add_parser("save-samples", help="save real runs for the web page")
    keep.add_argument(
        "--only", choices=["all", "tenders", "own", "scans"], default="all"
    )
    keep.set_defaults(run=save_samples)

    search = commands.add_parser("retrieval", help="score keyword search, no AI")
    search.add_argument("--world", type=Path, default=WORLD)
    search.add_argument("--split", choices=["dev", "test", "all"], default="dev")
    search.add_argument("--final", action="store_true", help="allow the test split")
    search.set_defaults(run=retrieval)

    args = parser.parse_args()
    try:
        args.run(args)
    except AIError as error:
        raise SystemExit(str(error)) from None


if __name__ == "__main__":
    main()
