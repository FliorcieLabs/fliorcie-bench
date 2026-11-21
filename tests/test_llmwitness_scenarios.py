import dataclasses

import pytest

pytest.importorskip("llmwitness")

from fliorcie_bench import BenchVerdict, available_scenarios, run_scenario
from fliorcie_bench.llmwitness_scenarios import BUNDLE_VERIFY, JOURNAL_APPEND


def test_llmwitness_scenarios_are_listed() -> None:
    assert {"LLMWITNESS-JOURNAL-APPEND", "LLMWITNESS-BUNDLE-VERIFY"} <= set(available_scenarios())


def test_journal_append_is_verified_by_its_own_chain() -> None:
    record = run_scenario(JOURNAL_APPEND, iterations=5, warmup=2)

    assert record.verdict is BenchVerdict.VERIFIED, record.dimensions
    recorded = next(d for d in record.dimensions if d.name == "every-append-recorded")
    assert "7 entries for 7 appends" in recorded.details


def test_bundle_verify_accepts_genuine_and_rejects_tampered() -> None:
    record = run_scenario(BUNDLE_VERIFY, iterations=3, warmup=1)

    assert record.verdict is BenchVerdict.VERIFIED, record.dimensions
    names = {d.name for d in record.dimensions if d.passed}
    assert {"genuine-bundle-verifies", "tampered-bundle-rejected"} <= names


def test_journal_scenario_fails_when_appends_go_missing() -> None:
    # An operation that reports success without writing must not be VERIFIED.
    lazy = dataclasses.replace(JOURNAL_APPEND, operation=lambda state: "sha256:" + "1" * 64)
    record = run_scenario(lazy, iterations=2, warmup=0)

    assert record.verdict is BenchVerdict.FALSE
