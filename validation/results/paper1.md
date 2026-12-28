# Paper 1 (paneldx 0.7.0): results ledger

One page that lists each result Paper 1 reports, where it comes from, and
whether it has been measured yet. Every number here is copied from the result
file it cites; if the two disagree, the result file is right. Nothing in this
page is a new analysis.

Status on 2026-12-10: all five studies are complete. Prevalence half A
is done with AI-reviewer labels, and a second AI reviewer audited 40 rows
(D2); no label has a human check. The held_out_3 locked test ran once on
Kaggle at the frozen method on 2026-12-10.

| # | Study | Preregistered in | Status |
|---|---|---|---|
| 1 | Natural experiments: real, documented ID breaks | `validation/natural/plan.json` | done, 2026-12-08 |
| 2 | Domain packs, development run | `validation/results/experiments/domain_packs/plan.md` | done |
| 3 | Source cards: does a measured source error carry over (E1) | `validation/results/experiments/e1/plan.json` | done, 2026-11-29 |
| 4 | Locked test on nine unused panels (`held_out_3`) | `validation/held_out_3/plan.json`, protocol 3.35.0, run under 3.35.1 | done, 2026-12-10 (second attempt; the first gave no result) |
| 5 | Prevalence, half A of the registry | `validation/prevalence/plan_draft.md` | done 2026-12-10 (AI-reviewer labels, audited by a second AI reviewer; no human labels) |

The 0.6.0 locked final test (`held_out_2`, protocol 3.33.1) is the baseline
these are compared with. It is already published in `docs/limitations.md`
and is not re-run.

## 1. Natural experiments (done)

Source: `validation/results/natural/v0.7.0/findings.md`, `criteria.json`.
23 documented breaks, of four kinds (country splits and mergers in COW,
county FIPS changes in QCEW, recycled tickers in FINRA, reused airport codes),
and 18 documented non-changes. Run once at the 0.7.0 freeze.

| Criterion | Result | Met |
|---|---|---|
| C1, Stage 1 catches (with and without domain pack) | 0 of 23 caught; 4 of 18 controls named | no |
| C2, Stage 1 names | 0 of 23 named | no |
| C3, review queue puts breaks first | 1 of 23 (4.3%) against 1 of 18 controls (5.6%) | no |
| C4, anchor fails at e 0.05, budget 30 | at most 0.007 | no |
| C5, anchor at e 0.01 or budget 100 | 0.822 on `cow_nmc` (uniform arm, e 0.01, budget 100); 0.429 at budget 30 | yes, conditional |

What Paper 1 may claim: only C5, in its conditional wording. The negative
Stage 1 result is a finding: one documented break among 30 to 100 steps is
trimmed out of an entity's score, and a recycled code with a gap leaves no
adjacent step to measure. The suspicion-targeted arm did worse than a uniform
draw on `cow_nmc` (0.152 against 0.429 at budget 30; 0.47 against 0.822 at
budget 100), against the prediction that they would be equal.

Exploratory, not preregistered (`exploratory_baselines/findings.md`): generic
file-only methods on the same breaks. A robust jump detector named 10 of 23
breaks (about 1 by chance) and 7 of 18 controls; none of the methods tells a
break from a real event.

## 2. Domain packs, development run (done)

Source: `validation/results/experiments/domain_packs/summary.md`.

- Only one rule could be measured on a development panel of its domain:
  `hospital.age_advances_with_time` on laborsupply (PSID). It breaks on 25 of
  4,788 annual steps under the correct key (0.52%, upper bound 0.73%).
- On laborsupply it warned on 0 of 161 correct-key cases and cut unsafe
  acceptance on broken keys from 63.2% to 28.7%.
- On the 13 local panels pack suggestion made no confident suggestion.
- Every rule stays warn-only. No rule met the promotion rule, which needs two
  panels from two families.

Study 4 (H1 to H4) is the out-of-sample test of these claims.

## 3. Source cards and the shape rule, E1 (done)

Source: `validation/results/experiments/e1/run/summary.md`, `gates.json`.

- Of five panel-rule pairs with a false alarm, the transfer criterion was met
  under both ID and regional halving by one (wdi_population, R3) and under ID
  halving alone by two (wdi_population, both rules). The held-out half
  exceeded the measured half's 95% Clopper-Pearson bound in 13.5% of random
  ID halvings on cigar and 11-12% on imf_weo, and in 10-20.5% of regional
  halvings on imf_weo, against 8.1% allowed. A cluster bootstrap over regions
  did no better.
- Post hoc, not registered (`experiments/e1_posthoc_finite_population/`): with
  each ID's dispute fixed, the exact hypergeometric exceedance under ID
  halving (11.7% cigar; 6.6% and 3.4% wdi_population; 11.9% and 12.4%
  imf_weo) matches the observed rates within 1.5 Monte Carlo standard errors,
  so the ID results do not show recurring disputes. Against disputes shuffled
  over IDs the regional rates were not unusual (p 0.11-0.63). With 60 IDs
  sampled from 326 or more, the 99% Clopper-Pearson bound is exceeded at most
  1.03% of the time; a hypergeometric bound stays at or below the nominal
  level under random sampling.
- At a card's own bound the fail test held (E1-a), but power is low: at the
  cigar and imf_weo bounds, 20% partial or late-window damage was found 1 to
  12% of the time at budget 30.
- The shape rule (F2) halved the WDI and IMF disputes (59 to 28) but accepted
  renumbered keys: 60% against 6% on wdi_population, 80% against 29% on sumhes
  (E1-e failed). It was removed before release.

What Paper 1 may claim: a card is an exact count on the IDs it measured, not a
guarantee for other IDs; its binomial bound does not cover the rest of a
finite population with fixed disputes, and comes close only when the sample is
a small share of it. Study 4 (G1) tests the shipped guidance, which is to
measure e on a random sample of your own IDs and use its upper bound, on three
new panels.

## 4. Locked test, held_out_3 (done)

Source: `validation/results/held_out_3/v0.7.0/findings.md`, `gates.json`. Frozen at 53ab260
(method 737a52a). The first attempt, 10,764 units in 4 Kaggle shards, produced
no result: three jobs hit Kaggle's 12-hour limit before writing, and one
stopped because one Stage 2 card's bound was 0.5 or more, which the runner
passed to the anchor instead of recording the card as unusable. Protocol
3.35.1 fixes the runner only (method e7e4ac4, refrozen at 488450f; same plan
digest) and re-ran the same units in 20 shards, all of which finished. As that error implied,
on one of the three Stage 2 panels G1 is not met (an unusable card) and G2 is
not evaluable. The gates and the
predictions below were written before the run (`plan.json`
`gates_and_predictions`).

| Gate | Rule | Prediction | Result |
|---|---|---|---|
| H1 packs do no harm | per panel and arm, correct keys warned by a pack: Wilson lower bound ≤ 0.05; no `pack_rule_broken` | met on all nine | met: 0 pack warnings on correct keys, every panel and arm; 0 `pack_rule_broken` |
| H2 packs help | unsafe acceptance, arm named against none, on panels with an applied rule, falls by ≥ 0.10 | met, from eicu_demo_labs and gss_panel_2010 only | **not met**: a rule applied on eicu_demo_labs only, where Stage 1 read all 169 broken keys `inconclusive`, so unsafe acceptance was already 0; drop 0.000. The rule warned on 73 of the 169 and on no correct key |
| H3 inconclusive (not gated) | inconclusive share per arm | packs lower it by under 5 points | as predicted: none 12.3%, auto 12.3%, named 10.2% (all 73 cases on eicu_demo_labs) |
| H4 pack suggestion | no confident wrong suggestion; nothing on numeric-only views | met | met |
| G1 measured e holds | clean-key false fail on the remaining IDs at the card's bound: Wilson lower bound ≤ 0.05 | met on fdic_banks and nces_ccd_wa; at risk on faostat_crops | as predicted: met on fdic_banks (bound 0.074) and nces_ccd_wa (0.226); faostat_crops card unusable (30 of 60 disagree) |
| G2 power at measured e | budget 30, shipped arm, partial_first_20 and late_window_20 both ≥ 0.5 | met on fdic_banks, not on faostat_crops | **not met anywhere**: fdic_banks 0.532 and 0.389; nces_ccd_wa 0.277 and 0.280; faostat_crops not evaluable |
| G4 Stage 1 Gate A | the eight Gate A criteria, arm none | not green, as 3.33.0 | not green: 1, 2, 4a, 4c pass; 3, 4b, 4d, 5, 6 fail |

## 5. Prevalence, half A (done)

Source: `validation/results/prevalence/half_a/v0.7.0/findings.md`. Run once,
2026-12-08 to 2026-12-09, at the frozen code; 278 of 278 candidates have an
outcome, 207 eligible. Half B is unopened until 0.8.0; five of its entries are
byte-identical copies of half-A files and are left out of it (amendment A1).

| Estimand (as paneldx found it) | Rate, Wilson 95% |
|---|---|
| Primary: `fail` | 86 / 207 = 0.415 [0.350, 0.484] |
| of which `duplicate_entity_period` | 84 / 207 = 0.406 [0.341, 0.474] |
| `fail` without the duplicates | 2 / 207 = 0.010 [0.003, 0.035] |
| `inconclusive` + error | 48 / 207 = 0.232 [0.180, 0.294] |
| `pass` | 60 / 207 = 0.290 [0.232, 0.355] |
| Leakage, `fail` by either screen (underpowered, 28 run) | 2 / 28 = 0.071 [0.020, 0.226] |

The headline is almost all duplicate entity-period cells, which a declared key
missing a dimension produces; the registry's keys came from metadata. Whether
those fails are broken IDs is what the verification decides. Without them,
paneldx failed 2 keys on evidence about IDs over time.

**Verification (labels by an AI reviewer, deviation D1; 40-row audit by a
second AI reviewer on a different model, deviation D2; no human labels):**

| | Value |
|---|---|
| PPV of `fail` (is the ID really broken) | 2 / 30 = 0.067 [0.018, 0.213] |
| Miss rate among passes | 2 / 43 = 0.047 [0.013, 0.155] |
| **Corrected prevalence of a broken ID column** | **0.063 [0.020, 0.113]** (0.041 to 0.407 by `cannot tell`) |

Paneldx's `fail` almost always means "this declared key is not a key"
(duplicates), not "this ID changes meaning"; the corrected rate of broken ID
columns in half A is about 6% under the AI labels, if the `cannot tell` rows
are like the judged ones. Two documented real recodes passed, which repeats
the natural-experiment finding on a random sample.

**Amendment A1 (2026-12-11, after the run;
`validation/prevalence/deviations_A.md`).** Beside the registered figures:
primary-only `fail` 87 / 207 = 0.420 (the one error came from the pack arm
after a primary `fail`); one dataset counted twice in half A, and counted
once `fail` is 86 / 206; the corrected rate is 0.063 in every variant; a
finite-population interval, not registered, is 0.070 [0.044, 0.112]; and the
rate is 0.077 if 10% of the `cannot tell` rows are broken, 0.132 if 25%.

**Audit (D2).** The second reviewer agreed on 27 of 40 rows (kappa 0.42) and on
16 of 18 where both gave a definite label (0.89 [0.67, 0.97]). Most
disagreements are one reviewer saying `cannot tell` because it could not load
the page. Substituting the second reviewer's labels leaves the corrected
prevalence at 0.063 [0.021, 0.113], and the miss rate becomes 1 / 39. This is
agreement between two models, not human validation, and the paper says so.

## What Paper 1 cannot claim, whatever 4 and 5 show

From `docs/limitations.md` ("What 0.7.0 does not claim"): no look-ahead
check; the non-linear screen's lines are development values; human review is
measured with oracle answers only; a nominal 5% is not a 5% error rate; damage
present from the first period is not detected without an outside anchor; and,
from study 1, real documented ID breaks are not detected from the file alone.
