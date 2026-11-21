"""Compare a run against a stored baseline of the same scenario."""

from __future__ import annotations

from dataclasses import dataclass

from .core import BenchRecord


@dataclass(frozen=True)
class Comparison:
    ok: bool
    findings: tuple[str, ...]
    p50_change: float


def compare(
    baseline: BenchRecord, current: BenchRecord, *, max_p50_regression: float = 0.25
) -> Comparison:
    """Fail on a lost check, a different scenario, or a p50 slowdown past the limit.

    Correctness decides first; timing is compared on p50 because it is less
    sensitive than the mean or tail to one-off scheduler noise.
    """
    findings: list[str] = []
    if (baseline.component, baseline.scenario_id) != (current.component, current.scenario_id):
        findings.append(f"different scenarios: {baseline.scenario_id} vs {current.scenario_id}")
    if not current.passed:
        findings.append(f"current run did not pass (verdict {current.verdict.value})")
    lost = sorted(
        {d.name for d in baseline.dimensions if d.passed}
        - {d.name for d in current.dimensions if d.passed}
    )
    if lost:
        findings.append(f"checks that passed in the baseline now fail or are missing: {lost}")
    if baseline.environment != current.environment:
        findings.append("note: environments differ, so timing is not like-for-like")

    change = (current.p50_us - baseline.p50_us) / baseline.p50_us if baseline.p50_us > 0 else 0.0
    if change > max_p50_regression:
        findings.append(
            f"p50 slowed by {change:.0%} ({baseline.p50_us:.2f} -> {current.p50_us:.2f} us), "
            f"over the {max_p50_regression:.0%} limit"
        )
    failing = [item for item in findings if not item.startswith("note:")]
    return Comparison(not failing, tuple(findings), change)
