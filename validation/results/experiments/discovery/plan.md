# Key discovery: development evaluation plan

Written 2026-12-01 and committed before `discover_keys` has been run on any
panel for this evaluation. `plan.json` is the binding version; this file says
the same thing in prose.

## Why

`discover_keys` (`paneldx/keys.py`) runs whenever `audit()` or `paneldx audit`
is called without a key, and the key it ranks first is the one every later
check (counters, leakage, persistence baseline) is built on. Its accuracy has
never been measured: protocol.md section 5 and protocol.json still list
`top_1_key_recovery`, `top_3_key_recovery` and `equivalent_partition_recovery`
as "planned for 0.6.x", and `validation/feature_status.json` records it as
experimental but on by default (a strict xfail in
`tests/unit/test_feature_status.py`). This measures it. It changes nothing in
discovery: not its code, not its defaults.

## What is run

`discover_keys(df, time_column, max_columns=M, top_k=<all>)` with every other
argument at its default (policy `DEFAULT_KEY_POLICY`, `n_shuffles=2`,
`random_state=0`, no declared columns, no candidate list), for M = 1 and M = 2.
The full ranking is kept; top-1 and top-3 are read from it. This is the same
answer `discover_keys(..., top_k=3)` gives, because the function ranks every
candidate and only then truncates (`keys.py`, `_rank` then `reports[:top_k]`).
M = 2 and k = 3 are what `audit()` and `paneldx audit` use by default.

## Data

**Development panels.** Every panel with role `development` in
`validation/manifests/datasets.json`, and nothing else: grunfeld, emplUK,
produc, gasoline, beijing_air_quality, online_retail_ii, electricity_load.
No calibration, held_out, held_out_2, held_out_3, external or case_study panel
is opened.

Each is read exactly as the benchmark harness reads it,
`validation/harness/cases.py::load_panel`: the manifest's `file`, its SHA-256
checked against the manifest, held_out_3 bytes refused, read with
`pandas.read_csv(low_memory=False)`, and the manifest's `drop_columns` dropped
(`rownames` on the four Rdatasets panels, a per-row index; nothing on the
other three). Nothing else is done to it: no rows dropped, no types changed.
For the three UCI panels the manifest's `file` is the prepared panel the
harness runs on; the raw archive is not a panel. The documented key is the
manifest's `entity_key`, the time column its `time_column`.

**Synthetic panels** from `tests/factories.py::make_panel`, seeds 0-4 each:

| Generator | Built as | Documented key |
|---|---|---|
| `syn_single` | `make_panel(n_entities=250, n_periods=4, seed)` | `uid` |
| `syn_single_long` | `make_panel(n_entities=60, n_periods=10, seed)` | `uid` |
| `syn_compound_mod` | `make_panel(150, 4, seed)`; `site = uid % 3`, `local_id = uid // 3`; `uid` dropped | `site` + `local_id` |
| `syn_compound_region` | `make_panel(250, 4, seed)`; `local_no` = dense rank of `uid` within `region`; `uid` dropped | `region` + `local_no` |

**Key-absent variants.** Every panel above again with all of its documented
key columns dropped (the time column stays). For the two compound generators,
also a partial variant with only the finer key column dropped (`local_id`,
`local_no`), leaving the coarse part, which cannot be a key on its own.

## Definitions

Two keys are compared as sets of column names. A candidate *induces the same
partition* as the documented key when, on the rows where both are complete,
each candidate value maps to exactly one documented entity and each documented
entity to exactly one candidate value. A candidate is *supported* when its
status is `pass` (what `audit` requires before it builds counters, leakage and
the baseline on a key; `allow_weak_key` is off by default).

Key present:

- **top-1 recovery**: the documented key is ranked first.
- **top-3 recovery**: the documented key is among the first three.
- **equivalent-partition recovery** (protocol.json's third metric): the first
  candidate induces the same partition as the documented key.
- **top-1 supported**: the documented key is ranked first and is `pass`.
- **wrong pass at rank 1**: the first candidate is `pass` and does not induce
  the documented key's partition. This is the harmful case: `audit` would
  build every later check on it without being told the key.
- **eligible**: the documented key meets discovery's own structural screen
  (`_qualifying_entities`: at least `minimum_entities` = 20 entities seen in 2
  or more periods, duplicate entity-period cells at most 1%). From the
  manifest shapes, emplUK (140 entities), produc (48), online_retail_ii (5878)
  and electricity_load (370) are expected to be eligible; grunfeld (10),
  gasoline (18) and beijing_air_quality (12) are not, so discovery cannot rank
  their documented key at all. The harness computes eligibility; it does not
  take it from this list.

Key absent:

- **refuses correctly**: no candidate is `pass`.
- **alias**: one or more candidates are `pass` and every one of them induces
  the documented key's partition (a correct key under other column names).
- **false discovery**: a candidate is `pass` and does not induce the
  documented key's partition. Recorded with its columns, status, reason,
  entity count and evidence.

Every run also records the number of candidates ranked, the rejected
combinations, the first three candidates (columns, status, reason, entities,
coverage, evidence share), the documented key's rank and status, and the
wall-clock runtime of the `discover_keys` call.

## Aggregation

Each development panel is its own family, so each gives one binary outcome per
metric, reported as a count over 7 (or over the eligible panels) with a
Wilson 95% interval (protocol.md section 5, rule 5). The synthetic seeds are
reruns of one generator: each generator is reported as a share over its five
seeds and never pooled with the real panels. Runtime is reported per panel
(seconds) and as a median and maximum.

## Decision rule, fixed now

Discovery stays on by default only if all four hold at the default
`max_columns=2`, `top_k=3`:

- **D1** Top-1 recovery on every eligible development panel (4 of 4 if the
  expected four are eligible).
- **D2** No false discovery in any key-absent run: the 7 development panels,
  the 20 synthetic panels and the 10 partial variants, at `max_columns` 1 and 2.
- **D3** No wrong pass at rank 1 in any key-present run: the 7 development
  panels (eligible or not) and the 20 synthetic panels, at `max_columns` 1
  and 2.
- **D4** Top-1 recovery on all 20 synthetic key-present panels at
  `max_columns=2`, and on all 10 single-key synthetic panels at
  `max_columns=1`. (Compound keys cannot be found at `max_columns=1`; that is
  reported, not scored.)

Outcomes:

- **All of D1-D4 hold**: keep discovery on by default. The discovery
  capabilities move to `development` in `validation/feature_status.json` with
  this evidence, and their strict xfails come out of
  `tests/unit/test_feature_status.py`.
- **D2 or D3 fails** (discovery reports a wrong key as supported): recommend
  making discovery opt-in, since a wrong `pass` silently decides every later
  check. Recorded in summary.md; behaviour is not changed here.
- **D2 and D3 hold, D1 or D4 fails** (misses, but no wrong key supported):
  recommend keeping discovery on with a warning that the key was searched for
  rather than given, and what the search cannot see. Recorded in summary.md;
  behaviour is not changed here.

If the rule is not met the strict xfails stay: the register test ties a
finding to an `experimental` capability, so the discovery capabilities keep
that status and their finding, with this evidence added and the finding
reworded to cite the measurement.

Runtime is reported and decides nothing; a development panel taking more than
60 s at the defaults is named in summary.md.

## What this is not

Development panels only. Agreement on them is expected (manifest `roles`) and
is not evidence of accuracy on new data. Seven panels and four synthetic
generators bound nothing tightly; the intervals will say so. The run is made
once, after this plan is committed; any later re-run is reported beside it,
not in place of it.
