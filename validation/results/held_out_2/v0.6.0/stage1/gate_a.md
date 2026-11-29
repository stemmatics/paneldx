# Gate A: `stage1`

Protocol 3.33.0. 1164 cases. Every number below comes from `validation/results/held_out_2/v0.6.0/stage1`.

| # | Criterion | Measured | |
|---|---|---|---|
| 1 | correct-key inconclusive <= 20% under `invariant_column_removal` | no assessable invariant_column_removal cases <br> **unanchored, the same 696 of 1164 cases:** no assessable invariant_column_removal cases <br> **anchored, those same 696 cases:** no assessable invariant_column_removal cases | **FAIL** |
| 2 | false rejection 0 on **undamaged** panels | 0 of 3 undamaged panels rejected, none not assessable. Beside it, every key-correct case on judgeable panels: **0 of 568 = 0.000**. Raw files asserted in tests/validation/test_raw_panels.py | pass |
| 3 | every scored rekey caught | 3 of 3 assessable caught <br> **unanchored, the same 696 of 1164 cases:** 0 of 0 assessable caught <br> **anchored, those same 696 cases:** 0 of 0 assessable caught | pass |
| 4a | keys broken beyond doubt: unsafe acceptance <= v0.5.0 | see below | pass |
| 4b | lightly damaged keys: estimate within +/-0.05, covered | see below | **FAIL** |
| 4c | inconclusive rate beside every rate | 0.572, printed beside 0.139 | pass |
| 4d | panels with no v0.5.0 baseline: unsafe acceptance <= 0.010 | see below | **FAIL** |
| 5 | `partial_corruption` acceptance falls with damage | 0.01: 0.000, 0.02: 0.000, 0.05: 0.333, 0.1: 0.333, 0.2: 0.333, 0.5: 0.333; 38 not assessable: fewer than 20 entities, or the corruption moved nothing <br> **unanchored, the same 696 of 1164 cases:** 0.01: 0.000, 0.02: 0.000, 0.05: 0.333, 0.1: 0.333, 0.2: 0.333, 0.5: 0.333; 38 not assessable: fewer than 20 entities, or the corruption moved nothing <br> **anchored, those same 696 cases:** 0.01: 0.000, 0.02: 0.000, 0.05: 0.333, 0.1: 0.333, 0.2: 0.100, 0.5: 0.000; 38 not assessable: fewer than 20 entities, or the corruption moved nothing | **FAIL** |
| 6 | >= 80% of 10% cases flagged on clean panels | 0 of 30 assessable = 0.0% on 3 panels (bea_state_income, imf_weo, wdi_population) <br> **unanchored, the same 696 of 1164 cases:** 0 of 30 assessable = 0.0% on 3 panels (bea_state_income, imf_weo, wdi_population) <br> **anchored, those same 696 cases:** 0 of 30 assessable = 0.0% on 3 panels (bea_state_income, imf_weo, wdi_population) | **FAIL** |

**Gate A is not green.**

## 4a - keys broken beyond doubt

| Procedure (levels) | v0.5.0 | this run | |
|---|---|---|---|
| `positional_rekey` (all levels) | - | - | no comparable cases | - |
| `within_period_shuffle` (all levels) | - | - | no comparable cases | - |
| `partial_corruption` (0.5) | - | - | no comparable cases | - |
| `entity_merge` (0.05, 0.1) | - | - | no comparable cases | - |

Not comparable with v0.5.0, which never saw bea_state_income, imf_weo, wdi_population:

| Procedure (levels) | this run | |
|---|---|---|
| `positional_rekey` (all levels) | 0.000 | 3 cases, not scored |
| `within_period_shuffle` (all levels) | 0.000 | 30 cases, not scored |
| `partial_corruption` (0.5) | 0.333 | 30 cases, not scored |
| `entity_merge` (0.05, 0.1) | 0.000 | 60 cases, not scored |

**unanchored, the same 696 of 1164 cases:**

| `positional_rekey` (all levels) | - | - | no comparable cases | - |
| `within_period_shuffle` (all levels) | - | - | no comparable cases | - |
| `partial_corruption` (0.5) | - | - | no comparable cases | - |
| `entity_merge` (0.05, 0.1) | - | - | no comparable cases | - |

Not comparable with v0.5.0, which never saw bea_state_income, imf_weo, wdi_population:

| Procedure (levels) | this run | |
|---|---|---|
| `positional_rekey` (all levels) | - | 0 cases, not scored |
| `within_period_shuffle` (all levels) | - | 0 cases, not scored |
| `partial_corruption` (0.5) | 0.333 | 30 cases, not scored |
| `entity_merge` (0.05, 0.1) | - | 0 cases, not scored |

**anchored, those same 696 cases:**

| `positional_rekey` (all levels) | - | - | no comparable cases | - |
| `within_period_shuffle` (all levels) | - | - | no comparable cases | - |
| `partial_corruption` (0.5) | - | - | no comparable cases | - |
| `entity_merge` (0.05, 0.1) | - | - | no comparable cases | - |

Not comparable with v0.5.0, which never saw bea_state_income, imf_weo, wdi_population:

| Procedure (levels) | this run | |
|---|---|---|
| `positional_rekey` (all levels) | - | 0 cases, not scored |
| `within_period_shuffle` (all levels) | - | 0 cases, not scored |
| `partial_corruption` (0.5) | 0.000 | 30 cases, not scored |
| `entity_merge` (0.05, 0.1) | - | 0 cases, not scored |

Unsafe acceptance is reason-aware here: a `warn` whose reason is evidence
against the key is a flag. v0.5.0 had no such reasons and its `warn` counts as
acceptance, so the comparison favours v0.5.0 where it differs.

## 4b - lightly damaged keys

| Procedure and level | Panels >= 20 entities | Result | |
|---|---|---|---|
| `partial_corruption` 0.01 | 1 panels | 2 of 2 assessable | ok |
| `partial_corruption` 0.02 | 2 panels | 20 of 20 assessable | ok |
| `partial_corruption` 0.05 | 3 panels | 17 of 30 assessable; missed bea_state_income (6/10), imf_weo (4/10), wdi_population (7/10) | **fail** |
| `partial_corruption` 0.1 | 3 panels | 17 of 30 assessable; missed bea_state_income (8/10), imf_weo (7/10), wdi_population (2/10) | **fail** |
| `partial_corruption` 0.2 | 3 panels | 22 of 30 assessable; missed bea_state_income (9/10), imf_weo (7/10), wdi_population (6/10) | **fail** |
| `entity_merge` 0.01 | 3 panels | 20 of 20 assessable; 10 not assessable: fit not identifiable | **fail** |

**unanchored, the same 696 of 1164 cases:**

| `partial_corruption` 0.01 | 1 panels | 2 of 2 assessable | ok |
| `partial_corruption` 0.02 | 2 panels | 20 of 20 assessable | ok |
| `partial_corruption` 0.05 | 3 panels | 17 of 30 assessable; missed bea_state_income (6/10), imf_weo (4/10), wdi_population (7/10) | **fail** |
| `partial_corruption` 0.1 | 3 panels | 17 of 30 assessable; missed bea_state_income (8/10), imf_weo (7/10), wdi_population (2/10) | **fail** |
| `partial_corruption` 0.2 | 3 panels | 22 of 30 assessable; missed bea_state_income (9/10), imf_weo (7/10), wdi_population (6/10) | **fail** |
| `entity_merge` 0.01 | 2 panels | 20 of 20 assessable | ok |

**anchored, those same 696 cases:**

| `partial_corruption` 0.01 | 1 panels | 2 of 2 assessable | ok |
| `partial_corruption` 0.02 | 2 panels | 20 of 20 assessable | ok |
| `partial_corruption` 0.05 | 3 panels | 15 of 30 assessable; missed bea_state_income (6/10), imf_weo (3/10), wdi_population (6/10) | **fail** |
| `partial_corruption` 0.1 | 3 panels | 17 of 30 assessable; missed bea_state_income (8/10), imf_weo (7/10), wdi_population (2/10) | **fail** |
| `partial_corruption` 0.2 | 3 panels | 20 of 30 assessable; missed bea_state_income (9/10), imf_weo (6/10), wdi_population (5/10) | **fail** |
| `entity_merge` 0.01 | 2 panels | 20 of 20 assessable | ok |


**4d - panels with no v0.5.0 baseline** (bea_state_income, imf_weo, wdi_population), bar 0.010:

| Procedure (levels) | unsafe acceptance | cases | not assessable | |
|---|---|---|---|---|
| `positional_rekey` (all levels) | 0.000 | 3 | 0 | pass |
| `within_period_shuffle` (all levels) | 0.000 | 30 | 0 | pass |
| `partial_corruption` (0.5) | 0.333 | 30 | 0 | **FAIL** |
| `entity_merge` (0.05, 0.1) | 0.000 | 60 | 0 | pass |

**unanchored, the same 696 of 1164 cases:**


**4d - panels with no v0.5.0 baseline** (bea_state_income, imf_weo, wdi_population), bar 0.010:

| Procedure (levels) | unsafe acceptance | cases | not assessable | |
|---|---|---|---|---|
| `positional_rekey` (all levels) | - | 0 | 0 | no cases |
| `within_period_shuffle` (all levels) | - | 0 | 0 | no cases |
| `partial_corruption` (0.5) | 0.333 | 30 | 0 | **FAIL** |
| `entity_merge` (0.05, 0.1) | - | 0 | 0 | no cases |

**anchored, those same 696 cases:**


**4d - panels with no v0.5.0 baseline** (bea_state_income, imf_weo, wdi_population), bar 0.010:

| Procedure (levels) | unsafe acceptance | cases | not assessable | |
|---|---|---|---|---|
| `positional_rekey` (all levels) | - | 0 | 0 | no cases |
| `within_period_shuffle` (all levels) | - | 0 | 0 | no cases |
| `partial_corruption` (0.5) | 0.000 | 30 | 0 | pass |
| `entity_merge` (0.05, 0.1) | - | 0 | 0 | no cases |

## Every rate, split by whether the tool could judge the panel

| Population | cases | unsafe acceptance | flag rate | inconclusive | false rejection |
|---|---:|---|---|---|---|
| panels it can judge (>= 20 entities) | 1153 | 0.130 | 0.359 | 0.570 | 0.000 |
| panels it structurally cannot | 0 | - | - | - | - |

The two lines are never added. A case on a panel below the entity floor
cannot go wrong, because the tool never answers it.

## Headline, with abstention beside every rate (4c)

| Run | unsafe acceptance | flag rate | inconclusive | false rejection |
|---|---|---|---|---|
| v0.5.0 | 0.129 | - | 0.699 | 0.000 |
| v0.6.0-gateA (criterion 4 as written: failed) | 0.292 | - | 0.320 | 0.000 |
| stage1 | 0.139 | - | 0.572 | 0.000 |
