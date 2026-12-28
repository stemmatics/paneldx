# Row identifiers are not evidence: plan

Written 2026-12-01, committed before the rule exists in code and before it has
been run on any panel. `plan.json` is the binding version; this file says the
same thing in prose.

## Why

On the raw Rdatasets file `Snmesp.csv`, `validate_key(raw, "firm", "year")`
returns `pass / supported`. With the `rownames` column removed it returns
`warn / persistence_only`. `rownames` is R's row index, 1..n in file order, and
it is one of the seven columns counted as supporting the key.

A row index is not evidence about entity identity. A file is usually sorted by
its key and then by time, so inside each entity the row number rises by one per
period and sits next to the entity's previous row: it is monotone, it persists,
and it agrees with whatever key the file was sorted by, right or wrong. Under a
wrong key that the file was sorted by, it supports the wrong key just as well.
The benchmark never saw this because its harness drops `rownames` through the
manifest's `drop_columns`; a user runs the raw file.

`fingerprints.identifier_like` is **not** reused for this. It marks a column
that is constant or rises by a constant step inside every entity, which also
matches `age`: a person's age rising by one each year is a measurement of the
person, independent of file order, and is genuine evidence. The exclusion here
targets row identifiers specifically, by a property of the whole column that
does not depend on the row order or on the key under test.

## The rule (fixed now)

`paneldx.keys.row_index_columns(frame, skip)`. A column is a **row identifier**
when all of the following hold, over the whole frame as given:

1. It is numeric and not boolean, and it is not the key, the period column, or
   a column the caller declared invariant or monotone (declared knowledge is
   never overridden, as elsewhere in `validate_key`).
2. Its non-missing values number at least 3 and at least `ROW_INDEX_FILL`
   (0.5) of the frame's rows.
3. Its non-missing values are **all distinct** across the frame.
4. Sorted, they lie on **one arithmetic progression**: with `d` the smallest
   gap between consecutive sorted values, every `(value - minimum) / d` is an
   integer to within `ROW_INDEX_LATTICE_TOLERANCE` (1e-6).
5. They **fill** at least `ROW_INDEX_FILL` (0.5) of that progression:
   `n / ((maximum - minimum) / d + 1) >= 0.5`.

For an ordinary row index (1..n, no missing values) every condition holds with
fill 1.0. Nothing reads the row order, so a row index survives any shuffle of
the rows, and nothing reads the key, so the same columns are set aside for every
candidate key of one frame.

A row identifier is removed from every step of `validate_key` that reads
columns: the evidence columns (invariance, monotonicity, persistence, the
contamination fit, the within-file reference, linkage and the exit/re-entry
check), the fingerprint's candidate columns, and the break scan when it is on.
It is removed by dropping it from the frame before those steps run, so a raw
file is measured exactly as the same file without the column. `discover_keys`
validates each candidate through `validate_key` and inherits the exclusion;
its key search already ignores any column with one value per row
(`_candidate_pool`). The columns set aside are reported in a new field,
`KeyReport.row_index_columns` (in the text report, the HTML key card and the
JSON as `row_index_columns`), so a user sees what was excluded.

### Edge cases, decided

- **Integral floats** (`1.0, 2.0, ...`) and nullable integers are handled the
  same as integers: the test reads values, not dtypes.
- **A step other than 1** (`10, 20, 30`, or only the even rows kept) is still a
  progression; `d` is the smallest gap, and fill is counted on that step.
- **Any unit, not only integers.** The owner's statement of the rule is
  integers; the test above is that statement made unit-free: a progression
  `a + k d` is consecutive integers after a change of origin and unit. This is
  needed, not cosmetic: metamorphic relation 5
  (`tests/metamorphic/test_invariance.py`) rescales every numeric column,
  including the identifier panel's `rownames`, by an arbitrary positive
  constant (and `test_rescaling_a_row_index_does_not_change_the_verdict`
  multiplies it by 1e7/7). An integer-only rule would set `rownames` aside on
  the original and count it on the rescaled copy, and the verdict would depend
  on the unit. The tolerance 1e-6 (in units of the step) is a numerical guard:
  float rounding of a rescaled index is around 1e-11 of a step; a column that is
  not on a progression misses by a sizeable fraction of a step.
- **Missing values** are ignored, provided at least half the rows carry a
  value. A row number is assigned to every row; a column absent from most rows
  is something recorded, not assigned, and is left alone.
- **Gaps from deleted rows.** Tolerated down to a fill of one half. Owner's
  framing was "a few gaps"; the tolerance is wider than that, for two reasons.
  (i) The defect does not shrink when rows are deleted: a user who filters a
  raw file to some years or drops rows with missing values keeps a row index
  that still rises inside every entity and still tracks the sort key, and such
  filters remove far more than a few rows. (ii) The cost of a false exclusion
  is bounded by how unlikely it is. Within a panel, every column that belongs
  to an entity or to a period repeats, so only row-level columns can be all
  distinct; a row-level *measurement* that is all distinct, on one
  progression, and fills half of it is not a plausible accident. If `n` values
  are drawn independently on a progression of `S` points, the chance that all
  are distinct is at most `exp(-n(n-1)/(2S))`, which at fill `n/S = 0.5` is
  `exp(-(n-1)/4)`: 6e-5 at 40 rows (the smallest panel `validate_key` measures,
  20 entities x 2 periods) and below 1e-10 at 100. A continuous measurement
  fails condition 4 or 5 outright (its smallest gap is tiny, so its fill is
  near zero). The costs are also asymmetric: wrongly dropping one column can
  only remove support, which moves a verdict toward `warn` or `inconclusive`;
  wrongly keeping a row index adds support that is not there, which is how
  `Snmesp` reached `pass`. The 0.5 itself is a choice, not a fitted or derived
  value, and is registered as `unjustified` in `validation/thresholds.json`
  with this argument: every row index on the local panels is complete (fill
  1.0), so these panels cannot tell 0.5 from 0.9.
- **A sequential record ID assigned over time across all entities** (a
  transaction or visit number) is excluded too, on purpose. It is a function of
  file position, not of the entity. Assigned in arrival order, it rises with
  time for every entity alike, so a shuffled key within each period gets the
  same rise and it carries no information about which rows belong together.
  Assigned within each period in key order (a file sorted by period then key),
  it reproduces the key's own order and supports whatever key was used, right or
  wrong, exactly like `rownames`. In neither case does excluding it remove
  evidence about identity.
- **Not caught** (recorded as limitations): a row identifier stored as text
  that does not parse as a number (`"r0001"`), one built from the key
  (`firm * 100 + year`, which is not a progression), and a row index present on
  fewer than half the rows or filling less than half of its range.

## Ground truth, fixed before running the rule

From the column names, the Rdatasets documentation pages (Format sections) and
the preparation scripts' docstrings, not from running anything:

- The ten Rdatasets files (`grunfeld`, `emplUK`, `produc`, `gasoline`,
  `cigar`, `crime`, `laborsupply`, `parity`, `snmesp`, `sumhes`) carry exactly
  one row identifier, `rownames`, the row number R writes out; no documented
  column of any of them is a row or record number.
- The prepared panels (`beijing_air_quality`, `online_retail_ii`,
  `electricity_load`, and the external `mimic_iv_demo_omr`) carry none: their
  columns are the key, the period, and per-period aggregates or measurements
  (`hours_observed`, `invoices`, `kwh`, `weight_lbs`, ...).
- No harness frame carries one: the harness removes `rownames` and nothing
  else.

So the rule must set aside `["rownames"]` on each of the ten raw Rdatasets
files and nothing on the other 18 frames.

## Data

Development, calibration and external roles of `validation/manifests/datasets.json`
that are fetched locally: 7 development, 6 calibration, 1 external
(`mimic_iv_demo_omr`). Each is read as the **raw file** (`pd.read_csv`, which is
what `paneldx audit FILE` reads) and as the **harness frame**
(`validation.harness.cases.load_panel`: sha256 checked, held_out_3 bytes
refused, manifest `drop_columns` removed). Never opened: held_out, held_out_2,
held_out_3, locked, case_study, prevalence, kaggle.

Key verdicts come from `validate_key(frame, documented key, documented period)`
with every default (n_shuffles 3, random_state 0). "Before" is the code at
`60a5310` (release/0.7.0, the branch point), run in a subprocess from a clean
export of that commit's `paneldx/`; "after" is the fix.

## Acceptance criteria

All four must hold for the fix to ship as written. None is tuned after the run;
a failure is reported and the rule is not adjusted to meet it.

- **A1 — raw files read like the harness.** For every panel and both frames, the
  verdict after the fix equals the verdict after the fix with the expected
  row-identifier columns dropped, and equals the verdict *before* the fix on the
  frame with them dropped. Verdict = `(status, reason)`; `supporting_cols`,
  `n_usable_cols` and `evidence_frac` are compared too and must match.
- **A2 — nothing else moves.** On every frame without a row identifier (the 14
  harness frames and the 4 prepared panels' raw files), the verdict and the
  three evidence fields after the fix equal those before it.
- **B — the rule finds exactly the row identifiers.** The columns
  `row_index_columns` sets aside, and `KeyReport.row_index_columns`, equal the
  ground truth above on all 28 frames: `["rownames"]` on the ten Rdatasets raw
  files, `[]` everywhere else.
- **C — tests.** The metamorphic suite passes with no new xfail. New unit tests
  pass: an `age`-like column (rising by one per period inside each entity,
  repeated across entities) is not set aside and still counts as evidence; a row
  index in shuffled row order is still set aside; a row index with gaps, with
  missing values on fewer than half the rows, rescaled, or with a step of 10 is
  set aside; a column with a repeat, a continuous measurement, and a row index
  filling under half its range are not; `discover_keys` reports carry the field;
  and a regression test on the raw `Snmesp.csv` (skipped when not fetched)
  reads `warn / persistence_only` with `rownames` set aside.

Recorded descriptively, with no gate: the before/after verdict of every frame;
which raw verdicts changed (expected: exactly those whose raw verdict differed
from the harness verdict before the fix, `snmesp` among them); and, for every
numeric non-key column of every frame, whether it is all distinct, whether it
lies on a progression, and its fill, so the margin between the row identifiers
and the nearest other column is visible.

## Outputs

`validation/harness/row_index_eval.py` writes
`validation/results/experiments/row_index/{results.csv, summary.md, run.json}`.
