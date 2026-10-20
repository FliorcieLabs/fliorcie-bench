from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .core import read_record, write_record
from .render import render_markdown
from .runner import run_demo_benchmark


def _positive_int(value: str) -> int:
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return number


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="fl-bench")
    sub = parser.add_subparsers(dest="command", required=True)
    demo = sub.add_parser("demo", help="write a demo local benchmark record")
    demo.add_argument("--iterations", type=_positive_int, default=100)
    demo.add_argument("--output", type=Path, required=True)
    render = sub.add_parser("render", help="render a JSON record to Markdown")
    render.add_argument("record", type=Path)
    render.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)

    if args.command == "demo":
        write_record(args.output, run_demo_benchmark(args.iterations))
        print(str(args.output))
        return 0
    if args.command == "render":
        try:
            markdown = render_markdown(read_record(args.record))
        except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
            print(f"error: {args.record} is not a readable bench record ({exc!r})", file=sys.stderr)
            return 1
        args.output.write_text(markdown, encoding="utf-8")
        print(str(args.output))
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())

