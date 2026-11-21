from __future__ import annotations

import importlib.util
import json
import re
import time
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any

from .core import (
    SCHEMA_VERSION,
    BenchDimension,
    BenchEnvironment,
    BenchRecord,
    verdict_for,
)

COMMON_LIMITATIONS = ("local machine timing is not a universal performance claim",)

# Shapes of common credentials. A record should hold metadata and timings only.
_SECRET_PATTERNS = re.compile(
    r"sk-[A-Za-z0-9_-]{16,}|AKIA[0-9A-Z]{16}|gh[pousr]_[A-Za-z0-9]{20,}"
    r"|-----BEGIN [A-Z ]*PRIVATE KEY-----|xox[baprs]-[A-Za-z0-9-]{10,}"
)


@dataclass(frozen=True)
class Scenario:
    """One measured operation plus the checks that decide whether it worked.

    ``setup`` builds fresh state, ``operation`` is timed once per iteration and
    returns an observation, and ``checks`` inspects the state and every
    observation (warm-up included) after the run. ``teardown`` always runs.
    """

    component: str
    scenario_id: str
    setup: Callable[[], Any]
    operation: Callable[[Any], Any]
    checks: Callable[[Any, Sequence[Any]], Sequence[BenchDimension]]
    limitations: tuple[str, ...] = ()
    teardown: Callable[[Any], None] = field(default=lambda state: None)


def _secret_free(record: BenchRecord) -> BenchDimension:
    text = json.dumps(record.to_dict())
    found = _SECRET_PATTERNS.search(text)
    if found:
        return BenchDimension(
            "raw-secret-free-record", False, "record contains a credential-shaped value"
        )
    return BenchDimension(
        "raw-secret-free-record", True, "no credential-shaped values in the record"
    )


def run_scenario(scenario: Scenario, iterations: int = 100, warmup: int = 10) -> BenchRecord:
    if iterations < 1:
        # A record with no measurements must not be reported as VERIFIED.
        raise ValueError("iterations must be at least 1")
    if warmup < 0:
        raise ValueError("warmup must not be negative")

    state = scenario.setup()
    observations: list[Any] = []
    durations: list[float] = []
    try:
        for _ in range(warmup):
            observations.append(scenario.operation(state))
        for _ in range(iterations):
            start = time.perf_counter_ns()
            observation = scenario.operation(state)
            durations.append((time.perf_counter_ns() - start) / 1000)
            observations.append(observation)
        try:
            dimensions = list(scenario.checks(state, observations))
        except Exception as exc:  # noqa: BLE001 - a crashing check is a failed check
            dimensions = [
                BenchDimension("checks-completed", False, f"check raised {type(exc).__name__}")
            ]
    finally:
        scenario.teardown(state)

    draft = BenchRecord(
        schema_version=SCHEMA_VERSION,
        component=scenario.component,
        scenario_id=scenario.scenario_id,
        run_id=str(uuid.uuid4()),
        verdict=verdict_for(dimensions),
        dimensions=tuple(dimensions),
        durations_us=tuple(durations),
        environment=BenchEnvironment.local(),
        limitations=(*scenario.limitations, *COMMON_LIMITATIONS),
        warmup_iterations=warmup,
    )
    dimensions.append(_secret_free(draft))
    return BenchRecord(
        **{
            **draft.__dict__,
            "dimensions": tuple(dimensions),
            "verdict": verdict_for(dimensions),
        }
    )


def _demo_checks(state: Any, observations: Sequence[Any]) -> list[BenchDimension]:
    wrong = sum(1 for value in observations if value != 45)
    return [
        BenchDimension(
            "result-correct",
            wrong == 0,
            f"{len(observations) - wrong}/{len(observations)} runs returned sum(range(10)) == 45",
        )
    ]


DEMO = Scenario(
    component="FL-BENCH",
    scenario_id="FL-BENCH-DEMO-SUM",
    setup=lambda: None,
    operation=lambda state: sum(range(10)),
    checks=_demo_checks,
    limitations=("demo workload only",),
)


def run_demo_benchmark(iterations: int = 100, warmup: int = 10) -> BenchRecord:
    return run_scenario(DEMO, iterations, warmup)


def available_scenarios() -> dict[str, Scenario]:
    scenarios = {DEMO.scenario_id: DEMO}
    # Only skip when LLMWitness is absent; a broken scenario module should fail loudly.
    if importlib.util.find_spec("llmwitness") is None:
        return scenarios
    from .llmwitness_scenarios import SCENARIOS

    scenarios.update({scenario.scenario_id: scenario for scenario in SCENARIOS})
    return scenarios
