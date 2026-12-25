"""Command line: python -m bidlens <command>"""

import argparse
from pathlib import Path

from bidlens.ai import AIError
from bidlens.synth.world import WORLD


def build_world(args: argparse.Namespace) -> None:
    from bidlens.synth.world import build_world as build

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


def evaluate(args: argparse.Namespace) -> None:
    from bidlens.ai import get_provider
    from bidlens.evaluation import World, save_record, show_record
    from bidlens.evaluation import evaluate as run
    from bidlens.settings import load_settings

    if args.split != "dev" and args.source in ("regex", "gemini") and not args.final:
        raise SystemExit(
            "The test split is for the final run only. Tune on dev, then add --final."
        )
    world = World.load(args.world)
    provider = None
    if args.source in ("fake", "gemini"):
        settings = load_settings().model_copy(update={"ai": args.source})
        provider = get_provider(settings, args.world)
    record = run(world, args.split, args.source, provider, args.tender)
    print(show_record(record))
    print(f"  Saved to {save_record(record)}")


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
    score.add_argument("--final", action="store_true", help="allow the test split")
    score.set_defaults(run=evaluate)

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
