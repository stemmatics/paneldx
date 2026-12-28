# API reference

Everything is importable from the top level:

```python
from paneldx import (
    audit,
    AuditResult,
    Finding,
    to_html,
    to_json,
    validate_key,
    discover_keys,
    KeyReport,
    entity_key,
    detect_counters,
    CounterReport,
    target_leakage,
    LeakageReport,
    persistence_baseline,
    BaselineReport,
    Status,
    PASS,
    WARN,
    FAIL,
    INCONCLUSIVE,
    # anchor lookups
    Anchor,
    AnchorDesign,
    AnchorResult,
    AnchorMismatch,
    draw_anchor,
    load_anchor,
    read_answers,
    # thresholds
    KeyValidationPolicy,
    TrapPolicy,
    DEFAULT_KEY_POLICY,
    DEFAULT_TRAP_POLICY,
)
```

## Statuses

Every check carries a structured `status`, one of four strings:

| Status | Meaning |
|--------|---------|
| `"pass"` | The check ran with sufficient evidence and found no issue |
| `"warn"` | The check ran and found a non-blocking concern |
| `"fail"` | The check ran and found a contradiction |
| `"inconclusive"` | The check could not decide; no conclusion is allowed, favourable or otherwise |

Overall severity orders them `fail > inconclusive > warn > pass`: a
contradiction outranks a question the data could not settle, and an unsettled
question blocks any overall claim.

---

## Policies

Thresholds are fields on two frozen dataclasses in `paneldx.policy`:
`KeyValidationPolicy` (tolerances and minimum sizes for key checks) and
`TrapPolicy` (counter, leakage and baseline cut-offs). Every check accepts a
`policy` argument; `audit` accepts `key_policy` and `trap_policy`. Defaults are
`DEFAULT_KEY_POLICY` and `DEFAULT_TRAP_POLICY`; see
[limitations.md](limitations.md) for their calibration status.

---

## `audit(df, time_col, *, key=None, target=None, invariant_cols=None, monotone_cols=None, features=None, max_columns=2, top_k=3, period_step=None, allow_weak_key=False, key_policy=DEFAULT_KEY_POLICY, trap_policy=DEFAULT_TRAP_POLICY, source=None, review=None, anchor=None, packs=None, pack_map=None, nonlinear=False, counters=False)`

Run every check in one pass. Validates `key` if given, otherwise searches for one
and runs the rest under the best candidate.

The persistence baseline, and counter detection when asked for, run only when
the chosen key is supported; `allow_weak_key=True` extends that to a weakly
supported key. Under a failed or unjudged key they are skipped and the findings
say so. Counter detection (`detect_counters`) is off by default since 0.7.0:
pass `counters=True` to run it and get the `counters` or
`counters_inconclusive` finding. On real panels it warned about row numbers,
ages, populations and price indices, never about a documented running total
(see [limitations.md](limitations.md#counters)). The leakage
test uses `features` when given; by default it uses every numeric column except
the key columns, the time column and the target, since identifiers and time
indexes are not predictors just because they are numeric. `period_step`
declares the cadence for the persistence baseline (see `persistence_baseline`).
`review` and `anchor` are passed to `validate_key`; an anchor needs `key`,
because it was drawn for one key.

Returns `AuditResult`. Raises `KeyError` if `time_col` is not in the frame.

### `AuditResult`

| Attribute | Type | Notes |
|-----------|------|-------|
| `n_rows`, `n_columns`, `n_periods` | `int` | Shape of the input |
| `time_col` | `str` | |
| `key_was_supplied` | `bool` | False when the key was discovered |
| `key_reports` | `list[KeyReport]` | Best first |
| `rejected_candidates` | `list[tuple[tuple[str, ...], str]]` | Discovery candidates that raised a data error, with the reason |
| `counters` | `CounterReport \| None` | Only when `counters=True` and the key is supported (or weak, with `allow_weak_key=True`) |
| `leakage` | `LeakageReport \| None` | Only when `target` was given |
| `nonlinear_leakage` | `NonlinearLeakageReport \| None` | Only when `target` was given and `nonlinear=True` |
| `baseline` | `BaselineReport \| None` | Only when `target` was given |
| `chosen` | `KeyReport \| None` | The key the rest of the audit ran under |
| `findings` | `list[Finding]` | Worst first |
| `worst` | `str` | `"fail"`, `"inconclusive"`, `"warn"` or `"pass"` |
| `discovery_blocked` | `str \| None` | Why key discovery could not run, when it could not |

### `Finding`

Frozen dataclass with four fields. `code` is the stable machine-readable
identifier; headline and detail are prose and may change between releases.

| Field | Notes |
|-------|-------|
| `code` | One of `key_not_verified`, `key_checked_against`, `key_weak`, `key_inconclusive`, `key_contradicted`, `key_positional`, `key_positional_suspected`, `key_break_suspected`, `key_pack_violation`, `key_missing`, `discovery_inconclusive`, `leakage`, `leakage_suspect`, `leakage_clean`, `leakage_inconclusive`, `nonlinear_leakage`, `nonlinear_leakage_suspect`, `nonlinear_leakage_clean`, `nonlinear_leakage_inconclusive`, `baseline`, `baseline_inconclusive`, `counters`, `counters_inconclusive`. 0.6.0 replaced `key_supported` with `key_not_verified` (nothing independent was checked) and `key_checked_against` (something was) |
| `status` | See [Statuses](#statuses) |
| `headline` | One-line summary |
| `detail` | Explanation, including what additional data an inconclusive check needs |

---

## `validate_key(df, key, time_col, *, invariant_cols=None, monotone_cols=None, policy=DEFAULT_KEY_POLICY, n_shuffles=3, random_state=0, review=None, anchor=None)`

Test whether `key` identifies entities tracked across `time_col`. `key` is a
column name or a sequence of them.

`invariant_cols` names columns that cannot change within one entity;
`monotone_cols` names columns that can never fall. Both are domain knowledge
rather than hints: a key that breaks one is reported as contradicted (`fail`).
Both accept a single column name or a sequence, and both default to none. The
other routes to `fail` are listed in
[how-it-works](how-it-works.md#getting-to-fail).

`review=` takes a file from `paneldx review` or a `Review`; `anchor=` takes a
design from `paneldx anchor` (its filled sheet is read from beside it) or an
`Anchor` (below). An anchor drawn under another key, period column or set of
IDs raises `AnchorMismatch`, as does a design whose SHA-256 does not match
`data_path`.

Returns `KeyReport`. Raises `KeyError` for missing columns, and `ValueError`
when a declared column is part of the key or the time column, or when a
declared monotone column is not numeric.

`packs=` applies domain packs: a name (`"hospital"`, `"lab"`, `"finance"`,
`"geography"`, `"education_hr"`), a list of them, a `paneldx.packs.Pack`, or
`"auto"` for the packs `suggest_packs(df, key, time_col)` is confident about.
`pack_map=` maps columns to roles (`{"born": "birth_date"}` or
`{"born": "hospital.birth_date"}`). None runs by default. A rule broken above
its warning line gives `warn / pack_rule_violated`; only a rule with a natural
rate measured on development data, broken above twice its upper bound, gives
`fail / pack_rule_broken`. Results are on `KeyReport.packs`, what the key read
before on `KeyReport.pack_before`. See [domain packs](domain-packs.md).

### `KeyReport`

| Attribute | Type | Notes |
|-----------|------|-------|
| `key` | `tuple[str, ...]` | |
| `n_entities` | `int` | With at least two observations |
| `coverage` | `float` | Share of input rows covered |
| `duplicate_rate` | `float` | Share of (entity, period) cells appearing more than once |
| `invariant_cols` | `list[str]` | Constant within an entity, but not under the null |
| `monotone_cols` | `list[str]` | Never decreasing, but not under the null |
| `evidence` | `float` | Count of explained columns |
| `evidence_frac` | `float` | **The headline.** Share of usable columns supporting the key |
| `reason` | `str` | Why the status was reached; every value is listed in [interpreting-results](interpreting-results.md#reason-codes) |
| `verification` | `Verification` | What the status rests on: `outcome` (`checked_against`, `not_verified`, `damage_suspected`, `contradicted`, `checks_did_not_run`), `checked_against` (`confirmed_entities`, `previous_run`, `anchor_lookups`, joined with `+`), `refused`; `sentence()` gives it in words |
| `contamination` | `Contamination` | Estimated share of entities linked to the wrong rows: `fraction`, `low`, `high` (95% bootstrap), `entities` (most likely, up to 50), `persistence_margin`, `identifiable`, `stranger_probability` (per scored entity) |
| `reference` | `Reference` | What the estimate was compared with, and the rise above it that drives `partial_discontinuity` / `entity_discontinuity`; `usable` is false when there was none |
| `linkage` | `Linkage` | The no-linkage test behind `no_linkage_information` |
| `split` | `SplitCheck` | The exit/re-entry split check; reported, drives no verdict in 0.6.0 |
| `reviewed` | `Contamination \| None` | The unreviewed estimate, kept when a review re-fitted `contamination`; `review_confirmed` and `review_answered` say how many a person looked at |
| `anchor` | `AnchorResult \| None` | Anchor lookups and their exact tests; see [Anchor lookups](#anchor-lookups) |
| `breaks` | `BreakScan \| None` | The single-ID break scan, when `policy.break_scan` ran it; `break_before` holds what the key read before a suspected break made it a warning. See [Single-ID breaks](how-it-works.md#single-id-breaks-one-code-two-entities) |
| `fingerprint` | `Fingerprint \| None` | Set when the key is a row numbering: the column it reproduces, the weakest period's rank correlation (None for a rank lock), the number of periods, `evidence` (`label_order` or `rank_lock`) and, for a rank lock, `n_entities` |
| `supporting_cols` | `list[str]` | Columns that support the key by any route |
| `row_index_columns` | `list[str]` | Row identifiers set aside before measuring: numeric, all distinct, on one arithmetic progression filling at least half of it (`paneldx.keys.row_index_columns`). Not evidence, because they follow the file's sort order. Empty when none; also in the text, HTML and JSON reports. See [how-it-works](how-it-works.md#what-counts-as-evidence) |
| `evidence_detail` | `list[ColumnEvidence]` | Per-column persistence: observed, null mean and sd, p, adjusted p, whether it supports, or why it was skipped |
| `discontinuous_share` | `float` | Deprecated in favour of `contamination`; removed in 0.7 |
| `declared_violations` | `dict[str, float]` | Declared columns the key contradicts, and by how much |
| `n_transitions` | `int` | Adjacent within-entity observations in different periods |
| `n_usable_cols` | `int` | Denominator for `evidence_frac` |
| `invariance_violation` | `float` | Mean rate, with `null_invariance_violation` alongside |
| `monotonicity_violation` | `float` | Mean rate, with `null_monotonicity_violation` alongside |
| `status` | `str` | See [Statuses](#statuses) |
| `verdict` | `str` | Prose explanation; see [interpreting-results](interpreting-results.md) |

`print(report)` gives a readable summary.

---

## Anchor lookups

Check a key against the system that issued its IDs. The method, its
assumptions and how to choose `source_error` are in
[how-it-works](how-it-works.md#anchor-lookups-checking-ids-against-the-system-that-issued-them);
**measure the source error on IDs you trust before relying on a verdict**
([Measure your source first](how-it-works.md#measure-your-source-first)).

```python
from pathlib import Path
from paneldx import draw_anchor, validate_key
from paneldx.anchor import save_anchor, write_sheet

design = Path("panel.csv.paneldx-anchor.json")
sheet = Path("panel.csv.paneldx-anchor.csv")
anchor = draw_anchor(df, "patient_id", "quarter", budget=30, source_error=0.06)
save_anchor(anchor, design, sheet=sheet)
write_sheet(anchor, sheet)
# ... fill the `answer` column: same / different / blank ...
report = validate_key(df, "patient_id", "quarter", anchor=design)
print(report.anchor.verdict, report.anchor.reason)
```

### `draw_anchor(df, key, time_col, *, scores=None, score_source=None, score_note="", budget=30, seed=None, uniform_share=0.5, aim="detect", source_error=0.05, alpha=0.05, verify_share=0.10, data_sha256="", independent_errors=False)`

Draw which IDs to look up; returns an `Anchor`. Keep it: the answers are scored
against it. The population is every ID with at least two rows.

- `scores`: suspicion per ID in [0, 1], a sequence in population order or a
  mapping from ID to score. Without scores the whole budget is uniform.
- `budget`: the expected number of lookups, capped at the number of IDs.
- `seed`: `None` draws a fresh random seed and records it. Pass one only to
  reproduce a draw.
- `uniform_share`: share of the budget drawn uniformly; the `verified` claim
  rests on that part alone. When the budget is no larger than
  `active_anchor.robust_fail_threshold(N, source_error, alpha)` and errors are
  not declared independent, it is set to 1 and the design note says why.
- `source_error`, `alpha`, `verify_share`: fixed now, before any answer; they
  can only be made stricter when the design is loaded.
- `independent_errors`: declare that the source's errors are random slips,
  independent of which IDs are asked. Selects the more powerful
  Binomial(asked, e) fail test, which breaks when the suspicion scores point at
  the IDs a source disputes. Recorded in the design.

`paneldx.anchor.save_anchor(anchor, path, sheet=None)` writes the design,
`write_sheet(anchor, path)` the lookup sheet, and `anchor.to_ask` lists the IDs.

### `load_anchor(path, *, data_path=None, answers=None, source_error=None, alpha=None, verify_share=None)`

Read a design and its answers. `data_path` checks the design's SHA-256 against
the data file. `answers` is a filled sheet or a mapping from ID to `True` (not
one entity) / `False` (one entity); without it the sheet named in the design is
read from beside it. The three settings default to those recorded at the draw;
a looser value raises `ValueError`.

### `read_answers(path)`

A filled lookup sheet as `{id: bool}`, `True` meaning the rows are not one
entity. `same` / `yes` / `y` and `different` / `no` / `n` are accepted; blank or
`skip` is unanswered. An ID answered both ways raises `ValueError`, and so does
an answer for an ID that was not drawn, when the answers are applied.

### `AnchorResult`

| Attribute | Notes |
|---|---|
| `verdict` | `"fail"`, `"verified"` or `"inconclusive"` |
| `reason` | The verdict in a sentence, with the counts behind it |
| `asked`, `answered`, `no_answers` | Lookups drawn, answered, and answered `different` |
| `uniform_asked`, `uniform_no` | The same for the uniform part, which `verified` rests on |
| `fail_p_value` | Exact; the probability of this many `different` answers on a correct key at the stated source error |
| `verified_upper` | Finite-sample (1 − alpha) upper bound on the mislinked share, divided by 1 − e |
| `theta_hat`, `approx_interval` | Inverse-probability-weighted estimate of the mislinked share and an asymptotic 95% interval; reported, drives nothing |
| `alpha`, `source_error`, `verify_share`, `independent_errors` | The settings the answers were scored under |

The statistics are in `paneldx.active_anchor`: `design`, `estimate`,
`fail_p_value`, `fail_threshold`, `robust_fail_threshold`, `chernoff_upper` and
`plan_budget`. Bounds on a source's measured error are in
`paneldx.sources`: `clopper_pearson_upper(k, n, delta)`, and
`finite_population_upper(k, n, population, delta)` for the IDs not measured.

---

## `detect_breaks(df, key, time_col, *, settings=DEFAULT_SETTINGS, random_state=0)`

Scan every ID for one date at which its history becomes a different entity's.
The method is in
[how-it-works](how-it-works.md#single-id-breaks-one-code-two-entities). Returns
a `BreakScan`:

| Attribute | Notes |
|-----------|-------|
| `measured` | False when the panel is too small to scan; `reason` says why |
| `flagged` | `SuspectedBreak`s at q <= `alpha`, most certain first: `entity` (the key as text, compound keys joined with `\|`), `period` (first period of the new history), `p_value`, `q_value`, `statistic`, `columns` (`ColumnShift`: `column`, `score`, `shift`, `before`, `after`, largest first) |
| `p_values`, `q_values` | Per scanned ID |
| `ids_scanned`, `ids_available`, `candidates`, `columns`, `sample` | What was covered |
| `suspicion()` | 1 - q per scanned ID, the score `paneldx anchor` targets with |

`BreakSettings` holds every setting (`alpha` 0.01, `minimum_side` 3, `window`
6, `minimum_ids` 20, ...). In `validate_key` and `audit` the scan runs when
`KeyValidationPolicy.break_scan` is true, at `break_alpha`.

---

## `discover_keys(df, time_col, *, max_columns=2, top_k=5, candidate_columns=None, invariant_cols=None, monotone_cols=None, policy=DEFAULT_KEY_POLICY, n_shuffles=2, random_state=0, rejections=None)`

Search column combinations for one that behaves like an entity key. Returns up to
`top_k` `KeyReport` objects, best first. A combination is considered only if it
repeats in no period, leaves `policy.minimum_entities` entities seen in two or
more periods, and places at least half the rows in them. A column that is a key
by itself and constant within a candidate's entities is left out of that
candidate's evidence, so a candidate's report can list fewer columns than
`validate_key` on the same key. Returns an empty list when nothing qualifies;
`audit` then reports `discovery_inconclusive` if the panel is too small to
search and `key_missing` otherwise. See docs/how-it-works.md, Discovery.

Cost is roughly O(n²) in columns at `max_columns=2`. Narrow it with
`candidate_columns` on wide tables. Raises `ValueError` if `time_col` has fewer
than two distinct values.

---

## `entity_key(df, key)`

Integer entity codes for the rows of `df` under `key`, as a `Series` aligned to
the frame. Codes are opaque: equal code means equal key values, nothing more.
Values are grouped as-is, never serialised to strings, so `1` and `"1"` stay
distinct and no character in the data can merge or split two entities. Useful
for building your own grouped operations on a supported key.

---

## `detect_counters(df, key, time_col, *, exclude=None, policy=DEFAULT_TRAP_POLICY)`

Find columns behaving as running totals. A counter is numeric, non-negative,
actually moves, and essentially never decreases within an entity. Columns in
`exclude` (typically the modelling target) are not examined.

`audit` calls it only with `counters=True` (`paneldx audit --counters`).

Returns `CounterReport` with `counters: list[str]`,
`autocorrelation: dict[str, float]` (lag-1, within entity),
`n_columns_tested: int`, `row_index_columns: list[str]` (row identifiers set
aside before scoring, as `validate_key` does) and `status`.

---

## `target_leakage(df, target, features=None, *, random_state=0, policy=DEFAULT_TRAP_POLICY)`

Test whether the target is a linear restatement of its own features. With
`features=None`, every numeric column except the target is used; prefer passing
the model's actual predictor set. A non-numeric target returns an
`inconclusive` report rather than raising.

Returns `LeakageReport` with `r2` (held out), `n_features`,
`top_contributors: list[tuple[str, float]]` (standardised coefficients, largest
absolute first), `status` and `verdict`. Raises `KeyError` for a missing target
or feature column and `ValueError` for a non-numeric requested feature.

---

## `nonlinear_leakage(df, target, features=None, *, key=None, random_state=0, policy=DEFAULT_TRAP_POLICY)`

Test whether the target can be rebuilt from its features by a model that is not
a straight line: a product, a ratio, a threshold, a lookup. Needs scikit-learn
(`pip install "paneldx[ml]"`); raises `MissingDependency` without it. Also run
by `audit(..., nonlinear=True)` and `paneldx audit --target COL --nonlinear`,
under the chosen key.

Gradient-boosted trees are trained on half the entities in `key` and scored on
the other half, on the target's rank scale. Without `key`, rows are held out and
the verdict is capped at `warn`. Fewer than `policy.nonlinear_minimum_rows`
(5,000) complete rows, or fewer than twice `policy.nonlinear_minimum_entities`
entities, is `inconclusive`. Larger panels are subsampled by entity to
`policy.nonlinear_sample_rows`.

Returns `NonlinearLeakageReport` with `r2` (held out, rank scale), `linear_r2`
(a straight line on the raw target over the same split, for comparison),
`n_features`, `n_rows`, `n_entities`, `split` (`"entity"` or `"row"`),
`top_contributors` (R² lost when each feature is shuffled), `status` and
`verdict`. `fail` at `policy.nonlinear_deterministic_r2` (0.95), `warn` at
`policy.nonlinear_reconstructible_r2` (0.86). A high score is a reconstruction,
not proof of leakage: see `docs/limitations.md`.

---

## `persistence_baseline(df, key, time_col, target, *, period_step=None, policy=DEFAULT_TRAP_POLICY)`

Score the carry-forward forecast, where next period equals this period, over
exactly-adjacent period pairs only. Two observations of an entity are adjacent
when their periods are exactly one `period_step` apart. The cadence is never
inferred from the data: a panel observed only at periods 1 and 100 has no
adjacent pairs, not a step of 99.

- Numeric period column: `period_step` is a positive number, default `1`.
- Datetime period column: `period_step` must be declared as a pandas frequency
  string (`"QS"`, `"MS"`, `"7D"`), `Timedelta` or `DateOffset`. Until it is,
  the report is `inconclusive`.
- Any other dtype: `inconclusive`; map the periods onto an ordered scale first.

Pairs spanning a gap are counted and excluded. If any entity has more than
one observation of a period, the report is `inconclusive`: there is no single
value to carry forward, and choosing one silently would be an undeclared
aggregation.

Returns `BaselineReport` with `period_step` (the cadence used, as text),
`n_pairs`, `n_gapped_pairs`, `n_duplicate_cells`, `target_autocorrelation`,
`persistence_mae`, `persistence_r2`, `status` and `verdict`. Needs at least 20
adjacent pairs, otherwise the report is `inconclusive` and the metrics are
`nan`. A mismatched `period_step` raises `TypeError`.

---

## `to_html(result, *, title="paneldx audit")`

Render an `AuditResult` as a self-contained HTML string. No external assets, and
all data-derived text is escaped.

---

## `to_json(result)`

Render an `AuditResult` as a JSON string: every finding, and for every key
report its status, reason, `verification`, reference, linkage and split checks
and anchor result. Non-finite numbers are written as `null`.

---

## Command line

```
paneldx audit DATA --time COL [--key COL ...] [--target COL] [--html PATH]
                   [--sheet NAME] [--max-columns N] [--top-k N]
                   [--period-step STEP] [--invariant COL ...] [--monotone COL ...]
                   [--allow-weak-key] [--review PATH]
                   [--anchor DESIGN [--anchor-answers CSV] [--source-error E]]
                   [--pack NAME ... | --auto-pack] [--pack-map COL=ROLE ...]
                   [--json PATH] [--nonlinear] [--counters] [--quiet]
paneldx packs [NAME]
paneldx review DATA --key COL ... --time COL [--sheet NAME] [--n 20] [--out PATH]
paneldx anchor DATA --key COL ... --time COL [--sheet NAME] [--budget 30] [--seed N]
                   [--scores CSV] [--uniform-share 0.5] [--source-error 0.05]
                   [--independent-errors] [--out PATH]
```

`paneldx anchor` draws the lookups: `--seed` defaults to a fresh random seed,
recorded in the design; `--source-error` and `--independent-errors` are fixed
in the design at the draw. On `audit`, `--source-error` may only raise the
recorded value.

Exits `1` when any finding is `FAIL`, `2` when the worst finding is
`INCONCLUSIVE` (the evidence was insufficient to reach any verdict), and `0`
otherwise.
