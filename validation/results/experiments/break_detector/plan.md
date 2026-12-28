# Break detector: development evaluation plan (preregistered)

Written 2026-11-29, committed before `paneldx/breaks.py` exists and before any
panel has been run through a break detector. `plan.json` is the binding
version; this file says the same thing in prose.

## Why

Stage 1 scores an entity by a trimmed mean of its per-period steps, with the
largest 10% dropped. That protects against shocks and makes a single break
invisible: one ID whose history switches to another entity at one date (a
country split or merged keeping its code, a county absorbing a city, a recycled
ticker or airport code) contributes one large step, and the trim drops it. A
dedicated single-break check is being built, and this plan fixes how it will be
judged before it exists.

## Data

Only the 13 development and calibration panels in
`validation/manifests/datasets.json`. No held-out, external, held_out_2 or
held_out_3 panel, no prevalence registry, no natural-experiment case, and no
documented real-world ID break is opened or consulted.

**Split.** Panels are paired by shape and one of each pair drawn into the
tuning half with `numpy.random.default_rng(20261129)`; `beijing_air_quality`
went by one further draw.

| Pair | Tuning | Evaluation |
|---|---|---|
| small balanced econometrics | grunfeld | gasoline |
| US states | produc | cigar |
| short firm panels | emplUK | snmesp |
| individuals, counties | crime | laborsupply |
| long country panels | sumhes | parity |
| large unbalanced, non-econometrics | electricity_load | online_retail_ii |
| daily stations | beijing_air_quality | - |

The detector may be developed on synthetic panels and on the tuning half as
often as needed. Its code and settings are then frozen in `freeze.json` (the
sha256 of `paneldx/breaks.py` and every setting), committed, and the
evaluation half is run **once**. The result is reported as found.

## Cases

Every case starts from a random sub-panel: 80% of the IDs (at least 8), and on
panels with 12 or more periods a contiguous 80% window of the periods.

**Planted breaks** (`corruptions.single_id_break`): switch with a random donor,
switch with the nearest donor (the most similar entity just before the date),
merge (extensive columns summed, others averaged), split keeping 50% and 25% of
the extensive columns; dated early, middle or late in the recipient's own
history (25/50/75% of its rows, at least 3 rows from either end); 1 or 3 IDs
broken; 10 replicates per cell. Donors are removed from the panel. Extensive
columns are fixed per panel in `plan.json`; a split is planted only where a
panel has two or more of them, since with one it is a single-column change.

**Negative controls**, 20 replicates each, dates rotating early/middle/late:
a shock of 1 or 2 periods that recovers (log 2, every measure column); one
column rescaled by 0.5 (a stock split) or 1000 (a change of units); a
permanent log 1.5 shift shared by half or all of the IDs at one date; an
ID-specific trend of 5% or 10% a period in every measure column together (the
ratios hold); a gap of 2 or 4 periods followed by re-entry of the same entity.

**Clean**: 60 sub-panels per panel, nothing changed.

## Metrics

- Recall per planted ID, by kind, date, number broken and panel; over all
  planted IDs and over the IDs the detector could scan.
- Date accuracy of flagged planted IDs: exact, within 1, within 2 periods.
- Clean false alarms: share of clean cases with any flag (panel level) and
  flagged IDs per scanned ID.
- Control false alarms: share of control cases in which an ID the control
  touched is flagged, per variant; the any-flag share beside it.
- Collateral flags in break cases; runtime; and, exploratory, recall at the
  threshold giving a 1% per-ID false-alarm rate on clean cases.

Pooled rates are unweighted means of per-panel rates; per-panel rates and their
Wilson intervals are always published.

## Gates

- **G1** clean false alarm (panel level), pooled, at most 0.05.
- **G2** each of the ten control variants, attributable false alarm, pooled,
  at most 0.05.
- **G3** recall reported by kind; any kind below 0.5 named as a measured limit.

## Decisions fixed now

- **Default.** On by default only if G1 and all G2 pass, pooled switch
  (random donor) recall is at least 0.5, and the median call on the largest
  evaluation panel takes at most 5 s. Otherwise opt-in.
- **Verdict.** A flag is `warn / entity_break_suspected`, a damage reason
  (`damage_suspected`). Never `fail` in 0.7.0: no natural false-alarm rate is
  measured on panels with documented breaks, and a rule fails a key only
  through a measured natural rate (docs/domain-packs.md). The rule a later
  version would need is in `plan.json`.

## Not claimed

Planted breaks are not documented real breaks. Sub-panels of one file are not
independent. A genuine entity change under a documented-correct key would count
here as a false alarm.
