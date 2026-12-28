# Domain packs: development evaluation plan (final, written before the run)

Written 2026-12-01 on branch `eval/packs-eval` at `d59c53a` (release/0.7.0),
and committed before `validation/harness/packs_eval.py` exists or any pack
has been run on any panel. Supersedes `plan_draft.md`, which stays as the
record of what was proposed; every departure from it is listed in section 9.
The machine-readable copy is `plan.json`; where the two differ, `plan.json`
governs.

## 1. What is frozen

- Pack code: `paneldx/packs/*.py` at `d59c53a`. SHA-256 over the sorted file
  names and bytes (`name`, NUL, bytes, for each file in name order):
  `70ea4c6a7879e0df49f7ce67fbcc9f210f13f64622821c683c17e90e5d39a1b5`.
  Every pack is `v1`. Rule ids, roles, names, limits, floors (0.02 / 0.05), the
  factor of two, `alpha` = 0.05 and the binomial tests are not changed by
  anything this run measures. The run records the hash and stops if it differs.
- Corruption code: `validation/harness/corruptions.py`, SHA-256
  `86bdbb2ae01f4d4c9cb891cc8c9539f7bcde137ed350789f7ed8e2daffdd9471`.
- Policy: `paneldx.policy.DEFAULT_KEY_POLICY` as shipped (minimum 20 entities
  or steps, `alpha` 0.05). `validate_key(..., n_shuffles=3)`, the development
  profile's setting.
- One-sided 95% Clopper-Pearson upper bounds:
  `paneldx.sources.clopper_pearson_upper(k, n, delta=0.05)`.

## 2. Data: what may be opened

Only the 13 panels with role `development` or `calibration` in
`validation/manifests/datasets.json`, loaded by
`validation.harness.cases.load_panel` (SHA-256 checked, `drop_columns`
dropped, held_out_3 bytes refused) under their documented `entity_key` and
`time_column`: grunfeld, emplUK, produc, gasoline, beijing_air_quality,
online_retail_ii, electricity_load (development); cigar, crime, laborsupply,
parity, snmesp, sumhes (calibration). The run refuses any other role.

Not opened, any role: held_out, held_out_2, held_out_3 (this includes
`eicu_demo_labs`, the eICU demo the draft proposed), the locked tests,
`external` (`mimic_iv_demo_omr`: the draft's section 6 excludes it from every
role, and the manifest reserves it for the cross-domain evaluation at the 0.7
freeze), case_study, the prevalence registry panels
(`tests/validation/data/prevalence/`), the natural-experiment cases, the E1 and
held-out bundles and `real_source`.

What was looked at before this plan was written: the manifest (documentation,
keys, shapes, families), each file's header line, and - while listing headers
- each file's first data row. No statistic of any panel was computed. A
name-only role inventory (`paneldx.packs.matching.named_like` on the header
names, no values read) gave exactly two name matches, used below as
predictions: laborsupply `age` -> `hospital.age`, snmesp `k` ->
`lab.potassium`.

## 3. Which packs can be evaluated with local data

Role maps are written from the plm documentation of each panel and its
schema. No column is derived.

| Pack | Local panel with a mapped role | Rules that can run | Verdict on evaluability |
|---|---|---|---|
| `hospital` | laborsupply (PSID, family `psid`): `age` = "age" of the household head in years, key `id`, period `year` (1979-1988) | `hospital.age_advances_with_time` only | **one rule, one panel, one family** |
| `lab` | none: no panel holds a laboratory analyte. snmesp `k` is "log of real capital stock" and is named like potassium; it is a suggestion test case (section 7), never a lab measurement | none | **cannot be evaluated**; all 18 rules stay warn-only |
| `finance` | none: no CIK, PERMNO, PERMCO, GVKEY, first-listing date or ticker | none | **cannot be evaluated**; all 6 rules stay as they are |
| `geography` | registries carry no natural rate by design (a registry finding never moves a verdict) | not measured, as in the draft | not applicable |
| `education_hr` | none: no birth year, hire date, enrolment date, tenure or grade | none | **cannot be evaluated**; all 7 rules stay warn-only |

The other ten hospital rules (birth date, sex and death date invariant; the
four death and birth orderings; overlapping stays; admission before
discharge; visit count) have no local panel and stay warn-only.

Considered and rejected: a birth year derived from laborsupply as
`year - age`. Age at interview moves by 0 or 2 between annual interviews when
the interview date moves across the birthday, so the derived column breaks
`education_hr.birth_year_invariant` by construction; its rate would measure
the derivation, not the rule.

## 4. Natural rate of a rule under the correct key

For every (rule, panel) pair in section 3 - here
(`hospital.age_advances_with_time`, laborsupply) - with no corruption:

1. `run_packs(df, ["id"], "year", [hospital.PACK], pack_map={"age": "age"},
   policy=DEFAULT_KEY_POLICY)`: the shipped counting, nothing re-implemented.
2. Record `checked` (n, steps), `violations` (k), k/n, the one-sided 95%
   Clopper-Pearson upper bound, the v1 outcome and lines, and the first ten
   violating entities.
3. Descriptive only: the deviation (change in age less elapsed years) of every
   violating step, tabulated, so a reader can see whether natural violations
   look like data entry (one step of +-2) or like another person (large jumps).
4. A rule's candidate natural rate is the **largest** upper bound across its
   panels, with that panel's rate, the total n and the panel ids:
   `NaturalRate(rate, upper, n, measured_on, method="one-sided 95%
   Clopper-Pearson upper bound, plan domain_packs/plan.json")`.

## 5. The pre-written promotion rule

A rule moves from warn-only to contradiction-capable - its `NaturalRate` is
written into the rule and the pack's version becomes `2` - only if **all** of:

- **P1 coverage**: measured (outcome neither `too_few` nor `not_run`) on at
  least two panels from at least two families (`family_id`), with at least
  1,000 units in total. (The draft's rule, also stated in
  `docs/domain-packs.md`.)
- **P2 usable rate**: the candidate upper bound U is at most 0.25, so the
  contradiction line max(floor, 2U) is at most one half.
- **P3 no false contradiction**: with the candidate `NaturalRate` installed
  (descriptive copy of the pack, never shipped), the rule reaches
  `contradiction` on **zero** correct-key cases (section 6) on every measured
  panel.
- **P4 detection**: with the candidate installed, the rule reaches
  `contradiction` on every `within_period_shuffle` case on every measured
  panel whose shuffle achieved its effect.

A rule that fails any of these keeps `natural=None`; its measured numbers are
published in the results and in `docs/domain-packs.md`, and are not written
into the pack.

**Prediction, stated before the run:** P1 cannot hold for any rule - the only
measurable rule has one panel from one family - so **no rule is promoted** and
no pack version changes, whatever the measurement shows. P2 to P4 are still
computed and reported, so the next measurement knows what to expect.

## 6. Detection on planted key damage, and false alarms on correct keys

On each panel with an evaluable rule (laborsupply), the development
corruption plan (`validation/harness/corruptions.py`, protocol levels, seeds
0-9; a deterministic corruption once), each case scored as
`validation/harness/cases.py` scores it (`case_expectation`, `outcome_of`):

| Corruption | Levels | Expectation |
|---|---|---|
| none (the correct key) | - | key correct |
| positional_rekey | 1.0 (deterministic) | broken key |
| within_period_shuffle | 1.0 | broken key |
| partial_corruption | 0.01, 0.02, 0.05, 0.1, 0.2, 0.5 | broken key |
| late_window_damage | 0.1, 0.2, 0.5, 1.0 | broken key |
| entity_merge | 0.01, 0.05, 0.1 | broken key |
| entity_split | 0.01, 0.05, 0.1 | broken key |
| panel_attrition | 0.05, 0.1, 0.2 | key correct |
| period_gaps | 0.05, 0.1, 0.2 | key correct |
| missing_entity_keys | 0.005, 0.01, 0.02, 0.05, 0.1 | key correct |
| missing_time_values | 0.005, 0.01, 0.02, 0.05, 0.1 | key correct |

`rng = corruptions.rng_for(panel, corruption, level, seed)`. A case whose
corruption did not achieve what was asked is `no_effect` and not counted.

Per case:

1. The rule as shipped (v1, warn-only): outcome, n, k, rate.
2. The rule with the candidate `NaturalRate` installed (descriptive): outcome.
3. `validate_key(df, key, time, n_shuffles=3)` once, then a deep copy with
   `keys.apply_packs(..., packs=[hospital v1], pack_map={"age": "age"})`:
   status and reason without and with the pack, scored by `outcome_of`.

Reported, never pooled with the 0.6.0 benchmark:

- detection: share of counted broken-key cases where the rule warns (v1) /
  would contradict (candidate), per corruption;
- **pack false alarms**: share of counted correct-key cases where any
  key-dependent rule warns or contradicts;
- inconclusive rate, unsafe acceptance and false rejection with and without
  the pack.

Gates (from the draft, fixed here): G1 false rejection 0 with the pack; G2 pack
false alarms at most 5% of correct-key cases; G3 the inconclusive rate falls on
at least half the panels whose pack matched two or more roles - **not
applicable**, as the hospital pack matches one role on laborsupply. Gate results
are reported; they change no rule (promotion is section 5 only).

Predictions: the rule warns on the shuffle and the positional rekey (another
person's age is years away); it cannot see `entity_split` (each half is one
person) and is expected to hold on every split case; small partial
corruption and merge levels touch too few steps to cross a 2% warning line.

## 7. Pack suggestion: mis-matches on every local panel's columns

Suggestion runs in every `audit` (`AuditResult.pack_suggestions`) and the CLI
prints confident suggestions. On each of the 13 panels:

- `suggest_packs(df, key, time)` (an audit given the key) and
  `suggest_packs(df, [], time)` (an audit that discovers the key), recorded
  with `confident`;
- `match_pack(df, pack, key, time)` for every pack: every role matched by
  name and type, every role named like a column whose type check failed (with
  the reason), every ambiguity;
- for every column named like a role, the statistic each constant tests:
  share of the 500-value sample with the role's type (`TYPE_SHARE` 0.90),
  distinct values (`MAX_CATEGORIES` 20), share of whole years in
  `YEAR_RANGE` (1800-2100), and the matched signature roles against
  `Pack.min_signature`.
- Recall check, the only one local data allows: parity's `country` ("country
  codes", plm) mapped explicitly to `geography.iso3`; whether the values fit,
  and whether any suggestion found it without the map.

**Ground truth, written now.** No panel belongs to the hospital, lab, finance
or education/HR domain, so the correct suggestion for every panel is "none",
except that geography is applicable to parity if its codes are ISO 3166-1
alpha-3. A role match is correct when the plm / UCI documentation of the
column describes the role's quantity. Judgements for the predicted matches:
laborsupply `age` -> `hospital.age` correct (age in years); snmesp `k` ->
`lab.potassium` **wrong** (log of real capital stock). Any other match is
judged by the same sentence and quoted in the summary.

Metrics: confident mis-match rate = panels with a confident suggestion of a
non-applicable pack / 13, per key setting; any-suggestion mis-match rate
(confident or not; `pack_suggestions` keeps both); role-level mis-match rate =
wrong role matches / all role matches.

**Frequent** (pre-written): a confident mis-match on any panel, or more than
one third of role matches wrong. If frequent, a change is **recommended** in
the summary and in `docs/domain-packs.md`, and not applied. The constants
(`TYPE_SHARE`, `MAX_CATEGORIES`, `YEAR_RANGE`, `min_signature`) are not
selected by this run: what it showed goes into their notes in
`validation/thresholds.json`; their basis stays `unjustified`.

## 8. What the run may change (and nothing else)

- Pack rules: only by section 5. Predicted: nothing.
- `validation/feature_status.json`:
  - Pack suggestion (`suggest_packs`, `Suggestion`, `Match`, `PACKS`) is split
    from `domain_packs` into its own feature, `pack_suggestion`, and becomes
    `development` (evaluated on development data, results committed). Its
    default-on criterion: **S1** no confident mis-match on any of the 13
    panels under either key setting. If S1 holds, the known-finding entries
    for these four capabilities are retired (`KNOWN_ON_BY_DEFAULT` in
    `tests/unit/test_feature_status.py` and the register's `finding` text);
    if not, they stay strict-xfail findings with the run's result as reason.
  - `domain_packs` becomes `development` only if every pack with key-dependent
    rules (hospital, lab, finance, education_hr) has at least one rule measured
    under this plan. Predicted: it stays `experimental`; its evidence gains
    this plan and its results.
- `docs/domain-packs.md`, `docs/limitations.md`, `CHANGELOG.md` (Unreleased):
  the measured numbers, what could not be evaluated, and any recommendation.

## 9. Departures from the draft

- **Panels.** The draft's candidates (eICU demo, UCI diabetes 130, PhysioNet
  2019 set B, SEC financial statement data, ECLS-K, Texas salary files, the
  federal workforce FOIA files) are not local, and this evaluation uses local
  data only. The draft's section 6 excluded the registered panels as
  candidates for *new* pack panels, to keep pack measurement from adding to
  their use; this plan uses the development and calibration panels because
  they are the only local data whose role allows development measurement. The
  eICU demo has since been registered as held_out_3 (`eicu_demo_labs`) and
  could not be used in any case.
- **Abstention effect.** Measured per case with `apply_packs` on one
  `validate_key` result instead of two `validate_key` calls (identical by
  construction: packs read the rows only and are applied after the
  measurement).
- **Promotion rule.** P2 to P4 are added to the draft's coverage rule P1.
- **Suggestion** is evaluated (the draft did not cover it).
