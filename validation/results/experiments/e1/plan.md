# E1: source cards and the shape rule on the six measured panels (preregistration draft)

`plan.json` beside this file is the binding version; this page explains it. It is
committed before any E1 computation and is waiting for review. Nothing here
edits `protocol.md` or `protocol.json`; the amendment number is the maintainer's
to assign.

## Why

0.6.0's locked test (3.33.1) showed that the anchor's guarantee is only as good
as the stated source error e, and that e taken from documentation was wrong:
UN WPP disputed 17 of 217 World Bank economies and 42 of 197 IMF economies on
correct keys. 0.7.0 (paper 1, no language models) adds two things, and E1 tests
both before either is claimed:

- **F1, source cards.** e is measured, not stated: false alarms on correct keys
  and misses on planted damage, each with a Clopper-Pearson upper bound
  (`paneldx.sources`). The first eight cards are built from committed 0.6.0
  numbers (`validation/results/source_cards/`).
- **F2, the shape rule.** R3 says "not one entity" when any single period is
  beyond the tolerance, so a stable 6% level difference and a switch to another
  entity look the same. `paneldx.lookup.Shape` asks instead whether the ID's
  series tracks the official one up to a stable or slowly moving level.

## Questions

1. **Transfer.** Does a card measured on part of a panel's IDs bound the false
   alarms on the rest? Under Clopper-Pearson and under a cluster bootstrap.
2. **Cost.** What does honest e cost in detection, and does the fail test keep
   alpha at the card's bound?
3. **Shape.** Does F2 clear recurring level differences on correct keys
   without losing planted mix-ups?

## Data

produc, cigar and sumhes (development and calibration, with 3.32.1's sources)
and the three held_out_2 panels (wdi_population, imf_weo, bea_state_income,
opened and spent at 3.33.1). Primary checks only. held_out_3 is never read.

## Arms

| | rule | e |
|---|---|---|
| stated | R3 (0.6.0) | 0.6.0's stated e (held_out_2: the committed 3.33.0 rows) |
| R3 card | R3 | the R3 card's 99% bounds, false alarm and miss apart |
| F2 card | shape-1 | the F2 card's 99% bounds |

R3 is checked first: `paneldx.lookup` reproduces all 828 per-ID answer units of
0.6.0 bit for bit. F2's parameters are fixed a priori and hashed in the plan;
they were tested on synthetic series only. The 0.7 plan's "tune on produc,
cigar and sumhes, then freeze" is replaced by freezing before any real-panel
run, so all six panels are evaluation panels for F2.

## Method

- **Transfer**: 200 halvings per panel, rule and scheme. `id_halving` (a random
  half of the IDs, as the 0.7 plan wrote) and `cluster_halving` (whole regions
  to one side or the other). `cluster_halving` is added because a uniform split
  gives both halves a share of every region, and so cannot show clustered
  disputes. B's realised false-alarm rate is compared with A's 95% and 99%
  bounds.
- **Clusters**:
  - US states: Census divisions.
  - Countries: World Bank regions from the held_out_2 raw classification file.
  - The plan's "region x decade block" becomes region only. An ID's answer
    covers its whole window, so a block of years is not a property of an ID.
    Year sharing is reported as 3.33.0's C1 diagnostic.
- **Grid**: 3.33.0's Stage 2 unchanged (11 cells, 4 arms, budgets 10/20/30,
  direct and shipped paths, 2,000 designs per cell, the same seeds), on all
  six panels. It is run at each card's bounds.

## Gates and predictions

| gate | rule | prediction |
|---|---|---|
| E1-a validity | robust clean false fail <= 0.05 at the card's bound, every arm, budget and path (Wilson lower bound) | pass (a code check) |
| E1-b transfer | B exceeds A's 95% bound in at most 0.0808 of halvings, per panel, rule and scheme | id halving: pass. Cluster halving: Clopper-Pearson fails on wdi (C1 flagged); the bootstrap passes |
| E1-c cost (reported) | G3a and G3b at the card's bound vs stated e | G3a >= 0.95 everywhere. G3b < 0.5 on imf and cigar under R3. F2 is higher than R3 on wdi and imf |
| E1-d shape false alarms | wdi + imf pooled F2 disputes <= 29 (R3: 59) | pass, uncertain |
| E1-e shape misses | F2 miss rate <= R3's + 0.02, every panel and cell | at risk on late-window cells of the state panels and on sumhes rekey (a switch within 15% is one allowed step) |
| E1-f new disputes (reported) | IDs F2 disputes that R3 does not | a few, from `growth_mismatch` on cyclical series |

**Decision and drop rules.**

- **Default bound.** Clopper-Pearson stays the default if E1-b passes
  everywhere. Otherwise the cluster bootstrap becomes the default where it
  passes.
- **Fallback if both fail.** Cards are claimed only as exact counts on the
  population measured.
- **Shape rule.** If E1-d fails, or E1-e fails on any panel, shape-1 is not
  shipped as a recommended rule, and R3 stays the default.
- **Source cards (F1).** F1 cannot be dropped.

## Before the run

- **Runner.** `validation/harness/e1_source_cards.py`, committed at bf75466
  with `code_sha256` 1a7acb1c… recorded in `plan.json` (`runner`). It refuses
  to run other code, and refuses a bundle whose files differ from the
  registered SHA-256s (`scripts/build_e1_bundle.py`, 107 files). Commands are
  in `plan.json`: four Kaggle CPU shards, then `--merge`.
- **Checks before any result.**
  - R3's answers must equal the 0.6.0 fixture, unit by unit.
  - The R3 cards must equal the committed cards.
  - The first designs of every group are re-scored with paneldx's own
    `estimate` and `Anchor.score()`.
- **Seen already.**
  - All committed 0.6.0 results.
  - The eight cards.
  - No WDI or IMF disputed value or ratio.
  - No F2 answer on a real panel.
