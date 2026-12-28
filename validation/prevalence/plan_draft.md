# Prevalence study: preregistration draft

**Status: draft skeleton.** The population and its split into two halves
(below) are fixed now. Every field marked **TODO (freeze)** depends on the
method. It is filled in, in a dated commit, at the method freeze of the release
that runs that half: 0.7.0 for half A, 0.8.0 for half B. **No run on a half
starts before its freeze commit**, and no run has been made on either half. The
registry was built from metadata, schemas, three counts and hashes only
(`criteria.md` section 1).

## 1. Question

How often does the entity ID column of a real, public, long-format panel
dataset stop referring to one entity over time?

**Primary estimand**, computed for each half separately: among the half's
eligible datasets, the share whose declared key receives paneldx verdict
`fail`.

**Secondary estimands:**

- the share receiving `fail` or `warn`;
- the share receiving `inconclusive`, which is reported beside every rate and
  never folded into either side;
- the same three shares by source type, by domain and by verdict reason;
- the positive predictive value of a flag, and the miss rate among passes,
  from the human verification in section 5.

The study reports a rate on a defined population of public datasets. It does
not claim that rate for panel data in general.

### 1.1 Leakage estimand (added 2026-12-01, before any run; criteria S1)

How often can a panel's declared prediction target be rebuilt from the other
columns of the same row?

**Population.** The *leakage-eligible* candidates of a half: every registered
candidate, of registry 1.0.0 or of supplement S1, with a publisher-declared
target meeting criteria S1.2 rules 1 to 4 (recorded in `candidates.json` for
S1 and in `targets.json` for 1.0.0), and every S2, S3 and S4 candidate (a target
its Kaggle page names, criteria S2.2, S3.2, S4.3). The rate is reported with and
without the page-named targets, and S4 separately (S4.1). It is a different and smaller population
than section 1's: public panels published for prediction, mostly from OpenML.
Its rate is never reported as the rate for panels in general, nor pooled with
section 1's.

**Run.** On each leakage-eligible candidate that passes run-time eligibility
(2.1): `audit(df, time_col, key=<entity>, target=<declared target>,
features=<features>, nonlinear=True, counters=True)` with every other argument
at its default. `<features>` is every numeric column except the entity, time
and target columns and the columns the publisher flags as row identifier or
ignore. The persistence baseline runs only under a key the audit judges usable
(as in every audit); elsewhere it is `inconclusive`. The key
verdict of section 1 is the `validate_key` verdict inside the same audit;
the target does not enter it, and the non-linear screen never changes it.

**Primary leakage estimand:** the share of leakage-eligible candidates whose
target is reported `fail` by the linear screen (`target_leakage`) or by the
non-linear screen (`nonlinear_leakage`, whole entities held out).

**Secondary:** `fail` or `warn` by either screen; each screen alone; the
share flagged by the non-linear screen and not by the linear one (what 0.7.0
adds on real data); `inconclusive` (too few complete rows or entities, no
usable feature, an error), printed beside every rate as in section 6.

A flag means *reconstructible*, not *leaked*: a strong legitimate relationship
scores the same (`docs/limitations.md`, non-linear leakage). Section 5.1 checks
how many flags are leaks.

### 1.2 Further secondary estimands (descriptive; added 2026-12-01)

From the same single run of each half, over the half's eligible candidates;
no extra run, no test, no correction for multiplicity, and never a headline:

- **duplicate entity-period cells:** the share whose key `fail`s on
  `duplicate_entity_period`, reported with and without it in the primary rate
  (resolves the section 3 TODO): a structural fact, not an inference;
- **row identifiers:** the share with a column the key check sets aside as a
  row identifier (`KeyReport.row_index_columns` non-empty);
- **counters:** the share with at least one column flagged as a cumulative
  counter (`audit(counters=True)`). Counter detection is opt-in because every
  flag it raised on real development data was false; these are flags, never
  reported as counters found;
- **persistence:** on leakage-eligible candidates, the share whose target is
  predicted by its own previous value at or above the strong-persistence line
  (`persistence_baseline`), with `inconclusive` beside it;
- **domain packs:** the share for which `suggest_packs` names a pack. Packs
  are not applied, so no verdict depends on them;
- **panel shape:** entities, periods, the median periods per entity, the share
  of balanced panels and of entities with gaps, as distributions. These are the
  first per-entity statistics computed on any candidate and are computed by the
  run script after eligibility, never before.

## 2. Population

- **Registry:** `validation/prevalence/candidates.json`, frozen at the commit
  that adds it (registry version 1.0.0). Later additions are dated amendments
  made before either run; they are reported as a separate stratum and split by
  the rule of 2.2.
- **Unit:** one tabular file per candidate (`panel_file`), with its declared or
  inferred `entity_column` (a list for SDMX-style composite keys) and
  `time_column`. The run uses exactly these columns. It does not search for a
  better key.
- **Families:** at most one candidate per family, so the dataset is the unit of
  resampling. Candidates flagged `shared_id_system` (World Bank databases
  outside WDI, all using World Bank economy codes) are also reported as one
  cluster within each half, with every rate shown with and without them.
- **Exclusions already applied:** everything used by this project, the
  held_out_3 and natural-experiments reservations, and every other reason
  listed in `excluded.json`.

### 2.1 Run-time eligibility (fixed now, applied before any verdict is read)

The registry was built without per-entity statistics (`criteria.md`
section 1). Some registered files may therefore turn out not to be
longitudinal at run time. Before paneldx runs on a candidate, the run script
applies these checks in order and records the first one that fails:

1. **File integrity.** A downloaded file whose SHA-256 differs from the
   registry is `ineligible_changed_bytes`. A file registered by URL only is
   downloaded at run start and its SHA-256 recorded; it is not compared with
   anything.
2. **Readable** with the reader recorded in the registry (`unreadable`).
3. **Declared columns present** (`columns_missing`).
4. **Longitudinal.** The median number of distinct periods per entity value
   must be at least 2, or the file is `not_longitudinal`: the ID names rows or
   events, not entities followed over time. This is the first per-entity
   statistic computed on any candidate, and it is computed by the run script
   only.

Ineligible candidates are counted and listed by reason. They are excluded from
the denominators of section 1, and their count is printed beside every rate.

### 2.2 The A/B split (fixed now; `split.json`)

The registry is split 50/50 at random before anything is run:

- **Half A** is run once with paneldx **0.7.0**, after the 0.7.0 method
  freeze (Paper 1).
- **Half B** stays untouched until **0.8.0**, the LLM version. It is run once
  after the 0.8.0 method freeze (Paper 2).

Neither half's results may inform the other half's method. Half B's datasets
are in the LLM-training exclusion list like every other candidate.

The split is stratified by `source_type` x `domain`, with seed `20261129`.
Within each stratum, candidates are ordered by `sha256("20261129:<id>")` and
assigned alternately to A and B. The starting half is A when
`int(sha256("20261129:<stratum>"), 16)` is even. So each stratum is split as
evenly as its size allows, and the odd one out of an odd stratum goes to A or B
by that stratum's own hash.

`split.json` records the seed, the method, the size of each stratum in each
half, and every candidate's half. Anyone can re-derive the split from
`candidates.json` with the rule above. Families never straddle halves, because
the registry holds one candidate per family. The World Bank `shared_id_system`
cluster does fall in both halves, and it is reported as a cluster in each.

Each half is analysed and published on its own, and the two halves are never
pooled into one estimate. Paper 2 may compare its half-B rate with Paper 1's
half-A rate. Because the halves are exchangeable by construction, such a
comparison estimates the effect of the method change plus sampling noise. It
is reported with the interval of the difference.

## 3. What counts as broken

paneldx's verdict contract (`paneldx/status.py`): `pass`, `warn`, `fail`,
`inconclusive`, each with a fixed reason code.

| Verdict | Counted as | Reasons the half-A settings can give (checked against 0.7.0 at the freeze) |
| --- | --- | --- |
| `fail` | broken | `duplicate_entity_period`, `positional_key_detected`, `entity_discontinuity` |
| `warn` | suspect (secondary estimand only) | `weak_support`, `persistence_only`, `partial_discontinuity`, `entity_split_suspected`, `positional_key_suspected` |
| `inconclusive` | neither; reported beside every rate | `insufficient_evidence`, `no_within_entity_continuity`, `no_linkage_information` |
| `pass` | not broken | `supported` |

A run that raises an error is recorded as `error` with its message, counted
like `inconclusive`, and never re-run with changed settings.

- **Checked at the 0.7.0 freeze (2026-12-08).** The draft table listed
  `no_within_entity_continuity` under `fail`; 0.7.0 gives it as `inconclusive`
  (`paneldx/classify.py`), and it is moved. `positional_key_suspected` (rank
  lock, new in 0.7.0) and `no_linkage_information` are added. Declared-column,
  pack, review, anchor and break-scan reasons cannot occur under the half-A
  settings; the runner records any reason outside this table as `error`.
  **TODO (0.8.0 freeze):** the same check for half B.
- Decided 2026-12-01 (1.2): `duplicate_entity_period` is reported as its own
  category, and the primary rate is given with and without it.

## 4. Method (fixed at each half's freeze)

- **Half A (0.7.0 freeze, 2026-12-08):** paneldx 0.7.0 at the commit named in
  `validation/prevalence/freeze_A.json`, with the shipped `DEFAULT_KEY_POLICY`
  and `DEFAULT_TRAP_POLICY`; their SHA-256 (of `dataclasses.asdict`, sorted
  JSON) and the SHA-256 of `paneldx/` and the runner are in that file, and the
  runner refuses to start if any differs. **TODO (0.8.0 freeze):** half B.
- **Half A:** `n_shuffles = 3`, `random_state = 0`, the values `validate_key`
  receives inside `audit`, which does not expose them. With 3 shuffles a
  borderline key can fall on either side of `pass` and `warn`; this is stated
  as a limitation, not changed.
- **Half A features:** the non-linear leakage screen and counter detection on
  (1.1, 1.2); rank lock and the row-index exclusion on, as shipped; the break
  scan off (opt-in, in development); source cards not applicable (no lookups
  are made). Packs are suggested, not applied, in the primary run. **Pack arm
  (descriptive, added at the freeze):** where `suggest_packs` makes a confident
  suggestion, the runner also calls `validate_key(..., packs="auto")` once and
  records how the verdict changes. It never enters any rate of section 1, and
  the verification samples are drawn from the primary verdicts only. A
  candidate with no confident suggestion has no pack arm.
- **TODO (0.8.0 freeze, half B):** which LLM features are on, the model and
  version, prompts and temperature, and how a missing or unavailable model is
  recorded.
- **Declared invariant and monotone columns: none** (fixed at the freeze).
- **Composite keys and file formats:** a list-valued `entity_column` (40 in
  half A) is passed to `audit` as a list; nothing is converted. Half A holds no
  World Bank raw JSON. Files are read by the S2 collector's reader
  (`read_frame`), with `.pq` read as Parquet.
- **Budget:** each candidate runs in its own process with a 3,600 s wall-clock
  limit; exceeding it is `error / timeout`. The run is
  `scripts/prevalence/run_half.py`, on Kaggle, in 4 shards fixed by
  `sha256("20261129:shard:<id>") mod 4`; a shard stopped by Kaggle resumes from
  its recorded outcomes with identical settings (as criteria S3.5). The
  uploaded bundle holds half A's files only.

**Leakage gate.** Before each freeze, every LLM training, tuning and few-shot
file the release uses must pass

    python -m scripts.check_training_leakage check --jsonl <each file> --files <each source file>

against `validation/prevalence/llm_training_exclusion.json` and every other
exclusion list under `validation/`. The output is committed with the freeze.
A hit blocks the run until the contaminated data is removed and the model
retrained, or the affected candidates are dropped with the reason published.
The gate covers both halves, so 0.8.0's training data must not touch half A
either.

## 5. Human verification (per half)

Random samples are drawn from each half after that half's run, with the seed
`20261129` and the sampling code committed at the freeze
(`scripts/prevalence/verification.py`). Half A (fixed at the 0.7.0 freeze):

- `min(60, n)` from `fail`, `min(40, n)` from `warn`, `min(60, n)` from `pass`
  and `min(40, n)` from `inconclusive` (errors excluded). The `warn` sample is
  below the draft's 60, which the plan allows before the run. The
  inconclusive sample is added because without it the corrected prevalence
  can only be an interval as wide as the inconclusive share.

A reviewer who does not know the verdict checks each sampled candidate's key
by a written protocol: the dataset's documentation, the issuer's identifier
definitions, and a fixed set of look-ups of named entities across periods.
Flag and pass cases are interleaved in one shuffled queue, so the reviewer
cannot infer the verdict from order. Each case is labelled `broken`,
`not broken` or `cannot tell`. For every case the reviewer also records whether
the IDs can be looked up in a public register (yes/no), which gives the share
of inconclusive cases the anchor could resolve; no anchor lookups are run.
The reviewer is the maintainer; a second reviewer labels a random 20% if one is
available, and otherwise the absence of an agreement measure is a stated
limitation.

**Written protocol (fixed at the 0.7.0 freeze; half B reuses it unchanged).**

1. Read the publisher's documentation of the dataset and of the ID column: what
   entity it names, who issues it, and whether codes are documented as reused,
   recoded or reassigned over the file's period.
2. Look up the five IDs the queue lists (drawn with the seed from IDs present
   in at least two periods). For each, check in the issuer's documentation or
   register that the ID names the same entity in its first and last period in
   the file. Record what was checked and where.
3. Check whether the issuer documents a merge, split or recode inside the
   file's period that the ID column would carry.
4. Label `broken` for a documented reuse, recode or reassignment inside the
   period, or a looked-up ID that is a different entity in two periods;
   `not broken` when the documentation defines a stable identifier and all five
   look-ups agree; otherwise `cannot tell`.
5. One sentence of evidence per label. A label is final once the next case is
   opened.

Reported for each half, each with a Wilson 95% interval:

- the PPV of `fail`: the share of sampled fails labelled `broken`;
- the miss rate among passes: the share of sampled passes labelled `broken`;
- the share of `cannot tell` in each sample, reported and not imputed.

Precision this buys, as Wilson 95% half-widths at n = 60:

- about ±0.12 at p = 0.5;
- about ±0.10 at p = 0.8;
- about ±0.06 at p = 0.95.

Zero misses in 60 passes bounds the miss rate below 0.060. Half A registers
278 candidates; after eligibility the headline rate has a Wilson half-width of
about ±0.06 at p = 0.5. Sample sizes are never lowered after the run.

The headline prevalence is published both as paneldx found it and corrected by
the verification. **Correction (fixed at the 0.7.0 freeze):** the two-phase
estimator that matches sampling by verdict, `sum over v of w_v * q_v`, where
`w_v` is the share of eligible candidates with verdict v and `q_v` the share
labelled `broken` in v's sample (`cannot tell` left out of the denominator).
95% interval: stratified bootstrap within each verdict sample, 10,000
replicates, seed `20261129`, percentile. `cannot tell` is shown as bounds (all
counted `broken`; all counted `not broken`). The draft's Rogan-Gladen needs
sensitivity and specificity, which sampling by verdict does not estimate, so it
is not used.

### 5.1 Leakage verification (per half)

After each half's run, with the same seed: `min(30, n)` candidates drawn from
the leakage-flagged (`fail` or `warn` by either screen) and `min(30, n)` from
the unflagged, interleaved in one shuffled queue. The reviewer, blind to the
verdict, reads the publisher's documentation of the target and of the five
columns the screen names as contributors (for unflagged cases, the five
columns with the largest absolute correlation with the target), and labels the
target `leak` (computed from, or recorded after, a feature column),
`legitimate` (a real relationship a model may use) or `cannot tell`. Reported
with Wilson 95% intervals: the share of flags that are leaks, the share of
unflagged that are leaks, and `cannot tell`. **Labelling protocol (fixed at
the 0.7.0 freeze):** read the publisher's definition of the target and of the
five listed columns; label `leak` if a listed column is computed from the
target or recorded after it is known (a total that includes it, a later
measurement, an outcome code), `legitimate` if every listed column is
documented as known before the target and not computed from it, otherwise
`cannot tell`; one sentence of evidence.

**Precision.** The leakage-eligible count of each half is known only after S1
is assembled; it is printed beside the rate. Below 30 eligible candidates in a
half, the leakage rate is reported as counts with its interval and labelled
underpowered. The halves are still never pooled.

*Counts at registration (2026-12-02, after S2 assembly, before any run):*
candidates with a declared numeric target are 16 in half A (3 from registry
1.0.0's targets.json, 7 S1, 6 S2) and 16 in half B (2, 8, 6). Without S2 (S2.6)
they are 10 and 10. Run-time eligibility (2.1) can only lower these. Both halves
are below 30, so the leakage rate of each half is reported as counts with
intervals, labelled underpowered, with and without S2.

*Counts at registration (2026-12-08, after S3 and S4 assembly, registry
1.3.0, before any run):* candidates with a declared numeric target are 49 in
half A (3 from registry 1.0.0's targets.json, 7 S1, 6 S2, 23 S3, 10 S4) and 47
in half B (2, 8, 6, 24, 7). Without S4 (S4.1) they are 39 and 40. Without the
page-named targets of S2, S3 and S4 (S2.6, which S3.2 and S4.3 carry over) they
are 10 and 10. Run-time eligibility (2.1) can only lower these. Both halves
reach 30 with every supplement and without S4, so the leakage rate is reported
with its intervals as planned; the 10-and-10 version is labelled underpowered.
S3.0's goal of 60 per half was not reached: both passes ended by examining
their whole prefix (criteria S3.10, S4.7).

## 6. Reporting rules

1. Every registered candidate of the half is reported, eligible or not, with
   its verdict, reason, and run-time eligibility outcome. Results are published
   whatever they show. A low rate and a high rate are equally publishable.
2. `inconclusive` (plus `error`) is printed beside every rate, overall and in
   every stratum.
3. Rates are given with Wilson 95% intervals. Comparisons between strata are
   descriptive: no stratum was sized for a test.
4. No candidate is dropped, re-run, re-keyed or moved between halves after its
   verdict is seen. A deviation from this plan is recorded in a dated
   deviations section, with its reason, and the result under the plan as
   written is reported beside it.
5. Results that would identify a person are not published. Verdicts are
   reported per dataset, not per entity.
6. Each half is run once. A bug found afterwards is fixed in a new, separately
   labelled run, and both runs are reported.
7. Half B's data, verdicts and per-dataset results are not opened, summarised
   or used for anything before the 0.8.0 freeze commit.

## 7. Timeline

1. Registry, split and this draft committed (now). Nothing is run.
2. **0.7.0 method freeze:** the half-A TODOs are filled in, in one dated
   commit that also records the leakage-gate output.
3. Half A is run after that commit and not before. Human verification of
   half A follows, then publication in Paper 1.
4. The 0.8.0 LLM features are developed and validated on their own held-out
   data, which excludes this whole registry (leakage gate, section 4).
5. **0.8.0 method freeze:** the half-B TODOs are filled in, in one dated
   commit with its leakage-gate output.
6. Half B is run after that commit and not before. Human verification of
   half B follows, then publication in Paper 2.
