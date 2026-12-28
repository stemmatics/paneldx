# held_out_3 locked test at paneldx 0.7.0: findings

Protocol 3.35.0, run under 3.35.1 (a runner fix only; same plan). 10,764 units
in 20 Kaggle shards, pushed 2026-12-10 and all finished the same day; no shard
failed or was re-run. The merge recorded code digest `ef58ef0d…` and plan
digest `f9b32b1e…`, the same as `validation/held_out_3/freeze.json`. Every
Met / Not met below is read from `gates.json`, which
`python -m validation.harness.locked_070 --open-held-out-3 --merge` computed
from the rules in `plan.json` `gates_and_predictions`. The first attempt
(protocol 3.35.0, 4 shards) gave no result; see `freeze.json` `attempt_1`.

**Where it ran.** Every unit ran on Kaggle: all 20 shards report Linux
(`Linux-6.18.55+-x86_64-with-glibc2.39`, 4 CPUs), Python 3.13.18, numpy 2.1.3,
pandas 2.3.3, as listed in `stage2/results.json` `meta.environments`. The three
`stage1/*/environment.json` files were written by the merge step and describe
the machine that merged the shards (macOS, numpy 2.5.5, pandas 3.1.2), not the
one that ran the cases; the frozen runner records them that way, and they are
left as written (protocol 3.35.2).

The 20 shard files are in `shards/`. `python -m validation.harness.locked_070
--open-held-out-3 --merge --shards-dir validation/results/held_out_3/v0.7.0/shards
--out <dir>` rebuilds every case file and `gates.json` from them, identical
except for the protocol version stamped in `run.json` and `gate_a.md`.

Nine panels, none used in development: cms_nursing_homes, eicu_demo_labs,
faostat_crops, fdic_banks, gss_panel_2010, ipeds_institutions, irs_soi_county,
nces_ccd_wa, ncua_credit_unions. Stage 1 ran three pack arms (`none`, `auto`,
`named`), 3,492 cases each (54 with no effect excluded). Stage 2 measured a
source card on 60 random IDs per panel and ran the anchor at the card's bound
on the remaining IDs, on fdic_banks, nces_ccd_wa and faostat_crops.

## Gates and predictions

| Gate | Rule (plan.json) | Prediction | Result | Met |
| --- | --- | --- | --- | --- |
| H1 packs do no harm | per panel and arm, correct keys warned by a pack: Wilson lower bound ≤ 0.05; no `pack_rule_broken` | met on all nine | 0 pack warnings on 174-187 correct-key cases per panel, both arms, all nine panels; 0 `pack_rule_broken` | yes, as predicted |
| H2 packs help | unsafe acceptance on broken keys, arm `named` against `none`, on panels where a key-dependent rule applied, falls by ≥ 0.10 | met, from eicu_demo_labs and gss_panel_2010 only | a key-dependent rule applied on eicu_demo_labs only (`hospital.sex_invariant`). Unsafe acceptance there was already 0 of 169 in arm `none`, because Stage 1 read every broken key `inconclusive`, so it could not fall: drop 0.000 | **no** |
| H3 inconclusive (not gated) | inconclusive share per arm | packs lower it by under 5 points | `none` 422 / 3,438 = 12.3%; `auto` 12.3%; `named` 349 / 3,438 = 10.2%: 2.1 points | as predicted |
| H4 pack suggestion | no confident suggestion of a pack outside NAMED; none on numeric-only views | met | no confident wrong suggestion; nothing on numeric-only views. Unconfident `hospital` suggestions on gss_panel_2010 and eicu_demo_labs (a `sex` column) | yes, as predicted |
| G1 measured e holds | clean-key false fail on the remaining IDs at the card's bound, every arm and budget: Wilson lower bound ≤ 0.05; card usable | met on fdic_banks and nces_ccd_wa; at risk on faostat_crops | fdic_banks: 0 false fails in every cell (upper 0.002). nces_ccd_wa: at most 15 / 2,000 (upper 0.012). faostat_crops: card unusable, 30 of 60 card IDs disagreed with the source (bound 0.654) | fdic, nces yes; faostat **no**, as predicted |
| G2 power at measured e | fail rate, budget 30, arm `paneldx`, robust rule: partial_first_20 and late_window_20 both ≥ 0.5 | met on fdic_banks, not on faostat_crops | fdic_banks 0.532 and **0.389**; nces_ccd_wa 0.277 and 0.280; faostat_crops not evaluable (card unusable) | **no** on every panel |
| G4 Stage 1 Gate A | the eight Gate A criteria, arm `none` | not green, as 3.33.0 | not green: 1, 2, 4a, 4c pass; 3, 4b, 4d, 5, 6 fail | as predicted |

Two predictions were wrong. H2: gss_panel_2010's named pack (`education_hr`)
found no columns to check, and on eicu_demo_labs Stage 1 passed no broken key
(it read all 169 `inconclusive`), so the gated measure had nowhere to fall.
G2: on fdic_banks the late-window damage was caught in 39% of designs, not
half.

## What the run shows

- **The packs did no harm, and helped on one panel in a way the gate does not
  count.** Across nine unseen panels no pack warned a correct key, and no pack
  rule changed an unsafe acceptance. Only one key-dependent rule found its
  columns: eICU's one-sex-per-patient rule. On eICU, Stage 1 alone read all
  169 broken keys `inconclusive` (no within-entity continuity). With the
  `named` pack, 73 of them (43%) became `warn` / `pack_rule_violated`, and no
  correct key was warned. Those 73 are the whole H3 change (12.3% to 10.2% over
  the nine panels). `auto` applied only the `lab` pack there, which has no
  key-dependent rule, and changed nothing.
- **A measured source card keeps its promise but costs power.** Where the card
  was usable, no correct key was failed beyond the bound, including on
  nces_ccd_wa, where the source disagreed with the file on 44 of 266 IDs
  (16.5%) and the card's bound of 0.226 covered it. On faostat_crops the source
  disagreed on 54% of IDs; the card refused it, and no anchor result was
  claimed. The price is the bound itself: 0 disagreements on 60 IDs still
  gives an upper bound of 0.074 on fdic_banks. At that bound and 30 lookups,
  20% partial damage was caught in 53% of designs and 20% late-window damage
  in 39%; on nces_ccd_wa (bound 0.226) in 28% each. In the 0.6.0 locked test,
  at the source's stated error, both were caught at least half the time on all
  three panels. Shuffled and renumbered keys were still caught in 99-100% of
  designs on both usable panels.
- **Stage 1 rejected no correct key and failed renumbered keys, with the same
  misses as before.** 0 of 1,601 key-correct cases on judgeable panels
  were rejected, and no undamaged panel. 8 of 9 positional rekeys were failed;
  the ninth, on eicu_demo_labs, read `inconclusive` (insufficient evidence).
  A within-period shuffle read `inconclusive` in 89 of 90 cases (one `warn`),
  as on the earlier held-out split; the anchor caught it in every design.
  Half-corrupted keys were accepted 88% of the time (criterion 4d); the damaged
  share was not estimated within ±0.05 (4b); and 0 of 60 cases with 10% damage
  on clean panels were flagged (6). Unsafe acceptance 0.372
  [0.271, 0.436] beside inconclusive 0.209; in the 0.6.0 locked test, on
  different panels, 0.139 beside 0.572.

Not registered, reported for completeness: under the `independent` rule the
same Stage 2 cells failed far more often (fdic_banks 0.740 and 0.654;
nces_ccd_wa 0.988 and 0.983), with clean false fails no higher than under the
robust rule (at most 8 / 2,000). G2 is defined on the robust rule, and this
does not change its result.

## What Paper 1 may claim from this study

- H1: on nine panels not used in development, the 0.7.0 domain packs warned no
  correct key.
- G1, on two of three panels: a correct key was not failed beyond the bound of
  a card measured on 60 random IDs, including a source that disagreed on 16.5%
  of IDs. On the third, the card was correctly reported unusable.
- Not H2: the packs did not lower unsafe acceptance. Descriptive only: on
  eICU the named pack's sex rule warned on 73 of 169 broken keys that Stage 1
  read `inconclusive`, and on no correct key.
- Not G2: at a card's measured bound, 30 lookups do not reach 50% power on 20%
  partial or late-window damage on any panel here. Power claims at budget 30
  stay at the shuffle and rekey level.
- G4 as before: Stage 1 alone is not a reliable detector of partial damage.
