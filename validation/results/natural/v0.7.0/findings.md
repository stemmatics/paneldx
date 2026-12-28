# Natural experiments at paneldx 0.7.0: findings

Run once on Kaggle, 4 shards, opened 2026-12-08 13:02 UTC, at the freeze in
`validation/natural/freeze.json` (code digest `b1a1624d…`, plan digest
`668138d7…`). No shard crashed or was re-run. `report.md` lists every case and
control; `criteria.json` is computed by `python -m validation.natural.evaluate`
from `outcomes.json` and `results.json`, exactly as `plan.json`
`success_criteria` words each rule.

## Criteria

| Criterion | Rule (plan.json) | Result | Met |
| --- | --- | --- | --- |
| C1, Stage 1 catches | ≥ 3 primary caught over ≥ 2 kinds, ≤ 1 control named | 0 of 23 caught; 4 controls named | no |
| C1, with domain pack | same | 0 of 23 caught; 4 controls named | no |
| C2, Stage 1 names | ≥ 5 primary named, ≤ 1 control named | 0 of 23 named | no |
| C3, review queue | primary queued share > control share, and ≥ 5 queued | 1 of 23 (4.3%) against 1 of 18 (5.6%) | no |
| C4, anchor fails | robust fail rate ≥ 0.5, arm paneldx, e 0.05, budget 30, any panel | at most 0.007 (`cow_nmc`) | no |
| C5, anchor fails, secondary | C4 at e 0.01 or budget 100, either arm | 0.822 on `cow_nmc`, arm none, e 0.01, budget 100 | yes, conditional |

## What the run shows

- **Stage 1 does not detect real ID breaks.** On 23 documented breaks it named
  none and caught none, with or without the domain pack. This holds across all
  four kinds: territorial changes in country codes, county FIPS changes, ticker
  recycling and reused airport codes. The panel verdicts were pass/`supported`
  on `cow_nmc` and `qcew_county`, and warn/`persistence_only` on
  `finra_monthly` and `asa_airports`.
- **Stage 1's false alarms land on ticker controls.** All four named controls
  are in `finra_monthly`. Two are share splits (TSLA, GOOGL/GOOG) and two are
  renames (SQ to Block, FB to Meta). The domain pack (`finance`) changed nothing.
- **The anchor fails a key only under a stricter source error than the shipped
  default.** At the shipped e = 0.05 no panel came near the registered success
  line of 0.5, at any budget or in either arm: the largest robust fail rate was
  0.007 (`cow_nmc`), and 0.04 under the opt-in independent-errors rule.
  *Corrected 2026-12-12 (publication review): this said "no panel fails",
  which the saved rates do not support.* On `cow_nmc` (10 broken IDs among 202), the uniform arm at e = 0.01
  fails 43% of designs at budget 30 and 82% at budget 100. On the other three
  panels, 2-9 broken IDs among hundreds or thousands leave the fail rate at
  most 0.014.
- **The suspicion-targeted design did worse than uniform on `cow_nmc`.** At
  e = 0.01, robust rule, it reached 0.152 against 0.429 at budget 30, and 0.47
  against 0.822 at budget 100. The contamination fit flagged 1 of 202
  countries, and that one is not a registered break. The targeted lookups
  therefore went to an intact ID instead of to a uniform draw.

## Against the predictions written before the run (plan.json `predictions`)

| Prediction | Outcome |
| --- | --- |
| Stage 1: C1 and C2 not met; 0-2 primary named, 0 caught; 0 controls named | C1, C2 not met; 0 named, 0 caught, as predicted. **Controls: 4 named, not 0** (finra) |
| Review queue: 2-6 primary queued at the change, 1-3 controls | 1 primary (Pakistan 1971), 1 control (Kuwait 1990): primary below the predicted range |
| C4 not met (`cow_nmc` about 0.02, others about 0.00) | not met: 0.007 and 0.000 |
| C5 met on `cow_nmc` only: about 0.44 at e 0.01 budget 30, about 0.79 at budget 100 | met on `cow_nmc` only: 0.429 and 0.822 |
| The paneldx arm equals the uniform arm within noise | **not so**: the paneldx arm was lower (0.152 against 0.429; 0.47 against 0.822) |

## What Paper 1 may claim from this study

- None of C1-C4. paneldx 0.7.0 did not catch, name or reliably queue the real
  ID breaks registered here, and its review queue did not put them in front of
  a person more often than the documented non-changes.
- C5 only, conditional: "with a source error of 1% and 100 lookups, the anchor
  fails the country-code key of COW NMC in 82% of designs".
- The report states the negative Stage 1 result as a limitation of the key
  check. One documented break among 30-100 steps is trimmed out of the entity
  score, as predicted from `paneldx/evidence.py`. A recycle with a gap is
  invisible to every step-based measure.

## Exploratory (not gated)

`finra_monthly` unsampled (every ticker measured): 2 primary named (the S and
META recycles), none caught, and 7 controls named. Measuring every ticker
names the two recycles, but it also names more of the controls.

Competing file-only methods, added on 2026-12-12 after this run and not
preregistered (`exploratory_baselines/findings.md`): a robust jump detector
named 10 of the 23 breaks in their change windows (about 1 by chance), and 7 of
the 18 controls, including 7 of the 10 real shocks and share splits. A schema
check (unique key per period) passed all four panels. Breaks leave a trace in
the values, but these methods could not tell it from a real event.
