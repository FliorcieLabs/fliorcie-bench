from __future__ import annotations

import json
import math
import platform
import statistics
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any

SCHEMA_VERSION = "fl-bench-record-v0.2"
_READABLE_SCHEMAS = frozenset({"fl-bench-record-v0.1", SCHEMA_VERSION})


class BenchVerdict(str, Enum):
    """Shared Fliorcie verdict vocabulary.

    The bench itself derives VERIFIED, FALSE or UNVERIFIED from its dimensions
    (see ``verdict_for``). The remaining values are part of the vocabulary
    LLMWitness uses and are accepted when reading records produced elsewhere.
    """

    VERIFIED = "VERIFIED"
    FALSE = "FALSE"
    PARTIAL = "PARTIAL"
    UNVERIFIED = "UNVERIFIED"
    CONTRADICTORY = "CONTRADICTORY"
    UNAUTHORIZED = "UNAUTHORIZED"
    UNSAFE = "UNSAFE"
    COMPENSATION_REQUIRED = "COMPENSATION_REQUIRED"


class RecordError(ValueError):
    """A bench record is malformed or internally inconsistent."""


@dataclass(frozen=True)
class BenchDimension:
    name: str
    passed: bool
    details: str


def verdict_for(dimensions: Sequence[BenchDimension]) -> BenchVerdict:
    """A run is VERIFIED only if it checked something and every check held."""
    if not dimensions:
        return BenchVerdict.UNVERIFIED
    if all(dimension.passed for dimension in dimensions):
        return BenchVerdict.VERIFIED
    return BenchVerdict.FALSE


@dataclass(frozen=True)
class BenchEnvironment:
    python: str
    platform: str
    processor: str

    @classmethod
    def local(cls) -> BenchEnvironment:
        return cls(
            python=platform.python_version(),
            platform=platform.platform(),
            processor=platform.processor() or "unknown",
        )


def _percentile(values: Sequence[float], fraction: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, round((len(ordered) - 1) * fraction))
    return ordered[index]


@dataclass(frozen=True)
class BenchRecord:
    schema_version: str
    component: str
    scenario_id: str
    run_id: str
    verdict: BenchVerdict
    dimensions: tuple[BenchDimension, ...]
    durations_us: tuple[float, ...]
    environment: BenchEnvironment
    limitations: tuple[str, ...] = field(default_factory=tuple)
    warmup_iterations: int = 0

    @property
    def mean_us(self) -> float:
        return statistics.fmean(self.durations_us) if self.durations_us else 0.0

    @property
    def p50_us(self) -> float:
        return _percentile(self.durations_us, 0.50)

    @property
    def p95_us(self) -> float:
        return _percentile(self.durations_us, 0.95)

    @property
    def p99_us(self) -> float:
        return _percentile(self.durations_us, 0.99)

    @property
    def stdev_us(self) -> float:
        return statistics.stdev(self.durations_us) if len(self.durations_us) > 1 else 0.0

    @property
    def min_us(self) -> float:
        return min(self.durations_us, default=0.0)

    @property
    def max_us(self) -> float:
        return max(self.durations_us, default=0.0)

    @property
    def passed(self) -> bool:
        return (
            self.verdict == BenchVerdict.VERIFIED
            and bool(self.dimensions)
            and all(dimension.passed for dimension in self.dimensions)
        )

    def stats(self) -> dict[str, float]:
        return {
            "mean_us": self.mean_us,
            "p50_us": self.p50_us,
            "p95_us": self.p95_us,
            "p99_us": self.p99_us,
            "stdev_us": self.stdev_us,
            "min_us": self.min_us,
            "max_us": self.max_us,
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "component": self.component,
            "scenario_id": self.scenario_id,
            "run_id": self.run_id,
            "verdict": self.verdict.value,
            "passed": self.passed,
            "dimensions": [
                {"name": d.name, "passed": d.passed, "details": d.details} for d in self.dimensions
            ],
            "warmup_iterations": self.warmup_iterations,
            "durations_us": list(self.durations_us),
            **self.stats(),
            "environment": {
                "python": self.environment.python,
                "platform": self.environment.platform,
                "processor": self.environment.processor,
            },
            "limitations": list(self.limitations),
        }


def _require(data: dict[str, Any], name: str, kind: type | tuple[type, ...]) -> Any:
    if name not in data:
        raise RecordError(f"missing field: {name}")
    value = data[name]
    if isinstance(value, bool) and bool not in (kind if isinstance(kind, tuple) else (kind,)):
        raise RecordError(f"{name} has the wrong type")
    if not isinstance(value, kind):
        raise RecordError(f"{name} has the wrong type")
    return value


def record_from_dict(data: Any) -> BenchRecord:
    """Rebuild a record and confirm its stored summary matches its measurements."""
    if not isinstance(data, dict):
        raise RecordError("record must be a JSON object")
    schema = _require(data, "schema_version", str)
    if schema not in _READABLE_SCHEMAS:
        raise RecordError(f"unsupported schema_version: {schema}")
    try:
        verdict = BenchVerdict(_require(data, "verdict", str))
        run_id = str(uuid.UUID(_require(data, "run_id", str)))
    except ValueError as exc:
        raise RecordError(str(exc)) from exc

    dimensions = []
    for raw in _require(data, "dimensions", list):
        if not isinstance(raw, dict):
            raise RecordError("each dimension must be an object")
        dimensions.append(
            BenchDimension(
                _require(raw, "name", str),
                _require(raw, "passed", bool),
                _require(raw, "details", str),
            )
        )
    durations = _require(data, "durations_us", list)
    if not durations:
        raise RecordError("durations_us must not be empty")
    for value in durations:
        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(value)
            or value < 0
        ):
            raise RecordError("durations_us must be finite non-negative numbers")
    raw_env = _require(data, "environment", dict)
    limitations = _require(data, "limitations", list)
    if not all(isinstance(item, str) for item in limitations):
        raise RecordError("limitations must be strings")
    warmup = data.get("warmup_iterations", 0)
    if isinstance(warmup, bool) or not isinstance(warmup, int) or warmup < 0:
        raise RecordError("warmup_iterations must be a non-negative integer")

    record = BenchRecord(
        schema_version=schema,
        component=_require(data, "component", str),
        scenario_id=_require(data, "scenario_id", str),
        run_id=run_id,
        verdict=verdict,
        dimensions=tuple(dimensions),
        durations_us=tuple(float(value) for value in durations),
        environment=BenchEnvironment(
            _require(raw_env, "python", str),
            _require(raw_env, "platform", str),
            _require(raw_env, "processor", str),
        ),
        limitations=tuple(limitations),
        warmup_iterations=warmup,
    )
    if _require(data, "passed", bool) != record.passed:
        raise RecordError("passed does not match the verdict and dimensions")
    derived = (BenchVerdict.VERIFIED, BenchVerdict.FALSE, BenchVerdict.UNVERIFIED)
    if verdict in derived and verdict is not verdict_for(record.dimensions):
        raise RecordError("verdict does not match the dimensions")
    for name, expected in record.stats().items():
        if name in data or schema == SCHEMA_VERSION:
            stored = _require(data, name, (int, float))
            if not math.isclose(stored, expected, rel_tol=1e-9, abs_tol=1e-9):
                raise RecordError(f"{name} does not match durations_us")
    return record


def write_record(path: Path, record: BenchRecord) -> None:
    path.write_text(json.dumps(record.to_dict(), indent=2, sort_keys=True), encoding="utf-8")


def read_record(path: Path) -> BenchRecord:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise RecordError(f"not valid JSON: {exc}") from exc
    return record_from_dict(data)
