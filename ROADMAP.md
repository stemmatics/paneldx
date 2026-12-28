# Roadmap

This roadmap shows the planned direction of `paneldx`. Version numbers are
checkpoints, not fixed deadlines. Plans may change when testing finds a more
important issue.

## Current release: 0.7.0, Paper 1 (no language models)

Make the tool declare more of what a user knows, and make anchor lookups safe
to rely on. In outline, with details in
[docs/roadmap-0.7.0.md](docs/roadmap-0.7.0.md):

- **Curated domain packs** that declare invariants, counters and orderings
  automatically for common panel types: hospital and patient, laboratory,
  finance (including recycled tickers), geography (code-change lists),
  education and HR.
- **Source cards**: a record of a lookup source and its *measured* error, with
  any stated error below the measured bound refused.
- **A shape-aware lookup rule**, so an anchor's lookups fit how the panel and
  its source are shaped. Evaluated in E1 and dropped: it let renumbered keys
  through (gate E1-e).
- **A natural-experiments study** of real, documented ID breaks.
- **Prevalence study, part A**: how often keys are broken in practice.
- **A new locked test** on a third held-out split, `held_out_3`.

All three preregistered studies ran once on the frozen code and are published
as found. No primary natural-experiment claim (C1-C4) was met: the file-only
checks caught 0 of 23 documented real ID breaks, and the anchor failed a key
only with a 1% source error and 100 lookups (C5). On the `held_out_3` locked
test the packs did no harm but lowered no unsafe acceptance, and source cards
held their bound where usable. Prevalence half A put the corrected share of
public panels with a broken ID column at 0.063, by AI labels and assuming the
undecided rows are like the decided ones. See `CHANGELOG.md`.

## Next: 0.8.0, Paper 2 (language models)

Whether language models can do safely what a person does today, measured against
what 0.7.0 achieves without them: an LLM dispute judge for lookup disagreements,
LLM-proposed rules, a fine-tuned open model (Qwen3.5-2B), prevalence study part
B, and a held-out split of its own. Outline in
[docs/roadmap-0.8.0.md](docs/roadmap-0.8.0.md).

## Previous: 0.6.0, the publication release

0.6.0 was frozen under protocol 3.27.0 and tested once on panels nobody in the
project had used (3.33.1). It ships persistence evidence, the rekey
fingerprint, the rise-based contamination verdict, the `not verified`
contract, review with pair and history scope, JSON output, and anchor lookups
in the system that issued the IDs, with a fail test that holds for a source
wrong on fixed IDs. Gate A is not green on any split, and that is published
with its numbers. The locked final test's main lesson is that a source's error
has to be measured, not taken from its documentation; the guide now says so.
See `docs/roadmap-0.6.0.md` for how the scope was reached and `CHANGELOG.md`
for what changed.

## Later

A monitor, integrations and the workspace app, each one version later than
previously planned.

## History

Version 0.4.0 is the behavioural baseline. Version 0.5.0 changed what the
verdicts mean: `fail` says the data contradicts the key, and a shortage of
supporting evidence says `inconclusive`. It also adds the validation
foundation, the dataset collection, the corruption benchmark and the first
calibrated threshold.

## 0.4.x: validation foundation

Delivered in 0.5.0:

- Drafted the validation protocol (`validation/protocol/protocol.md`) and its
  machine-readable form (`validation/protocol/protocol.json`).
- Separated development, calibration, held-out and external splits, with a
  family rule that stops related panels straddling two of them.
- Recorded dataset sources, citations, licences, checksums, shapes and key
  columns for seventeen datasets (`validation/manifests/datasets.json`).
- Kept regression expectations separate from scientific results
  (`tests/validation/expected_results.json`).
- Pinned the validation environment and added a single command that reports
  whether an installed environment matches it.
- Built the corruption benchmark: twelve reproducible corruption procedures, family-level
  metrics, one command, results committed.

## 0.5.x: evidence and thresholds

Delivered in 0.5.0:

- `fail` means there is evidence against a key.
- `inconclusive` when the data does not provide enough evidence.
- Users can declare invariant and monotone columns.
- One threshold calibrated, on the calibration split only.

Still open:

- Seed-stability and ablation reporting beyond the sensitivity curve.
- A second calibrated threshold, if the calibration split grows enough to
  support one.

## 0.5.1: maintenance

- Fix README file links on PyPI by using GitHub URLs pinned to `v0.5.1`.
- Add a check for relative, missing and incorrectly versioned README links.
- Check that the Git tag, package version, citation and Zenodo metadata agree.
- Add the Zenodo concept DOI after repairing the GitHub integration.
- Refresh GitHub Actions that still use the deprecated Node.js 20 runtime.
- No diagnostic behaviour or scientific thresholds change in this release.

The 0.5.0 PyPI page keeps its broken links: a released description cannot be
edited. Only a later release can carry the fix.

## 0.5.2: maintenance

- Correct the Zenodo concept DOI after the repaired GitHub integration created
  a new archive family.
- Record the concept DOI in `CITATION.cff` and check it before release.
- Refresh the remaining release action that used the old GitHub Actions runtime.
- No diagnostic behaviour or scientific thresholds change in this release.

## 0.6.0: the publication release

Delivered: see "Current release" above. The held-out split (3.30.4) and the
second held-out split of the locked final test (3.33.1) were each opened once
and are now spent.

## 1.0

Version 1.0 will be considered when the public API, validation protocol and
supported scientific claims are stable.

## Working principles

- Correctness and reproducibility come before release dates.
- Public examples used during development are not held-out evidence.
- PopNet remains a motivating case study and is not validation ground truth.
- Results will include failures, inconclusive cases and known limitations.
- Claims will remain within what the benchmark results support.
