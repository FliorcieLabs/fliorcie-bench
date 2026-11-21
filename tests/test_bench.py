import dataclasses
import json

import pytest

from fliorcie_bench import (
    BenchDimension,
    BenchVerdict,
    RecordError,
    Scenario,
    compare,
    record_from_dict,
    run_demo_benchmark,
    run_scenario,
    verdict_for,
)
from fliorcie_bench.cli import main
from fliorcie_bench.render import render_markdown


def _scenario(operation, expected=45, **kwargs) -> Scenario:
    return Scenario(
        component="TEST",
        scenario_id="TEST-SCENARIO",
        setup=lambda: None,
        operation=operation,
        checks=lambda state, seen: [
            BenchDimension("result-correct", all(v == expected for v in seen), "checked")
        ],
        **kwargs,
    )


def test_demo_record_is_evidence_shaped() -> None:
    record = run_demo_benchmark(iterations=5, warmup=2)

    assert record.schema_version == "fl-bench-record-v0.2"
    assert record.verdict is BenchVerdict.VERIFIED
    assert record.passed
    assert len(record.durations_us) == 5
    assert record.warmup_iterations == 2
    assert record.min_us <= record.p50_us <= record.p95_us <= record.p99_us <= record.max_us
    assert {d.name for d in record.dimensions} == {"result-correct", "raw-secret-free-record"}
    assert "7/7 runs" in record.dimensions[0].details


def test_wrong_result_is_reported_false_not_verified() -> None:
    record = run_scenario(_scenario(lambda state: 44), iterations=3, warmup=0)

    assert record.verdict is BenchVerdict.FALSE
    assert not record.passed


def test_scenario_without_checks_is_unverified() -> None:
    assert verdict_for([]) is BenchVerdict.UNVERIFIED


def test_crashing_check_is_a_failed_check() -> None:
    def explode(state, seen):
        raise RuntimeError("boom")

    scenario = dataclasses.replace(_scenario(lambda state: 45), checks=explode)
    record = run_scenario(scenario, iterations=1, warmup=0)

    assert record.verdict is BenchVerdict.FALSE
    assert record.dimensions[0].name == "checks-completed"


def test_credential_in_record_fails_secret_free_check() -> None:
    scenario = dataclasses.replace(
        _scenario(lambda state: 45), limitations=("key sk-abcdefghijklmnopqrstuvwx",)
    )
    record = run_scenario(scenario, iterations=1, warmup=0)

    secret = next(d for d in record.dimensions if d.name == "raw-secret-free-record")
    assert not secret.passed
    assert record.verdict is BenchVerdict.FALSE


def test_teardown_runs_even_when_operation_raises() -> None:
    torn_down = []

    def fail(state):
        raise RuntimeError("operation failed")

    scenario = dataclasses.replace(_scenario(fail), teardown=lambda state: torn_down.append(1))
    with pytest.raises(RuntimeError):
        run_scenario(scenario, iterations=1, warmup=0)
    assert torn_down == [1]


def test_benchmark_without_measurements_is_rejected() -> None:
    with pytest.raises(ValueError, match="at least 1"):
        run_demo_benchmark(iterations=0)


def test_record_round_trips_through_json() -> None:
    record = run_demo_benchmark(iterations=4, warmup=1)

    assert record_from_dict(json.loads(json.dumps(record.to_dict()))) == record


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"p95_us": 999999.0}, "p95_us does not match"),
        ({"verdict": "FALSE"}, "passed does not match"),
        ({"passed": False}, "passed does not match"),
        ({"durations_us": []}, "must not be empty"),
        ({"durations_us": [-1.0]}, "non-negative"),
        ({"schema_version": "v9"}, "unsupported schema_version"),
        ({"run_id": "not-a-uuid"}, "badly formed"),
    ],
)
def test_inconsistent_records_are_rejected(change, message) -> None:
    data = run_demo_benchmark(iterations=3, warmup=0).to_dict()
    data.update(change)

    with pytest.raises(RecordError, match=message):
        record_from_dict(data)


def test_verified_verdict_with_failed_dimension_is_rejected() -> None:
    data = run_demo_benchmark(iterations=2, warmup=0).to_dict()
    data["dimensions"][0]["passed"] = False
    data["passed"] = False

    with pytest.raises(RecordError, match="verdict does not match"):
        record_from_dict(data)


def test_v01_records_still_load() -> None:
    data = run_demo_benchmark(iterations=2, warmup=0).to_dict()
    data["schema_version"] = "fl-bench-record-v0.1"
    for name in ("p50_us", "p99_us", "stdev_us", "min_us", "max_us", "warmup_iterations"):
        del data[name]

    assert record_from_dict(data).passed


def test_markdown_escapes_record_contents() -> None:
    record = run_demo_benchmark(iterations=2, warmup=0)
    record = dataclasses.replace(
        record,
        component="Evil `code` # heading",
        limitations=("line one\n# injected heading", "[link](http://x)"),
    )
    markdown = render_markdown(record)

    assert "\n# injected" not in markdown
    assert "\\# injected heading" in markdown
    assert "\\[link\\]\\(http://x\\)" in markdown
    assert markdown.startswith("# Evil \\`code\\` \\# heading Local Benchmark Report")
    assert "| mean | p50 | p95 | p99 | stdev | min | max |" in markdown


def test_compare_flags_lost_checks_and_slowdowns() -> None:
    baseline = run_demo_benchmark(iterations=3, warmup=0)
    slow = dataclasses.replace(
        baseline, durations_us=tuple(v * 3 + 1 for v in baseline.durations_us)
    )
    broken = run_scenario(
        dataclasses.replace(
            _scenario(lambda state: 44), component="FL-BENCH", scenario_id=baseline.scenario_id
        ),
        iterations=3,
        warmup=0,
    )

    assert compare(baseline, baseline).ok
    slow_result = compare(baseline, slow, max_p50_regression=0.5)
    assert not slow_result.ok
    assert any("p50 slowed" in item for item in slow_result.findings)
    assert any("now fail" in item for item in compare(baseline, broken).findings)


def test_cli_run_render_compare(tmp_path, capsys) -> None:
    first, second, report = tmp_path / "a.json", tmp_path / "b.json", tmp_path / "a.md"

    assert main(["demo", "--iterations", "3", "--output", str(first)]) == 0
    assert main(["run", "FL-BENCH-DEMO-SUM", "--iterations", "3", "--output", str(second)]) == 0
    assert main(["render", str(first), "--output", str(report)]) == 0
    assert "Limitations" in report.read_text(encoding="utf-8")
    assert main(["compare", str(first), str(second), "--max-p50-regression", "1000"]) == 0
    assert "ok=True" in capsys.readouterr().out


def test_cli_unknown_scenario(tmp_path, capsys) -> None:
    assert main(["run", "NOPE", "--output", str(tmp_path / "r.json")]) == 2
    assert "FL-BENCH-DEMO-SUM" in capsys.readouterr().err


def test_cli_rejects_non_positive_iterations(tmp_path) -> None:
    with pytest.raises(SystemExit) as failure:
        main(["demo", "--iterations", "0", "--output", str(tmp_path / "r.json")])
    assert failure.value.code == 2
    assert not (tmp_path / "r.json").exists()


def test_render_of_malformed_record_fails_cleanly(tmp_path, capsys) -> None:
    record = tmp_path / "bad.json"
    record.write_text('{"component": "X"}', encoding="utf-8")
    output = tmp_path / "bad.md"

    assert main(["render", str(record), "--output", str(output)]) == 1
    assert "not a readable bench record" in capsys.readouterr().err
    assert not output.exists()
