# Anchor targeting: results

Plan: plan.json (committed before the run). 583 cases, 100 designs per case, arm, budget and rule; 776.1 s wall.

## In plain words (written by hand after the run; everything below it is generated)

- **Validity holds.** Under the default fail test no arm failed a correct key
  more than alpha allows: at most 0.044 on clean keys and 0.043 when the
  source's false alarms sat exactly on the IDs the 0.7.0 suspicion ranked
  highest (aligned_clean), over 6 panels x 4 budgets x 3 arms. The 30
  violations are all the secondary `independent_errors=True` rule on
  aligned_clean (up to 1.00 on electricity_load), the known way that rule
  breaks; they are the same for v060 and v070.
- **The break scan rarely changes the design.** It flagged an ID in 36 of 583
  cases (every flag on a damaged ID; none on a clean case), so v070 equals
  v060 in 547 cases by construction (common random numbers).
- **Where it does change it, power falls under the default test.** In the 17
  damaged cases where the scan flagged and the contamination fit did not,
  0.6.0 drew a uniform design and 0.7.0 a targeted one: fails per 100 designs
  fell from 10.6 to 5.9 at budget 10, 22.5 to 11.9 at 20, 30.4 to 10.8 at 30
  and 51.1 to 20.7 at 60. The scan names one to three IDs; the default test
  counts targeted answers only once all `different` answers exceed what a
  source wrong on 5% of all N IDs could give (7 on 50 IDs, 17 on 200), which a
  handful of flagged IDs cannot reach, while targeting halves the uniform part
  and adds a Bonferroni factor. Where both fired (19 cases) v070 matched v060.
- **Decision (plan.json): opt-in recommended.** H (no harm, power) fails on
  switch_near_10 (pooled 0.46 -> 0.42 at budget 30, 0.74 -> 0.68 at 60; emplUK
  0.80 -> 0.67 and synth_50 0.79 -> 0.63 at 60) and B (benefit) fails: mean
  gain over the dated break cells -0.012, bootstrap 95% interval -0.018 to
  -0.006. H (verified) passes: no clean case was flagged, so the verified rate
  is unchanged. Nothing in paneldx was changed by this experiment.
- **Under the independent-errors rule (exploratory) it helps.** In the 17
  scan-only cases fails per 100 rose from 12.4 to 63.9 at budget 10 and 35.8 to
  54.8 at 30; pooled switch_random_3 power rose from 0.09 to 0.19 at budget 10.
  That rule is valid only when the source's errors are random slips.
- **Runtime.** The scan adds a median 0.1-1.3 s to validate_key per case
  (online_retail_ii, ~2,760 IDs: 14.1 -> 15.4 s).
- **Not this experiment's question, but visible in it:** under the default
  test, 0.6.0's contamination targeting is itself often below uniform, e.g.
  electricity_load at budget 30 (0.49 -> 0.18 for switch_random_10) where N is
  about 295 and the all-lookups threshold is 24.
- **Run.** One local run, 7 processes, 776 s wall (about 90 CPU-minutes), on
  the harness committed with these results (the simulation code unchanged; the
  tables, the split of the validity list by rule and the cases.csv file were
  added after the run and re-merged from the same rows). No Kaggle run is needed.

## Decision (plan.json `decision`)

```json
{
 "V_validity": {
  "passed": true,
  "violations_default_rule": [],
  "secondary_independent_rule_violations": 30,
  "secondary_note": "independent_errors=True on aligned_clean, the known way it breaks"
 },
 "H_no_harm_power": {
  "passed": false,
  "pooled": [
   {
    "cell": "switch_near_10",
    "budget": 30,
    "v060": 0.46411111111111114,
    "v070": 0.4206111111111111
   },
   {
    "cell": "switch_near_10",
    "budget": 60,
    "v060": 0.7437777777777778,
    "v070": 0.6819444444444445
   }
  ],
  "panel": [
   {
    "panel": "emplUK",
    "cell": "switch_near_10",
    "budget": 60,
    "v060": 0.798,
    "v070": 0.67
   },
   {
    "panel": "synth_50",
    "cell": "switch_near_10",
    "budget": 60,
    "v060": 0.787,
    "v070": 0.634
   }
  ]
 },
 "H_no_harm_verified": {
  "passed": true,
  "failures": []
 },
 "B_benefit": {
  "passed": false,
  "mean_gain": -0.011562500000000003,
  "ci95": [
   -0.017969791666666665,
   -0.005885156250000002
  ]
 },
 "default_on_kept": false
}
```

## Cases, scores and runtime per panel

| panel | cases | median IDs | v060 had scores | v070 had scores | break flags (on damaged IDs) | validate_key s, no scan / scan (median) | contamination identical |
|---|---|---|---|---|---|---|---|
| electricity_load | 110 | 295 | 0.88 | 0.88 | 2 (2) | 3.09 / 4.02 | True |
| emplUK | 110 | 112 | 0.59 | 0.65 | 16 (16) | 1.13 / 1.27 | True |
| online_retail_ii | 33 | 2758 | 0.82 | 0.82 | 0 (0) | 14.06 / 15.36 | True |
| produc | 110 | 38 | 0.36 | 0.37 | 6 (6) | 1.20 / 1.43 | True |
| synth_200 | 110 | 200 | 0.55 | 0.58 | 12 (12) | 2.10 / 2.41 | True |
| synth_50 | 110 | 50 | 0.37 | 0.43 | 8 (8) | 0.95 / 1.11 | True |

## Where the arms differ: damaged cases by what the break scan did

Mean fails per 100 designs (uniform / v060 / v070). 'scan only': the scan flagged and the contamination fit did not, so v060 is uniform and v070 targets.

| rule | cases (kind) | budget 10 | budget 20 | budget 30 | budget 60 |
|---|---|---|---|---|---|
| default | 494 (no scan flag) | 29.3 / 27.9 / 27.9 | 44.4 / 42.9 / 42.9 | 54.2 / 49.2 / 49.2 | 75.8 / 69.9 / 69.9 |
| default | 19 (scan and fit) | 25.5 / 21.8 / 21.9 | 40.5 / 38.4 / 38.4 | 49.0 / 51.2 / 51.6 | 70.9 / 65.1 / 65.1 |
| default | 17 (scan only) | 10.6 / 10.6 / 5.9 | 22.5 / 22.5 / 11.9 | 30.4 / 30.4 / 10.8 | 51.1 / 51.1 / 20.7 |
| independent | 494 (no scan flag) | 32.2 / 57.4 / 57.4 | 47.3 / 66.2 / 66.2 | 59.7 / 72.3 / 72.3 | 76.3 / 80.3 / 80.3 |
| independent | 19 (scan and fit) | 29.2 / 85.2 / 94.4 | 42.6 / 82.9 / 89.5 | 54.6 / 82.0 / 86.9 | 71.5 / 79.0 / 81.7 |
| independent | 17 (scan only) | 12.4 / 12.4 / 63.9 | 24.5 / 24.5 / 55.7 | 35.8 / 35.8 / 54.8 | 51.2 / 51.2 / 53.6 |

## False fail on correct keys (must be <= 0.05)

- default rule: max over panel x arm x budget = clean 0.044, aligned 0.043; violations (rate > 0.05 with binomial p < 0.001): 0
- independent rule: max over panel x arm x budget = clean 0.044, aligned 1.000; violations (rate > 0.05 with binomial p < 0.001): 30

## Power (fail rate on damaged keys), default rule


### Pooled over all six panels

uniform / v060 / v070 at each budget.

| cell | budget 10 | budget 20 | budget 30 | budget 60 |
|---|---|---|---|---|
| aligned_clean | 0.01 / 0.01 / 0.01 | 0.01 / 0.01 / 0.01 | 0.01 / 0.01 / 0.01 | 0.01 / 0.01 / 0.01 |
| clean | 0.02 / 0.02 / 0.02 | 0.02 / 0.02 / 0.02 | 0.02 / 0.02 / 0.02 | 0.03 / 0.03 / 0.03 |
| entity_merge_10 | 0.07 / 0.07 / 0.07 | 0.13 / 0.13 / 0.13 | 0.16 / 0.16 / 0.16 | 0.34 / 0.34 / 0.34 |
| late_window_10 | 0.15 / 0.11 / 0.11 | 0.30 / 0.23 / 0.23 | 0.40 / 0.32 / 0.33 | 0.75 / 0.65 / 0.65 |
| late_window_20 | 0.40 / 0.38 / 0.38 | 0.68 / 0.71 / 0.71 | 0.85 / 0.81 / 0.81 | 0.99 / 0.97 / 0.97 |
| merge_break_10 | 0.22 / 0.22 / 0.21 | 0.40 / 0.38 / 0.38 | 0.53 / 0.51 / 0.50 | 0.83 / 0.75 / 0.74 |
| partial_10 | 0.16 / 0.12 / 0.12 | 0.29 / 0.24 / 0.24 | 0.40 / 0.37 / 0.37 | 0.77 / 0.66 / 0.66 |
| partial_20 | 0.41 / 0.39 / 0.39 | 0.72 / 0.75 / 0.75 | 0.86 / 0.83 / 0.83 | 0.99 / 0.98 / 0.98 |
| shuffle | 1.00 / 0.99 / 0.99 | 1.00 / 1.00 / 1.00 | 1.00 / 1.00 / 1.00 | 1.00 / 1.00 / 1.00 |
| switch_near_10 | 0.21 / 0.21 / 0.20 | 0.41 / 0.40 / 0.37 | 0.54 / 0.46 / 0.42 | 0.83 / 0.74 / 0.68 |
| switch_random_10 | 0.22 / 0.22 / 0.22 | 0.40 / 0.37 / 0.37 | 0.54 / 0.43 / 0.43 | 0.83 / 0.73 / 0.73 |
| switch_random_3 | 0.05 / 0.05 / 0.05 | 0.08 / 0.08 / 0.08 | 0.10 / 0.09 / 0.08 | 0.18 / 0.17 / 0.16 |

### Pooled over the real development panels

uniform / v060 / v070 at each budget.

| cell | budget 10 | budget 20 | budget 30 | budget 60 |
|---|---|---|---|---|
| aligned_clean | 0.01 / 0.01 / 0.01 | 0.02 / 0.01 / 0.01 | 0.01 / 0.01 / 0.01 | 0.02 / 0.02 / 0.02 |
| clean | 0.02 / 0.02 / 0.02 | 0.02 / 0.02 / 0.02 | 0.02 / 0.02 / 0.02 | 0.03 / 0.03 / 0.03 |
| entity_merge_10 | 0.08 / 0.08 / 0.08 | 0.15 / 0.15 / 0.15 | 0.17 / 0.17 / 0.17 | 0.37 / 0.37 / 0.37 |
| late_window_10 | 0.15 / 0.12 / 0.12 | 0.30 / 0.25 / 0.25 | 0.39 / 0.33 / 0.34 | 0.72 / 0.61 / 0.61 |
| late_window_20 | 0.39 / 0.39 / 0.39 | 0.68 / 0.72 / 0.72 | 0.84 / 0.80 / 0.80 | 0.98 / 0.96 / 0.96 |
| merge_break_10 | 0.24 / 0.24 / 0.24 | 0.43 / 0.42 / 0.42 | 0.55 / 0.56 / 0.56 | 0.84 / 0.77 / 0.77 |
| partial_10 | 0.17 / 0.14 / 0.14 | 0.29 / 0.26 / 0.26 | 0.41 / 0.40 / 0.40 | 0.75 / 0.62 / 0.62 |
| partial_20 | 0.41 / 0.41 / 0.41 | 0.73 / 0.77 / 0.77 | 0.86 / 0.83 / 0.83 | 0.99 / 0.97 / 0.97 |
| shuffle | 1.00 / 0.99 / 0.99 | 1.00 / 1.00 / 1.00 | 1.00 / 1.00 / 1.00 | 1.00 / 1.00 / 1.00 |
| switch_near_10 | 0.22 / 0.22 / 0.22 | 0.44 / 0.44 / 0.41 | 0.58 / 0.49 / 0.45 | 0.84 / 0.74 / 0.70 |
| switch_random_10 | 0.23 / 0.23 / 0.23 | 0.41 / 0.38 / 0.38 | 0.57 / 0.43 / 0.43 | 0.84 / 0.71 / 0.71 |
| switch_random_3 | 0.05 / 0.05 / 0.05 | 0.08 / 0.08 / 0.08 | 0.09 / 0.08 / 0.08 | 0.17 / 0.16 / 0.15 |

### Pooled over the synthetic panels

uniform / v060 / v070 at each budget.

| cell | budget 10 | budget 20 | budget 30 | budget 60 |
|---|---|---|---|---|
| aligned_clean | 0.00 / 0.00 / 0.00 | 0.00 / 0.00 / 0.00 | 0.00 / 0.00 / 0.00 | 0.01 / 0.01 / 0.01 |
| clean | 0.01 / 0.01 / 0.01 | 0.03 / 0.02 / 0.02 | 0.02 / 0.02 / 0.02 | 0.04 / 0.03 / 0.03 |
| entity_merge_10 | 0.06 / 0.06 / 0.06 | 0.10 / 0.10 / 0.10 | 0.12 / 0.12 / 0.12 | 0.28 / 0.28 / 0.28 |
| late_window_10 | 0.16 / 0.10 / 0.10 | 0.31 / 0.18 / 0.18 | 0.41 / 0.31 / 0.31 | 0.80 / 0.75 / 0.75 |
| late_window_20 | 0.42 / 0.36 / 0.36 | 0.69 / 0.70 / 0.70 | 0.87 / 0.83 / 0.83 | 1.00 / 1.00 / 1.00 |
| merge_break_10 | 0.17 / 0.17 / 0.16 | 0.35 / 0.30 / 0.30 | 0.48 / 0.40 / 0.38 | 0.81 / 0.71 / 0.69 |
| partial_10 | 0.15 / 0.09 / 0.09 | 0.28 / 0.19 / 0.19 | 0.39 / 0.30 / 0.30 | 0.81 / 0.73 / 0.73 |
| partial_20 | 0.43 / 0.36 / 0.36 | 0.71 / 0.71 / 0.71 | 0.87 / 0.84 / 0.84 | 1.00 / 1.00 / 1.00 |
| shuffle | 1.00 / 0.99 / 0.99 | 1.00 / 1.00 / 1.00 | 1.00 / 1.00 / 1.00 | 1.00 / 1.00 / 1.00 |
| switch_near_10 | 0.18 / 0.18 / 0.16 | 0.35 / 0.33 / 0.29 | 0.46 / 0.42 / 0.36 | 0.80 / 0.75 / 0.66 |
| switch_random_10 | 0.21 / 0.21 / 0.21 | 0.37 / 0.34 / 0.34 | 0.49 / 0.45 / 0.45 | 0.82 / 0.77 / 0.77 |
| switch_random_3 | 0.05 / 0.05 / 0.05 | 0.09 / 0.09 / 0.09 | 0.11 / 0.10 / 0.09 | 0.21 / 0.21 / 0.17 |

### produc

uniform / v060 / v070 at each budget.

| cell | budget 10 | budget 20 | budget 30 | budget 60 |
|---|---|---|---|---|
| aligned_clean | 0.00 / 0.00 / 0.00 | 0.00 / 0.00 / 0.00 | 0.00 / 0.00 / 0.00 | 0.00 / 0.00 / 0.00 |
| clean | 0.02 / 0.02 / 0.02 | 0.02 / 0.02 / 0.02 | 0.02 / 0.02 / 0.02 | 0.04 / 0.04 / 0.04 |
| entity_merge_10 | 0.05 / 0.05 / 0.05 | 0.12 / 0.12 / 0.12 | 0.12 / 0.12 / 0.12 | 0.24 / 0.24 / 0.24 |
| late_window_10 | 0.17 / 0.07 / 0.07 | 0.32 / 0.24 / 0.24 | 0.43 / 0.32 / 0.32 | 0.79 / 0.47 / 0.47 |
| late_window_20 | 0.45 / 0.43 / 0.43 | 0.78 / 1.00 / 1.00 | 0.96 / 1.00 / 1.00 | 1.00 / 1.00 / 1.00 |
| merge_break_10 | 0.18 / 0.18 / 0.18 | 0.38 / 0.38 / 0.38 | 0.53 / 0.53 / 0.53 | 0.71 / 0.71 / 0.71 |
| partial_10 | 0.17 / 0.05 / 0.05 | 0.32 / 0.23 / 0.23 | 0.43 / 0.32 / 0.32 | 0.76 / 0.42 / 0.42 |
| partial_20 | 0.46 / 0.47 / 0.47 | 0.78 / 1.00 / 1.00 | 0.95 / 1.00 / 1.00 | 1.00 / 1.00 / 1.00 |
| shuffle | 1.00 / 0.99 / 0.99 | 1.00 / 1.00 / 1.00 | 1.00 / 1.00 / 1.00 | 1.00 / 1.00 / 1.00 |
| switch_near_10 | 0.22 / 0.22 / 0.20 | 0.39 / 0.39 / 0.36 | 0.54 / 0.54 / 0.49 | 0.71 / 0.71 / 0.66 |
| switch_random_10 | 0.18 / 0.18 / 0.18 | 0.37 / 0.37 / 0.37 | 0.55 / 0.55 / 0.55 | 0.74 / 0.74 / 0.74 |
| switch_random_3 | 0.12 / 0.12 / 0.12 | 0.20 / 0.20 / 0.20 | 0.27 / 0.27 / 0.27 | 0.44 / 0.44 / 0.44 |

### emplUK

uniform / v060 / v070 at each budget.

| cell | budget 10 | budget 20 | budget 30 | budget 60 |
|---|---|---|---|---|
| aligned_clean | 0.01 / 0.01 / 0.01 | 0.02 / 0.01 / 0.01 | 0.01 / 0.00 / 0.00 | 0.00 / 0.00 / 0.00 |
| clean | 0.02 / 0.02 / 0.02 | 0.02 / 0.02 / 0.02 | 0.02 / 0.01 / 0.01 | 0.04 / 0.04 / 0.04 |
| entity_merge_10 | 0.06 / 0.06 / 0.06 | 0.11 / 0.11 / 0.11 | 0.11 / 0.11 / 0.11 | 0.30 / 0.30 / 0.30 |
| late_window_10 | 0.14 / 0.14 / 0.14 | 0.29 / 0.20 / 0.20 | 0.40 / 0.53 / 0.54 | 0.77 / 0.91 / 0.91 |
| late_window_20 | 0.38 / 0.38 / 0.38 | 0.66 / 0.59 / 0.58 | 0.83 / 0.97 / 0.97 | 0.99 / 1.00 / 1.00 |
| merge_break_10 | 0.19 / 0.19 / 0.19 | 0.36 / 0.33 / 0.33 | 0.45 / 0.77 / 0.77 | 0.84 / 0.93 / 0.93 |
| partial_10 | 0.17 / 0.17 / 0.17 | 0.30 / 0.28 / 0.27 | 0.38 / 0.73 / 0.73 | 0.77 / 0.92 / 0.92 |
| partial_20 | 0.36 / 0.36 / 0.36 | 0.69 / 0.65 / 0.65 | 0.82 / 0.98 / 0.98 | 0.99 / 1.00 / 1.00 |
| shuffle | 1.00 / 1.00 / 1.00 | 1.00 / 1.00 / 1.00 | 1.00 / 1.00 / 1.00 | 1.00 / 1.00 / 1.00 |
| switch_near_10 | 0.16 / 0.16 / 0.16 | 0.34 / 0.33 / 0.27 | 0.51 / 0.44 / 0.35 | 0.88 / 0.80 / 0.67 |
| switch_random_10 | 0.17 / 0.17 / 0.17 | 0.33 / 0.21 / 0.21 | 0.48 / 0.22 / 0.22 | 0.87 / 0.70 / 0.70 |
| switch_random_3 | 0.04 / 0.04 / 0.04 | 0.05 / 0.05 / 0.05 | 0.06 / 0.04 / 0.03 | 0.15 / 0.12 / 0.11 |

### electricity_load

uniform / v060 / v070 at each budget.

| cell | budget 10 | budget 20 | budget 30 | budget 60 |
|---|---|---|---|---|
| aligned_clean | 0.01 / 0.01 / 0.01 | 0.01 / 0.01 / 0.01 | 0.01 / 0.01 / 0.01 | 0.03 / 0.02 / 0.02 |
| clean | 0.02 / 0.02 / 0.02 | 0.01 / 0.01 / 0.01 | 0.02 / 0.01 / 0.01 | 0.03 / 0.02 / 0.02 |
| entity_merge_10 | 0.10 / 0.10 / 0.10 | 0.14 / 0.14 / 0.14 | 0.15 / 0.15 / 0.15 | 0.36 / 0.36 / 0.36 |
| late_window_10 | 0.15 / 0.15 / 0.15 | 0.33 / 0.33 / 0.33 | 0.44 / 0.18 / 0.18 | 0.74 / 0.44 / 0.44 |
| late_window_20 | 0.43 / 0.43 / 0.43 | 0.69 / 0.69 / 0.69 | 0.84 / 0.48 / 0.48 | 0.99 / 0.89 / 0.89 |
| merge_break_10 | 0.20 / 0.20 / 0.20 | 0.38 / 0.38 / 0.38 | 0.46 / 0.19 / 0.19 | 0.83 / 0.48 / 0.48 |
| partial_10 | 0.17 / 0.17 / 0.17 | 0.30 / 0.30 / 0.30 | 0.45 / 0.16 / 0.16 | 0.79 / 0.45 / 0.45 |
| partial_20 | 0.40 / 0.40 / 0.40 | 0.69 / 0.69 / 0.69 | 0.85 / 0.49 / 0.49 | 0.98 / 0.90 / 0.90 |
| shuffle | 1.00 / 1.00 / 1.00 | 1.00 / 1.00 / 1.00 | 1.00 / 1.00 / 1.00 | 1.00 / 1.00 / 1.00 |
| switch_near_10 | 0.18 / 0.18 / 0.18 | 0.38 / 0.38 / 0.38 | 0.51 / 0.20 / 0.20 | 0.81 / 0.48 / 0.48 |
| switch_random_10 | 0.21 / 0.21 / 0.21 | 0.36 / 0.36 / 0.36 | 0.49 / 0.18 / 0.18 | 0.81 / 0.46 / 0.46 |
| switch_random_3 | 0.02 / 0.02 / 0.02 | 0.03 / 0.03 / 0.03 | 0.04 / 0.02 / 0.02 | 0.06 / 0.04 / 0.04 |

### online_retail_ii

uniform / v060 / v070 at each budget.

| cell | budget 10 | budget 20 | budget 30 | budget 60 |
|---|---|---|---|---|
| aligned_clean | 0.01 / 0.01 / 0.01 | 0.03 / 0.03 / 0.03 | 0.01 / 0.01 / 0.01 | 0.04 / 0.04 / 0.04 |
| clean | 0.01 / 0.01 / 0.01 | 0.02 / 0.02 / 0.02 | 0.02 / 0.02 / 0.02 | 0.01 / 0.01 / 0.01 |
| entity_merge_10 | 0.12 / 0.12 / 0.12 | 0.21 / 0.21 / 0.21 | 0.31 / 0.31 / 0.31 | 0.57 / 0.57 / 0.57 |
| late_window_10 | 0.14 / 0.14 / 0.14 | 0.25 / 0.25 / 0.25 | 0.30 / 0.30 / 0.30 | 0.60 / 0.60 / 0.60 |
| late_window_20 | 0.31 / 0.31 / 0.31 | 0.60 / 0.60 / 0.60 | 0.74 / 0.74 / 0.74 | 0.95 / 0.95 / 0.95 |
| merge_break_10 | 0.39 / 0.39 / 0.39 | 0.59 / 0.59 / 0.59 | 0.77 / 0.77 / 0.77 | 0.97 / 0.97 / 0.97 |
| partial_10 | 0.17 / 0.17 / 0.17 | 0.25 / 0.25 / 0.25 | 0.38 / 0.38 / 0.38 | 0.70 / 0.70 / 0.70 |
| partial_20 | 0.41 / 0.41 / 0.41 | 0.74 / 0.74 / 0.74 | 0.83 / 0.83 / 0.83 | 0.99 / 0.99 / 0.99 |
| shuffle | 1.00 / 1.00 / 1.00 | 1.00 / 1.00 / 1.00 | 1.00 / 1.00 / 1.00 | 1.00 / 1.00 / 1.00 |
| switch_near_10 | 0.34 / 0.34 / 0.34 | 0.64 / 0.64 / 0.64 | 0.77 / 0.77 / 0.77 | 0.97 / 0.97 / 0.97 |
| switch_random_10 | 0.35 / 0.35 / 0.35 | 0.58 / 0.58 / 0.58 | 0.75 / 0.75 / 0.75 | 0.96 / 0.96 / 0.96 |
| switch_random_3 | 0.01 / 0.01 / 0.01 | 0.03 / 0.03 / 0.03 | 0.01 / 0.01 / 0.01 | 0.03 / 0.03 / 0.03 |

### synth_50

uniform / v060 / v070 at each budget.

| cell | budget 10 | budget 20 | budget 30 | budget 60 |
|---|---|---|---|---|
| aligned_clean | 0.00 / 0.00 / 0.00 | 0.00 / 0.00 / 0.00 | 0.00 / 0.00 / 0.00 | 0.00 / 0.00 / 0.00 |
| clean | 0.02 / 0.02 / 0.02 | 0.02 / 0.02 / 0.02 | 0.02 / 0.02 / 0.02 | 0.04 / 0.04 / 0.04 |
| entity_merge_10 | 0.06 / 0.06 / 0.06 | 0.07 / 0.07 / 0.07 | 0.09 / 0.09 / 0.09 | 0.18 / 0.18 / 0.18 |
| late_window_10 | 0.17 / 0.04 / 0.04 | 0.30 / 0.21 / 0.21 | 0.40 / 0.29 / 0.29 | 0.82 / 0.50 / 0.50 |
| late_window_20 | 0.42 / 0.30 / 0.30 | 0.72 / 1.00 / 1.00 | 0.91 / 1.00 / 1.00 | 1.00 / 1.00 / 1.00 |
| merge_break_10 | 0.16 / 0.16 / 0.15 | 0.33 / 0.33 / 0.32 | 0.49 / 0.49 / 0.46 | 0.79 / 0.79 / 0.73 |
| partial_10 | 0.15 / 0.04 / 0.04 | 0.28 / 0.21 / 0.21 | 0.39 / 0.26 / 0.26 | 0.84 / 0.47 / 0.47 |
| partial_20 | 0.44 / 0.32 / 0.32 | 0.72 / 1.00 / 1.00 | 0.90 / 1.00 / 1.00 | 1.00 / 1.00 / 1.00 |
| shuffle | 1.00 / 0.99 / 0.99 | 1.00 / 1.00 / 1.00 | 1.00 / 1.00 / 1.00 | 1.00 / 1.00 / 1.00 |
| switch_near_10 | 0.18 / 0.18 / 0.14 | 0.33 / 0.33 / 0.28 | 0.45 / 0.45 / 0.37 | 0.79 / 0.79 / 0.63 |
| switch_random_10 | 0.20 / 0.20 / 0.20 | 0.37 / 0.37 / 0.37 | 0.51 / 0.51 / 0.51 | 0.81 / 0.81 / 0.81 |
| switch_random_3 | 0.09 / 0.09 / 0.07 | 0.14 / 0.14 / 0.14 | 0.18 / 0.18 / 0.15 | 0.34 / 0.34 / 0.29 |

### synth_200

uniform / v060 / v070 at each budget.

| cell | budget 10 | budget 20 | budget 30 | budget 60 |
|---|---|---|---|---|
| aligned_clean | 0.01 / 0.01 / 0.01 | 0.01 / 0.01 / 0.01 | 0.01 / 0.01 / 0.01 | 0.01 / 0.01 / 0.01 |
| clean | 0.01 / 0.01 / 0.01 | 0.03 / 0.02 / 0.02 | 0.02 / 0.02 / 0.02 | 0.03 / 0.03 / 0.03 |
| entity_merge_10 | 0.06 / 0.06 / 0.06 | 0.14 / 0.14 / 0.14 | 0.15 / 0.15 / 0.15 | 0.37 / 0.37 / 0.37 |
| late_window_10 | 0.15 / 0.15 / 0.15 | 0.32 / 0.16 / 0.16 | 0.42 / 0.32 / 0.32 | 0.78 / 1.00 / 1.00 |
| late_window_20 | 0.41 / 0.41 / 0.41 | 0.66 / 0.39 / 0.39 | 0.83 / 0.67 / 0.67 | 1.00 / 1.00 / 1.00 |
| merge_break_10 | 0.17 / 0.17 / 0.17 | 0.38 / 0.27 / 0.27 | 0.48 / 0.31 / 0.31 | 0.84 / 0.64 / 0.64 |
| partial_10 | 0.15 / 0.15 / 0.15 | 0.29 / 0.17 / 0.17 | 0.40 / 0.35 / 0.35 | 0.78 / 1.00 / 1.00 |
| partial_20 | 0.41 / 0.41 / 0.41 | 0.70 / 0.43 / 0.43 | 0.83 / 0.68 / 0.68 | 0.99 / 1.00 / 1.00 |
| shuffle | 0.99 / 0.99 / 0.99 | 1.00 / 1.00 / 1.00 | 1.00 / 1.00 / 1.00 | 1.00 / 1.00 / 1.00 |
| switch_near_10 | 0.19 / 0.19 / 0.19 | 0.37 / 0.33 / 0.31 | 0.47 / 0.39 / 0.35 | 0.82 / 0.71 / 0.68 |
| switch_random_10 | 0.22 / 0.22 / 0.22 | 0.37 / 0.32 / 0.32 | 0.46 / 0.38 / 0.38 | 0.83 / 0.72 / 0.72 |
| switch_random_3 | 0.02 / 0.02 / 0.02 | 0.04 / 0.04 / 0.04 | 0.05 / 0.03 / 0.02 | 0.08 / 0.07 / 0.05 |

## Verified rate on correct keys, default rule


### Pooled

uniform / v060 / v070 at each budget.

| cell | budget 10 | budget 20 | budget 30 | budget 60 |
|---|---|---|---|---|
| clean | 0.00 / 0.00 / 0.00 | 0.00 / 0.00 / 0.00 | 0.08 / 0.06 / 0.06 | 0.12 / 0.11 / 0.11 |

## Targeted designs (share with any targeted lookup), default rule


### Pooled

uniform / v060 / v070 at each budget.

| cell | budget 10 | budget 20 | budget 30 | budget 60 |
|---|---|---|---|---|
| aligned_clean | 0.00 / 0.00 / 0.00 | 0.00 / 0.10 / 0.10 | 0.00 / 0.27 / 0.27 | 0.00 / 0.27 / 0.27 |
| clean | 0.00 / 0.00 / 0.00 | 0.00 / 0.10 / 0.10 | 0.00 / 0.27 / 0.27 | 0.00 / 0.27 / 0.27 |
| entity_merge_10 | 0.00 / 0.00 / 0.00 | 0.00 / 0.00 / 0.00 | 0.00 / 0.00 / 0.00 | 0.00 / 0.00 / 0.00 |
| late_window_10 | 0.00 / 0.30 / 0.30 | 0.00 / 0.63 / 0.63 | 0.00 / 0.80 / 0.80 | 0.00 / 0.80 / 0.80 |
| late_window_20 | 0.00 / 0.33 / 0.33 | 0.00 / 0.67 / 0.67 | 0.00 / 0.83 / 0.83 | 0.00 / 0.83 / 0.83 |
| merge_break_10 | 0.00 / 0.00 / 0.02 | 0.00 / 0.27 / 0.28 | 0.00 / 0.43 / 0.45 | 0.00 / 0.43 / 0.45 |
| partial_10 | 0.00 / 0.33 / 0.33 | 0.00 / 0.67 / 0.67 | 0.00 / 0.83 / 0.83 | 0.00 / 0.83 / 0.83 |
| partial_20 | 0.00 / 0.33 / 0.33 | 0.00 / 0.67 / 0.67 | 0.00 / 0.83 / 0.83 | 0.00 / 0.83 / 0.83 |
| shuffle | 0.00 / 0.05 / 0.05 | 0.00 / 0.05 / 0.05 | 0.00 / 0.17 / 0.17 | 0.00 / 0.17 / 0.17 |
| switch_near_10 | 0.00 / 0.00 / 0.07 | 0.00 / 0.08 / 0.22 | 0.00 / 0.25 / 0.38 | 0.00 / 0.25 / 0.38 |
| switch_random_10 | 0.00 / 0.00 / 0.00 | 0.00 / 0.18 / 0.18 | 0.00 / 0.35 / 0.35 | 0.00 / 0.35 / 0.35 |
| switch_random_3 | 0.00 / 0.00 / 0.03 | 0.00 / 0.12 / 0.25 | 0.00 / 0.28 / 0.42 | 0.00 / 0.28 / 0.42 |

## Secondary, exploratory: independent-errors rule


### Pooled power and false fail, independent rule

uniform / v060 / v070 at each budget.

| cell | budget 10 | budget 20 | budget 30 | budget 60 |
|---|---|---|---|---|
| aligned_clean | 0.01 / 0.24 / 0.24 | 0.01 / 0.28 / 0.28 | 0.01 / 0.29 / 0.29 | 0.01 / 0.28 / 0.28 |
| clean | 0.02 / 0.02 / 0.02 | 0.02 / 0.02 / 0.02 | 0.03 / 0.03 / 0.03 | 0.03 / 0.03 / 0.03 |
| entity_merge_10 | 0.09 / 0.09 / 0.09 | 0.15 / 0.15 / 0.15 | 0.19 / 0.19 / 0.19 | 0.34 / 0.34 / 0.34 |
| late_window_10 | 0.18 / 0.76 / 0.76 | 0.33 / 0.83 / 0.83 | 0.47 / 0.86 / 0.86 | 0.76 / 0.89 / 0.89 |
| late_window_20 | 0.45 / 0.87 / 0.87 | 0.72 / 0.94 / 0.94 | 0.90 / 0.97 / 0.97 | 0.99 / 1.00 / 1.00 |
| merge_break_10 | 0.25 / 0.39 / 0.39 | 0.44 / 0.58 / 0.58 | 0.61 / 0.72 / 0.72 | 0.84 / 0.88 / 0.88 |
| partial_10 | 0.19 / 0.80 / 0.80 | 0.32 / 0.86 / 0.86 | 0.49 / 0.90 / 0.90 | 0.78 / 0.91 / 0.91 |
| partial_20 | 0.47 / 0.88 / 0.88 | 0.76 / 0.95 / 0.95 | 0.91 / 0.98 / 0.98 | 1.00 / 1.00 / 1.00 |
| shuffle | 1.00 / 1.00 / 1.00 | 1.00 / 1.00 / 1.00 | 1.00 / 1.00 / 1.00 | 1.00 / 1.00 / 1.00 |
| switch_near_10 | 0.24 / 0.25 / 0.32 | 0.45 / 0.44 / 0.48 | 0.61 / 0.60 / 0.62 | 0.84 / 0.84 / 0.83 |
| switch_random_10 | 0.26 / 0.33 / 0.33 | 0.43 / 0.53 / 0.53 | 0.62 / 0.70 / 0.70 | 0.84 / 0.87 / 0.87 |
| switch_random_3 | 0.06 / 0.09 / 0.19 | 0.09 / 0.11 / 0.18 | 0.13 / 0.15 / 0.20 | 0.18 / 0.19 / 0.22 |
