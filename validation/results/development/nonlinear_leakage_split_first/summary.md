# Non-linear leakage screen: development benchmark

Development data only. Selection rule and experiments: `validation/harness/nonlinear_leakage_dev.py`.

## Lines the rule selects

- fail line by panel size: {500: None, 1000: None, 2000: None, 5000: 0.95, 20000: 0.99}
- minimum rows: 5000; fail line: 0.95; warning line: 0.86
- shipped policy: fail 0.945, warn 0.86, minimum rows 5000

## 1. Planted leaks (share of seeds caught)

| form | tree_fail | tree_flag | linear_flag | tree_r2_min | forest_r2_min |
|---|---|---|---|---|---|
| bucket | 1.000 | 1.000 | 0.000 | 0.995 | 0.997 |
| exponential | 1.000 | 1.000 | 0.000 | 0.996 | 1.000 |
| interaction3 | 1.000 | 1.000 | 0.000 | 0.951 | 0.945 |
| linear_sum | 1.000 | 1.000 | 1.000 | 0.994 | 0.996 |
| log_square | 1.000 | 1.000 | 0.000 | 0.994 | 0.996 |
| margin | 1.000 | 1.000 | 0.000 | 0.996 | 0.996 |
| maximum | 1.000 | 1.000 | 0.000 | 0.995 | 0.999 |
| piecewise | 1.000 | 1.000 | 0.000 | 0.993 | 0.997 |
| product | 1.000 | 1.000 | 0.000 | 0.951 | 0.975 |
| ratio | 1.000 | 1.000 | 0.000 | 0.996 | 0.996 |
| saturation | 1.000 | 1.000 | 0.000 | 0.996 | 1.000 |
| threshold | 1.000 | 1.000 | 0.000 | 0.991 | 1.000 |

Below 5,000 rows every case is `inconclusive`: 100% of 180.

## 2. Legitimate relationships (share flagged)

| signal_share | fail | warn_or_fail | tree_r2_median | n |
|---|---|---|---|---|
| 0.500 | 0.000 | 0.000 | 0.348 | 50 |
| 0.800 | 0.000 | 0.000 | 0.595 | 50 |
| 0.900 | 0.000 | 0.000 | 0.718 | 50 |
| 0.950 | 0.000 | 0.360 | 0.813 | 50 |

## 3. Target fixed within each entity

Flagged: 0% of 10; largest held-out R2 -0.170.

## 4. Leak planted in a correctly keyed panel (audit)

| form | seed | key_status | key_reason | tree_status | shipped_linear_status |
|---|---|---|---|---|---|
| no_leak | 0.000 | pass | supported | pass | pass |
| ratio_leak | 0.000 | pass | supported | fail | pass |
| no_leak | 1.000 | pass | supported | pass | pass |
| ratio_leak | 1.000 | pass | supported | fail | pass |
| no_leak | 2.000 | pass | supported | pass | pass |
| ratio_leak | 2.000 | pass | supported | fail | pass |
| no_leak | 3.000 | pass | supported | pass | pass |
| ratio_leak | 3.000 | pass | supported | fail | pass |
| no_leak | 4.000 | pass | supported | pass | pass |
| ratio_leak | 4.000 | pass | supported | fail | pass |

## 5. Development panels: every numeric column as the target

44 targets; 4 flagged; 33 inconclusive (too few rows).

| form | tree_status | tree_r2 | shipped_linear_status | top_contributor |
|---|---|---|---|---|
| online_retail_ii:line_items | fail | 0.982 | warn | distinct_products (1.85), invoices (0.01), revenue (0.00) |
| online_retail_ii:distinct_products | fail | 0.977 | pass | line_items (1.99), units (0.01), invoices (0.00) |
| electricity_load:kwh | fail | 0.987 | warn | peak_kw (1.71), variability (0.08), night_share (0.01) |
| electricity_load:peak_kw | fail | 0.987 | warn | kwh (2.05), variability (0.09), night_share (0.01) |


## About this run (2026-12-01)

The same experiment, rule, grid, sizes and seeds as
`../nonlinear_leakage/`, re-run after the pre-release review's fix to
`nonlinear_leakage`: the target's rank scale is now fitted on the training
rows only, and the size rules judge the sampled rows and both folds. The rule
gives a fail line of 0.95 (0.945 before), a warning line of 0.86 and a minimum
of 5,000 rows (both unchanged). The shipped default follows this run. The
`real` panels were read from the verified development bundle (13 development
and calibration files, digests checked against the manifest).
