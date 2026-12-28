# One-at-a-time threshold sensitivity: plan

Written and committed before any perturbed run. The machine-readable plan is
`plan.json` beside this file, produced by
`python -m validation.harness.sensitivity --write-plan` from
`validation/thresholds.json` and the tables in
`validation/harness/sensitivity.py`; `tests/unit/test_sensitivity_harness.py`
keeps the two in step. Shards record the SHA-256 of `plan.json`, and the merge
refuses shards run under another plan.

## Question

`validation/thresholds.json` records 138 numeric defaults. 66 that a verdict
reads have basis `unjustified`: chosen by hand, never varied. Do the
development benchmark's verdicts depend on them? Each in-scope threshold is
moved to each value of its grid with every other threshold at its default,
every case of the benchmark below is rerun, and each case's status is compared
with its status at the defaults.

This is a sensitivity record on development data. It is not an accuracy
measurement, it selects no value, and it changes no default.

## Thresholds in scope (30)

21 with basis `unjustified`, and 9 with basis `experiment` (7) or `convention`
(2) on the same code path, for comparison: a threshold that was chosen by an
experiment should, if anything, be the more sensitive of the two kinds, since
an experiment only fixes a value where it matters.

Arm `key`: `validate_key` on every case, alone and with twenty untouched
entities confirmed through review mode (the benchmark's anchored run). Arm
`counters`: `paneldx.traps.detect_counters`, the screen `audit` runs on a
working key, on every case's panel.

How a threshold is changed (`kind`): `policy` through `dataclasses.replace` on
the policy passed in; `constant` by monkeypatching the module constant inside
the worker process (every `from` import of it and every function default that
names it, found from the source; checked against the registered value before
and after, restored in a `finally`; see
`validation/harness/sensitivity_probe.py`); `call` by the argument the harness
passes.

| threshold | basis | arm | kind | default | rule | grid (label) |
|---|---|---|---|---|---|---|
| `KeyValidationPolicy.invariant_violation_rate` | unjustified | key | policy | 0.02 | share | 0.01 (x0.5), 0.016 (x0.8), 0.025 (x1.25), 0.04 (x2) |
| `KeyValidationPolicy.monotone_violation_rate` | unjustified | key | policy | 0.05 | share | 0.025 (x0.5), 0.04 (x0.8), 0.0625 (x1.25), 0.1 (x2) |
| `KeyValidationPolicy.duplicate_cell_rate` | unjustified | key | policy | 0.01 | share | 0.005 (x0.5), 0.008 (x0.8), 0.0125 (x1.25), 0.02 (x2) |
| `KeyValidationPolicy.pass_supported_fraction` | unjustified | key | policy | 0.4 | share | 0.2 (x0.5), 0.32 (x0.8), 0.5 (x1.25), 0.8 (x2) |
| `KeyValidationPolicy.pass_minimum_supported_columns` | unjustified | key | policy | 2 | count | 1 (-1), 3 (+1), 4 (+2) |
| `KeyValidationPolicy.warn_supported_fraction` | unjustified | key | policy | 0.15 | share | 0.075 (x0.5), 0.12 (x0.8), 0.1875 (x1.25), 0.3 (x2) |
| `KeyValidationPolicy.minimum_usable_columns` | unjustified | key | policy | 3 | count | 1 (-2), 2 (-1), 4 (+1), 5 (+2) |
| `KeyValidationPolicy.minimum_steps` | unjustified | key | policy | 20 | count | 10 (x0.5), 16 (x0.8), 25 (x1.25), 40 (x2) |
| `paneldx.evidence.MAX_DISTINCT_FRACTION` | unjustified | key | constant | 0.5 | share | 0.25 (x0.5), 0.4 (x0.8), 0.625 (x1.25), 0.75 (x2) |
| `paneldx.evidence.NO_COMPARISON_SHARE` | unjustified | key | constant | 0.9 | share | 0.8 (1-x2), 0.875 (1-x1.25), 0.92 (1-x0.8), 0.95 (1-x0.5) |
| `paneldx.evidence.REFERENCE_MINIMUM_ENTITIES` | unjustified | key | constant | 20 | count | 10 (x0.5), 16 (x0.8), 25 (x1.25), 40 (x2) |
| `paneldx.evidence.MIN_SCALE` | unjustified | key | constant | 0.02 | share | 0.01 (x0.5), 0.016 (x0.8), 0.025 (x1.25), 0.04 (x2) |
| `paneldx.evidence.IDENTIFIABLE_SCALE` | unjustified | key | constant | 0.8 | share | 0.6 (1-x2), 0.75 (1-x1.25), 0.84 (1-x0.8), 0.9 (1-x0.5) |
| `paneldx.fingerprints.RANK_CORRELATION_THRESHOLD` | unjustified | key | constant | 0.98 | share | 0.96 (1-x2), 0.975 (1-x1.25), 0.984 (1-x0.8), 0.99 (1-x0.5) |
| `paneldx.fingerprints.MINIMUM_PERIODS` | unjustified | key | constant | 3 | count | 2 (-1), 4 (+1), 5 (+2) |
| `paneldx.fingerprints.IDENTIFIER_SHARE` | unjustified | key | constant | 0.99 | share | 0.98 (1-x2), 0.9875 (1-x1.25), 0.992 (1-x0.8), 0.995 (1-x0.5) |
| `paneldx.keys.NEAR_FLAT_SHARE` | unjustified | key | constant | 0.99 | share | 0.98 (1-x2), 0.9875 (1-x1.25), 0.992 (1-x0.8), 0.995 (1-x0.5) |
| `paneldx.review.CONFIRMED_REAL_SHARE` | unjustified | key | constant | 0.8 | share | 0.6 (1-x2), 0.75 (1-x1.25), 0.84 (1-x0.8), 0.9 (1-x0.5) |
| `paneldx.keys.validate_key(n_shuffles)` | unjustified | key | call | 3 | count | 1 (-2), 2 (-1), 4 (+1), 5 (+2) |
| `TrapPolicy.counter_decrease_rate` | unjustified | counters | policy | 0.05 | share | 0.025 (x0.5), 0.04 (x0.8), 0.0625 (x1.25), 0.1 (x2) |
| `TrapPolicy.minimum_steps` | unjustified | counters | policy | 20 | count | 10 (x0.5), 16 (x0.8), 25 (x1.25), 40 (x2) |
| `KeyValidationPolicy.alpha` | convention | key | policy | 0.05 | share | 0.025 (x0.5), 0.04 (x0.8), 0.0625 (x1.25), 0.1 (x2) |
| `paneldx.evidence.PERMUTATIONS` | convention | key | constant | 199 | count | 100 (x0.5), 159 (x0.8), 249 (x1.25), 398 (x2) |
| `KeyValidationPolicy.merge_entities` | experiment | key | policy | 2 | count | 1 (-1), 3 (+1), 4 (+2) |
| `KeyValidationPolicy.merge_periods` | experiment | key | policy | 3 | count | 1 (-2), 2 (-1), 4 (+1), 5 (+2) |
| `KeyValidationPolicy.linkage_alternatives` | experiment | key | policy | 20 | count | 10 (x0.5), 16 (x0.8), 25 (x1.25), 40 (x2) |
| `KeyValidationPolicy.stranger_persistence_margin` | experiment | key | policy | 0.5 | share | 0.25 (x0.5), 0.4 (x0.8), 0.625 (x1.25), 0.75 (x2) |
| `KeyValidationPolicy.minimum_entities` | experiment | key | policy | 20 | count | 10 (x0.5), 16 (x0.8), 25 (x1.25), 40 (x2) |
| `paneldx.evidence.TRIM_SHARE` | experiment | key | constant | 0.1 | share | 0.05 (x0.5), 0.08 (x0.8), 0.125 (x1.25), 0.2 (x2) |
| `paneldx.sampling.MINIMUM_WINDOW` | experiment | key | constant | 20 | count | 10 (x0.5), 16 (x0.8), 25 (x1.25), 40 (x2) |

117 grid points in all; with the two baseline configurations, 119
configurations.

## The grid, by type

The factors are 0.5, 0.8, 1.25 and 2; the steps are -2, -1, +1 and +2.

- **share** (a rate, fraction, significance level or correlation in (0, 1)):
  at or below one half the value itself is multiplied by each factor; above
  one half its distance from 1 is (label `1-x2`: twice as far from 1), so a
  value near 1 is moved by the same relative amount without passing it. A step
  that lands on or past 0 or 1 is replaced by the midpoint of the default and
  that bound (`MAX_DISTINCT_FRACTION` 0.5 x2 becomes 0.75).
- **count** (an integer): up to 10, the default -2, -1, +1, +2; above 10, the
  default times each factor, rounded. Values below the smallest valid one are
  dropped, not replaced: 1 for column, step and entity floors and for
  `merge_*`, `linkage_alternatives` and `n_shuffles`; 2 for
  `minimum_entities`, `REFERENCE_MINIMUM_ENTITIES`,
  `fingerprints.MINIMUM_PERIODS` and `MINIMUM_WINDOW` (one entity or period
  gives nothing to compare); 19 for `PERMUTATIONS` (fewer cannot reach
  p = 0.05).
- Duplicates of the default or of each other are dropped; the grid is sorted.
- **Inner** points are x0.8, x1.25 (and their `1-` forms) and -1, +1; the rest
  are **outer**.

No grid point breaks an ordering between thresholds: `warn_supported_fraction`
stays below `pass_supported_fraction` (0.15 at the default) at every point of
either grid, and `MIN_SCALE` stays below `IDENTIFIABLE_SCALE`.

## Not in scope (108 of 138)

Every registered entry is accounted for in `plan.json` (`excluded`, with its
reason). By reason:

- **engineering (33)**: budgets, resolutions and numerical guards. They set how
  much is measured, not what is true.
- **derivation (7)**: the value follows by arithmetic from a stated
  requirement; varying it would test the requirement, not a hand choice.
- **inactive (6)**: policy fields no verdict reads (registry `inactive`).
- **not reached by the development benchmark (62, of which 45 `unjustified`)**:
  their only reader is an entry point the benchmark never calls, so on this
  case set their effect is zero by construction and running them would spend
  compute to print zeros:
  - 22 read only by the single-ID break scan, off by default (14 unjustified:
    `BreakSettings.minimum_side`, `window`, `max_gap`, `score_cap`,
    `minimum_reference`, `macro_minimum_ids`, `null_quantile`,
    `studentize_prior`, `id_calibration`; `paneldx.breaks._TAIL_99_MINIMUM`,
    `_TAIL_TOP`, `_TAIL_TOP_DATES`, `_ID_CALIBRATION_TOP`,
    `empirical_null_p(level)`), plus the switch `break_scan` itself;
  - 13 read only by `paneldx.lookup` (all unjustified: the 11 `Shape` fields,
    `LOG_2`, `LOG_1_15`);
  - 10 read only by the leakage and persistence screens, which need a target
    column (7 unjustified: `TrapPolicy.deterministic_r2`,
    `reconstructible_r2`, `rows_per_feature`, `strong_persistence_r2`,
    `moderate_persistence_r2`, `minimum_pairs`, `nonlinear_minimum_entities`);
  - 7 read only by anchor designs (5 unjustified: `DEFAULT_UNIFORM_SHARE`,
    `anchor.DEFAULT_SOURCE_ERROR`, `anchor.DEFAULT_VERIFY_SHARE`,
    `active_anchor.estimate(source_error)`, `estimate(verify_share)`);
  - 4 read only by domain packs or pack matching (all unjustified);
  - `review.RANDOM_SHARE` (chooses which entities a person is shown) and
    `discover_keys(n_shuffles)` (the benchmark supplies the key), both
    unjustified; `sources.DEFAULT_DELTA` (source cards);
  - 2 shadowed: `evidence.ALPHA` and `linkage_information(alternatives)` are
    defaults that `validate_key` always overrides from the policy, which is
    varied instead.

So 21 of the 66 active `unjustified` thresholds are varied here and 45 are
not, each for a stated reason. The 45 are not thereby shown insensitive: they
need a benchmark that calls their entry point (the break-detector experiment
with `break_scan` on, the real-source lookup harness, the leakage harness), and
the merge proposes a registry note for each saying it was not varied and why.

The scope is checked rather than assumed. The traced baseline records which
thresholds each case actually read (below), including every out-of-scope
policy field and numeric module constant. A threshold excluded as "not
reached" that the baseline is seen to read is reported in `summary.md` as a
scope error in this plan, not silently re-run.

## The case set

The development benchmark (`validation/harness/cases.py`, profile
`development`) at **one seed**: roles `development` and `calibration` (13
panels: grunfeld, emplUK, produc, gasoline, cigar, crime, laborsupply, parity,
snmesp, sumhes, beijing_air_quality, online_retail_ii, electricity_load), every
corruption the harness implements at every protocol level, the deterministic
procedures once and the seeded ones at seed 0, plus each panel uncorrupted;
`n_shuffles` 3, as in the benchmark. **598 cases**, the same list and order
`cases.work_plan` gives. Ten seeds would cost ten times as much for repeats of
the same procedure at the same level; one seed is what makes 119
configurations feasible.

No held-out, locked or external panel: the roles are fixed here, the harness
refuses any other, and `cases.load_panel` refuses the held_out_3 panels by
role and by bytes. Each panel is checked against its manifest SHA-256 before
use.

Units: 598 cases x 119 configurations = 71,162, ordered case-major and dealt
round-robin to shards.

## Outputs

`--merge` writes, under the output directory:

- `results.csv`: one row per threshold x value. Cases scored; cases on which
  the baseline read the threshold (`reached_cases`); for clean and damaged
  cases separately, the count and share whose status changed and the
  direction of each change (`to_fail`, `from_fail`, `to_inconclusive`,
  `from_inconclusive`, `pass_warn`, `error`); for the key arm, the false-fail
  rate on clean cases, the detection rate and unsafe-acceptance rate on damaged
  cases, each beside its baseline value; status changes in the anchored run;
  reason-only changes; errors.
- `summary.md`: one row per threshold, sorted by class then by the largest
  share of cases changed at any grid value, and a table of everything not
  varied with its reason and how many baselines read it.
- `thresholds.json` (per-threshold class and summary), `excluded.json`,
  `registry_notes.json` (proposed notes), `units.csv.gz` (every unit's
  status, reason and timing), and `run.json` (environment of every shard,
  SHA-256 of every `paneldx/*.py` and harness file, the plan SHA-256, the task
  digest, wall and CPU seconds, integrity checks).

Definitions, fixed now:

- **clean**: the case's expectation under the default policy is `key_correct`
  (the documented key uncorrupted, corruptions that leave the key correct, and
  regroupings the benchmark already scores as correct). **damaged**:
  `broken_key` or `structural`. `no_effect` cases are not scored. Categories
  are fixed at the default policy: when `duplicate_cell_rate` itself moves,
  a `duplicate_entity_periods` case keeps the category the default gave it.
- **changed**: the status (pass / warn / inconclusive / fail) differs from the
  baseline's in the unanchored or the anchored run (key arm), or the counter
  status or the set of counter columns differs (counters arm). A changed
  reason with an unchanged status is counted separately and is not a change.
  An exception in a perturbed run is recorded as status `error` and counts as
  a change.
- **false-fail rate**: share of clean cases with status `fail`.
- **detection rate**: share of damaged cases the benchmark scores as caught:
  `fail` for a contradiction; `fail` or a `warn` whose reason is evidence
  against the key for a broken key (`metrics.is_flagged`).
- **unsafe-acceptance rate**: share of broken-key cases with `pass`, or a
  `warn` on anything but evidence against the key (`metrics.is_unsafe`).

## Reach

The baseline runs twice. The traced run records which thresholds the case
read: policy fields exactly, through a subclass of the policy that notes each
field read; module constants through a line tracer on every statement that
names them, and through entry to a function whose default they are. The
second two are upper bounds (a statement may short-circuit; a caller may pass
the argument). The plain run is the default policy untraced; it must agree
with the traced run on every case, or the merge reports it.

## Classes, defined before the run

For each threshold, over its whole grid:

- `not_reached`: no baseline case read it. Nothing about its sensitivity
  follows; the note says untested here.
- `insensitive`: read on at least one case, and no case changed at any grid
  value.
- `sensitive`: some case changed at some grid value. Reported with the largest
  share changed, clean and damaged separately, the directions, and the
  false-fail and detection rates across the grid; qualified `inner` when a
  change occurs at an inner grid point (the default sits close to a decision
  boundary on these data) and `outer only` otherwise.
- `inconsistent`: not read by any baseline yet some case changed. That is a
  defect in the harness, and is investigated before anything is reported.

## What the result does to the registry

The basis of every entry stays as it is. `unjustified` stays `unjustified`:
this study varies values but selects none, and no rule for selecting a value
was written before it. The merge writes `registry_notes.json`, one proposed
sentence per threshold run (its class, and for a sensitive one where and how
much), and one per unjustified threshold not run (that it was not varied, and
why). They are appended to the registry notes by hand, citing this directory
as evidence, after the merged results are read. No default is changed on the
strength of this study.

## Cost and shards

Projection before the smoke run, from the recorded per-case runtimes of
`validation/results/development/v0.6.0-final` at seed 0: 0.40 core-hours per
pass unanchored, and about 0.30 more for the anchored run on the 289 cases
that have one, so about 0.70 core-hours per configuration on the development
machine. 109 key-arm configurations, the plain baseline and the traced baseline
(about 2.3 times a plain pass) come to about 79 core-hours; the 8 counters-arm
configurations are negligible. A Kaggle CPU core is taken as 2 to 3 times
slower: 160 to 240 vCPU-hours.

Measured in the smoke run (added after it; the scope, grid, cases, outputs and
classes above are unchanged). 39 cases spread over all 13 panels, 8
configurations, 312 units, process CPU time per unit on a shared 8-core
development machine: 5.3 s per plain key-arm unit (both runs), 10.3 s per
traced baseline unit (1.95 times plain), 0.5 s per counters-arm unit. Against
the recorded unanchored runtimes of the same 39 cases that is 1.91 times, so
a full plain pass of the 598 cases costs about 0.77 core-hours and the study
about **86 core-hours** here, or **170 to 260 vCPU-hours** on Kaggle at 2 to 3
times slower. A second smoke run on the final code, on a less loaded machine,
gave the same verdicts on every unit and 4.3 s per plain unit (0.62
core-hours a pass, 70 core-hours for the study); the shard count below uses
the first, higher figure. Both are recorded under `smoke/`: `smoke/final` was
run on the committed harness; `smoke/first` ran while the harness was being
finished, so its code digest differs. The smoke runs vary
`KeyValidationPolicy.minimum_entities`, `paneldx.evidence.MIN_SCALE` and
`TrapPolicy.minimum_steps` at their outer grid points on 39 cases; they prove
the pipeline and price it, and are not part of the study's result.

**15 shards** of 4,744 or 4,745 units, 4 workers each: 11 to 17 vCPU-hours a
shard, about 3 to 4.5 hours with four busy vCPUs and under 7 hours if the four
vCPUs give only two and a half cores' worth. That leaves the 12-hour limit
room for a slower machine. Run as three waves of five kernels. The number of
shards is a launch setting and does not change the plan's hash; the merge
accepts any shard count as long as every shard used the same one.

## Amendment 1 (2026-12-01, before the full run)

The rank lock (`paneldx/rank_lock.py`) was merged into the key check after this
plan was first written and smoke-tested. Its two constants,
`RANK_LOCK_SHARE` (basis derivation) and `RANK_LOCK_MINIMUM_ENTITIES` (basis
experiment), are excluded as "own evaluation": they were set under their own
plan in `validation/results/experiments/rank_lock/`. Scope, grid, case set,
outputs and classes are otherwise unchanged (30 thresholds, 119
configurations). The rank lock itself runs in every case, as it does by
default, so the full run measures the code as it will ship. `plan.json` was
regenerated with `--write-plan`; only its exclusion list changed.

## Amendment 2 (2026-12-01, while the full run is on Kaggle)

The key-discovery fix (`validation/results/experiments/discovery/v2/`) added
`paneldx.keys.MINIMUM_KEY_COVERAGE` (basis derivation) to the registry. It is
read only by `discover_keys`, which this benchmark never calls, and derivations
are excluded by the plan's rules, so it joins the exclusion list. Thresholds in
scope, grid, case set and units are unchanged; `plan.json` was regenerated and
differs from amendment 1 only in `registry_sha256`, `excluded` and
`traced_excluded`. The Kaggle shards were built from amendment 1 at commit
747add6 and are merged from a checkout of that commit.

## Amendment 3 (2026-12-01, notes only)

The counter-detection evaluation (`validation/results/experiments/counters/`)
rewrote the `note` and `evidence` of `TrapPolicy.counter_decrease_rate` and
`TrapPolicy.minimum_steps` in the registry. Their values and bases are
unchanged, so scope, grid, case set and units are unchanged; `plan.json` was
regenerated and differs from amendment 2 only in `registry_sha256`.

## Amendment 4 (2026-12-01, while the full run is on Kaggle)

E1's results added notes to the 11 `Shape` fields and `LOG_2` / `LOG_1_15` in
`validation/thresholds.json` (basis unchanged, `unjustified`). They are read
only by the lookup rule, which this benchmark never calls. `plan.json` was
regenerated; only `registry_sha256` changed. Scope, grid, cases and units are
unchanged.

## Amendment 5 (2026-12-01, registry notes only)

The domain-packs development run (`validation/results/experiments/domain_packs/`)
rewrote the notes and evidence of four registry entries it measured
(`Pack.min_signature`, `paneldx.packs.matching.TYPE_SHARE`, `MAX_CATEGORIES`,
`YEAR_RANGE`); no value or basis changed, and all four were already excluded
here. `plan.json` was regenerated and differs from the previous amendment only in
`registry_sha256`.

## Amendment 6 (2026-12-01, while the full run is on Kaggle)

The shape rule was removed from paneldx after E1 (its code moved to
`validation/harness/e1_shape.py`). Its 11 `Shape` fields and `LOG_2` /
`LOG_1_15` left the registry; all were already excluded here as not reached.
`plan.json` was regenerated: `registry_sha256`, `excluded` and
`traced_excluded` change; scope, grid, cases and units are unchanged.

## Amendment 7 (2026-12-01, while the full run is on Kaggle)

Two changes landed after the shards were built at 747add6:

- The row-index fix (`validation/results/experiments/row_index/`) changed
  `validate_key`: numeric row identifiers are set aside before measuring. Its
  evaluation found no row identifier on any benchmark (harness) frame, so the
  cases this study runs should read the same. **To be verified at merge, not
  assumed:** the baseline configuration is re-run on all 598 cases at the
  release head and compared with the Kaggle baseline; any difference is
  reported with the merged results.
- Counter detection became opt-in in `audit`. This study calls
  `detect_counters` directly for its two counter thresholds, so it is
  unaffected.

`plan.json` was regenerated: the two new thresholds (`ROW_INDEX_FILL`,
`ROW_INDEX_LATTICE_TOLERANCE`) join the exclusion list as not reached / an
engineering tolerance, and `registry_sha256` changes. Scope, grid, cases and
units are unchanged.

## Amendment 8 (2026-12-01, at merge: the baseline re-check of amendment 7)

The 15 shards were merged at a checkout of 747add6, as amendment 2 requires
(`full/`, 71,162 units; every unit index once; plan, task and code digests
identical across shards; 0 baseline errors; the plain and traced baselines
agree on all 598 cases). The raw shards are kept in `full/shards/`.

The re-check of amendment 7 ran both baseline configurations on all 598 cases
at the release head (`validation/harness/sensitivity_recheck.py`, record in
`full/baseline_recheck.json`, same bundle bytes as the Kaggle run) and
compared every field of every unit except timing:

- **status, reason, anchored status and reason, counter status and counter
  columns: identical on all 1,196 units.** The row-index fix changes no
  verdict on this benchmark, as its own evaluation predicted.
- **reach: differs on all 598 traced units, by one name.** At the head every
  case reads `paneldx.keys.ROW_INDEX_FILL`, which 747add6 did not have.

That second line contradicts amendment 7, which excluded `ROW_INDEX_FILL` as
"not reached by the development benchmark". By this plan's own rule (`summary.md`,
"Not varied": a nonzero read count beside a not-reached reason is a scope
error), the exclusion reason was wrong. What is true is narrower: the value is
read on every case to decide whether a numeric column is a row identifier, and
no benchmark column comes near the line at the default (the row-index
evaluation found none), so the baseline verdicts cannot tell whether moving it
would matter. It is `unjustified` and was not varied. The merged result is
unaffected (747add6 had no such threshold), and this study says nothing about
`ROW_INDEX_FILL`. Varying it on its grid (0.25, 0.4, 0.625, 0.75) is listed as
follow-up; if done, it is a separate, labelled run at the release head.

## Amendment 9 (2026-12-08, registry hash only, after the merge)

The registry changed once after the merge (ebdc051, 2026-12-01 15:31): 3aeb405
(23:43 the same day) moved `TrapPolicy.nonlinear_deterministic_r2` from 0.945
to 0.95, re-derived by its unchanged rule on the corrected non-linear screen,
with a new evidence path. That threshold is excluded from this study ("not
reached by the development benchmark": it is read only by the leakage screens,
which need a target column the benchmark does not have), so no case, grid or
result of this study changes. `registry_sha256` is updated from
`dff7bf072fa973c2…` (the registry the run used) to `4a0cc1150b5fe390…` (the registry at the
0.7.0 freeze), as amendment 6 did for the shape rule's entries. The merged
results describe the registry as run.

## Amendment 10 (2026-12-12, registry hash only, paneldx 0.7.1)

The 0.7.1 fixes add one entry to the registry's `not_thresholds`:
`paneldx.periods.DATE_SHARE`, the share of a text time column's values that
must read as dates before its alphabetical and time order are compared. It
decides whether the column is refused with an error, never a verdict, and the
benchmark's time columns are numeric or typed, so no case, grid, scope entry or
result of this study changes (`build_plan` differs from the committed plan in
`registry_sha256` alone). `registry_sha256` is updated from `4a0cc1150b5fe390…`
(the registry at the 0.7.0 freeze) to `5e76abcc082a7af5…`. The 0.7.1 change
that makes the label-order fingerprint a warning is not a threshold; it can
move baseline verdicts of this study's positional-rekey cases from `fail` to
`warn`, as docs/limitations.md already says of the rank-lock change for the
same cases. This study's results describe 747add6 and are not re-run.
