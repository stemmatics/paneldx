# The spent panels through 0.7.1: findings (post hoc)

Plan `plan.md`, committed before any 0.7.1 verdict; generated tables `results.md`.
Run on macOS on 2026-12-16 in two sittings (02:03-03:33, stopped by a shutdown,
and 16:50-17:40); finished cases were kept. The registered results remain those
of 0.7.0.

**Which 0.7.1 this is.** Added 2026-12-29, after the release. The run used the
development snapshot 7057385 (`paneldx/` SHA-256 `47e287ee…`), not the released
0.7.1 (`bb761b8a…`), and was not repeated on it. Between the two, `paneldx/`
changed only in the anchor test, the source-card module and the version number,
which these file-only verdicts do not use. "0.7.1" below, and "as shipped" in
`results.md`, mean that snapshot. Its code is public in `snapshots/` of
https://github.com/stemmatics/paneldx-paper1.

| Prediction | Outcome |
|---|---|
| 1. The control reproduces every saved verdict | met: 207 of 207 panels and 24 of 24 locked-test cases |
| 2. 0.7.1 refuses the 17 A2 panels and no other | **wrong**: it refuses 14 of them, and no other |
| 3. With dates converted, the 10 duplicate-cell fails stay; at least 4 of the other 7 keep their status | met: 10 stay; 4 of 7 keep it, and the 3 changes are an artefact (below) |
| 4. The panel failed by label order is no longer `fail` | met: `warn / positional_key_suspected` |
| 5. The half-A fail share moves by less than 2 points | met: 0.420 in the control, 0.430 with dates converted |
| 6. Most of the 11 failed renumberings become warnings; no documented key fails | met: all 11 read `warn / positional_key_suspected`, none fails; no documented key fails |

**The three ONS panels.** 0.7.1 does not refuse them, because their time column
mixes months, quarters and years (`2010 - Mar`, `2010 - Q1`, `2010`) and does not
read as dates. A2's conversion rule puts a quarter on its last month, so `Mar`
and `Q1` became one period and the cells looked duplicated. Placing the quarter
just after the month, all three read `pass / supported`, as they do on the
months alone (`mixed_periods.json`, `scripts/sensitivity_071_mixed_periods.py`;
made after the result was seen). So none of the seven verdicts that rested on
alphabetical order changes when the order is right, and the fail share would be
86 / 207 = 0.415.

**What it costs.** Without a declared invariant, a counter or lookups, 0.7.1
fails none of the 12 positional renumberings. It names the damage on 11 and
reads the twelfth `inconclusive`, as 0.7.0 did.
