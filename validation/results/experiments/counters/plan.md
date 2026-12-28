# Cumulative-counter detection: evaluation plan

Written 2026-12-01, committed before `validation/harness/counters_eval.py`
exists and before `detect_counters` has been run on any panel for this
experiment. `plan.json` is the binding version, including every column label;
this file says the same thing in prose.

## Why

`detect_counters` (`paneldx/traps.py`) runs in every `audit()` whose key is
supported and adds a `warn` finding (`counters`) when a feature looks like a
cumulative counter. It has never been measured: protocol.md section 1 puts the
counter check out of scope, `validation/feature_status.json` marks it
experimental and on by default (strict xfails in
`tests/unit/test_feature_status.py`), and both of its thresholds are
`unjustified` in `validation/thresholds.json`.

One thing about its reach is fixed by reading the code, not by running it:
`paneldx/cli.py` maps `pass` and `warn` both to exit 0, and
`status.PRIORITY` ranks `inconclusive` above `warn`. So the `counters`
finding can move `AuditResult.worst` (the status of the JSON and HTML reports)
from `pass` to `warn`, but it cannot change the CLI exit code. The plan
measures `AuditResult.worst` and records the exit code beside it.

## The rule under test

A numeric column (not the key, the time column or the audit target) with no
negative value and at least `minimum_steps` (20) finite within-entity steps is
a counter when at least half of those steps move (the literal `moves < 0.5`)
and at most `counter_decrease_rate` (0.05) decrease.

## What a counter is

A **counter** is a column whose documented construction is a running total
within the entity: the cumulative sum over the entity's periods of a
non-negative per-period flow (events, units, amounts). It can fall only
through a reset or a correction.

Not counters: stocks with outflows (capital net of depreciation, population),
prices and indices, income and GDP, rates and shares, per-period flows, logs of
any of these, categorical codes, deterministic functions of time (age), row
indices. Upward-trending ones (population, prices, GDP, capital, age) are the
hard negatives.

## Ground truth

**Real panels** — all seven development and all six calibration panels. Every
numeric column other than the documented key and time column was labelled from
the Rdatasets plm documentation (Format sections), the manifest, and the UCI
preparation scripts' docstrings, using names and dtypes only. The full table,
with the quoted description and a kind for each column, is in `plan.json`
(`labels.columns`). Result of the labelling:

- **No column on any of the thirteen panels is documented as a running total.**
  112 documented numeric columns, all labelled `cumulative: false`, plus the
  `rownames` row index that the ten Rdatasets raw files carry (also `false`).
- Kinds that a reader could argue are "accumulated": capital stocks (grunfeld
  `capital`; emplUK `capital`, `emp`; produc `pcap`, `hwy`, `water`, `util`,
  `pc`, `emp`), population (cigar `pop`, `pop16`; sumhes `pop`), laborsupply
  `kids`, and laborsupply `age` (`time_trend`). They are negatives in the
  primary labels; a secondary, descriptive analysis drops `stock` and
  `time_trend` from the negatives.

Consequence stated now: recall cannot be measured on real data, and real-panel
precision is 0 whenever anything is flagged. Recall comes from the synthetic
panels.

**Synthetic panels** — two shapes (50 entities x 20 periods; 200 x 6), 20
seeds each, every panel carrying all of these columns:

- planted counters (cumulative sums from a start value with prior history):
  Poisson(10), Poisson(1), Poisson(0.3); lognormal amounts with low (sd 0.25)
  and high (sd 1.5) volatility over a hundredfold spread of entity scale;
  zero-inflated amounts with 40% and 70% zeros; lognormal counters corrected
  downward in 2% and 10% of steps. In scope (the detector's documented
  reach: flow non-zero in at least half the steps, at most 5% decreases):
  all except Poisson(0.3), zero-inflated 70% and corrected 10%, which are
  reported but not counted in M1.
- hard negatives: population, a price index with shared inflation, nominal
  GDP, real GDP per capita, a capital stock below its steady state, a random
  walk with drift, age.
- easy negatives: a stationary level and a per-period Poisson flow.

Exact processes are in `plan.json` (`synthetic`).

## Metrics (shipped settings unless stated)

- **M1** recall on in-scope planted counters (pooled; per family and shape).
- **M2** false-warn rate on synthetic hard negatives (pooled; per family).
- **M3** false warns on the real panels: the labelled non-counters flagged on
  the harness frames of all thirteen panels plus `rownames` on the ten raw
  files, listed by name; **M3_rate** = M3 / columns the detector actually
  tested.
- **M5** for each of the thirteen raw files, `paneldx audit FILE --key K
  --time T --json OUT`: exit code, `AuditResult.worst`, whether the `counters`
  finding is present, and whether it alone makes the audit `warn` (no other
  finding at `warn` or worse). The harness frame through `audit()` is reported
  beside it.
- **Sweep** (development panels and synthetic only): `counter_decrease_rate`
  in {0, 0.01, 0.02, 0.05, 0.10, 0.20} x movement share in {0.3, 0.5, 0.7,
  0.9}; `minimum_steps` in {10, 20, 40}. The movement share is a literal, so a
  harness re-implementation is used; it must reproduce `detect_counters`
  exactly at the shipped settings on every frame or the run stops.

## Decision (fixed now; shipped settings; the sweep cannot change it)

- **Keep on by default at `warn`**: M3 == 0 and M2 <= 0.05 and M1 >= 0.90.
  Then the strict xfails for the counter capabilities are removed.
- **Informational note** (runs by default, does not set `AuditResult.worst`):
  not the above, but M1 >= 0.90 and M3_rate <= 0.10.
- **Opt-in** (off by default): otherwise.

Either way the counter capabilities move from `experimental` to
`development` with this experiment as evidence; paneldx's behaviour is not
changed by this work. If the first rule is not met the strict xfails stay with
a reason naming this result. The two thresholds keep basis `unjustified`,
because nothing here selects a value by a pre-written rule; their notes cite
the sweep.
