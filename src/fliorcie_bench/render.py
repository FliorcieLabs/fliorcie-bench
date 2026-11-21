from __future__ import annotations

import re

from .core import BenchRecord

# Rendered text never starts a line (it follows "- " or "# "), so list markers
# such as "-" and "+" need no escaping; structure-changing characters do.
_MARKDOWN_SPECIAL = re.compile(r"([\\`*_{}\[\]()<>#|~])")


def _text(value: object) -> str:
    """Escape free text so record contents cannot add Markdown structure."""
    flattened = " ".join(str(value).split())
    return _MARKDOWN_SPECIAL.sub(r"\\\1", flattened)


def _code(value: object) -> str:
    """An inline code span that survives backticks inside the value."""
    text = " ".join(str(value).split())
    longest = max((len(run) for run in re.findall(r"`+", text)), default=0)
    fence = "`" * (longest + 1)
    padding = " " if text.startswith("`") or text.endswith("`") or longest else ""
    return f"{fence}{padding}{text}{padding}{fence}"


def render_markdown(record: BenchRecord) -> str:
    lines = [
        f"# {_text(record.component)} Local Benchmark Report",
        "",
        f"- Scenario: {_code(record.scenario_id)}",
        f"- Run: {_code(record.run_id)}",
        f"- Verdict: {_code(record.verdict.value)}",
        f"- Passed: {_code(record.passed)}",
        (f"- Iterations: {len(record.durations_us)} measured, {record.warmup_iterations} warm-up"),
        "",
        "## Timing (microseconds)",
        "",
        "| mean | p50 | p95 | p99 | stdev | min | max |",
        "|---|---|---|---|---|---|---|",
        "| " + " | ".join(f"{value:.2f}" for value in record.stats().values()) + " |",
        "",
        "## Dimensions",
        "",
    ]
    for dimension in record.dimensions:
        lines.append(
            f"- {_code(dimension.name)}: {_code(dimension.passed)} - {_text(dimension.details)}"
        )
    env = record.environment
    lines.extend(
        [
            "",
            "## Environment",
            "",
            (f"- Python {_text(env.python)} on {_text(env.platform)} \\({_text(env.processor)}\\)"),
            "",
            "## Limitations",
            "",
        ]
    )
    lines.extend(f"- {_text(limitation)}" for limitation in record.limitations)
    lines.append("")
    return "\n".join(lines)
