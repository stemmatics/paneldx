# Contributing

Bug reports, new checks and better heuristics are all welcome.

## Setup

Python 3.11 or newer. A virtual environment is not optional here: on macOS the
system `python3` is older than the floor, so installing into it either fails or
silently tests a different interpreter from the one CI uses.

```bash
git clone https://github.com/stemmatics/paneldx.git
cd paneldx
python3.12 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev,full]"
pre-commit install --install-hooks
pre-commit run --all-files
```

`[full]` pulls in every extra, so the optional-dependency tests run rather than
skip. `[dev]` alone is enough to work on the core checks.

**Activate the environment before running the hooks.** The pre-push hooks use
whatever `python3` is on PATH, and calling `.venv/bin/pre-commit` does not put
the virtualenv there. A guard hook fails with one clear line if the interpreter
is too old, rather than an ImportError from inside a test module.

3.12 matches the pinned validation environment. Any 3.11+ interpreter works for
development; CI covers 3.11, 3.12 and 3.13.

The hooks are not optional infrastructure: a clone without them has no local
gate at all. `pre-commit install` reads `default_install_hook_types` and wires
both stages in one command. To confirm:

```bash
ls -l .git/hooks/pre-commit .git/hooks/pre-push
```

Commit is kept fast: whitespace, YAML/TOML, private-key detection, Ruff lint
and format. Push runs the local quality gate: validation-data checksums,
`pytest` with branch coverage, `mypy`, a wheel and sdist build with `twine
check`, and `pip-audit`. CI additionally runs the Python-version matrix,
dependency-floor checks, CodeQL, secret scanning and scheduled dependency
auditing. Expect the first push after a clone to take a minute. To run the
local gate by hand:

```bash
pre-commit run --hook-stage pre-push --all-files
```

`pip-audit` needs network access. It audits PanelDX's runtime dependency
closure, including the optional Excel and Parquet extras, rather than unrelated
development tools installed on your machine.

Python 3.11+. Runtime dependencies are `numpy` and `pandas` only, and that is
deliberate: this is a tool people run *before* choosing a modelling stack, so it
should never drag one in. Please do not add runtime dependencies without opening
an issue first.

## Tests

Unit and regression tests use synthetic data with known results, and run on
every supported Python version. Validation tests use the public panels
described in `validation/manifests/datasets.json` and downloaded by
`python -m scripts.fetch_validation_data`, which verifies every file against a
recorded sha256 and refuses anything else.

Validation runs in its own frozen environment, separate from the `[dev]`
extra:

```bash
python3.12 -m venv .venv-validation
.venv-validation/bin/pip install -r validation/requirements.txt
.venv-validation/bin/pip install --no-deps -e .
.venv-validation/bin/python -m scripts.fetch_validation_data
.venv-validation/bin/python -m scripts.check_validation_setup
```

`tests/validation/expected_results.json` records what paneldx reports today. It
is a regression record, not ground truth: read `validation/protocol/protocol.md` before
changing an entry, and never edit one to make a red test green.

## The benchmark

Behaviour changes are measured, not asserted:

```bash
python -m validation.harness.cases --profile smoke          # a couple of minutes
python -m validation.harness.cases --profile development    # the full run, ~4 minutes
python -m validation.harness.comparison                      # against the 0.4.0 baseline
```

Results land in `validation/results/` and are committed, failures included. If
a change moves a verdict, `comparison.md` has to show which ones and why.

Two rules the harness enforces, and that a patch must not weaken:

- **The held-out split is never evaluated.** Its structure and checksums are
  recorded; no profile can select it, the downloader refuses it without
  `--include-held-out`, and the manifest check rejects a family that straddles
  two splits.
- **Thresholds are fitted on the calibration split only**, under a grid frozen
  before results are seen (`validation/protocol/calibration_grid.json`).

Do not add private, identifiable or restricted data to the tests. The PopNet
workbook is not included in this repository. The case-study script accepts a
path to an authorised local copy.

If you add a detector, add a panel that provably triggers it and one that
provably does not.

## What makes a good check

Checks here answer a question about the data, not about a model:

- **Cheap.** It runs before training, so it cannot cost more than training.
- **Falsifiable.** Compare against a null. `paneldx` shuffles entity labels
  within each period; if your check cannot beat its own null, it is measuring
  the shape of the table rather than a defect.
- **Actionable.** A verdict should tell someone what to do next.

## Reporting a bug

Include the shape of the frame, the column dtypes and a minimal reproduction. A
synthetic frame that triggers the problem is worth more than a description of a
private one.

False positives are bugs. If `paneldx` rejects a key you know is correct, that is
worth an issue, and the panel that produced it (synthetic or anonymised) is the
most useful thing you can attach.

## Pull requests

- One change per PR.
- `pytest` green, and CI covers 3.11 / 3.12 / 3.13, each extra separately,
  and the declared dependency floors.
- Update the README if you change behaviour a user would notice.
- Add new thresholds to the relevant policy object.
- Explain why the threshold is needed and include a sensitivity check.
