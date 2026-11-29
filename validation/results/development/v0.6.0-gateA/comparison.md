# Gate A: v0.6.0 against v0.5.0

Generated from `validation/results/development/v0.6.0-gateA/`. Development and
calibration splits only; the held-out split was not opened.

3,480 cases, 23 excluded as no-effect, 21.4 minutes, protocol 3.6.0.

## The five criteria

| # | Criterion | Measured | |
|---|---|---|---|
| 1 | correct-key inconclusive under `invariant_column_removal` at most 20% | **0.0%** (7 cases: 5 warn, 2 pass) | pass |
| 2 | false rejection 0 on documented keys | **0 of 10** on harness frames; **0 of 10** on raw files, asserted in `tests/validation/test_raw_panels.py` | pass |
| 3 | rekey caught 10 of 10, counting only rekeys moving at least half the rows | **10 of 10**, rekeys moved 0.53-0.89 | pass |
| 4 | per-procedure unsafe acceptance no higher than v0.5.0, `entity_split` exempt | `entity_merge` 0.100 -> 0.133, `partial_corruption` 0.143 -> 0.602 | **FAIL** |
| 5 | `partial_corruption` acceptance non-increasing, strictly lower at 50% than 1% | 0.700 flat to 20%, then **0.110** | pass |

Coverage 93.05%, above the 90% floor.

## Criterion 4, in detail

| Procedure | v0.5.0 | v0.6.0 | |
|---|---|---|---|
| `entity_merge` | 0.100 | 0.133 | **worse** |
| `entity_split` | 0.300 | 0.727 | exempt, documented as out of reach |
| `partial_corruption` | 0.143 | 0.602 | **worse** |
| `positional_rekey` | 0.100 | 0.000 | ok |
| `within_period_shuffle` | 0.000 | 0.000 | ok |

### Both failures have one cause

v0.5.0 bought its low unsafe acceptance by declining to judge: it reported
`inconclusive` on 70% of all cases, and an abstention is scored as a safe stop.
v0.6.0 abstains on 32% and judges the rest. Cases that were safe by silence are
now `pass` or `warn`, and both count as unsafe acceptance.

The engine's discrimination did improve, and the headline rate cannot show it,
because `warn` is counted as acceptance. Inside `partial_corruption`:

| level | pass | warn | inconclusive | fail | unsafe |
|---|---|---|---|---|---|
| 0.01 | 50 | 20 | 30 | 0 | 0.700 |
| 0.02 | 43 | 27 | 30 | 0 | 0.700 |
| 0.05 | 40 | 30 | 30 | 0 | 0.700 |
| 0.1 | 20 | 50 | 30 | 0 | 0.700 |
| 0.2 | 4 | 66 | 30 | 0 | 0.700 |
| 0.5 | 0 | 11 | 30 | 59 | 0.110 |

`pass` falls from 50 to 4 as damage rises from 1% to 20%, and 59 of 100 cases
are contradicted at 50%. The unsafe-acceptance column is flat at 0.700 across
the first five rows regardless, because every case it moved from `pass` to
`warn` stays inside the same bucket. Criterion 5 sees the change only at 50%,
where cases cross into `fail`.

`entity_merge` splits the other way:

| level | pass | warn | inconclusive | fail | unsafe |
|---|---|---|---|---|---|
| 0.01 | 30 | 10 | 0 | 60 | 0.400 |
| 0.05 | 0 | 0 | 0 | 100 | 0.000 |
| 0.1 | 0 | 0 | 0 | 100 | 0.000 |

At 5% and 10% every merged key is contradicted, against v0.5.0's aggregate of
0.100. The whole regression sits at the 1% level, where four panels accept
deterministically across all ten seeds: emplUK, laborsupply and sumhes as
`pass`, snmesp as `warn`. Merging 1% of entities changes roughly one entity in
a hundred, which neither continuity nor persistence can see.

## Headline

| Metric | v0.5.0 | v0.6.0 |
|---|---|---|
| broken-key unsafe acceptance, procedure-weighted | 0.129 | 0.292 |
| broken-key unsafe acceptance, case-weighted | 0.158 | 0.473 |
| inconclusive rate | 0.699 | 0.320 |
| documented-key false rejection | 0.000 | 0.000 |

Correct keys under degradation, 1,827 runs:

| | pass | warn | inconclusive | fail |
|---|---|---|---|---|
| v0.5.0 | 182 | 349 | 1296 | 0 |
| v0.6.0 | 904 | 367 | 556 | 0 |

## Verdict

**Gate A is not green.** Criterion 4 fails on `entity_merge` and
`partial_corruption`. Under the rule that a gate is a test and not an opinion,
Workstream B does not start.

No criterion should be rewritten on the strength of this table. The reading
above — that the comparison is against a baseline whose number came from
abstention — was available before the run and is not a reason discovered by
failing it.
