"""Local benchmark evidence records for Fliorcie Community."""

from .compare import Comparison, compare
from .core import (
    BenchDimension,
    BenchEnvironment,
    BenchRecord,
    BenchVerdict,
    RecordError,
    read_record,
    record_from_dict,
    verdict_for,
    write_record,
)
from .runner import Scenario, available_scenarios, run_demo_benchmark, run_scenario

__all__ = [
    "BenchDimension",
    "BenchEnvironment",
    "BenchRecord",
    "BenchVerdict",
    "Comparison",
    "RecordError",
    "Scenario",
    "available_scenarios",
    "compare",
    "read_record",
    "record_from_dict",
    "run_demo_benchmark",
    "run_scenario",
    "verdict_for",
    "write_record",
]
