# Rank lock: a label-free positional-key fingerprint (development plan)

Written 2026-12-01, committed before the statistic exists in code and before
any panel has been run through it. `plan.json` is the binding version; this
file says the same thing in prose.

## Why

`paneldx/fingerprints.py` recognises a key manufactured by sorting each period
on a column and numbering the rows by asking whether the key's *label order*
reproduces that column's within-period order. The metamorphic suite
(`tests/metamorphic/test_invariance.py`, the strict xfail on relabelling a
positional key) showed that the check reads the labels: map the row numbers
through a random bijection and the same rows, roughly half of them linked to a
different entity, come back `pass / supported`, corroborated by the very
column the rows were sorted on.

The question here is whether a statistic that never reads label values can
recover the detection without rejecting correct keys.

## The statistic

For one numeric column `c`, inside each period, over the rows where `c` is not
missing:

- `rank_desc` = 1 + the number of rows in the period with a strictly greater
  value of `c`;
- `rank_asc` = 1 + the number of rows in the period with a strictly smaller
  value of `c`.

A row whose value of `c` is tied with another row of the same period is
*uninformative* and is dropped **after** the ranks are taken. An ID is
*eligible* when it keeps at least `MINIMUM_PERIODS` = 3 untied rows (the
existing fingerprint constant). An eligible ID is *locked* in a direction when
its rank in that direction takes a single value over all its untied rows.

`share_desc(c)` and `share_asc(c)` are the shares of eligible IDs that are
locked; the column's statistic is the larger of the two, with its direction
and the number of eligible IDs.

**Why it is exactly 1.0 under a manufactured key, balanced or not.** If a
period is sorted descending on `c` and row *i* (0-based) gets label *i*, then
for an untied row every row above it has a strictly greater value and every
row below a strictly smaller one, so `rank_desc` = *i* + 1 in every period the
label appears, whatever the period's row count. Rows missing `c` are sorted
last by pandas and never sit above an observed row. An ascending sort gives the
same with `rank_asc`. Ties are where the exact identity breaks (the order
among tied rows is arbitrary, and pandas' default sort is not stable), which is
why tied rows are dropped rather than given averaged ranks. Any subset of IDs
(the entity sample `validate_key` takes on large panels) keeps the identity,
because inside a manufactured period the present labels below *i* are exactly
the rows above it. Where it is *not* exactly 1.0: a key numbered with missing
values sorted first (`na_position="first"`) on a column with varying
missingness per period; a key numbered and then filtered (rows dropped after
numbering); a key numbered on a sort over several columns; and a column other
than the sort column. These are recorded as limitations, not tested.

**Why a correct key should not reach 1.0.** Under a genuine key the rank of a
drifting measurement changes whenever two entities cross, and on an unbalanced
panel whenever an entity above enters or leaves. All eligible IDs locked needs
no crossing and no churn above anyone, for the whole record. The real risk is
few entities with well-separated levels or a short record (Grunfeld's ten
firms; a stock variable over three periods), and columns of the form
`a_i + b_t` or `a_i * b_t`, which keep every rank and are not caught by
`identifier_like`. That risk is measured, not assumed away.

**Columns considered**: those `validate_key` would use (`keys._usable_columns`),
numeric and not boolean, excluding every column `identifier_like` marks as a
fixed function of the key, exactly as the existing fingerprint does.

## Decision rule (fixed now)

A key is called a row numbering by the rank lock when, for some considered
column, in either direction:

- `share` == `RANK_LOCK_SHARE` = **1.0** (every eligible ID locked), and
- eligible IDs >= `RANK_LOCK_MINIMUM_ENTITIES` = **20**.

Single-column keys only, as for the existing fingerprint (a compound key is not
a row numbering).

The share threshold is 1.0 by derivation: a manufactured key gives exactly 1.0
(above), so nothing lower is needed to catch it and anything lower only adds
false positives. Candidates 0.99, 0.95 and 0.90 are reported descriptively and
are not selectable by this run. The floor of 20 is the package's existing
`KeyValidationPolicy.minimum_entities`: with fewer eligible IDs, "no two ever
crossed" is too easily true of a correct key. Floors of 5 and 10 are reported
descriptively. Consequence fixed in advance: the rank lock cannot catch a
relabelled rekey on `grunfeld` (10 entities), `gasoline` (18) or
`beijing_air_quality` (12).

## Data

Development role only (`validation/manifests/datasets.json`): `grunfeld`,
`emplUK`, `produc`, `gasoline`, `beijing_air_quality`, `online_retail_ii`,
`electricity_load`. No calibration, held-out, held_out_2, held_out_3, external
or prevalence panel is opened. Files from
`tests/validation/data`, sha256
checked against the manifest.

Two frames per panel:

- **raw**: the file exactly as downloaded (`pd.read_csv`, nothing dropped, so
  `rownames` stays). See `tests/regression/test_raw_file_false_positive.py`:
  the harness view once hid eight false positives out of ten.
- **harness**: `validation.harness.cases.load_panel` (manifest `drop_columns`
  dropped).

## Cases

1. **Correct keys** (false-positive set): each panel's documented key on both
   frames. 14 cases.
2. **Positional rekeys** (detection set): `corruptions.positional_rekey` at
   level 1.0 on each harness frame, rng from
   `corruptions.rng_for("rank_lock", "positional_rekey", 1.0, 0)` (the
   procedure is deterministic; the rng is passed for form). A rekey counts only
   if its `achieved_level` clears its `minimum_effect` (0.5), as in the
   benchmark. Each rekey is run unrelabelled and under random bijections of its
   labels: seeds 0-4 x kinds `int` and `str`, the same `relabel` as the
   metamorphic test (`numpy.random.default_rng(seed)`; integers drawn from
   0..9,999,999 without replacement, or `ID-%07x` strings from 0..2^28).
   Both the existing label-order fingerprint (`rekey_fingerprint`) and the rank
   lock are recorded on every variant.
3. **Secondary, not gated**:
   - rekeys sorted on *every* considered column of each harness frame, both
     descending and ascending, each relabelled with seed 0 (`str`): does the
     catch depend on which column the corruption happens to choose?
   - short-record stress on the correct keys: every panel, both frames,
     contiguous windows of 3, 4 and 6 periods (at most 40 evenly spaced window
     starts per length), the rule applied to each window. Short records are
     where a correct key is likeliest to lock.

The statistic is computed on the whole frame in the harness (no sampling).

## Gate (fixed now)

- **Gate A, false positives**: the rule fires on **zero** of the 14 correct-key
  cases (7 panels x raw and harness).
- **Gate B, detection**: let K be the development panels on which the
  label-order fingerprint catches the *unrelabelled* rekey. The rank lock must
  catch the relabelled rekey, on all 10 relabellings, on at least **N = 4** of
  the panels in K. N = 4 is every development panel with at least 20 entities
  (`emplUK`, `produc`, `online_retail_ii`, `electricity_load`); the three below
  the floor cannot be caught by construction. If K holds fewer than 4 panels
  with at least 20 entities, Gate B is not met.

Both gates must hold. One run, reported as found. A defect in the harness
found afterwards is fixed and the rerun reported beside the first result, not
in place of it.

## What follows from the result (fixed now)

- **Gates met and zero short-record false positives**: wired into
  `validate_key` **by default**, after the label-order fingerprint and only
  when it found nothing, as a `fail` with the existing reason
  `positional_key_detected` (the defect and the verdict are the same; only the
  evidence differs, which the fingerprint object records). The strict xfail on
  relabelling a positional key is removed and the test must pass.
- **Gates met but short-record false positives**: wired in **opt-in** (a
  policy field, default off); the xfail stays, with its reason updated; the
  short-record false positives are documented.
- **Gates not met**: not wired in. The result is recorded in `summary.md` and
  in `docs/limitations.md` as a known limitation, and the xfail stays.

## Outputs

`validation/results/experiments/rank_lock/`: `results.csv` (one row per case
and column), `summary.md`, `run.json` (python, numpy, pandas versions; sha256
of `paneldx/fingerprints.py`, `validation/harness/corruptions.py` and
`validation/harness/rank_lock_eval.py`; the git commit; the data sha256s).
