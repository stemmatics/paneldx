# Rank lock: development result

One run, under `plan.json` (committed at 648d39b before the statistic
existed), with the code committed at d598650 before the run. `run.json` holds
the versions, the sha256 of every file involved and the data checksums;
`results.csv` holds one row per case and column.

**Both gates are met, and no short-record window fired.** Per the plan, the
rank lock is wired into `validate_key` by default, after the label-order
fingerprint, with the reason `positional_key_detected`.

## The statistic

For one numeric column, inside each period: an ID's rank is one plus the
number of rows with a strictly greater value (descending) or strictly smaller
value (ascending). Rows tied with another row of the same period are dropped
after ranking. An ID with at least three untied rows is judged; it is locked
when its rank never changes. The column's share is the larger of the two
directions' locked shares. The rule fires when some column, not marked as a
fixed function of the key by `identifier_like`, has share 1.0 over at least 20
judged IDs. Labels are reduced to codes before anything is computed, so the
answer cannot depend on them.

## Gate A: false positives on correct keys

Zero of 14. The largest share on any column, per panel (identical on the raw
file and the harness frame in every case):

| panel | judged IDs | periods | largest share (column) | fires |
|---|---|---|---|---|
| grunfeld | 10 | 20 | 0.200 (value) | no |
| emplUK | 140 | 9 | 0.007 (emp / wage) | no |
| produc | 48 | 17 | 0.167 (gsp) | no |
| gasoline | 18 | 19 | 0.222 (lrpmg) | no |
| beijing_air_quality | 12 | 1461 | 0.000 | no |
| online_retail_ii | 773 | 25 | 0.001 (units) | no |
| electricity_load | 370 | 49 | 0.005 (peak_kw) | no |

The margin on whole panels is wide: no correct key comes near 1.0, and none
would have fired at any of the descriptive alternatives (shares 0.99, 0.95,
0.90; floors 5, 10). The feared case, Grunfeld's ten well-separated firms,
locks two of ten on `value`: over twenty years they cross. The `rownames`
column of the raw files never reaches the statistic, because `identifier_like`
removes it, as it does for the label-order fingerprint.

## Gate B: relabelled positional rekeys

The label-order fingerprint caught the unrelabelled rekey on all seven panels
(K = 7) and the relabelled rekey on none of the 70 relabellings. The rank lock:

| panel | sort column | rows moved | rank lock, unrelabelled | rank lock, 10 relabellings | judged IDs |
|---|---|---|---|---|---|
| emplUK | wage | 0.84 | caught | 10 of 10 | 140 |
| produc | pcap | 0.53 | caught | 10 of 10 | 48 |
| online_retail_ii | revenue | 0.93 | caught | 10 of 10 | 1479 |
| electricity_load | kwh | 0.94 | caught | 10 of 10 | 369 |
| grunfeld | inv | 0.55 | share 1.0, below floor | 0 of 10 | 10 |
| gasoline | lgaspcar | 0.68 | share 1.0, below floor | 0 of 10 | 18 |
| beijing_air_quality | PM2.5 | 0.90 | share 1.0, below floor | 0 of 10 | 12 |

4 of the 4 required (N = 4). On every rekey the sort column's share was exactly
1.0, as derived; the three misses are the entity floor and nothing else, and
were fixed as misses in the plan.

## Secondary, not gated

**Rekeys on every column, both directions, relabelled once**: 43 of 82
caught. Every miss is below the 20-ID floor: all 36 on the three small panels,
plus `emplUK` `output` descending (18 judged IDs; the column ties heavily) and
`online_retail_ii` `invoices` both ways (7 judged IDs; small integer counts tie
almost everywhere). On the four panels with at least 20 entities, 43 of 46.
Ties are the practical limit: a sort column with mostly tied values leaves too
few untied rows to judge.

**Short records**: 920 windows of 3, 4 and 6 periods on the correct keys,
both frames. None fired. Windows with at least 20 judged IDs reached at most:
produc 0.917 (three periods, `pc`), electricity_load 0.333, emplUK 0.162,
online_retail_ii 0.032. The 96 windows with share 1.0 all had at most four
judged IDs (beijing, online_retail_ii) and are held off by the floor. Short
records are where a correct key comes closest: produc, 48 states over three
years, is four IDs short of locking on personal income.

## What this does not show

- Development data only, seven panels; not a held-out evaluation. The
  capability is registered as `development`.
- A correct key **will** be rejected on a column whose ranks never change: a
  column built as `a_i + b_t` or `a_i * b_t` (an entity constant moved by a
  common period effect) that `identifier_like` does not remove, or at least 20
  entities that never cross over a short record. None of the development
  panels has one; panels that do certainly exist.
- Not exact, and so not caught, for a numbering made with missing values sorted
  first on an unbalanced panel (on a balanced one the rank from the bottom
  still locks), for rows dropped after numbering, or for a sort on several
  columns. Found while writing the unit tests, before the run: the plan's
  wording ("missingness varies per period") was broader than the truth; the
  unbalanced case is the one that breaks.
- Panels with fewer than 20 judged IDs on the sort column, including a sort
  column that is mostly ties.

## After wiring (end-to-end check, not part of the gated run)

`validate_key` with the default policy, sampling included, on the seven
development panels after the rank lock was wired in: every correct key keeps
its previous verdict on both the raw file and the harness frame (emplUK,
produc, online_retail_ii `pass / supported`; electricity_load
`warn / persistence_only`; grunfeld, gasoline, beijing_air_quality
`inconclusive / insufficient_evidence`), and the rekey relabelled with seed 0
(`str`) is `fail / positional_key_detected` with `evidence="rank_lock"` on the
four panels with 20 or more entities. On the three small panels it is
`inconclusive / insufficient_evidence`, not `pass`: the relabelled rekey is no
longer endorsed there, but it is not caught either.

## Note (2026-12-01): what a lock now does to the verdict

The pre-release review of 0.7.0 found a correct key failed by the rank lock: a
column whose entities never cross (each entity's size under a common trend)
locks every rank under a correct key too. Since then a rank lock alone gives
`warn / positional_key_suspected`, not `fail / positional_key_detected`, and the
key is measured without the locked column (CHANGELOG, `paneldx/keys.py`
`_rank_lock_verdict`). Nothing above changes: this evaluation recorded whether
the fingerprint fires (`fires`, `label_order_fires` in results.csv), never a
verdict, and the fingerprint is unchanged. Read "caught" above as "flagged":
the relabelled row numberings it caught are now warnings that name damage.
