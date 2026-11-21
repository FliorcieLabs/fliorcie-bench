"""Benchmarks of real LLMWitness operations (install the ``llmwitness`` extra).

Each scenario's checks confirm the operation did its job, so a fast but wrong
run is reported FALSE rather than VERIFIED.
"""

from __future__ import annotations

import shutil
import tempfile
import zipfile
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from llmwitness.envelope import (
    Actor,
    Authority,
    AuthorityDecision,
    ContractReference,
    EffectDescriptor,
    EffectStatus,
    EvidenceReference,
    ExecutionEnvelope,
    Intent,
    Observation,
    RiskTier,
    sha256_ref,
)
from llmwitness.evidence_bundle import export_evidence_bundle, verify_evidence_bundle
from llmwitness.journal import SQLiteJournalStore
from llmwitness.utils import generate_uuidv7

from .core import BenchDimension
from .runner import Scenario

COMPONENT = "LLMWitness"
_LIMITS = (
    "synthetic envelopes on a temporary local SQLite file",
    "single process; no concurrency or contention",
)


def _envelope(run_id: str, *, verified: bool = False) -> ExecutionEnvelope:
    return ExecutionEnvelope.create(
        run_id=run_id,
        actor=Actor(agent_id="bench-agent", principal_id="bench-principal"),
        intent=Intent(name="bench"),
        authority=Authority(
            policy_id="bench-policy", decision=AuthorityDecision.ALLOW, risk_tier=RiskTier.R1
        ),
        contract=ContractReference(contract_id="bench-contract"),
        effect=EffectDescriptor(
            adapter="bench",
            idempotency_key=f"bench:{generate_uuidv7()}",
            parameters_hash=sha256_ref(b"bench-parameters"),
        ),
        observation=Observation(
            status=EffectStatus.VERIFIED if verified else EffectStatus.PLANNED,
            verifier="bench-verifier" if verified else None,
        ),
        evidence=(
            [EvidenceReference(kind="bench", sha256=sha256_ref(b"bench"), uri="memory://bench")]
            if verified
            else []
        ),
    )


@dataclass
class _JournalState:
    directory: Path
    journal: SQLiteJournalStore
    run_id: str = field(default_factory=generate_uuidv7)


def _journal_setup() -> _JournalState:
    directory = Path(tempfile.mkdtemp(prefix="fl-bench-"))
    return _JournalState(directory, SQLiteJournalStore(directory / "journal.db"))


def _journal_append(state: _JournalState) -> str:
    return state.journal.append(_envelope(state.run_id), "bench.append").entry_hash


def _journal_checks(state: _JournalState, hashes: Sequence[str]) -> list[BenchDimension]:
    verification = state.journal.verify(state.run_id)
    return [
        BenchDimension(
            "chain-verifies",
            verification.valid,
            f"journal.verify: valid={verification.valid} error={verification.error}",
        ),
        BenchDimension(
            "every-append-recorded",
            verification.entries_checked == len(hashes) and len(set(hashes)) == len(hashes),
            f"{verification.entries_checked} entries for {len(hashes)} appends",
        ),
        BenchDimension(
            "head-is-last-append",
            bool(hashes) and verification.head_hash == hashes[-1],
            "chain head equals the last returned entry hash",
        ),
    ]


def _journal_teardown(state: _JournalState) -> None:
    state.journal.close()
    shutil.rmtree(state.directory, ignore_errors=True)


JOURNAL_APPEND = Scenario(
    component=COMPONENT,
    scenario_id="LLMWITNESS-JOURNAL-APPEND",
    setup=_journal_setup,
    operation=_journal_append,
    checks=_journal_checks,
    limitations=_LIMITS,
    teardown=_journal_teardown,
)


@dataclass
class _BundleState:
    directory: Path
    bundle: Path
    tampered: Path
    run_id: str


def _bundle_setup() -> _BundleState:
    directory = Path(tempfile.mkdtemp(prefix="fl-bench-"))
    run_id = generate_uuidv7()
    bundle = directory / "run.llmwitness-evidence.zip"
    with SQLiteJournalStore(directory / "journal.db") as journal:
        for index in range(20):
            journal.append(_envelope(run_id, verified=index % 2 == 1), "bench.effect")
        export_evidence_bundle(journal, run_id, bundle)
    tampered = directory / "tampered.zip"
    with zipfile.ZipFile(bundle) as source, zipfile.ZipFile(tampered, "w") as target:
        for name in source.namelist():
            data = source.read(name)
            if name == "journal.json":
                data = data.replace(b"bench.effect", b"bench.forged", 1)
            target.writestr(name, data)
    return _BundleState(directory, bundle, tampered, run_id)


def _bundle_verify(state: _BundleState) -> Any:
    return verify_evidence_bundle(state.bundle)


def _bundle_checks(state: _BundleState, results: Sequence[Any]) -> list[BenchDimension]:
    valid = sum(1 for result in results if result.valid and result.run_id == state.run_id)
    rejected = not verify_evidence_bundle(state.tampered).valid
    return [
        BenchDimension(
            "genuine-bundle-verifies",
            valid == len(results),
            f"{valid}/{len(results)} verifications accepted the exported bundle",
        ),
        BenchDimension(
            "entries-checked",
            all(result.entries_checked == 20 for result in results),
            "every verification walked all 20 journal entries",
        ),
        BenchDimension(
            "tampered-bundle-rejected",
            rejected,
            "a one-byte journal edit is rejected",
        ),
    ]


BUNDLE_VERIFY = Scenario(
    component=COMPONENT,
    scenario_id="LLMWITNESS-BUNDLE-VERIFY",
    setup=_bundle_setup,
    operation=_bundle_verify,
    checks=_bundle_checks,
    limitations=(*_LIMITS, "one 20-entry bundle; cost grows with entry count"),
    teardown=lambda state: shutil.rmtree(state.directory, ignore_errors=True),
)

SCENARIOS = (JOURNAL_APPEND, BUNDLE_VERIFY)
