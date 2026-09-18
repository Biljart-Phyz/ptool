"""Command-line entry point for ptool."""

from __future__ import annotations

import argparse
import sys

from ptool.engine import PyEngine
from ptool.watch import example_shot, watch_example, watch_shots_file


def _parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="ptool",
        description="Python billiards engine over pooltool-billiards.",
    )
    parser.add_argument(
        "--watch",
        nargs="?",
        const="example",
        metavar="SHOTS.json",
        help="watch the example shot, or play each shot from a JSON file",
    )

    parser.add_argument(
        "--table-type", 
        choices=("pocket", "billiard", "snooker"),
        default="pocket",
        help="type of the billiards table (defaults to 'pocket')",
    )

    return parser.parse_args(argv)


def run(args: argparse.Namespace) -> int:
    if args.watch is not None:
        engine = PyEngine()
        if args.watch == "example":
            watch_example(engine)
        else:
            watch_shots_file(engine, args.watch)
        return 0

    # Smoke test: simulate the classic example shot (pots ball "1").
    engine = PyEngine()
    cfg = engine.table_config()
    print(
        f"table: {cfg.table_type} {cfg.width:.3f} x {cfg.length:.3f} m, "
        f"{cfg.pockets} pockets, R={cfg.ball_radius:.4f} m"
    )
    state, strike = example_shot(cfg)
    outcome = engine.simulate(state, strike)
    print(outcome.summary())
    return 0


def main() -> None:
    args = _parse_args(sys.argv[1:])
    raise SystemExit(run(args))


if __name__ == "__main__":
    main()
