# Competing file-only methods on the natural-experiment breaks (exploratory)

**Status: post hoc, not preregistered.** The natural-experiment plan
(`validation/natural/`) tested paneldx only, and its single run on 2026-12-08
is spent. This analysis was added on 2026-12-12, after that run's results were
known, to answer a reviewer's question the plan did not: do generic file-only
methods do better on the same breaks? The methods and their cut-offs are
textbook choices, written into `scripts/natural_baselines.py` before it was
first run on the panels and not changed afterwards. Nothing here changes any
criterion or claim of the preregistered study.

    python -m scripts.natural_baselines --data <natural bundle> \
        --out validation/results/natural/v0.7.0/exploratory_baselines

The bundle was checked against the registered SHA-256 of every panel file
(`results.json`, `bundle`). The run takes about 90 seconds on a laptop.

## Methods

None uses an outside source. Each one scores steps between an ID's consecutive
rows; the module docstring gives the exact definitions.

- **constraints**: what schema tools (Great Expectations, pandera) check:
  key and period present, (key, period) unique. It returns a panel verdict
  and names no ID.
- **gap**: an ID is flagged at each gap in its own run of periods.
- **jump**: robust z-score (Iglewicz and Hoaglin, 1993) of each step's change
  in asinh(value) against the same ID's other steps; median over the numeric
  columns; flagged at 3.5. `jump_max` takes the maximum over columns.
- **qlr**: a level-shift test with a linear trend, sup-F over candidate
  breaks with 15% trimming (Quandt likelihood ratio; Andrews, 1993); median
  F over columns; flagged at 8.68, the asymptotic 5% value usually tabulated
  for one restriction and 15% trimming. That value was written down before the
  run and not re-checked against Andrews's tables. It assumes no trend among
  the regressors. With the trend in this test, 8.68 rejects 8.5% (34 years)
  and 9.1% (71 years) of simulated intact series with independent errors, and
  the 5% value is about 10.1 (`results.json`, `qlr_null`; 5,000 draws). The cut
  was not moved after this was found. `qlr_max` takes the maximum over columns.

Scoring follows `validation/natural/criteria.md` section 8 with the method's
flag in place of paneldx's. An entry is **named** when a flagged step of one
of its IDs lies in its change window (one period of slack). It is **queued at
its change** when it is among the 20 top-scoring IDs of its panel (the size of
`paneldx review`'s default queue) and its top step is in the window.
**By chance** is the number of entries a method would name if it named IDs
with no regard to breaks. For each entry it is the share of the panel's
unregistered IDs flagged in that entry's own window; the column sums these
shares over the entries.

## Results

| Method | Primary named (of 23) | By chance | Primary queued at change | Controls named (of 18) | By chance | Controls queued at change | Unregistered IDs flagged anywhere (cow / qcew / finra / asa) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| paneldx 0.7.0 Stage 1 (preregistered run) | 0 | | 1 | 4 | | 1 | |
| constraints | 0 (names no ID) | 0 | 0 | 0 | 0 | 0 | verdicts: pass / pass / pass / pass |
| gap | 2 | 0.2 | 0 | 1 | 0.2 | 1 | 0/179 / 0/3201 / 8992/23317 / 28/232 |
| jump | 10 | 1.0 | 0 | 7 | 0.9 | 0 | 105/178 / 895/3200 / 4862/19571 / 63/226 |
| jump_max | 19 | 8.2 | 0 | 13 | 6.0 | 0 | 178/178 / 2715/3200 / 10497/19571 / 225/226 |
| qlr | 13 | 9.2 | 3 | 14 | 5.6 | 1 | 161/176 / 3055/3200 / 7647/17208 / 157/222 |
| qlr_max | 17 | 14.7 | 1 | 16 | 9.1 | 2 | 175/176 / 3196/3200 / 11523/17208 / 220/222 |

Named, by kind (`results.json`, `summary.<method>.named_by_kind`):

| Kind | jump | gap | qlr |
| --- | --- | --- | --- |
| split (8) | 5 | 0 | 4 |
| merge (8) | 3 | 0 | 5 |
| merge and split (3) | 2 | 0 | 2 |
| recycle (4) | 0 | 2 | 2 |
| control: shock or share split (10) | 7 | 0 | 10 |
| control: rename (6) | 0 | 0 | 3 |
| control: gap (1) | 0 | 1 | 1 |
| control: recode group (1) | 0 | 0 | 0 |

## What this shows

- **The file is not silent about breaks.** The robust jump detector named 10
  of 23 documented breaks in their change window, where a method blind to
  breaks would name about 1. This includes the USSR and Yugoslavia in 1991-92,
  Pakistan in 1971, Vietnam in 1975, and four county changes. paneldx's Stage 1
  named none. Its entity score trims the largest steps, and that removes the
  break.
- **The file cannot tell a break from an event.** The same detector named 7
  of the 10 documented real events: Kuwait in 1990, Hurricane Katrina in two
  parishes, and four share splits. It named the breaks at about the rate it
  named the documented non-breaks (10 of 23 against 7 of 18; Fisher's exact
  test, two-sided p = 1.0). It flagged 25% to 59% of each panel's other IDs
  somewhere in their history. The renames, which leave the values alone, went
  unflagged (0 of 6).
- **Recycled codes need the gap, and the gap is everywhere.** `jump` named no
  recycled code, and `qlr` (2 of 4) is near chance. The gap check named both
  recycled tickers, but 39% of all FINRA tickers have a gap.
- **Few breaks reach a review queue.** In each panel's 20 top-scoring IDs,
  `jump` showed no break at its change. `qlr` showed 3 of 23 (USSR,
  Yugoslavia, Halifax County) against 1 of 18 controls (an Amazon share
  split), and paneldx's queue showed 1 against 1. IDs with larger,
  unregistered discontinuities fill the rest of each list.
- **The level-shift test is close to chance.** `qlr` named 13 breaks against
  9.2 by chance, and 14 controls against 5.6. Its cut is loose even for
  independent errors (above), and real series are autocorrelated, so it flags
  44% to 95% of each panel's other IDs. The `_max`
  variants flag 54% to 100%.
- **The schema check passes all four panels.** Every key is unique per period
  in all four, so a uniqueness or not-null constraint says nothing about these
  breaks.

## Limits of this analysis

- Post hoc and unregistered: the methods were chosen knowing that paneldx had
  named no break. Their cut-offs were fixed in advance and not tuned, but other
  generic methods, or the same methods with other cut-offs, would give other
  counts. The `_max` variants are reported so that one choice can be seen
  against another.
- "Unregistered IDs flagged" are not known false alarms. The registry lists
  documented breaks and non-changes, not every event in these panels, and
  some flagged IDs will have real breaks or real shocks of their own.
- 23 breaks and 18 controls in four panels. The comparison of 10 of 23 with
  7 of 18 has little power to show a difference, and none was seen.

## References

- Andrews, D. W. K. (1993). Tests for parameter instability and structural
  change with unknown change point. *Econometrica*, 61(4), 821-856.
  https://doi.org/10.2307/2951764
- Andrews, D. W. K. (2003). Tests for parameter instability and structural
  change with unknown change point: A corrigendum. *Econometrica*, 71(1),
  395-397. https://doi.org/10.1111/1468-0262.00405
- Iglewicz, B., and Hoaglin, D. C. (1993). *How to Detect and Handle
  Outliers*. ASQC Quality Press.
