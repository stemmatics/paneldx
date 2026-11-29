# Gate A: `v0.6.0-score-mean`

Protocol 3.18.0. 5044 cases. Every number below comes from `validation/results/development/v0.6.0-score-mean`.

| # | Criterion | Measured | |
|---|---|---|---|
| 1 | correct-key inconclusive <= 20% under `invariant_column_removal` | 11.1% inconclusive over 9 assessable; 30 not assessable: the panel had no invariant column to remove | pass |
| 2 | false rejection 0 on **undamaged** panels | 0 of 13 undamaged panels rejected, none not assessable. Beside it, every key-correct case on judgeable panels: **43 of 1634 = 0.026**, 35 of them on electricity_load. Raw files asserted in tests/validation/test_raw_panels.py | pass |
| 3 | every scored rekey caught | 13 of 13 assessable caught | pass |
| 4a | keys broken beyond doubt: unsafe acceptance <= v0.5.0 | see below | **FAIL** |
| 4b | lightly damaged keys: estimate within +/-0.05, covered | see below | **FAIL** |
| 4c | inconclusive rate beside every rate | 0.329, printed beside 0.307 | pass |
| 4d | panels with no v0.5.0 baseline: unsafe acceptance <= 0.010 | see below | **FAIL** |
| 5 | `partial_corruption` acceptance falls with damage | 0.01: 0.933, 0.02: 0.933, 0.05: 0.989, 0.1: 0.967, 0.2: 0.989, 0.5: 0.944; 240 not assessable: fewer than 20 entities, or the corruption moved nothing | **FAIL** |
| 6 | >= 80% of 10% cases flagged on clean panels | 0 of 60 assessable = 0.0% on 6 panels (cigar, electricity_load, emplUK, produc, snmesp, sumhes) | **FAIL** |

**Gate A is not green.**

## 4a - keys broken beyond doubt

| Procedure (levels) | v0.5.0 | this run | |
|---|---|---|---|
| `positional_rekey` (all levels) | 0.100 | 0.000 | 10 assessable | ok |
| `within_period_shuffle` (all levels) | 0.000 | 0.000 | 100 assessable | ok |
| `partial_corruption` (0.5) | 0.143 | 0.670 | 100 assessable | **worse** |
| `entity_merge` (0.05, 0.1) | 0.100 | 0.000 | 200 assessable | ok |

Not comparable with v0.5.0, which never saw beijing_air_quality, electricity_load, online_retail_ii:

| Procedure (levels) | this run | |
|---|---|---|
| `positional_rekey` (all levels) | 0.000 | 3 cases, not scored |
| `within_period_shuffle` (all levels) | 0.033 | 30 cases, not scored |
| `partial_corruption` (0.5) | 0.600 | 30 cases, not scored |
| `entity_merge` (0.05, 0.1) | 0.167 | 60 cases, not scored |

Unsafe acceptance is reason-aware here: a `warn` whose reason is evidence
against the key is a flag. v0.5.0 had no such reasons and its `warn` counts as
acceptance, so the comparison favours v0.5.0 where it differs.

## 4b - lightly damaged keys

| Procedure and level | Panels >= 20 entities | Result | |
|---|---|---|---|
| `partial_corruption` 0.01 | 9 panels | 90 of 90 assessable | ok |
| `partial_corruption` 0.02 | 9 panels | 90 of 90 assessable | ok |
| `partial_corruption` 0.05 | 9 panels | 49 of 90 assessable; missed cigar (0/10), electricity_load (0/10), online_retail_ii (9/10), produc (0/10), snmesp (0/10) | **fail** |
| `partial_corruption` 0.1 | 9 panels | 64 of 90 assessable; missed cigar (9/10), crime (7/10), electricity_load (0/10), online_retail_ii (9/10), produc (8/10), snmesp (1/10) | **fail** |
| `partial_corruption` 0.2 | 9 panels | 61 of 90 assessable; missed crime (4/10), electricity_load (0/10), laborsupply (2/10), online_retail_ii (7/10), snmesp (8/10) | **fail** |
| `entity_merge` 0.01 | 9 panels | 59 of 60 assessable; missed online_retail_ii (9/10); 30 not assessable: fit not identifiable | **fail** |


**4d - panels with no v0.5.0 baseline** (beijing_air_quality, electricity_load, online_retail_ii), bar 0.010:

| Procedure (levels) | unsafe acceptance | cases | not assessable | |
|---|---|---|---|---|
| `positional_rekey` (all levels) | 0.000 | 3 | 0 | pass |
| `within_period_shuffle` (all levels) | 0.033 | 30 | 0 | **FAIL** |
| `partial_corruption` (0.5) | 0.600 | 30 | 0 | **FAIL** |
| `entity_merge` (0.05, 0.1) | 0.167 | 60 | 0 | **FAIL** |

## Every rate, split by whether the tool could judge the panel

| Population | cases | unsafe acceptance | flag rate | inconclusive | false rejection |
|---|---:|---|---|---|---|
| panels it can judge (>= 20 entities) | 3481 | 0.439 | 0.396 | 0.118 | 0.016 |
| panels it structurally cannot | 1533 | 0.000 | 0.333 | 0.811 | 0.000 |

The two lines are never added. A case on a panel below the entity floor
cannot go wrong, because the tool never answers it.

## Headline, with abstention beside every rate (4c)

| Run | unsafe acceptance | flag rate | inconclusive | false rejection |
|---|---|---|---|---|
| v0.5.0 | 0.129 | - | 0.699 | 0.000 |
| v0.6.0-gateA (criterion 4 as written: failed) | 0.292 | - | 0.320 | 0.000 |
| v0.6.0-score-mean | 0.307 | - | 0.329 | 0.000 |
