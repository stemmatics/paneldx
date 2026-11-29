# Gate A: `v0.6.0`

Protocol 3.28.0. 2716 cases. Every number below comes from `validation/results/held_out/v0.6.0`.

| # | Criterion | Measured | |
|---|---|---|---|
| 1 | correct-key inconclusive <= 20% under `invariant_column_removal` | 0.0% inconclusive over 7 assessable; 14 not assessable: the panel had no invariant column to remove <br> **unanchored, the same 1840 of 2716 cases:** 0.0% inconclusive over 7 assessable; 14 not assessable: the panel had no invariant column to remove <br> **anchored, those same 1840 cases:** 0.0% inconclusive over 7 assessable; 14 not assessable: the panel had no invariant column to remove | pass |
| 2 | false rejection 0 on **undamaged** panels | 0 of 7 undamaged panels rejected, none not assessable. Beside it, every key-correct case on judgeable panels: **0 of 1224 = 0.000**. Raw files asserted in tests/validation/test_raw_panels.py | pass |
| 3 | every scored rekey caught | 6 of 7 assessable caught <br> **unanchored, the same 1840 of 2716 cases:** 0 of 0 assessable caught <br> **anchored, those same 1840 cases:** 0 of 0 assessable caught | **FAIL** |
| 4a | keys broken beyond doubt: unsafe acceptance <= v0.5.0 | see below | **FAIL** |
| 4b | lightly damaged keys: estimate within +/-0.05, covered | see below | **FAIL** |
| 4c | inconclusive rate beside every rate | 0.160, printed beside 0.456 | pass |
| 4d | panels with no v0.5.0 baseline: unsafe acceptance <= 0.010 | see below | pass |
| 5 | `partial_corruption` acceptance falls with damage | 0.01: 1.000, 0.02: 1.000, 0.05: 0.983, 0.1: 0.984, 0.2: 0.954, 0.5: 0.913; 45 not assessable: fewer than 20 entities, or the corruption moved nothing <br> **unanchored, the same 1840 of 2716 cases:** 0.01: 1.000, 0.02: 1.000, 0.05: 0.983, 0.1: 0.984, 0.2: 0.954, 0.5: 0.913; 45 not assessable: fewer than 20 entities, or the corruption moved nothing <br> **anchored, those same 1840 cases:** 0.01: 1.000, 0.02: 1.000, 0.05: 0.983, 0.1: 0.984, 0.2: 0.954, 0.5: 0.913; 45 not assessable: fewer than 20 entities, or the corruption moved nothing | **FAIL** |
| 6 | >= 80% of 10% cases flagged on clean panels | 0 of 40 assessable = 0.0% on 4 panels (airfare, municipalities, murder, usseatbelts) <br> **unanchored, the same 1840 of 2716 cases:** 0 of 40 assessable = 0.0% on 4 panels (airfare, municipalities, murder, usseatbelts) <br> **anchored, those same 1840 cases:** 0 of 40 assessable = 0.0% on 4 panels (airfare, municipalities, murder, usseatbelts) | **FAIL** |

**Gate A is not green.**

## 4a - keys broken beyond doubt

| Procedure (levels) | v0.5.0 | this run | |
|---|---|---|---|
| `positional_rekey` (all levels) | 0.100 | 0.000 | 7 assessable | ok |
| `within_period_shuffle` (all levels) | 0.000 | 0.000 | 70 assessable | ok |
| `partial_corruption` (0.5) | 0.143 | 0.913 | 69 assessable, 1 not | **worse** |
| `entity_merge` (0.05, 0.1) | 0.100 | 0.143 | 140 assessable | **worse** |

**unanchored, the same 1840 of 2716 cases:**

| `positional_rekey` (all levels) | - | - | no comparable cases | - |
| `within_period_shuffle` (all levels) | 0.000 | 0.000 | 10 assessable | ok |
| `partial_corruption` (0.5) | 0.143 | 0.913 | 69 assessable, 1 not | **worse** |
| `entity_merge` (0.05, 0.1) | 0.100 | 0.143 | 140 assessable | **worse** |

**anchored, those same 1840 cases:**

| `positional_rekey` (all levels) | - | - | no comparable cases | - |
| `within_period_shuffle` (all levels) | 0.000 | 0.000 | 10 assessable | ok |
| `partial_corruption` (0.5) | 0.143 | 0.913 | 69 assessable, 1 not | **worse** |
| `entity_merge` (0.05, 0.1) | 0.100 | 0.143 | 140 assessable | **worse** |

Unsafe acceptance is reason-aware here: a `warn` whose reason is evidence
against the key is a flag. v0.5.0 had no such reasons and its `warn` counts as
acceptance, so the comparison favours v0.5.0 where it differs.

## 4b - lightly damaged keys

| Procedure and level | Panels >= 20 entities | Result | |
|---|---|---|---|
| `partial_corruption` 0.01 | 6 panels | 60 of 60 assessable | ok |
| `partial_corruption` 0.02 | 6 panels | 60 of 60 assessable | ok |
| `partial_corruption` 0.05 | 6 panels | 35 of 59 assessable; missed airfare (0/10), municipalities (6/10), murder (0/9), usseatbelts (9/10); 1 not assessable: fit not identifiable | **fail** |
| `partial_corruption` 0.1 | 7 panels | 36 of 61 assessable; missed airfare (0/10), jtrain (7/10), mimic_iv_demo_omr (0/1), municipalities (9/10), murder (0/10) | **fail** |
| `partial_corruption` 0.2 | 7 panels | 30 of 64 assessable; missed airfare (0/10), jtrain (1/10), mimic_iv_demo_omr (0/4), municipalities (9/10), murder (0/10); 1 not assessable: fit not identifiable | **fail** |
| `entity_merge` 0.01 | 7 panels | 50 of 50 assessable; 20 not assessable: fit not identifiable | **fail** |

**unanchored, the same 1840 of 2716 cases:**

| `partial_corruption` 0.01 | 6 panels | 60 of 60 assessable | ok |
| `partial_corruption` 0.02 | 6 panels | 60 of 60 assessable | ok |
| `partial_corruption` 0.05 | 6 panels | 35 of 59 assessable; missed airfare (0/10), municipalities (6/10), murder (0/9), usseatbelts (9/10); 1 not assessable: fit not identifiable | **fail** |
| `partial_corruption` 0.1 | 7 panels | 36 of 61 assessable; missed airfare (0/10), jtrain (7/10), mimic_iv_demo_omr (0/1), municipalities (9/10), murder (0/10) | **fail** |
| `partial_corruption` 0.2 | 7 panels | 30 of 64 assessable; missed airfare (0/10), jtrain (1/10), mimic_iv_demo_omr (0/4), municipalities (9/10), murder (0/10); 1 not assessable: fit not identifiable | **fail** |
| `entity_merge` 0.01 | 7 panels | 50 of 50 assessable; 20 not assessable: fit not identifiable | **fail** |

**anchored, those same 1840 cases:**

| `partial_corruption` 0.01 | 6 panels | 60 of 60 assessable | ok |
| `partial_corruption` 0.02 | 6 panels | 60 of 60 assessable | ok |
| `partial_corruption` 0.05 | 6 panels | 35 of 59 assessable; missed airfare (0/10), municipalities (6/10), murder (0/9), usseatbelts (9/10); 1 not assessable: fit not identifiable | **fail** |
| `partial_corruption` 0.1 | 7 panels | 36 of 61 assessable; missed airfare (0/10), jtrain (7/10), mimic_iv_demo_omr (0/1), municipalities (9/10), murder (0/10) | **fail** |
| `partial_corruption` 0.2 | 7 panels | 30 of 64 assessable; missed airfare (0/10), jtrain (1/10), mimic_iv_demo_omr (0/4), municipalities (9/10), murder (0/10); 1 not assessable: fit not identifiable | **fail** |
| `entity_merge` 0.01 | 7 panels | 50 of 50 assessable; 20 not assessable: fit not identifiable | **fail** |

| 4d | no panels without a v0.5.0 baseline | n/a |

**unanchored, the same 1840 of 2716 cases:**

| 4d | no panels without a v0.5.0 baseline | n/a |

**anchored, those same 1840 cases:**

| 4d | no panels without a v0.5.0 baseline | n/a |

## Every rate, split by whether the tool could judge the panel

| Population | cases | unsafe acceptance | flag rate | inconclusive | false rejection |
|---|---:|---|---|---|---|
| panels it can judge (>= 20 entities) | 2554 | 0.474 | 0.341 | 0.135 | 0.000 |
| panels it structurally cannot | 1 | 0.000 | 0.000 | 1.000 | - |

The two lines are never added. A case on a panel below the entity floor
cannot go wrong, because the tool never answers it.

## Headline, with abstention beside every rate (4c)

| Run | unsafe acceptance | flag rate | inconclusive | false rejection |
|---|---|---|---|---|
| v0.5.0 | 0.129 | - | 0.699 | 0.000 |
| v0.6.0-gateA (criterion 4 as written: failed) | 0.292 | - | 0.320 | 0.000 |
| v0.6.0 | 0.456 | - | 0.160 | 0.000 |
