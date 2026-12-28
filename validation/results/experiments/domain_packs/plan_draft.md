# Domain packs: development evaluation plan (DRAFT, not preregistered)

Status: draft, written 2026-11-29 with the packs at `paneldx/packs/` v1 on
branch `feat/domain-packs`. **Nothing here has been run.** No candidate panel
below has been downloaded, opened or passed through paneldx; every statement
about a candidate is from its public documentation and must be re-checked when
the plan is frozen. Design: `docs/domain-packs.md`.

## 1. Questions

1. **Natural rates.** For each key-dependent rule, how often is it broken on
   real panels whose key is correct? This is the number that lets a rule
   contradict a key (`NaturalRate` in `paneldx/packs/rules.py`); until it is
   measured every rule is warn-only.
2. **Effect on abstention.** On development panels of each domain, with the
   corruption benchmark's damage applied, how much do packs lower the
   inconclusive rate and the unsafe-acceptance rate, and at what cost in
   warnings on correct keys?

Geography (and the ticker registry) need no natural rate: a registry finding
never moves a verdict. They are not measured here at all - see section 6 for
why that also keeps them clear of the natural-experiments study.

## 2. What is fixed before any measurement

- The pack code: `paneldx/packs/` at the commit that freezes this plan, its
  SHA-256 over the sorted files, and each pack's version (`v1`). Rule ids,
  names, limits, floors (0.02 / 0.05), the factor of two, `alpha` = 0.05 and the
  binomial tests are not changed by anything this plan measures.
- Per panel: the documented correct key, the period column, the **role map**
  (`pack_map`) and every derived column with the script that derives it,
  written from documentation and schema only.
- What may be looked at before the run, mirroring
  `exp/prevalence-registry:validation/prevalence/criteria.md` section 1:
  documentation, schema, row/entity/period counts, SHA-256. No values, no
  per-entity statistic.

## 3. Natural-rate procedure

For every rule, on every development panel where its roles are mapped, under
the correct key and with no corruption:

1. `run_packs(df, key, time, [pack], pack_map=..., policy=DEFAULT_KEY_POLICY)`
   - the shipped counting, nothing re-implemented.
2. Record `checked` (n), `violations` (k), and the one-sided 95%
   Clopper-Pearson upper bound on k/n.
3. The rule's natural rate is the **largest** upper bound across its panels
   (rate and n reported beside it), recorded as `NaturalRate(rate, upper, n,
   measured_on, method)` in a new pack version (`v2`).
4. A rule stays unmeasured (warn-only) unless it was measured on at least two
   panels from two families with at least 1,000 units in total.
5. Every k > 0 is reported with the first ten entities, so a reader can see
   whether the "natural" violations are data entry, re-hire, re-registration,
   or a key problem in the source itself.

## 4. Effect on abstention

The development corruption plan (`validation/harness/cases.py`, development
profile: positional rekey, within-period shuffle, entity merge, entity split,
late-window damage, partial corruption; attrition, gaps and missing values on
the correct key), run on each panel twice: without packs and with the panel's
pack and role map. Reported per panel, never pooled with the 0.6.0 benchmark:

- inconclusive rate, unsafe acceptance (reason-aware; `pack_rule_violated`
  counts as a flag through `paneldx.verify.DAMAGE_REASONS`), and false
  rejection, each with and without packs;
- **pack false alarms**: the share of correct-key cases (including attrition,
  gap and missing-value variants) on which a pack rule warns or contradicts;
- once natural rates exist (v2), the same with contradictions enabled.

Gates to be fixed in the frozen plan (proposed): false rejection 0 on every
panel with packs; pack false alarms at most 5% of correct-key cases per panel;
the inconclusive rate falls on at least half the panels whose pack matched two
or more roles. Predictions are to be written per panel before the run.

## 5. Candidate development panels (public, not yet opened)

Each needs, at freeze: download URL, licence, SHA-256, family id, key, period,
role map and derived columns. "Access" is from documentation and must be
verified; anything that turns out to need credentials, registration or a signed
agreement is dropped.

### Hospital (`hospital`)

| Candidate | Source / access (to verify) | Key, period | Roles it can feed |
|---|---|---|---|
| eICU Collaborative Research Database **demo** (`patient` table) | PhysioNet, open access demo (the full eICU-CRD is credentialed and is not a candidate) | `uniquepid`, stays ordered by `hospitaladmityear` and offsets | `sex` (gender), `age`; a derived `death_date` year from `hospitaldischargestatus = Expired` for `no_period_after_death` |
| Diabetes 130-US hospitals for years 1999-2008 | UCI Machine Learning Repository, dataset 296, CC BY 4.0 | `patient_nbr`, encounter order (`encounter_id`) | `sex` (gender); a derived expiry from `discharge_disposition_id` 11/19/20/21 for "no encounter after an expired discharge"; age band as a `Monotone` mapping |

Gap: neither carries calendar admission and discharge dates, so
`no_overlapping_stays`, `admission_before_discharge` and `birth_date_invariant`
have no public development panel here. They stay warn-only.

### Laboratory (`lab`)

| Candidate | Source / access (to verify) | Key, period | Roles |
|---|---|---|---|
| PhysioNet/Computing in Cardiology Challenge 2019 (early prediction of sepsis), **training set B only** | PhysioNet, open access, CC BY 4.0 | one file per patient (patient id), hourly `ICULOS` | creatinine, glucose, potassium, calcium, BUN (urea), bilirubin, AST, ALP, haemoglobin, haematocrit, WBC, platelets (wide hourly columns) |
| eICU-CRD demo `lab` table | PhysioNet, open access demo | `patientunitstayid` (or `uniquepid`), `labresultoffset` | sodium, potassium, creatinine, glucose, calcium, albumin, ALT, AST, ALP, bilirubin, urea, Hgb, Hct, MCV, WBC, platelets, after a documented pivot from long to wide |

Training set A of the 2019 challenge comes from Beth Israel Deaconess, the
hospital behind MIMIC; it is left out so that no development patient can also
be in the external `mimic_iv_demo_omr` panel's population.

### Finance (`finance`)

| Candidate | Source / access (to verify) | Key, period | Roles |
|---|---|---|---|
| SEC Financial Statement Data Sets (`sub.txt`), quarterly | SEC, public domain | `adsh` filings rolled up to (`cik`, `fy`) | `cik` under a name-based key (`name`) - the only public panel found that pairs a permanent filer id with a non-permanent label |

Gap: no public panel pairs historical tickers with a permanent security id
(CRSP and Compustat are licensed). `permno`, `permco`, `gvkey` and
`listing_date` stay warn-only unless a licensed extract is used under terms
that allow publishing the counts. Ticker-keyed public panels (for example the
SEC fails-to-deliver files) are **not** proposed: ticker reassignment is a
natural-experiments case kind (section 6).

### Education and HR (`education_hr`)

| Candidate | Source / access (to verify) | Key, period | Roles |
|---|---|---|---|
| ECLS-K:2011 public-use file | NCES, public-use download (verify that no licence is needed; the restricted-use file is not a candidate) | `CHILDID`, survey round | `birth_year` (child birth year), `grade_level` (grade per round) |
| Texas state employee salary files, successive releases | Texas Comptroller / Texas Tribune, public records | name + agency (no persistent id: the key is itself weak, which must be stated) | `hire_date` (employment date), `tenure` derived from it |
| U.S. federal civilian workforce records released to BuzzFeed News under FOIA (1973-2016) | public archive (verify whether a persistent pseudonymous id is included; without one it is dropped) | pseudonymous id, quarter | `tenure` (length of service), `grade_level` |

ECLS-K is an NCES product but not the Common Core of Data, the NCES family
reserved for held_out_3; the reservation names CCD and state enrolment files
only. This is to be confirmed against `exp/held-out-3` when it is committed.

### Geography (`geography`) and the ticker registry

None proposed. Registries carry no natural rate, and the candidate panels for
them (country-year, county-year, ticker-keyed) are exactly what the
natural-experiments study registers (section 6).

## 6. Exclusions, and how they were checked (2026-11-29)

Excluded, every role: all datasets and families in
`validation/manifests/datasets.json` - development (`grunfeld`, `emplUK`,
`produc`, `gasoline`, `beijing_air_quality`, `online_retail_ii`,
`electricity_load`), calibration (`cigar`, `crime`, `laborsupply`, `parity`,
`snmesp`, `sumhes`), held_out (`males`, `usseatbelts`, `municipalities`,
`airfare`, `jtrain`, `murder`), external (`mimic_iv_demo_omr`, family
`physionet_mimic_iv_demo`), case_study (`popnet`), held_out_2 (`wdi_population`,
`imf_weo`, `bea_state_income`) - and their second sources as listed in the
prevalence criteria section 6 (plm/AER/wooldridge Rdatasets in full, PWT, PSID,
NLSY, FARS, FBI UCR, FRED/BLS CES, BLS LAUS, CDC Tax Burden on Tobacco, WDI, IMF
WEO, BEA, Census population estimates, UN WPP, MIMIC-IV demo or full).

Branches, read with `git show <branch>:<path>` from this worktree:

- `exp/held-out-3`: at `ec1ed8f`, the same commit as `release/0.6.0`; **no
  held_out_3 registration is committed yet**. The families reserved for it are
  named in `exp/prevalence-registry:validation/prevalence/criteria.md` and
  `exp/natural-experiments:validation/natural/criteria.md`: NCES Common Core of
  Data and state education agency enrolment files, FDIC BankFind / call
  reports, FFIEC NIC, IPEDS, CMS nursing home provider information, FAOSTAT,
  USDA FAS PSD, Eurostat NUTS-2 regional population. None is a candidate above.
- `exp/prevalence-registry` (`aebf5e9`): only `validation/prevalence/criteria.md`;
  `candidates.json`, `excluded.json` and `llm_training_exclusion.json` are not
  committed yet. Its discovery covers Kaggle, Socrata/CKAN government portals,
  Harvard Dataverse, OpenML, Zenodo, UCI and R/Python collections, so the UCI
  diabetes panel and any Kaggle copy of a candidate could be registered there.
  **At freeze, every candidate (and its family) is checked against
  `candidates.json` and `llm_training_exclusion.json`, and dropped on overlap**;
  the prevalence study's population matters more than one development panel.
- `exp/natural-experiments` (`af604af`): only `validation/natural/criteria.md`;
  `cases.json` and `plan.json` are not committed yet. Its case kinds are
  territorial changes, county FIPS changes, ticker recycling and registry code
  reuse in public country-year, county and ticker-keyed panels. No such panel is
  proposed here, and at freeze every candidate is checked against `cases.json`.
  One further point for that study: the geography and finance registries in
  this branch are built from the same kind of official records it uses as truth
  (ISO 3166-3, the Census county change lists, issuer ticker changes). If it
  runs 0.7.0 with packs, a registry flag must be scored as a lookup in the
  official record (its Stage 2 analogue), never as a Stage 1 detection; with
  packs off (the default) nothing changes.

## 7. What would change the packs

Only this plan's measured natural rates, written into a new pack version. A
rule found to be wrong in kind (for example `hire_date_invariant` broken mostly
by documented re-hires) is changed in a new version **before** its rate is
measured again, and the change and its reason are recorded here. Nothing seen
on a held-out, external, held_out_2, held_out_3, prevalence or
natural-experiment panel changes a rule.
