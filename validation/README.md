# Validation

Everything behind the claims in `docs/limitations.md`: what was promised, which
data may be used for what, the harness that produces the evidence, and the
evidence itself.

None of this ships in the wheel.

```text
protocol/    the frozen protocol, its machine-readable copy, the calibration grid
manifests/   one entry per dataset: source, licence, key, checksum, split, family
harness/     corruption procedures, metrics, the runner, calibration, comparison
results/     what the harness produced, versioned by release
```

## Reading it

Start with [`protocol/protocol.md`](protocol/protocol.md). It states the
validation question, the dataset splits and their rules, what counts as a
known-correct key, the corruption tests, the metrics, and the rule that the
family is the statistical unit. `protocol/protocol.json` is the machine-readable counterpart.
`python -m scripts.check_validation_setup` checks their version, status, freeze
date and baseline, together with the manifest and dataset checksums.

[`manifests/datasets.json`](manifests/datasets.json) records every dataset:
where it came from, its citation, reviewed licensing information, its entity
and time columns, its sha256, its documented shape, its family, its split, and
how its correct key is known independently of `paneldx`.

## Running it

```bash
python3.12 -m venv .venv-validation
.venv-validation/bin/pip install -r validation/requirements.txt
.venv-validation/bin/pip install --no-deps -e .
.venv-validation/bin/python -m scripts.fetch_validation_data
.venv-validation/bin/python -m scripts.check_validation_setup
.venv-validation/bin/python -m validation.harness.cases --profile development
.venv-validation/bin/python -m validation.harness.comparison
```

Profiles: `smoke` for CI, `development` for the full run, `publication` at 200
shuffles (run for 0.6.0 as `v0.6.0-publication` and for the held-out split).

## Two rules the code enforces

**Held-out splits are opened once, under a plan recorded first.** The
`held_out` split was opened under protocol 3.28.0 and its result recorded in
3.30.4 (`results/held_out/v0.6.0/`); the `held_out_2` split of the locked final
test was opened under 3.33.0 and recorded in 3.33.1
(`results/held_out_2/v0.6.0/`). Both are now spent. No development profile can
select either, the downloader refuses `held_out` without `--include-held-out`
and refuses `held_out_2` outright, and only `locked_final.py
--open-held-out-2` runs on the latter.

**Related datasets share a split.** Every dataset carries a `family_id`, and a
family may not span two splits: two panels from one survey are not independent,
so calibrating on one would leak into a held-out result from the other. The
manifest check rejects a manifest that breaks this.

## Results

`results/development/v0.4.0/` and `results/development/v0.5.0/` hold the same
3,480 cases under each release, with `comparison.md` between them; the 0.6.0
runs (5,044 cases, thirteen panels) are under `results/development/v0.6.0-*`,
the latest being `v0.6.0-final`. `results/calibration/` holds the threshold
searches, `results/baselines/` the existing-tools comparison, and
`results/experiments/` every preregistered experiment. Directories are
versioned so a later release adds to the record rather than overwriting it.

`failures.json` lists every false rejection, every accepted broken key and
every case excluded for changing nothing.
