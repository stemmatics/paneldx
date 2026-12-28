# Prevalence half A at paneldx 0.7.0: phase 1 (as paneldx found it)

Run once on Kaggle, 4 shards, 2026-12-08 to 2026-12-09, under
`validation/prevalence/freeze_A.json`. Every shard's `provenance_shard*.json`
records the frozen `code_sha256` (c2d6f299…) and both policy hashes. No shard
crashed or was re-run. The repository's end-of-file hook added a final
newline to each Kaggle-written JSON file; `kaggle_sha256.json` has every
original's SHA-256. Every one of the 278 registered half-A candidates has
an outcome (`outcomes/`, merged in `outcomes.jsonl`; counts in
`counts.json`). Half B has not been opened.

These are the rates **as paneldx found them**. The verification in section 5
of the plan corrects them. Its blind queue is drawn
(`verification/queue.csv`, 201 rows, SHA-256 a8b89cbc…); `strata.json` stays
unread until every label is entered.

## Population

| | Count |
|---|---|
| Registered | 278 |
| Ineligible at run time | 71 (not longitudinal 67, declared columns missing 4) |
| Eligible | 207 |
| Error | 1 (counted with inconclusive, plan section 3) |
| Eligible with a verdict | 206 |

The error is `kaggle__headsortails__us-natural-disaster-declarations`:
`TypeError: Cannot compare tz-naive and tz-aware timestamps`. It is a paneldx
defect on a time column with time zones. Under rule 6.6 it is not re-run in
this run; the fix belongs to a later, separately labelled run.

## Key verdicts (section 1), over 207 eligible, Wilson 95%

| Estimand | Rate |
|---|---|
| **Primary: `fail`** | **86 / 207 = 0.415 [0.350, 0.484]** |
| `fail` without `duplicate_entity_period` (same denominator) | 2 / 207 = 0.010 [0.003, 0.035] |
| `fail` without `duplicate_entity_period` (those 84 removed) | 2 / 123 = 0.016 [0.004, 0.057] |
| `duplicate_entity_period` | 84 / 207 = 0.406 [0.341, 0.474] |
| `fail` or `warn` | 99 / 207 = 0.478 [0.411, 0.546] |
| `warn` | 13 / 207 = 0.063 [0.037, 0.104] |
| `inconclusive` + error | 48 / 207 = 0.232 [0.180, 0.294] |
| `pass` | 60 / 207 = 0.290 [0.232, 0.355] |

Reasons: `fail`: `duplicate_entity_period` 84, `entity_discontinuity` 1,
`positional_key_detected` 1. `warn`: `persistence_only` 6,
`positional_key_suspected` 5, `weak_support` 2. `inconclusive`:
`insufficient_evidence` 44, `no_within_entity_continuity` 2,
`no_linkage_information` 1. `pass`: `supported` 60. No reason outside the plan's
table occurred.

### What the duplicate fails are

The headline is almost entirely duplicate entity-period cells: the declared
key repeats within a period. The share of cells duplicated has median 0.68
across the 84 (6 at or below 0.05, 51 at or below 0.9). A high share is what a
declared key that leaves out a dimension produces (one row per entity,
category and period, keyed by entity and period). The registry's keys were
declared from metadata alone (criteria section 1), so many of these fails are
probably an incomplete declared key, not IDs that change meaning. That is a
reading, not a result: the verification labels decide it (a `fail` is counted
`broken` only for a documented reuse, recode or reassignment, or a looked-up ID
that names two entities).

Without the duplicates, paneldx failed 2 keys on evidence about IDs over time:
1.0% of the eligible panels.

### By source (descriptive, plan rule 6.3: no stratum was sized for a test)

`fail` / eligible: kaggle 40/58, socrata 15/21, rdatasets 15/39, openml 5/5,
dataverse 4/16, zenodo 2/14, datagouv 2/3, eurostat 1/19, uci 1/4, worldbank
1/10, oecd 0/7, ons 0/11. The publishers of official statistics (Eurostat,
OECD, ONS, World Bank) have the fewest fails. A reading, not a result: these
publishers document every dimension of their files, so the keys declared from
their metadata may be the most complete.

## Leakage (section 1.1)

49 candidates are leakage-eligible; 21 are not longitudinal, so 28 are run.
That is below the 30 the plan expected, so the rates are counts with
intervals, labelled underpowered.

| Estimand | Rate |
|---|---|
| **Primary: `fail` by either screen** | **2 / 28 = 0.071 [0.020, 0.226]** |
| `fail` or `warn` by either screen | 11 / 28 = 0.393 [0.236, 0.576] |
| flagged by the non-linear screen and not the linear one | 5 |
| non-linear screen `inconclusive` (too few entities or rows) | 9 |

A flag means the target is reconstructible, not that it leaked. The leakage
verification (28 rows of the queue: all 11 flagged, all 17 unflagged)
decides how many are leaks.

## Further secondary estimands (section 1.2, descriptive)

- Row identifiers set aside by the key check: 44 / 206 = 0.214 [0.163, 0.275].
- At least one column flagged as a cumulative counter: 17 / 206 = 0.083
  [0.052, 0.128]. Counter detection's false-flag rate on real panels was high
  in development (`docs/limitations.md`, Counters), so this is an upper
  reading.
- Pack suggestions: none on 169 panels, one on 34, two on 3. The descriptive
  pack arm (plan section 2, "Pack arm") ran where a suggestion was confident:
  21 panels. 20 have a pack-arm verdict: 15 `pass`, 4 `fail`, 1 `warn`. One
  differs from its primary verdict: `dataverse__10.7910-dvn-25423`, primary
  `pass / supported`, pack arm `warn / pack_rule_violated`. The 21st is the
  error above: its primary key check had finished (`fail /
  duplicate_entity_period`) and the `TypeError` was raised in the pack arm.

  *Correction (2026-12-11, publication review).* This bullet first said "No
  pack arm ran (`pack_arm` empty on all 206), as the half-A settings name no
  pack". That was wrong; the counts above are read from `outcomes.jsonl`,
  which is unchanged. The rates in this report are unchanged here; how the
  pack-arm error is counted is taken up in a separate dated amendment.

## Phase 2: verification (labels by an AI reviewer, deviation D1)

The 201-row queue was labelled blind by fresh AI agents (Claude Opus 5.5)
under the written protocol, by the maintainer's request
(`validation/prevalence/deviations_A.md`, D1). The labels were committed
(`verification/labels.csv`, 58bde7b) before `strata.json` was opened.
`verification/estimate.json` is the frozen estimator's output;
`verification/leakage_estimate.json` scores the leakage rows. The audit of 40
random rows (`verification/audit_positions.json`, drawn before any label) was
done by a second AI reviewer, not a person (deviation D2; see "Phase 3"
below). No figure here has a human check.

### Key: what each verdict's sample was labelled

| Verdict (sampled / in half A) | broken | not broken | cannot tell |
|---|---|---|---|
| `fail` (60 / 86) | 2 | 28 | 30 |
| `warn` (13 / 13) | 0 | 7 | 6 |
| `inconclusive` (40 / 47) | 3 | 29 | 8 |
| `pass` (60 / 60) | 2 | 41 | 17 |

| Estimand (Wilson 95%; `cannot tell` left out) | Value |
|---|---|
| PPV of `fail` | 2 / 30 = 0.067 [0.018, 0.213] |
| Miss rate among passes | 2 / 43 = 0.047 [0.013, 0.155] |
| **Prevalence of a broken ID column, corrected** (two-phase, bootstrap 95%) | **0.063 [0.020, 0.113]** |
| the same, every `cannot tell` counted broken / not broken | 0.407 / 0.041 |
| Prevalence as paneldx found it (`fail`, over 206 with a verdict) | 0.417 [0.352, 0.486] |

**What it shows.**

- **A `fail` is rarely a broken ID.** Of the judged fails, 28 of 30 were IDs
  that keep naming one entity. Almost all fails are `duplicate_entity_period`
  (59 of the 60 sampled), so this confirms the phase-1 reading: the declared
  key, taken from metadata, leaves out a dimension, and paneldx correctly
  reports that it is not a key. It is not evidence that IDs change meaning.
  The two broken fails are duplicates that are real ID collisions: county
  names shared across states (a COVID-19 county file keyed by name) and
  permit unit numbers reused across lots (San Francisco building permits).
- **Real recodes pass.** Both broken passes are documented recodes inside
  the file's period: Correlates of War `ccode` recombining Germany and
  Prussia, and Bedford City merged into Bedford County, Virginia, in 2015.
  This is the natural-experiment finding again, now on a random sample: one
  documented recode among many stable steps does not move the key check.
- **Inconclusive hides some.** 3 of 32 judged inconclusives are broken: a
  row number that restarts in each file, the changing euro-area aggregate in
  Eurostat, and East/West Germany coded without unification.
- **About 6% of half A's eligible panels have an ID column that stops naming
  one entity, by the AI reviewers' labels and if the `cannot tell` rows are
  like the judged ones** (2% to 11% at 95%, sampling of the judged rows only;
  not label error). `cannot tell` is large (61 of 173 key rows), and the rate
  is 4% if none of them is broken and 41% if all are; most
  are IDs with no public register (anonymised people, study-internal codes;
  29 of 61) or Kaggle pages the reviewer could not read (Kaggle rows are 26
  of the 61). *Corrected 2026-12-10: an earlier version said 72, 28 and 33,
  counting the 11 `cannot tell` rows of the leakage study as key rows;
  recounted from `verification/labels.csv`. No estimate changes.*
  *Reworded 2026-12-11 (amendment A1, below): the bold line said "About 6% of
  half A's eligible panels have an ID column that stops naming one entity",
  2% to 11%, and called 4% to 41% "the honest range", without the conditions
  the estimate rests on.*

### Leakage (plan section 5.1; underpowered)

| Sample | leak | legitimate | cannot tell | leak share of judged |
|---|---|---|---|---|
| flagged by either screen (11) | 5 | 1 | 5 | 5 / 6 = 0.83 [0.44, 0.97] |
| not flagged (17) | 5 | 6 | 6 | 5 / 11 = 0.45 [0.21, 0.72] |

Most flags the reviewer could judge are leaks, but the screens also passed
targets that the reviewer judged leaks almost as often. With 28 rows this is
descriptive only.

## Amendment A1 (2026-12-11, after the run)

Recorded in `validation/prevalence/deviations_A.md`, A1, with every figure
beside the registered one; computed by `scripts/prevalence/amendment_a1.py`
into `amendment_a1/amendment.json`. Nothing above is replaced.

- **Byte-identical files.** The registry's hashes show 8 groups of identical
  panel files (17 entries). In half A, `KosteckiDillon` and
  `migraine_treatment_df` are one dataset counted twice. Across halves, the
  analysed `tourism` panel has a copy in half B, which is therefore not
  unseen; three other half-B entries copy files half A found not
  longitudinal. Counted once: `fail` 86 / 206 = 0.417, corrected 0.063.
- **Primary-only count.** The one error was raised in the pack arm after the
  primary check had returned `fail`. Registered: `fail` 86 / 207 = 0.415.
  Primary-only: 87 / 207 = 0.420 [0.355, 0.488]. Corrected rate unchanged
  (0.063).
- **What 0.063 assumes.** AI labels with no human check, a `not broken` rule
  of five endpoint lookups that can miss partial damage, and `cannot tell`
  rows like the judged ones. The bootstrap interval covers only sampling.
  Supplementary, not registered: a finite-population interval treating the
  fully reviewed strata as census, 0.070 [0.044, 0.112]; and the rate if a
  share r of `cannot tell` rows is broken: 0.041 (r = 0), 0.077 (0.10),
  0.132 (0.25), 0.224 (0.5), 0.407 (1).

## Phase 3: audit of 40 rows by a second AI reviewer (deviation D2)

The maintainer asked for the audit to be done by the AI assistant too. It was
recorded as D2 and committed (8c33efe) before any audit label existed. Four
fresh agents on a different model (Claude Sonnet 5.5) labelled the 40 audit
rows. They had the same instructions and verdict-free rows as the first
reviewer and did not see the first labels. Their labels are in
`verification/audit_labels.csv` and the comparison is in
`verification/audit_agreement.json` (`verification.py agree`). **This measures
whether the labels can be reproduced, not whether a person would agree.** Two
models can share a mistake, so read the agreement as an upper bound on
human agreement.

| Rows (95% Wilson for the share) | Agree | Share | Cohen's kappa |
|---|---|---|---|
| All 40 (labels coded broken or leak / not broken or legitimate / cannot tell) | 27 | 0.68 [0.52, 0.80] | 0.42 |
| 36 key rows | 24 | 0.67 [0.50, 0.80] | 0.37 |
| 18 rows where both gave a definite label | 16 | 0.89 [0.67, 0.97] | 0.44 |

Kappa is moderate. The reason shows in the 13 disagreements:

- **10 are a definite label against `cannot tell`, so access to pages
  explains them, not judgement.** In 7, the second reviewer could not load
  the page the first had read (Kaggle pages that render only a title, a
  Eurostat metadata page that returned 404, a UCI file the first reviewer
  downloaded) and said `cannot tell`. In 3, it said `not broken` from the
  general meaning of a country or state name, where the first reviewer had
  said `cannot tell` because the dataset does not document its ID column. The
  first reviewer kept to the protocol more strictly there.
- **2 are direct conflicts, one each way.**
  - **Position 68 (CDC county file, `pass` sample).** First: `broken`.
    Second: `not broken`. Both quote the same documented merge of Bedford
    City into Bedford County in 2015. The second labelled from the five
    sampled county codes, which do not include Bedford. Protocol steps 3 and 4
    label a documented merge inside the period that the column carries as
    `broken`, so the first label follows the protocol.
  - **Position 12 (Eurostat NUTS 2 table, `inconclusive` sample).** First:
    `not broken`, because the five sampled codes are unchanged across NUTS
    versions. Second: `broken`, because NUTS 2 revisions inside 2013–2024
    are documented. The protocol does not say whether a documented revision
    of the code list counts when the file may hold every year in one NUTS
    version. This is a gap in the protocol, recorded for half B, not settled
    here.
- **1 leakage row** (position 66): first `leak` (the absence reason is an ICD
  code recorded with the absence), second `cannot tell` (timing not
  documented).

**The headline does not depend on which reviewer is used.** Replacing the
first labels with the second on the 40 audit rows and re-running the frozen
estimator (`verification/audit_sensitivity_estimate.json`) gives the
following. The two conflicts cancel: one broken pass drops out and one broken
inconclusive comes in.

| | First reviewer (reported) | Second reviewer on the audit rows |
|---|---|---|
| Corrected prevalence | 0.063 [0.020, 0.113] | 0.063 [0.021, 0.113] |
| PPV of `fail` | 2 / 30 | 2 / 31 |
| Miss rate among passes | 2 / 43 | 1 / 39 |
| `cannot tell` as broken / not broken | 0.407 / 0.041 | 0.425 / 0.042 |

The miss rate is the figure that moves. It rests on two recodes, and one of
them (Bedford) is the conflict above, so the paper should report the miss rate
as "1 or 2 of about 40" and not lean on it.

**Before release (plan rule 6.5):** `queue.csv` copies five IDs per dataset from
the public files, and in a few datasets the ID is a person's name (players in
a hockey file, candidates in two FiveThirtyEight files). They are public
figures in published data, but the queue is the one file here that names
entities. Decide whether to publish it as is or with those IDs removed. Every
other file reports per dataset.

*Decided 2026-12-28, at the release of 0.7.0: `queue.csv`, `labels.csv` and
`audit_labels.csv` are not published. Their SHA-256 are in
`verification/NOT_PUBLISHED.md`.*
