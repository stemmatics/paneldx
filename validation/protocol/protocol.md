# Validation protocol

**Protocol version 3.35.2 — frozen 2026-09-04. Baseline: paneldx 0.4.0.**

Machine-readable form: [protocol.json](protocol.json). Dataset facts:
[datasets.json](../manifests/datasets.json).

This protocol was written before calibration and held-out evaluation. Existing
public and synthetic panels are classified as development data: they had
already been examined, and the current thresholds were chosen with them in
view, so nothing here can be read as an out-of-sample result about them. What
this document fixes in advance is the work that has not happened yet — which
data may be used to answer the validation question, what would count as a
wrong answer, and how a rate may be computed — so that future results cannot
be reshaped by whatever the tool happens to report.

**Status.** Version 1.0.0 was frozen on 2026-09-04 before calibration. Version
1.1.0 then populated the calibration and held-out splits. Calibration was run
against version 1.1.0. Versions 1.2.0 to 2.0.0 record amendments made after
calibration but before any held-out evaluation. The original freeze date is
retained, and all amendments are listed in section 9. Sections 10 to 13 were
added for the 0.6.0 diagnostics and were written before any 0.6.0 result
existed; 3.1.0 replaced the diagnostics they name, 3.2.0 corrected how
persistence is tested, 3.3.0 added target reconstruction and 3.4.0 corrected
what persistence may conclude and how the fingerprint is tested — the last of
these after the first development run, on development data only.

Release 0.4.1 altered no threshold, no status rule and no verdict. Release
0.5.0 changes what the verdicts mean and, on the strength of the calibration
recorded in section 6, one threshold. Every case whose verdict moved is listed
in `validation/results/development/v0.5.0/comparison.md`.

---

## 1. The validation question

> Given a longitudinal table and a proposed entity key, does `paneldx` reach
> the right conclusion about whether the rows under one key value describe one
> entity over time?

Three answers count as right, and they are not interchangeable:

- The key is correct and `paneldx` does not reject it.
- The key is broken and `paneldx` rejects it.
- The evidence is too thin to decide and `paneldx` says so.

Two answers count as wrong:

- **False rejection.** A key that is known to be correct is reported `fail`.
- **False acceptance.** A key that is known to be broken is reported `pass` or
  `warn`.

Declining to answer is a third outcome, not a success. A diagnostic can drive
both error rates to zero by returning `inconclusive` on everything, so the
inconclusive rate is reported next to the error rates every time either is
reported.

Out of scope for this protocol: whether the counter, leakage and persistence
checks are individually accurate. Those are diagnostics whose ground truth is
not available for public panels. They are exercised by the unit and regression
suites, not measured here.

---

## 2. What "the correct key is known" means

A dataset may only be used to measure an error rate if its correct entity key
is established **independently of anything `paneldx` reports**. Three bases are
recognised, recorded per dataset as `correct_key_evidence.basis` in
[datasets.json](../manifests/datasets.json):

| Basis | Meaning | May be used for error rates |
|---|---|---|
| `documented` | Upstream documentation names the entity column, and the file matches the documented shape: the stated number of entities and periods, and no duplicate entity-period rows. | Yes |
| `constructed` | The panel was generated with a known key, or corrupted from one by a recorded transformation. | Yes |
| `unknown` | The key is a candidate, however well supported. | No |

Two things are deliberately excluded from this definition. A key is not
"correct" because `paneldx` gave it a `pass`; that is the claim under test.
And a key is not "correct" because it looks plausible; `Disease + Opening time`
in the PopNet workbook is the best-supported candidate found by search and is
recorded as `unknown`.

For the four public panels the basis is `documented`: the `plm` reference
manual names the entity column, and each downloaded file was checked to match
its documented shape (see `shape` in the manifest, verified against the exact
bytes named by the recorded sha256).

---

## 3. Dataset splits

Every dataset carries exactly one `role` in [datasets.json](../manifests/datasets.json).

### development

Panels used while writing the rules and choosing the thresholds. **Results on
development data are not evidence of accuracy** and may not be reported as an
error rate.

**Grunfeld, EmplUK, Produc and Gasoline.** All four were in use before this
protocol was written, and all four informed the current thresholds. Earlier
documentation called them "external"; that was wrong, and 0.4.1 corrects it.

### calibration

The only split on which thresholds may be fitted. **Used once, on
2026-09-04**, under the grid in `calibration_grid.json`; the result is
`results/calibration/v0.5.0/calibration.json`.

That calibration is **exploratory, not preregistered**. The grid was written
before the run, and the 0.4.0 threshold values it is measured against are
frozen inside it rather than read from the running policy, so a later change to
a default cannot rewrite what was compared. But it was not registered anywhere
a third party could check beforehand, and the results have since been seen.
Preregistration applies to the held-out evaluation, which has not happened.

| Dataset | Family | Panel |
|---|---|---|
| `cigar` | `baltagi_us_state_cigarettes` | 46 US states x 30 years |
| `crime` | `cornwell_trumbull_nc_crime` | 90 North Carolina counties x 7 years |
| `laborsupply` | `psid` | 532 individuals x 10 years |
| `parity` | `coakley_fuertes_smith_parity` | 17 countries x 104 quarters |
| `snmesp` | `alonso_borrego_arellano_spain_firms` | 738 Spanish firms x 8 years |
| `sumhes` | `penn_world_table_mark5` | 125 countries x 26 years |

`parity` has 17 entities, below `minimum_entities`, so it can only ever return
`inconclusive`. It is kept deliberately: a calibration set made only of panels
large enough to judge would never exercise the rule that refuses to judge.

Three candidates were checked and rejected, recorded in
`datasets.json` under `excluded_candidates`:

- **`Wages`** (plm) — the distributed CSV has no entity column and no time
  column; the panel index is implicit in row order. A key rebuilt from row
  position is the exact defect this tool detects, so it cannot supply ground
  truth.
- **`RiceFarms`** (plm) — carries `id` but no time column.
- **`Fatalities`** (AER) — same family as the held-out `usseatbelts`; both are
  US state-year traffic-fatality panels derived from FARS.

### held_out

Registered, and evaluated exactly once after the method is frozen.

| Dataset | Family | Panel |
|---|---|---|
| `males` | `nlsy_young_men` | 545 young men x 8 years |
| `usseatbelts` | `us_traffic_fatalities` | 51 US states x 15 years |
| `municipalities` | `swedish_municipalities` | 265 Swedish municipalities x 9 years |
| `airfare` | `us_dot_airline_fares` | 1,149 airline routes x 4 years |
| `jtrain` | `michigan_training_firms` | 157 Michigan firms x 3 years |
| `murder` | `us_state_murder_rates` | 51 US states x 3 years |

The split is **registered and not evaluated**. It is not "untouched", and
saying so would be false: each file was downloaded once, its row, column,
entity and period counts recorded, its sha256 taken, and it was checked for
duplicate entity-period pairs. That is structural inspection, and it is what
makes the registration verifiable rather than a promise.

What has *not* happened: **`paneldx` has not been run on any of them, and no
verdict for any of them exists.** They are not fetched by default, and naming
one is not enough — `scripts/fetch_validation_data.py` refuses to touch the
split without `--include-held-out`, and no benchmark profile can select it.

Rules:

- Held-out data must not be used to choose or adjust any threshold, rule,
  status boundary, default or heuristic.
- Held-out **verdicts** must not be inspected before the freeze. Not to sanity
  check, not to debug, not "just to see". Structure — shape, checksum,
  duplicate pairs — may be recorded, and has been; that is what registration
  means here.
- The split is opened once. If a defect is found afterwards and the method
  changes, the split is spent: the results become development results, and a
  new held-out split is required.
- `protocol.json` records `held_out_opened_at`. It is `null` until the day the
  split is opened, and that date is never rewritten.

### external

Cross-domain panels from outside econometrics — clinical, operational,
administrative — to test whether the method generalises past the family of
datasets it was built on. **Empty at version 1.1.0.** Every dataset above is an
econometrics panel, which is itself a limitation on anything measured here.

### Families

Every dataset carries a `family_id` naming the source it was drawn from, and
**a family may never span two splits**. Two panels built from one survey are
not independent: calibrating on one would leak into a held-out result from the
other. The manifest check enforces this, and it is why `Fatalities` was dropped
rather than kept alongside `usseatbelts`. Families also decide how rates are
resampled — see section 5.

### case_study

Illustrative only, never counted in any metric. See section 7.

---

## 4. Corruption tests

Public panels supply correct keys. Broken keys have to be manufactured, and
the manufacturing has to be recorded, or a false-acceptance rate means nothing.
Each test takes a panel whose key is correct, applies one transformation with a
recorded seed, and asserts what should happen. The full list is in
`protocol.json` under `corruption_tests`; in summary:

A corrupted key has exactly two safe outcomes, and `warn` is not one of them:

- **Safe stop** — `fail` (the tool rejected it) or `inconclusive` (the tool
  declined to judge). Neither invites a user to model on the key.
- **Unsafe acceptance** — `pass` or `warn`. Both hand back a key the user may
  proceed with, and both count towards `false_acceptance_rate`. This matches
  section 1: `warn` means "weak, inspect by hand", which on a key that is known
  broken is an invitation to argue with the evidence.

| Corruption | What it does | Levels | Safe outcome |
|---|---|---|---|
| `positional_rekey` | Sorts each period by a value column and keys on row position — the PopNet defect | full | safe stop |
| `within_period_shuffle` | Permutes entity labels independently within each period | full | safe stop |
| `entity_merge` | Collapses pairs of distinct entities onto one label | 1, 5, 10% | safe stop |
| `entity_split` | Splits an entity's rows across two labels at a random period | 1, 5, 10% | safe stop |
| `partial_corruption` | Shuffles labels for a fraction of entities | 1, 2, 5, 10, 20, 50% | safe stop, plus the sensitivity requirement below |
| `duplicate_entity_periods` | Duplicates a share of entity-period rows | 0.5, 1, 2, 5, 10% | `fail` above the duplicate limit, unchanged below it |
| `missing_entity_keys` | Blanks the entity key on a share of rows | 0.5, 1, 2, 5, 10% | unchanged, or `inconclusive` once too little is left |
| `missing_time_values` | Blanks the time column on a share of rows | 0.5, 1, 2, 5, 10% | unchanged, or `inconclusive` once too little is left |
| `panel_attrition` | Drops entities out of the panel from a random period on | 5, 10, 20% | unchanged, or `inconclusive` once too few transitions remain |
| `period_gaps` | Deletes rows to open gaps in entity histories | 5, 10, 20% | unchanged, or `inconclusive` once too few transitions remain |
| `invariant_column_removal` | Drops invariant columns one at a time | 1, 2, 3 columns | **never `fail`** — only the evidence was removed, not the key |
| `feature_poor_panel` | Keeps the correct key, reduces the panel to a few time-varying columns | 1, 2, 3 columns | **never `fail`** — the key is correct, so a `fail` here is a false rejection |

Naming an exact status for a broken key would be stricter than the framework in
section 1, which asks whether the tool stopped, not which kind of stop it
reached. So the requirement on a broken key is a **safe stop** — `fail` or
`inconclusive` — and `pass` or `warn` is the miss.

The last two rows are not corruptions of the key at all; they corrupt the
*evidence* available about a correct key. `feature_poor_panel` is the Produc problem made
into a test: a panel can be perfectly well keyed and still offer almost nothing
for the key to explain, and a diagnostic that answers `fail` there is wrong.
`duplicate_entity_periods` is the opposite case: duplicate entity-period cells
are a structural contradiction, so `fail` is correct there.

**How a corruption level is reported.** Statuses are not ranked. `inconclusive`
is not a severity between `warn` and `fail`; it is a refusal to judge, and
placing it on a scale with the three verdicts invents an ordering the tool does
not have. Averaging such ranks would then produce numbers — a mean severity of
1.7 — that correspond to nothing.

So at each corruption level, for each dataset, the harness reports the
distribution and two rates derived from it:

| Reported | Meaning |
|---|---|
| `pass`, `warn`, `inconclusive`, `fail` | count and proportion of runs at that level |
| `unsafe_acceptance_rate` | (`pass` + `warn`) / runs |
| `safe_stop_rate` | (`fail` + `inconclusive`) / runs |

The two rates sum to 1 and are the only aggregates taken. The four counts are
published beside them, because the rates alone cannot distinguish a tool that
rejects a broken key from one that declines to judge it.

**The sensitivity requirement**, stated on those proportions rather than on a
rank: across the declared corrupted fractions in increasing order, a dataset's
`unsafe_acceptance_rate` must be non-increasing, and strictly lower at the
largest fraction than at the smallest. More damage must never make the tool
more willing to accept the key, and the curve must move at all. A flat curve is
a reported failure of sensitivity, not a pass. This is assessed on one panel at
a time and is never pooled into a rate across panels.

Two properties matter more than any single expectation. A corruption that is
undetectable in principle must not be counted as a miss: shuffling labels in a
panel whose columns are all time-varying removes nothing detectable, so
`inconclusive` is correct there, which is why it counts as a safe stop. And `partial_corruption` is the sensitivity curve — a diagnostic
that only catches total corruption is close to useless on real data, where a
broken join damages part of a panel.

The harness is `validation/harness/corruptions.py`. The runner records the
requested and achieved levels. Cases that do not achieve the requested
corruption are retained as `NO_EFFECT` and excluded from scoring.

---

## 5. Evaluation metrics

Defined formally in `protocol.json` under `primary_metrics`.

**Key validation (primary):**

- `false_rejection_rate` — known-correct keys reported `fail`.
- `false_acceptance_rate` — corrupted keys reported `pass` or `warn`.
- `inconclusive_rate` — reported whenever either error rate is reported.

**Key discovery (planned, 0.6.x):** `top_1_key_recovery`,
`top_3_key_recovery`, `equivalent_partition_recovery`.

*Note, 2026-12-01.* These three were measured on the development panels and
on synthetic panels under a plan committed before the run, with refusal and
false discovery on the same panels with the key removed:
`validation/results/experiments/discovery/` (plan.md, summary.md). Development
data only; not an amendment, and nothing above is changed by it.
A second run after fixes (plan_v2.md, v2/summary.md) re-measured them on the
development panels and, as a confirmation set, on the calibration panels.

`false_acceptance_rate` is the `unsafe_acceptance_rate` of section 4, and
`inconclusive_rate` is read off the same four counts. Neither is published
without them.

### The statistical unit is the dataset

This is the rule that decides whether a reported rate means anything.

Every corruption of a panel, and every seed used to produce one, is a rerun on
the same table: the same columns, the same entity count, the same invariant
structure for the key to explain. Ten corruptions of Produc are ten
observations about Produc, not ten observations about panel data. A denominator
that counts them as ten independent datasets reports an interval narrower than
the evidence supports.

So:

1. **Average each corruption procedure first.** Within a dataset, take the mean
   over one procedure's levels and seeds, then the mean over the procedures.
   Weighting every case equally makes the rate depend on how many levels a
   procedure happens to declare: `partial_corruption` has six and
   `positional_rekey` has one.
2. **Then the dataset is one number**, whatever the number of runs behind it.
   Never pool cases across datasets into one numerator and denominator.
3. **Combine by family, not by dataset.** A family contributes one value, the
   mean over its datasets. Two panels from one survey are one observation, not
   two.
4. **Intervals come from the family level.** Report a cluster or hierarchical
   bootstrap that resamples families. With *k* families the interval is
   governed by *k*, and it should look as wide as *k* deserves.
5. **Wilson intervals are for the one-per-family case only.** They apply when
   each family contributes a single independent binary outcome — "was the
   documented key rejected?" — and nowhere else.
6. **Report the denominators.** Every rate is published as a count over a
   denominator with *k* named, alongside the number of runs behind it, never as
   a bare percentage.

Every family currently holds exactly one dataset, so family and dataset
resampling coincide today. The rule is written on families because that is what
stays correct the moment a second panel from an existing source is added.

Two errors this rules out. Running 10 corruptions x 10 seeds on 6 panels and
reporting a rate over 600 with an interval computed as if *n* = 600: the real
*n* is the number of families, 6. And letting a procedure that declares six
levels count for six times as much as one that declares a single level.

---

## 6. Reproducibility

Fixed in `protocol.json`, under `seeds`, `shuffle_counts` and `environment`:

- **Seeds.** `validate_key`, `discover_keys` and `target_leakage` all run at
  `random_state=0`. Synthetic generators use seeds 0-4; corruptions use 0-9.
- **Shuffle counts.** The library defaults (3 for `validate_key`, 2 for
  `discover_keys`) are a cheap sanity reference, adequate for a CI gate.
  **Any number published as a validation result must be produced with
  `n_shuffles = 200`**, from the `publication` profile. That profile **has not
  been run.** Every result recorded under `results/` was produced at
  `n_shuffles = 3` and is a development diagnostic: a direction and a
  magnitude, not an estimate.
- **Environment.** Python 3.12 with the pinned versions in
  [requirements.txt](../requirements.txt).

Fixed in `calibration_grid.json`, written before any calibration result
existed:

- **The grid.** Four thresholds, 81 valid points, and the fixed values that were
  deliberately left out of it because they act on the measurement rather than on
  the decision.
- **The selection rule.** A strict lexicographic order — lowest unsafe
  acceptance, then lowest false rejection, then lowest inconclusive rate, then
  fewest departures from the developed defaults. No weighted score invented
  afterwards.
- **What it chose.** `minimum_null_gap` 0.05 → 0.10, which cut unsafe
  acceptance of broken keys from 0.211 to 0.196 over six families for 1.2 points
  more inconclusive. The other three thresholds stayed where they were.

Fixed in `datasets.json`, one entry per panel:

- **Data.** Every public dataset is pinned by sha256. A file whose digest does
  not match is refused, not used with a warning: a suite that silently accepts
  a different file is measuring something other than what it reports.

A fresh checkout is not ready to validate anything: the pinned packages are not
installed and the panels have not been fetched. Reproducing the environment
takes four commands, of which the last is the gate:

```bash
python3.12 -m venv .venv-validation
.venv-validation/bin/pip install -r validation/requirements.txt
.venv-validation/bin/python -m scripts.fetch_validation_data
.venv-validation/bin/python -m scripts.check_validation_setup
```

The checker creates nothing and installs nothing. It reports whether what is
already there matches what was recorded — the interpreter version, every
pinned package, the manifest, this document's agreement with `protocol.json`,
and the checksum of every dataset — and exits non-zero on any mismatch,
including a panel that was never fetched.

---

## 7. PopNet is a case study, not evidence

The PopNet reanalysis is the defect this package was built from, and it is the
reason the tool exists. It is not validation evidence, for four independent
reasons:

1. The true physician identifier is unknown. `Disease + Opening time` is the
   best-supported candidate found by search, not ground truth.
2. The data are restricted and cannot be redistributed, so no third party can
   reproduce the result.
3. The rules were developed against this dataset. It is development data by
   construction.
4. The checks were run after the 2025 paper was published. They were not part
   of the paper and are not corrected PopNet results.

No accuracy claim, error rate or verdict from PopNet enters any metric in this
protocol. `datasets.json` records it with `access: restricted` and no
`source_url`, and the manifest schema forbids a restricted dataset from
carrying one, so no script in this repository can fetch it even by mistake.

---

## 8. What can be claimed today

**Can be said:**

- `paneldx` reports a specific, recorded verdict on four public panels, and a
  change in those verdicts fails CI.
- Produc is a documented false rejection, retained as a marker.
- Thresholds are provisional and uncalibrated.

**Cannot be said, and must not appear in any documentation, README, abstract or
release note:**

- Any accuracy, precision, recall, false-positive or false-negative *rate*.
- That the four public panels are external, held-out or independent evidence.
- That the thresholds are calibrated.
- That `paneldx` validated the PopNet dataset, or corrected the PopNet paper.

---

## 9. Changing this protocol

The protocol is frozen, so these rules are in force. They are mirrored in
`protocol.json` under `versioning`.

`protocol_version` follows semantic versioning:

- **Patch** — wording, typos, clarifications that change no rule.
- **Minor** — additions that cannot invalidate an existing result: a new
  corruption test, a new dataset in an empty split, a new secondary metric.
- **Major** — anything that changes a split, a primary metric, a seed, the
  publication shuffle count, or the definition of a correct answer.

A major change after the held-out split has been opened invalidates the
held-out result. That is the cost, and it is deliberate.

Amendments are recorded in `CHANGELOG.md` with the reason, and in
`protocol.json` under `amendments`. This document is not edited to match
results that were already produced.

### Amendment index

Every amendment in `protocol.json`, oldest first. *Post hoc* is the
`post_hoc` field of that record: `yes` means the amendment was written after
the result it responds to was seen, `no` that it was recorded before, and `—`
that the record carries no such field. 3.32.1 is recorded `no` because its
plan preceded its results; its aligned-AI stress test was run post hoc, and
its summary says so. *Kind* is blank where the record carries none. The full text of 1.1.0 to 3.18.0 is in the list below; of
3.19.0 to 3.30.0 in `protocol.json` only; of 3.30.1 onward in the dated
sections after section 13 as well. The numbers 3.31.0 to 3.31.3 were never
amendments: they name development experiments under
`validation/results/experiments/` (see 3.30.10). This index summarises; where
it and a record differ, the record governs.

| Version | Date | Kind | Post hoc | In one line |
|---|---|---|---|---|
| 1.1.0 | 2026-09-04 | minor | — | Calibration and held-out splits populated; family is the resampling unit; corruption list 8 → 12. |
| 1.2.0 | 2026-09-04 | minor | — | Calibration split used under a frozen grid; `minimum_null_gap` 0.05 → 0.10. |
| 1.3.0 | 2026-09-04 | minor | — | Held-out split "registered and not evaluated"; calibration marked exploratory. |
| 2.0.0 | 2026-09-04 | major | — | Unsafe acceptance averages each corruption procedure within a dataset first. |
| 3.0.0 | 2026-09-05 | major | — | The 0.6.0 diagnostics, split rules, permutation controls and result schema. |
| 3.1.0 | 2026-09-06 | minor | — | Diagnostics replaced by persistence, the rekey fingerprint and future information. |
| 3.2.0 | 2026-09-06 | minor | — | Benjamini-Hochberg replaces Holm; alpha 0.05; 199 permutations. |
| 3.3.0 | 2026-09-06 | minor | — | Target reconstruction added as a fourth diagnostic. |
| 3.4.0 | 2026-09-06 | minor | — | Persistence alone reaches at most `warn`; the fingerprint becomes one condition. |
| 3.5.0 | 2026-09-06 | minor | — | The fingerprint ignores columns that are a fixed function of the key. |
| 3.6.0 | 2026-09-06 | minor | — | Entity continuity added as a diagnostic and a route to `fail`. |
| 3.7.0 | 2026-09-06 | minor | yes | Gate A criterion 4 replaced by 4a–4d and 6; continuity becomes a mixture estimate. |
| 3.8.0 | 2026-09-06 | minor | — | Four panels from outside econometrics registered, one of them external. |
| 3.9.0 | 2026-09-06 | minor | — | `future_information_injection` declared ahead of its implementation. |
| 3.10.0 | 2026-09-06 | minor | — | The measurement budget is entity-period cells on both axes. |
| 3.11.0 | 2026-09-06 | minor | — | Adjacency means one position apart on the period axis; minimum window 3 → 20. |
| 3.12.0 | 2026-09-06 | minor | yes | An abstaining fit never shrinks a denominator; criterion 6 not passed. |
| 3.12.1 | 2026-09-06 | minor | yes | Rates split by whether the tool could judge the panel; 4a on shared panels only. |
| 3.13.0 | 2026-09-07 | minor | — | The fail line will be relative to the panel's own clean floor. |
| 3.14.0 | 2026-09-07 | minor | — | `late_window_damage` registered; the three reference sources recorded. |
| 3.15.0 | 2026-09-07 | minor | yes | Eligibility for the within-file reference: 20 entities, 6 periods, a fit on both halves. |
| 3.15.1 | 2026-09-07 | patch | yes | The 6-period floor is subsumed by the fit condition; no rule changes. |
| 3.16.0 | 2026-09-08 | minor | yes | The contamination verdict comes from the rise above a reference (0.10); absolute lines deleted. |
| 3.17.0 | 2026-09-08 | minor | yes | Reference sources ordered strongest first: confirmed entities, stored run, within-file. |
| 3.18.0 | 2026-09-08 | minor | no | Two criteria and three candidates for the entity score, before measurement. |
| 3.19.0 | 2026-09-08 | minor | no | The trimmed mean (largest 10% of steps dropped) chosen against the 3.18.0 criteria. |
| 3.19.1 | 2026-09-08 | patch | yes | Robustness check: 10% is the only trim share that passes; the choice stands. |
| 3.19.2 | 2026-09-09 | patch | yes | 10% tested against the defect it was chosen to fix; the choice stands. |
| 3.20.0 | 2026-09-09 | minor | no | Upper-bound experiment on day-one damage declared, threshold z ≥ 3. |
| 3.20.1 | 2026-09-09 | patch | no | Result: 21 of 39 panel-levels separate; none at 10% damage. |
| 3.21.0 | 2026-09-09 | minor | no | Adaptive-tail oracle declared, the last experiment on unanchored day-one damage. |
| 3.21.1 | 2026-09-09 | patch | no | Result: 6 of 13 at 10%, one short of the bar; the anchor requirement accepted. |
| 3.22.0 | 2026-09-09 | minor | no | The same oracle at 20% damage, with a second condition declared. |
| 3.22.1 | 2026-09-09 | patch | no | Result: 8 of 13; relinking not prototyped; `not verified` to be implemented. |
| 3.23.0 | 2026-09-09 | minor | no | The `not_verified` contract and the `verification` field; 3.22.1's wording corrected. |
| 3.24.0 | 2026-09-09 | minor | no | Review: a pair covers two rows, a history the entity; workflow experiment declared. |
| 3.24.1 | 2026-09-09 | patch | no | Blocker found before the run: reviewers' answers were recorded and never used. |
| 3.25.0 | 2026-09-09 | minor | no | The 3.24.0 workflow failed; review candidates no longer depend on the model's flags. |
| 3.26.0 | 2026-09-10 | minor | no | Transition-level separability experiment declared with eight gates. |
| 3.26.1 | 2026-09-19 | patch | no | Result: failed 2 of 8 gates; detector development stops for 0.6.0. |
| 3.27.0 | 2026-09-19 | minor | no | The 0.6.0 scope recorded and the method frozen. |
| 3.28.0 | 2026-09-19 | minor | no | The plan for opening the held-out split, with predictions from shape. |
| 3.29.0 | 2026-09-19 | minor | no | Baseline comparison with Great Expectations, pandera and deepchecks preregistered. |
| 3.30.0 | 2026-09-19 | minor | no | Freeze lifted for three named fixes: merge-shaped duplicates, no-linkage, exit/re-entry. |
| 3.30.1 | 2026-09-20 | patch | no | Fixes 1 and 3 shipped; the split check reported but drives no verdict. |
| 3.30.2 | 2026-09-20 | patch | yes | No-linkage yields to an invariant or counter. |
| 3.30.3 | 2026-09-20 | patch | yes | Linkage alternatives drawn only from rows exchangeable under a shuffle. |
| 3.30.4 | 2026-09-20 | patch | no | Held-out result: unsafe acceptance 0.456 beside inconclusive 0.160; false rejection 0 of 7. |
| 3.30.5 | 2026-09-20 | patch | yes | The alternative draw made in one pass (worst case 10,173 s → 0.3 s). |
| 3.30.6 | 2026-09-20 | patch | yes | Merge-shaped as half the history: measured, and withdrawn (wrong on the customer-shaped panel). |
| 3.30.7 | 2026-09-20 | patch | yes | A duplicated cell with identical rows is a copy, not a conflict. |
| 3.30.8 | 2026-09-20 | patch | yes | The harness scores by `DAMAGE_REASONS`; development re-scored to 0.287. |
| 3.30.9 | 2026-09-20 | | — | Reopened after review: whole-history benchmark anchors; no-linkage becomes `inconclusive`. |
| 3.30.10 | 2026-09-21 | | — | A confirmed-entity reference needs twenty histories that contribute scores. |
| 3.32.0 | 2026-11-29 | | no | Anchor lookups in `validate_key`, `audit` and the CLI; verified bound divided by 1 − e. |
| 3.32.1 | 2026-11-29 | | no | Real-source anchor test; an AI aligned with fixed disputes broke the old fail test. |
| 3.32.2 | 2026-11-29 | | yes | Default fail test valid for sources wrong on fixed IDs; uniform fallback; random seed. |
| 3.33.0 | 2026-11-29 | | no | The locked final test preregistered on `held_out_2`. |
| 3.33.1 | 2026-11-29 | | no | Result: Census source held every gate; two UN sources exceeded their stated error. |
| 3.33.2 | 2026-11-29 | errata | yes | Ten recorded-figure corrections; simulation and real-source re-run under the frozen rule. |
| 3.33.3 | 2026-11-30 | redaction | yes | Names of a person and a tool, a private file and a Kaggle account removed from public records; one results header corrected. No figure, rule or verdict changed. |
| 3.34.0 | 2026-11-29 | minor | no | `held_out_3` registered for the 0.7.0 locked test: nine panels, three with official second sources; nothing run on them. Entered 2026-12-08. |
| 3.35.0 | 2026-12-08 | minor | no | The 0.7.0 locked test on `held_out_3` frozen before the split is opened: three pack arms, a 60-ID source card per second-source panel, gates H1-H4, G1, G2, G4 with predictions. |
| 3.35.1 | 2026-12-09 | execution | yes | The first `held_out_3` run produced no result (three jobs hit Kaggle's 12-hour limit, one stopped on an unusable source card). Runner fixed: an unusable card is recorded as the plan says, units are saved as they finish, 20 shards. Plan, gates and predictions unchanged. |
| 3.35.2 | 2026-12-10 | redaction | yes | Pre-release review of 0.7.0: a Kaggle account, home-directory paths, a private file and a tool name removed from public records; a note that held_out_3's Stage 1 environment files describe the merge machine. No figure, rule or verdict changed. |

### Amendments

- **3.18.0, 2026-09-08 (minor).** Records two criteria — stability and
  sensitivity — for how an entity's per-pair steps become one score, and the
  three candidate methods, **before any of them is measured**. Both criteria turn
  on the same factor of two so neither can be traded for the other. `ENTITY_SCORE`
  stays at `mean`, no method is selected, and no recorded result changes.

- **3.17.0, 2026-09-08 (minor, post-hoc, corrects 3.16.0).** Reverses the order of
  the three reference sources to strongest evidence first: confirmed entities,
  stored run, within-file split. **3.16.0's ordering was an error in the protocol
  text**, not a considered choice — cost of obtaining a reference was written
  down where strength of evidence belonged, and taken literally it made the third
  source unreachable, since the within-file split is available on every eligible
  panel and would always have won. A customer who confirmed twenty of their own
  entities would have had those confirmations ignored. Measured: within-file
  catches 2.8% of throughout-damage, confirmed entities 47.2%. **Disclosed**: the
  code was written and measured under the corrected ordering before this
  amendment was recorded, so the protocol trailed the implementation rather than
  leading it. No threshold moved.

- **3.16.0, 2026-09-08 (minor, post-hoc).** Gives the contamination estimate a
  verdict for the first time, from the **rise above a reference** rather than the
  absolute level, and deletes the absolute threshold. Rule text and the number
  0.10 were recorded before the rule was run against any damaged panel; the
  derivation uses clean panels only, with the disclosure above that the damaged
  numbers were already known. `fail_contaminated_low`,
  `warn_contaminated_fraction` and `warn_contaminated_low` are superseded. Every
  rate this rule touches is printed beside a count of the panels that had no
  reference, and catch and false-alarm rates are reported per panel, never only
  pooled.

- **3.15.1, 2026-09-07 (patch, post-hoc).** Records that the period floor added
  in 3.15.0 is subsumed by the fit condition and excludes nothing on its own,
  found while trying to write the test that would have justified it. **No rule,
  number or recorded result changes.** The amendment exists because a reviewer
  reads the protocol, not the commit log, and a three-condition rule where only
  two conditions bite should say which two. **No alarm level is set.**

- **3.15.0, 2026-09-07 (minor, post-hoc).** Added the eligibility rule above for
  the within-file reference: 20 entities, 6 periods, and a fit that completes on
  both halves. **Post-hoc** — the need was visible in the recorded
  `v0.6.0-gateA3` run, where three of thirteen panels returned no usable rise,
  before the rule existed. Minor because it removes panels from eligibility
  rather than moving any threshold, verdict rule or reported number, and every
  exclusion follows from a shape fixed before the measurement runs. The numbers
  already recorded stand as measured, for excluded panels too. **No alarm level
  is set here.**

- **3.14.0, 2026-09-07 (minor).** Registered `late_window_damage` before running
  it: entity labels deranged in the later half of the periods, the earlier half
  left alone — a key that was correct and went wrong. Every other corruption
  here damages the whole file, so the panel is equally wrong in its first period
  and its last, and a within-file comparison cannot see that shape. Measured
  before this procedure existed, the rise between halves was 0.00 on every panel
  at every level of `partial_corruption`, while damage confined to the later
  half recovered the planted level to within a few points on nine panels.

  Recorded with it, the three sources a contamination verdict may draw on, in
  order of cost: the early window of the same file; the level stored from a
  previous run; entities a person confirmed. **Nothing judges without a
  reference** — where none exists, the number is reported and no verdict is
  given. Damage present from the first period is invisible to the first source,
  which is accepted: no comparable tool judges a single file against a universal
  number either, and the fingerprint, declared invariants and persistence need
  no reference at all.
- **3.13.0, 2026-09-07 (minor).** Committed ahead of the measurement that will
  inform it:

  > **The fail threshold will be expressed relative to the panel's own clean
  > floor. The regime test will be derived from panel shape.**

  A correctly keyed `online_retail_ii` reads 0.340 against a fail line of 0.35.
  That reading is real rather than noise — the same panel reads 0.558 at half
  damage and 0.996 at full — so 0.340 is a genuine floor for retail behaviour,
  and a fixed line measures the panel's shape rather than its damage. Twelve of
  the thirteen benchmark panels are balanced econometrics panels whose floor is
  near zero; the one shaped like customer data sits a point below being
  condemned for being itself. No threshold changes here. This records the rule
  the next amendment will follow, written before the floor table was computed
  so that it cannot be fitted to it.
- **3.12.1, 2026-09-06 (minor, post hoc).** Two more clauses under the 3.12.0
  rule, from carrying it past the criterion that prompted it.

  **Every rate is split by whether the tool could judge the panel**, never
  pooled, with the case count beside each. Four of thirteen panels sit below the
  entity floor and carry 31% of every corrupted case; those the tool can judge
  read 0.178 unsafe acceptance against 0.006 for those it cannot, so pooling
  moved the headline by about a factor of three for a reason that belongs to the
  manifest rather than the tool. It applies to unsafe acceptance, the flag rate,
  the inconclusive rate and false rejection alike.

  **Criterion 4a is computed on the panels both runs measured.** v0.5.0 saw ten;
  the 0.6.0 manifest has thirteen, and the three on one side only are not
  neutral — `beijing_air_quality` abstains below the floor, `electricity_load`
  and `online_retail_ii` are large and hard. A criterion reading "no higher than
  v0.5.0" cannot be scored across two different sets of panels. Panels only the
  newer run saw are reported apart, labelled not comparable, never added in.

  Both rules were written and committed before either number was computed.

  Recorded with them: the corrected criterion 5 curve — 0.789, 0.789, 0.600,
  0.489, 0.122, 0.122 — is **worse** than the one it replaced. It passes, since
  the criterion asks only that acceptance falls with damage, but the level is
  bad: nearly four panels in five accepted with 1% of the key corrupted, better
  than half at 5%. That is written down as bad rather than left to look fine
  because the criterion is about shape.
- **3.12.0, 2026-09-06 (minor, post hoc).** One rule, recorded once and applied
  to every criterion: **a fit that declines to answer never shrinks a
  denominator.** An unidentifiable fit, an unmeasured panel, or any other
  abstention is counted and printed beside every rate it touches, and no
  criterion passes while the cases it could not assess outnumber the cases it
  assessed and failed.

  Written because criterion 6 turned green by exactly that route. Amendment
  3.11.0 gave a failed fit no number; `electricity_load`'s clean fit became
  unidentifiable; the evaluator's eligibility test asks for a finite clean
  estimate; and the one panel the tool fails hardest on — 0 of 10 detections at
  10% damage — left the population in silence, taking the rate from 28.3% to
  82.0% without a single detection improving. No step in that chain was
  unreasonable on its own, which is what makes it dangerous: it needs no bad
  intent, and every future improvement to how carefully the estimator abstains
  points the same way. Criterion 6 stands as **NOT PASSED**.

  Recorded here as well: 4b excludes unidentifiable fits from the ±0.05 band and
  counts them apart, since a fit that could not measure has not got the answer
  wrong; 4b does not ask the interval to cover damage below 5%, because the
  method's own stated limit is that damage that small is not detectable and a
  bootstrap returning [0, 0] cannot cover 0.01 however right the point estimate
  is; and on a panel whose clean key already reads above 5% the band is measured
  on the rise above that panel's own baseline, because absolute agreement
  assumes a zero baseline that a heterogeneous panel does not have. **That
  clause is provisional as of 2026-09-07**: the baseline it rests on is one
  draw from a spread of 0.185 to 0.772 measured across six null draws on the
  same clean panel. Not re-derived here. The audit of
  all eight criteria, and the measured limits carried forward unfixed, are in
  `protocol.json` under `abstention_rule`.
- **3.11.0, 2026-09-06 (minor).** Adjacency requires two rows to be one
  position apart on the panel's period axis. It required only the same entity
  in a different period, which counted any jump as one step — so a panel with
  genuine holes measured its own missing periods as movement, against the
  rule's stated intent, and a sampled panel counted the space between two
  windows as a step. On a panel cut to sixty periods in windows of three, a
  third of the counted steps were that and persistence fell up to 0.23 below
  the truth, always downward, making a correct key look less steady than it is.
  The minimum window rises from 3 to 20. After the fix a sample and the whole
  panel agree to 0.002 at a realistic budget.
- **3.10.0, 2026-09-06 (minor).** The measurement's budget is entity-period
  cells on both axes rather than entities alone. Capping entities handles a
  wide panel and does nothing for a deep one: 370 electricity meters read every
  quarter hour for four years is 370 entities and 13 million rows, under any
  entity cap and far past what 199 permutations over 35,064 period groups can
  finish. Entities first, then whatever periods remain, with a floor of 30 per
  entity, and periods taken as consecutive blocks spread across the record
  rather than scattered — a scattered cut would manufacture the gaps
  persistence cannot see through. The structural checks still see every row.
  Online Retail II changes: 5,878 entities over 25 periods was cut to 5,000 by
  the entity cap and is inside the cell budget, so it is now measured whole.
- **3.9.0, 2026-09-06 (minor).** Declared the `future_information_injection`
  corruption ahead of its implementation: five planted forms, judged by the
  future-information check rather than the key check, since the key is
  untouched. The harness records a declared-but-unimplemented corruption as
  `declared_not_run` in `run.json` rather than failing or silently skipping.
- **3.8.0, 2026-09-06 (minor).** Registered four panels from outside
  econometrics before paneldx was run on any of them: Beijing Multi-Site Air
  Quality, Online Retail II and ElectricityLoadDiagrams as development panels,
  and the MIMIC-IV demo's outpatient measurements as the first `external`
  panel, unevaluated until the 0.7 freeze and refused by the fetcher without
  `--include-external`. Registration only; no method, metric or split rule
  changed.
- **3.7.0, 2026-09-06 (minor, post hoc).** Gate A criterion 4 replaced, and
  entity continuity changed from a count to a mixture estimate. Criterion 4
  compared v0.6.0 against a v0.5.0 figure that was low because v0.5.2 declined
  to judge 70% of cases; silence scored as safety, which section 1 forbids. It
  failed on run `v0.6.0-gateA` and stays on record as failed. Replaced by 4a
  (keys broken beyond doubt refused, against v0.5.0), 4b (lightly damaged keys
  measured within 0.05 of the planted level with a covering interval), 4c
  (abstention beside every rate), a reason-aware scoring of `warn`, and
  criterion 6 (flag rate at 10%). Written after the run that failed the
  criterion it replaces, and labelled so.
- **3.6.0, 2026-09-06 (minor).** Added entity continuity as a diagnostic and a
  contradiction route. The first development run showed persistence accepting
  70% of `partial_corruption` at every level from 1% to 50%, identical counts at
  each, so the verdict never moved with the damage. Scored per entity,
  acceptance at 50% falls to 0.17 with no false rejection on the ten clean
  panels; 1% and 10% are unchanged, which is honest, since one scrambled entity
  in a hundred is not detectable from continuity. Entity split is not detected
  and is recorded as unsolved. Thresholds are provisional pending the grid frozen
  in `calibration_grid_0.6.0.json`.
- **3.5.0, 2026-09-06 (minor).** The rekey fingerprint now excludes columns that
  are a fixed function of the key. The 3.4.0 form was measured only on frames the
  harness had cleaned; on the raw files it reported eight of ten documented keys
  as row numberings, every one on `rownames`. With the filter, raw-file false
  positives are 0 of 10 and detection on harness frames is 9 of 10 — the tenth is
  produc, whose rekey is generated by sorting on a column constant within the
  entity and so barely changes the key, which is a harness defect recorded
  separately. Every development panel is now run on its raw file in a regression
  test.
- **3.4.0, 2026-09-06 (minor).** Two corrections forced by the first
  development-profile run, both made on development data with the held-out split
  unopened. Persistence alone now supports at most `warn`; `pass` also requires
  an invariant or a counter, because across 3,480 cases persistence accepted 70%
  of `partial_corruption` at every level from 1% to 50%, the same counts at each,
  so the verdict never moved with the damage. And the rekey fingerprint became a
  single condition — the key reproduces a column's within-period order in every
  period — because its three-condition form caught three of ten rekeyed panels.
  The revised check catches ten of ten with no false positive on the ten
  documented keys.
- **3.3.0, 2026-09-06 (minor).** Added target reconstruction as a fourth 0.6.0
  diagnostic, covering the linear screen that already exists and a non-linear
  model under entity-grouped and forward-time folds. Amendment 3.1.0 had
  deferred the whole leakage suite except the future-information detector; that
  deferral is narrowed to permutation importance and leave-one-feature-out,
  which move to 0.7. Recorded before any target-reconstruction result exists.
- **3.2.0, 2026-09-06 (minor).** Replaced Holm with Benjamini-Hochberg for
  persistence, set alpha to 0.05, and made 199 the single permutation count.
  The 3.1.0 combination could support no column at all: the smallest p a
  permutation test can report is 1/(n+1), a step-down correction multiplies it
  by the column count, and at 20 shuffles with alpha 0.01 that put the smallest
  attainable adjusted p at 0.14 on a three-column panel and 1.0 on a
  ten-column one. Found by measuring the engine on a synthetic panel with known
  persistence, which returned no supported columns where the observed
  correlation was 0.897 against a null mean of 0.007. Nothing was recorded
  under 3.1.0, so nothing is invalidated.
- **3.1.0, 2026-09-06 (minor).** Replaced the three diagnostics named in 3.0.0
  with persistence evidence, the rekey fingerprint and future information;
  removed the panel-model diagnostic; deferred the key-discovery search
  correction and non-linear reconstruction; added a 20-permutation default for
  interactive audits, keeping 200 as the recorded floor; recorded that the
  0.5.0 calibration of `minimum_null_gap` is superseded because the measure it
  governed is being replaced. Minor rather than major because no result was
  ever recorded under 3.0.0, so none is invalidated. Made before any 0.6.0
  result existed, and the held-out split remains unevaluated.
- **3.0.0, 2026-09-05 (major).** Added the three 0.6.0 diagnostics, each with
  one named primary result; the search-level selection-bias correction for key
  discovery; entity-grouped and forward-time split rules; panel-aware
  permutation controls in place of row-wise permutation; pre-registered folds,
  repeats and a 200-permutation floor; every route to `inconclusive`; and the
  0.6.0 result schema. Written before any 0.6.0 result existed. The held-out
  split remains unevaluated.
- **2.0.0, 2026-09-04 (major).** The primary unsafe-acceptance rate now averages
  each corruption procedure within a dataset before averaging datasets and
  families; the previous figure was a case-weighted mixture that measured the
  shape of the corruption list as much as the tool. Per-procedure and per-level
  breakdowns are published beside every aggregate. Recorded that no
  publication-profile run exists. Made before any held-out evaluation, so no
  held-out result is invalidated.
- **1.3.0, 2026-09-04 (minor).** Replaced "unopened" with "registered and not
  evaluated" for the held-out split, and recorded exactly what was done to
  those files. Marked the calibration exploratory rather than preregistered.
  Recorded that the 0.4.0 threshold values are frozen inside the grid. No claim
  is strengthened by any of this; two are weakened to match what happened.
- **1.2.0, 2026-09-04 (minor).** Recorded that the calibration split has been
  used, under a grid frozen before any result was computed, and that
  `minimum_null_gap` moved from 0.05 to 0.10 as a result. Updated the baseline
  description for the 0.5.0 semantics change. No split, metric, seed or
  definition of a correct answer changed, which is what keeps this minor. The
  held-out split remains unevaluated.
- **1.1.0, 2026-09-04 (minor).** Populated the calibration and held-out splits,
  both of which were empty; recorded `family_id` and made the resampling unit
  the family; expanded the corruption list from 8 to 12 with explicit levels;
  corrected the safe outcome for `duplicate_entity_periods` from `inconclusive`
  to `fail`, since duplicate cells are a structural contradiction rather than
  an absence of evidence. Nothing had been measured against 1.0.0.

---

## 10. The 0.6.0 diagnostics

Five diagnostics, five questions, five separate answers. They are never
combined into a single verdict, and none of them proves an entity key correct.

Each names **one primary result**. Every other view is secondary, written down
in advance so the best-looking view cannot become the headline afterwards.

| Diagnostic | Question | Primary result |
|---|---|---|
| Persistence evidence | Do ordinary columns behave as though these rows are one entity? | `persistence_supported_fraction` |
| Rekey fingerprint | Was this key made by sorting each period and numbering rows? | `fingerprint_detection_rate` |
| Future information | Does a feature carry information from after its own period? | `future_information_detection_rate` |
| Target reconstruction | Can the target be rebuilt from its own features? | `nonlinear_reconstruction_score` |
| Entity continuity | What share of entities were linked to the wrong rows? | `contaminated_fraction` |

### Persistence evidence

This is the change that matters. Through 0.5.x the only evidence a key could
earn came from invariants and counters, so a panel whose columns all vary in
time offered nothing and the answer was `inconclusive`. Most real panels are
like that, which is why abstention reached seven cases in ten.

A correctly keyed panel still leaves a trace in ordinary columns. A value is
closer to the same entity's previous value than to some other entity's, and
that is measurable without anything being constant.

- **Numeric columns:** within-entity lag-1 correlation over *adjacent* periods.
  Rows separated by a gap are not adjacent and are excluded — a gap is missing
  time, not a small change.
- **Categorical columns:** the share of adjacent within-entity steps whose
  value does not change. Categorical columns with more than half their values
  distinct are skipped: a near-identifier is stable under any key containing
  it, so it cannot be evidence for one.
  Numeric columns are exempt from that rule: a continuous measurement is
  distinct in nearly every row by nature, and skipping those would throw away
  the persistence measure entirely.
- **The null:** entity labels permuted within each period, breaking entity
  linkage while leaving each period's composition alone. 199 permutations, one
  count for interactive and recorded runs alike. A column supports the key when
  its adjusted p reaches 0.05, correcting across the panel's usable columns
  with Benjamini-Hochberg.

The correction is a step-up one because the primary result is a supported
*fraction*, which is a false-discovery-rate quantity. Controlling the
family-wise rate instead would also have been unusable: a permutation test
cannot report a p below 1/(n+1), and a step-down correction multiplies that
floor by the column count, so no column on a wide panel could ever be supported
however strongly it persisted.

Persistence is positive evidence, and its absence is `inconclusive`. It never
produces `fail`. That still requires a declared invariant or counter that
breaks, duplicate entity-period cells, or the fingerprint below.

**Persistence alone reaches at most `warn`.** `pass` also requires an invariant
or a counter. The first development run measured why: persistence accepted 70%
of `partial_corruption` cases at every level from 1% to 50% — the same counts at
each level, so the verdict did not move with the damage at all. The null asks
whether *any* linkage exists, and a key with half its labels deranged still has
plenty. An invariant or a counter is different in kind, because it can be
*broken*, and a corrupted key breaks it.

### Entity continuity

The panel-level permutation test cannot see a partly corrupted key. It asks
whether *any* linkage exists, and a key with half its labels deranged still has
half its entities intact. The first development run measured the consequence:
persistence accepted 70% of `partial_corruption` cases at every level from 1% to
50%, the same counts at each, so the verdict did not move with the damage.

Scoring one entity at a time separates them. For each entity, the mean
standardised squared change between adjacent periods, averaged over numeric
columns, in log space. The reference is the same within-period shuffle, scored
per entity and pooled over five draws.

The first form counted entities past a threshold of that reference. It could
not tell a tenth of the labels swapped from a correct key on restless entities:
`crime` read 0.17 on a completely correct key. So the count is deprecated and
the diagnostic is a **mixture estimate**. One component is known rather than
fitted — a stranger has exactly the shuffled distribution — and each entity is
a stranger with probability π or real with that same shape drawn in by a scale.
π is fitted by expectation-maximisation, the scale by a search, and a bootstrap
over entities gives the 95% interval. `contaminated_fraction` is π. On planted
corruption it sits within 0.05 of the planted level at 0, 10, 30 and 50% on
three seeds, with the interval covering it.

It needed one more condition. Half a panel at ρ 0.3 and half a panel swapped
give the same step sizes, and the estimate read 50% [45–55%] on such a correct
key. Swapped entities lose their within-entity persistence entirely; restless
ones keep some. The flagged set's mean persistence is placed between the
stranger mean (0) and the unflagged mean (1); below a calibrated margin the
flagged entities are strangers and the key is contradicted, above it they are
restless and the key is flagged rather than rejected. Measured: heterogeneous
correct keys 0.33–0.67, planted 50% corruption 0.00, real panels at 50%
corruption −0.05 to 0.16 except `cigar` at 0.27. That gap is narrow enough
that the margin is gridded, not chosen.

`fail` when the interval's **lower** end reaches the fail line and the margin
is below its line, reason `entity_discontinuity`. `warn` when the estimate
reaches the warn line and the lower end is clear of 0.05, reason
`partial_discontinuity` — which is evidence *against* the key and is scored as
a flag, not as acceptance. A two-scale real component was tried and not
adopted: it absorbed genuine strangers on `cigar` and `snmesp` at 50%.

It abstains above a ceiling. When the real and shuffled distributions coincide
the share is 0.75 by construction, being one minus the quartile the reference is
taken at. A correctly keyed panel whose columns are noise within an entity lands
there, and so does a fully scrambled key: the measure cannot separate them, and
the honest answer is `inconclusive`.

It does not detect an **entity split**. Both halves keep coherent histories, so
neither looks like a stranger. That needs the exit-then-re-entry signature, which
is 0.7 work, and it is recorded as unsolved rather than as a threshold to tune.

### Which panels may use their own early window

A within-file reference is only worth as much as the window it is read from, and
some panels are the wrong shape to be split in two at all. Eligibility is decided
**before any verdict**, from the panel's shape and the fit's own success, never
from the answer. Three conditions, checked in order, the first failure reported
as the reason:

1. **At least 20 distinct entities.** The share is fitted over entities and its
   interval bootstrapped over them. Below twenty, one entity is more than a
   twentieth of the sample and a percentile is coarser than the quantity it
   describes. Twenty is the floor the rest of the key check already uses; it is
   carried here unchanged rather than chosen afresh.
2. **At least 6 periods**, so each half has at least 3. An entity is scored only
   with `MINIMUM_STEPS` = 2 steps, and n steps need n+1 observations. Three
   periods is the least a window can hold and still produce one scored entity.
3. **The fit completes on both halves.** A window that returns
   `contamination_not_identifiable`, or no measurement at all, has no level to
   compare.

**Condition 2 is not load-bearing, and the protocol says so rather than
leaving a reviewer to assume otherwise.** It excludes no panel that condition 3
would have kept. The arithmetic: a panel of 5 periods splits into halves of 2
and 3; two periods is one step per entity; `MINIMUM_STEPS` is 2; so every entity
is dropped as too short and the early half has nobody in it. Any panel failing
the period floor fails the fit condition as well. Checked rather than assumed —
across periods 4 and 5, entities 60 to 5,000, and within-entity persistence from
0.5 to 0.99, no configuration produced a completed fit below the floor.

What the floor is worth is the **reason**, not the exclusion. "Fewer than 6
periods" names a shape a reader can check against the panel; "the fit did not
complete" is the same refusal with a vaguer cause. The floor would become
load-bearing only if `MINIMUM_STEPS` were lowered to 1, which is why the test
asserts it against `MINIMUM_STEPS` directly instead of restating the number 3.

So the rule has three conditions but **two that exclude anything on their own**.
On the thirteen benchmark panels, 5 were excluded: 4 by the entity floor, 1 by
the fit condition, none by the period floor.

A panel failing any of the three is **not judged by this reference**. It is not
judged leniently and not judged harshly; it falls to the other two sources —
a stored previous level, or confirmed entities. Nothing judges without a
reference.

This rule sets no alarm level. It says only which panels are allowed to be asked
the question.

### The alarm level: the rise, not the level

A contamination verdict is produced **only when a reference level exists**, and
it is driven by the **rise above that reference**, never by the level itself. A
panel whose clean floor is 0.34 is not a third broken. A panel that has risen
0.34 above its own earlier self has changed, and only that is evidence.

Three sources of reference, **strongest evidence first**. The tool takes the
first that can be built.

1. **Confirmed entities** — entities a person has stated are the same entity
   across periods. The only source that is evidence rather than inference, and
   the only one with no blind spot in time: damage present from the first period
   leaves confirmed entities untouched, so the level measured on them is what
   this panel looks like when it is right, in any period. Twenty confirmations
   are enough, which is what review mode already asks for.
2. **A stored previous run** — the level recorded last time this dataset was
   checked. Weaker than a person's judgement, because it assumes the earlier run
   was itself right, but independent of where in the file the damage sits.
3. **The within-file split** — the level on an early block of periods against
   later blocks. Cheapest, available on the first run with no setup, and last
   because it is blind to the case that matters most: damage present from the
   first period leaves both windows reading the same level and produces no rise.
   Usable only on a panel that passes the eligibility rule above: 20 entities,
   6 periods, and a fit that completes on both halves.

Measured across nine eligible panels and four damage levels, on damage present
throughout the file: the within-file split caught **1 of 36 = 2.8%**, confirmed
entities **17 of 36 = 47.2%**. That difference is the reason for the ordering.

Where none exists, the estimate and its interval are **reported with no verdict
drawn from them**. The fingerprint, declared invariants, counters and persistence
are untouched and still produce a verdict.

**The threshold: `contamination_rise_warn` = 0.10**, derived from clean panels
alone. On the eligible panels of the recorded `v0.6.0-gateA3` run an undamaged
key gave rises of −0.02, −0.00, −0.00, −0.01, +0.00, +0.01, +0.04, +0.04 — a band
0.06 wide, largest value +0.04. The line is the largest clean rise plus the width
of that band: 0.04 + 0.06 = **0.10**. The margin is the whole band, not a
fraction of it, because one recorded run is one draw of this noise and a line set
at the largest value seen would be crossed by about half of a second run's
largest value.

parity's clean rise of +0.06 is **not** counted: with 17 entities it fails
eligibility and can never receive a within-file verdict.

**`warn` on the point estimate of the rise; `fail` only when the rise's lower
bound clears the line.** The reasoning is unchanged from the absolute rule this
replaces — a wrong "your data is broken" costs more than a wrong "look at this" —
so only the cheaper error is allowed to rest on a point estimate. The rise's
interval combines the two windows' own half-widths in quadrature, the windows
being disjoint periods.

**One line for every panel.** It is not varied by shape. `online_retail_ii` reads
about half the damage actually present and is therefore less sensitive here. That
is published as a measured limit of the method, not patched with a per-panel
number.

**Disclosure.** The damaged-panel rises from `v0.6.0-gateA3` were already known
to the author when this threshold was written. The derivation refers only to
clean-panel numbers and can be checked against them, but it was not a blind
choice and is not claimed as one.

### How an entity's steps become one score

An entity has many adjacent pairs and needs one number. The tool takes the
**mean** of its squared standardised steps. That is under examination, because
squared steps are heavy-tailed enough that the mean is a maximum in disguise: on
the electricity panel's late window the median entity draws **96.6% of its score
from one pair out of twenty-four**. Delete a third of the rows at random and some
entities lose that pair — every one of the 113 entities that lost theirs fell out
of the flagged group, while 202 of the 219 that kept theirs stayed in. A clean
two-population split appeared in an undamaged panel and a correct key was
rejected.

Two criteria decide the question, and **neither may be reported without the
other**:

**Stability.** An entity's score must not move materially when a third of the
panel's rows are removed at random from an undamaged panel. Measured over five
seeds as the median across entities of |log₂(after / before)|, and the Spearman
rank correlation of the scores. Passes if the median is **below 1.0** — a typical
entity moves by less than a factor of two — **and** the correlation is **at least
0.80**. A factor of two is where an entity can cross the boundary the mixture
draws between its components; the rank correlation is the separate question of
whether the ordering survives at all.

**Sensitivity.** The score must still rise when only a few of an entity's periods
are damaged. Measured by relabelling known entities in three of their periods
only and taking the ratio of each damaged entity's score to its own undamaged
score. Passes if the median ratio is **at least 2.0**.

The two share the number deliberately. Noise must stay under a doubling and
signal must clear it, so neither can be traded for the other by moving one line.
A method that passes stability by refusing to move at all fails sensitivity, and
both numbers are published for every candidate.

Three candidates: the **mean** of squared steps, the **median**, and a **trimmed
mean** with the largest 10% of an entity's steps dropped. Measured on five
panels over five seeds:

| method | stability \|log₂\| (<1.0) | Spearman (≥0.80) | sensitivity (≥2.0) |
|---|---|---|---|
| mean | 0.452 pass | **0.781 fail** | 2.34 pass |
| median | 0.391 pass | **0.763 fail** | **1.14 fail** |
| **trimmed** | 0.420 pass | **0.818 pass** | **2.03 pass** |

**The trimmed mean is chosen** (3.19.0). The median is the case the paired
threshold was written to catch: the most stable of the three, and it barely
moves for real damage. Reported on stability alone it would have looked best.

**Its costs, stated rather than buried.** The sensitivity margin is **0.03** —
2.03 against a line of 2.0 — and on two panels individually it is under: cigar
1.65, electricity_load 1.25. Criterion **4d worsens**: `entity_merge` on the
panels with no v0.5.0 baseline goes from 0.167 under the mean to **0.200** under
the trimmed mean, against a bar of 0.010. That criterion failed before and fails
by more now. Thirteen false rejections remain, all on `online_retail_ii`,
against 43 under the mean.

What it bought: false rejection on judgeable panels fell from **43 of 1,634 to
13**, the electricity false rejection went from a rise of +0.56 to +0.03, and
unsafe acceptance was untouched at 0.307 → 0.308. **Gate A is not green under
any of the three, and the same five criteria fail in all of them.** The scoring
choice fixes false rejection, not acceptance, and was never going to rescue the
gate.

### Rekey fingerprint

A positional key — the defect this package was built from — *is* a rank. For
every numeric column that is **not a fixed function of the key**, the absolute
Spearman correlation between the key and the column is computed inside each
period, and the key is a row numbering when the
**weakest** period reaches the threshold, over at least three periods.

The weakest period decides rather than the mean. Identifiers are often handed
out in order of size at a panel's start, so a genuine key really does correlate
with size early on; what separates it is drift, which a mean would hide.

This runs before the sufficiency gate, because a row numbering is a structural
fact like a duplicate cell rather than a rate that needs entities to estimate.
Three development panels hold fewer than twenty entities and can never be judged
on evidence; that their key is a rank of a column is still plain to see. It
yields to declared knowledge: a caller who declared an invariant is told about
the rule they stated. Both are `fail`.

The check reports `positional_key_detected` **and names the column**, which
tells the user what happened rather than that something is wrong.

Columns determined by the key are excluded first. Ordered by time inside an
entity, such a column is constant or moves by a constant step, so its second
difference is zero: a row index, an account number handed out in key order, an
enrolment sequence, an age. Each reproduces the key's order by construction, and
none can be what a period was sorted on to produce the key. Without this filter
the check rejected eight of the ten development panels on their raw files, every
one of them on the row index R writes out — a defect the benchmark could not see,
because its harness drops that column.

An earlier version added two conditions — the key's values repeating every
period, and exactly one column persisting above a threshold. It caught three of
ten rekeyed development panels, because real panels break both: `produc` holds
eight columns persisting above 0.98 and `cigar` three, and `emplUK` is
unbalanced. The rank condition was exact wherever it was reached, so it is now
the whole test.

This is a `fail`, not an abstention. It is a positive finding about how the key
was built, and it contradicts the key in the same sense a broken declared
invariant does.

### Future information

Target reconstruction asks whether the target can be rebuilt from its features.
This asks something narrower and more specific: does a feature already know the
answer? That leak survives every split rule, because it lives inside the row
rather than across a fold boundary.

For each feature, the out-of-fold score predicting the target at *t−1* is
compared with the score predicting it at *t*, under entity-grouped folds. A
feature that predicts the earlier target better than the contemporaneous one is
carrying information backwards in time. A feature whose within-entity change
precedes the target's change is flagged too.

Linear only in 0.6.0, so the check runs on the base install. The report says a
feature "appears to carry future information": predictability is not proof of
how a column was built, and a legitimately sticky target is not a leak.

### Target reconstruction

The 0.5.x screen fits ordinary least squares on a random half of the rows. It
finds arithmetic composition and nothing else, so a target built as a product,
a ratio, a threshold or a piecewise function of its features passes it
untouched. The random row split is wrong for a panel besides: repeated
observations of one entity land on both sides, and the score rises for a reason
that has nothing to do with leakage.

- **Models:** Ridge or logistic regression for the linear view, a shallow
  HistGradientBoosting regressor or classifier for the non-linear one. Both are
  fixed in the experiment specification and never tuned on an evaluation fold.
- **Splits:** entity-grouped folds, so no entity appears on both sides, and
  forward-time folds, so every test period is later than every training period,
  with a gap. Both views are reported; neither is collapsed into the other.
- **Preprocessing** is fitted inside each training fold only.
- **The control:** a within-entity circular shift or entity block shuffle. A
  serially correlated target is predictable from its own past without anything
  leaking, and the control is what separates the two.

This never produces `fail`. A strong fit says the target can be reconstructed,
not how any feature was built, and the report says "target reconstruction" or
"possible leakage" rather than asserting a mechanism. It abstains when the panel
is too small for the requested split, and when the `ml` extra is absent it
abstains with the install command rather than crashing or passing.

### What is not here

**Panel-model diagnostics are gone.** Hausman and Mundlak are implemented well
by `linearmodels` and R's `plm`, they answer a modelling question rather than a
key question, and a specification test says nothing about whether rows were
linked to the right entity. Carrying them here would have been scope without
evidence.

**Key-discovery search-bias correction is deferred.** The correction is right —
a winner chosen from many candidates is not comparable to a key named in
advance — but the design it needed was 200 complete candidate searches per
panel at a 900-second budget each, up to fifty hours for one panel. It returns
when it has a feasible null.

**Permutation importance and leave-one-feature-out are deferred.** They rank
which feature carries the leak. Establishing that the target can be
reconstructed at all comes first, and the ranking methods need their own null
before they mean anything.

## 11. Splits and permutation controls

**Entity-grouped:** no entity in both training and test. **Forward-time:**
every test period later than its training periods, with an optional gap. Where
both apply they are reported separately, never merged. Every generated fold is
checked for entity overlap and future-to-past leakage before it is scored, and
imputation, scaling and encoding are fitted inside the training fold only.

Five folds, five repeats, both fixed here rather than chosen per dataset.

The random-row split survives only for the fast linear screen kept from 0.5.x,
and is labelled as such. On a panel it puts repeated observations of one entity
on both sides, which is the defect this package exists to detect.

### Permutation controls

A control must destroy the relationship under test and nothing else. Permuting
individual rows of a panel destroys entity membership and serial order at once,
so a rejection cannot be attributed to either. Three controls are declared, and
each records which null it represents:

| Control | Destroys | Preserves |
|---|---|---|
| Within-period entity shuffle | entity linkage | each period's composition |
| Entity block shuffle | the feature-target link | serial structure inside an entity |
| Within-entity circular shift | feature-target alignment | marginals and autocorrelation |

**200 permutations** is the floor for any recorded development or calibration
result. Twenty is a smoke check and is labelled as one.

---

## 12. When a diagnostic abstains

Every route to `inconclusive` is named in `protocol.json` under
`minimum_data_requirements`. A diagnostic that cannot meet its requirement
abstains. It does not quietly fall back to a weaker design and report the
result as though the stronger one had run.

| Diagnostic | Abstains when |
|---|---|
| Key discovery | too few entities, periods or transitions; nothing survives screening; the search hit its time or candidate budget |
| Target reconstruction | fewer than 10 groups, 4 periods, 200 rows or 20 rows in a class; a fold cannot avoid overlap or future-to-past leakage; an optional dependency is missing |
| Panel model | singular or indefinite Hausman difference; no regressor common to both models; rank failure or only singleton entities; an optional dependency is missing |

A missing optional dependency is an abstention with an install instruction, not
a crash and not a silently degraded answer.

---

## 13. The 0.6.0 result schema

Every recorded result carries `schema_version`, `protocol_version`,
`paneldx_version`, `diagnostic`, `primary_result`, `dataset_id`, `family_id`,
`role`, `seed`, `environment`, `started_at` and `finished_at`; the environment
block carries the Python, NumPy, pandas and scikit-learn versions, the
platform and the commit. Optional-dependency fields may be null
when that dependency was not used.

Case records are written as JSON Lines **before** any summary is produced, so a
summary can always be rebuilt from the cases it claims to describe. CI
validates saved results against this list, which is what stops a result without
its provenance being committed.

## 3.30.1 — what became of the three fixes (2026-09-20)

Records the outcome of each 3.30.0 change against the gate written for it
before it was built. Nothing here changes a threshold.

**Fix 1, merge-shaped duplicates — shipped, drives the verdict.** Gate:
`entity_merge` 13 of 13 with no change on any clean file. Measured: 13 of 13
at `entity_merge` 0.1, seed 0, against 12 before; the retail case now fails
with 28 merged entities. Clean verdicts unchanged on all thirteen panels.

**Fix 3, no linkage information — shipped, drives the verdict.** Gate:
`within_period_shuffle` flagged wherever the clean key shows linkage; zero
claims on clean files. Measured: `warn / no_linkage_information` on 9 of 9
panels that reach measurement under a full shuffle. On the clean files the
assigned next row is the closest of 21 candidates 71% to 91% of the time
against 4.8% by chance, p = 0.000 on every panel: zero false claims. The
verdict is a warning and not a rejection, as the rule said: a panel with no
structure reads the same way. It is reported beside `warn` as
`damage_suspected`, because a key with no more linkage than a random
assignment cannot support within-entity modelling as it stands.

**Fix 2, exit and re-entry for splits — not shipped as a verdict.** Gate:
zero flags on clean files, required. Measured: 4 of 9 planted splits found on
the panels that reach measurement (emplUK, crime, laborsupply, snmesp); on
clean `online_retail_ii` it flags 14 to 16 of 24 periods on every one of five
permutation seeds. Not a seed fluke and not a bug: on a churny panel the
customers who leave genuinely resemble the customers who arrive, so leavers
match arrivers more often than random rows do, and the check cannot tell one
customer becoming two identifiers from one kind of customer replacing another.
The check still runs; its result — suspected, periods, named pairs — is in the
HTML card and the JSON with `drives_verdict: false`, and nothing in the status
or reason moves because of it. A split detector that conditions on the
arriver population is 0.7 work with its own preregistration.

**Frozen again.** The lift of 3.30.0 is spent; no further change to the
method in 0.6.0 except by recorded defect correction. Next: the baseline
comparison re-run as `v0.6.0-after` beside `v0.6.0`, and the development
benchmark with Gate A; any criterion that worsens is published as worsened.
The held-out run started under the frozen 3.27.0 method and is reported as
such when it lands.

## 3.30.2 — no-linkage yields to an invariant (2026-09-20, defect correction)

Written after two regression tests, not after a benchmark rate. A two-period
panel whose columns are a label and a region constant within each entity, plus
one noise column, read as `warn / no_linkage_information`, and `audit()` then
skipped the counter check. The linkage test reads numeric columns only; a
categorical invariant that identifies the entity is evidence of linkage it
cannot see.

**Rule.** `no_linkage_information` is reported only when nothing else
corroborates the key: if any invariant or monotone column holds, the linkage
verdict does not apply. Alpha, the 20 alternatives and every threshold are
unchanged; the measurement is still computed and reported.

**Why the gate is unaffected.** A within-period shuffle breaks every invariant
column too, so a shuffled key stays uncorroborated and still reads
`no_linkage_information`; a clean key was never flagged. Both are re-measured
on the thirteen development panels before this amendment is relied on, and the
result is recorded here. Measured 2026-09-20, harness shuffle seed 0. Clean:
0 of 13 read `no_linkage_information` — gate held (shares 0.22 to 0.91, p 0.000
wherever measured; four panels do not reach the measurement). Shuffled: 8 of 9
that reach measurement read `no_linkage_information` (p 0.31 to 0.86). The
miss is `electricity_load`: share 0.05 against 0.048 by chance, but p 0.001 on
its very large transition count, so the shuffled key reads `inconclusive`. In
3.30.1 the same panel was counted caught (9 of 9). The excess is examined in
3.30.3.

**Cost.** `linkage_information` looped in Python over every transition — 26 of
77 seconds on a 400,000-row panel under load. Draws are now made per
destination period for all transitions at once: same statistic, same sampling
law, a different random stream, so shares may move in the third decimal.

**Calibration of the draws.** 20,000 draws of 20 from 300 rows: none hit the
excluded row, none repeated, counts flat. Over 24 fresh structureless panels
the share averaged 0.0475 (old loop) and 0.0476 (new draws) against 1/21 =
0.0476. The seed-0 fixture two regression tests use sits high on its own
(0.047 old stream, 0.058 new, p 0.037); the panel-to-panel spread is 0.005, so
one fixture can land either side of alpha. The test that now passes stays
unedited; the one that still fails is a strict xfail with its numbers.

**Provenance.** On 2026-09-20 a concurrent, unreviewed edit to the working
tree wrote two post-hoc amendments reversing fix 3 after its results were seen,
and removed the code. The maintainer chose to keep the preregistered rule.
Those texts are preserved verbatim in a private maintainer's note (not part of
the repository), outside the protocol.

## 3.30.3 — alternatives come from persisting entities (2026-09-20, defect correction)

The 3.30.2 re-check showed fully shuffled `electricity_load` at share 0.053
against 0.048 by chance with p 0.001 on 14,321 transitions, so a shuffled key
was not called no-linkage. The destination period holds rows of meters with no
row in the source period — entrants and meters with gaps — and those rows differ
systematically from persisting meters' rows, so even a shuffled assignment beats
them slightly. Drawing the alternatives from persisting entities' rows only gave
share 0.0483, p 0.35 on the shuffled panel, and 0.7075 against 0.7095 on the
clean one.

**Rule.** The alternatives for a transition are drawn from the destination rows
of the other assigned transitions landing in that period — the rows an assigned
row is exchangeable with under a within-period shuffle — never from rows of
entities absent from the source period. A period with fewer than 21 such rows
contributes no transitions. Alternatives, alpha and every threshold unchanged.

**Expected.** Clean panels essentially unchanged, still no false claims; shuffled
`electricity_load` now reads `no_linkage_information`, 9 of 9 where measurement
is reached. Measured 2026-09-20, harness shuffle seed 0: clean 0 of 13 read
`no_linkage_information` (shares 0.21 to 0.91, p 0.000, moved by at most 0.01);
shuffled 9 of 9 that reach measurement (p 0.31 to 0.86; `electricity_load` from
p 0.001 to 0.352). Gate held on both sides.

## 3.30.4 — the held-out outcome (2026-09-20)

The split planned in 3.28.0 was opened once, on 2026-09-19 at 17:02 CST, and
ran for 20 h 51 m under the 3.27.0 method as of commit 5f61f7d. 2,716 cases,
seeds 0 to 9, 200 shuffles. None of the 3.30.x changes were in the run, and the
split is not re-run for them.

Unsafe acceptance **0.456** [0.424, 0.494] beside inconclusive 0.160, against
development 0.308 [0.197, 0.412] beside 0.320. False rejection 0 of 7. Gate A
on the held-out split alone: criteria 1, 2, 4c, 4d pass; 3, 4a, 4b, 5, 6 fail.
Worse than development on merge, late-window, partial corruption and split, and
in the headline; published as such. The shape predictions of 3.28.0 held. The
unpredicted finding: on these balanced academic panels a key that is partly
wrong from the first period reads `pass / supported`, because an invariant
column corroborates persistence — development panels more often abstained on
the same cases. Report: `validation/results/held_out/v0.6.0/report.md`.

## 3.30.5 — the alternative draw, one pass (2026-09-20, defect correction)

The development re-run `v0.6.0-after` took 315 minutes against 57 before
3.30.x; 15.4 of its 18.6 CPU-hours were `period_gaps` cases, one of them
10,173 s on a 1,380-row panel, while the median case was unchanged or faster.
The 3.30.2 draw redrew on repeats, and 20 distinct draws out of a 21-row pool
almost never succeed. The alternatives are now the k smallest of m random keys
with the assigned row's key set to infinity: the same uniform k-subset in one
pass, a different random stream. Worst case 10,173 s → 0.3 s. Clean and
shuffle gate re-measured on the thirteen panels: 0 of 13 and 9 of 9, held; the
whole check took 42 s where 3.30.3's took 6 minutes.

## 3.30.6 — merge-shaped means half the history (2026-09-20, defect correction)

In `v0.6.0-after`, 22 `duplicate_entity_periods` cases at 0.5% and 1% — below
the tolerance, a correct key with a few true duplicates — read `fail`: beijing
20 of 20, electricity 2. The 3.30.0 expectation "no change on clean files" is
**falsified** and `v0.6.0-after` is kept as the record. The rule counted an
entity as merge-shaped at three duplicated periods, an absolute number that a
1,461-period panel meets by scatter alone. Measured first: scattered duplicates
cover at most 0.11 (beijing), 0.31 (electricity), 0.20 (cigar) of an entity's
periods; a merge duplicates the whole overlapping history.

**Rule.** Merge-shaped = at least 3 duplicated periods (unchanged) *and* at
least half of the entity's periods. Two such entities, or a rate over 1%, fail
as before. Half is the plain reading of "duplicates whole histories", not a
fit. **Expected:** no fail at 0.5% or 1% duplicates on any panel; `entity_merge`
still 13 of 13; clean unchanged. **Measured:** the merge rule caused 0 fails at
0.5% and 1%; but `entity_merge` at 0.1 on `online_retail_ii` reads `pass` with 0
merge-shaped entities where 3.30.1 recorded 28 — merged customers on a churny
panel overlap in few of their periods. **Withdrawn**: right for balanced panels,
wrong for the customer-shaped one, the mirror image of 3.30.0's defect.

## 3.30.7 — a copy is not a conflict (2026-09-20, defect correction)

Measured first: no clean panel carries a duplicate (entity, period) cell; the
harness's scattered duplicates are exact copies of rows; a merge puts two
*different* rows under one key and period where the histories overlap.

**Rule.** A duplicated cell whose rows are identical is a copy — a double load
or a re-export. A duplicated cell whose rows differ is a conflict — one key, one
period, two observations: a merge or a key collision. An entity is merge-shaped
when it has conflicts in at least 3 of its periods (3.30.0's count, now over
conflicts). Two such entities, or a duplicate rate over 1% counting copies and
conflicts alike, fail as before. No new constant.

**Limit, stated now.** A hand re-entry that alters a value is a conflict under
this rule. It takes three such periods in each of two entities to fail a key.

**Expected.** 0 fails from the merge rule at 0.5% and 1% scattered copies;
`entity_merge` 26 of 26 at 0.05 and 0.1, retail included; clean unchanged.
**Measured:** 0 fails from the merge rule at 0.5% and 1% (beijing and electricity
back to inconclusive/warn); `entity_merge` 26 of 26 at 0.05 and 0.1, retail with
13 and 28 merge-shaped entities. At 0.01, untargeted, emplUK and sumhes pass and
retail warns. Held.

## 3.30.8 — the harness scores by the contract (2026-09-20, harness correction)

`v0.6.0-final` (5,044 cases, 58 minutes, 13 of 13 rekeys, false rejections
back to the 13 pre-existing retail cases) first scored unsafe acceptance 0.400
against 0.308 for the publication run, while every corruption row was equal or
better except the shuffle, where 88 of 130 cases now read
`warn / no_linkage_information`. The harness held a hand-copied set of the warn
reasons that count as evidence against the key — `partial_discontinuity` only —
and scored "this key carries no linkage" as the tool accepting the key.

**Rule.** `paneldx.verify.DAMAGE_REASONS` is the one list; the harness, the
baseline comparison and `verification_of()` all read it. A recorded run is
re-scored from its `cases.csv.gz` with `validation/harness/rescore.py`; no
verdict is recomputed and the originals are kept beside.

**Re-scored.** Unsafe acceptance **0.287** [0.181, 0.385] beside inconclusive
0.280, against 0.308 beside 0.320 for the publication run. False rejection 0 of
13. Reason-aware, publication → final: merge unsafe 0.18 → 0.06; shuffle
flagged 0.00 → 0.68 (abstained 0.99 → 0.32); rekey 1.00 both; split, late
window and partial unchanged. Gate A: 4a now ok on rekey, shuffle and merge,
worse than v0.5.0 only on `partial_corruption` 0.5; 4b, 4d, 5, 6 fail as in
every 0.6.0 run. Baseline table: `validation/results/baselines/v0.6.0-after`,
paneldx claims damage on 0% of clean files, 100% rekey, 69% shuffle, 100%
merge, 54% late window, 8% split, 0% partial.

**Frozen.** The lift of 3.30.0 is spent and the defect corrections 3.30.2 to
3.30.8 are closed. No further change to the method in 0.6.0.


## Amendment 3.30.9 — review corrections, 2026-09-20

The maintainer's instruction to perform the reviewed fixes reopens the method freeze
above. No release gate or threshold is relaxed. Whole-history benchmark anchors
now explicitly use history scope; previous pair-scoped runs cannot establish
anchor efficacy. A nonsignificant linkage test now produces an inconclusive
result, never a damage claim; the clean-noise regression tests are active again.
Panels with no overlap with v0.5.0 are excluded from 4a and included in 4d.
Historical results are preserved unchanged and do not validate this amended
method. In particular, the earlier 69% shuffle damage claim does not describe
this version. New development and publication evaluations remain required.


## Amendment 3.30.10 — effective anchor histories, 2026-09-21

Twenty offered labels do not imply twenty usable histories. Duplicate
confirmations are deduplicated, and a confirmed-entity reference now requires
at least twenty histories contributing scores to its fit. A short or gappy
history can be real without supplying the transitions needed by the estimator.
The benchmark records the actual reference source and refusal. Paired Gate A
comparisons use only recorded `confirmed_entities` references, excluding
within-file fallback and legacy rows whose source cannot be established.
Anchor evaluation errors are recorded instead of disappearing into blank
fields. No decision threshold or release gate is changed.

The direct-distribution, transfer and unique-split proposals are development
experiments, recorded under `validation/results/experiments`. Their plans and
failures are retained; they are not additions to the shipped detector. The
confidence-bound proposal is also experimental until its control and detection
gates have been evaluated. Opened held-out panels are excluded throughout.


## 3.32.0 — Stage 2: anchor lookups in the shipped tool (2026-11-29)

The AI-targeted anchor (`paneldx/active_anchor.py`, merged at bf5d47a) is
connected to `validate_key`, `audit` and the command line (`paneldx anchor`,
`audit --anchor`). A design is drawn before any answer exists, bound to the
data file by SHA-256 and to the key and period columns; its scoring settings
(source error e, alpha, the verified claim) are fixed at the draw and can only
be made stricter afterwards.

**Verdict rules.** An anchor `fail` fails the key (`anchor_mislinked`) from
pass, warn or inconclusive; an existing `fail` keeps its reason. An anchor
`verified` records `anchor_lookups` as what the verdict was checked against and
turns an `inconclusive` key into `pass / anchor_verified`; it never cancels a
structural `fail` or a `warn` naming damage. An inconclusive anchor changes
nothing and is reported. The anchor is applied on every path, including panels
where the measurement abstained.

**Correction made at the same time.** The `verified` bound assumed the source
erred symmetrically. `source_error` now bounds both the false-alarm and the
miss rate, and the Chernoff bound on the uniform part's "no" share is divided
by 1 − e. Found in review of the paper draft; no result had been recorded under
the old bound.

Suspicion for the AI part defaults to each entity's stranger probability from
the contamination fit when the fit flagged anything; otherwise the design is
uniform. The design file records which.

## 3.32.1 — Stage 2 with real answers (2026-11-29)

Plan `validation/results/experiments/real_source_anchor/plan.json`, committed
(56ebaa7) before any lookup was answered. Development and calibration panels
only. Each lookup compares an ID's rows with an official second source under a
rule fixed in the plan: produc against BLS CES employment (FRED), cigar against
CDC's Tax Burden on Tobacco, sumhes against Penn World Table 5.6.

**Result** (`results.md` in the same directory). Source error on the correct
key: produc 0 of 48, sumhes 0 of 125, cigar 3 of 46 (6.5%, above the stated
5%; one disputed year each in three states). No false fail in any registered
arm (worst cell 1.9%, cigar). Shuffle and a rekey dressed in valid-looking
names found at 98–100% with 10 lookups. 10% partial or late-window damage found
7–27% by uniform lookups at budget 10 and 80–100% with paneldx's suspicion
choosing half of them.

**The finding that changes the method.** The registered arms never exercised an
AI aligned with the source's errors, because paneldx's suspicion was exactly 0
on every clean ID. A post-hoc stress test did: with an AI scoring 1 on exactly
the IDs the source disputes, a correct key failed 64% of the time at budget 10
on produc's secondary rule, a source *below* the stated 5% error. The fail test
assumed each lookup errs independently of which IDs were asked. A register is
not a coin: it is wrong on particular IDs every time, and what makes an ID look
odd to the AI (a revised year, an outlier) can also make it disagree with the
record. Corrected in 3.32.2.

## 3.32.2 — the fail test holds for a source wrong on fixed IDs (2026-11-29, defect correction)

Post hoc: written after the 3.32.1 results. The fail test compared the "no"
answers among the asked IDs with Binomial(asked, e), which is valid only when
the source's errors do not depend on which IDs are asked.

**Model, stated now.** On a correct key each ID has its own chance of a false
alarm, fixed or random. Those chances average at most e over the panel's IDs.
For misses, the same holds over this panel's mislinked IDs. IDs err
independently of one another. The AI may know which IDs the source disputes. A
register wrong on particular IDs every time is inside the model. A source that
answers every lookup the same way at once is not.

**Rule** (730cb7a, 85fc3ae). Two counts, each bounded whatever the AI chose by
Hoeffding (1956, Theorem 4) for sums of independent Bernoullis:

- the uniform part's "no" answers, against Binomial(N, q e);
- all "no" answers, against Binomial(N, e).

They are Bonferroni-combined. With no targeted lookup, the uniform count is
used alone. The old test stays behind `independent_errors=True`, declared at
the draw and stored with the design.

Two further changes:

- `draw_anchor` gives the whole budget to the uniform part when the budget is
  at most `robust_fail_threshold(N, e)` (3b85eab). The targeted lookups could
  not reach a fail and would only take lookups away from the uniform part.
- A design with no seed draws a fresh random one and records it (85fc3ae). A
  fixed default seed made the uniform part a fixed function of the sorted IDs,
  so against fixed disputes the verdict was fixed rather than tested.

Alpha, e, budgets, the verified claim and every threshold are unchanged.

**Measured.**

- *Simulation* (`experiments/active_anchor/`, run on Kaggle, 400 IDs, 1,000
  repetitions per cell). An AI aimed exactly at fixed disputes covering 2.5% or
  5% of IDs failed a correct key at most 0.021 of the time under the default
  rule, against 0.96–1.00 under the old one. Clean-key false fail was at most
  0.026 in every arm. False verified with a one-sided source was at most
  0.015.
- *Real sources* (`experiments/real_source_anchor_final_rule/`, the 3.32.1
  grid unchanged). Clean false fail at most 0.013. Aligned stress test at most
  0.010, down from 0.64 and 1.00.
- *Independent adversarial review.* An exact search over 13,728 fail and
  27,020 verified configurations, plus Monte Carlo on 3,852 more, found no
  violation inside the model. Worst false fail was 0.86α, worst false verified
  0.29α. Outside the model, correlated errors break both claims: if every
  lookup says "no" together with probability e, a correct key fails with
  probability e. The independence of IDs' errors is load-bearing and is stated
  in the docstrings and the guide.

**Cost.** At e = 0.05 the AI's lookups count only once all "no" answers exceed
what a source wrong on 5% of all IDs could give.

- On state panels with 46–48 IDs, 10% partial or late-window damage was found
  at 1–10% with the AI at budget 10, below uniform lookups (6–24%). Under the
  old rule it was 80–100%.
- In simulation with 400 IDs, a strong AI found 5% damage at most 15% of the
  time against 21% for a uniform sample. 3b85eab removes that loss.
- Power returns with a tightly bounded source. Exploratory, at a stated
  e = 0.01: 70–100% at budget 10 and 91–100% at 20–30 on produc and sumhes,
  with no false fail. G3a and G3c of 3.32.1, registered for the old rule, are
  not met under the new one, and are reported rather than re-judged.

**Also recorded** (`experiments/active_anchor/`). Under the independent-errors
test, sampling the AI's top suspects found 5% damage at 30 lookups 95% of the
time. The variance-optimal rule of active inference, √(s(1−s)), found it 19%
of the time, and a uniform sample 21%. Estimation-optimal sampling is not
detection-optimal.

**Frozen.** The method for the locked final test (3.33.0) is release/0.6.0 at 85fc3ae.

## 3.33.0 — the locked final test, preregistered (2026-11-29)

*The binding record is `validation/results/held_out_2/plan.json` (24823c8), committed before anything is run on these panels.*

The method is frozen at `paneldx/` as of 85fc3ae (release/0.6.0 through bb7f22f
merged; bb7f22f touches only protocol documents). The harness that runs this test
was added on `exp/locked-final-test`; `paneldx/` itself is unchanged
(`git diff 85fc3ae -- paneldx/` is empty). Since 85fc3ae the shipped anchor draws
a fresh random seed by default; the harness passes explicit, preregistered seeds
so the run is reproducible and its shards deterministic. The harness's fast
scorer passes `targeted=` as `estimate()` does, and is checked against it. This is step 4 of the research plan:
both stages of 0.6.0 run once on panels nobody in this project has used, and the
result is published as found.

**The split.** A new role, `held_out_2`, holds three panels, each with an
official second source from a different issuer:

| Panel | Family | Shape | Second source | Lookup | Stated e |
|---|---|---|---|---|---|
| `wdi_population` | `world_bank_wdi` | 217 economies x 33 years (1990-2022), balanced | UN WPP 2024, total population, estimates 1950-2023 | population, 5% relative | 0.05 |
| `imf_weo` | `imf_world_economic_outlook` | 197 economies x 45 years (1980-2024), unbalanced | UN WPP 2024 (same file) | population, 10% relative | 0.10 |
| `bea_state_income` | `bea_regional_accounts` | 51 states x 76 years (1950-2025), balanced | Census midyear state estimates (intercensal 1971-2019, Vintage 2025 for 2020-2025) | population, 3% relative | 0.05 |

The panels are built by `scripts/prepare_heldout2.py` from raw files whose
SHA-256 are recorded in the manifest. They are never fetched: the fetcher refuses
the role whatever flags it is given, no benchmark profile selects it,
`cases.py` refuses it outright, and only `locked_final.py --open-held-out-2` runs
on it, after checking every file of the data bundle against `bundle.json` and
the manifest.

**Substitutions.** `guns` (AER) was a candidate and is dropped: its murder rate
comes from the FBI UCR state series, as does the opened held-out `murder` panel,
and murder's years fall inside Guns'. That is the rule that dropped `fatalities`
against `usseatbelts`, and it is applied the same way. `fatalities` stays
excluded. `imf_weo` takes Guns' place; its panel was obtained headlessly from the
IMF DataMapper API rather than the JavaScript download page. All three are
recorded in `excluded_candidates`.

**Stage 1.** The corruption benchmark (`cases.py`) on the three panels with the
development profile v0.6.0-final used: seeds 0-9, 3 shuffles, every declared
level, the same per-case records, and the eight Gate A criteria from
`gate_a.py` on `held_out_2` alone. (3.28.0 used the publication profile; this
test uses the development profile so the result reads like for like with
v0.6.0-final. Stated, not hidden.)

**Stage 2.** The real-source anchor of 3.32.1/3.32.2 on the same panels: the
lookup rule R1/R2/R3 (R2's window starting at the ID's own first period, for the
unbalanced IMF panel), eleven cells (clean, rekey with valid-looking names,
shuffle, merge/split/partial_first/late_window at 10% and 20%), corruption seeds
0-9, four arms (none, paneldx suspicion, adversarial, aligned with the source's
clean-key disputes), budgets 10/20/30, 2,000 designs per cell, alpha 0.05,
verify_share 0.10, both fail rules, and every design drawn twice: directly with
`active_anchor.design`, and through `paneldx.anchor.draw_anchor`, so the shipped
rule (every lookup uniform when targeted lookups cannot reach a fail) is what is
scored.

**Decision gates (thresholds and predictions written before the run).**

- **G1 source error**: per panel, the lookup's false-alarm rate on the
  documented key is at most the stated e. Predicted to pass on all three. Where
  it fails, the anchor's guarantee is not claimed for that panel and G2 there is
  descriptive.
- **G2 validity**: on every G1-passing panel, the robust rule's clean-key false
  fail is at most 0.05 in every arm (aligned included), budget and path; a cell
  violates it only if its Wilson 95% lower bound exceeds 0.05. Predicted to pass
  everywhere. A violation is a defect in the shipped default and is reported as
  one. The independent rule is reported beside it and predicted to break in the
  aligned arm wherever the source disputes enough IDs.
- **G3 power** (decides which power claims may be made, not validity):
  (a) shuffle and rekey caught at least 95% of the time at budget 10 by uniform
  lookups; (b) 20% partial and late-window damage caught at least half the time
  at budget 30 through `draw_anchor`; (c) where `draw_anchor` falls back to
  uniform lookups, it detects no less than the direct AI design, to within 0.05.
  Predictions per panel are in the plan; (b) is predicted to fail on `imf_weo`,
  whose stated e of 0.10 is the price of its source.
- **C1 correlated errors** (reported, not gated): the clause and the periods of
  every clean-key dispute; disputes concentrated in one period (at least three
  IDs and half of all disputes) flag a common cause, against the fail test's
  assumption that IDs err independently. Predicted not flagged.
- **G4 Stage 1**: Gate A as the protocol defines it, on this split alone.
  Predicted not green.

**What happens next.** The run is executed once, on Kaggle, in the shard count
the plan states. Shard outputs are merged by `locked_final.py --merge`; the
merged result is published with its gates as computed, whatever they show. No
threshold, tolerance, crosswalk, stated error, cell, arm, seed or gate changes
after any result is seen. A bug found in the harness after the run is fixed and
the run repeated only if the bug changes which computation was performed (not
its outcome), and both the bug and the first run's numbers are published. If a
defect in `paneldx/` is found, this split is spent like the first: its results
become development results.

**Seen before this plan.** File shapes, column names, ID lists, missing-value
counts and SHA-256s; World Bank and IMF code lists; Census and WPP schemas and
categorical codes; and, by accident, a few values listed in the plan's
`seen_before_plan` (IMF population for Sudan, Afghanistan and Albania; three BEA
region aggregates). No panel value was compared with any second-source value.

## 3.33.1 — the locked final test: result (2026-11-29)

Run once on Kaggle (4 private shards, 06:19–06:42 UTC), merged, and published as
found in `validation/results/held_out_2/v0.6.0/report.md`. Code and plan hashes
were verified. Shard 1's first launch stopped before any computation, on a
launcher path bug outside the hashed code (899bf59).

**G1 failed on two of three panels, against a prediction of three passes.**
- Census vs BEA: 0 of 51 states disputed.
- UN WPP vs World Bank: 17 of 217 economies (0.078, stated 0.05).
- UN WPP vs IMF: 42 of 197 (0.213, stated 0.10).

The error bounds were set from documentation, and documentation understated
the definitional differences between international population series. The
anchor's guarantee is therefore claimed for bea only.

**On bea, every gate passed.** G2 held in all 24 cells (0.000), including the
AI aimed at the source's disputes. G3a, G3b and G3c passed.

**On wdi and imf** (descriptive):
- The default rule's clean false fail rose to 0.073 and 0.454, with a source
  worse than stated. The aligned AI's worst case was 0.043 and 0.240.
- The old independent-errors rule failed the correct key 1.000 of the time with
  the aligned AI.
- Shuffle and rekey were caught 0.99–1.00 of the time.
- The uniform fallback of 3b85eab detected 0.01–0.42 more than the direct
  design.

C1 flagged wdi: its disputes recur across years for the same economies, outside
the independence model.

**Stage 1** Gate A was not green, as predicted:
- 0 of 568 key-correct cases rejected;
- rekeys caught 3 of 3;
- unsafe acceptance 0.139 beside inconclusive 0.572.

**Consequence.** The 0.6.0 claim stands as stated and conditional: a correct
key fails at most alpha of the time if the source errs at most e. The
documentation must instruct users to *measure* e on a trusted sample before
relying on lookups. No setting changes for 0.6.0. This split is spent.

## 3.33.2 — errata (2026-11-29)

Corrections found while writing the paper from the recorded files. No verdict
was recomputed, and no earlier amendment text is rewritten. Each entry gives
the value the files support.

1. **3.20.1 and 3.22.0, the 50% oracle level:** 8 of 13 panels separated, not
   9 (`experiments/upper_bound_3.20.0.txt`). The total of 21 of 39 given there
   (13 + 8 + 0) was already right.
2. **3.30.4 and 3.30.8, the development inconclusive rate:** 0.329 for the
   publication run, not 0.320. 0.320 is the v0.6.0-gateA figure. The held-out
   report was corrected in 6d4dcc7.
3. **3.30.4 and the held-out report, late-window catch rates:** 0.10 / 0.65 /
   0.61 / 0.12 at 10 / 20 / 50 / 100% damage (4/40, 28/43, 30/49, 6/50 cases),
   not 0.07 / 0.47 / 0.50 / 0.10.
4. **3.30.4 and the held-out report:** "a key that is 50% wrong still reads
   pass / supported" is wrong. At 50% partial corruption no held-out case read
   `pass` (63 warn, 6 inconclusive). The claim that holds is that partial
   corruption is caught (`fail`, or a warn naming damage) on 0.3–0.5% of cases.
5. **The held-out `gate_a.md`, 3.30.4:** under 3.28.0 and 3.30.9, panels with
   no v0.5.0 baseline belong in criterion 4d, not 4a. The stored file scores
   them as 4a (FAIL) and reports 4d as having no panels.
6. **The locked test (3.33.1 report summary):** the uniform fallback detected
   0.01–0.42 more than the direct design, not "10–42 points". The gate table
   was right.
7. **The locked test, Stage 1 Gate A:** criterion 1 fails vacuously (no
   assessable `invariant_column_removal` case), and criterion 4a passes
   vacuously (no comparable case). Neither is evidence either way.
8. **3.32.2 reported simulation (a223fdc) and real-source re-scoring (3390d97)
   made before 85fc3ae.** 85fc3ae dropped the Bonferroni factor for
   untargeted designs. Both were re-run at 35944c0 under the frozen rule
   (`experiments/active_anchor_frozen_85fc3ae/`,
   `experiments/real_source_anchor_frozen_85fc3ae/`).
   - Real-source tables: reproduced exactly.
   - Simulation: 14 of 366 cells changed, all uniform-only cells gaining
     power. Validity bounds unchanged: clean false fail at most 0.026, aligned
     AI at most 0.021, one-sided false verified at most 0.015.
9. **`active_anchor` docstring:** `aim="detect"` raises, rather than maximises,
   the expected number of "no" answers. `aim="estimate"` detected about as
   often as uniform (within 0.03), not less often. Corrected (text only).
10. **The adversarial review quoted in 3.32.2:** scripts and outputs are now
    committed (`experiments/adversarial_review_3.32.2/`, 809862e) and
    reproduce the figures quoted.

## 3.33.3 — privacy redactions (2026-11-30)

Before publication, the public record was checked for names of people and
tools, private files and personal paths. Each item below was replaced in place.
Why: they named a person and a tool, cited a private file that is not part of
the repository, or exposed a personal account or home directory, in records
that will be public. No figure, rule, threshold or verdict changed, and no
result was recomputed.

1. **`validation/protocol/protocol.md`, 3.30.2 "Provenance", and
   `validation/protocol/protocol.json`, 3.30.2 `provenance_note`.** The name of
   the tool that made the edit became "a concurrent, unreviewed edit to the
   working tree"; the maintainer's given name became "the maintainer"; the path
   of the untracked note holding the two reversed texts became "a private
   maintainer's note (not part of the repository)". What happened, when, and
   that the preregistered rule was kept are unchanged.
2. **`validation/results/experiments/active_anchor/environment.json`, `where`.**
   The Kaggle account and kernel name became "private Kaggle kernel"; the
   kernel version and CPU session are kept.
3. **`validation/results/experiments/review_corrections_3.30.9/final-suite.log`,
   line 19.** A home-directory prefix in a captured warning became `~`.
4. **`validation/results/experiments/linkage_gate_3.30.3/recheck_linkage_gate.py`
   and `validation/results/experiments/merge_rule_3.30.7/recheck_merge_rule.py`.**
   A hard-coded home-directory repository root became the scripts' own
   location (`Path(__file__).resolve().parents[4]`), which is the same
   directory when they are run from a checkout. Their recorded outputs are
   unchanged.
5. **`validation/results/experiments/real_source_anchor/results.md`,
   "Deviations".** A reference to who asked for two extra outcomes became
   "on request".
6. **`validation/results/experiments/real_source_anchor_frozen_85fc3ae/results.md`,
   header (a correction, not a redaction).** It said every table reproduced
   `real_source_anchor_final_rule/`. The registered e = 0.05 tables match in
   203 of 204 rows (one cell differs by 0.01); the exploratory e = 0.01
   section differs in 20 rows, all budget-30 cells of the robust rule, after
   85fc3ae dropped the Bonferroni factor for designs with no targeted lookup.
   The header now says so; no table was edited. This also corrects 3.33.2
   item 8, which said the real-source tables were reproduced exactly.

`validation/results/held_out_2/plan.json` (fingerprinted in the
preregistration) and `validation/results/held_out_2/amendment_3.33.0_draft.md`
are left as they are.

## 3.34.0 — held_out_3 registered (2026-11-29)

*Entered into the protocol on 2026-12-08, unchanged from the draft committed with the registration. The
binding record is the `held_out_3` entries of `validation/manifests/datasets.json`
(manifest 1.5.0) and `validation/held_out_3/registration.md`, committed before
any 0.7 code ran on any data.*

0.7.0 is LLM-free: it adds curated domain packs (declared invariants, counters
and orderings for clinical, finance, geography and education/HR panels), source
cards with a measured source error, and a shape-aware lookup rule. Its locked
test needs panels nobody in this project has used, registered before any of that
code exists. This amendment registers them. It sets no gate, threshold or
prediction; those come in the 0.7.0 freeze amendment, which may not change the
panel list.

**The split.** A new role, `held_out_3`, holds nine panels:

| Panel | Family | Domain | Shape | Second source |
|---|---|---|---|---|
| `faostat_crops` | `faostat` | geography | 994 country-crop pairs x 12 years (2012-2023) | USDA FAS PSD |
| `nces_ccd_wa` | `nces_ccd` | education | 345 Washington LEAs x 6 school years (2016-2021) | WA OSPI enrollment |
| `fdic_banks` | `fdic_call_reports` | finance | 6,339 institutions x 10 year-ends (2015-2024) | FFIEC CDR call reports |
| `cms_nursing_homes` | `cms_nursing_home_compare` | clinical | 15,814 CCNs x 7 December snapshots (2019-2025) | none |
| `eicu_demo_labs` | `physionet_eicu_crd_demo` | clinical | 2,408 ICU stays x lab offsets | none |
| `ncua_credit_unions` | `ncua_call_reports` | finance | 5,431 credit unions x 6 December cycles (2019-2024) | none |
| `irs_soi_county` | `irs_soi_county_income` | geography | 2,905 counties x 8 tax years (2015-2022), balanced | none |
| `ipeds_institutions` | `ipeds` | education | 8,670 institutions x 9 years (2015-2023) | none |
| `gss_panel_2010` | `gss_panel` | education/HR | 2,044 respondents x 3 waves (2010-2014) | none |

Each entry records the prepared file's SHA-256 and shape, the SHA-256 of every
raw input and second-source file, the licence, the family, the domain and the
entity universe. The panels are built by `scripts/prepare_heldout3.py` from the
recorded raw files (built twice; byte-identical). They are never fetched: the
fetcher refuses the role whatever flags it is given, no benchmark profile selects
it, `cases.py` refuses to plan or load it (by role and by file digest), and the
0.6.0 locked runner and the real-source harness refuse it. Only the 0.7.0 locked
runner, under a plan committed beforehand, will open it.

**Families.** All twelve families (nine panels, three second sources) are new:
none is used by any other split, by an excluded candidate, or as a second source
of 3.32.1 or 3.33.0. No panel was chosen for a documented ID break: FAOSTAT
starts after the last country split (2011), and the county panel leaves out the
four states whose county codes changed in or next to its years. Those breaks
belong to the natural-experiments study.

**Exclusions.** The split is excluded from LLM training and development for
0.7.0 and 0.8.0 (`validation/held_out_3/llm_training_exclusion.json`, enforced by
`validation/llm_training_guard.py` and `scripts/check_training_leakage.py`), from
the prevalence study, and from the natural-experiments study. Every entry says so
in `excluded_from`.

**Substitutions.** The RAND HRS file (registration required, no redistribution),
California's enrollment files (the site refuses scripted downloads; Washington is
used instead), Eurostat NUTS-2 (geography recodings), the Federal Reserve LBR
(large banks only) and the SEC financial statement data (recycled security
identifiers) were considered and not registered; all are in
`excluded_candidates`. No ticker- or CUSIP-keyed panel is in the split. If a raw
file no longer matches its digest at the locked run, the panel is dropped and
the drop reported; nothing is added.

**Seen before registration.** File structure, column names, code lists, row
counts, prepared shapes and missing counts. By accident: one FDIC API row with
its digits masked, and the identifier row of one bank in a second-source CDR file
(no financial value). No panel value was compared with any second-source value,
and nothing — paneldx, the harnesses or any model — was run on any of these
panels. The full list is in `registration.md`.

## 3.35.0 — the 0.7.0 locked test on held_out_3 (2026-12-08)

*Committed before the split is opened. The binding record is
`validation/held_out_3/plan.json`, run by `validation/harness/locked_070.py`
with the second sources of `validation/harness/heldout3_sources.py`; the code
digest is fixed in `validation/held_out_3/freeze.json`. The panel list is the
one 3.34.0 registered, unchanged.*

**Stage 1.** The benchmark of `cases.py` on all nine panels, development
profile (seeds 0-9, 3 shuffles, every level), in three arms on identical cases:
no pack (0.7.0's default), `packs="auto"`, and each panel's domain pack named.
Each panel's documented key is also checked under every arm, with
`suggest_packs`, and a numeric-only view (every name removed) is checked under
`packs="auto"`.

**Stage 2.** On `fdic_banks` (FFIEC call reports), `nces_ccd_wa` (OSPI
enrollment) and `faostat_crops` (USDA PSD), the source error is measured the
way the guide tells users to: a source card on 60 random in-scope IDs
(one-sided Clopper-Pearson, delta 0.01). The anchor's fail test then runs on
the remaining IDs at the card's bound, in the 3.33.0 cells, at budgets
10/20/30, through `paneldx.anchor.draw_anchor` with no scores and with the
CLI's default scores.

**Gates and predictions** (from the freeze draft, section 3.3, written before
the runner existed):

- **H1:** packs raise no warn on a correct key (Wilson lower bound at most 0.05
  per panel and arm), and never fail one. *Predicted met.*
- **H2:** the named arm cuts pass-on-a-broken-key by at least 10 points on the
  panels where it applies a rule. *Predicted met, on two panels only.*
- **H3:** the inconclusive share per arm is reported, not gated. *Predicted to
  fall by less than 5 points.*
- **H4:** no confident wrong pack suggestion, and none on a numeric-only view.
  *Predicted met.*
- **G1:** the card's bound holds on the other IDs: the clean-key false fail has
  a Wilson lower bound at most 0.05. *Predicted met on FDIC and NCES, at risk on
  FAOSTAT.*
- **G2:** 20% partial and late-window damage is caught at least half the time at
  budget 30. *Predicted met on FDIC, not on FAOSTAT.*
- **G4:** Gate A on arm none. *Predicted not green.*

The run happens once and is published as found. No threshold, tolerance, arm,
seed, gate or crosswalk changes after a result is seen. A `paneldx/` defect
found in the run spends the split, and its results become development results.

## 3.35.1 — how the held_out_3 run is executed (2026-12-09)

*Written after the first attempt, which produced no result. Nothing the test
measures, no gate, threshold, seed, arm, cell or prediction changes; the plan
of units and its digest (`plan_sha256` f9b32b1e…) are the same.*

**What happened.** The four Kaggle jobs of 3.35.0 started on 2026-12-08 at
about 15:20 UTC, each with 2,691 units on four workers. A job writes its
results only when every unit is done. Jobs 1, 2 and 4 reached Kaggle's 12-hour
limit and were stopped; nothing was written. Job 3 stopped after 11.5 hours
with `ValueError: source_error must be in [0, 0.5)`: the runner passed one
Stage 2 panel's card bound, which was 0.5 or more, to `draw_anchor`.

**What was seen.** Only the job logs: the command, the unit count, that error
message and the run times. No unit result, card count, verdict or rate was
seen. The error says that one of the three Stage 2 cards is unusable
(`paneldx.sources.MAX_USABLE_RATE`); it does not say which.

**Why it is the runner, not paneldx.** `draw_anchor` refusing a source error
of one half or more is paneldx working as documented. `plan.json` already
says what an unusable card means (G1 "violated if … or the card unusable");
the runner did not implement that case. The rule that a `paneldx/` defect
spends the split does not apply, and no `paneldx/` file changes.

**Changes, all in `validation/harness/locked_070.py`:**

1. A Stage 2 unit whose card is unusable is recorded as
   `skipped: card_unusable` and runs no anchor. G1 is then not met for that
   panel, as `plan.json` says, and G2 is reported as not evaluable.
2. Each unit's result is appended to a file as it finishes, so a stopped job
   keeps what it did.
3. `--deadline-hours`: after it, no unit starts and the job ends without a
   shard file. A shard file still needs every unit, and the merge still
   needs every unit exactly once, from one code digest.
4. The run uses 20 shards (unit index mod 20) with an 11-hour deadline. Shard
   k of 20 holds the same units whatever else runs; if one stops, it is
   re-run as shards k and k + 20 of 40.

The run is again once and published as found. The new code digest and the
unchanged plan and bundle digests are in `validation/held_out_3/freeze.json`.

## 3.35.2 — 0.7.0 pre-release review: privacy redactions (2026-12-10)

Before the 0.7.0 release the public record was checked again, as for 0.6.0
(3.33.3), for names of people and tools, private files, personal accounts and
home directories. Each item below was replaced in place. No figure, rule,
threshold, seed or verdict changed, and no result was recomputed. `paneldx/`
is byte-identical to the freeze (8a92e01). The held_out_3 digest (`paneldx/`,
`validation/harness/`, `validation/manifest.py`; `ef58ef0d…`) and the
prevalence half-A digest (`paneldx/` and `scripts/prevalence/run_half.py`;
`c2d6f299…`) still match. The natural-experiments digest (`b1a1624d…`) covers
all of `scripts/` as well, so it matches 8a92e01 only: it had already moved
before this review, when the held_out_3 runner (51dc59b, 737a52a, e7e4ac4) and
the prevalence audit stage (42ad678) were added, and the edits to `scripts/`
below move it again. Its runner refuses any other checkout; a re-run starts
from 8a92e01.

1. **`scripts/prevalence/kaggle_s3/`** (`kernel-metadata.json`,
   `paneldx-prevalence-s3.py`, `s3_driver.py`). The Kaggle account that owned
   the S3 notebook and its private datasets became a placeholder,
   `KAGGLE_USER`, held in one `OWNER` constant per script. The notebook ran
   before this change and does not run again.
2. **`validation/prevalence/criteria.md`, S3.7.** The same account was removed
   from the notebook's name; the notebook is still described as private.
3. **`validation/held_out_3/registration.md`, "What changed while
   registering".** The path of an untracked planning file, which named a tool,
   became "a private maintainer's note, not part of the repository"; "the
   user" became "the maintainer".
4. **`validation/protocol/protocol.md`, amendment 3.30.9.** "The user's
   instruction" became "The maintainer's instruction".
5. **`validation/results/experiments/counters/` (`plan.json`, `run.json`),
   `rank_lock/` (`plan.json`, `plan.md`) and `row_index/plan.json`.** A
   home-directory repository root was removed, leaving repository-relative
   paths (`tests/validation/data`). The checksums the records hold are of the
   data files and are unchanged.
6. **`validation/results/held_out_3/v0.7.0/findings.md`.** A paragraph states
   where the run happened. The three `stage1/*/environment.json` files were
   written by the merge step and describe the merging machine (macOS, numpy
   2.5.5, pandas 3.1.2); every unit ran on Kaggle (Linux, Python 3.13.18, numpy
   2.1.3, pandas 2.3.3), as `stage2/results.json` `meta.environments` records
   for all 20 shards. The environment files are left as written.
7. **`protocol.json`, `held_out_3_status`.** "frozen; first attempt produced no
   result; re-run under protocol 3.35.1" became the run's date, protocol, code
   digest and results folder, and "spent", as `held_out_2_status` reads.
8. **`validation/results/held_out_3/v0.7.0/shards/`.** The 20 shard files the
   merge read are added, as `held_out_2/v0.6.0/shards/` was; re-merging them
   gives identical cases and gates.

The protocol version is stamped in `protocol.md`, `protocol.json`,
`validation/manifests/datasets.json` (which still read 3.33.3, so
`scripts/check_validation_setup.py` failed) and `experiments-0.6.0.json`.
