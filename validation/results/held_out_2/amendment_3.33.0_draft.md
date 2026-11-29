## 3.33.0 — the locked final test, preregistered (2026-11-29, draft)

*Draft for the maintainer to insert into protocol.md and protocol.json. The
binding record is `validation/results/held_out_2/plan.json`, committed before
anything is run on these panels.*

The method is frozen at `paneldx/` as of 85fc3ae (release/0.6.0 through bb7f22f
merged; bb7f22f touches only protocol documents). The harness that runs this test
was added on `exp/locked-final-test`; `paneldx/` itself is unchanged
(`git diff 85fc3ae -- paneldx/` is empty). Since 85fc3ae the shipped anchor draws
a fresh random seed by default; the harness passes explicit, preregistered seeds
so the run is reproducible and its shards deterministic. The harness's fast
scorer passes `targeted=` as `estimate()` does, and is checked against it. This is step 4 of the research plan:
both stages of 0.6.0 run once on panels nobody in this project has used, and the
result is published as found.

**The split.** A new role, `held_out_2`, holds three panels, each with an
official second source from a different issuer:

| Panel | Family | Shape | Second source | Lookup | Stated e |
|---|---|---|---|---|---|
| `wdi_population` | `world_bank_wdi` | 217 economies x 33 years (1990-2022), balanced | UN WPP 2024, total population, estimates 1950-2023 | population, 5% relative | 0.05 |
| `imf_weo` | `imf_world_economic_outlook` | 197 economies x 45 years (1980-2024), unbalanced | UN WPP 2024 (same file) | population, 10% relative | 0.10 |
| `bea_state_income` | `bea_regional_accounts` | 51 states x 76 years (1950-2025), balanced | Census midyear state estimates (intercensal 1971-2019, Vintage 2025 for 2020-2025) | population, 3% relative | 0.05 |

The panels are built by `scripts/prepare_heldout2.py` from raw files whose
SHA-256 are recorded in the manifest. They are never fetched: the fetcher refuses
the role whatever flags it is given, no benchmark profile selects it,
`cases.py` refuses it outright, and only `locked_final.py --open-held-out-2` runs
on it, after checking every file of the data bundle against `bundle.json` and
the manifest.

**Substitutions.** `guns` (AER) was a candidate and is dropped: its murder rate
comes from the FBI UCR state series, as does the opened held-out `murder` panel,
and murder's years fall inside Guns'. That is the rule that dropped `fatalities`
against `usseatbelts`, and it is applied the same way. `fatalities` stays
excluded. `imf_weo` takes Guns' place; its panel was obtained headlessly from the
IMF DataMapper API rather than the JavaScript download page. All three are
recorded in `excluded_candidates`.

**Stage 1.** The corruption benchmark (`cases.py`) on the three panels with the
development profile v0.6.0-final used: seeds 0-9, 3 shuffles, every declared
level, the same per-case records, and the eight Gate A criteria from
`gate_a.py` on `held_out_2` alone. (3.28.0 used the publication profile; this
test uses the development profile so the result reads like for like with
v0.6.0-final. Stated, not hidden.)

**Stage 2.** The real-source anchor of 3.32.1/3.32.2 on the same panels: the
lookup rule R1/R2/R3 (R2's window starting at the ID's own first period, for the
unbalanced IMF panel), eleven cells (clean, rekey with valid-looking names,
shuffle, merge/split/partial_first/late_window at 10% and 20%), corruption seeds
0-9, four arms (none, paneldx suspicion, adversarial, aligned with the source's
clean-key disputes), budgets 10/20/30, 2,000 designs per cell, alpha 0.05,
verify_share 0.10, both fail rules, and every design drawn twice: directly with
`active_anchor.design`, and through `paneldx.anchor.draw_anchor`, so the shipped
rule (every lookup uniform when targeted lookups cannot reach a fail) is what is
scored.

**Decision gates (thresholds and predictions written before the run).**

- **G1 source error**: per panel, the lookup's false-alarm rate on the
  documented key is at most the stated e. Predicted to pass on all three. Where
  it fails, the anchor's guarantee is not claimed for that panel and G2 there is
  descriptive.
- **G2 validity**: on every G1-passing panel, the robust rule's clean-key false
  fail is at most 0.05 in every arm (aligned included), budget and path; a cell
  violates it only if its Wilson 95% lower bound exceeds 0.05. Predicted to pass
  everywhere. A violation is a defect in the shipped default and is reported as
  one. The independent rule is reported beside it and predicted to break in the
  aligned arm wherever the source disputes enough IDs.
- **G3 power** (decides which power claims may be made, not validity):
  (a) shuffle and rekey caught at least 95% of the time at budget 10 by uniform
  lookups; (b) 20% partial and late-window damage caught at least half the time
  at budget 30 through `draw_anchor`; (c) where `draw_anchor` falls back to
  uniform lookups, it detects no less than the direct AI design, to within 0.05.
  Predictions per panel are in the plan; (b) is predicted to fail on `imf_weo`,
  whose stated e of 0.10 is the price of its source.
- **C1 correlated errors** (reported, not gated): the clause and the periods of
  every clean-key dispute; disputes concentrated in one period (at least three
  IDs and half of all disputes) flag a common cause, against the fail test's
  assumption that IDs err independently. Predicted not flagged.
- **G4 Stage 1**: Gate A as the protocol defines it, on this split alone.
  Predicted not green.

**What happens next.** The run is executed once, on Kaggle, in the shard count
the plan states. Shard outputs are merged by `locked_final.py --merge`; the
merged result is published with its gates as computed, whatever they show. No
threshold, tolerance, crosswalk, stated error, cell, arm, seed or gate changes
after any result is seen. A bug found in the harness after the run is fixed and
the run repeated only if the bug changes which computation was performed (not
its outcome), and both the bug and the first run's numbers are published. If a
defect in `paneldx/` is found, this split is spent like the first: its results
become development results.

**Seen before this plan.** File shapes, column names, ID lists, missing-value
counts and SHA-256s; World Bank and IMF code lists; Census and WPP schemas and
categorical codes; and, by accident, a few values listed in the plan's
`seen_before_plan` (IMF population for Sudan, Afghanistan and Albania; three BEA
region aggregates). No panel value was compared with any second-source value.
