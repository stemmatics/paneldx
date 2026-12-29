# Preregistration ledger, paneldx 0.6.0 and 0.7.0

paneldx is released as one commit per version, so the development commits that the protocol
(`validation/protocol/protocol.md`) and the reports cite are not on the public branch. This
ledger records, for every preregistered plan, the commit that first added it, when, the
SHA-256 of the plan as committed then, whether the released copy is byte-identical, and when
that experiment's first result file was committed. Anyone can check the released plan files
against the fingerprints below; the full development history is kept by the maintainer and is
available to reviewers and editors on request.

The code of four of those commits is public since 2026-12-29, in `snapshots/` of
https://github.com/stemmatics/paneldx-paper1: c65c4e9 (natural experiments), b7e32ce (E1),
b888870 (domain packs) and 7057385 (the 0.7.1 snapshot of the sensitivity analysis).
`snapshots/verify.py` there checks each against the digest its study recorded. The code of the
locked test `held_out_3` and of prevalence half A matches the tag v0.7.0. The archives appeared
after the results, so they show which code ran, not when a plan was written.

Generated from the repository history at release preparation (2026-11-30); the 0.7.0 rows were
added for that release.

## Plans before results

| Plan file | First committed | Date (+08:00) | SHA-256 then (prefix) | Released copy identical | First result file committed |
|---|---|---|---|---|---|
| `validation/results/experiments/anchor_distribution_3.31.0/plan.json` | 96ce292 | 2026-11-29 03:28 | `49df299ab3d69de8` | yes | 96ce292 (2026-11-29 03:28) |
| `validation/results/experiments/anchor_interval_3.31.2/plan.json` | 96ce292 | 2026-11-29 03:28 | `8fd85d7f69fc2fc0` | yes | 96ce292 (2026-11-29 03:28) |
| `validation/results/experiments/anchor_interval_revision_3.31.3/plan.json` | 96ce292 | 2026-11-29 03:28 | `d534dfea18334ed0` | yes | no result files committed |
| `validation/results/experiments/anchored_gate6_3.30.9/plan.json` | 96ce292 | 2026-11-29 03:28 | `3942bcc499e9e8c8` | yes | 96ce292 (2026-11-29 03:28) |
| `validation/results/experiments/e1/plan.json` | 434a4f5 | 2026-11-29 16:53 | `7d49b99aedf826ae` | no: amended before the run (see below); now `5a90342e7a658c75` | 04bfa10 (2026-12-01 01:56) |
| `validation/results/experiments/real_source_anchor/plan.json` | 56ebaa7 | 2026-11-29 03:54 | `c85d38f89f420562` | yes | 6d5050a (2026-11-29 04:21) |
| `validation/results/experiments/transfer_split_3.31.1/plan.json` | 96ce292 | 2026-11-29 03:28 | `ffdb4068ad643109` | yes | 96ce292 (2026-11-29 03:28) |
| `validation/results/held_out_2/plan.json` | 24823c8 | 2026-11-29 14:13 | `3b8d97386c99d36e` | yes | ec1ed8f (2026-11-29 14:44) |
| `validation/prevalence/plan_draft.md` (half-A freeze) | 8a92e01 | 2026-12-08 20:57 | `b3204835adf5b529` | — | b8a0833 (2026-12-09) |
| `validation/prevalence/freeze_A.json` | c65c4e9 | 2026-12-08 20:58 | `7470c21a744c08b2` | — | b8a0833 (2026-12-09) |
| `validation/natural/freeze.json` | c65c4e9 | 2026-12-08 20:58 | `ade438ec4fa333eb` | — | c886f0c (2026-12-08) |
| `validation/held_out_3/plan.json` (frozen with `freeze.json` at 53ab260, refrozen for 3.35.1 at 488450f) | 51dc59b | 2026-12-08 23:17 | `8a882424bb624741` | yes | e6ea797 (2026-12-10) |

**Read with care.** The five `3.30.9` and `3.31.x` development experiments were written in
September and committed only on 2026-11-29 (96ce292), together with their results, when an
uncommitted working tree was saved. For them the repository cannot show that the plan came
first. They are development experiments; no claim in the documentation or the paper rests on
them. The real-source test (3.32.1) and the locked final test (3.33.0) are the preregistered
evaluations, and for both the plan was committed before any result file.

**E1 (0.7.0).** The plan was committed at 434a4f5 and amended twice before any E1
computation: 9b891a2 (17:10) recorded the runner's code SHA-256, and b868b64 (23:40)
recorded the corrected runner b7e32ce and the deviation that forced it. The commits were
rebased onto release/0.7.0; on the development branch they are 702eaa0, 17b448b and
a1e520f, with byte-identical plan files. The one run started on Kaggle between 23:43 and
23:45 (+08:00), after a1e520f, under the code SHA-256 the plan records for b7e32ce. The
first result files (`validation/results/experiments/e1/run/`, with `provenance.json`) were
committed at 04bfa10.

## Commits cited in the protocol

| Commit | Date (+08:00) | Subject |
|---|---|---|
| 12c1885 | 2026-09-19 14:04 | Score the transition experiment's eight gates by code, not by reading a table |
| 24823c8 | 2026-11-29 14:13 | Preregister the locked final test (3.33.0): panels, sources, cells, gates, predictions |
| 2fde26a | 2026-09-06 05:32 | result: Gate A development run, four of five criteria met |
| 3390d97 | 2026-11-29 13:04 | Re-score the real-source anchor test under the corrected fail rule |
| 35944c0 | 2026-11-29 15:56 | Re-run the anchor simulation and real-source test under the frozen rule (85fc3ae) |
| 3b85eab | 2026-11-29 13:09 | Draw every lookup uniformly when targeted lookups cannot reach a fail |
| 40436be | 2026-09-09 22:56 | Review mode was showing the wrong entities, or none. Fix, then the harness |
| 56ebaa7 | 2026-11-29 03:54 | Preregister the real-source anchor test (plan before any lookup is run) |
| 5f61f7d | 2026-09-19 16:59 | The publication profile: 200 shuffles, 151 minutes, identical to the 3-shuffle run |
| 6d4dcc7 | 2026-11-29 03:52 | Correct two reports, stamp the held-out opening, split the anchor simulation |
| 730cb7a | 2026-11-29 12:53 | The anchor's fail test holds for a source wrong on fixed IDs |
| 809862e | 2026-11-29 16:45 | The adversarial review of the fail test and verified bound, scripts and outputs |
| 85fc3ae | 2026-11-29 13:56 | A fresh random seed for every anchor draw, and no Bonferroni factor without targeting |
| 899bf59 | 2026-11-29 14:18 | Kaggle shard launcher: find the mounted datasets wherever Kaggle puts them |
| a223fdc | 2026-11-29 13:09 | Anchor simulation results under both fail rules, run on Kaggle |
| bb7f22f | 2026-11-29 13:57 | Stamp protocol 3.32.2 on the protocol document, manifest and experiment spec |
| bf5d47a | 2026-11-29 03:29 | Merge the AI-targeted anchor (Stage 2) into release/0.6.0 |
| c724bd2 | 2026-09-09 01:57 | Like-for-like denominators, and the anchored estimate that 4b was never given |
