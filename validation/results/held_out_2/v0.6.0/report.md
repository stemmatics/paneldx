# The locked final test (protocol 3.33.0): result, published as found

Run once on Kaggle on 2026-11-29: shard 1 from 06:19 UTC, shards 2–4 from 06:30 UTC, all four complete by
06:42 UTC (private CPU jobs, 4 cores each, no internet). Code verified against the plan before the run
(code_sha256 `ca356673…`, plan_sha256 `0e372046…`), method `paneldx/` at 85fc3ae. Shard 1's first launch
stopped before computing anything (the launcher looked for the code at an old Kaggle mount path; fixed in
899bf59, outside the hashed code). Shards were merged with `locked_final.py --merge`; every number below is
from `gates.json`, `stage1/` and `stage2/results.json` in this directory. Nothing was re-run and no setting
was changed after any result was seen.

## In plain language

- **Where the source was as good as stated, the method held perfectly.** BEA state population against Census
  estimates: 0 of 51 states disputed, and a correct key was wrongly failed in **none** of 24 cells × 2,000
  designs — including the arm where the AI points exactly at whatever the source disputes.
- **Two of three sources were worse than we stated, and that is the main lesson.** The UN's population figures
  disagreed with the World Bank's on 17 of 217 economies (7.8%, stated 5%) and with the IMF's on 42 of 197
  (21%, stated 10%). We set those error bounds from documentation, and documentation understated the
  definitional differences between international population series. As the plan required, the anchor's
  guarantee is **not claimed** for those two panels, and their validity numbers are descriptive. A source's
  error must be measured on a known-good key before its lookups are trusted.
- **With a worse-than-stated source, the default rule degrades; the old one collapses.** Uniform lookups wrongly
  failed the correct WDI key 7% of the time at budgets 20–30, and the correct IMF key up to 45%. With the AI
  aimed at the source's disputes, the default rule's worst case was 4% (WDI) and 24% (IMF); the old
  independent-errors rule failed the correct key **100%** of the time on both.
- **Gross damage is found everywhere.** Shuffled and renumbered keys were caught 99–100% of the time with 10
  lookups on all three panels.
- **The fallback rule shipped in 3b85eab is confirmed on untouched data.** When the targeted lookups cannot
  reach a fail, drawing every lookup uniformly detected 10–42 points more than the direct AI design.
- **Stage 1 (no anchor) on the same panels:** no correct key rejected (0 of 568 key-correct cases), every
  rekey caught (3 of 3), unsafe acceptance 0.139 beside an inconclusive rate of 0.572. Gate A is not green,
  as predicted.

## Gates against the preregistered predictions

| Gate | Prediction (plan.json) | Result |
|---|---|---|
| G1 source error ≤ stated | pass on all three | **bea pass (0/51)**; **wdi FAIL (17/217 = 0.078 vs 0.05)**; **imf FAIL (42/197 = 0.213 vs 0.10)** |
| G2 robust clean false fail ≤ 0.05, every arm, budget, path (binding where G1 passes) | pass | **bea pass, binding: 0.000 in all 24 cells.** wdi (descriptive): worst 0.073 (uniform, budget 30), aligned ≤ 0.043. imf (descriptive): worst 0.454, aligned ≤ 0.240 |
| G2, independent rule (reported) | breaks in the aligned arm where the source disputes enough IDs | broke: aligned arm 1.000 on wdi and imf; 0.000 on bea (nothing disputed) |
| G3a shuffle and rekey ≥ 0.95 at budget 10 (binding on G1-passing panels) | pass on bea and wdi; imf rekey uncertain | **bea pass (0.999–1.000)**; wdi 0.993–0.998 and imf 0.989–0.992 (descriptive) |
| G3b 20% partial / late window ≥ 0.5 at budget 30, shipped | pass on bea and wdi, FAIL on imf | **bea pass** (uniform 0.82, paneldx 0.90–0.98); wdi and imf above 0.5 too (descriptive) — the imf prediction was wrong |
| G3c shipped fallback ≥ direct − 0.05 | pass | pass; fallback ahead by 0.01–0.42 on wdi and imf; not applicable on bea (the AI arm was used there) |
| C1 correlated errors (reported) | not flagged | **flagged on wdi**; not flagged on imf or bea |
| G4 Stage 1 Gate A | not green; criteria 2 and 4c pass, 6 fails | as predicted: 2, 3, 4a, 4c pass; 1, 4b, 4d, 5, 6 fail |

## What this changes, and what it does not

- The claim stands as stated in 3.32.2 and is now tested on untouched data: *a correct key fails at most
  alpha of the time if the source errs at most e*. Where the premise held (bea), it held without exception.
- The claim is conditional, and the condition is empirical. The documentation for 0.6.0 must say plainly:
  **measure e first** — look up a sample of IDs whose key you trust and count the disagreements — and use the
  measured rate (or its upper confidence bound) as `--source-error`, not a figure from the source's manual.
- WDI's flag under C1 means its disputes are not independent single-ID errors: the same economies disagree in
  many years at once, a definitional difference between the World Bank and UN series. That is outside the
  model 3.32.2 states (independent errors across IDs), and is reported as such.
- On panels whose source error is far above e, the AI arm (paneldx's suspicion) detected less than uniform
  lookups at budget 30 (wdi 0.59–0.63 vs 0.90–0.91): the AI tends to point at the IDs the source disputes.
  On bea, with an accurate source, it detected more (0.90–0.98 vs 0.82).

## Files

- `gates.json` — every gate, cell by cell, as computed by the merge.
- `stage1/` — the Stage 1 benchmark records (`cases.csv.gz`), summaries and `gate_a.md`.
- `stage2/results.json` — every Stage 2 cell, arm, budget, path and rule.
- `../plan.json` — the preregistration (24823c8), committed before the run.
