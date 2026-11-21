# Fliorcie Bench

Local benchmark and conformance reporting for Fliorcie Community components.

The bench records reproducible local evidence: component, scenario, environment,
checks, timings, verdict, and limitations. It does not publish leaderboards,
claim universal performance, or train models.

## Boundary

- `FL-BENCH`: deterministic local benchmark records and Markdown/JSON reports.
- Bench reports are evidence, not marketing claims.
- Correctness decides the verdict. A scenario's checks inspect what actually
  happened; timing never makes a run pass.
- Raw prompts, credentials, customer data, and artifact bytes should be replaced
  with hashes or omitted. Every record is scanned for credential-shaped values.

## Quick Start

```bash
python -m pip install -e ".[dev]"                 # dependency-free core
python -m pip install -e ".[dev,llmwitness]"      # adds real LLMWitness scenarios
python -m pytest
fl-bench list
fl-bench run LLMWITNESS-JOURNAL-APPEND --iterations 200 --output journal.json
fl-bench render journal.json --output journal.md
fl-bench compare baseline.json journal.json --max-p50-regression 0.25
```

`run` and `demo` exit 0 when the run is VERIFIED and 1 otherwise. `compare`
exits 1 when a check that passed in the baseline now fails, the scenarios
differ, the current run did not pass, or p50 slowed past the limit.

The `llmwitness` extra installs LLMWitness from its GitHub source (pinned in
`pyproject.toml`) because no PyPI release has the journal and bundle APIs yet.

## Scenarios

| Scenario | Measures | Checks |
|---|---|---|
| `FL-BENCH-DEMO-SUM` | `sum(range(10))` | every run returned 45 |
| `LLMWITNESS-JOURNAL-APPEND` | one `SQLiteJournalStore.append` | the chain verifies, every append is recorded, the head is the last append |
| `LLMWITNESS-BUNDLE-VERIFY` | `verify_evidence_bundle` on a 20-entry bundle | every verification accepts the genuine bundle and walks all entries; a one-byte edit is rejected |

Every record also gets a `raw-secret-free-record` check. Each scenario runs
`--warmup` untimed iterations (default 10) before `--iterations` timed ones;
warm-up results are still checked.

Add a scenario with `fliorcie_bench.Scenario(component, scenario_id, setup,
operation, checks, limitations, teardown)` and `run_scenario(...)`.

## Verdicts and records

- **VERIFIED**: at least one check ran and all passed. **FALSE**: a check
  failed or crashed. **UNVERIFIED**: nothing was checked. The other values in
  `BenchVerdict` are the shared LLMWitness vocabulary, accepted when reading
  records produced elsewhere.
- Records (`fl-bench-record-v0.2`) store every duration plus mean, p50, p95,
  p99, stdev, min and max. `read_record` rebuilds the record and rejects it if
  any field is missing or mistyped, the summary statistics do not match the
  durations, or the verdict and `passed` do not match the checks. v0.1 records
  still load.
- Markdown reports escape record text, so a value cannot add headings, links,
  or code spans.

## Limits

- Timings come from one process on one machine; there is no concurrency,
  contention, or cross-machine normalization. `compare` notes when
  environments differ but cannot correct for it.
- Percentiles use nearest-rank on the measured runs, so p99 needs at least
  100 iterations to mean anything.
- The credential scan matches common token shapes only; it is not a
  data-loss-prevention tool.
- LLMWitness scenarios use synthetic envelopes on temporary SQLite files.
