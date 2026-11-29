# Reproducing paneldx 0.6.0

Everything in the forthcoming paper and in `validation/results/` can be rebuilt
from this repository on one machine. This document is the recipe. The executable
half of it is `scripts/run_ci_locally.sh`, which runs every gate the project
applies to itself, in the order CI runs them, and prints a pass/fail table.

Two numbers to have in mind before starting: the full benchmark takes about
**35 minutes** on seven cores, and the 41-million-row scale gate needs
**about 9 GB of free memory** for the build and 8 GB to validate. Everything
else is minutes.

## 1. Environment

The validation environment is pinned. Install it exactly, then let the setup
check tell you whether what you have matches what was recorded.

```sh
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r validation/requirements.txt
pip install --no-deps -e .
python -m scripts.check_validation_setup
```

The last command ends with either `Ready: protocol 3.x.y (frozen)` or a list of
what differs. It compares the protocol document, `protocol.json` and the
dataset manifest against each other; checks that every recorded result carries
its provenance; and verifies the checksum of every panel already on disk. Do
not proceed past a `FAIL` here — a result produced in a mismatched environment
is not a reproduction.

The recorded environment is Python 3.12, numpy 2.5.2, pandas 3.0.5 on macOS;
`validation/results/*/*/environment.json` records the exact versions each run
used.

## 2. Data

Every panel is public and pinned by SHA-256 in
`validation/manifests/datasets.json`. The fetch command downloads what is
missing and refuses anything whose bytes do not match:

```sh
python -m scripts.fetch_validation_data                      # development + calibration
python -m scripts.fetch_validation_data --include-large      # + the 249 MB electricity archive
```

Four panels are derived from raw archives by scripts in `scripts/prepare_*.py`.
Each is deterministic — same archive, same bytes — and the manifest records the
checksum of the derived file, so a prepared panel that hashes differently is a
different panel.

**The held-out split** — `males`, `usseatbelts`, `municipalities`, `airfare`,
`jtrain`, `murder` — is not fetched by default and the benchmark refuses it
unless told, under protocol 3.28.0, to open it:

```sh
python -m scripts.fetch_validation_data --role held_out --include-held-out
```

## 3. The gates, all at once

```sh
./scripts/run_ci_locally.sh          # about five minutes
./scripts/run_ci_locally.sh --list   # print the steps and stop
```

Thirteen steps in CI's order: lint, formatting, complexity, README links,
release metadata, the pre-commit hooks, mypy, the unit and regression tests,
the data fetch and verification, the setup check, the validation tests, the
smoke benchmark, and the held-out exclusion check. Each step says what question
it answers before it runs. Steps continue after a failure and the table at the
end is the point.

## 4. The benchmark

```sh
python -m validation.harness.cases --profile development --out validation/results/development/<name>
python -m validation.harness.gate_a validation/results/development/<name>
```

The first command runs 5,044 cases — thirteen panels, thirteen corruption
procedures, ten seeds — on all but one of your cores, and writes `cases.csv.gz`
with one row per case plus the summary, environment and provenance files. The
second writes `gate_a.md` beside them: the eight-criterion table, every rate
with its not-assessable count, and every headline rate split by whether the
tool could judge the panel at all.

`--profile publication` is the same with 200 shuffles on the discovery null
instead of 3; `--profile smoke` is 175 cases in about a minute for checking
that the harness runs. `--workers 1` makes any of them serial and byte-identical
to the parallel run except for the timing columns.

**Gate A is not green in 0.6.0** and is not expected to be. Five of eight
criteria fail — 4a, 4b, 4d, 5 and 6 — and `gate_a.md` says so with their
numbers. The release claim is that the tool reports what it measured, not that
it passes.

## 5. The experiments

Each experiment in the forthcoming paper is a script under `validation/harness/`
and a folder under `validation/results/experiments/`, and each was preregistered
in `validation/protocol/protocol.json` — rule, threshold and decision recorded
in an amendment before the run — with the result recorded in the next amendment.
The amendment log is the audit trail; read `protocol.md` § Amendments from
3.14.0 onward for the 0.6.0 story in order.

| experiment | script | recorded in |
|---|---|---|
| the review workflow, end to end | `review_workflow.py` | 3.24.0 → 3.24.1 (blocked) → 3.25.0 (re-run) |
| the transition-level detector | `transition_experiment.py`, `transition_gates.py` | 3.26.0 → 3.26.1 (**failed**, 2 of 8 gates) |
| upper bound on day-one damage | `validation/results/experiments/upper_bound_*.txt` | 3.20.0 → 3.20.1 |
| the adaptive-tail oracle | `oracle_adaptive_*.txt` | 3.21.0 → 3.21.1, 3.22.0 → 3.22.1 |
| existing tools on the same cases | `validation/baselines/compare.py` (own environment) | 3.29.0 → `validation/results/baselines/` |
| the held-out split, opened once | `cases.py --profile publication` | 3.28.0 → 3.30.4 |
| anchor simulation, both fail rules | `active_anchor_sim.py` | 3.32.2 (`experiments/active_anchor/`) |
| anchor against real second sources | `real_source_anchor.py` | 3.32.1, re-scored in 3.32.2 (`experiments/real_source_anchor*/`) |
| the locked final test (`held_out_2`) | `locked_final.py` | 3.33.0 → 3.33.1 (`results/held_out_2/`) |

Both held-out splits are spent. Re-running them reproduces a recorded result;
it is not a new out-of-sample test.

Failed experiments are kept in full. The transition detector's code stays in
`paneldx/transitions.py` as the measured artefact behind a published negative
result, and is wired into no verdict.

## 6. The scale gate

```sh
python -m scripts.prepare_electricity_load --raw tests/validation/data/electricity_load.raw.zip \
    --grain quarter_hour --out electricity_15min.parquet
```

Builds the 41,437,378-row panel in about five minutes at 8.8 GB peak. Running
`validate_key` on it takes 147 seconds at 7.9 GB. **The statistical checks run
on a sample** — 540 of 140,256 periods, 0.48% of the rows — while the
structural checks see every row. `validation/results/scale/electricity_41M.md`
records exactly which checks saw what.

## 7. What "reproduced" means here

A reproduction has succeeded when `check_validation_setup` reports `Ready`, the
gate table from `run_ci_locally.sh` is thirteen passes, and a fresh benchmark
run under the same profile matches the committed one in every column except
`runtime_seconds`, `median_runtime_seconds`, `elapsed_seconds` and `workers`.
Verdicts, reasons, estimates and intervals are seeded and must match exactly.

If they do not, the first thing to compare is `environment.json`.
