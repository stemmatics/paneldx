# Key discovery v2: fixes, re-test and a confirmation set

Written 2026-12-01 and committed before the fixed discovery code has been run
on any panel. `plan_v2.json` is the binding version; this file says the same
thing in prose. Plan v1 (`plan.md`, `plan.json`) and its results stand as
published.

## What has been seen, and why a confirmation set is needed

v1 ran discovery on the seven development panels and failed its own criterion
(`summary.md`). Two things went wrong:

1. On electricity_load at the default `max_columns=2`, `peak_kw + min_kw` was
   ranked first with `pass` above the documented key `client` (`warn`). It
   covered 880 of 14,696 rows (6.0%), and it passed because `client`, still in
   the frame, was constant within its 356 "entities" and was counted as an
   invariant supporting column. `_rank` orders by status before coverage, so
   any `pass` outranks any `warn`.
2. On grunfeld and gasoline (10 and 18 entities, fewer than the 20 the search
   needs) discovery returned nothing and `audit` reported
   `key_missing / fail`: "Nothing in this table behaves like an entity tracked
   over time".

The fixes below respond to exactly those failures, designed after seeing them.
So the development panels can no longer test the fixes without bias: they are
re-run and reported, but they are the panels the fixes were written against.
The test that decides is a **confirmation set** the discovery work has not
used: the six `calibration` panels of `validation/manifests/datasets.json`
(cigar, crime, laborsupply, parity, snmesp, sumhes). They are opened now for
this purpose only, after the fixes are committed, and run once. No held_out,
held_out_2, held_out_3, external, case_study or other locked panel is opened.

Between v1 and v2 the code also gained the rank lock (`paneldx/rank_lock.py`,
wired into `validate_key` at 72712cd), which can fail a candidate as a row
numbering. The v2 development numbers therefore reflect the rank lock and
the fixes together; they are not a clean before/after of the fixes alone.

## The fixes (`paneldx/keys.py`, `paneldx/audit.py`)

**A1. A key must place most of the panel.** A combination becomes a candidate
only if the rows it places in entities seen in at least
`minimum_periods_per_entity` periods are at least half the frame's rows
(`MINIMUM_KEY_COVERAGE = 0.5`; rows with a missing key or period value are not
placed). First principles: an entity key is the identifier of every row of a
panel. Rows it leaves in one-period fragments, or cannot place at all, are rows
it says nothing about; a combination that places less than half the rows
describes a minority of the data and cannot be the panel's key. "At least
half" is the plain reading of "most"; it is not fitted. In particular it is not
read off electricity_load: any value between 0.06 and the coverage of the
documented keys would have removed v1's wrong candidate, and 0.5 was chosen
from the requirement, not from that interval. The cost is stated: on a panel
where most rows belong to entities seen once, discovery finds no key and the
user must name it. That is the safe direction. Recorded in
`validation/thresholds.json` with basis `derivation`. It is a structural
screen applied before the measurement, so `_rank` is left as it is: every
candidate that reaches it now covers at least half the rows.

**A2. A candidate may not lean on a coarser key.** When discovery measures a
candidate K, a column c (not in K, not declared by the caller) is withheld from
K's evidence if c is itself a candidate key under the same screen (A1
included, as a one-column combination) and c is constant within K's entities
by the policy's invariance tolerance (`invariant_violation_rate`), i.e.
exactly when c would otherwise be counted as K's invariant support. Reason:
c has at most one row per entity and period, so a K whose entities sit inside
c's can only cut c's histories into pieces, and c being constant within those
pieces is implied by the cut, not evidence that K follows one entity over
time. c is the better key there, and K must stand on the other columns. This
applies inside `discover_keys` only; `validate_key` on a key the user names is
unchanged.

**B. Say when the search could not run.** When discovery returns no
candidate, `audit` checks whether some combination of up to `max_columns`
columns passes the duplicate and coverage screens but identifies fewer than
`minimum_entities` entities. If one does, the panel is too small to search,
not keyless: `audit` sets `discovery_blocked` and reports the existing
`discovery_inconclusive` finding (`inconclusive`), naming the closest
combination and its entity count and asking for the key. `key_missing / fail`
remains only when no combination behaves like a key at all.

Discovery stays on by default; its defaults (`max_columns=2`, `top_k=3` in
`audit`) are unchanged.

## What is run

The v1 harness (`validation/harness/discovery_eval.py`), extended to take the
roles to open and an output directory, with every v1 definition, call and
synthetic panel unchanged: `discover_keys(df, time, max_columns=M,
top_k=<all>)` at M = 1 and 2, every other argument at its default; each panel
with its documented key, without it, and (synthetic compound keys) without
its finer part. Panels are read by `validation/harness/cases.py::load_panel`
(SHA-256 checked, `drop_columns` dropped: `rownames` on all six calibration
panels). Outputs go to `validation/results/experiments/discovery/v2/`.

Added, reported and not part of the criterion: for every key-present run
where discovery returns nothing, which finding `audit` would give
(`discovery_inconclusive` or `key_missing`), from the same helper `audit`
uses.

## Criterion

D1-D4 exactly as in v1, applied **separately** to the development panels
(post-fix, reported) and to the calibration panels (confirmation, decides):

- **D1** top-1 recovery on every eligible panel of the set at
  `max_columns=2` (eligible: the documented key passes the discovery screen,
  now including A1; from the manifest shapes cigar, crime, laborsupply, snmesp
  and sumhes are expected eligible and parity, 17 countries, not).
- **D2** no false discovery in any key-absent run of the set or of the
  synthetic panels, at `max_columns` 1 and 2.
- **D3** no wrong pass at rank 1 in any key-present run of the set or of the
  synthetic panels, at `max_columns` 1 and 2.
- **D4** top-1 recovery on all 20 synthetic key-present panels at
  `max_columns=2` and on the 10 single-key ones at `max_columns=1`. The
  synthetic panels are the same in both evaluations.

**Decision.** If the calibration set meets D1-D4, discovery stays on by
default, its capabilities move to `development` in
`validation/feature_status.json` with the v2 evidence, and their strict xfails
are removed. If calibration fails any of D1-D4, discovery stays
`experimental` with its strict xfails, the recommendation is again to make it
opt-in, and summary.md says which check failed and where. The development
result is published either way and does not decide: passing there was
expected after fixes written against it, and failing there while calibration
passes would be reported as such.

Runtime is reported and decides nothing.

## What this is not

Six calibration panels, one family each, bound little; a pass is evidence
against the v1 failure modes on panels the fixes were not written against,
not a guarantee. Calibration panels were used to fit thresholds of the key
check in 0.6.0, so they are not unseen by the project, only by the discovery
work. Run once after this plan and the fixes are committed; any re-run is
reported beside it.
