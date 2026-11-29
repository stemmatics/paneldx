# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project
adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.6.0] - TBD (set on release day)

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

[Unreleased]: https://github.com/stemmatics/paneldx/compare/v0.6.0...HEAD
[0.6.0]: https://github.com/stemmatics/paneldx/compare/v0.5.2...v0.6.0
[0.5.2]: https://github.com/stemmatics/paneldx/compare/v0.5.1...v0.5.2
[0.5.1]: https://github.com/stemmatics/paneldx/compare/v0.5.0...v0.5.1
[0.5.0]: https://github.com/stemmatics/paneldx/compare/v0.4.0...v0.5.0
[0.4.0]: https://github.com/stemmatics/paneldx/releases/tag/v0.4.0
