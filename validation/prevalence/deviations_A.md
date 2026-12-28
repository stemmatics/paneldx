# Prevalence half A: deviations from the plan

Plan rule 6.4: a deviation is recorded here, dated, with its reason, and the
result under the plan as written is reported beside it where one exists.

## D1 (2026-12-09): the verification labels are made by an AI reviewer

**Plan as written** (`plan_draft.md` section 5): "The reviewer is the
maintainer; a second reviewer labels a random 20% if one is available, and
otherwise the absence of an agreement measure is a stated limitation."

**What is done instead.** The maintainer asked for the labels to be made by
the AI assistant that runs this project's analyses. Recorded here before any
label exists, and committed before the labelling starts:

1. **Reviewer.** Fresh AI agents (Claude Opus 5.5), each given only rows of
   `verification/queue.csv`, which carries no verdict, plus the written
   protocol of sections 5 and 5.1 verbatim, and for each listed ID its first
   and last period in the file (computed from the panel file; not a verdict).
   They work outside the repository and are told not to open any paneldx
   output. `strata.json` is not opened by anyone until every label is final.
2. **Protocol.** Unchanged: the same five steps, the same labels (`broken`,
   `not broken`, `cannot tell`; `leak`, `legitimate`, `cannot tell`), one
   sentence of evidence each, and `ids_lookup_possible`. Look-ups use the
   publishers' public pages and registers on the web.
3. **Human check.** A random 20% of the queue (seed `20261129:audit`, drawn
   before any label exists) is labelled by the maintainer, blind to the
   verdict and to the AI label. The report gives the agreement (share agreeing
   and Cohen's kappa) and both estimates.
4. **Reporting.** Every rate that uses these labels says they came from an AI
   reviewer under the written protocol, with the human agreement beside it.

**Why.** The human labelling of 201 rows was the one remaining step of
Paper 1 that needed a person. An AI reviewer that cannot see the verdict keeps
the blind design. Its accuracy is not known in advance, so the human 20%
measures it, which the plan as written would not have done (no second
reviewer was available).

**What it costs.** The plan's labels would have come from a domain-literate
person; these come from a model that reads the same documentation. A reader
may weight them less. The paper states this as a limitation. Paper 2 (0.8.0)
studies LLM judges and uses half B, which none of this touches.

## D2 (2026-12-10): the 20% audit is made by a second AI reviewer, not a person

**Plan as amended by D1** (item 3): the random 20% audit sample (40 rows,
`verification/audit_positions.json`) is labelled by the maintainer, blind to
the verdict and to the AI label, and the report gives the agreement.

**What is done instead.** The maintainer asked for the audit to be done by the
AI assistant as well. Recorded here, and committed, before any audit label
exists:

1. **Reviewer.** Four fresh AI agents on a different model from the D1
   reviewers (Claude Sonnet 5.5, where D1 used Claude Opus 5.5), each given 10
   of the 40 audit rows in a new random order (seed 20261210) and the same
   instructions file the D1 reviewers had. Each packet row is the same
   verdict-free row as in D1. They are told not to open any file except their
   instructions and packet, so they see neither the verdict nor the D1 label.
2. **What is reported.** The share of the 40 rows on which the two reviewers
   agree and Cohen's kappa over the three labels, for key rows and leakage rows
   together and for key rows alone. The report also gives the agreement on the
   rows both reviewers decided (neither said `cannot tell`) and lists every
   disagreement. The estimate in `estimate.json` is not changed: it uses the
   D1 labels as committed.
3. **What it measures.** Whether a second, independent model reading the same
   public documentation under the same protocol reaches the same labels: the
   labels' reproducibility. It does **not** measure whether a person would
   reach them, which is what the human audit was for. No row of this study
   has a human label, and the paper says so wherever a rate rests on these
   labels.

**Why.** The maintainer delegated the audit. A second model, different from
the first and blind to it, is the most independent check available without a
person. Calling it a human audit would be false, so it is recorded as a
different measurement.

**What it costs.** Two models can share the same mistakes (the same reading of
the same page, or the same failure to load a page), so their agreement
measures only how far the two models agree; how far a person would agree is
not measured. *Corrected 2026-12-11 (A1): this said the models' agreement "is
an upper bound on how far a person would agree", which does not follow.* The
human audit sheet stays
prepared outside the repository and can still be filled. If it is, its
agreement is reported beside this one and does not replace it.

## A1 (2026-12-11, after the run): duplicate files, the pack-arm error, and what the corrected rate assumes

Recorded after every half-A result was committed, from the 0.7.0 publication
review. Nothing the run saved and nothing the plan registered is changed:
each figure below is printed beside the registered one, and the registered
one stays the study's result. The numbers come from
`scripts/prevalence/amendment_a1.py`, which reads the saved outcomes, labels
and strata and the registry's recorded file hashes. It re-runs no panel and
opens no half-B file. Output:
`validation/results/prevalence/half_a/v0.7.0/amendment_a1/amendment.json`.

### 1. Byte-identical files under different families

**What the plan says** (section 2): at most one candidate per family, so the
dataset is the unit; families never straddle halves (2.2). The registry
enforced this through `family_id` strings, and one dataset republished by
several R packages got several families.

**What the recorded SHA-256s show.** 8 groups of byte-identical panel files,
17 entries:

| Group | Half A | Half B |
|---|---|---|
| KosteckiDillon / migraine_treatment_df | both eligible, both counted (`pass`, both labelled `cannot tell`) | — |
| ames / ames_tbl_df | both not longitudinal | — |
| tourism / tourism_tbl_ts | eligible, analysed (`fail / duplicate_entity_period`, labelled `cannot tell`) | `tourism_tbl_ts` |
| Rotterdam | not longitudinal | `rotterdambreastcancer_df` |
| colon | not longitudinal | `colon (cancer)` |
| heart | not longitudinal | `heart_transplant_df`, `heartdiseaserisk_tbl_df` |
| bacteria | — | two entries |
| cybersecurity breaches | — | two entries |

A content comparison of all 207 eligible half-A panels (column names and row
order ignored) found no other pair.

**In half A** one dataset was counted twice. Counted once (the first entry by
registry id kept, `migraine_treatment_df` dropped), the figures barely move;
see the table in 3.

**Rule for half B, fixed now, before half B is opened.** Half B's split is not
redrawn.

1. The five half-B entries byte-identical to a half-A entry
   (`amendment.json`, `half_b_copies_of_any_a`) are left out of half B's
   primary population and listed separately. `tourism_tbl_ts` is a panel half
   A analysed, so it is not unseen; the other four are copies of files half A
   opened only to find them not longitudinal.
2. Within half B, byte-identical entries count once, the first by registry id
   kept.
3. At the start of the half-B run, before any verdict, half B's panels are
   also compared by content as above, and any further group is collapsed the
   same way and listed.

### 2. The one error was raised in the descriptive pack arm

**What the plan says.** An error is counted like `inconclusive` (section 3).
The pack arm is descriptive and "never enters any rate of section 1"
(section 4, half-A features).

**What happened.** The runner ran the primary audit and the pack arm in one
`try` block. On `kaggle__headsortails__us-natural-disaster-declarations` the
primary key check finished (`fail / duplicate_entity_period`) and the pack
arm then raised the `TypeError`, which became the record's error. The two
rules disagree for this record: under the first it is `inconclusive`, under
the second its primary verdict stands.

**Reported.** The registered count stays the primary result: `fail` 86 / 207.
Beside it, primary-only: 87 / 207. The record is not in the verification
frame, so the corrected rate moves only through the weights. For half B the
runner keeps a primary error and a pack-arm error in separate fields.

### 3. What the corrected rate of 0.063 assumes

The estimate and its interval reproduce exactly. What they rest on:

- **The labels.** AI reviewers only (D1, D2); no human check. The protocol's
  `not broken` asks for five ID lookups at the first and last period and
  documentation of stable IDs; it does not look at the other IDs or the
  periods between. A label can therefore miss partial damage: if 10% of IDs
  were damaged, five independent lookups would all miss it with probability
  0.9^5 = 0.59. The false-negative rate of the label rule is not measured.
- **`cannot tell`.** 61 of 173 key rows. The estimator drops them and lets the
  judged rows of each verdict stand for the whole verdict, which assumes the
  undecided rows are like the decided ones. They are not a random subset
  (IDs with no public register, Kaggle pages the reviewer could not read).
  0.041 and 0.407 are the estimates if every one is not broken or every one
  broken; they are the extremes of that assumption, not bounds on the
  population.
- **The interval** covers sampling of the judged rows only, not label error.
  It also resamples the fully reviewed `pass` and `warn` strata as if they
  were drawn from a larger population, and a stratum with no broken label
  gets no width.

**So 0.063 is read as:** the share of half A's eligible panels with a broken
ID column under the review protocol, with AI labels, if the `cannot tell`
rows are like the judged rows of their verdict. It is not an established
population rate.

**Supplementary, not registered.** A finite-population interval: per verdict,
a Jeffreys Beta(b + 1/2, i + 1/2) posterior on the broken share among judged
rows, and every row not judged (unsampled or `cannot tell`) predicted from it.
It treats the fully reviewed strata as census and keeps width where no broken
label was seen. It makes the same assumption about `cannot tell`.

| Population | Eligible | With a verdict | `fail` / eligible (Wilson 95%) | Corrected, frozen estimator (bootstrap 95%) | Finite-population mean (95%) |
|---|---|---|---|---|---|
| Registered | 207 | 206 | 86 / 207 = 0.415 [0.350, 0.484] | 0.063 [0.020, 0.113] | 0.070 [0.044, 0.112] |
| Primary-only | 207 | 207 | 87 / 207 = 0.420 [0.355, 0.488] | 0.063 [0.020, 0.113] | 0.070 [0.043, 0.116] |
| Registered, each file once | 206 | 205 | 86 / 206 = 0.417 [0.352, 0.486] | 0.063 [0.020, 0.114] | 0.070 [0.039, 0.112] |
| Primary-only, each file once | 206 | 206 | 87 / 206 = 0.422 [0.357, 0.491] | 0.063 [0.020, 0.115] | 0.070 [0.044, 0.112] |

The finite-population mean sits above 0.063 because the prior keeps a stratum
with no broken label above zero. Its interval moves in steps of about 0.005
(one panel), which is why the third row's lower end differs.

If a share r of the `cannot tell` rows were broken (the same r in every
verdict; registered population):

| r | 0 | 0.05 | 0.10 | 0.25 | 0.50 | 1 |
|---|---|---|---|---|---|---|
| Corrected rate | 0.041 | 0.059 | 0.077 | 0.132 | 0.224 | 0.407 |

**Why.** The publication review (2026-12-11) found the duplicates from the
registry's own hashes, found the error's origin in the saved record, and
judged that the headline was being read as more than its assumptions carry.
Each is corrected by reporting more, not by changing what was registered.

## A2 (2026-12-12, before any human label): human reference labels, and periods in time order

**Status.** Written and committed before any human label exists. No person
has labelled any row. The packet is built by
`python -m scripts.prevalence.human_labelling build`, and labels are scored by
`... score`, both committed with this entry. Nothing here changes a frozen
result.

**Why.** Every label behind the corrected prevalence came from AI reviewers
(D1, D2). The publication feedback (2026-12-11) asked for independent
reference validation. This entry fixes how human labels are collected and how
they will be used, before they exist.

### 1. Labellers

- Two people, working independently.
- Not the maintainer. The maintainer has read the AI labels and the findings,
  which name labelled cases, so the maintainer cannot be blind. Not anyone
  else who has read `findings.md`, `labels.csv`, `audit_labels.csv`, this
  file or the paper.
- Comfortable reading statistical and administrative documentation.
- They are named in the coordinator's records. The paper names them only with
  their consent, and states how they were recruited and whether they were
  paid.

### 2. What they get, and what they do not

- **They get** one workbook each (`labeller_<n>.xlsx`; CSV copies for those
  without Excel), plus `INSTRUCTIONS.md`
  (`validation/prevalence/human_labelling_instructions.md`).
- **The rows** are the 173 key rows and 28 leakage rows of
  `verification/queue.csv`, with the information the D1 reviewers had:
  - links and column notes;
  - five IDs per key row, each with its first and last period and number of
    periods.
- **They do not get:**
  - a verdict, or the strata;
  - an AI label or an audit label;
  - queue positions, or the registry's dataset IDs.
- **Row IDs and order.** Rows get new IDs (K001-K173, L01-L28) and a new
  order, seed 20261212. Within each verdict stratum the rows are shuffled, row
  i of n gets the rank (i + u)/n with u uniform, and all rows are sorted by
  rank. Every block of 20 therefore holds about its share of every stratum.
  The labellers never see the strata. Blocks 1-8 each hold 6-8 `fail`, 6-7
  `pass`, 4-5 `inconclusive` and 1-2 `warn` rows. `coordinator/key.json` maps
  row IDs back to positions and is never sent.
- **The protocol** is plan section 5's five steps and section 5.1's leakage
  protocol, verbatim.
- **What the instructions add:** rules for independence, a ban on AI tools,
  practical guidance, two invented examples, and columns for the sources
  checked and the minutes spent.
- **How this differs from D1:**
  - the added guidance and examples;
  - the extra answer columns;
  - periods put in time order (section 5 below);
  - a spreadsheet instead of JSON.

### 3. Independence and adjudication

- Neither labeller discusses rows with anyone until both have returned their
  sheets. Questions go to the coordinator, who answers both in writing with
  the same text.
- Only blocks a labeller completed count. A half-finished block is dropped,
  so the rows scored stay a stratified random subsample.
- `score` without `--consensus` lists every row where the two labellers'
  coded labels differ (yes / no / cannot tell) in `disagreements.csv`. The two
  labellers then meet once. For those rows only, they see each other's label
  and evidence, and they write a consensus label. A row with no consensus is
  `cannot tell`.
- Agreement between the labellers is measured on their labels **before**
  discussion. Estimates use the consensus.

### 4. Analyses, fixed now (`score`)

1. Agreement between the two labellers, before discussion: share agreeing
   with a Wilson interval, and Cohen's kappa over yes / no / cannot tell. It
   is given for all rows, for key rows, and for rows both decided.
2. Agreement of each labeller, and of the consensus, with the D1 AI labels,
   by the same measures, with the 3 × 3 table.
3. The corrected prevalence under the consensus labels: the frozen two-phase
   estimator with its bootstrap, the cannot-tell bounds, A1's
   finite-population interval and A1's table for a share r of `cannot tell`
   rows broken. It is computed on the registered population, with the same
   code path as A1.
   - Check: on the AI labels this path reproduces 0.063 and A1's interval
     exactly (`tests/unit/test_prevalence_human_labelling.py`).
   - It is also reported per labeller, and for the AI labels on the same
     rows.
4. The PPV of `fail` and the miss rate among passes under the consensus
   labels, as plan section 5 defines them.
5. The median minutes per row.
6. Leakage rows by the same measures, labelled underpowered.

### 5. How the result is used (fixed now)

- **All 173 key rows by both labellers.** The consensus estimate becomes
  Paper 1's corrected prevalence, called human-labelled. The AI estimate and
  the human-AI agreement are reported beside it.
- **At least 3 complete blocks (60 rows) by both.** The result is reported
  as a human audit of the AI labels: agreement, plus the estimate on that
  subsample. The AI estimate stays the headline, with the audit beside it.
- **Fewer than 3 blocks.** The result is reported as a pilot, with
  agreement only.
- In every case, every label source is named wherever a rate is given.

### 6. Found while building the packet: text periods in alphabetical order

- **The finding.** paneldx orders a time column by its raw values
  (`paneldx/periods.py`). A time column of text dates such as `06/14/1982`,
  `31-07-2012` or `Jul-17` is therefore put in alphabetical order, not in time
  order. The D1 packet builder took each ID's first and last period the same
  way (min and max of the raw column).
- **Effect on the AI reviewers' packets.** For 11 of the 173 key rows, the
  D1 reviewers were shown wrong first and last periods. These are queue
  positions 3, 21, 44, 83, 98, 116, 133, 146, 158, 167 and 188. The new packet
  puts periods in time order and says, per row, how
  (`human_labelling.time_order`). One row (K037) has periods `1 2 3 4 all`,
  which have no time order, and the packet says so.
- **Effect on the run itself** (`amendment_a2/text_periods.json`, from
  `... periods --data <half-A panels>`):
  - Of the 207 eligible panels, 140 time columns are typed.
  - 47 are text whose alphabetical order is time order.
  - 17 are text whose alphabetical order differs from time order.
  - In 3, no time order could be found.
- **Which verdicts it touches.** Of the 17:
  - 10 are `fail` / `duplicate_entity_period`. That finding does not depend on
    period order.
  - The other 7 (`pass` 5, `warn` 1, `inconclusive` 1) rest on evidence that
    compares adjacent periods, computed in the wrong order. Those verdicts may
    be wrong.
- **What is done about it.** They are not re-run: the panels are spent. The
  count is reported, and the paper says so.
- **paneldx.** paneldx itself should parse or refuse text dates. That is a
  code change for after the 0.7.0 freeze and is listed in the limitations.

### A2.1 (2026-12-12, before any human label): the scorer enforces sections 4 and 5

**Status.** Written and committed before any human label exists; no labeller
has returned a sheet. Found by the follow-up review of 2026-12-12, which ran
`score` on two empty synthetic returns.

**What was wrong.** `score` computed the corrected prevalence for any return,
even with no label at all: from two empty sheets it reported a
finite-population posterior mean of 0.500 [0.117, 0.884], the prior alone. It
did not apply section 5's pilot rule, and it did not compute section 4's items
4 and 6 (the PPV of `fail` and the miss rate among passes, and the leakage
rows by plan section 5.1's measures).

**What the scorer now does.** Nothing in sections 1-5 changes; the code now
does what they say.
- `analysis.status` is `pilot`, `audit` or `full`, from the number of complete
  20-row blocks of key rows both labellers returned (section 5). A `pilot`
  reports agreement only: no estimate, PPV, miss rate or leakage rate is
  written.
- For `audit` and `full`, each label source (labeller 1 and 2 before
  discussion, the AI labels on the same rows, and the consensus) gets the
  estimate of section 4 item 3, the PPV of `fail` and the miss rate among
  passes as `verification.estimate` computes them, and the leakage rows per
  screen stratum as `leakage_estimate.json` reports them, marked
  underpowered. Every block is named by its label source.
- **Check:** with the AI labels returned as both labellers' labels on every
  row, the scorer reproduces the frozen PPV of `fail` (2 / 30), the miss rate
  and the leakage counts exactly, and with 0, 40 and 60 key rows it gives
  `pilot`, `pilot` and `audit` (`tests/unit/test_prevalence_human_labelling.py`).

The packet sent to labellers is unchanged; the manifest's `code_sha256`
records the builder as it was when the packet was built.

### A2.2 (2026-12-12, before any human label): two CSVs per labeller, and 20-row blocks

**Status.** Written and committed before any human label exists; no labeller
has returned a sheet. Found by the second follow-up review of 2026-12-12,
which scored synthetic returns only.

**What was wrong.**
- The instructions let a labeller return the two CSV files instead of the
  workbook. `score` took one file per labeller: given `--labeller 1=` twice,
  it kept the last. Keys then leakage scored as a 28-row pilot; leakage then
  keys scored the key rows and dropped the leakage rows.
- Section 5 sets the audit threshold at "at least 3 complete blocks (60
  rows)". The scorer counted the short last block (K161-K173, 13 rows) as one
  of the three, so two complete blocks plus that block (53 rows) scored as an
  audit.

**What the scorer now does.** Nothing in sections 1-5 changes; the code now
does what they say.
- Repeated `--labeller` flags for one labeller are merged. A row in two of a
  labeller's files, or a row ID that is not in the packet's key, stops the
  scoring.
- Only full 20-row blocks of key rows count towards the three. The short last
  block, when complete, is still scored for agreement and counts towards
  `full` (all 173 key rows).
- **Check:** the two CSVs in either order score as `full` on all 201 rows;
  two blocks plus K161-K173 is a `pilot` with 53 rows scored for agreement
  (`tests/unit/test_prevalence_human_labelling.py`).

The packet sent to labellers is unchanged.

## A3 (2026-12-16, before any 0.7.1 verdict on half A): a labelled 0.7.1 run

**Status.** Written and committed before any half-A panel was run through
0.7.1. Post hoc. Nothing registered changes.

**What changes.** A2 section 6 said the panels whose text dates were ordered as
text "are not re-run: the panels are spent". They are now run through 0.7.1,
the version that fixes the two faults found after the freeze, in a new and
separately labelled run. Section 6, rule 6 of the plan provides for this ("A
bug found afterwards is fixed in a new, separately labelled run, and both runs
are reported"). An external review (2026-12-16) asked for it.

**How it is used.** As a sensitivity analysis beside the 0.7.0 result, never in
its place. The corrected prevalence is not recomputed: its strata are the 0.7.0
verdicts the verification sample was drawn from, and its labels wait for the
human review (A2). Half B stays closed. The plan, with predictions, is
`validation/results/experiments/sensitivity_071/plan.md`; the run is
`scripts/sensitivity_071.py`.

**Not completed (2026-12-16).** The one job started gave no output (see the
plan's status note). No 0.7.1 verdict on half A has been seen.

**Completed (2026-12-16, 17:40).** A second attempt ran to the end. The control
reproduced all 207 saved verdicts. 0.7.1 refuses 14 of the 17 panels of section
6 of A2. With periods in true order none of the seven order-dependent verdicts
changes. Findings:
`validation/results/experiments/sensitivity_071/findings.md`.
