"""Command line: python -m bidlens <command>"""

import argparse
from pathlib import Path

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
    from bidlens.evaluation import evaluate_truth, print_scores

    scores = evaluate_truth(args.world, args.split)
    print_scores(f"Checks on perfect fields, {args.split} split", scores)
    print("  Synthetic data. This tests the checks, not document reading.")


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
    score.set_defaults(run=evaluate)

    args = parser.parse_args()
    args.run(args)


if __name__ == "__main__":
    main()
