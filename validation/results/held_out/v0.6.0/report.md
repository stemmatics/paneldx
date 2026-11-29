# Held-out evaluation, opened once under protocol 3.28.0

Run 2026-09-19 17:02 to 2026-09-20 14:06 CST (75,066 s, 7 workers), 2,716 cases:
six held-out panels and the registered external panel, publication profile
(200 shuffles, 199 permutations, seeds 0 to 9), identical corruption plan and
levels to the development split. Method: the 3.27.0 freeze as of commit
5f61f7d — the code loaded when the workers were spawned. **None of the 3.30.x
changes (merge-shaped duplicates, no-linkage verdict) were in this run**, and
the held-out split is not re-run for them: it was opened once, as planned.

`held_out_opened_at` in run.json is stamped when run.json is written, at the
end, not at the start. The start time above is from the process table.

Development and held-out numbers are in separate tables and are never pooled.

## Headline (Gate A on the held-out panels alone; `gate_a.md` has every line)

| Run | unsafe acceptance | inconclusive | false rejection |
|---|---|---|---|
| development, 13 panels (v0.6.0-publication) | 0.308 [0.197, 0.412] | 0.329 | 0 of 13 |
| **held-out, 7 panels (this run)** | **0.456 [0.424, 0.494]** | **0.160** | **0 of 7** |

Weighting: corruption procedure, then dataset, then family; bootstrap over
families. Unsafe acceptance is reason-aware: a `warn` whose reason is evidence
against the key counts as a flag.

Gate A on the held-out split: criteria 1, 2, 4c, 4d pass; 3, 4a, 4b, 5, 6 fail.
Criterion 3's one miss is the external panel, where the rekey left 2 entities
and the tool abstained (`insufficient_evidence`); all six held-out rekeys were
caught. Criterion 5 fails because acceptance barely moves with damage — the
same failure the development split showed.

## Per corruption, unsafe acceptance (pass or non-flag warn on a broken key)

*Corrected 2026-11-29.* As first written, the rows below counted every `warn` as
acceptance, although the headline above is reason-aware; the development
inconclusive rate was also given as 0.320, which is the v0.6.0-gateA figure
(the publication run's own `overall_summary.json` says 0.329). The rows are now
reason-aware, recomputed from each run's `cases.csv.gz` with
`paneldx.verify.DAMAGE_REASONS`. No verdict was recomputed. Rows that moved:
development merge 0.20 → 0.18, late window 0.45 → 0.33, partial 0.69 → 0.67,
split 0.71 → 0.67; held-out late window 0.65 → 0.54.

| Corruption | development | held-out | note |
|---|---|---|---|
| positional_rekey | 0.00 (13) | 0.00 (7) | fingerprint; caught everywhere it applied |
| within_period_shuffle | 0.01 (130) | 0.00 (70) | held-out: all 70 **abstained** (`no_within_entity_continuity`), none accepted; the 3.30.x no-linkage verdict was not in this run |
| entity_merge | 0.18 (390) | 0.33 (210) | the 1% level passes the 1% duplicate tolerance on 5 of 7 panels; fix 1 (3.30.1) postdates this run |
| late_window_damage | 0.33 (520) | 0.54 (182) | caught 0.07 / 0.47 / 0.50 / 0.10 at 10 / 20 / 50 / 100% (development 0.25 / 0.54 / 0.60 / 0.08); airfare (4 periods) and the external panel contribute nothing, as 3.28.0 predicted |
| partial_corruption | 0.67 (780) | 0.97 (375) | caught 0 to 2% at every level on both splits; development abstained on 30% of cases, held-out on almost none — a clean balanced panel with a partly wrong key reads `pass` |
| entity_split | 0.67 (390) | 1.00 (207) | no split detector shipped in either run |

Bracketed: number of cases.

## Per panel: caught / abstained / total, broken-key cases

| Panel | merge | split | late window | partial | rekey | shuffle |
|---|---|---|---|---|---|---|
| males (545 × 8) | 20/0/30 | 0/0/30 | 25/0/40 | 0/0/60 | 1/0/1 | 0/10/10 |
| usseatbelts (51 × 15) | 30/0/30 | 0/0/30 | 21/0/40 | 1/0/60 | 1/0/1 | 0/10/10 |
| municipalities (265 × 9) | 20/0/30 | 0/0/30 | 22/0/40 | 0/0/60 | 1/0/1 | 0/10/10 |
| airfare (1149 × 4) | 20/0/30 | 0/0/30 | 0/0/40 | 0/0/60 | 1/0/1 | 0/10/10 |
| jtrain (157 × 3) | 20/0/30 | 0/0/30 | — | 0/0/60 | 1/0/1 | 0/10/10 |
| murder (51 × 3) | 30/0/30 | 0/0/30 | — | 1/0/60 | 1/0/1 | 0/10/10 |
| mimic_iv_demo_omr, external (79 × 945) | 0/0/30 | 0/0/27 | 0/16/22 | 0/9/15 | 0/1/1 | 0/10/10 |

## Correct keys

Undamaged: males, usseatbelts, airfare, jtrain, murder `pass / supported`;
municipalities and the external panel `warn / persistence_only` (`not_verified`).
Under attrition, gaps and missing values (1,224 cases): 0 `fail`; 800 pass,
384 warn, 40 inconclusive. False rejection 0 of 7 panels, Wilson upper bound
0.354 on n = 7.

## Against the 3.28.0 predictions

- airfare, jtrain, murder fall under the six-period floor: no within-file
  reference, no contamination verdict; on a correct key they read pass or
  not_verified, never fail. **As predicted.** Their late-window and partial rows
  are all misses, for that reason.
- males, usseatbelts, municipalities clear both floors: late-window damage is
  caught at 20% and 50% on all three. **As predicted.**
- The external panel abstains widely (16 of 22 late-window, 9 of 15 partial).
  **As predicted.** It is also the run's cost: 423 s per case at 200 shuffles
  over 945 periods, about 90% of the 21 hours.
- Not predicted, and published as found: partial corruption from the first
  period is *accepted*, not merely undetected, on these panels — 0.97 unsafe
  against 0.67 on development. Persistence is strong on balanced academic
  panels, so a key that is 50% wrong still reads `pass / supported`. Nothing in
  the frozen method distinguishes that key from a correct one without an
  external anchor; the `verification` field says `not_verified` only where
  persistence was the sole support, and on these panels an invariant column
  usually lifts the key to `pass`.

## What this run does not show

It does not evaluate the 3.30.x method. On the shuffle row that method reads
`warn / no_linkage_information` on 9 of 9 development panels; here the frozen
method abstained on 70 of 70. On the merge row fix 1 catches the 1% level by
its shape on development; here 5 of 7 panels passed it. Those are development
results, and they stay in the development table.
