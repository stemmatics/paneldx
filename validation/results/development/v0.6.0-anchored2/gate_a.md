# Gate A: `v0.6.0-anchored2`

Protocol 3.19.2. 5044 cases. Every number below comes from `validation/results/development/v0.6.0-anchored2`.

| # | Criterion | Measured | |
|---|---|---|---|
| 1 | correct-key inconclusive <= 20% under `invariant_column_removal` | 11.1% inconclusive over 9 assessable; 30 not assessable: the panel had no invariant column to remove <br> **unanchored, the same 2323 of 5044 cases:** 0.0% inconclusive over 8 assessable; 19 not assessable: the panel had no invariant column to remove <br> **anchored, those same 2323 cases:** 0.0% inconclusive over 8 assessable; 19 not assessable: the panel had no invariant column to remove | pass |
| 2 | false rejection 0 on **undamaged** panels | 0 of 13 undamaged panels rejected, none not assessable. Beside it, every key-correct case on judgeable panels: **13 of 1634 = 0.008**, 13 of them on online_retail_ii. Raw files asserted in tests/validation/test_raw_panels.py | pass |
| 3 | every scored rekey caught | 13 of 13 assessable caught <br> **unanchored, the same 2323 of 5044 cases:** 0 of 0 assessable caught <br> **anchored, those same 2323 cases:** 0 of 0 assessable caught | pass |
| 4a | keys broken beyond doubt: unsafe acceptance <= v0.5.0 | see below | **FAIL** |
| 4b | lightly damaged keys: estimate within +/-0.05, covered | see below | **FAIL** |
| 4c | inconclusive rate beside every rate | 0.329, printed beside 0.308 | pass |
| 4d | panels with no v0.5.0 baseline: unsafe acceptance <= 0.010 | see below | **FAIL** |
| 5 | `partial_corruption` acceptance falls with damage | 0.01: 0.933, 0.02: 0.944, 0.05: 0.989, 0.1: 0.967, 0.2: 0.989, 0.5: 0.944; 240 not assessable: fewer than 20 entities, or the corruption moved nothing <br> **unanchored, the same 2323 of 5044 cases:** 0.01: 0.933, 0.02: 0.944, 0.05: 0.989, 0.1: 0.967, 0.2: 0.989, 0.5: 0.944 <br> **anchored, those same 2323 cases:** 0.01: 0.967, 0.02: 0.956, 0.05: 0.967, 0.1: 0.744, 0.2: 0.267, 0.5: 0.100 | **FAIL** |
| 6 | >= 80% of 10% cases flagged on clean panels | 0 of 50 assessable = 0.0% on 5 panels (cigar, emplUK, produc, snmesp, sumhes) <br> **unanchored, the same 2323 of 5044 cases:** 0 of 50 assessable = 0.0% on 5 panels (cigar, emplUK, produc, snmesp, sumhes) <br> **anchored, those same 2323 cases:** 14 of 50 assessable = 28.0% on 5 panels (cigar, emplUK, produc, snmesp, sumhes) | **FAIL** |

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
| `entity_merge` (0.05, 0.1) | 0.200 | 60 cases, not scored |

**unanchored, the same 2323 of 5044 cases:**

| `positional_rekey` (all levels) | - | - | no comparable cases | - |
| `within_period_shuffle` (all levels) | - | - | no comparable cases | - |
| `partial_corruption` (0.5) | 0.143 | 0.957 | 70 assessable | **worse** |
| `entity_merge` (0.05, 0.1) | 0.100 | 0.000 | 140 assessable | ok |

Not comparable with v0.5.0, which never saw electricity_load, online_retail_ii:

| Procedure (levels) | this run | |
|---|---|---|
| `positional_rekey` (all levels) | - | 0 cases, not scored |
| `within_period_shuffle` (all levels) | - | 0 cases, not scored |
| `partial_corruption` (0.5) | 0.900 | 20 cases, not scored |
| `entity_merge` (0.05, 0.1) | 0.300 | 40 cases, not scored |

**anchored, those same 2323 cases:**

| `positional_rekey` (all levels) | - | - | no comparable cases | - |
| `within_period_shuffle` (all levels) | - | - | no comparable cases | - |
| `partial_corruption` (0.5) | 0.143 | 0.014 | 70 assessable | ok |
| `entity_merge` (0.05, 0.1) | 0.100 | 0.000 | 140 assessable | ok |

Not comparable with v0.5.0, which never saw electricity_load, online_retail_ii:

| Procedure (levels) | this run | |
|---|---|---|
| `positional_rekey` (all levels) | - | 0 cases, not scored |
| `within_period_shuffle` (all levels) | - | 0 cases, not scored |
| `partial_corruption` (0.5) | 0.400 | 20 cases, not scored |
| `entity_merge` (0.05, 0.1) | 0.400 | 40 cases, not scored |

Unsafe acceptance is reason-aware here: a `warn` whose reason is evidence
against the key is a flag. v0.5.0 had no such reasons and its `warn` counts as
acceptance, so the comparison favours v0.5.0 where it differs.

## 4b - lightly damaged keys

| Procedure and level | Panels >= 20 entities | Result | |
|---|---|---|---|
| `partial_corruption` 0.01 | 9 panels | 88 of 90 assessable; missed online_retail_ii (8/10) | **fail** |
| `partial_corruption` 0.02 | 9 panels | 89 of 90 assessable; missed online_retail_ii (9/10) | **fail** |
| `partial_corruption` 0.05 | 9 panels | 59 of 90 assessable; missed cigar (0/10), produc (0/10), snmesp (0/10), sumhes (9/10) | **fail** |
| `partial_corruption` 0.1 | 9 panels | 76 of 90 assessable; missed cigar (9/10), crime (7/10), online_retail_ii (9/10), snmesp (1/10) | **fail** |
| `partial_corruption` 0.2 | 9 panels | 73 of 90 assessable; missed crime (4/10), laborsupply (2/10), online_retail_ii (9/10), snmesp (8/10) | **fail** |
| `entity_merge` 0.01 | 9 panels | 59 of 60 assessable; missed online_retail_ii (9/10); 30 not assessable: fit not identifiable | **fail** |

**unanchored, the same 2323 of 5044 cases:**

| `partial_corruption` 0.01 | 9 panels | 88 of 90 assessable; missed online_retail_ii (8/10) | **fail** |
| `partial_corruption` 0.02 | 9 panels | 89 of 90 assessable; missed online_retail_ii (9/10) | **fail** |
| `partial_corruption` 0.05 | 9 panels | 59 of 90 assessable; missed cigar (0/10), produc (0/10), snmesp (0/10), sumhes (9/10) | **fail** |
| `partial_corruption` 0.1 | 9 panels | 76 of 90 assessable; missed cigar (9/10), crime (7/10), online_retail_ii (9/10), snmesp (1/10) | **fail** |
| `partial_corruption` 0.2 | 9 panels | 73 of 90 assessable; missed crime (4/10), laborsupply (2/10), online_retail_ii (9/10), snmesp (8/10) | **fail** |
| `entity_merge` 0.01 | 9 panels | 59 of 60 assessable; missed online_retail_ii (9/10); 30 not assessable: fit not identifiable | **fail** |

**anchored, those same 2323 cases:**

| `partial_corruption` 0.01 | 9 panels | 83 of 90 assessable; missed crime (9/10), online_retail_ii (4/10) | **fail** |
| `partial_corruption` 0.02 | 9 panels | 81 of 90 assessable; missed online_retail_ii (1/10) | **fail** |
| `partial_corruption` 0.05 | 9 panels | 46 of 90 assessable; missed cigar (0/10), crime (8/10), emplUK (9/10), laborsupply (9/10), online_retail_ii (1/10), produc (0/10), snmesp (0/10), sumhes (9/10) | **fail** |
| `partial_corruption` 0.1 | 9 panels | 74 of 90 assessable; missed cigar (9/10), laborsupply (9/10), online_retail_ii (2/10), snmesp (4/10) | **fail** |
| `partial_corruption` 0.2 | 9 panels | 69 of 90 assessable; missed crime (7/10), laborsupply (1/10), online_retail_ii (2/10), snmesp (9/10) | **fail** |
| `entity_merge` 0.01 | 9 panels | 54 of 60 assessable; missed online_retail_ii (4/10); 30 not assessable: fit not identifiable | **fail** |


**4d - panels with no v0.5.0 baseline** (beijing_air_quality, electricity_load, online_retail_ii), bar 0.010:

| Procedure (levels) | unsafe acceptance | cases | not assessable | |
|---|---|---|---|---|
| `positional_rekey` (all levels) | 0.000 | 3 | 0 | pass |
| `within_period_shuffle` (all levels) | 0.033 | 30 | 0 | **FAIL** |
| `partial_corruption` (0.5) | 0.600 | 30 | 0 | **FAIL** |
| `entity_merge` (0.05, 0.1) | 0.200 | 60 | 0 | **FAIL** |

**unanchored, the same 2323 of 5044 cases:**


**4d - panels with no v0.5.0 baseline** (electricity_load, online_retail_ii), bar 0.010:

| Procedure (levels) | unsafe acceptance | cases | not assessable | |
|---|---|---|---|---|
| `positional_rekey` (all levels) | - | 0 | 0 | no cases |
| `within_period_shuffle` (all levels) | - | 0 | 0 | no cases |
| `partial_corruption` (0.5) | 0.900 | 20 | 0 | **FAIL** |
| `entity_merge` (0.05, 0.1) | 0.300 | 40 | 0 | **FAIL** |

**anchored, those same 2323 cases:**


**4d - panels with no v0.5.0 baseline** (electricity_load, online_retail_ii), bar 0.010:

| Procedure (levels) | unsafe acceptance | cases | not assessable | |
|---|---|---|---|---|
| `positional_rekey` (all levels) | - | 0 | 0 | no cases |
| `within_period_shuffle` (all levels) | - | 0 | 0 | no cases |
| `partial_corruption` (0.5) | 0.400 | 20 | 0 | **FAIL** |
| `entity_merge` (0.05, 0.1) | 0.400 | 40 | 0 | **FAIL** |

## Every rate, split by whether the tool could judge the panel

| Population | cases | unsafe acceptance | flag rate | inconclusive | false rejection |
|---|---:|---|---|---|---|
| panels it can judge (>= 20 entities) | 3481 | 0.440 | 0.395 | 0.118 | 0.005 |
| panels it structurally cannot | 1533 | 0.000 | 0.333 | 0.811 | 0.000 |

The two lines are never added. A case on a panel below the entity floor
cannot go wrong, because the tool never answers it.

## Headline, with abstention beside every rate (4c)

| Run | unsafe acceptance | flag rate | inconclusive | false rejection |
|---|---|---|---|---|
| v0.5.0 | 0.129 | - | 0.699 | 0.000 |
| v0.6.0-gateA (criterion 4 as written: failed) | 0.292 | - | 0.320 | 0.000 |
| v0.6.0-anchored2 | 0.308 | - | 0.329 | 0.000 |
