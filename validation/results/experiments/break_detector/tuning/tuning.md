# Break detector: what was tried on the tuning half

Everything here ran on synthetic panels or on the tuning half of `plan.json`
(grunfeld, produc, emplUK, crime, sumhes, electricity_load,
beijing_air_quality), before the detector was frozen. None of it ran on an
evaluation panel. Runs marked "30%" used 30% of the planned replicates
(`--scale 0.3`); the last ran the full plan. Rates are the plan's pooled
(panel-weighted) means; "switch" is `switch_random` recall over all planted IDs.

## Synthetic panels (60 firms x 20 years, 100 draws, one switch each)

| Setting | Clean panels warned | Switch found |
|---|---|---|
| moment-fitted Pareto tail, no leave-one-out | 0.01 | 0.00 |
| moment-fitted Pareto tail, leave-one-out | 0.08 | 0.72 |
| percentile Pareto tail, no leave-one-out | 0.04 | 0.37 |
| percentile tail, no slope removal | 0.01 | 0.15 |
| percentile tail, leave-one-out, alpha 0.05 | 0.06 | 0.71 |
| percentile tail, leave-one-out, alpha 0.02 | 0.04 | 0.70 |
| **percentile tail, leave-one-out, alpha 0.01** | **0.00** | **0.68** |

## Tuning half

| Run | Change | Clean warned | Worst control | Switch |
|---|---|---|---|---|
| first | chi-square null on whole clean panels | electricity 12-39 of 370 IDs and sumhes 14 of 125 flagged | - | - |
| A (30%) | Pareto tail by moments, leave-one-out, alpha 0.05 | 0.214 | macro_half 0.167 | 0.131 |
| C (30%) | percentile tail, studentised, no leave-one-out | 0.167 (beijing 0.83) | macro_half 0.238 | 0.079 |
| D (30%) | C + at least 20 IDs + leave-one-out | 0.095 | macro_half 0.143 | 0.155 |
| F (30%) | C + at least 20 IDs | 0.048 | gap_4 0.067 | 0.064 |
| G (30%) | D + alpha 0.01 | 0.016 | macro_half 0.095 | 0.107 |
| **H (full)** | G + zeros logged after an offset | **0.012** | **macro_half 0.064** | **0.116** |

H is what was frozen (`freeze.json`); its full summary is `summary_final.json`.

## Decisions taken on this evidence, and why

1. **Positions from robust distances, not ranks.** With 7-10 IDs, ranks are so
   coarse that most dates show no jump at all, and the scale and null collapse
   (grunfeld, first tuning pass).
2. **The null's tail is read from the panel's 90th/95th/99th percentiles** (a
   generalized Pareto by percentiles), not fitted by moments or assumed
   chi-square. A chi-square null flagged dozens of IDs on whole clean panels;
   a moment fit let a break's own dates set the bar (recall 0 on synthetic).
3. **Leave-one-out against the other IDs' dates**, because a break lights up a
   run of neighbouring dates.
4. **Each history studentised by its own step volatility**, because restless
   real entities otherwise dominate the flags.
5. **At least 20 IDs** (the key check's own minimum). Beijing's 12 stations
   warned on 83% of clean sub-panels without it.
6. **alpha 0.01**, because one ID's dates overlap and at 0.05 clean sub-panels
   warned 9.5% of the time.
7. **A non-negative column with zeros is logged after adding its smallest
   positive value**, so electricity's `min_kw` and `variability` are on the
   same footing as its other columns.

## Known weak points carried into the evaluation, unfixed

- `macro_half` at 0.064 on the tuning half, above the 0.05 gate (crime 0.25:
  seven periods leave two candidate dates per ID and three-row windows).
- Recall is low on real panels: 0.116 for a random switch, 0.029 for any kind with three
  IDs broken at once; zero on electricity_load, whose clean meters already jump
  as far as a planted switch does.
- Date accuracy on produc is 45% exact, 58% within one period.
