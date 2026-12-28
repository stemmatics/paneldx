# Gate A: `none`

Protocol 3.35.1. 3492 cases. Every number below comes from `validation/results/held_out_3/v0.7.0/stage1/none`.

| # | Criterion | Measured | |
|---|---|---|---|
| 1 | correct-key inconclusive <= 20% under `invariant_column_removal` | 20.0% inconclusive over 15 assessable; 12 not assessable: the panel had no invariant column to remove <br> **unanchored, the same 380 of 3492 cases:** 0.0% inconclusive over 1 assessable; 5 not assessable: the panel had no invariant column to remove <br> **anchored, those same 380 cases:** 0.0% inconclusive over 1 assessable; 5 not assessable: the panel had no invariant column to remove | pass |
| 2 | false rejection 0 on **undamaged** panels | 0 of 9 undamaged panels rejected, none not assessable. Beside it, every key-correct case on judgeable panels: **0 of 1601 = 0.000**. Raw files asserted in tests/validation/test_raw_panels.py | pass |
| 3 | every scored rekey caught | 8 of 9 assessable caught <br> **unanchored, the same 380 of 3492 cases:** 0 of 0 assessable caught <br> **anchored, those same 380 cases:** 0 of 0 assessable caught | **FAIL** |
| 4a | keys broken beyond doubt: unsafe acceptance <= v0.5.0 | see below | pass |
| 4b | lightly damaged keys: estimate within +/-0.05, covered | see below | **FAIL** |
| 4c | inconclusive rate beside every rate | 0.209, printed beside 0.372 | pass |
| 4d | panels with no v0.5.0 baseline: unsafe acceptance <= 0.010 | see below | **FAIL** |
| 5 | `partial_corruption` acceptance falls with damage | 0.01: 0.909, 0.02: 0.878, 0.05: 0.878, 0.1: 0.889, 0.2: 0.844, 0.5: 0.878; 2 not assessable: fewer than 20 entities, or the corruption moved nothing <br> **unanchored, the same 380 of 3492 cases:** 0.01: 1.000, 0.02: 1.000, 0.05: 1.000, 0.1: 1.000, 0.2: 1.000, 0.5: 1.000 <br> **anchored, those same 380 cases:** 0.01: 1.000, 0.02: 1.000, 0.05: 1.000, 0.1: 0.667, 0.2: 0.647, 0.5: 0.000 | **FAIL** |
| 6 | >= 80% of 10% cases flagged on clean panels | 0 of 60 assessable = 0.0% on 6 panels (cms_nursing_homes, faostat_crops, fdic_banks, irs_soi_county, nces_ccd_wa, ncua_credit_unions); 10 not assessable: eicu_demo_labs, clean fit not identifiable <br> **unanchored, the same 380 of 3492 cases:** 0 of 10 assessable = 0.0% on 1 panels (irs_soi_county); 8 not assessable: cms_nursing_homes, ncua_credit_unions, clean fit not identifiable <br> **anchored, those same 380 cases:** 0 of 10 assessable = 0.0% on 1 panels (irs_soi_county); 8 not assessable: cms_nursing_homes, ncua_credit_unions, clean fit not identifiable | **FAIL** |

**Gate A is not green.**

## 4a - keys broken beyond doubt

| Procedure (levels) | v0.5.0 | this run | |
|---|---|---|---|
| `positional_rekey` (all levels) | - | - | no comparable cases | - |
| `within_period_shuffle` (all levels) | - | - | no comparable cases | - |
| `partial_corruption` (0.5) | - | - | no comparable cases | - |
| `entity_merge` (0.05, 0.1) | - | - | no comparable cases | - |

Not comparable with v0.5.0, which never saw cms_nursing_homes, eicu_demo_labs, faostat_crops, fdic_banks, gss_panel_2010, ipeds_institutions, irs_soi_county, nces_ccd_wa, ncua_credit_unions:

| Procedure (levels) | this run | |
|---|---|---|
| `positional_rekey` (all levels) | 0.000 | 9 cases, not scored |
| `within_period_shuffle` (all levels) | 0.011 | 90 cases, not scored |
| `partial_corruption` (0.5) | 0.878 | 90 cases, not scored |
| `entity_merge` (0.05, 0.1) | 0.000 | 180 cases, not scored |

**unanchored, the same 380 of 3492 cases:**

| `positional_rekey` (all levels) | - | - | no comparable cases | - |
| `within_period_shuffle` (all levels) | - | - | no comparable cases | - |
| `partial_corruption` (0.5) | - | - | no comparable cases | - |
| `entity_merge` (0.05, 0.1) | - | - | no comparable cases | - |

Not comparable with v0.5.0, which never saw cms_nursing_homes, fdic_banks, irs_soi_county, nces_ccd_wa, ncua_credit_unions:

| Procedure (levels) | this run | |
|---|---|---|
| `positional_rekey` (all levels) | - | 0 cases, not scored |
| `within_period_shuffle` (all levels) | - | 0 cases, not scored |
| `partial_corruption` (0.5) | 1.000 | 22 cases, not scored |
| `entity_merge` (0.05, 0.1) | - | 0 cases, not scored |

**anchored, those same 380 cases:**

| `positional_rekey` (all levels) | - | - | no comparable cases | - |
| `within_period_shuffle` (all levels) | - | - | no comparable cases | - |
| `partial_corruption` (0.5) | - | - | no comparable cases | - |
| `entity_merge` (0.05, 0.1) | - | - | no comparable cases | - |

Not comparable with v0.5.0, which never saw cms_nursing_homes, fdic_banks, irs_soi_county, nces_ccd_wa, ncua_credit_unions:

| Procedure (levels) | this run | |
|---|---|---|
| `positional_rekey` (all levels) | - | 0 cases, not scored |
| `within_period_shuffle` (all levels) | - | 0 cases, not scored |
| `partial_corruption` (0.5) | 0.000 | 22 cases, not scored |
| `entity_merge` (0.05, 0.1) | - | 0 cases, not scored |

Unsafe acceptance is reason-aware here: a `warn` whose reason is evidence
against the key is a flag. v0.5.0 had no such reasons and its `warn` counts as
acceptance, so the comparison favours v0.5.0 where it differs.

## 4b - lightly damaged keys

| Procedure and level | Panels >= 20 entities | Result | |
|---|---|---|---|
| `partial_corruption` 0.01 | 9 panels | 76 of 80 assessable; missed ipeds_institutions (6/10); 8 not assessable: fit not identifiable | **fail** |
| `partial_corruption` 0.02 | 9 panels | 76 of 80 assessable; missed ipeds_institutions (6/10); 10 not assessable: fit not identifiable | **fail** |
| `partial_corruption` 0.05 | 9 panels | 25 of 80 assessable; missed cms_nursing_homes (0/10), faostat_crops (7/10), fdic_banks (0/10), gss_panel_2010 (4/10), ipeds_institutions (0/10), irs_soi_county (0/10), nces_ccd_wa (5/10), ncua_credit_unions (9/10); 10 not assessable: fit not identifiable | **fail** |
| `partial_corruption` 0.1 | 9 panels | 20 of 80 assessable; missed cms_nursing_homes (0/10), faostat_crops (7/10), fdic_banks (0/10), gss_panel_2010 (2/10), ipeds_institutions (0/10), irs_soi_county (0/10), nces_ccd_wa (5/10), ncua_credit_unions (6/10); 10 not assessable: fit not identifiable | **fail** |
| `partial_corruption` 0.2 | 9 panels | 15 of 80 assessable; missed cms_nursing_homes (0/10), faostat_crops (8/10), fdic_banks (0/10), gss_panel_2010 (0/10), ipeds_institutions (1/10), irs_soi_county (0/10), nces_ccd_wa (1/10), ncua_credit_unions (5/10); 10 not assessable: fit not identifiable | **fail** |
| `entity_merge` 0.01 | 9 panels | 10 of 10 assessable; 80 not assessable: fit not identifiable | **fail** |

**unanchored, the same 380 of 3492 cases:**

| `partial_corruption` 0.01 | 4 panels | 21 of 21 assessable | ok |
| `partial_corruption` 0.02 | 4 panels | 17 of 17 assessable | ok |
| `partial_corruption` 0.05 | 4 panels | 3 of 21 assessable; missed cms_nursing_homes (0/4), fdic_banks (0/3), irs_soi_county (0/10), ncua_credit_unions (3/4) | **fail** |
| `partial_corruption` 0.1 | 3 panels | 2 of 18 assessable; missed cms_nursing_homes (0/5), irs_soi_county (0/10), ncua_credit_unions (2/3) | **fail** |
| `partial_corruption` 0.2 | 4 panels | 0 of 17 assessable; missed cms_nursing_homes (0/4), fdic_banks (0/1), irs_soi_county (0/10), ncua_credit_unions (0/2) | **fail** |

**anchored, those same 380 cases:**

| `partial_corruption` 0.01 | 4 panels | 21 of 21 assessable | ok |
| `partial_corruption` 0.02 | 4 panels | 17 of 17 assessable | ok |
| `partial_corruption` 0.05 | 4 panels | 3 of 21 assessable; missed cms_nursing_homes (0/4), fdic_banks (0/3), irs_soi_county (0/10), ncua_credit_unions (3/4) | **fail** |
| `partial_corruption` 0.1 | 3 panels | 3 of 18 assessable; missed cms_nursing_homes (1/5), irs_soi_county (0/10), ncua_credit_unions (2/3) | **fail** |
| `partial_corruption` 0.2 | 4 panels | 0 of 17 assessable; missed cms_nursing_homes (0/4), fdic_banks (0/1), irs_soi_county (0/10), ncua_credit_unions (0/2) | **fail** |


**4d - panels with no v0.5.0 baseline** (cms_nursing_homes, eicu_demo_labs, faostat_crops, fdic_banks, gss_panel_2010, ipeds_institutions, irs_soi_county, nces_ccd_wa, ncua_credit_unions), bar 0.010:

| Procedure (levels) | unsafe acceptance | cases | not assessable | |
|---|---|---|---|---|
| `positional_rekey` (all levels) | 0.000 | 9 | 0 | pass |
| `within_period_shuffle` (all levels) | 0.011 | 90 | 0 | **FAIL** |
| `partial_corruption` (0.5) | 0.878 | 90 | 0 | **FAIL** |
| `entity_merge` (0.05, 0.1) | 0.000 | 180 | 0 | pass |

**unanchored, the same 380 of 3492 cases:**


**4d - panels with no v0.5.0 baseline** (cms_nursing_homes, fdic_banks, irs_soi_county, nces_ccd_wa, ncua_credit_unions), bar 0.010:

| Procedure (levels) | unsafe acceptance | cases | not assessable | |
|---|---|---|---|---|
| `positional_rekey` (all levels) | - | 0 | 0 | no cases |
| `within_period_shuffle` (all levels) | - | 0 | 0 | no cases |
| `partial_corruption` (0.5) | 1.000 | 22 | 0 | **FAIL** |
| `entity_merge` (0.05, 0.1) | - | 0 | 0 | no cases |

**anchored, those same 380 cases:**


**4d - panels with no v0.5.0 baseline** (cms_nursing_homes, fdic_banks, irs_soi_county, nces_ccd_wa, ncua_credit_unions), bar 0.010:

| Procedure (levels) | unsafe acceptance | cases | not assessable | |
|---|---|---|---|---|
| `positional_rekey` (all levels) | - | 0 | 0 | no cases |
| `within_period_shuffle` (all levels) | - | 0 | 0 | no cases |
| `partial_corruption` (0.5) | 0.000 | 22 | 0 | pass |
| `entity_merge` (0.05, 0.1) | - | 0 | 0 | no cases |

## Every rate, split by whether the tool could judge the panel

| Population | cases | unsafe acceptance | flag rate | inconclusive | false rejection |
|---|---:|---|---|---|---|
| panels it can judge (>= 20 entities) | 3437 | 0.372 | 0.387 | 0.204 | 0.000 |
| panels it structurally cannot | 1 | 0.000 | 0.000 | 1.000 | - |

The two lines are never added. A case on a panel below the entity floor
cannot go wrong, because the tool never answers it.

## Headline, with abstention beside every rate (4c)

| Run | unsafe acceptance | flag rate | inconclusive | false rejection |
|---|---|---|---|---|
| v0.5.0 | 0.129 | - | 0.699 | 0.000 |
| v0.6.0-gateA (criterion 4 as written: failed) | 0.292 | - | 0.320 | 0.000 |
| none | 0.372 | - | 0.209 | 0.000 |
