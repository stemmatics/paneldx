# Anchor targeting: plan

Written 2026-12-01 on `eval/anchor-targeting` (from release/0.7.0 at 4620fdf),
committed before the harness exists and before any design is drawn on the cases
below. `plan.json` is the binding version; this file says the same in prose.

## Why

`paneldx anchor` without `--scores` gets its suspicion from
`paneldx.anchor.suspicion_from`. In 0.6.0 that was the contamination fit alone.
In 0.7.0 the CLI always runs the single-ID break scan as well, and an ID's
suspicion is the larger of the fit's score and the scan's 1 - q. Every anchor
evaluation (3.32.x, 3.33.x, at 85fc3ae) predates the break scan, and the break
detector's own evaluation measured its flags, not their effect on the anchor.
`validation/feature_status.json` therefore lists anchor break targeting as
experimental and on by default, a strict xfail in
`tests/unit/test_feature_status.py`.

## Validity does not depend on the targeting (checked from the code first)

The default fail test bounds two counts whatever the targeted part chose: the
uniform part's `different` answers against Binomial(N, q e) (every ID entered
that part with one probability q), and all `different` answers against
Binomial(N, e) (they cannot exceed the source's false alarms over all N IDs).
The scores reach the verdict only through which IDs the targeted part asks and
through q (the uniform share and the uniform fallback). Both are fixed by the
data before any answer, so the bound holds for any score computed from the
data, the break scan's included, provided the source's answers do not depend
on which IDs were drawn and its false-alarm chances average at most e over the
panel's IDs. The experiment checks it anyway, including a source whose false
alarms sit exactly on the IDs the 0.7.0 suspicion ranks highest.

## Arms

| Arm | Suspicion |
|---|---|
| uniform | none: the whole budget uniform |
| v060 | `suspicion_from` on `validate_key(..., break_scan=False)`: contamination fit only |
| v070 | `suspicion_from` on `validate_key(..., break_scan=True)`: what the CLI does now |

Designs are drawn as `draw_anchor` draws them (population of IDs with two or
more rows, the uniform fallback, half the budget uniform, `aim="detect"`) at
budgets 10, 20, 30, 60, and scored by `estimate` at e = 0.05, alpha 0.05, the
10% verified claim, default rule. Answers come from a synthetic source wrong 5%
of the time in either direction, independently per ID. The three arms share
each replicate's design seed and answer coins, so they differ only by their
scores. 100 design replicates per case. The independent-errors rule is scored
too, exploratory only.

## Panels

Development role only, 20 IDs or more: produc, emplUK, electricity_load,
online_retail_ii (each case a random 80% sub-panel, as in the break-detector
experiment), and two synthetic panels of 50 and 200 entities x 16 periods with
strong, distinct entity levels (the case most favourable to the break scan;
generator fixed in `plan.json`). grunfeld, gasoline and beijing_air_quality
have under 20 IDs: neither fit runs there, so the three arms are one design by
construction. On online_retail_ii (~3,280 IDs per sub-panel) the default rule
needs 190+ `different` answers, so every budget falls back to uniform and the
arms coincide again; it is kept for runtime and the secondary rule, with 3
seeds instead of 10.

## Cells

- Null: clean; aligned_clean (the clean case, source disputing the round(0.05 N)
  IDs the v070 suspicion ranks highest, every time, and nothing else).
- Break-type (dated): switch to a random donor at 3 IDs and at 10% of IDs;
  switch to the nearest donor at 10%; merge from a date at 10%.
- Merger, whole history: `entity_merge` at 10%.
- Non-break: partial corruption at 10% and 20%; late-window damage at 10% and
  20%; within-period shuffle.

10 seeds per cell (3 on online_retail_ii). Truth from a hidden origin column
plus the planted events.

## Metrics

Power (fail rate on damaged cells), false fail (clean and aligned_clean),
verified rate (clean), how often each arm had scores and asked a targeted ID,
break-scan flags and how many were damaged IDs, and validate_key seconds with
and without the scan. Pooled rates are unweighted means over the six panels;
real-only, synthetic-only and per-panel rates are published beside them.

## Decision, fixed now

- **V (validity).** No arm, panel, budget has false fail above 0.05 with exact
  binomial P < 0.001. A violation is a defect, reported as such.
- **H (no harm, power).** For every damaged cell and budget, pooled power of
  v070 is at least v060's minus 0.03, and no single panel x cell x budget falls
  by more than 0.10.
- **H (no harm, verified).** On clean, pooled verified rate of v070 is at least
  v060's minus 0.03 at every budget.
- **B (benefit).** Over the four dated break-type cells and four budgets, the
  mean pooled gain in power of v070 over v060 is at least 0.01, with a
  bootstrap 95% interval (over seeds within panel) excluding 0.

**Default on is kept** if V, both H and B hold: the targeting is registered as
development, default on, and its strict xfails are removed. **Opt-in is
recommended** if either H or B fails. This experiment changes no anchor
behaviour or default either way.

## Not claimed

Planted breaks are not real ones; the synthetic source's errors are exactly 5%
and symmetric; seeds of one panel are not independent panels.
