# E1: results of the one run

Plan: `../plan.json` (binding) and `../plan.md`, committed before any E1
computation. Run once on Kaggle (four CPU shards, 2026-11-29, about 15:43 to
16:21 UTC), merged locally. Everything below the provenance section reads
`gates.json` and `results.json.gz` in this directory; the generated tables are
in `results.md`. Gates are quoted from `plan.json` word for word. Nothing here
changes a gate, a threshold or a prediction after the fact. Where the data
suggest a reading the plan did not foresee, it is marked as a remark and does
not change a verdict.

## Provenance

Checked before these files were copied into the repository
(`provenance.json` has every hash):

- **Code.** Every shard records `code_sha256` 17e3488c…2527, the value
  `plan.json` records under `runner` for the corrected runner b7e32ce.
  Recomputed here from a clean export of b7e32ce: 17e3488c…2527 (equal). The
  first, faulty runner bf75466 recomputes to 1a7acb1c…, the value recorded as
  `bad_code_sha256` under `deviations`; no output of it exists.
- **Plan of units.** Every shard records `plan_sha256` d3ee1bbb…d55d, the value
  in `plan.json`. 552 units, 138 per shard, indices 0-551 each exactly once, in
  shard (index mod 4) + 1. One phase-1 digest (931edf8f…) across all four
  shards.
- **Data.** The 107 bundle files each shard records have the SHA-256s that
  `validation.harness.e1_bundle.registered_files()` reads from the committed
  manifest, the 3.32.2 results and the held_out_2 plan (107 of 107 equal).
- **Order.** The plan commit that recorded the corrected runner, a1e520f, is
  dated 2026-11-29 23:40:04 +08:00 (15:40:04 UTC). Each shard writes its
  `started` field when it writes the file, so started minus elapsed time is the
  start: 15:43:04 to 15:44:52 UTC, after that commit. On release/0.7.0 the
  plan commits were rebased (a1e520f -> b868b64, b7e32ce -> a3dd47f). The plan
  files and the runner files are byte-identical, but a3dd47f's whole-tree
  `code_sha256` is 326c433a… because its base differs. The registered value
  identifies b7e32ce, which stays on `feat/lookup-sources`.
- **Merge.** Re-running `--merge` on the four shards with the runner of
  d59c53a (the runner file is unchanged since b7e32ce) reproduces
  `results.json`, `results.md`, `gates.json` and the six F2 cards byte for
  byte.
- **Small inconsistencies, none in the outputs.** `plan.md` still names the
  first runner (bf75466, 1a7acb1c…) in "Before the run"; `plan.json`, which
  binds, names the corrected one. The shards' `environment` reports
  `paneldx_version` 0.5.2, the version string at b7e32ce, not bumped on that
  branch.

**Files.** `results.json` (2.5 MB) is above the 2 MB pre-commit limit for
`validation/results/`, so it is committed as `results.json.gz` (`gzip -n -9`;
uncompressed SHA-256 4d385da3…7e3d). The shards are committed as written by
Kaggle (`shards/`, about 156 KB each). The six F2 cards are in
`validation/results/source_cards/e1/`, byte-identical to the runner's
`cards/`, beside and apart from the eight committed R3 cards (plan: "separate
files; the R3 cards are not overwritten"). The Kaggle job logs are not
committed: they name the Kaggle dataset path and hold only the command line,
three progress lines and notebook-conversion warnings.

## Integrity checks before any result

The runner stops before writing a shard if any of the plan's four checks fails
(rule hashes, R3 answers against the 0.6.0 fixture, R3 cards against the
committed cards, the first designs re-scored by `estimate` and
`Anchor.score()`). All four shards were written, so all four checks passed in
each.

## Cards (99% Clopper-Pearson, from `results.md`)

| panel | rule | false alarms | bound | misses | worst-cell miss bound |
|---|---|---|---|---|---|
| produc | R3 | 0/48 | 0.091 | 2/1191 | 0.206 |
| produc | F2 | 0/48 | 0.091 | 5/1191 | 0.289 |
| cigar | R3 | 3/46 | 0.202 | 0/1125 | 0.206 |
| cigar | F2 | 0/46 | 0.095 | 3/1125 | 0.206 |
| sumhes | R3 | 0/125 | 0.036 | 34/3028 | 0.395 |
| sumhes | F2 | 0/125 | 0.036 | 98/3028 | **0.876** |
| wdi_population | R3 | 17/217 | 0.131 | 12/5305 | 0.103 |
| wdi_population | F2 | 8/217 | 0.078 | 129/5305 | **0.678** |
| imf_weo | R3 | 42/197 | 0.289 | 10/4779 | 0.045 |
| imf_weo | F2 | 20/197 | 0.162 | 13/4779 | 0.045 |
| bea_state_income | R3 | 0/51 | 0.086 | 0/1231 | 0.206 |
| bea_state_income | F2 | 0/51 | 0.086 | 0/1231 | 0.206 |

The R3 cards equal the eight committed cards (an integrity check). Two F2
cards have a miss bound of 0.5 or more (sumhes 0.876, wdi_population 0.678,
both from the rekey cell). Under the plan's implementation note ("An arm of e
whose card bound is 0.5 or more is not run and is recorded as skipped (none
expected for the six primary rules)") the F2-card arm of the grid was not run
on those two panels. The plan expected none to be skipped.

## E1-a validity: PASS (on the 10 of 12 card arms that were run)

> at e = the card's false-alarm bound (R3_card and F2_card arms), robust clean
> false fail <= 0.05 in every arm, budget and path on every panel. A cell
> violates only if its Wilson 95% lower bound exceeds 0.05.

Measured: 10 panel x card-arm groups x 24 cells (4 arms x 3 budgets x 2
paths), 240 cells, no violation. Largest realised false fail 0.0075
(wdi_population, R3 card), largest Wilson lower bound 0.0046. The F2-card arm
was not run on sumhes and wdi_population (above), so the gate is not evaluated
there. Prediction "pass everywhere": met where evaluated.

## E1-b transfer: FAIL

> per panel, rule and scheme: the share of halvings in which B exceeds A's 95%
> bound is at most 0.05 + 2 x sqrt(0.05 x 0.95 / 200) = 0.0808

Share of 200 halvings in which B exceeded A's 95% bound (limit 0.0808; bold
fails):

| panel / rule | id, Clopper-Pearson | id, cluster bootstrap | cluster, Clopper-Pearson | cluster, cluster bootstrap |
|---|---|---|---|---|
| cigar / R3 | **0.135** | **0.135** | 0.045 | **0.210** |
| wdi_population / R3 | 0.065 | **0.200** | 0.055 | **0.260** |
| wdi_population / F2 | 0.015 | **0.165** | **0.150** | **0.390** |
| imf_weo / R3 | **0.120** | **0.090** | **0.205** | **0.255** |
| imf_weo / F2 | **0.110** | **0.130** | **0.100** | **0.415** |
| produc, sumhes, bea_state_income (R3, F2); cigar / F2 | 0 | 0 | 0 | 0 |

The zero rows are panels with no clean-key false alarm under that rule. B's
rate is 0 in every halving, so the exceedance is 0 by construction (plan,
Q1 note). Transfer was therefore tested on five panel x rule pairs, and
Clopper-Pearson passed in both schemes on one of them (wdi_population, R3).
The cluster bootstrap failed on all five. It exceeded more often than
Clopper-Pearson in 8 of the 10 tested panel x rule x scheme cells, as often in
one and less often in one.

Reported at 99% against 0.0241: Clopper-Pearson exceeds it on
wdi_population R3 id (0.025), wdi_population F2 cluster (0.150), imf_weo R3
both schemes (0.040, 0.140) and imf_weo F2 cluster (0.045). The cluster
bootstrap exceeds it in every tested cell but imf_weo R3 id (0.015).

Prediction: "id_halving: pass on every panel and rule for both methods" - not
met (cigar R3, imf_weo R3 and F2, and the bootstrap on wdi_population).
"cluster_halving: Clopper-Pearson fails on wdi_population under R3" - not met
(0.055, a pass); it failed on wdi_population under F2 instead. "uncertain on
imf_weo" - it failed. "the cluster bootstrap passes where it has at least 5
clusters with IDs on each side" - not met.

### What the plan says follows, and what was applied

Decision rule (`plan.json`, E1_b_transfer): "Clopper-Pearson stays the default
if it passes on every panel in both schemes. If it fails somewhere and the
cluster bootstrap passes there in both schemes, the cluster bootstrap becomes
the default for cards with a declared clustering. If both fail on a panel,
cards are claimed only as exact counts on the population measured (delta = 0,
no transfer), and the documentation tells users to calibrate on a random
sample of their own IDs."

- Clopper-Pearson did **not** pass on every panel, so its first condition is
  not met.
- The cluster bootstrap passed in both schemes **nowhere** that
  Clopper-Pearson failed, so it does **not** become the default. It is not the
  default in the code, and nothing changes. The grid at the bootstrap's
  bounds (`cluster_bootstrap_grid`) is therefore not run.
- Both failed on cigar (R3), wdi_population (F2) and imf_weo (R3 and F2): the
  runner's pre-written decision (`gates.json` `drop_rule.card_bound_method`)
  marks these four cards **exact-population only**. Their counts (3/46,
  8/217, 42/197, 20/197) describe the IDs measured. They are not a bound for
  other IDs of the same panel, let alone for another panel. The runner applies
  the rule per panel and rule. Read per panel ("both fail on a panel"),
  wdi_population's R3 card would also be exact-population only, because
  Clopper-Pearson failed there under F2. This summary reports both readings and
  does not choose between them.
- Applied (documentation, as the rule prescribes): `docs/how-it-works.md`
  ("Measure your source first") and `docs/limitations.md` now tell users to
  calibrate on a random sample of their own IDs, and say that a card's bound
  did not carry over to unmeasured IDs where the source's disputes recur.
  `CHANGELOG.md` records the result.
- F1 is not droppable (plan): source cards stay. Clopper-Pearson remains the
  method `paneldx.sources` uses. It is not a validated transfer bound, because
  no alternative passed where it failed.

**Remark (does not change the verdict).** Every exceedance comes from panels
with few, recurring disputes. With 3 false alarms in 46 (cigar R3), a halving
that puts all three in B gives A 0 of 23 (95% bound 0.122) and B 3 of 23
(0.130). Splits like that occur in about one halving in eight
(10626/91080 = 0.117), so the gate fails on arithmetic alone. On wdi_population
and imf_weo the disputes cluster by region. On wdi_population the whole-panel
cluster bootstrap at 99% (R3 0.107, F2 0.072) is *below* the Clopper-Pearson
bound (0.131, 0.078): with seven regions the percentile bootstrap understates.

## E1-c cost: reported, not gated

> 3.33.0's G3a (shuffle and rekey robust fail at budget 10, arm none, both
> paths) and G3b (partial_first_20 and late_window_20 robust fail at budget 30,
> shipped path, arms none and paneldx) at the R3 card's bound and at the F2
> card's bound, next to the stated-e values

G3a is the smallest of the four values (>= 0.95 expected). G3b gives
partial_first_20 and late_window_20, arm none / arm paneldx.

| panel | e arm (false alarm / miss) | G3a min | G3b partial_first_20 | G3b late_window_20 |
|---|---|---|---|---|
| produc | stated (0.05 / 0.05) | 0.993 | 0.882 / 1.000 | 0.869 / 0.957 |
| produc | R3 card (0.091 / 0.206) | 0.973 | 0.422 / 0.855 | 0.447 / 0.559 |
| produc | F2 card (0.091 / 0.289) | 0.959 | 0.422 / 0.855 | 0.447 / 0.559 |
| cigar | stated (0.05 / 0.05) | 0.999 | 0.964 / 1.000 | 0.971 / 0.981 |
| cigar | R3 card (0.202 / 0.206) | **0.942** | 0.028 / 0.013 | 0.040 / 0.016 |
| cigar | F2 card (0.095 / 0.206) | 0.989 | 0.346 / 0.132 | 0.335 / 0.140 |
| sumhes | stated (0.05 / 0.05) | 0.969 | 0.759 / 0.990 | 0.753 / 0.994 |
| sumhes | R3 card (0.036 / 0.395) | 0.969 | 0.892 / 1.000 | 0.889 / 1.000 |
| sumhes | F2 card | not run (miss bound 0.876) | | |
| wdi_population | stated (3.33.0, committed) | 0.993 | 0.908 / 0.632 | 0.895 / 0.590 |
| wdi_population | R3 card (0.131 / 0.103) | 0.981 | 0.555 / 0.553 | 0.508 / 0.511 |
| wdi_population | F2 card | not run (miss bound 0.678) | | |
| imf_weo | stated (3.33.0, committed) | 0.989 | 0.939 / 0.646 | 0.931 / 0.634 |
| imf_weo | R3 card (0.289 / 0.045) | **0.865** | 0.122 / 0.123 | 0.122 / 0.122 |
| imf_weo | F2 card (0.162 / 0.045) | 0.971 | 0.295 / 0.294 | 0.324 / 0.322 |
| bea_state_income | stated (3.33.0, committed) | 0.999 | 0.818 / 0.979 | 0.819 / 0.897 |
| bea_state_income | R3 card (0.086 / 0.206) | 0.994 | 0.602 / 0.787 | 0.611 / 0.788 |
| bea_state_income | F2 card (0.086 / 0.206) | 0.994 | 0.602 / 0.787 | 0.611 / 0.788 |

Predictions: "G3a stays >= 0.95 on every panel under both rules" - not met
(cigar R3 card 0.942, imf_weo R3 card 0.865). "G3b under R3 falls below 0.5
on imf_weo and on cigar" - met (0.12; 0.01-0.04), and also on produc for arm
none (0.42, 0.45). "under F2 it is higher than under R3 on wdi_population and
imf_weo" - met on imf_weo (0.29-0.32 against 0.12); not testable on
wdi_population (F2 arm not run).

In plain words: honest e costs most of the power against 20% partial and
late-window damage wherever the measured false-alarm bound is large: cigar,
imf_weo, and produc, which had 0 false alarms but only 48 IDs. Gross damage is
still caught at least 86% of the time with 10 lookups and no AI (arm none).

## E1-d shape false alarms: PASS

> F2's clean-key false alarms on wdi_population + imf_weo, pooled, are at most
> 29 (R3: 17 + 42 = 59; a reduction of at least half)

Measured: wdi_population 8, imf_weo 20, pooled **28** <= 29. F2 cleared 11 of
wdi's 17 R3 disputes and 30 of imf's 42, and added 2 and 8 new ones (E1-f).
Prediction "pass, uncertain": met, by one. As predicted, Sudan and the two
IMF coverage disputes (ERI, SYR; `missing_period`) stay disputed on imf_weo.
Ethiopia, also predicted to stay disputed, is cleared by F2.

## E1-e shape misses: FAIL

> on every panel and every corrupted cell, F2's miss rate (share of truly
> damaged IDs answered 'one entity', mean over seeds as 3.32.1's
> oracle_miss_rate) exceeds R3's by at most 0.02

Failing cells (all others pass; the largest other rise is +0.012 on sumhes
late_window_20):

| panel | cell | R3 | F2 | rise |
|---|---|---|---|---|
| produc | rekey | 0.049 (2/41) | 0.122 (5/41) | +0.073 |
| cigar | rekey | 0.000 (0/45) | 0.067 (3/45) | +0.067 |
| sumhes | rekey | 0.288 (34/118) | 0.797 (94/118) | +0.508 |
| wdi_population | rekey | 0.056 (12/215) | 0.600 (129/215) | +0.544 |

imf_weo (rekey 0/159 under both) and bea_state_income (0/51) pass. Prediction:
"pass on shuffle, rekey, merge and split cells ... AT RISK on late_window_10/20
of the three US-state panels and on sumhes rekey". Late-window cells pass on
the state panels. Rekey fails on four panels, not only sumhes. A rekey that
lands an ID on another country (or state) with a level within a factor of 2
and growth that co-moves is "one entity" to F2, because a stable level
difference is exactly what F2 was built to accept.

## E1-f new disputes: reported

> every ID F2 disputes on a clean key that R3 does not, listed with its clause

- wdi_population: MNE, POL (`growth_mismatch`).
- imf_weo: BRB, GRD, MNE, SMR, SVK (`growth_mismatch`); CIV, LBY, NRU
  (`ratio_erratic`).
- produc, cigar, sumhes, bea_state_income: none.

Prediction "a few, from growth_mismatch on cyclical series (produc emp, cigar
sales)" - a few (10), mostly `growth_mismatch`, but all on the population
series of wdi_population and imf_weo, none on produc or cigar.

## Drop rule and its consequences

> If E1_d fails, or E1_e fails on any panel, shape-1 is not shipped as a
> recommended rule and R3 stays the default; the report says whether the
> opt-in code stays. F1 is not droppable (it is the honesty fix): if E1_b fails
> under both methods, the exact-population fallback above applies.

- **E1-e failed on four panels: shape-1 is not shipped as a recommended rule,
  and R3 stays the default.** R3 already is the default (`LookupRule.shape`
  defaults to None), so no code changes. The documentation and the CHANGELOG
  say the shape rule is not recommended.
- **Whether the opt-in code stays.** This report keeps it, off by default and
  marked not recommended. The plan does not prescribe removing it, it costs
  nothing unless asked for, and its E1 numbers are now its record. Removing it
  is the maintainer's call (recommendation 3 below).
- **F1 stays.** Exact-population fallback for cigar R3, wdi_population F2 and
  imf_weo R3 and F2 (E1-b above).

`validation/feature_status.json`: `source_cards`, `source_error_split` and
`shape_rule` move from experimental to development, with this run as evidence.
E1 evaluated them on development and calibration panels and on the spent
held_out_2 panels, not on an unopened split. `shape_rule` stays off by default,
so no strict xfail is needed. Its default-on criterion failed, and the notes
say so. `validation/thresholds.json`: the eleven `Shape` fields and `LOG_2`,
`LOG_1_15` keep basis `unjustified`, because E1 selected no value. Their notes
are **not** updated in this commit. The sensitivity study's preregistered plan
(`validation/results/experiments/sensitivity/plan.json`) pins the SHA-256 of the
whole of `thresholds.json`, so any edit, even to a note, makes its committed
plan differ from the registry (`tests/unit/test_sensitivity_harness.py`). The
note text is ready as recommendation 7.

## Recommendations (not prescribed by the plan, not applied)

1. **Card notes.** The committed R3 cards for cigar and imf_weo still read as
   bounds. A note on each saying "exact count on these IDs; E1-b: does not
   transfer" would need `validation/harness/source_cards.py` to emit it (the
   cards are rebuilt and compared byte for byte by
   `tests/unit/test_sources.py`).
2. **`--source-card` and transfer.** `paneldx anchor --source-card` takes a
   card's bound as e for the user's own panel. E1-b says that bound did not
   carry over even to the other half of the *same* panel when disputes recur
   for particular IDs. Consider a warning when the card was measured on a
   different population than the panel being anchored, or when its false
   alarms are few and the card's n is small.
3. **The shape rule.** Its failure mode is specific: rekeys onto a similar
   entity (population series within a factor of 2 that co-move). A shape-2
   would need a tighter `level`, or R3's tolerance on the level with shape
   used only to forgive steps and blips. It would need its own preregistration
   and a split it has not seen. The development and calibration panels and
   held_out_2 are now spent for it. Alternatively, remove the opt-in code
   before 0.7.0.
4. **The cluster bootstrap.** With 7-9 clusters the percentile bootstrap fell
   below Clopper-Pearson and failed transfer more often. If a clustered bound
   is wanted, a cluster-level exact bound (count clusters with any dispute) is
   a candidate for a later plan.
5. **`started` in the shard record** is written at the end of the shard. Rename
   it or record both times in later runners.
6. **`plan.md`** still names the first runner. A one-line erratum pointing to
   `plan.json`'s deviation would remove the ambiguity. It cannot be edited
   silently, because it is a preregistration file.
7. **Threshold notes.** Once the sensitivity study is run or amended, change
   the notes of the eleven `Shape` fields, `LOG_2` and `LOG_1_15` from "E1 has
   not been run" to E1's result. Basis stays `unjustified`, and the evidence
   becomes `validation/results/experiments/e1/run/summary.md#e1-e-shape-misses-fail`.
   Suggested wording: "Fixed a priori on synthetic series and hashed in the E1
   plan; E1 (run once, 2026-11-29) evaluated the whole shape rule at these
   defaults and selected no value. E1-d met (wdi_population + imf_weo clean-key
   disputes 59 -> 28, limit 29); E1-e failed (rekey misses rose by 0.07-0.54
   on produc, cigar, sumhes and wdi_population, limit 0.02), so shape-1 is not
   recommended and R3 stays the default."
