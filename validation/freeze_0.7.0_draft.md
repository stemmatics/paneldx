# 0.7.0 method freeze: decisions for review (draft, 2026-12-08)

**Status: draft for the maintainer. Nothing here is binding until it is
committed in the freeze commit.** It fills every `TODO (0.7.0 freeze)` of the
three preregistered studies that run on the frozen code: prevalence half A,
the natural-experiments study and the `held_out_3` locked test. Each decision
gives what is proposed, why, and whether it needs your call. It was written
from the plans, the code and the development results only: no `held_out_3`
panel, no prevalence file of either half and no natural-experiments panel was
opened.

Items marked **[your call]** are choices I could not settle from the plans or
the results. The other items follow from what is already preregistered or from
the code as it stands.

---

## 0. Order of work and what blocks the freeze

1. **Code that must exist before the freeze** (none of it exists yet):
   - `scripts/prevalence/run_half.py`: the half-A runner (section 1.9 below).
     It is tested on development panels only.
   - `validation/harness/locked_070.py`: the `held_out_3` runner (section 3),
     modelled on `locked_final.py`, refusing every role but `held_out_3` and
     checking the bundle against `bundle.json` and the manifest.
   - `scripts/prevalence/verification.py`: draws the verification samples and
     builds the blind review queue (section 1.6).
2. **Release candidate.** The CHANGELOG `[Unreleased]` section becomes
   `[0.7.0]`, the version is set, and the commit that does it is the **method
   freeze commit**. After it, `git diff <freeze> -- paneldx/` must stay empty
   for every run below.
3. **One dated freeze commit** on top of it, before any run, containing:
   - the filled prevalence plan (section 1) and the leakage-gate output;
   - `validation/natural/freeze.json` (section 2);
   - protocol 3.34.0 (`held_out_3` registered, from
     `held_out_3/amendment_3.34.0_draft.md`, unchanged) and 3.35.0 (the
     `held_out_3` locked test, section 3), in `protocol.md` and
     `protocol.json`, with `validation/held_out_3/plan.json`;
   - a line in `preregistration_ledger.md` for each.
4. **Runs, once each:** natural experiments, `held_out_3`, prevalence half A.
   Order does not matter; none reads another's results.
5. **Human verification of half A** (section 1.6), then results, Paper 1, and
   the release (push, tag, PyPI, Zenodo).

---

## 1. Prevalence study, half A (`validation/prevalence/plan_draft.md`)

### 1.1 paneldx version, commit and policy (section 4)

**Proposed.** paneldx 0.7.0 at the method freeze commit. `KeyValidationPolicy`
and `TrapPolicy` are the shipped defaults (`DEFAULT_KEY_POLICY`,
`DEFAULT_TRAP_POLICY`). The runner writes both as JSON (`dataclasses.asdict`)
into the run's `provenance.json`, with their SHA-256. The plan records the
commit and the two hashes.

*Why:* the study measures what a user of the release gets, and section 1.1
already fixes "every other argument at its default".

### 1.2 `n_shuffles` and `random_state` (section 4)

**Proposed.** `n_shuffles = 3`, `random_state = 0`: the values `validate_key`
gets inside `audit`, which does not expose them.

*Why:* the same reason as 1.1. The 200-shuffle publication profile is a
benchmark setting, not what `audit` runs. One effect to state in the plan: with
3 shuffles the shuffle null is coarse, so a borderline panel can land on either
side of `pass` and `warn`. It is reported as a limitation, not changed.

### 1.3 Which 0.7.0 features are on (section 4)

**Fixed already (1.1, 1.2):** one `audit(..., nonlinear=True, counters=True)`
call per candidate, packs suggested and not applied.

**Proposed for the rest.** Rank lock and the row-index exclusion are on, because
they are on by default. The break scan (`break_scan`) is off: it is opt-in and
in development, with no measured natural false-alarm rate. Source cards do not
apply: the prevalence run makes no lookups.

**[your call] A secondary pack arm.** Section 1.2 says packs are suggested and
not applied. Paper 1's argument for packs is that they turn "cannot tell" into
an answer on domain data. The only real-data evidence for that would come from
this run. The option: for each candidate where `suggest_packs` makes a confident
suggestion, also run `validate_key(..., packs="auto")` once, in the same run.
Report how the verdicts change (inconclusive to warn, pass to warn) as
descriptive results, never as a headline and never in the primary rate. Every
pack rule is warn-only in 0.7.0, so this arm cannot add a `fail`.

- *For:* it costs one extra key check on a handful of candidates, and it is the
  only real-data test of the packs.
- *Against:* it changes the wording of section 1.2. It adds verdicts no one
  verifies: the human samples are drawn from the primary verdicts only.
- *Recommendation:* include it, as descriptive only.

### 1.4 The verdict table (section 3), checked against the code

Section 3 says to check the table against the frozen release. **One correction
is needed:** the draft counts `no_within_entity_continuity` as `fail`. In the
current code it is `inconclusive` (`paneldx/classify.py:176`). Under the
half-A settings (no declared columns, no packs applied, no review, no anchor,
no break scan) the reasons that can occur are:

| Verdict | Counted as | Reasons possible in the half-A run |
| --- | --- | --- |
| `fail` | broken | `duplicate_entity_period`, `positional_key_detected`, `entity_discontinuity` |
| `warn` | suspect | `weak_support`, `persistence_only`, `partial_discontinuity`, `entity_split_suspected`, `positional_key_suspected` (rank lock, new in 0.7.0) |
| `inconclusive` | neither | `insufficient_evidence`, `no_within_entity_continuity`, `no_linkage_information` |
| `pass` | not broken | `supported` |

`declared_invariant_broken`, `declared_monotone_broken`, `pack_rule_*`,
`reviewed_*`, `anchor_*` and `entity_break_suspected` cannot occur in the
primary run. If the pack arm (1.3) is adopted, `pack_rule_violated` can occur
there only. The runner records any reason outside this table as `error`, so a
surprise cannot be filed silently.

### 1.5 Declared columns, composite keys, budget (section 4)

- **Declared invariant and monotone columns: none.** This is the plan's default
  already. Recorded as decided.
- **Composite keys.** 40 of the 278 half-A candidates have a list as
  `entity_column`. `audit` and `validate_key` accept a list as `key`, so these
  are passed unchanged and nothing is converted. No half-A candidate is World
  Bank raw JSON (file types: 248 csv, 16 tab, 9 parquet, 5 xlsx), so no
  conversion code is needed. The runner reads each file with the reader the
  registry records.
- **Compute budget.** One subprocess per candidate, with a hard limit of **3,600
  seconds** wall time and the Kaggle session's memory. A candidate that exceeds
  it is `error / timeout`. **[your call]** One hour is a guess. The non-linear
  screen samples rows, and the registry already excluded files over its size
  cap. A lower limit risks turning slow-but-fine panels into errors; a higher
  one risks the sessions.
- **Where it runs.** On Kaggle, in 4 private shards. Shards are fixed by
  `sha256("20261129:shard:<id>") mod 4`, so the assignment is known before the
  run. A shard stopped by Kaggle (not a timeout) resumes from its recorded
  outcomes with identical settings, which is not a re-run (as in criteria
  S3.5). **The uploaded data bundle holds half A's files only**, so half B is
  never opened, even by accident (plan rule 7).

### 1.6 Human verification (section 5)

**Sample sizes.** The plan fixes `min(60, n)` from `fail`, `min(60, n)` from
`warn` and `min(60, n)` from `pass`. It allows raising n before the run, and
forbids lowering it after.

**[your call] Sample the inconclusives too.** The plan does not sample
`inconclusive`. The roadmap's motivating figure is about 57% inconclusive on
domain data. If half A looks anything like that, the corrected prevalence (1.7)
can only be given as an interval that is wider by the whole inconclusive share,
because nothing says how many inconclusives are broken. Proposal: add
`min(60, n)` from `inconclusive` (errors excluded), in the same blind queue.

**[your call] Reviewer budget.** With every stratum full, that is up to 240 key
reviews plus up to 60 leakage reviews (5.1). At an estimated 15 to 30 minutes a
case, that is about 75 to 150 hours of reviewing.

- Plan as written (no inconclusive sample): up to 180 key reviews plus 60
  leakage reviews.
- Smaller option: 60 fail, 40 warn, 60 pass, 40 inconclusive, plus 60 leakage
  reviews.

Sizes can only be lowered now, before the run.

**[your call] Who reviews.** The reviewer must not see paneldx's verdict.
`verification.py` writes a shuffled queue holding the dataset, its
documentation links, the key and time columns, and the look-up list, with no
verdict. It is the maintainer, or someone the maintainer names. An LLM is not a
reviewer: Paper 1 is LLM-free, and the labels are the study's ground truth.
Optionally, a second reviewer labels a random 20% for agreement (Cohen's
kappa, reported).

**The written key-review protocol** (the plan's TODO; half B reuses it
unchanged):

1. Read the publisher's documentation of the dataset and of the ID column:
   what entity it names, who issues it, and whether codes are documented as
   reused, recoded or reassigned over the file's period.
2. Look up **five named entities**, drawn by `verification.py` with seed
   `20261129` from IDs present in at least two periods. For each, check against
   the issuer's documentation or registry that the ID names the same entity in
   its first and last period in the file. Record what was checked and the URL.
3. Check whether the issuer documents any entity merge, split or recode inside
   the file's period that the ID column would carry (for example a country
   split or a county code change).
4. Label the key:
   - `broken`: a documented reuse, recode or reassignment inside the file's
     period, or a looked-up entity that is a different thing in two periods.
   - `not broken`: the documentation defines a stable identifier, and all five
     look-ups agree.
   - `cannot tell`: neither, for example no documentation or look-ups that
     cannot be resolved.
5. Write one sentence of evidence per label. Labels are final when entered;
   the queue does not allow edits after the next case is opened.

**The written leakage-labelling protocol** (5.1's TODO):

1. Read the publisher's definition of the target and of the five columns the
   queue lists.
2. Label `leak` if a listed column is computed from the target, or is recorded
   after the target is known (for example a total that includes it, a later
   measurement, or an outcome code). Label `legitimate` if every listed column
   is documented as known before the target and is not computed from it.
   Otherwise label `cannot tell`.
3. Write one sentence of evidence.

### 1.7 The correction formula (section 5)

**Proposed change, with its reason.** The draft names Rogan-Gladen. That needs
the sensitivity and specificity of paneldx, which come from samples of known-broken
and known-intact keys. The plan's design samples **by verdict**, which gives
the share of broken keys within each verdict. The estimator that matches that
design is the two-phase (verdict-stratified) estimator:

    prevalence = sum over verdicts v of  w_v * q_v

- `w_v` is the share of eligible candidates with verdict v.
- `q_v` is the share labelled `broken` in v's sample (`cannot tell` left out of
  the denominator).

The 95% interval comes from a stratified bootstrap: resample candidates within
each verdict sample, 10,000 replicates, seed `20261129`, percentile interval.
`cannot tell` is shown as bounds: the estimate with every `cannot tell` counted
as `broken`, and as `not broken`. If the inconclusives are not sampled (1.6),
their stratum contributes `[0, w_inconclusive]` and the result is an interval,
not a point.

Rogan-Gladen, computed from PPV and miss rate, would need an assumption the
design does not support, so it is dropped rather than reported beside.

### 1.8 Text to update in the plan

- **1.1 leakage population:** extend "registry 1.0.0, S1, S2" to S3 and S4.
  They are under the same page-named-target rule (S2.6, S3.2, S4.3). The S4
  stratum is reported separately (S4.1).
- **Precision paragraph (section 5):** "about 200 candidates per half" becomes
  278 registered in half A. After eligibility, the headline half-width at
  p = 0.5 is about ±0.06.
- **Timeline (section 7):** the steps of section 0 above.

### 1.9 The runner (`scripts/prevalence/run_half.py`)

In order:

1. Refuse any half but A. Check the commit and the policy hashes against the
   plan, and the SHA-256 of every file against `candidates.json`.
2. Apply eligibility 2.1 in order.
3. Run the one `audit` call per eligible candidate, plus the pack arm if adopted.
4. Write `outcomes.jsonl` (one line per registered candidate, eligible or not)
   and `provenance.json`.
5. Compute section 1.2's descriptive statistics after eligibility only.

It never prints a panel value. Tested only on development panels before the
freeze.

### 1.10 Leakage gate (section 4)

0.7.0 trains, tunes and prompts no model, so no training, tuning or few-shot file
exists to check. The freeze commit records this as the gate's output: "0.7.0
uses no training data; nothing to check". The gate still binds 0.8.0 for both
halves.

---

## 2. Natural experiments (`validation/natural/freeze.json`)

The plan allows exactly one file before the run, with four entries. Proposed
values:

| Entry | Value |
| --- | --- |
| (a) `release_commit` | the method freeze commit of section 0, step 2 |
| (b) `code_sha256` | `natural.code_sha256()` at that commit, computed then (today's tree gives `458248c2…`, but it changes with any edit to `paneldx/`, `scripts/` or the harness) |
| (c) `pack_binding` | `cow_nmc` → `{"packs": "geography"}`, `qcew_county` → `{"packs": "geography"}`, `finra_monthly` → `{"packs": "finance"}`, `asa_airports` → none (no airport pack exists). This is what `paneldx.packs.validate_key_kwargs` returns today; `check_freeze` refuses the run if it differs at run time. |
| (d) split-pair relabelling | **no.** `KeyReport.split.pairs` is built as in 0.6.0 (no change since `release/0.6.0` in how the pairs are made), so `natural.split_pairs_labelled` maps them as planned. Confirmed at the freeze by running its unit test. |

Nothing here needs your call. The plan permits nothing else, and the binding
values are what the code returns.

---

## 3. `held_out_3`: the 0.7.0 locked test (protocol 3.35.0, proposed)

**Question.** On nine panels nobody in this project has used, does 0.7.0 do what
its release notes claim?

- The key check is unchanged in validity. Stage 1, as in 0.6.0.
- Domain packs warn on damaged keys and stay quiet on correct ones.
- Pack suggestion makes no confident wrong suggestion.
- A source error measured the way the guide now tells users ("measure e on a
  random sample of your own IDs") keeps the anchor's fail test valid on the
  other IDs.

**Not tested here:** the non-linear leakage screen (the panels have no declared
target; the prevalence study covers it) and the break scan (in development,
opt-in).

### 3.1 Stage 1: the key check, with and without packs

- **Benchmark.** `cases.py` on all nine panels, development profile as in
  3.33.0: seeds 0-9, 3 shuffles, every declared level, the same per-case
  records.
- **Gate A.** The eight Gate A criteria (`gate_a.py`) on `held_out_3` alone.
- **Arms**, each on identical cases:
  1. **none**: no pack. This is 0.7.0's default.
  2. **auto**: `packs="auto"`, what a user gets by asking for packs without
     configuring anything. It applies only confident suggestions.
  3. **named**: the domain's pack named, no column map. The mapping is fixed
     now from the registration's domains:
     - `faostat_crops`, `irs_soi_county` → `geography`
     - `fdic_banks`, `ncua_credit_unions` → `finance`
     - `cms_nursing_homes` → `hospital`
     - `eicu_demo_labs` → `hospital` and `lab`
     - `nces_ccd_wa`, `ipeds_institutions`, `gss_panel_2010` → `education_hr`

   **[your call]** Whether to add a fourth arm with a column map (`pack_map`)
   written now from the registered column lists. That shows the packs' best
   case. Against: the map is a per-panel method choice made with knowledge of
   the columns, and it is not what a user gets without effort. Recommendation:
   no fourth arm.
- **Numeric-only control** (registration, B4): each panel as a view with its
  semantic columns removed, arm **auto** only. Every pack must be silent.

### 3.2 Stage 2: anchor with a measured source error (3 second-source panels)

**Panels and lookups.** `faostat_crops` against USDA PSD, `nces_ccd_wa` against
WA OSPI, and `fdic_banks` against FFIEC CDR, through `paneldx.lookup` (rule
R1/R2/R3; R3 is the only value rule left).

**Lookup checks and tolerances (fixed 2026-12-08 from the publishers'
documentation only; no value of any entity was read).** Relative difference
`|a - b| / max(|a|, |b|)`:

| Panel | Check | Tolerance | Alignment fixed now | Documentation |
| --- | --- | --- | --- | --- |
| `fdic_banks` | Call Report Schedule RC item 12, total assets (thousands) | 0.01 | FFIEC `RCFD2170` where present, else `RCON2170`; the certificate link from the same quarter's POR file; an institution-quarter missing on either side is unresolved (R1), not a mismatch | FDIC BankFind field definitions (`ASSET`); FFIEC CDR notes on amended filings |
| `nces_ccd_wa` | total membership, all grades (October count) | 0.05, or an absolute gap of 10 students or fewer | school years 2017-18 to 2020-21 only: 2016-17 counted students in the funding district (EDFacts guidance changed in 2017-18), and NCES imputed Washington's 2021-22 membership; a suppressed OSPI total is unresolved, not a mismatch | OSPI Report Card data notes; NCES CCD survey design; NCES 2016-17/2017-18 membership guidance change; NCES 2021-22 preliminary file notes |
| `faostat_crops` | production (tonnes) | 0.25 | only wheat, maize, barley, sorghum, oats, rye, paddy rice (PSD rough), soybeans, rapeseed, sunflower seed, groundnuts in shell, cotton lint (480-lb bales × 217.72 kg); PSD year label Y maps to harvest year Y (northern hemisphere) or Y+1 (southern), by PSD's marketing-year table; PSD 1,000 t × 1,000; EU members after 1999/00 and ambiguous country units (China/Taiwan, Belgium-Luxembourg) excluded; sugar and coffee never used | USDA PSD FAQ (marketing years, sources, revisions); FAO QCL metadata (official statistics, imputation, harvest-year rule) |

The FAOSTAT check is coarse: it catches a wrong country, not a small
disagreement. Two points the documentation did not settle are recorded as
limitations: when BankFind takes up amended filings, and how Washington
counts tribal-compact, institutional and ALE students in each source.

If a crosswalk cannot be fixed from the code lists alone, that panel runs Stage 1
only, as the registration already says.

**Measuring e, as the guide tells users.** For each panel:

1. Draw a random sample of **m = 60 IDs**, seed `20261129`, under the documented
   key.
2. Build a source card on those IDs (`paneldx.sources`, one-sided
   Clopper-Pearson, delta 0.01).
3. Run the fail test on the **remaining** IDs at the card's bound, with the
   3.33.0 cells: clean, rekey, shuffle, and merge, split, partial-first and
   late-window at 10% and 20%; budgets 10/20/30; corruption seeds 0-9; 2,000
   designs per cell; arm `none` plus the 0.7.0 default suspicion.

### 3.3 Gates and predictions (proposed; predictions written before the run)

- **H1, packs do no harm.** On correct-key cases, the share of `warn` caused by a
  pack rule, per panel and arm. Violated if the Wilson 95% lower bound exceeds
  0.05.
  - *Prediction:* met on all nine panels. Most at risk: `eicu_demo_labs` (lab
    delta checks on ICU patients, whose values move fast) and `gss_panel_2010`
    (a self-reported birth cohort can differ between waves for the same
    person).
  - Packs cannot cause `fail` in 0.7.0 (all rules are warn-only). The runner
    asserts this.
- **H2, packs help.** Unsafe acceptance on broken keys (pass on a damaged key),
  pooled over the panels where the arm applied a rule, arm **named** against
  **none**. Met if it falls by at least 10 percentage points.
  - *Prediction:* met, driven by **two panels only**:
    - `eicu_demo_labs`: `hospital.sex_invariant`, `hospital.age_advances_with_time`
      and the lab delta checks.
    - `gss_panel_2010`: `education_hr.birth_year_invariant` on the birth cohort.
  - **Most panels get no rule at all**, read from the pack rule lists, not the
    data:
    - The `education_hr` rules concern people (birth year, hire date, a
      person's grade). They do not fit district enrollment (`nces_ccd_wa`) or
      institutions (`ipeds_institutions`).
    - The `finance` rules know CIK, PERMNO, PERMCO, GVKEY and tickers, not FDIC
      certificate or NCUA charter numbers.
    - The `hospital` rules concern patients, not nursing-home facilities.
    - The `geography` registries never touch the key's verdict.

    So H2 is a test on two panels, and the paper says so. A pack with nothing
    to match is reported as "no rule applied", not as "no effect".
  - Arm **auto** is reported beside it and predicted to change almost nothing,
    because confident suggestions are rare.
- **H3, inconclusive rate** (reported, not gated). The share of `inconclusive`
  in each arm.
  - *Prediction:* the packs lower it by less than 5 points over the nine
    panels. Warn-only rules change `inconclusive` to `warn` only on damaged
    keys, and only on the two panels where a rule applies.
  - This tests the roadmap's premise ("cut the ~57% inconclusive rate"). If the
    prediction holds, Paper 1 cannot claim it on this split.
- **H4, pack suggestion.**
  - No confident wrong suggestion on any panel, with or without the key.
  - No confident suggestion on any numeric-only view.
  - *Prediction:* both met.
- **G1, the measured e holds on the other IDs.** On each Stage 2 panel, the
  clean-key false fail on the remaining IDs at the card's bound is at most
  0.05 in every budget. Violated if the Wilson 95% lower bound exceeds 0.05.
  - *Prediction:* met on `fdic_banks` and `nces_ccd_wa`. **At risk on
    `faostat_crops`:** E1 found that a card's bound did not carry over on
    imf_weo, a country panel with definitional disputes. A violation means the
    guide's advice is not enough for that kind of source, and the release notes
    say so.
- **G2, power at the measured e** (decides which claims may be made). 20%
  partial and late-window damage caught at least half the time at budget 30.
  - *Prediction:* met on `fdic_banks`, not met on `faostat_crops`. Honest e
    costs power, as in E1.
- **G4, Stage 1 Gate A** on `held_out_3`, arm **none**.
  - *Prediction:* not green, as 3.33.0. `eicu_demo_labs` (11,246 offsets) and
    `gss_panel_2010` (3 waves) are outside the shapes the key check was
    calibrated on.

As in 3.33.0, the run is executed once on Kaggle and published as found. No
threshold, tolerance, arm, seed or gate changes after a result is seen. A
`paneldx/` defect found in the run spends the split: its results become
development results.

---

## 4. Decisions taken (2026-12-08)

Every item marked [your call] above is decided as follows:

1. **Pack arm in prevalence half A** (1.3): included, descriptive only.
2. **Per-candidate timeout** (1.5): 3,600 s.
3. **Inconclusive sample** (1.6): added.
4. **Review sizes** (1.6): 60 fail, 40 warn, 60 pass, 40 inconclusive
   (`min(n, ...)` each), plus 5.1's leakage samples (30 flagged, 30 unflagged).
   This is below the plan's 60 for `warn`, which the plan allows before the run.
   For every inconclusive case, the reviewer also records whether its IDs can
   be looked up in a public register (yes or no). That gives the share of
   inconclusives the anchor could resolve; no anchor lookups are run in the
   prevalence study.
5. **Reviewer** (1.6): the maintainer, blind to the verdict. A second reviewer
   on 20% if one is available; if not, the lack of an agreement measure is a
   stated limitation.
6. **Correction formula** (1.7): the two-phase estimator replaces Rogan-Gladen.
7. **Mapped pack arm on `held_out_3`** (3.1): not added.
8. **Stage 2 tolerances** (3.2): fixed from the publishers' documentation
   (documentation only, no data): FDIC 0.01, NCES 0.05 or 10 students
   (2017-18 to 2020-21), FAOSTAT 0.25 on twelve field crops with marketing-year
   alignment.
9. **`held_out_3` gates and predictions** (3.3): kept as written.
