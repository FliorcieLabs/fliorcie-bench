import pytest

from fliorcie_bench.cli import main
from fliorcie_bench.render import render_markdown
from fliorcie_bench.runner import run_demo_benchmark


def test_demo_benchmark_record_is_evidence_shaped() -> None:
    record = run_demo_benchmark(iterations=5)

    assert record.schema_version == "fl-bench-record-v0.1"
    assert record.passed
    assert record.mean_us >= 0
    assert record.p95_us >= 0
    assert "not a universal performance claim" in " ".join(record.limitations)


def test_markdown_report_includes_limitations() -> None:
    record = run_demo_benchmark(iterations=2).to_dict()
    markdown = render_markdown(record)

    assert "# FL-BENCH Local Benchmark Report" in markdown
    assert "Limitations" in markdown
    assert "universal performance claim" in markdown


def test_benchmark_without_measurements_is_rejected() -> None:
    with pytest.raises(ValueError, match="at least 1"):
        run_demo_benchmark(iterations=0)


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
