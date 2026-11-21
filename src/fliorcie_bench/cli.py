from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .compare import compare
from .core import RecordError, read_record, write_record
from .render import render_markdown
from .runner import DEMO, available_scenarios, run_scenario


def _positive_int(value: str) -> int:
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return number


def _non_negative_int(value: str) -> int:
    number = int(value)
    if number < 0:
        raise argparse.ArgumentTypeError("must not be negative")
    return number


def _add_run_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--iterations", type=_positive_int, default=100)
    parser.add_argument("--warmup", type=_non_negative_int, default=10)
    parser.add_argument("--output", type=Path, required=True)


def _load(path: Path) -> object:
    try:
        return read_record(path)
    except (OSError, RecordError) as exc:
        print(f"error: {path} is not a readable bench record ({exc})", file=sys.stderr)
        return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="fl-bench")
    sub = parser.add_subparsers(dest="command", required=True)
    _add_run_options(sub.add_parser("demo", help="run the built-in demo scenario"))
    run = sub.add_parser("run", help="run a named scenario")
    run.add_argument("scenario", help="scenario id; see `fl-bench list`")
    _add_run_options(run)
    sub.add_parser("list", help="list the scenarios available in this install")
    render = sub.add_parser("render", help="render a JSON record to Markdown")
    render.add_argument("record", type=Path)
    render.add_argument("--output", type=Path, required=True)
    comparison = sub.add_parser("compare", help="compare a record against a baseline")
    comparison.add_argument("baseline", type=Path)
    comparison.add_argument("current", type=Path)
    comparison.add_argument(
        "--max-p50-regression",
        type=float,
        default=0.25,
        help="allowed p50 slowdown as a fraction (default 0.25 = 25%%)",
    )
    args = parser.parse_args(argv)

    if args.command == "list":
        for scenario_id, scenario in sorted(available_scenarios().items()):
            print(f"{scenario_id}\t{scenario.component}")
        return 0
    if args.command in ("demo", "run"):
        scenarios = available_scenarios()
        scenario = DEMO if args.command == "demo" else scenarios.get(args.scenario)
        if scenario is None:
            known = ", ".join(sorted(scenarios))
            print(f"error: unknown scenario {args.scenario!r}; available: {known}", file=sys.stderr)
            return 2
        record = run_scenario(scenario, args.iterations, args.warmup)
        write_record(args.output, record)
        print(f"{args.output} verdict={record.verdict.value}")
        return 0 if record.passed else 1
    if args.command == "render":
        record = _load(args.record)
        if record is None:
            return 1
        args.output.write_text(render_markdown(record), encoding="utf-8")
        print(str(args.output))
        return 0
    if args.command == "compare":
        baseline, current = _load(args.baseline), _load(args.current)
        if baseline is None or current is None:
            return 1
        result = compare(baseline, current, max_p50_regression=args.max_p50_regression)
        print(f"ok={result.ok} p50_change={result.p50_change:+.1%}")
        for finding in result.findings:
            print(f"- {finding}")
        return 0 if result.ok else 1
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
