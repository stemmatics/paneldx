# Stage 2 with real answers: the anchor against official second sources (3.32.1)

Plan: `plan.json`, committed (56ebaa7) before any lookup was answered. Harness:
`validation/harness/real_source_anchor.py`; lookup rule unit test:
`tests/unit/test_real_source_anchor.py`. Numbers: `results.json`. 511.6 s.

## In plain language

We stopped flipping coins. For three public panels whose entities exist in an
official record, each "lookup" now compares the rows under an ID with that
record, using a rule fixed before we looked: the ID is "not one entity" if it
does not resolve, misses or doubles a period, or differs from the record by more
than a stated tolerance in any year.

- **The sources are good, and one is not good enough.** On the correct keys the
  lookup disagreed with the record for 0 of 48 states (produc, BLS employment),
  0 of 125 countries (sumhes, Penn World Table 5.6) and 3 of 46 states (cigar,
  Tax Burden on Tobacco): 6.5%, above the 5% we told the anchor to assume. Each
  of the three is a single year that does not match (Tennessee 1986, Pennsylvania
  1987, South Carolina 1992); 1,053 of the 1,058 compared state-years match to
  the decimal.
- **No false fail anywhere, in any arm.** Worst cell 1.9% (cigar, budget 10),
  where 5% is allowed; produc and sumhes 0 of 2,000 in every cell.
- **Damage that touches many IDs is always found.** Shuffle, and a positional
  rekey dressed in valid-looking names, are detected at 98-100% with 10 lookups,
  with or without the AI.
- **Damage that touches a few IDs is found only with the AI.** At 10% partial or
  late-window damage, uniform lookups catch it 7-27% of the time at budget 10 and
  15-78% at budget 30; with paneldx's own per-entity suspicion choosing half the
  lookups, 80-100% at budget 10. An inverted (adversarial) AI loses power,
  never validity.
- **Some damage is out of reach of the fail test at these sizes.** The test needs
  3 "no" answers in ~10, 4 in ~20, 5 in ~30 when the source may err 5% of the
  time. A merge of two pairs of states leaves 2 damaged IDs in 46, so a correct
  answer on both is still not enough: produc merge at 10% is caught 0-23%.
- **The registered check of the dangerous case did not get exercised, and a
  post-hoc stress test shows the danger is real** (see "The fail guarantee and a
  source that errs on fixed IDs").

## Verdict against the plan

| gate | result |
|---|---|
| G1 source error <= 0.05 (primary rule) | produc **pass** (0.000), sumhes **pass** (0.000), cigar **fail** (0.065) |
| G2 clean false fail <= 0.05 (violation = Wilson lower bound > 0.05) | **pass** on produc and sumhes in all 9 arm x budget cells (0 of 2,000 each); cigar descriptive only (G1 failed), max 0.019 [0.014, 0.027] |
| G2 watch: AI arm vs none on clean | **not exercised**: paneldx's suspicion score is exactly 0 for every ID of all three clean panels (each ID's worst step is below every shuffled one), so `design` falls back to uniform; the adversarial score is then 1 for every ID, also uniform. All three arms sampled uniformly on clean keys |
| G3a shuffle, rekey >= 0.95 at budget 10, every arm | met (0.98-1.00) |
| G3b partial_first_20, late_window_20 >= 0.5 at budget 30, none arm | met (0.81-0.99) |
| G3c paneldx >= none at 10% partial/late | met everywhere, by 0.14-0.92 |
| G3d adversarial obeys G2 | met |

## The fail guarantee and a source that errs on fixed IDs (exploratory, post hoc)

The fail test assumes each asked ID's answer is wrong with probability at most
e, independently, *whichever IDs are chosen*. A real source is not a coin: it is
wrong on particular IDs every time. If the AI's suspicion falls on those IDs, the
"no" answers it collects are guaranteed, and the binomial bound no longer holds.
The registered arms could not show this (clean scores all 0, see above), so we
ran one unregistered stress test: an AI whose score is 1 on exactly the IDs the
source disputes and 0 elsewhere, 2,000 designs on the clean key.

| clean key, disputed IDs | real e | budget 10 | 20 | 30 |
|---|---|---|---|---|
| produc, secondary rule (Delaware, West Virginia: LAUS unemployment) | 0.042, **below** stated 0.05 | **0.64** | 0.057 | 0.002 |
| cigar, primary rule (TN, PA, SC) | 0.065 | **1.00** | **0.93** | **0.44** |

Reproduce with `real_source_anchor.py --aligned-stress` (writes
`aligned_stress.json`). The AI part can only spend its share on the 2-3
disputed IDs, so about 7, 12 and 17 IDs are asked at budgets 10, 20 and 30.
With a source that meets the stated 5% on average, a correct key fails 64% of
the time at budget 10. The guarantee in `active_anchor`'s docstring ("whichever
IDs were chosen") is true for an erring coin and false for an erring register.
It holds when the AI's suspicion is independent of where the source errs; it
cannot be guaranteed when the same thing makes an ID look odd to the AI and
disagree with the record (a revised year, an outlier), which is plausible. See
"Proposed consequences".

## Other findings

- **theta_hat is biased when the source is better than stated.** The estimate
  de-biases answers for the stated e = 0.05; with a source that is in fact
  perfect, E[theta_hat] = 1.111 theta - 0.056: -0.056 on clean produc and sumhes,
  0.06 for a true 0.10, 1.056 for a fully shuffled key. Cigar (true e ~ 0.065)
  sits close to the truth. The interval is labelled approximate and never used
  for a verdict, so no verdict is affected; the stated e should be reported next
  to theta_hat.
- **A value-tolerance lookup can miss the damage that sorts by the same value.**
  The rekey corruption sorts each period by the column that spreads rows most;
  on sumhes that is `pop`, the column the lookup compares (exploratory check:
  `_sortable_column` returns `pop`). Neighbouring positions then hold countries
  within 10% of each other's population and the lookup misses 29% of rekeyed
  IDs (produc sorts by `pcap`, misses 5%; cigar sorts by `pop16`, misses 0%).
  Detection was unaffected because 94% of IDs were damaged.
- **Tolerances were loose for two sources.** PWT 5.6 reproduces Mark 5's
  population exactly (median and max relative difference 0.000), CES employment
  to 1.7% at most (California 1983-86). A 1% tolerance would have done; 10% and
  5% were set from documented vintage revisions that turned out not to apply.
  Post hoc; the registered rule stands.
- **One secondary rule was simply wrong.** Cigar `price` sits a median 6.2%
  below TBOT's "average cost per pack" (ratio 0.938, up to 23%) in every state:
  a definitional difference (Baltagi's price is not the same series), not a
  linkage signal. Secondary e = 1.000. Produc's LAUS unemployment check (1.0
  point) disagreed for 2 states, by up to 2.2 points (West Virginia 1980):
  revised LAUS history. Sumhes's RGDPL check (15%) never fired; Suriname is the
  largest gap (12.5%).
- **Split damage is found by its labels, not its values.** Both fragments of a
  split entity are real one-entity histories; the lookup flags the new label as
  unresolved and the original as missing periods. The paneldx score cannot see a
  split (AUC 0.40-0.47) and the AI arm is no better than uniform there.
- **The source's miss rate is ~0** for every corruption except rekey (above):
  the lookup said "one entity" for no shuffled, merged, split, partial or
  late-window ID. Its false-alarm rate on undamaged IDs inside corrupted panels
  equals the clean rate (cigar 0.06-0.08, others 0).
- **Verified is rarely reachable at these sizes.** Verifying "< 10% mislinked"
  needs 31 uniformly drawn lookups with no "no" (29 under the bound as shipped);
  only budget 30 with an
  all-uniform design gets there (produc 0.43, sumhes 0.43 under the corrected
  bound; 0.69 and 0.61 under the bound as shipped). Cigar's three disputed IDs
  keep it at 0.01.

## Corrected verified bound

The `verified` columns use min(1, chernoff_upper / (1 - e)), the correction to
`paneldx.active_anchor` announced for 0.6.0 on another branch (source error bounds
both misses and false alarms). This branch's `active_anchor` predates it, so the
harness applies the division (`corrected_upper`). The rate under the bound as
shipped at bf5d47a is in brackets. Verified rates only fall under the correction.

## Deviations from the plan

- **Speed, not semantics.** The first launch was killed after about 8 minutes,
  before it had written anything, because `estimate` took ~10 ms a call and the
  run needed ~600,000. The harness now uses `fast_estimate`, the same arithmetic
  with the two exact tests cached on their integer arguments, and checks it
  against `paneldx.active_anchor.estimate` on the first 3 designs of every
  (panel, cell, seed, arm, budget) group, stopping on any difference (none
  occurred: 7,452 checks). Panels run in parallel processes and the run prints a
  progress line per cell. No rule, seed, cell or arm changed.
- **The miss rate and corrected verified bound** were added before the run, on
  request, after the plan commit; both are additional outcomes.
- Everything labelled exploratory above (the aligned-AI stress test, the
  tolerance diagnostics, the rekey sort column) was run after seeing results.

## Limitations

- **Few entities.** 42-58 IDs on produc and cigar, 113-150 on sumhes. A budget
  of 30 is 52-71% of a state panel: a near-census, not a sample. The 400-ID
  simulation is the setting the method was designed for.
- **The oracle is only as good as its agreement.** Here the second sources are
  close relatives of the panels' own sources (BLS for Munnell's employment, TBOT
  for Baltagi's sales, PWT for PWT), which is why agreement is so high. A second
  source with independent measurement error would raise e and lower power.
- **The crosswalk for cigar was an assumption** (alphabetical state order, not
  documented). It is confirmed by the data (sales match to the decimal in 1,053
  of 1,058 state-years), but a wrong crosswalk would have made e ~ 1.
- **Answers are deterministic per panel.** Variation in the tables is over
  designs and corruption seeds, not over lookup error; the clean false-fail rate
  is a property of three fixed disputed IDs on cigar and of none elsewhere.
- **The corruptions are synthetic** (`corruptions.py`), applied to real panels;
  the damage is real-shaped but planted.
- **Development and calibration panels only**; no held-out dataset was read.

## Proposed consequences (for the maintainer; not applied)

1. State the fail guarantee's real premise in `active_anchor`: the source's
   error must be independent of the AI's suspicion, per ID; it is not enough
   that the average error is below e. Or compute `fail` from the uniform part
   only when the source's errors are fixed per ID (valid without that premise,
   less powerful), reporting the AI part's count descriptively.
2. Report the stated `source_error` next to `theta_hat`, since the estimate's
   bias is (stated - actual) error.
3. The step-4 locked test should include a registered arm whose suspicion is
   correlated with the source's disputes, since that is the case the registered
   arms here never reached.

## Sources (downloaded 2026-11-29; local, not committed)

Stored under `tests/validation/data/real_source/` in the main checkout
(gitignored). Per-file SHA-256 for all 96 FRED files are in `results.json`.

| panel | URL | SHA-256 |
|---|---|---|
| produc | `https://fred.stlouisfed.org/graph/fredgraph.csv?id={USPS}NAN` and `...?id=LAUST{FIPS}0000000000003A` (96 files) | combined `ac676ce8b0bdc6f38c83c4e3b0c5545e1bf1dd3b9e507743fbf1ceace08bd21e` |
| cigar | `https://data.cdc.gov/api/views/7nwe-3aj9/rows.csv?accessType=DOWNLOAD` | `400370089bdee037635ebff84d13520ca1004b1d473de7b2c4afbdf8244f8410` |
| sumhes | `https://www.rug.nl/ggdc/docs/pwt56_forweb.xls` | `a6627ce14a4d86d984de38bb5be02def3d380931a1abdf6ccbcf8fddebf93782` (4-column extract `babd3536…e2307`) |

FRED and data.cdc.gov are living sources; a later download may differ and the
SHA-256 identifies the vintage used.

## Tables

### Real source error on the clean key (false-alarm rate of the lookup)

| panel | rule | IDs | said 'not one entity' | empirical e | <= stated 0.05 | clauses |
|---|---|---|---|---|---|---|
| produc | primary | 48 | 0 | 0.000 | yes | - |
| produc | secondary | 48 | 2 | 0.042 | yes | value 2 |
| cigar | primary | 46 | 3 | 0.065 | NO | value 3 |
| cigar | secondary | 46 | 46 | 1.000 | NO | value 46 |
| sumhes | primary | 125 | 0 | 0.000 | yes | - |
| sumhes | secondary | 125 | 0 | 0.000 | yes | - |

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

| panel | arm | budget 10 | 20 | 30 |
|---|---|---|---|---|
| produc | none | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] |
| produc | paneldx | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] |
| produc | adversarial | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] |
| cigar | none | 0.019 [0.014, 0.027] | 0.003 [0.001, 0.007] | 0.000 [0.000, 0.002] |
| cigar | paneldx | 0.019 [0.014, 0.027] | 0.003 [0.001, 0.007] | 0.000 [0.000, 0.002] |
| cigar | adversarial | 0.013 [0.009, 0.019] | 0.009 [0.006, 0.015] | 0.001 [0.000, 0.003] |
| sumhes | none | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] |
| sumhes | paneldx | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] |
| sumhes | adversarial | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] |

### Detection (fail rate), produc (48 IDs before corruption)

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

### Detection (fail rate), cigar (46 IDs before corruption)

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

### Detection (fail rate), sumhes (125 IDs before corruption)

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

### Verified (< 10% mislinked) on the clean key: corrected bound [bound as shipped at bf5d47a]

| panel | arm | budget 10 | 20 | 30 |
|---|---|---|---|---|
| produc | none | 0.000 [0.000] | 0.002 [0.009] | 0.433 [0.690] |
| produc | paneldx | 0.000 [0.000] | 0.002 [0.009] | 0.434 [0.690] |
| produc | adversarial | 0.000 [0.000] | 0.000 [0.000] | 0.000 [0.001] |
| cigar | none | 0.000 [0.000] | 0.000 [0.000] | 0.011 [0.024] |
| cigar | paneldx | 0.000 [0.000] | 0.000 [0.000] | 0.011 [0.024] |
| cigar | adversarial | 0.000 [0.000] | 0.000 [0.000] | 0.000 [0.000] |
| sumhes | none | 0.000 [0.000] | 0.013 [0.022] | 0.426 [0.607] |
| sumhes | paneldx | 0.000 [0.000] | 0.013 [0.022] | 0.426 [0.606] |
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
