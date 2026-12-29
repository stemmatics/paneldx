# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project
adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.7.2] - 2026-12-29

Documentation and provenance, from the external audit of 0.7.1. The code in
`paneldx/` is that of 0.7.1 apart from the version number: every verdict is the
same. No study was re-run and no recorded result changed.

### Fixed

- **`REPRODUCE.md` no longer names a commit nobody can fetch.** It said to
  re-run the natural experiments from `git checkout c65c4e9`, which is not in
  this repository's public history. It now points to the public archive of that
  code.
- **The sensitivity analysis says which 0.7.1 it ran.** Its findings now state
  that the run used the development snapshot 7057385, not the released 0.7.1,
  and what changed between the two.
- **`requests` is declared in the `dev` extra.** The prevalence registry scripts
  import it and the unit tests load them; it had been arriving only through
  other development tools.

### Added

- **The preregistration ledger links the frozen code** of the four studies whose
  commits are not in the public history, now archived in
  https://github.com/stemmatics/paneldx-paper1 (`snapshots/`), and says what
  those archives do and do not show.

## [0.7.1] - 2026-12-29

Fixes from the pre-release review of 2026-12-10 and the submission review of
2026-12-28. They change `paneldx/` and `validation/harness/`, so they are kept off 0.7.0: that release
stays byte-identical to the code the three preregistered runs measured. No
frozen output is re-run or rewritten; the runs' results describe 0.7.0.

### Changed

- **Label order alone no longer fails a key** (review item 2). A key whose
  labels reproduce a column's within-period order in every period was
  `fail / positional_key_detected`; a correct key numbered once in the order of
  a column its entities never cross does the same, and the review reproduced
  that false rejection. Both fingerprints (label order and the rank lock) are
  now `warn / positional_key_suspected`: the key is measured without the
  column, and a contradiction from that measurement, a declared invariant or
  counter, or anchor lookups still fails it. The cost: a real row numbering
  with nothing declared now exits 0 with a damage-naming warning, not 1; the
  reason-aware unsafe-acceptance measure counts it as flagged either way. The
  audit finding is `key_positional_suspected`; `key_positional` is gone.
- **Three acceptance measures are named apart in the harness** (review item
  10). `metrics.summarise` writes `pass_or_warn_rate` (what an exit code lets
  through) where it wrote a status-only `unsafe_acceptance_rate`;
  `unsafe_acceptance_rate` is only the reason-aware measure (`pass`, or `warn`
  naming no damage); gate H2 stays on `pass` alone and is described so. The
  paired comparison table shows all three, and `changed_verdicts` now lists a
  change of reason within one status. Files written by earlier runs are not
  rewritten; Gate A reads either name from a baseline.

### Added

- **`paneldx.sources.finite_population_upper(k, n, population, delta)`**: an
  upper bound on the dispute share among the IDs *not* measured, for disputes
  fixed per ID and a simple random sample. The binomial (Clopper-Pearson) bound
  stays the source card's default and does not claim that. Pass the result as
  `false_alarm` (or `--source-error`).

### Fixed

- **Text time columns sorted out of time order are refused** (`validate_key`,
  `audit`, `discover_keys`). Periods are ordered by sorting, so a text column
  such as `03/01/2019` or `Mar 2019` was stepped through in alphabetical order,
  and every check that compares one period with the next read the wrong
  sequence. A text column that reads as dates and whose alphabetical order
  differs from its order in time now raises `ValueError` saying how to convert
  it; ISO dates, quarters such as `2001Q1`, year spans and labels are accepted
  as before. In prevalence half A this affected 7 verdicts (amendment A2).
  On pandas before 2.0, which has no `format="mixed"`, the dates are parsed
  value by value; the first version of this check relied on an exception that
  pandas 1.5 does not raise under `errors="coerce"`, so it accepted every text
  column there (found by the follow-up review of 2026-12-12; the tests now
  pass on pandas 1.5.3 and 3.1.2). Month-year text such as `Jul-17` is now
  read with an explicit format first: pandas 1.5 had read it as no date at
  all, so the column passed as labels and was never checked, and pandas
  3.1.2 read it as 17 July of year 1. Both versions now read it as a
  month and refuse a column that sorts out of order (second follow-up review
  of 2026-12-12).
- **The fail test's level is fixed when the lookups are designed.** When lookups
  were to be aimed at suspicious IDs but none happened to be drawn, the test
  dropped its Bonferroni factor. That choice was made after the draw. If a
  suspicion score could foresee a source's random errors, the chance of failing
  a correct key could then exceed alpha, by at most the chance of an empty aimed
  draw (below 1e-6 at the default budget of 30, 0.007 at 10). The factor now
  depends on the design alone (`uniform_share < 1`), so the bound is alpha
  whatever the score knows. Only designs with an empty aimed draw change, and
  only towards a larger p-value. No 0.7.0 result rests on the gap: where answers
  are fixed per ID, as in every study there, the old rule was valid.
- **Fixed disputes are described the same way everywhere.** The README and two
  guides said that a definitional difference recurring for the same IDs breaks
  the error model. It does not: a mistake fixed per ID is allowed. What breaks
  it is an error that strikes many IDs together at random, or a source that
  changes between the measurement and the test.
- **Source-card documentation states what the bound covers.** The module
  documentation said a card's bound gave alpha + delta on IDs it was not
  measured on. That holds for a source that errs independently on each
  lookup. When disputes are fixed per ID, the dispute share among unmeasured
  IDs is a finite-population quantity that a binomial bound does not cover;
  a post hoc hypergeometric calculation reproduces E1's random-ID
  exceedances. `CardUse` checks the population name and lookup rule, not
  coverage, and now says so. The 5% and 10% limits of protocol 3.33.1 are
  described as the preregistration's choices, not the agencies' stated
  error. Documentation only; no behaviour changes.
- **The tool-comparison table says which run it shows.** `docs/limitations.md`
  introduced the comparison as preregistered but printed paneldx's column from
  a later development run, made after its rules were changed on the same
  panels. It now gives the first run's figures too: 0% on the within-period
  shuffle (69% later) and 92% on entity merges (100% later). Documentation
  only.
- **Domain packs accept time-zone-aware dates.** The geography code-change
  rules compared aware panel dates with naive registry dates and raised
  `TypeError` (the one error in prevalence half A). Every pack date is now
  compared as a naive wall-clock time: a column in one zone keeps the date as
  recorded, a column mixing offsets is read in UTC (pandas 3 refused it).
- **The nonlinear screen no longer passes a target it cannot test.** After the
  rank transform, held-out targets beyond the training range (or between the
  same two training values) all take one value, and the screen reported a
  pass on a constant; it now reports that it cannot judge, as it does for a
  non-finite R2.
- **The held_out_3 merge enforces the freeze.** `checked_results` compared
  shards only with each other, so shards that agreed on foreign code were
  accepted. It now checks each shard's code, plan and bundle against
  `validation/held_out_3/freeze.json` and that all shards ran on one runtime
  (paneldx, Python, NumPy, pandas). Stage-1 `environment.json` from a new merge
  records the shards' runtime, with the merging machine under `aggregated_on`;
  the committed 0.7.0 file still describes the merge machine, as its findings
  say. The committed 20 shards pass the new check unchanged.

## [0.7.0] - 2026-12-28

Paper 1's release, without language models. The method is frozen at this
release's commit (validation/freeze_0.7.0_draft.md); after it, `paneldx/` does
not change before the three preregistered runs: the natural-experiments study,
the `held_out_3` locked test, and prevalence half A. Their results are added to
this entry as found.

### Results

- **Natural experiments** (run once on 2026-12-08): none of the five
  preregistered claims C1-C4 is met. Stage 1 named and caught 0 of 23
  documented real ID breaks, with or without domain packs, and named 4 of 18
  documented non-changes. At the shipped 5% source error the anchor's largest
  robust fail rate was 0.007, far below the registered 0.5. C5 is met
  conditionally: at 1% and 100 lookups it failed the COW
  country key in 82% of designs. Findings:
  `validation/results/natural/v0.7.0/findings.md`.
  - Exploratory, added 2026-12-12 and not preregistered
    (`scripts/natural_baselines.py`): on the same breaks, a robust jump
    detector named 10 of 23 breaks and 7 of 18 controls; a uniqueness check
    passed every panel. `validation/results/natural/v0.7.0/exploratory_baselines/`.
- **Prevalence, half A of the public-panel registry** (run once on
  2026-12-08/09; 278 registered candidates, 207 eligible). As paneldx found
  them: `fail` 86 / 207 = 0.415 [0.350, 0.484], and 84 of the 86 are
  `duplicate_entity_period`, meaning the key declared from the registry's
  metadata repeats within a period. Without those, paneldx failed 2 keys
  (1.0%). A blind verification of 201 sampled rows corrects the rate. Its
  labels were made by an AI reviewer under the written protocol (deviation
  D1); a second AI reviewer on a different model audited 40 rows (deviation
  D2); no label was checked by a person.
  - **Corrected prevalence of a broken ID column: 0.063 [0.020, 0.113]**,
    under the AI labels and if the 61 `cannot tell` key rows are like the
    judged ones (0.041 if none is broken, 0.407 if all are). The interval
    covers sampling only, not label error.
  - Of the fails the reviewer could judge, 2 of 30 were broken IDs (county
    names shared across states, permit unit numbers reused across lots).
  - Of the passes, 2 of 43 were broken (a documented COW recode and Bedford
    City merged into Bedford County in 2015), so a real recode passed, as in
    the natural experiments.
  - The audit agreed on 27 of 40 rows (kappa 0.42) and on 16 of 18 where both
    reviewers gave a definite label. With the second reviewer's labels the
    corrected prevalence is unchanged (0.063) and the miss rate is 1 / 39.
  - Leakage, 28 runs, underpowered: either screen failed 2 / 28. Of the
    flagged rows the reviewer could judge, 5 of 6 were leaks; of the
    unflagged, 5 of 11.
  - One run crashed on a time column with time zones (tz-naive against
    tz-aware comparison), in the descriptive pack arm after the primary check
    had returned `fail`. It is counted as `inconclusive`, as registered, and
    not re-run; primary-only, paneldx failed 87 / 207.
  - Amendment A1 (2026-12-11, after the run): the registry's file hashes show
    one dataset registered twice in half A and an analysed half-A panel with
    a byte-identical copy in half B. Counted once, `fail` is 86 / 206 and the
    corrected rate 0.063. Half B leaves out its five copies of half-A files
    and counts identical files once. A finite-population interval (not
    registered) is 0.070 [0.044, 0.112].
    (`validation/prevalence/deviations_A.md`, A1.)
  - Amendment A2 (2026-12-12, before any human label): a blind packet for two
    human labellers (`scripts/prevalence/human_labelling.py`). It fixes in
    advance how their labels are scored and used. Building it found that text
    dates are ordered as text: for 11 key rows the AI reviewers were shown
    wrong first and last periods. paneldx ordered 17 of the 207 eligible
    panels out of time order; 7 of their verdicts (5 `pass`) rest on that
    order, and none is re-run. A2.1 and A2.2 (same day, still before any
    label) make the scorer apply the pilot rule, read a labeller's two CSVs
    together, and count only full 20-row blocks towards the audit threshold.
  - The verification queue and the two label files are not published: they
    copy IDs from the source files, and some are people's names. Their SHA-256
    and what can be recomputed without them are in
    `validation/results/prevalence/half_a/v0.7.0/verification/NOT_PUBLISHED.md`.
  - The registry's list of excluded datasets is stored gzipped
    (`validation/prevalence/excluded.json.gz`); its content is unchanged
    (SHA-256 of the JSON `52701204e107b467...`).
  - Findings: `validation/results/prevalence/half_a/v0.7.0/findings.md`.
    Half B is unopened.
- **Locked test `held_out_3`** (run once on 2026-12-10, nine panels not used in
  development, protocol 3.35.0 under the runner fix 3.35.1). The domain packs
  warned no correct key (H1 met) and lowered no unsafe acceptance (H2 not met;
  predicted met). On eICU, where Stage 1 alone read every broken key
  `inconclusive`, the named pack's sex rule warned on 73 of 169 and on no
  correct key. A source card measured on 60 IDs held its bound on the two
  panels where it was usable (G1), and was reported unusable on FAOSTAT, where
  the source disagreed on 54% of IDs. At that bound, 30 lookups caught 20%
  partial and late-window damage in under half the designs (G2 not met; FDIC
  53% and 39%, NCES 28%). Stage 1 rejected 0 of 1,601 correct keys; Gate A not
  green, as predicted. Findings:
  `validation/results/held_out_3/v0.7.0/findings.md`.

### Fixed

- **A rank lock alone no longer fails a correct key** (pre-release review).
  The label-free rank lock (below) failed a key as `positional_key_detected`
  whenever every ID kept one within-period rank on a column. A correct key does
  that too when its entities never cross on the column - each entity's size
  under a common, non-linear trend - and with random labels such a panel read
  `fail` at 0.7.0 where 0.6.0 read `pass / supported`. A rank lock alone is now
  `warn`, new reason `positional_key_suspected`, which names damage
  (`damage_suspected`, and counted as a flag, not an acceptance, by the
  benchmark). The key is still measured, without the locked column, and the
  verdict says what that measurement read (`KeyReport.rank_lock_before`). A
  `fail` from anything else stands; the label-order fingerprint still fails.
  Cost: a row numbering made through a lookup table or a hash is now flagged,
  not rejected. Stable-order panels are tested as negative controls
  (`tests/unit/test_rank_lock.py`).
- **`nonlinear_leakage` no longer lets held-out targets into training**
  (pre-release review). The target was put on its rank scale over all rows
  before the entity split; the scale is now fitted on the training rows and the
  held-out rows placed on it. The size rules now judge the sampled rows and
  each half of the split, so a small sampling budget or an uneven split gives
  `inconclusive` instead of a verdict or an exception. The development
  experiment was re-run unchanged on the corrected code
  (`validation/results/development/nonlinear_leakage_split_first/`): its rule
  now gives a fail line of 0.95 (was 0.945), the warning line 0.86 and the
  minimum of 5,000 rows are unchanged, and every planted form is still caught
  in every seed. `TrapPolicy.nonlinear_deterministic_r2` is 0.95.

- **A source card is used only where it was measured** (pre-release review).
  A card records the population and lookup rule it was measured on, but
  `rates_from_card` accepted it for any anchor, though protocol 3.33.1 showed
  measured error does not transfer between populations. A card now needs
  `CardUse(population, rule_hash)` (`draw_anchor(source_card_use=...)`,
  `paneldx anchor --card-population NAME --card-rule-hash HASH`), and is
  refused without it or when either differs; the caller then states a source
  error instead. The design records where the card was used (`used_on`).
- **Benchmark summaries use one calculation and one population** (pre-release
  review). The per-dataset `broken_key` block and the case-weighted overall
  rate counted every `warn` as an unsafe acceptance, so a smoke run read 19 of
  56 there and 17 of 56 everywhere else; both are reason-aware now (the
  status-only figure is kept as `unsafe_acceptance_rate_status_only`). The new
  `broken_key_inconclusive_rate` covers the same cases with the same weighting
  as `broken_key_unsafe_acceptance` and is printed beside it;
  `inconclusive_rate` still covers every scored case.
- **The natural-experiment pack arm can run** (pre-release review).
  `paneldx.packs.validate_key_kwargs`, the hook the study's runner calls, did
  not exist, and the study's four panel kinds named no shipped pack, so every
  pack arm would have been skipped. Kinds are bound to packs by their
  documented scope (`paneldx.packs.PANEL_KINDS`), and the runner refuses to run
  without a matching `validation/natural/freeze.json`
  (`validation/natural/amendments.md`, A1).

- **A row index no longer counts as evidence for a key.** On a raw file, the
  row number R writes out as `rownames` (or any row index or record number)
  rises by one inside every entity of a file sorted by key and time, so it was
  counted as a counter supporting whatever key the file was sorted by, right or
  wrong. On the raw Snmesp file `validate_key(raw, "firm", "year")` read
  `pass / supported`; the same file without `rownames`, as the benchmark reads
  it, reads `warn / persistence_only`. The benchmark never saw this because its
  harness drops `rownames`. `validate_key` now sets row identifiers aside
  before measuring (numeric, present on at least half the rows, all distinct, on
  one arithmetic progression that they fill at least half of; any row order,
  unit or step) and names them in the new `KeyReport.row_index_columns`, the
  text, HTML and JSON reports (`row_index_columns`) and the audit's key finding.
  `discover_keys` inherits it. An age rising by one each period is not a row
  identifier and still counts. A declared column is never set aside.
  Measured under a plan committed first
  (`validation/results/experiments/row_index/`) on the 14 development,
  calibration and external panels, raw and benchmark frames: the rule set
  aside exactly `rownames` on the ten raw Rdatasets files and nothing else;
  every raw file now reads as its benchmark frame (28 of 28); no verdict moved
  on a frame without a row identifier (18 of 18); one verdict changed, raw
  `snmesp`, `pass / supported` to `warn / persistence_only`.
  New thresholds `paneldx.keys.ROW_INDEX_FILL` (0.5, unjustified: argued, not
  fitted) and `ROW_INDEX_LATTICE_TOLERANCE` (1e-6, engineering) are registered
  in `validation/thresholds.json`.

### Changed: counter detection is opt-in (0.7.0 work in progress)

- **This changes default output.** `audit()` and `paneldx audit` no longer
  look for cumulative counters unless asked: pass `audit(..., counters=True)`
  or `paneldx audit --counters`. Without the option there is no `counters` or
  `counters_inconclusive` finding, `AuditResult.counters` is `None`, the JSON
  report has no counter finding and the HTML report no "Cumulative counters"
  section. An audit that read `warn` only because of a `counters` finding now
  reads `pass`. The exit code does not change for anyone (`warn` and `pass`
  both exit 0).
- Why: the measurement below met the plan's pre-written rule for opt-in, not
  for default-on. On the real panels every flag was false (14 of 103 tested
  non-counter columns, 10 of them the `rownames` row number), and a plain
  audit read `warn` because of this finding alone on 7 of 13 raw files.
- `detect_counters`, `CounterReport` and `TrapPolicy` are unchanged and still
  public. In `validation/feature_status.json` the counter capabilities stay
  `development`, now `off` by default, with `paneldx.audit(counters=)` and
  `audit --counters` registered; their strict xfails are removed.
- When asked for, counter detection sets row identifiers aside first, as
  `validate_key` does, and lists them in `CounterReport.row_index_columns`:
  `rownames` is no longer reported as a counter (10 of the 14 false flags).

### Counter detection measured (0.7.0 work in progress)

- **`detect_counters` evaluated for the first time**, under a plan committed
  before the run (`validation/results/experiments/counters/`), on the seven
  development and six calibration panels (every numeric column labelled from
  its documentation first) and 40 synthetic panels. Recall on planted running
  totals whose flow is usually non-zero: 1.000. But 0.457 of synthetic
  upward-trending non-counters (population, price indices, nominal GDP, age)
  were flagged, and on the real panels, where no column is documented as a
  running total, 14 of 103 tested columns were flagged: the `rownames` row
  number of all ten Rdatasets files as downloaded, Cigar `cpi` and `ndi`,
  LaborSupply `age`, SumHes `pop`. A plain `paneldx audit FILE --key --time`
  read `warn` because of this finding alone on 7 of 13 raw files, all false.
  The exit code is not affected (`warn` and `pass` both exit 0). A sweep of the
  decrease allowance, the movement share and the step minimum removes none of
  the false warns.
- The plan's pre-written rule says the check should be opt-in; the measurement
  itself changed no behaviour (the change is the entry above). The counter
  capabilities move from `experimental` to `development` in
  `validation/feature_status.json`. The notes for
  `TrapPolicy.counter_decrease_rate` and `TrapPolicy.minimum_steps` in
  `validation/thresholds.json` cite the sweep; both stay `unjustified`.

### A row numbering behind a lookup table is caught (0.7.0 work in progress)

- **Rank lock** (`paneldx.rank_lock`, on by default in `validate_key`): a
  positional key whose labels were mapped through a random bijection (a lookup
  table, a hash) used to pass as `pass / supported`, because the only check for
  a row numbering read the label order. A label-free check now runs when that
  one finds nothing: if every ID judged on some measured column (at least 20,
  each with three or more untied periods) keeps one within-period rank, the key
  is `fail / positional_key_detected`, with `Fingerprint.evidence ==
  "rank_lock"`. Evaluated on the seven development panels under a plan
  committed before the run: 0 of 14 correct keys fired (raw files and harness
  frames), relabelled rekeys caught on 4 of the 4 panels with 20 or more
  entities, none of 920 short-record windows fired. Panels with fewer than 20
  entities are not covered (`validation/results/experiments/rank_lock/`). The
  metamorphic xfail on relabelling a positional key is removed.
- `Fingerprint` gains `evidence` (`label_order` or `rank_lock`) and
  `n_entities`; `rank_correlation` is None for a rank lock.
- A positional key's verdict sentence read `unknown`: its wording sat with the
  measured verdicts, which a blocked report never reaches. It now says which
  column the key reproduces or locks.

### Key discovery fixed and re-measured

- **A key must place most of the panel**: `discover_keys` considers a column
  combination only if it places at least half the rows in entities seen in two
  or more periods (`paneldx.keys.MINIMUM_KEY_COVERAGE = 0.5`, a derivation in
  `validation/thresholds.json`). Before, two measurements that repeated on 6%
  of electricity_load's rows were ranked first with `pass` above the
  documented key. Discovery is also several times faster on large panels,
  because most combinations are now screened out before they are measured.
- **No leaning on a coarser key**: a column that is a key by itself and is
  constant within a candidate's entities is withheld from that candidate's
  evidence. Such a candidate can only cut that column's histories into pieces,
  so the column being constant inside them is not evidence. A discovered
  report can therefore list fewer columns than `validate_key` on the same key.
- **Panels too small to search**: when discovery finds nothing but some
  combination would be a key on fewer than `minimum_entities` entities,
  `audit` reports `discovery_inconclusive`, naming it, instead of
  `key_missing / fail` ("Nothing in this table behaves like an entity tracked
  over time"), which was untrue of panels like Grunfeld's ten firms.
- **Measured** (`validation/results/experiments/discovery/`): v1, on the
  development panels before the fixes, failed its pre-written criterion. v2,
  under a plan committed before the fixed code ran, used the six calibration
  panels as a confirmation set because the fixes were written against the
  development panels: the documented key ranked first on 5 of 5 eligible
  panels, no wrong key `pass` at rank 1, no false discovery with the key
  removed (crime's `pctmin` is an alias, constant within each county), and
  synthetic keys 20 of 20. Discovery stays on by default and is now
  `development` in `validation/feature_status.json`; its strict xfails are
  removed.

### Measured source error (0.7.0 work in progress)

- **`paneldx.lookup`**: the second-source lookup rule of the validation runs is
  now a public API: `Check`, `LookupRule` (checks, R2 window `panel` or
  `from_first`, `rule_hash()`), `lookup` and `answer_all`. Every answer lists
  every clause that fired (R1 unresolved, R2 missing or duplicate period, R3
  value) and the periods it fired in. The validation harnesses call it. It
  reproduces all 828 per-ID answer units of 0.6.0 bit for bit
  (`validation/results/lookup_regression/`).
- **The shape rule was evaluated in E1, failed its miss gate, and was removed
  before release.** The rule (F2, `shape-1`) judged a relative check by its
  whole log-ratio series, so a stable or slowly drifting level difference
  counted as one entity. On wdi_population and imf_weo it cut the clean-key
  disputes from 59 to 28 (gate E1-d: at most 29, met). It also accepted
  renumbered keys that R3 caught: rekey misses rose from 0.05 to 0.12
  (produc), 0 to 0.07 (cigar), 0.29 to 0.80 (sumhes) and 0.06 to 0.60
  (wdi_population). Gate E1-e allowed a rise of 0.02, so it failed: another
  entity whose level is within a factor of 2 and whose growth co-moves looks
  like a stable level difference. Its cards did not transfer either (E1-b,
  below). It was never in a release; `Shape` and `LookupRule(shape=)` are
  gone from `paneldx.lookup`, and R3 is its only rule. The experiment's code
  is kept under `validation/` for reproducibility
  (`validation/harness/e1_shape.py`, which builds the rule hashes E1
  registered; the run itself is from commit b7e32ce), with the results in
  `validation/results/experiments/e1/run/summary.md`.
- **The source error splits in two**: `estimate(..., false_alarm=, miss=)`,
  `draw_anchor(..., false_alarm=, miss=)` and `load_anchor(...)`. The fail test
  uses the false-alarm rate only, and the verified bound the miss rate only.
  Both default to `source_error`, which scores bit for bit as before. A design
  with neither is still written as anchor format 1.
- **Source cards** (`paneldx.sources`): a lookup instrument's false alarms on
  correct keys and misses on planted damage, with one-sided Clopper-Pearson
  bounds (delta 0.01), the rule hash, data SHA-256s and provenance. The miss
  bound is the worst planted cell's. `paneldx anchor ... --source-card CARD`
  takes both rates from the card and refuses a `--source-error` below its
  bound, or a card that cannot decide anything. Eight development cards are
  built from committed 0.6.0 numbers in `validation/results/source_cards/`.
- **E1 (preregistered, run once): a card's bound did not carry over to the
  IDs it was not measured on** (gate E1-b failed). In 200 random halvings of a
  panel, the half left out exceeded the measured half's 95% Clopper-Pearson
  bound more often than the 8.1% allowed on cigar (13.5%), imf_weo (10-20.5%)
  and wdi_population under the shape rule (15% when whole regions are split).
  Only five panel and rule pairs had any false alarm to carry over. The
  criterion was met under both splitting schemes on one of them
  (wdi_population under R3), and under random ID splitting alone on two. The cluster bootstrap
  failed on all five, so it is not adopted. Under the plan, the cigar R3,
  imf_weo (both rules) and wdi_population shape-rule cards are exact counts on
  the IDs measured, not bounds for other IDs: **measure e on a random sample of your
  own IDs.** At the cards' bounds the fail test held (no cell above 0.05;
  gate E1-a, met on every card arm that was run). Honest e cost power: 20%
  partial or late-window damage was found 1-4% of the time on cigar and 12% on
  imf_weo at budget 30, against 96-100% and 63-94% at the stated e. The F2
  cards are in `validation/results/source_cards/e1/`; the results, provenance
  and gates in `validation/results/experiments/e1/run/`.
  - Post hoc, added 2026-12-12 and not registered
    (`scripts/e1_posthoc_finite_population.py`, after the publication
    recheck of that day). Each ID's dispute is fixed, so under random ID
    halving the disputes in the measured half are hypergeometric. The exact
    probabilities of exceeding the bound (11.7% cigar, 6.6% and 3.4%
    wdi_population, 11.9% and 12.4% imf_weo) reproduce the observed rates,
    so the ID results do not show that disputes recur for particular IDs.
    Against the same disputes shuffled over IDs, the regional rates were not
    unusual (permutation p 0.11-0.63). A hypergeometric bound on the rest of
    the panel held under ID halving (at most 3.4%), not under regional
    halving. `validation/results/experiments/e1_posthoc_finite_population/`.

### Domain packs: curated rules for recognised kinds of panel

- **`paneldx.packs`**: five versioned packs - `hospital` (11 rules), `lab`
  (18 delta checks), `finance` (6), `geography` (3 code-change registries) and
  `education_hr` (7) - built from invariants, counters, orderings (row, entity
  and sequence scope), delta limits and dated code-change registries (ISO
  3166-1 alpha-2/alpha-3, US county FIPS, a few ticker reassignments). Every
  rule cites its source. Design: `docs/domain-packs.md`.
- **Opt-in only.** `validate_key(..., packs=, pack_map=)`, `audit(..., packs=,
  pack_map=)`, `paneldx audit --pack NAME | --auto-pack [--pack-map COL=ROLE]`.
  No pack runs by default; `audit` records `pack_suggestions` and the CLI
  prints confident ones without applying them. `paneldx packs [NAME]` lists
  packs and rules; `paneldx audit --json PATH` writes the JSON report.
- **Verdicts.** New reasons `pack_rule_violated` (`warn`, in
  `DAMAGE_REASONS`) and `pack_rule_broken` (`fail`, a contradiction). A rule
  can only contradict a key once its natural violation rate has been measured
  on development data; no shipped rule has one yet, so every pack rule is
  warn-only in this release. Row-level orderings and registry findings never
  touch the key's verdict; they are audit findings (`pack_data_quality`,
  `pack_code_change`).
- **Development evaluation, run once under a plan committed before it**
  (`validation/results/experiments/domain_packs/`). Only the local development
  and calibration panels were used, and only one rule has a column in them:
  `hospital.age_advances_with_time` on laborsupply (PSID) breaks on 25 of
  4,788 annual steps under the correct key (0.52%, one-sided 95% upper bound
  0.73%). The plan's promotion rule needs two panels from two families, so
  **no rule was promoted** and no pack changed; every rule is still warn-only.
  The lab, finance and education_hr packs and ten of the eleven hospital
  rules could not be evaluated on local data. On laborsupply's corruption
  cases the age rule warned on no correct key (0 of 161), on every shuffle,
  positional rekey and late-window case, and on partial corruption and merges
  from 5% of entities; it cannot see a split. Unsafe acceptance on the broken
  keys fell from 63.2% to 28.7% with the pack, false rejection stayed 0.
- **Pack suggestion** is registered as its own feature (`pack_suggestion`,
  development) in `validation/feature_status.json`: on the 13 panels' columns
  it made no confident suggestion, with or without the key, which was the
  plan's criterion for leaving it on by default; the four strict-xfail
  findings for it are retired. It recorded one wrong non-confident
  suggestion (snmesp `k`, log capital, as `lab.potassium`). Recommended, not
  applied: keep one- and two-character role names (`k`, `na`, `ca`, `cr`,
  `hb`) out of automatic matching. `domain_packs` stays experimental.

- **Lab pack v2**: the one- and two-letter names `k`, `na`, `ca`, `cr` and
  `hb` no longer match a column automatically (the development run matched a
  capital-stock column `k` to potassium); map such columns with `--pack-map`.

### Single-ID break scan

- **Single-ID break scan** (`paneldx.breaks.detect_breaks`;
  `KeyValidationPolicy(break_scan=True)`; `paneldx audit --breaks`). Finds IDs
  whose history becomes a different entity at one date - a recycled code, a
  merger or split that kept its code - which the trimmed entity score cannot
  see. Each flag names the ID, the date and the columns that moved, with a p-
  and q-value. A flag is `warn / entity_break_suspected` (in `DAMAGE_REASONS`,
  `damage_suspected`), never `fail`. Under `--independent-errors`,
  `paneldx anchor` runs the scan and targets flagged IDs first; the default
  anchor targets as 0.6.0 did (see the measurement below). Method in docs/how-it-works.md; preregistered
  development evaluation, and the default it set, in
  `validation/results/experiments/break_detector/`.
- **Anchor targeting by the break scan, measured**
  (`validation/results/experiments/anchor_targeting/`, plan committed before
  the run; development and synthetic panels). The default fail test kept false
  fail at or below alpha for uniform, 0.6.0 and 0.7.0 suspicion alike, but
  where the scan alone flagged IDs it lowered the chance of failing a damaged
  key by about half, and the preregistered criterion for keeping it on by
  default failed. Opt-in is recommended; the default is unchanged here, and
  `validation/feature_status.json` lists it as development with the finding.
- `single_id_break` and five negative controls (`transient_shock`,
  `column_rescale`, `macro_shock`, `trend_change`, `gap_reentry`) in
  `validation/harness/corruptions.py`, registered in `BREAK_PROCEDURES`, apart
  from the protocol's `CORRUPTIONS`.

### Non-linear leakage screen

- **`nonlinear_leakage`** (the `ml` extra; `audit(..., nonlinear=True)`;
  `paneldx audit --target COL --nonlinear`). Gradient-boosted trees rebuild the
  target from its features with whole entities held out, on the target's rank
  scale, and report the R² a straight line reaches on the same split beside
  it. Catches products, ratios, margins, thresholds, buckets, logs,
  exponentials, saturation and piecewise formulas that the linear screen
  misses. `fail` at 0.945, `warn` at 0.86, `inconclusive` below 5,000 rows;
  without a key it can warn but not fail. Opt-in; the linear screen is
  unchanged. Lines set by a rule written before the development benchmark ran:
  `validation/results/development/nonlinear_leakage/`.

## [0.6.0] - 2026-11-30

The publication release. The method was frozen under validation protocol
3.27.0; every later change is a recorded defect correction (3.30.x, 3.32.x),
and the release was tested once on panels nobody in the project had used
(3.33.0, result 3.33.1). Every result below, failures included, is committed
under `validation/results/`.

### What this means for your verdicts

- **`pass` no longer means "the key is right".** Every check compares an entity
  with its own past, so a key that was wrong from the first period agrees with
  itself. A pass with nothing independent behind it now reads *not verified*:
  "no contradiction was found, but nothing here can rule out damage that was
  present from the first period". `status` keeps its four values; the new
  `verification` field says what the verdict rests on.
- **Panels where nothing is constant can now pass or warn.** Ordinary columns
  count as evidence when they stay closer to the same entity's previous value
  than to another entity's. On their own they reach `warn` (`persistence_only`),
  never `pass`: a partly corrupted key still persists.
- **A key made by sorting each period and numbering the rows now fails**
  (`positional_key_detected`), and the report names the column it was sorted on.
- **A fully shuffled key reads `inconclusive` / `no_linkage_information`.** It is
  not called damaged, because a correctly keyed panel of noise looks the same,
  but it exits with code 2 and so still stops a pipeline.
- **You can now check a key against the system that issued its IDs.** Look up
  about 30 IDs and the answers can fail the key (`anchor_mislinked`) or verify
  it (`anchor_verified`). The error bounds hold only if your stated source
  error is right, so **measure it first** on IDs whose key you trust (see
  `docs/how-it-works.md`, "Measure your source first"). In the locked final
  test, two of three official sources disagreed with the panel more often than
  their documentation suggested.
- **Damage present from the first period is still not detected without help.**
  On balanced academic panels a key that is partly wrong from the start is
  usually accepted, as `pass` or as a `warn` that names no damage. Anchor
  lookups or confirmed entities are the remedy; the file alone is not enough.

### Added

#### Anchor lookups: checking IDs against the system that issued them

- **`paneldx anchor DATA --key ... --time ...`** draws IDs to look up and writes
  a design file (`.paneldx-anchor.json`, bound to the data by SHA-256 and to the
  key and period columns, holding every ID's suspicion score and inclusion
  probability) and a lookup sheet (`.paneldx-anchor.csv`, columns `id,answer`,
  most suspicious first). Half the budget is uniform; the other half follows
  `--scores` if given, else each entity's stranger probability from paneldx's
  own contamination fit when it flagged anything, else nothing (all uniform).
  Whatever supplies these suspicion scores is called "the AI" below and in
  the code, after the active-inference literature the design follows.
  The design file records which, and the command prints how many `different`
  answers fail the key and how many uniform lookups a `verified` needs.
- **`paneldx audit ... --anchor DESIGN [--anchor-answers CSV] [--source-error E]`**
  and `validate_key(..., anchor=...)` / `audit(..., anchor=...)` score the
  answers with exact, finite-sample tests and put the result on
  `KeyReport.anchor`, in the text, HTML and JSON reports. A design for another
  file, key, period column or set of IDs is refused (`AnchorMismatch`). The
  settings that decide the verdict (source error e, alpha, the 10% verified
  claim, and the fail rule) are fixed at the draw and can only be made stricter
  afterwards.
- **The fail test (protocol 3.32.2).** By default it holds for a source that is
  wrong on *fixed* IDs, even when the AI choosing half the lookups knows which
  IDs those are; a register disputed on particular IDs, and an outlier that
  looks suspicious *because* the register disagrees with it, are the normal
  case. Two counts are each bounded whatever the AI chose (Hoeffding 1956,
  Theorem 4): the uniform part's `different` answers against Binomial(N, q·e),
  and all `different` answers against Binomial(N, e), Bonferroni-combined; with
  no targeted lookup the uniform count is used alone. A correct key fails at
  most alpha of the time if the source errs at most e.
- **`--independent-errors`** (`draw_anchor(..., independent_errors=True)`),
  declared when the design is drawn and stored with it: the caller asserts the
  source's errors are random slips, independent of which IDs are asked. The
  `different` answers among the asked IDs are then compared with
  Binomial(asked, e), a far more powerful test, and one that an AI aligned with
  the source's fixed disputes breaks (measured: a correct key failed 96–100% of
  the time in simulation, 64% on a real source below its stated error).
- **Uniform fallback.** When the budget is no larger than the number of
  `different` answers the default test needs over all N IDs, targeted lookups
  could never fail a key on their own, so `draw_anchor` draws every lookup
  uniformly and the design note says why. In the locked final test this
  detected 1–42 points more than the AI-targeted design.
- **A fresh random seed per design.** With no `--seed`, a seed is drawn from the
  operating system and recorded in the design. A fixed default seed made the
  draw a fixed function of the IDs, so against fixed disputes the verdict was
  fixed rather than tested. Draw once, before any answer, and never redraw.
- **The verified bound allows for a source that misses damage.** From the
  uniform part only, a Chernoff upper bound on the share of `different`
  answers, divided by 1 − e, bounds the mislinked share. Without the division a
  source that confirms whatever it is shown could verify a damaged key more
  than alpha of the time (at 10% damage, a miss-only source at e = 0.30, every
  ID asked: the old bound verified more than alpha of the time and the
  corrected one does not; asserted in `tests/unit/test_active_anchor.py`).
- **What the error bounds assume**, stated in the docstrings and the guide: each
  ID's chance of a false alarm averages at most e over the panel's IDs; each
  mislinked ID's chance of a miss averages at most e over this panel's
  mislinked IDs; and IDs err independently of one another. A source that
  answers many lookups wrongly together, such as a definitional difference
  that recurs for the same entities, is outside the model.
- **Verdict rules.** An anchor `fail` fails the key with reason
  `anchor_mislinked` (from pass, warn or inconclusive; an existing `fail` keeps
  its reason). An anchor `verified` adds `anchor_lookups` to what the verdict
  was checked against; it does not cancel a structural `fail` or a `warn`
  naming damage, and it turns an `inconclusive` key into
  `pass / anchor_verified`. An inconclusive anchor changes nothing and is still
  reported. Blank answers count against whichever claim is being made, and
  alone never produce a verdict. The anchor is applied even where the
  measurement abstained.
- `paneldx.Anchor`, `AnchorDesign`, `AnchorResult`, `AnchorMismatch`,
  `draw_anchor`, `load_anchor` and `read_answers`; `paneldx.active_anchor`
  holds the statistics (`design`, `estimate`, `fail_p_value`,
  `robust_fail_threshold`, `plan_budget`). The report also gives an
  inverse-probability-weighted estimate of the mislinked share with an
  asymptotic interval, labelled approximate; it drives no verdict.
- `Contamination.stranger_probability`: each scored entity's posterior
  probability of belonging to the stranger component (empty when the fit was
  not identifiable). It feeds the anchor's default suspicion; no verdict reads
  it.

#### Evidence and verdicts

- **Persistence evidence** (`paneldx.evidence`): whether each column's value
  stays closer to the same entity's previous value than to another entity's,
  against entity labels shuffled within each period, over 199 permutations with
  a Benjamini-Hochberg correction. A thousand-entity panel with no invariant
  column now passes when keyed correctly, given an invariant or counter, and
  warns on persistence alone.
- **The rekey fingerprint** (`paneldx.fingerprints`): a key that reproduces a
  column's within-period order in every period is a row numbering. It caught all
  13 rekeyed development panels in `v0.6.0-final`, with no false positive on
  their documented keys, runs before the entity-count minimum, and yields to a
  declared invariant or counter so a caller is told about the rule they stated.
- **The mislinked share, estimated.** `KeyReport.contamination` (`fraction`,
  `low`, `high`, `scale`, `entities`, `persistence_margin`, `identifiable`)
  estimates the share of entities linked to the wrong rows as a mixture whose
  stranger component is known exactly from the shuffled labels, with a 95%
  bootstrap interval and the entities most likely responsible.
- **The contamination verdict comes from a rise, not a level** (3.16.0). A
  verdict needs a reference: confirmed entities, a stored trusted run, or the
  file's own early window, strongest first. `warn` (`partial_discontinuity`)
  when the rise above it reaches `contamination_rise_warn` = 0.10, `fail`
  (`entity_discontinuity`) when the rise's lower bound does, and in both cases
  only when the flagged entities have lost their persistence the way swapped
  rows do. Without a reference the estimate is reported and judges nothing.
  The within-file reference needs 20 entities in both halves, 6 periods, and a
  fit that completes on both.
- **The linkage test** (3.30.0, 3.30.9): whether each row's assigned next row is
  closer than 20 alternatives drawn from the rows it is exchangeable with. When
  it cannot beat chance and nothing else corroborates the key, the verdict is
  `inconclusive / no_linkage_information`, never a damage claim.
- **Merge-shaped duplicates** (3.30.0, 3.30.7): a duplicated cell whose rows
  differ is a conflict; two entities with conflicts in at least three periods
  fail the key as `duplicate_entity_period` even below the 1% tolerance.
  Identical copies (a double load) count only towards the tolerance.
- **What the verdict rests on**: the `verification` field (`contradicted`,
  `damage_suspected`, `checks_did_not_run`, `not_verified`, `checked_against`)
  and `checked_against`, in the HTML report, the CLI headline and the new JSON
  output (`paneldx.to_json`). Only confirmed entities, a stored trusted level
  and anchor lookups count as independent; the within-file split does not.
- **`paneldx review`**: a person answers whether pairs of adjacent rows are the
  same entity. Candidates come from flagged entities first, then the least
  convincing transitions anywhere in the panel, then a fifth at random, so
  review can start when the model found nothing. Answers are bound to the data
  by SHA-256 and read back with `--review` or `validate_key(review=...)`. A
  `same` pair covers those two rows only; only a `history` answer from an
  external source may hold an entity in the real component or feed a
  reference; a `different` pair warns (`reviewed_pair_mismatch`) and a
  `different` history fails (`reviewed_history_mismatch`). Human discovery is
  always reported apart from model detection.
- Reason codes `positional_key_detected`, `persistence_only`,
  `entity_discontinuity`, `partial_discontinuity`,
  `no_within_entity_continuity`, `no_linkage_information`,
  `reviewed_pair_mismatch`, `reviewed_history_mismatch`, `anchor_mislinked`
  and `anchor_verified`; finding code `key_positional`.
  `entity_split_suspected` is defined but not emitted: the exit/re-entry split
  check is measured and reported with `drives_verdict: false`, because it
  failed its gate on the customer-shaped panel (3.30.1).
- `KeyReport.measurement`, `blocked_by`, `declared_violation_entities`,
  `evidence_detail`, `supporting_cols`, `sampled_entities`, `fingerprint`,
  `reference`, `linkage`, `split`, `reviewed` and `anchor`.
- `KeyValidationPolicy.alpha`, `pass_supported_fraction`,
  `pass_minimum_supported_columns`, `warn_supported_fraction`,
  `minimum_usable_columns`, `contamination_rise_warn`,
  `stranger_persistence_margin`, `no_continuity_share`, `linkage_alternatives`,
  `merge_entities`, `merge_periods`, `sample_cells`, `sample_entities` and
  `sample_minimum_periods`.

#### Packaging and validation

- Optional extra `ml` (scikit-learn), plus `full`. No 0.6.0 check uses `ml`;
  it is declared for the non-linear target reconstruction planned for 0.7.0.
  `import paneldx` never fails because an extra is absent, and reading a
  format whose extra is missing stops with the install command.
  `paneldx.optional` records what each extra provides and why.
- Four panels from outside econometrics, registered before paneldx ran on any
  of them: Beijing Multi-Site Air Quality, Online Retail II and
  ElectricityLoadDiagrams as development panels, and the MIMIC-IV demo's
  outpatient measurements as the first `external` panel. Thirteen development
  panels in all. Each derived panel has a deterministic preparation script and
  checksums on the raw archive and on the prepared panel.
- A second held-out split, `held_out_2` (World Bank WDI population, IMF WEO,
  BEA state income), each with an official second source, run once for the
  locked final test and now spent.
- Validation protocol 3.0.0 through 3.33.3, every amendment indexed in
  `protocol.md` section 9 and recorded in `protocol.json`; the experiment
  harnesses under `validation/harness/`; `REPRODUCE.md`.
- `scripts/fetch_validation_data.py --include-external` and `--include-large`;
  manifest fields `raw_url`, `raw_sha256`, `raw_bytes` and `prepare`.
- `scripts/check_validation_setup.py` refuses an experiment specification whose
  alpha sits below its own permutation floor.
- `docs/dependencies.md`, CI jobs for dependency floors and install shapes, and
  a pre-push guard for the Python floor.

### Changed

- **Persistence alone reaches at most `warn`** (`persistence_only`); `pass` also
  needs an invariant or a counter among the supporting columns. On the
  benchmark, persistence accepted 70% of partially corrupted keys at every level
  from 1% to 50%, the same counts at each, so the verdict never moved with the
  damage. An invariant or a counter can be broken, and a corrupted key breaks
  it.
- Verdicts read the supported fraction: `pass` at 0.40 with at least two
  supporting columns, `warn` from 0.15, `inconclusive` below that or with fewer
  than three usable columns. `fail` still comes only from a contradiction.
- **A reviewed `same` covers those two rows only.** It used to clear the whole
  entity, which was unsafe for damage beginning later.
- **Confirmations that cannot be used are said out loud.** Fewer than twenty
  scored histories cannot form a reference (3.30.10), and `review_refusal`
  carries the count and the reason into every output.
- Entities are scored by a **trimmed mean** of their squared steps (largest 10%
  dropped), chosen against two criteria declared before three candidates were
  measured (3.18.0, 3.19.0). The cost is recorded: `entity_merge` worsened
  0.167 → 0.200.
- A column whose modal value covers 99% of rows is not used as a measurement.
- Review shows each entity's least convincing transition rather than its first
  two periods.
- **Key measurement is cut to a budget of 200,000 entity-period cells, on both
  axes**: entities capped at 5,000, then periods in consecutive windows spread
  across the record, never fewer than 30 per entity. The report names the
  windows. The structural checks still see every row. 41,437,378 rows validate
  in 147 seconds at 7.9 GB peak.
- Large audits are faster: the rekey fingerprint ranks each column within
  periods in one grouped pass instead of once per period per column.
- The supported Python floor is 3.11. Parquet and Feather no longer carry a
  Python-version gate.
- The HTML banner reports a status per check (`Entity key: FAIL · Target
  reconstruction: PASS`). `result.worst` is unchanged and still drives exit
  codes.
- Finding text is composed as a sentence rather than concatenated onto a
  lowercase verdict fragment.
- Benchmark metrics are reason-aware: a `warn` on evidence against the key is a
  flag, not an acceptance, read from the single list
  `paneldx.verify.DAMAGE_REASONS` (3.30.8).
- `KeyReport.discontinuous_share` is deprecated in favour of `contamination`
  and will be removed in 0.7.
- **Finding codes:** `key_supported` is replaced by `key_not_verified` (nothing
  independent was checked) and `key_checked_against` (something was), and
  `key_positional` is new. Code that matched `key_supported` must match both.

### Removed

- `KeyValidationPolicy.minimum_null_gap`, `supported_evidence_fraction` and
  `weak_evidence_fraction`. The first was the one calibrated threshold of 0.5.x,
  a crude stand-in for asking whether a column beats the shuffled reference;
  `alpha` now asks that of every column directly. The other two are renamed:
  `pass_supported_fraction` and `warn_supported_fraction` carry the same 0.40
  and 0.15 defaults. The 0.5.0 calibration is kept as a record and marked
  superseded in the protocol.
- **The absolute contamination thresholds no longer decide anything.**
  `fail_contaminated_low` (0.35), `warn_contaminated_fraction` and
  `warn_contaminated_low` remain on `KeyValidationPolicy` so the frozen
  calibration grid still names real fields, but no verdict reads them since
  3.16.0. They are slated for removal in 0.7.

### Fixed

- **The fail test no longer breaks when the AI points at the source's
  disputes** (3.32.2; found in the real-source test of 3.32.1, see Added).
- **The verified bound no longer assumes the source errs symmetrically**
  (3.32.0; see Added).
- **A failed fit no longer prints a number.** When every entity is a stranger
  there is no second group to separate, and the share returned was the
  search's starting value: exactly `0.500` on 45 of 130 fully shuffled
  benchmark cases. The fit now reports `contamination_not_identifiable`.
- **A panel where no column holds its shape within an entity says so**
  (`no_within_entity_continuity`), instead of `insufficient_evidence`.
- **The strongest evidence of a broken key is no longer discarded.** With no
  unflagged group to compare against, a fully shuffled panel that read 99.7%
  mislinked came back `warn`. The estimate now stands in that case, provided
  some column persists under the key.
- **A gap between two periods is no longer counted as a step.** A panel with
  holes, or a sampled panel, measured missing periods as movement, and
  persistence read up to 0.23 low, always towards false rejection. The minimum
  window rises from 3 to 20.
- **No-linkage yields to an invariant** (3.30.2), and its alternatives come
  only from rows exchangeable under a shuffle (3.30.3), drawn in one pass
  (3.30.5; worst case 10,173 s → 0.3 s).
- **Scattered duplicate copies no longer fail a correct key** (3.30.6, 3.30.7).
- **Twenty offered confirmations no longer count as twenty histories**
  (3.30.10): duplicates are removed and only histories that contribute scores
  count.
- Review matched integer entity codes against a name-keyed column and offered
  nothing, or the wrong rows.
- A contradicted key records that its measurement never ran, instead of
  printing `0 of 0 columns explained` from unset defaults.

### Documentation

- `docs/how-it-works.md` describes the final anchor rule and gains **Measure
  your source first**: look up a trusted sample, count disagreements, and use a
  Clopper-Pearson upper bound as `--source-error`.
- `docs/interpreting-results.md` covers the `verification` field, every reason
  code and how to read an anchor result; `docs/api.md` documents the anchor
  API; `docs/limitations.md` records the held-out and locked-test results, the
  conditional anchor error bounds and the existing-tools comparison.
- `validation/protocol/protocol.md` section 9 indexes every amendment, 1.1.0
  to 3.33.3.
- `ROADMAP.md`, `docs/roadmap-0.7.0.md` and the new `docs/roadmap-0.8.0.md`
  outline 0.7.0 (Paper 1, no language models) and 0.8.0 (Paper 2).

### Validation results, published as found

- **Development** (13 panels, 5,044 cases, `v0.6.0-final`, method 3.30.7):
  false rejection 0 of 13 undamaged panels; every rekey caught; unsafe
  acceptance 0.287 [0.181, 0.385] beside inconclusive 0.280. Gate A is not
  green: 4a, 4b, 4d, 5 and 6 fail.
- **Held-out** (3.30.4; 7 panels, 2,716 cases, the 3.27.0 method): false
  rejection 0 of 7; unsafe acceptance 0.456 [0.424, 0.494] beside inconclusive
  0.160, worse than development. A key partly wrong from the first period was
  accepted on 97% of cases (`pass / supported` or `warn / persistence_only`).
- **Locked final test** (3.33.1; `held_out_2`, method at 85fc3ae). Stage 1: 0 of
  568 key-correct cases rejected, every rekey caught, unsafe acceptance 0.139
  beside inconclusive 0.572; Gate A not green, as predicted. Stage 2: the Census
  source disputed 0 of 51 states and no correct key was wrongly failed in any of
  24 cells, including an AI aimed at the source's disputes. UN population
  disputed the World Bank on 7.8% of economies (stated 5%) and the IMF on 21%
  (stated 10%), so the error bound is not claimed there: the default rule's
  false fail rose to 0.073 and 0.454, and the old independent-errors rule failed
  the correct key every time with an aligned AI.
- **Existing tools** (3.29.0; 13 panels, seed 0): pandera and Great
  Expectations flagged no clean file and caught duplicate and merged cells but
  no shuffle, rekey, partial or late-window damage; deepchecks flagged 62% of
  undamaged files (100% when given the clean panel). paneldx claimed damage on
  0% of clean files and caught every rekey.
- **The transition-level detector** (`paneldx/transitions.py`) failed two of
  eight preregistered gates (3.26.1) and is wired into no verdict. AUROC
  0.86–0.99 on balanced panels, 0.62–0.65 on the customer-shaped panel, and 18%
  of clean transitions called wrong against a 5% bar.
- **Day-one damage cannot be detected universally from the file alone** with
  the current method (3.20.1, 3.21.1, 3.22.1): even with the correct answer
  handed over, 10% damage separated on 6 of 13 panels and the customer-shaped
  panel on none.


## [0.5.2] - 2026-09-05

Maintenance only. No diagnostic behaviour, threshold or verdict changes, and no
scientific results were regenerated.

### Fixed

- Replaced the old Zenodo concept DOI in the README with
  [10.5281/zenodo.22339487](https://doi.org/10.5281/zenodo.22339487), the
  concept DOI created for the current repository's archive family.

### Changed

- Updated the pinned `actions/attest-build-provenance` revision to v2.4.0,
  which uses the current GitHub Actions runtime.
- Added the concept DOI to `CITATION.cff` and to the release metadata check.

## [0.5.1] - 2026-09-05

Maintenance only. No diagnostic behaviour, threshold or verdict changes, and no
scientific results were regenerated.

### Fixed

- README documentation links are absolute GitHub URLs pinned to the release
  tag. They were relative, which works on GitHub but not on PyPI, where the
  README is rendered standalone and a relative target resolves against the
  project page. The 0.5.0 page keeps its broken links: PyPI does not allow a
  released description to be edited.

### Changed

- Added a Zenodo concept DOI badge. The repaired repository integration later
  created a new archive family; 0.5.2 records its concept DOI.

### Added

- `scripts/check_readme_links.py`, run in CI, which fails on a relative README
  link, a repository URL not pinned to the current release tag, a pinned target
  missing from the working tree, a non-https link or an empty target. Live
  badge URLs are allowed through deliberately.
- `scripts/check_release_metadata.py`, which checks that the package version,
  the README tag, `CITATION.cff` and `.zenodo.json` agree, and optionally that
  they match a given tag.

## [0.5.0] - 2026-09-05

### Changed

- `fail` now means the data contradicts the key. Three things produce it:
  duplicate entity-period cells above tolerance, a declared invariant that
  changes within an entity, and a declared monotone column that falls.
- A low evidence share, or a key indistinguishable from shuffled labels, is now
  `inconclusive` rather than `fail`.
- Produc moves from `fail` to `inconclusive`. Across the benchmark, all 741
  correct-key cases that failed under 0.4.0 no longer fail. Documented-key
  failures fell from 4 of 10 to 0, with no loss in detection of duplicate
  entity-period contradictions.
- `discover_keys` ranks the best candidate first. It previously sorted on the
  status priority directly, which put a rejected candidate above a supported
  one, and `audit` takes the first report as the chosen key.
- `minimum_null_gap` 0.05 to 0.10, fitted on the calibration split under a grid
  written before the run. The only calibrated threshold in the package.
- The CLI exits 2 rather than 1 where a key can no longer be judged.
- Unit and regression tests run without network access; the public panels moved
  to a separate CI job.
- Parquet and Feather input requires Python 3.10+.

### Added

- `invariant_cols` and `monotone_cols` on `validate_key`, `discover_keys` and
  `audit`; `--invariant` and `--monotone` on `paneldx audit`.
- A `reason` on every `KeyReport`: `supported`, `weak_support`,
  `insufficient_evidence`, `duplicate_entity_period`,
  `declared_invariant_broken`, `declared_monotone_broken`.
- `validation/protocol/`: the validation protocol, its machine-readable copy
  and the calibration grid.
- `validation/manifests/datasets.json`: seventeen datasets with source,
  citation, reviewed licensing, entity and time columns, SHA-256, shape, family
  and key evidence. Three candidates were rejected, with reasons recorded.
- Calibration and held-out splits. A family may not span two splits. Held-out
  data needs `--include-held-out` even to be named.
- `validation/harness/`: twelve reproducible corruption procedures, family-level
  metrics, a benchmark runner, calibration and comparison.
- `validation/results/`, versioned per release, with the 0.4.0 baseline and a
  case-by-case comparison.
- `scripts.check_validation_setup` and a pinned environment in
  `validation/requirements.txt`.
- `--check`, `--dataset` and `--role` on the dataset downloader.

### Fixed

- The dataset downloader verifies a SHA-256 before a file is given the name the
  suite reads, and verifies files already on disk rather than trusting them.
- A broken sentence in the README limitations section.

### Removed

- `tests/validation/panels.json`, split between `validation/manifests/datasets.json`
  and `tests/validation/expected_results.json`.

### Documentation

- The four original public panels are development data, not external validation.
- `docs/limitations.md` reports what the benchmark measured, labelled as
  development diagnostics at three shuffles rather than validation estimates.
- `docs/interpreting-results.md` documents every reason code.
- The PopNet narrative moved to `case_studies/popnet_reanalysis/`.

## [0.4.0] - 2026-08-25

### Added

- Added an `inconclusive` result when there is not enough data for a decision.
- Added policy objects for changing validation thresholds.
- Added fixed finding codes to audit results.
- Added period-step support for checking time gaps.
- Added an option to run checks with a weak key.
- Added validation tests using four public panel datasets.
- Added threshold sensitivity results.
- Added a post-publication PopNet case study and a synthetic example.
- Split tests into unit, regression and validation folders.
- Added CI checks for tests, linting, formatting, typing and package builds.

### Changed

- Separated calculations, status decisions and report wording.
- Compound keys now keep their original values and data types.
- Leakage checks exclude the key, time and target columns by default.
- Persistence checks use only adjacent periods.
- Duplicate entity-period rows now make the check inconclusive.
- Within-entity checks run only when the key is supported.
- The package version is read from `paneldx/__init__.py`.
- File formats supported by the CLI are now tested.

### Fixed

- Small panels could previously be reported as passing.
- Checks with insufficient data could look favourable.
- Missing key or time values could create incorrect groups.
- Different compound-key values could become the same string.
- Duplicate periods could be counted as time movement.
- Key discovery could hide candidate errors.
- Persistence checks could include non-adjacent periods.

### Documentation

- Clarified that the PopNet findings were produced after the 2025 paper.
- Added documentation about thresholds, limitations and known false results.

[Unreleased]: https://github.com/stemmatics/paneldx/compare/v0.7.2...HEAD
[0.7.2]: https://github.com/stemmatics/paneldx/compare/v0.7.1...v0.7.2
[0.7.1]: https://github.com/stemmatics/paneldx/compare/v0.7.0...v0.7.1
[0.7.0]: https://github.com/stemmatics/paneldx/compare/v0.6.0...v0.7.0
[0.6.0]: https://github.com/stemmatics/paneldx/compare/v0.5.2...v0.6.0
[0.5.2]: https://github.com/stemmatics/paneldx/compare/v0.5.1...v0.5.2
[0.5.1]: https://github.com/stemmatics/paneldx/compare/v0.5.0...v0.5.1
[0.5.0]: https://github.com/stemmatics/paneldx/compare/v0.4.0...v0.5.0
[0.4.0]: https://github.com/stemmatics/paneldx/releases/tag/v0.4.0
