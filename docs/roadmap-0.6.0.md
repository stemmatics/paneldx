# paneldx 0.6.0 implementation roadmap

Status: closed; superseded by protocol 3.27.0 (see "Definition of done" below)
Starting point: 0.5.2
Target: one tested 0.6.0 release, not several feature releases

This is the plan as written, kept as a record. Its checkboxes were not
maintained once Workstream A began; "Delivered" and "Deferred to 0.7.0" at the
end say what happened.

Build it through small reviewed branches. Publish only after every gate passes
together.

## Goal

Version 0.6.0 answers three questions the tool could not answer before:

1. Do ordinary columns behave as though the rows under one key value belong to
   one entity, whether or not anything is invariant?
2. Was this key manufactured by sorting each period and numbering the rows?
3. Does a feature carry information from after the period it is recorded in?

These are diagnostics, not proof. Persistence supports a key; it does not
establish one. A flagged feature is a lead to follow, not a verdict on how the
column was built.

## Why this shape

Through 0.5.x the only evidence a key could earn came from invariants and
counters. A panel whose columns all vary in time offered nothing, so the answer
was `inconclusive` — for seven cases in ten on the benchmark. That is the
tool's central weakness, and nothing else is worth building until it is fixed.

Three things that were planned for 0.6.0 are not here. Key-discovery
search-bias correction needed 200 complete candidate searches per panel at a
900-second budget, up to fifty hours for one panel; it returns in 0.7 with a
feasible null. The full machine-learning leakage suite moves to 0.7, keeping
only the future-information detector, which is the part that finds a leak no
split rule can catch. Hausman and Mundlak are cut outright: `linearmodels` and
R's `plm` already implement them, and a specification test says nothing about
whether rows were linked to the right entity.

## Rules for the whole release

- [x] Do not run paneldx on the registered held-out datasets.
- [x] Amend the validation protocol before running new benchmark results.
- [ ] Freeze measures, thresholds, splits, seeds, permutations and decision
      rules before comparing alternatives.
- [ ] Keep 0.5.2 output reproducible as the regression baseline.
- [ ] Keep `fail` reserved for contradiction: declared rules, duplicate cells,
      or the fingerprint.
- [ ] Keep every check usable without an optional dependency.
- [ ] Every report must include evidence, limitations and a useful next step.
- [ ] All benchmark summaries must be family-weighted and carry uncertainty.
- [ ] Record no accuracy claim from development data as if it were held-out
      validation.

## Work order

A workstream may not start until the previous gate is green in CI. A gate is a
test, not an opinion. The order is 0, A, B, B2, C, D, E.

### Workstream 0 — Secure and redirect

- [x] Branch `release/0.6.0`; commit the working tree in three commits.
- [x] Protocol amendment 3.1.0: section 10 becomes persistence evidence, rekey
      fingerprint and future information; panel models removed; sections 11-13
      kept; date and reason recorded in section 9 and `protocol.json`.
- [x] Rewrite `experiments-0.6.0.json` for the new diagnostics.
- [x] Rewrite this file; move deferred work to `docs/roadmap-0.7.0.md`.
- [x] Remove the `econometrics` extra: nothing uses it.
- [x] Protocol amendment 3.2.0: Benjamini-Hochberg, alpha 0.05 and 199
      permutations for persistence. The 3.1.0 combination could support no
      column at all.
- [x] Protocol amendment 3.3.0: target reconstruction added as a fourth
      diagnostic, with its block in `experiments-0.6.0.json`.
- [ ] Close Dependabot #9 and #10 with the pin reason; merge #1, #3, #8, #11.
- [ ] **Gate 0**: CI green on `release/0.6.0`; `check_validation_setup` passes
      against the current protocol.

### Workstream A — The engine

The only workstream that cannot slip.

- [ ] `paneldx/evidence.py`: per numeric column, within-entity lag-1
      correlation over adjacent periods, gaps excluded; shuffled reference by
      permuting entity labels within each period; report observed, null mean,
      null sd, gap and permutation p.
- [ ] Categorical stability: share of adjacent within-entity steps with an
      unchanged value, against the same null; skip columns with more than half
      their values distinct.
- [ ] `ColumnEvidence` dataclass; `KeyReport.evidence`; `evidence_frac` becomes
      the share of usable columns with p <= alpha after Benjamini-Hochberg.
- [ ] Write the verdict table into `docs/how-it-works.md` **before** coding:
      `pass` at 40% supporting and at least 2 columns; `warn` from 15%;
      `inconclusive` below that or with fewer than 3 usable columns; `fail`
      only from declared rules, duplicates or the fingerprint.
- [ ] Policy: add `alpha`; remove `minimum_null_gap`,
      `supported_evidence_fraction` and `weak_evidence_fraction` as measurement
      thresholds, recording them under Removed.
- [ ] `paneldx/fingerprints.py`: the three signature conditions, reason
      `positional_key_detected`, exit code 1, message naming the sort column.
- [x] Contaminated-fraction estimate with a bootstrap interval and the
      entities behind it; the stranger check; both gated on identifiability.
- [x] `paneldx review`: a person labels the flagged entities; answers bound to
      the file by SHA-256; the estimate re-fitted around confirmations; both
      estimates always reported.
- [x] Protocol 3.7.0: criterion 4 replaced post hoc and labelled so; `warn`
      split by reason for scoring; `flag_rate` beside unsafe acceptance;
      `python -m validation.harness.gate_a <run>` evaluates all eight criteria.
- [ ] Keep the measurement states working on the new path.
- [ ] Sampling: `sample_entities` default 5,000, noted in the report. One
      million rows by twenty columns audited in under thirty seconds at twenty
      shuffles.
- [ ] Tests: AR(1) panels at rho 0.9, 0.5 and 0.0; a thousand-entity panel with
      no invariant column, which must `pass` when keyed correctly and report
      `positional_key_detected` when rekeyed.
- [ ] **Gate A**, eight criteria, all measured on one recorded development run:
      1. correct-key inconclusive at most 20% under `invariant_column_removal`;
      2. false rejection 0 on documented keys, on raw files and harness frames;
      3. rekey caught 10 of 10, counting only rekeys that moved at least half
         the rows;
      4a. keys broken beyond doubt (rekey, full shuffle, partial 0.5, merge
          0.05 and 0.10): unsafe acceptance no higher than v0.5.0;
      4b. lightly damaged keys (partial 0.01–0.20, merge 0.01): the
          contaminated-fraction estimate within 0.05 of the planted level, with
          the interval covering it, on every panel with at least 20 entities;
      4c. the inconclusive rate printed beside every rate;
      5. `partial_corruption` acceptance non-increasing from 1% to 50% and
         strictly lower at 50%;
      6. on panels whose clean estimate is below 0.05, at least 80% of
         `partial_corruption` 0.10 cases flagged.
      Coverage at least 90%.

      Criterion 4 as first written failed on run `v0.6.0-gateA` and stays on
      record as failed. It compared against a v0.5.0 figure that was low
      because v0.5.2 declined to judge 70% of cases. Protocol 3.7.0 replaced
      it, post hoc and labelled so.

### Workstream B — Future-information detector

- [ ] `paneldx/future_info.py`: per feature, out-of-fold score predicting the
      target at t-1 against the score at t, under entity-grouped folds; flag
      when the earlier score exceeds the later one by the declared margin; also
      flag a feature whose within-entity change precedes the target's.
- [ ] A linear scorer in the base install; when the `ml` extra is present, also
      score with the non-linear model from B2 and report both.
- [ ] CLI: runs automatically with `--target` when a key and time column are
      present; its own section in the text and HTML reports; reason code
      `future_information`.
- [ ] Tests: five planted future features and five clean sticky targets that
      must not be flagged.
- [ ] **Gate B**: 5 of 5 planted caught, 0 of 5 clean flagged, at default
      settings, on three seeds.

### Workstream B2 — Non-linear target reconstruction

Needs the `ml` extra, which already exists. Scope is the reconstruction check
only: `target_leakage()` stays as the quick linear screen, and the suite below
is opt-in, abstaining with the install command when the extra is absent. May run
in parallel with C, since it does not depend on the new datasets.

- [ ] `paneldx/leakage.py` with `target_leakage_suite(df, target, features, *,
      key=None, time_col=None, task="auto", methods=("linear", "nonlinear"),
      split="auto", random_state=0)`.
- [ ] Models fixed by `experiments-0.6.0.json`: ridge or logistic regression for
      the linear view, a shallow HistGradientBoosting model for the non-linear
      one. No tuning on an evaluation fold; every seed recorded.
- [ ] `paneldx/splits.py`: entity-grouped folds and forward-time folds with a
      gap. Every generated fold is checked for entity overlap and future-to-past
      leakage before it is used. Both views reported separately.
- [ ] Preprocessing fitted inside each training fold only.
- [ ] Scores: out-of-fold R2 and MAE against a constant baseline for regression;
      ROC AUC, balanced accuracy and log loss for classification. Every fold and
      repeat kept, mean and spread reported.
- [ ] A panel-aware permutation control for serial targets, because a target
      predictable from its own past is not a leak.
- [ ] Report wording says "target reconstruction" or "possible leakage". A
      strong non-linear fit never asserts how a feature was made.
- [ ] `inconclusive` when the panel is too small for the requested split, or the
      `ml` extra is missing.
- [ ] Synthetic cases: linear sum, weighted sum, product, XOR, threshold, ratio,
      square, absolute value, piecewise, periodic, direct copy, lagged and future
      target, post-outcome variable, entity-ID proxy. Controls: null features and
      legitimately predictable autoregressive and trending targets.
- [ ] **Gate B2**: every non-linear planted case the linear model misses is
      caught by the non-linear one; every control reported as not leakage; no
      fold ever holds an entity or a future period on both sides, asserted in
      tests; the base install without `ml` abstains cleanly.

### Workstream C — Datasets from other domains

- [x] UCI Beijing Multi-Site Air Quality, station x day, `development`.
- [x] UCI ElectricityLoadDiagrams 2011-2014, client x month, `development`; the
      249 MB raw archive is for the scheduled stress job, the prepared panel is
      565 KB.
- [x] UCI Online Retail II, customer x month, `development` (the customer case
      the tool is pitched at).
- [x] MIMIC-IV Clinical Database Demo, outpatient measurements, subject x visit
      date, `external`: registered, checksummed, not evaluated, refused by the
      fetcher without `--include-external`.
- [x] Each registered with source, DOI, licence, raw and prepared checksums,
      bytes, shape, key, period, family and split before paneldx ran on it
      (protocol 3.8.0). Licences read from the source pages on 2026-09-06.
- [x] One deterministic `scripts/prepare_<dataset>.py` each; byte-identical on
      rerun; the fetcher downloads the raw archive, verifies it, prepares, and
      verifies the prepared file.
- [ ] **Gate C**: fetch and setup checks pass with 21 registered datasets; the
      three new development panels run through the development profile; no
      `external` or `held_out` verdict exists anywhere in the repository.
      (Setup and fetch checks pass; the development run is Gate A2's.)

### Workstream D — Benchmark and record

- [ ] Add the `future_information_injection` corruption procedure.
- [ ] Run the development profile on every panel; commit
      `validation/results/development/v0.6.0/` with a comparison against 0.5.2.
- [ ] Run the publication profile once at 200 permutations.
- [ ] Update `docs/limitations.md` with the new numbers and what they are not.
- [ ] **Gate D**: results committed and byte-reproducible from one command.

### Workstream E — Output and release

- [ ] `report.to_dict()` and `to_json()` against a versioned schema; `--json`.
- [ ] README rewritten around three checks, each with one honest limitation.
- [ ] CHANGELOG with a plain-language note on what this means for verdicts.
- [ ] Bump the version, tag, publish, archive. One reviewed merge to `main`.

## Definition of done — superseded by protocol 3.27.0

The list below is what this document originally required. It is kept so the
gap between plan and outcome is visible, not edited to fit.

- [ ] ~~Gates A, B, B2, C and D green.~~ **Not met, and 0.6.0 ships regardless.**
  Gate A is not green: five of eight criteria fail in the latest full run (4a,
  4b, 4d, 5, 6) and are published as failures with their numbers. Gates B and
  B2 were never started. Workstream C registered the four panels above; its
  datasets beyond the one customer-shaped panel were not started. All three
  are deferred to 0.7.0.
- [x] Protocol 3.1.0 predates every recorded 0.6.0 result.
- [x] Held-out split unopened at the freeze. It is opened once afterwards, under
  a plan recorded before the first file is read.
- [x] No Hausman or Mundlak code, documentation or protocol text remains.
- [ ] Every claim in the README matches a committed result — the last
  publication step, still to do.

**What 0.6.0 is instead.** The publication release. Its claim is not that the
tool passes its own benchmark; it is that the tool tells the truth about what it
measured, including where it failed. Protocol 3.27.0 records the shipped scope,
the frozen method and the deferrals in full.

### Delivered

- Workstream A, the engine: persistence evidence, the contaminated-fraction
  mixture, the trimmed-mean entity score, the near-flat column rule, two-axis
  sampling, the rekey fingerprint.
- The rise-based contamination verdict with three reference sources and an
  eligibility rule for the within-file one.
- The `not_verified` contract: a pass with nothing independent behind it is
  never called fine.
- Review mode with pair and history scope, candidate selection that does not
  depend on the detector, and human discovery reported separately from model
  detection.
- Workstream D, benchmark and record: the parallel runner, eight-criterion
  Gate A with abstentions counted, and every experiment preregistered.
- JSON output.

### Deferred to 0.7.0

- Workstream B, the future-information detector. Not started.
- Workstream B2, non-linear target reconstruction. Not started.
- Workstream C, datasets from other domains beyond the one customer-shaped
  panel. Not started. The measured need is recorded: eleven of thirteen
  benchmark panels have 100% period-to-period ID recurrence, and the one
  customer-shaped panel is where every method fails.
- Relinking and its search-bias correction, cross-column validation,
  three-period consistency, one-to-one constraints, conditional dynamics — the
  conditional next steps named in protocol 3.26.0 and not started.
- A stored trusted-baseline reference source and an exit/re-entry generator for
  entity splits.

### Kept as an experimental artefact, not a feature

`paneldx/transitions.py`, the transition-level detector. It failed two of its
eight preregistered gates (protocol 3.26.1) and is wired into no verdict. It
stays in the tree because it is the measured object behind a published negative
result, and because it recovered the first no-anchor signal for day-one damage
this project has seen — AUROC 0.91 on electricity and 0.86–0.99 on balanced
panels, and 0.62–0.65 on the customer-shaped panel where it does not work.
