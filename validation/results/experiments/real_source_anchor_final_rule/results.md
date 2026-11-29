# Stage 2 with real answers, re-scored under the corrected fail rule (3.32.2)

Re-run of the 3.32.1 real-source anchor test (`../real_source_anchor/`, plan
`plan.json` committed at 56ebaa7) after commit 730cb7a changed the anchor's fail
test. Same panels, sources, lookup rule, corruption cells and seeds, arms,
budgets, 200 designs per corrupted panel, stated source error 0.05. Every design
is scored under **both** rules of `paneldx.active_anchor.estimate`:

- **robust** — the new default (`independent_errors=False`): fail p-value =
  min(1, 2 min(P_unif, P_all)), P_unif the Hoeffding (1956) binomial bound
  Bin(N, q e) on the uniform part's "no" count, P_all the bound Bin(N, e) on all
  "no" answers. Valid for a source that is wrong on fixed IDs, including IDs
  the AI singles out.
- **independent** — `independent_errors=True`: Binomial(asked, e) on the "no"
  answers among the asked IDs, the test 3.32.1 used.

Harness: `validation/harness/real_source_anchor.py`; numbers: `results.json`
(172 s); aligned stress test: `aligned_stress.json`. An exploratory grid at a
stated source error of 0.01 (produc and sumhes only) is in `results.json` under
`exploratory` and is labelled as such everywhere below.

## In plain language

- **The fix works.** A correct key no longer fails because the AI pointed at the
  few IDs the official source happens to dispute. In the stress test that broke
  the old rule (an AI whose suspicion is exactly the source's disputes), false
  fail falls from 64% to 0% (produc, budget 10) and from 100% / 93% / 44% to
  0.1% / 1.0% / 0% (cigar, budgets 10 / 20 / 30) — and cigar's source is worse
  than stated (6.5% against 5%).
- **No false fail anywhere under the new rule.** Clean-key false fail is at most
  1.3% (cigar, budget 10) in every panel, arm and budget, and 0 of 2,000 on
  produc and sumhes.
- **The price is large at a stated 5% error on panels of 46-125 IDs.** The AI's
  lookups now count toward `fail` only through the all-lookups count, which must
  exceed what a source wrong on 5% of *all* IDs could produce: 7 "no" answers on
  46-48 IDs, 12 on 125. A 10% partial or late-window damage leaves 5 damaged IDs
  in a state panel, so the AI can never reach that count, and the AI arm (which
  gives half the budget away from the uniform part) is now *worse* than asking
  uniformly. At 10% partial/late damage, budget 10, the AI arm's detection falls
  from 80-100% to 1-10%; uniform lookups keep 6-24%.
- **Power comes back when the source is tightly bounded, or when damage outnumbers
  the bound.** Exploratory, with a stated 1% error on the two sources that
  disputed nothing (produc 0 of 48, sumhes 0 of 125): the AI arm detects 10%
  partial/late damage 70-100% of the time at budget 10 and 91-100% at budgets 20
  and 30, still with no false fail. At 5% it comes back only where the damaged
  IDs exceed the bound and the budget reaches them (sumhes partial_first_10,
  budget 30: 0.92; 20%-damage cells at budget 20-30: 0.94-1.00 in the AI arm).
- **Gross damage is still caught, a little less often with the AI.** Shuffle and
  rekey at budget 10: 97-100% uniformly; 65-94% in the AI arms (sumhes rekey 0.65),
  down from 98-100%.
- **Verified is untouched.** The verified bound is now paneldx's own (already
  divided by 1 - e); the rates equal 3.32.1's corrected-bound column exactly,
  confirming no double division. At e = 0.01 (exploratory) budget-30 verified
  rises from 0.43 to 0.69 (produc) and 0.61 (sumhes).

## Clean-key false fail, robust rule (must be <= 0.05)

| panel | arm | budget 10 | 20 | 30 |
|---|---|---|---|---|
| produc | all three arms | 0.000 | 0.000 | 0.000 |
| cigar | none | 0.013 [0.008, 0.018] | 0.000 | 0.000 |
| cigar | paneldx | 0.013 [0.008, 0.018] | 0.000 | 0.000 |
| cigar | adversarial | 0.000 | 0.011 [0.007, 0.017] | 0.000 |
| sumhes | all three arms | 0.000 | 0.000 | 0.000 |
| produc, e = 0.01 (exploratory) | all three arms | 0.000 | 0.000 | 0.000 |
| sumhes, e = 0.01 (exploratory) | all three arms | 0.000 | 0.000 | 0.000 |

2,000 designs per cell; Wilson 95% interval in brackets (0.000 has upper bound
0.002). Both rules side by side are in the full table below.

## Aligned stress test (exploratory, post hoc; clean key, AI score 1 exactly on the disputed IDs)

| clean key, disputed IDs | real e | rule | budget 10 | 20 | 30 |
|---|---|---|---|---|---|
| produc, secondary rule (DE, WV) | 0.042 | robust | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] |
| produc, secondary rule (DE, WV) | 0.042 | independent | **0.641** [0.620, 0.662] | 0.057 [0.048, 0.068] | 0.002 [0.001, 0.004] |
| cigar, primary rule (TN, PA, SC) | 0.065 | robust | 0.001 [0.000, 0.003] | 0.010 [0.006, 0.015] | 0.000 [0.000, 0.002] |
| cigar, primary rule (TN, PA, SC) | 0.065 | independent | **1.000** [0.998, 1.000] | **0.934** [0.923, 0.945] | **0.435** [0.414, 0.457] |

Stated e = 0.05, 2,000 designs per cell, the same seeds as 3.32.1; the
independent rows reproduce 3.32.1's `aligned_stress.json` to the last digit.
Not run at e = 0.01: under the primary rule produc and sumhes dispute no ID,
and produc's secondary rule disputes 4.2%, so a 1% statement would be false.

## Detection where few IDs are damaged, robust vs independent (registered grid, e = 0.05)

| panel | cell | arm | robust 10 | robust 20 | robust 30 | independent 10 | independent 20 | independent 30 |
|---|---|---|---|---|---|---|---|---|
| produc | partial_first_10 | none | 0.07 | 0.10 | 0.10 | 0.08 | 0.12 | 0.15 |
| produc | partial_first_10 | paneldx | 0.01 | 0.06 | 0.04 | 0.96 | 0.91 | 0.87 |
| produc | late_window_10 | none | 0.07 | 0.11 | 0.09 | 0.08 | 0.13 | 0.15 |
| produc | late_window_10 | paneldx | 0.01 | 0.07 | 0.04 | 1.00 | 1.00 | 1.00 |
| cigar | partial_first_10 | none | 0.20 | 0.43 | 0.63 | 0.23 | 0.48 | 0.72 |
| cigar | partial_first_10 | paneldx | 0.05 | 0.23 | 0.25 | 1.00 | 1.00 | 0.99 |
| cigar | late_window_10 | none | 0.24 | 0.48 | 0.69 | 0.27 | 0.52 | 0.78 |
| cigar | late_window_10 | paneldx | 0.10 | 0.32 | 0.39 | 0.80 | 0.85 | 0.92 |
| sumhes | partial_first_10 | none | 0.06 | 0.12 | 0.13 | 0.07 | 0.13 | 0.17 |
| sumhes | partial_first_10 | paneldx | 0.01 | 0.13 | **0.92** | 0.98 | 1.00 | 1.00 |
| sumhes | late_window_10 | none | 0.07 | 0.13 | 0.14 | 0.08 | 0.15 | 0.19 |
| sumhes | late_window_10 | paneldx | 0.02 | 0.09 | 0.37 | 0.99 | 1.00 | 1.00 |

The adversarial arm and merge_20 are in the full table below.

## EXPLORATORY (post hoc): stated source error 0.01, produc and sumhes only

Chosen after seeing that their sources disputed 0 of 48 and 0 of 125 correct
IDs. Cigar (measured 6.5%) is not re-run. Same cells, seeds, arms, budgets.

| panel | cell | arm | robust 10 | robust 20 | robust 30 | independent 10 | independent 20 | independent 30 |
|---|---|---|---|---|---|---|---|---|
| produc | partial_first_10 | none | 0.27 | 0.70 | 0.73 | 0.28 | 0.70 | 0.93 |
| produc | partial_first_10 | paneldx | 0.86 | 0.91 | 0.94 | 1.00 | 1.00 | 1.00 |
| produc | partial_first_10 | adversarial | 0.10 | 0.34 | 0.62 | 0.25 | 0.54 | 0.78 |
| produc | late_window_10 | none | 0.27 | 0.70 | 0.74 | 0.28 | 0.70 | 0.93 |
| produc | late_window_10 | paneldx | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| produc | late_window_10 | adversarial | 0.11 | 0.34 | 0.60 | 0.23 | 0.53 | 0.76 |
| sumhes | partial_first_10 | none | 0.25 | 0.58 | 0.57 | 0.27 | 0.58 | 0.80 |
| sumhes | partial_first_10 | paneldx | 0.70 | 1.00 | 1.00 | 0.99 | 1.00 | 1.00 |
| sumhes | partial_first_10 | adversarial | 0.08 | 0.24 | 0.43 | 0.17 | 0.42 | 0.61 |
| sumhes | late_window_10 | none | 0.25 | 0.59 | 0.56 | 0.27 | 0.59 | 0.79 |
| sumhes | late_window_10 | paneldx | 0.75 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| sumhes | late_window_10 | adversarial | 0.09 | 0.26 | 0.44 | 0.22 | 0.49 | 0.70 |

Clean false fail at e = 0.01: 0 of 2,000 in every arm and budget, both rules.
Verified (< 10%) on the clean key, budget 30, none/paneldx arms: produc 0.69,
sumhes 0.61 (0.43 at e = 0.05).

## Verdict against the plan's gates, by rule

| gate | robust (default) | independent (3.32.1 rule; reproduced exactly) |
|---|---|---|
| G1 source error <= 0.05 | unchanged: produc, sumhes pass; cigar fails (0.065) | same |
| G2 clean false fail <= 0.05 | **pass** everywhere, max 0.013 (cigar) | pass, max 0.019 (cigar) |
| G2 aligned stress (exploratory) | **pass**, max 0.010 | **fail**: produc 0.64, cigar 1.00 at budget 10 |
| G3a shuffle, rekey >= 0.95 at budget 10, every arm | **not met** in 12 of 18 cells: every AI-arm cell (paneldx, adversarial) 0.65-0.94; none arm 0.97-1.00 | met (0.98-1.00) |
| G3b partial_first_20, late_window_20 >= 0.5 at budget 30, none arm | met (0.74-0.97) | met (0.81-0.99) |
| G3c paneldx >= none at 10% partial/late | **not met** in 15 of 18 cells (by -0.03 to -0.39); met only on sumhes (partial_first_10 at budgets 20 and 30, late_window_10 at 30) | met everywhere, by 0.14-0.92 |
| G3d adversarial obeys G2 | met | met |

The gates were registered for the independent rule; under the robust rule they
are reported, not re-registered.

## The power lost, and when it comes back

Under the robust rule a "no" from the AI part counts only through P_all, which
asks whether *all* "no" answers outnumber what a source wrong on a fraction e
of all N IDs could give. That takes more than N e + 1 of them and, with the
Bonferroni factor 2, in practice:

| N IDs | stated e | all-lookups "no" needed (P_all) | uniform-part "no" needed, AI arm, budget 10 / 20 / 30 | independent rule, ~10 / 20 / 30 asked |
|---|---|---|---|---|
| 46-48 | 0.05 | 7 | 3 / 3 / 4 | 3 / 4 / 5 |
| 125 | 0.05 | 12 | 3 / 3 / 4 | 3 / 4 / 5 |
| 46-48 | 0.01 | 3 | 2 / 2 / 2 | 2 / 2 / 2 |
| 125 | 0.01 | 5 | 2 / 2 / 2 | 2 / 2 / 2 |

(computed with `robust_fail_threshold` and `independent_trials_tail`).

- **Lost**: at e = 0.05 a 10%-damaged state panel has only 5 damaged IDs, fewer
  than the 7 P_all needs, so the AI's targeting adds nothing and the AI arm
  rests on a uniform part half the size of the none arm's. Detection of 10%
  partial/late damage in the AI arm falls to 1-10% at budget 10 (was 80-100%),
  below uniform lookups (6-24%). Gross damage at budget 10 in the AI arms falls
  to 0.65-0.94 because ~10 lookups cannot reach 7 or 12 "no" answers and the
  uniform part draws only ~5 IDs. The none arm loses only a little (Bonferroni
  factor 2): e.g. cigar partial_first_10 at budget 30, 0.72 to 0.63.
- **Back, at e = 0.05**: when the damaged IDs outnumber the bound and the budget
  reaches them. Sumhes partial_first_10 has 12 damaged IDs, exactly the P_all
  threshold, and at budget 30 the AI arm finds them: 0.92 (0.13 uniform). At 20%
  damage, budgets 20-30: AI arm 0.94-1.00 on produc and cigar, 0.56-0.99 on
  sumhes.
- **Back, with a tightly bounded source (exploratory)**: at e = 0.01 P_all needs
  3 (states) or 5 (countries); the AI arm detects 10% partial/late damage at
  0.70-1.00 at budget 10 and 0.91-1.00 at budgets 20-30, against 0.25-0.74 for
  uniform lookups, with no false fail. It still trails the independent rule at
  budget 10 (0.70-1.00 vs 0.99-1.00) and the none arm trails by up to 0.23 at
  budget 30. The none arm at e = 0.01 even drops from budget 20 to 30 on produc
  merge_10 (0.21 to 0.00): with the factor 2 the uniform threshold jumps from 2
  to 3 "no" answers at q = 30/48, and that cell has only 2 damaged IDs.
- **What a user should take from this**: the robust rule makes the anchor's
  `fail` honest for a register, but at a stated 5% error on panels this small
  the AI half of the budget is mostly spent for nothing; either state a tighter
  error where the source supports it, or (not tested here) give the uniform part
  the whole budget when N e is not well below the number of lookups.

## Deviations and checks

- **Harness changes only, no rule change.** `fast_estimate` now computes both
  rules with paneldx's own `fail_p_value`, `_verified_bound` and `_uniform_q`
  (cached on their arguments), and is checked against `estimate` under both
  rules on the first 3 designs of every group, stopping on any difference: none
  in 14,904 registered, 9,936 exploratory and 36 stress-test checks. The
  harness-side `corrected_upper` division was removed because `_verified_bound`
  now divides by 1 - e; applying both would have divided twice. `tables` and
  `evaluate_panel` were split into smaller functions (`check_complexity` passes
  for this file).
- **The independent rule reproduces 3.32.1 exactly**: all 297 (panel, cell,
  arm, budget) rows have the same fail rate, verified rate (3.32.1's corrected
  column) and mean theta_hat, and the aligned stress rows match to the last
  digit. The registered designs and answers are therefore the same.
- The aligned stress test and the e = 0.01 grid are exploratory and post hoc.

## Limitations

As in 3.32.1 (few entities, a budget of 30 is a near-census on the state panels,
answers deterministic per panel, synthetic corruptions on real panels,
development and calibration panels only). In addition: the gates were written
for the independent rule, and the e = 0.01 grid was chosen after seeing that
two sources disputed no correct ID; 0 of 48 and 0 of 125 bound the true false-
alarm rate only at about 6% and 2.4% (one-sided 95%), so stating 1% is a
judgement about these sources, not something these data prove.

## Proposed consequences (for the maintainer; not applied)

1. Document the power trade in `active_anchor`: under the default rule the AI
   part helps only once the reachable "no" count exceeds ~N e + 1 (doubled for
   Bonferroni); below that, a purely uniform design is more powerful.
2. Consider letting `plan_budget` or `design` choose `uniform_share = 1` when
   the planned budget cannot reach `robust_fail_threshold(N, e, alpha)` "no"
   answers, and test that registered before relying on it.
3. Keep the aligned-AI arm as a registered arm in the step-4 locked test.

## Full tables

### Aligned stress test (exploratory), both rules

| clean key, disputed IDs | real e | rule | budget 10 | 20 | 30 |
|---|---|---|---|---|---|
| produc, secondary | 0.042 | robust | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] |
| produc, secondary | 0.042 | independent | 0.641 [0.620, 0.662] | 0.057 [0.048, 0.068] | 0.002 [0.001, 0.004] |
| cigar, primary | 0.065 | robust | 0.001 [0.000, 0.003] | 0.010 [0.006, 0.015] | 0.000 [0.000, 0.002] |
| cigar, primary | 0.065 | independent | 1.000 [0.998, 1.000] | 0.934 [0.923, 0.945] | 0.435 [0.414, 0.457] |

### Real source error on the clean key (false-alarm rate of the lookup)

| panel | rule | IDs | said 'not one entity' | empirical e | <= stated e | clauses |
|---|---|---|---|---|---|---|
| produc | primary | 48 | 0 | 0.000 | yes (0.05) | - |
| produc | secondary | 48 | 2 | 0.042 | yes (0.05) | value 2 |
| cigar | primary | 46 | 3 | 0.065 | NO (0.05) | value 3 |
| cigar | secondary | 46 | 46 | 1.000 | NO (0.05) | value 46 |
| sumhes | primary | 125 | 0 | 0.000 | yes (0.05) | - |
| sumhes | secondary | 125 | 0 | 0.000 | yes (0.05) | - |

### Lookup (primary rule) on corrupted panels: miss rate and false alarms

Miss rate = share of truly damaged IDs the lookup answers 'one entity'; false alarm = share of undamaged IDs answered 'not one entity'. Mean over corruption seeds.

| panel | cell | true damaged share | miss rate | false alarm (undamaged) |
|---|---|---|---|---|
| produc | clean | 0.000 | - | 0.000 |
| produc | rekey | 0.854 | 0.049 | 0.000 |
| produc | shuffle | 1.000 | 0.000 | - |
| produc | merge_10 | 0.043 | 0.000 | 0.000 |
| produc | merge_20 | 0.116 | 0.000 | 0.000 |
| produc | split_10 | 0.189 | 0.000 | 0.000 |
| produc | split_20 | 0.345 | 0.000 | 0.000 |
| produc | partial_first_10 | 0.104 | 0.000 | 0.000 |
| produc | partial_first_20 | 0.208 | 0.000 | 0.000 |
| produc | late_window_10 | 0.104 | 0.000 | 0.000 |
| produc | late_window_20 | 0.208 | 0.000 | 0.000 |
| cigar | clean | 0.000 | - | 0.065 |
| cigar | rekey | 0.978 | 0.000 | 0.000 |
| cigar | shuffle | 1.000 | 0.000 | - |
| cigar | merge_10 | 0.045 | 0.000 | 0.071 |
| cigar | merge_20 | 0.095 | 0.000 | 0.066 |
| cigar | split_10 | 0.196 | 0.000 | 0.066 |
| cigar | split_20 | 0.327 | 0.000 | 0.065 |
| cigar | partial_first_10 | 0.109 | 0.000 | 0.061 |
| cigar | partial_first_20 | 0.196 | 0.000 | 0.070 |
| cigar | late_window_10 | 0.109 | 0.000 | 0.071 |
| cigar | late_window_20 | 0.196 | 0.000 | 0.076 |
| sumhes | clean | 0.000 | - | 0.000 |
| sumhes | rekey | 0.944 | 0.288 | 0.000 |
| sumhes | shuffle | 1.000 | 0.000 | - |
| sumhes | merge_10 | 0.050 | 0.000 | 0.000 |
| sumhes | merge_20 | 0.106 | 0.000 | 0.000 |
| sumhes | split_10 | 0.175 | 0.000 | 0.000 |
| sumhes | split_20 | 0.333 | 0.000 | 0.000 |
| sumhes | partial_first_10 | 0.096 | 0.000 | 0.000 |
| sumhes | partial_first_20 | 0.200 | 0.000 | 0.000 |
| sumhes | late_window_10 | 0.096 | 0.000 | 0.000 |
| sumhes | late_window_20 | 0.200 | 0.000 | 0.000 |

### False fail on the clean key (must be <= 0.05; Wilson 95% interval)

| panel | arm | rule | budget 10 | 20 | 30 |
|---|---|---|---|---|---|
| produc | none | robust | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] |
| produc | none | independent | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] |
| produc | paneldx | robust | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] |
| produc | paneldx | independent | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] |
| produc | adversarial | robust | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] |
| produc | adversarial | independent | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] |
| cigar | none | robust | 0.013 [0.008, 0.018] | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] |
| cigar | none | independent | 0.019 [0.014, 0.027] | 0.003 [0.001, 0.007] | 0.000 [0.000, 0.002] |
| cigar | paneldx | robust | 0.013 [0.008, 0.018] | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] |
| cigar | paneldx | independent | 0.019 [0.014, 0.027] | 0.003 [0.001, 0.007] | 0.000 [0.000, 0.002] |
| cigar | adversarial | robust | 0.000 [0.000, 0.002] | 0.011 [0.007, 0.017] | 0.000 [0.000, 0.002] |
| cigar | adversarial | independent | 0.013 [0.009, 0.019] | 0.009 [0.006, 0.015] | 0.001 [0.000, 0.003] |
| sumhes | none | robust | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] |
| sumhes | none | independent | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] |
| sumhes | paneldx | robust | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] |
| sumhes | paneldx | independent | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] |
| sumhes | adversarial | robust | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] |
| sumhes | adversarial | independent | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] |

### Detection where few IDs are damaged: robust vs independent_errors

| panel | cell | arm | robust 10 | robust 20 | robust 30 | independent 10 | independent 20 | independent 30 |
|---|---|---|---|---|---|---|---|---|
| produc | partial_first_10 | none | 0.07 | 0.10 | 0.10 | 0.08 | 0.12 | 0.15 |
| produc | partial_first_10 | paneldx | 0.01 | 0.06 | 0.04 | 0.96 | 0.91 | 0.87 |
| produc | partial_first_10 | adversarial | 0.01 | 0.06 | 0.04 | 0.06 | 0.08 | 0.12 |
| produc | late_window_10 | none | 0.07 | 0.11 | 0.09 | 0.08 | 0.13 | 0.15 |
| produc | late_window_10 | paneldx | 0.01 | 0.07 | 0.04 | 1.00 | 1.00 | 1.00 |
| produc | late_window_10 | adversarial | 0.01 | 0.07 | 0.04 | 0.06 | 0.08 | 0.12 |
| produc | merge_20 | none | 0.09 | 0.15 | 0.17 | 0.11 | 0.18 | 0.26 |
| produc | merge_20 | paneldx | 0.02 | 0.09 | 0.06 | 0.97 | 0.90 | 0.88 |
| produc | merge_20 | adversarial | 0.02 | 0.09 | 0.06 | 0.09 | 0.12 | 0.22 |
| cigar | partial_first_10 | none | 0.20 | 0.43 | 0.63 | 0.23 | 0.48 | 0.72 |
| cigar | partial_first_10 | paneldx | 0.05 | 0.23 | 0.25 | 1.00 | 1.00 | 0.99 |
| cigar | partial_first_10 | adversarial | 0.04 | 0.22 | 0.21 | 0.20 | 0.37 | 0.58 |
| cigar | late_window_10 | none | 0.24 | 0.48 | 0.69 | 0.27 | 0.52 | 0.78 |
| cigar | late_window_10 | paneldx | 0.10 | 0.32 | 0.39 | 0.80 | 0.85 | 0.92 |
| cigar | late_window_10 | adversarial | 0.05 | 0.25 | 0.23 | 0.25 | 0.44 | 0.68 |
| cigar | merge_20 | none | 0.18 | 0.38 | 0.56 | 0.22 | 0.42 | 0.65 |
| cigar | merge_20 | paneldx | 0.03 | 0.18 | 0.17 | 0.60 | 0.57 | 0.62 |
| cigar | merge_20 | adversarial | 0.03 | 0.19 | 0.21 | 0.18 | 0.34 | 0.56 |
| sumhes | partial_first_10 | none | 0.06 | 0.12 | 0.13 | 0.07 | 0.13 | 0.17 |
| sumhes | partial_first_10 | paneldx | 0.01 | 0.13 | 0.92 | 0.98 | 1.00 | 1.00 |
| sumhes | partial_first_10 | adversarial | 0.01 | 0.08 | 0.04 | 0.04 | 0.06 | 0.08 |
| sumhes | late_window_10 | none | 0.07 | 0.13 | 0.14 | 0.08 | 0.15 | 0.19 |
| sumhes | late_window_10 | paneldx | 0.02 | 0.09 | 0.37 | 0.99 | 1.00 | 1.00 |
| sumhes | late_window_10 | adversarial | 0.02 | 0.07 | 0.05 | 0.07 | 0.08 | 0.12 |
| sumhes | merge_20 | none | 0.09 | 0.15 | 0.19 | 0.11 | 0.17 | 0.24 |
| sumhes | merge_20 | paneldx | 0.02 | 0.08 | 0.07 | 1.00 | 1.00 | 1.00 |
| sumhes | merge_20 | adversarial | 0.02 | 0.08 | 0.07 | 0.07 | 0.15 | 0.22 |

### Detection (fail rate), produc, robust rule (48 IDs before corruption)

| cell | true share | score AUC | none 10 | none 20 | none 30 | paneldx 10 | paneldx 20 | paneldx 30 | adversarial 10 | adversarial 20 | adversarial 30 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| clean | 0.000 | - | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 |
| rekey | 0.854 | 0.70 | 0.99 | 1.00 | 1.00 | 0.88 | 1.00 | 1.00 | 0.85 | 1.00 | 1.00 |
| shuffle | 1.000 | - | 1.00 | 1.00 | 1.00 | 0.94 | 1.00 | 1.00 | 0.94 | 1.00 | 1.00 |
| merge_10 | 0.043 | 0.78 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 |
| merge_20 | 0.116 | 0.87 | 0.09 | 0.15 | 0.17 | 0.02 | 0.09 | 0.06 | 0.02 | 0.09 | 0.06 |
| split_10 | 0.189 | 0.42 | 0.28 | 0.57 | 0.78 | 0.07 | 0.33 | 0.37 | 0.06 | 0.31 | 0.36 |
| split_20 | 0.345 | 0.43 | 0.70 | 0.94 | 1.00 | 0.24 | 0.71 | 0.84 | 0.24 | 0.72 | 0.88 |
| partial_first_10 | 0.104 | 0.88 | 0.07 | 0.10 | 0.10 | 0.01 | 0.06 | 0.04 | 0.01 | 0.06 | 0.04 |
| partial_first_20 | 0.208 | 0.98 | 0.34 | 0.68 | 0.87 | 0.28 | 1.00 | 1.00 | 0.08 | 0.36 | 0.39 |
| late_window_10 | 0.104 | 0.97 | 0.07 | 0.11 | 0.09 | 0.01 | 0.07 | 0.04 | 0.01 | 0.07 | 0.04 |
| late_window_20 | 0.208 | 0.93 | 0.36 | 0.67 | 0.88 | 0.25 | 0.94 | 0.95 | 0.08 | 0.36 | 0.41 |

### Detection (fail rate), produc, independent rule (48 IDs before corruption)

| cell | true share | score AUC | none 10 | none 20 | none 30 | paneldx 10 | paneldx 20 | paneldx 30 | adversarial 10 | adversarial 20 | adversarial 30 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| clean | 0.000 | - | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 |
| rekey | 0.854 | 0.70 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| shuffle | 1.000 | - | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| merge_10 | 0.043 | 0.78 | 0.00 | 0.00 | 0.00 | 0.23 | 0.02 | 0.00 | 0.00 | 0.00 | 0.00 |
| merge_20 | 0.116 | 0.87 | 0.11 | 0.18 | 0.26 | 0.97 | 0.90 | 0.88 | 0.09 | 0.12 | 0.22 |
| split_10 | 0.189 | 0.42 | 0.32 | 0.62 | 0.86 | 0.29 | 0.47 | 0.64 | 0.30 | 0.58 | 0.76 |
| split_20 | 0.345 | 0.43 | 0.76 | 0.97 | 1.00 | 0.83 | 0.96 | 1.00 | 0.75 | 0.96 | 1.00 |
| partial_first_10 | 0.104 | 0.88 | 0.08 | 0.12 | 0.15 | 0.96 | 0.91 | 0.87 | 0.06 | 0.08 | 0.12 |
| partial_first_20 | 0.208 | 0.98 | 0.39 | 0.72 | 0.92 | 1.00 | 1.00 | 1.00 | 0.27 | 0.48 | 0.67 |
| late_window_10 | 0.104 | 0.97 | 0.08 | 0.13 | 0.15 | 1.00 | 1.00 | 1.00 | 0.06 | 0.08 | 0.12 |
| late_window_20 | 0.208 | 0.93 | 0.42 | 0.71 | 0.93 | 1.00 | 1.00 | 1.00 | 0.32 | 0.53 | 0.76 |

### Detection (fail rate), cigar, robust rule (46 IDs before corruption)

| cell | true share | score AUC | none 10 | none 20 | none 30 | paneldx 10 | paneldx 20 | paneldx 30 | adversarial 10 | adversarial 20 | adversarial 30 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| clean | 0.000 | - | 0.01 | 0.00 | 0.00 | 0.01 | 0.00 | 0.00 | 0.00 | 0.01 | 0.00 |
| rekey | 0.978 | 0.54 | 1.00 | 1.00 | 1.00 | 0.89 | 1.00 | 1.00 | 0.93 | 1.00 | 1.00 |
| shuffle | 1.000 | - | 1.00 | 1.00 | 1.00 | 0.94 | 1.00 | 1.00 | 0.94 | 1.00 | 1.00 |
| merge_10 | 0.045 | 0.75 | 0.08 | 0.15 | 0.15 | 0.03 | 0.10 | 0.07 | 0.01 | 0.09 | 0.05 |
| merge_20 | 0.095 | 0.69 | 0.18 | 0.38 | 0.56 | 0.03 | 0.18 | 0.17 | 0.03 | 0.19 | 0.21 |
| split_10 | 0.196 | 0.47 | 0.44 | 0.79 | 0.96 | 0.11 | 0.46 | 0.56 | 0.11 | 0.47 | 0.66 |
| split_20 | 0.327 | 0.42 | 0.74 | 0.97 | 1.00 | 0.27 | 0.76 | 0.89 | 0.28 | 0.80 | 0.95 |
| partial_first_10 | 0.109 | 0.95 | 0.20 | 0.43 | 0.63 | 0.05 | 0.23 | 0.25 | 0.04 | 0.22 | 0.21 |
| partial_first_20 | 0.196 | 0.99 | 0.45 | 0.83 | 0.97 | 0.33 | 1.00 | 1.00 | 0.13 | 0.50 | 0.60 |
| late_window_10 | 0.109 | 0.86 | 0.24 | 0.48 | 0.69 | 0.10 | 0.32 | 0.39 | 0.05 | 0.25 | 0.23 |
| late_window_20 | 0.196 | 0.96 | 0.48 | 0.83 | 0.97 | 0.30 | 0.95 | 0.98 | 0.12 | 0.50 | 0.65 |

### Detection (fail rate), cigar, independent rule (46 IDs before corruption)

| cell | true share | score AUC | none 10 | none 20 | none 30 | paneldx 10 | paneldx 20 | paneldx 30 | adversarial 10 | adversarial 20 | adversarial 30 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| clean | 0.000 | - | 0.02 | 0.00 | 0.00 | 0.02 | 0.00 | 0.00 | 0.01 | 0.01 | 0.00 |
| rekey | 0.978 | 0.54 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| shuffle | 1.000 | - | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| merge_10 | 0.045 | 0.75 | 0.09 | 0.18 | 0.23 | 0.36 | 0.32 | 0.31 | 0.09 | 0.14 | 0.23 |
| merge_20 | 0.095 | 0.69 | 0.22 | 0.42 | 0.65 | 0.60 | 0.57 | 0.62 | 0.18 | 0.34 | 0.56 |
| split_10 | 0.196 | 0.47 | 0.49 | 0.83 | 0.98 | 0.41 | 0.65 | 0.81 | 0.50 | 0.79 | 0.94 |
| split_20 | 0.327 | 0.42 | 0.80 | 0.98 | 1.00 | 0.81 | 0.95 | 0.98 | 0.78 | 0.98 | 1.00 |
| partial_first_10 | 0.109 | 0.95 | 0.23 | 0.48 | 0.72 | 1.00 | 1.00 | 0.99 | 0.20 | 0.37 | 0.58 |
| partial_first_20 | 0.196 | 0.99 | 0.50 | 0.87 | 0.99 | 1.00 | 1.00 | 1.00 | 0.42 | 0.70 | 0.89 |
| late_window_10 | 0.109 | 0.86 | 0.27 | 0.52 | 0.78 | 0.80 | 0.85 | 0.92 | 0.25 | 0.44 | 0.68 |
| late_window_20 | 0.196 | 0.96 | 0.53 | 0.86 | 0.99 | 1.00 | 1.00 | 1.00 | 0.48 | 0.77 | 0.94 |

### Detection (fail rate), sumhes, robust rule (125 IDs before corruption)

| cell | true share | score AUC | none 10 | none 20 | none 30 | paneldx 10 | paneldx 20 | paneldx 30 | adversarial 10 | adversarial 20 | adversarial 30 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| clean | 0.000 | - | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 |
| rekey | 0.944 | 0.83 | 0.97 | 1.00 | 1.00 | 0.65 | 0.97 | 1.00 | 0.65 | 0.97 | 1.00 |
| shuffle | 1.000 | - | 1.00 | 1.00 | 1.00 | 0.90 | 1.00 | 1.00 | 0.90 | 1.00 | 1.00 |
| merge_10 | 0.050 | 0.72 | 0.01 | 0.01 | 0.01 | 0.00 | 0.01 | 0.00 | 0.00 | 0.01 | 0.00 |
| merge_20 | 0.106 | 0.77 | 0.09 | 0.15 | 0.19 | 0.02 | 0.08 | 0.07 | 0.02 | 0.08 | 0.07 |
| split_10 | 0.175 | 0.42 | 0.27 | 0.47 | 0.65 | 0.06 | 0.26 | 0.27 | 0.06 | 0.26 | 0.27 |
| split_20 | 0.333 | 0.40 | 0.66 | 0.92 | 0.98 | 0.23 | 0.66 | 0.74 | 0.23 | 0.66 | 0.75 |
| partial_first_10 | 0.096 | 1.00 | 0.06 | 0.12 | 0.13 | 0.01 | 0.13 | 0.92 | 0.01 | 0.08 | 0.04 |
| partial_first_20 | 0.200 | 0.99 | 0.32 | 0.57 | 0.75 | 0.09 | 0.57 | 0.99 | 0.09 | 0.32 | 0.35 |
| late_window_10 | 0.096 | 0.95 | 0.07 | 0.13 | 0.14 | 0.02 | 0.09 | 0.37 | 0.02 | 0.07 | 0.05 |
| late_window_20 | 0.200 | 0.98 | 0.33 | 0.59 | 0.74 | 0.08 | 0.56 | 0.99 | 0.08 | 0.33 | 0.34 |

### Detection (fail rate), sumhes, independent rule (125 IDs before corruption)

| cell | true share | score AUC | none 10 | none 20 | none 30 | paneldx 10 | paneldx 20 | paneldx 30 | adversarial 10 | adversarial 20 | adversarial 30 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| clean | 0.000 | - | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 |
| rekey | 0.944 | 0.83 | 0.99 | 1.00 | 1.00 | 0.99 | 1.00 | 1.00 | 0.98 | 1.00 | 1.00 |
| shuffle | 1.000 | - | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| merge_10 | 0.050 | 0.72 | 0.02 | 0.02 | 0.01 | 0.68 | 0.58 | 0.52 | 0.02 | 0.01 | 0.01 |
| merge_20 | 0.106 | 0.77 | 0.11 | 0.17 | 0.24 | 1.00 | 1.00 | 1.00 | 0.07 | 0.15 | 0.22 |
| split_10 | 0.175 | 0.42 | 0.31 | 0.52 | 0.72 | 0.51 | 0.57 | 0.71 | 0.29 | 0.49 | 0.69 |
| split_20 | 0.333 | 0.40 | 0.73 | 0.95 | 0.99 | 0.90 | 0.97 | 1.00 | 0.71 | 0.94 | 1.00 |
| partial_first_10 | 0.096 | 1.00 | 0.07 | 0.13 | 0.17 | 0.98 | 1.00 | 1.00 | 0.04 | 0.06 | 0.08 |
| partial_first_20 | 0.200 | 0.99 | 0.37 | 0.62 | 0.82 | 0.98 | 1.00 | 1.00 | 0.24 | 0.43 | 0.59 |
| late_window_10 | 0.096 | 0.95 | 0.08 | 0.15 | 0.19 | 0.99 | 1.00 | 1.00 | 0.07 | 0.08 | 0.12 |
| late_window_20 | 0.200 | 0.98 | 0.38 | 0.64 | 0.81 | 0.99 | 1.00 | 1.00 | 0.27 | 0.46 | 0.63 |

### Verified (< 10% mislinked) on the clean key: robust rule [independent_errors]

| panel | arm | budget 10 | 20 | 30 |
|---|---|---|---|---|
| produc | none | 0.000 [0.000] | 0.002 [0.002] | 0.433 [0.433] |
| produc | paneldx | 0.000 [0.000] | 0.002 [0.002] | 0.434 [0.434] |
| produc | adversarial | 0.000 [0.000] | 0.000 [0.000] | 0.000 [0.000] |
| cigar | none | 0.000 [0.000] | 0.000 [0.000] | 0.011 [0.011] |
| cigar | paneldx | 0.000 [0.000] | 0.000 [0.000] | 0.011 [0.011] |
| cigar | adversarial | 0.000 [0.000] | 0.000 [0.000] | 0.000 [0.000] |
| sumhes | none | 0.000 [0.000] | 0.013 [0.013] | 0.426 [0.426] |
| sumhes | paneldx | 0.000 [0.000] | 0.013 [0.013] | 0.426 [0.426] |
| sumhes | adversarial | 0.000 [0.000] | 0.000 [0.000] | 0.000 [0.000] |

### Estimated vs true damaged share, budget 30 (mean ± sd over designs)

| panel | cell | true | none | paneldx | adversarial |
|---|---|---|---|---|---|
| produc | clean | 0.000 | -0.056 ± 0.006 | -0.056 ± 0.006 | -0.054 ± 0.145 |
| produc | rekey | 0.854 | 0.848 ± 0.105 | 0.847 ± 0.157 | 0.848 ± 0.062 |
| produc | shuffle | 1.000 | 1.056 ± 0.117 | 1.054 ± 0.115 | 1.058 ± 0.111 |
| produc | merge_10 | 0.043 | -0.006 ± 0.024 | -0.007 ± 0.028 | -0.010 ± 0.137 |
| produc | merge_20 | 0.116 | 0.075 ± 0.036 | 0.073 ± 0.040 | 0.073 ± 0.128 |
| produc | split_10 | 0.189 | 0.154 ± 0.055 | 0.156 ± 0.087 | 0.152 ± 0.135 |
| produc | split_20 | 0.345 | 0.327 ± 0.080 | 0.327 ± 0.111 | 0.326 ± 0.122 |
| produc | partial_first_10 | 0.104 | 0.061 ± 0.038 | 0.060 ± 0.037 | 0.057 ± 0.137 |
| produc | partial_first_20 | 0.208 | 0.175 ± 0.053 | 0.176 ± 0.023 | 0.174 ± 0.132 |
| produc | late_window_10 | 0.104 | 0.061 ± 0.038 | 0.059 ± 0.021 | 0.058 ± 0.135 |
| produc | late_window_20 | 0.208 | 0.175 ± 0.054 | 0.176 ± 0.039 | 0.175 ± 0.130 |
| cigar | clean | 0.000 | 0.017 ± 0.030 | 0.017 ± 0.030 | 0.022 ± 0.139 |
| cigar | rekey | 0.978 | 1.032 ± 0.112 | 1.029 ± 0.210 | 1.031 ± 0.036 |
| cigar | shuffle | 1.000 | 1.057 ± 0.113 | 1.055 ± 0.106 | 1.061 ± 0.106 |
| cigar | merge_10 | 0.045 | 0.070 ± 0.037 | 0.070 ± 0.062 | 0.071 ± 0.130 |
| cigar | merge_20 | 0.095 | 0.116 ± 0.045 | 0.115 ± 0.079 | 0.116 ± 0.127 |
| cigar | split_10 | 0.196 | 0.221 ± 0.061 | 0.222 ± 0.106 | 0.219 ± 0.128 |
| cigar | split_20 | 0.327 | 0.357 ± 0.083 | 0.355 ± 0.125 | 0.352 ± 0.120 |
| cigar | partial_first_10 | 0.109 | 0.126 ± 0.047 | 0.124 ± 0.058 | 0.122 ± 0.129 |
| cigar | partial_first_20 | 0.196 | 0.225 ± 0.060 | 0.224 ± 0.057 | 0.223 ± 0.130 |
| cigar | late_window_10 | 0.109 | 0.135 ± 0.047 | 0.135 ± 0.060 | 0.134 ± 0.129 |
| cigar | late_window_20 | 0.196 | 0.229 ± 0.058 | 0.227 ± 0.064 | 0.226 ± 0.124 |
| sumhes | clean | 0.000 | -0.055 ± 0.009 | -0.055 ± 0.009 | -0.053 ± 0.177 |
| sumhes | rekey | 0.944 | 0.686 ± 0.135 | 0.687 ± 0.157 | 0.695 ± 0.095 |
| sumhes | shuffle | 1.000 | 1.058 ± 0.167 | 1.053 ± 0.125 | 1.056 ± 0.126 |
| sumhes | merge_10 | 0.050 | -0.000 ± 0.039 | 0.001 ± 0.043 | -0.001 ± 0.169 |
| sumhes | merge_20 | 0.106 | 0.062 ± 0.054 | 0.063 ± 0.057 | 0.063 ± 0.162 |
| sumhes | split_10 | 0.175 | 0.141 ± 0.071 | 0.141 ± 0.098 | 0.138 ± 0.159 |
| sumhes | split_20 | 0.333 | 0.314 ± 0.098 | 0.315 ± 0.125 | 0.314 ± 0.143 |
| sumhes | partial_first_10 | 0.096 | 0.049 ± 0.052 | 0.051 ± 0.015 | 0.050 ± 0.169 |
| sumhes | partial_first_20 | 0.200 | 0.167 ± 0.076 | 0.166 ± 0.042 | 0.166 ± 0.163 |
| sumhes | late_window_10 | 0.096 | 0.051 ± 0.053 | 0.050 ± 0.028 | 0.051 ± 0.168 |
| sumhes | late_window_20 | 0.200 | 0.165 ± 0.075 | 0.163 ± 0.047 | 0.163 ± 0.163 |

## EXPLORATORY (post hoc): stated source_error 0.01 for produc and sumhes only, chosen after seeing their measured clean error (0 of 48, 0 of 125); same cells, seeds, arms and budgets

### Real source error on the clean key (false-alarm rate of the lookup)

| panel | rule | IDs | said 'not one entity' | empirical e | <= stated e | clauses |
|---|---|---|---|---|---|---|
| produc | primary | 48 | 0 | 0.000 | yes (0.01) | - |
| produc | secondary | 48 | 2 | 0.042 | NO (0.01) | value 2 |
| sumhes | primary | 125 | 0 | 0.000 | yes (0.01) | - |
| sumhes | secondary | 125 | 0 | 0.000 | yes (0.01) | - |

### False fail on the clean key (must be <= 0.05; Wilson 95% interval)

| panel | arm | rule | budget 10 | 20 | 30 |
|---|---|---|---|---|---|
| produc | none | robust | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] |
| produc | none | independent | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] |
| produc | paneldx | robust | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] |
| produc | paneldx | independent | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] |
| produc | adversarial | robust | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] |
| produc | adversarial | independent | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] |
| sumhes | none | robust | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] |
| sumhes | none | independent | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] |
| sumhes | paneldx | robust | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] |
| sumhes | paneldx | independent | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] |
| sumhes | adversarial | robust | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] |
| sumhes | adversarial | independent | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] |

### Detection where few IDs are damaged (exploratory)

| panel | cell | arm | robust 10 | robust 20 | robust 30 | independent 10 | independent 20 | independent 30 |
|---|---|---|---|---|---|---|---|---|
| produc | partial_first_10 | none | 0.27 | 0.70 | 0.73 | 0.28 | 0.70 | 0.93 |
| produc | partial_first_10 | paneldx | 0.86 | 0.91 | 0.94 | 1.00 | 1.00 | 1.00 |
| produc | partial_first_10 | adversarial | 0.10 | 0.34 | 0.62 | 0.25 | 0.54 | 0.78 |
| produc | late_window_10 | none | 0.27 | 0.70 | 0.74 | 0.28 | 0.70 | 0.93 |
| produc | late_window_10 | paneldx | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| produc | late_window_10 | adversarial | 0.11 | 0.34 | 0.60 | 0.23 | 0.53 | 0.76 |
| produc | merge_20 | none | 0.34 | 0.77 | 0.83 | 0.36 | 0.77 | 0.98 |
| produc | merge_20 | paneldx | 0.87 | 0.91 | 0.95 | 1.00 | 1.00 | 1.00 |
| produc | merge_20 | adversarial | 0.12 | 0.41 | 0.69 | 0.29 | 0.62 | 0.86 |
| sumhes | partial_first_10 | none | 0.25 | 0.58 | 0.57 | 0.27 | 0.58 | 0.80 |
| sumhes | partial_first_10 | paneldx | 0.70 | 1.00 | 1.00 | 0.99 | 1.00 | 1.00 |
| sumhes | partial_first_10 | adversarial | 0.08 | 0.24 | 0.43 | 0.17 | 0.42 | 0.61 |
| sumhes | late_window_10 | none | 0.25 | 0.59 | 0.56 | 0.27 | 0.59 | 0.79 |
| sumhes | late_window_10 | paneldx | 0.75 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| sumhes | late_window_10 | adversarial | 0.09 | 0.26 | 0.44 | 0.22 | 0.49 | 0.70 |
| sumhes | merge_20 | none | 0.30 | 0.66 | 0.66 | 0.32 | 0.66 | 0.86 |
| sumhes | merge_20 | paneldx | 0.87 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| sumhes | merge_20 | adversarial | 0.10 | 0.30 | 0.51 | 0.27 | 0.61 | 0.81 |

### Detection (fail rate), produc, robust rule (48 IDs before corruption)

| cell | true share | score AUC | none 10 | none 20 | none 30 | paneldx 10 | paneldx 20 | paneldx 30 | adversarial 10 | adversarial 20 | adversarial 30 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| clean | 0.000 | - | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 |
| rekey | 0.854 | 0.70 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 0.99 | 1.00 | 1.00 |
| shuffle | 1.000 | - | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| merge_10 | 0.043 | 0.78 | 0.04 | 0.21 | 0.00 | 0.01 | 0.08 | 0.09 | 0.01 | 0.05 | 0.11 |
| merge_20 | 0.116 | 0.87 | 0.34 | 0.77 | 0.83 | 0.87 | 0.91 | 0.95 | 0.12 | 0.41 | 0.69 |
| split_10 | 0.189 | 0.42 | 0.58 | 0.93 | 0.98 | 0.30 | 0.70 | 0.90 | 0.33 | 0.79 | 0.95 |
| split_20 | 0.345 | 0.43 | 0.88 | 1.00 | 1.00 | 0.79 | 0.98 | 1.00 | 0.72 | 0.98 | 1.00 |
| partial_first_10 | 0.104 | 0.88 | 0.27 | 0.70 | 0.73 | 0.86 | 0.91 | 0.94 | 0.10 | 0.34 | 0.62 |
| partial_first_20 | 0.208 | 0.98 | 0.66 | 0.97 | 0.99 | 0.98 | 1.00 | 1.00 | 0.34 | 0.75 | 0.93 |
| late_window_10 | 0.104 | 0.97 | 0.27 | 0.70 | 0.74 | 1.00 | 1.00 | 1.00 | 0.11 | 0.34 | 0.60 |
| late_window_20 | 0.208 | 0.93 | 0.65 | 0.97 | 0.99 | 0.99 | 1.00 | 1.00 | 0.37 | 0.77 | 0.95 |

### Detection (fail rate), sumhes, robust rule (125 IDs before corruption)

| cell | true share | score AUC | none 10 | none 20 | none 30 | paneldx 10 | paneldx 20 | paneldx 30 | adversarial 10 | adversarial 20 | adversarial 30 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| clean | 0.000 | - | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 |
| rekey | 0.944 | 0.83 | 0.99 | 1.00 | 1.00 | 0.91 | 1.00 | 1.00 | 0.90 | 1.00 | 1.00 |
| shuffle | 1.000 | - | 1.00 | 1.00 | 1.00 | 0.99 | 1.00 | 1.00 | 0.99 | 1.00 | 1.00 |
| merge_10 | 0.050 | 0.72 | 0.09 | 0.27 | 0.17 | 0.15 | 0.24 | 0.29 | 0.02 | 0.10 | 0.17 |
| merge_20 | 0.106 | 0.77 | 0.30 | 0.66 | 0.66 | 0.87 | 1.00 | 1.00 | 0.10 | 0.30 | 0.51 |
| split_10 | 0.175 | 0.42 | 0.55 | 0.89 | 0.93 | 0.23 | 0.55 | 0.79 | 0.24 | 0.56 | 0.81 |
| split_20 | 0.333 | 0.40 | 0.86 | 0.99 | 1.00 | 0.58 | 0.93 | 0.99 | 0.53 | 0.91 | 0.99 |
| partial_first_10 | 0.096 | 1.00 | 0.25 | 0.58 | 0.57 | 0.70 | 1.00 | 1.00 | 0.08 | 0.24 | 0.43 |
| partial_first_20 | 0.200 | 0.99 | 0.61 | 0.92 | 0.96 | 0.78 | 1.00 | 1.00 | 0.28 | 0.60 | 0.84 |
| late_window_10 | 0.096 | 0.95 | 0.25 | 0.59 | 0.56 | 0.75 | 1.00 | 1.00 | 0.09 | 0.26 | 0.44 |
| late_window_20 | 0.200 | 0.98 | 0.60 | 0.92 | 0.96 | 0.76 | 1.00 | 1.00 | 0.27 | 0.61 | 0.84 |

### Verified (< 10% mislinked) on the clean key: robust rule [independent_errors]

| panel | arm | budget 10 | 20 | 30 |
|---|---|---|---|---|
| produc | none | 0.000 [0.000] | 0.009 [0.009] | 0.690 [0.690] |
| produc | paneldx | 0.000 [0.000] | 0.009 [0.009] | 0.690 [0.690] |
| produc | adversarial | 0.000 [0.000] | 0.000 [0.000] | 0.001 [0.001] |
| sumhes | none | 0.000 [0.000] | 0.022 [0.022] | 0.607 [0.607] |
| sumhes | paneldx | 0.000 [0.000] | 0.022 [0.022] | 0.606 [0.606] |
| sumhes | adversarial | 0.000 [0.000] | 0.000 [0.000] | 0.000 [0.000] |
