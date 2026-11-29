# Adversarial review of the Stage 2 fail test and verified bound (protocol 3.32.2)

An attempt to break the default fail test (`paneldx.active_anchor.fail_p_value`, robust rule) and
the verified bound (`_verified_bound`, divided by 1 − e) inside the stated model: per-ID false-alarm
probabilities averaging at most e, misses averaging at most e over the panel's mislinked IDs, IDs
independent of one another, and an AI that may know every ID's error probability. Written and run
2026-11-29; re-run for the record against release/0.6.0 at 35944c0 (paneldx/ = 85fc3ae).

| Script | What it does | Output |
|---|---|---|
| `failexact.py` | Exact worst case of P(fail) on a correct key over 13,728 configurations (N, e, q, alpha, vectors of p_i with values in {0, a, 1}); an omniscient AI is modelled by taking every "no" answer the source would give | `failexact.out.txt`: max P(fail)/alpha = **0.857** (N=60, e=0.2, q=0.05, alpha=0.05, all p_i = 0.2) |
| `verexact.py` | Exact worst case of P(false verified) at theta = verify_share over 27,020 configurations (fixed, random and mixed misses) | `verexact.out.txt`: max ratio = **0.292** |
| `vmc.py` | Vectorised Monte Carlo, 20,000 reps per configuration (1,932 fail and 1,920 verified configurations) | `vmc_fail.txt`, `vmc_ver.txt`: no configuration with a 99% Clopper-Pearson upper bound above alpha |
| `hoeff.py` | Checks `independent_trials_tail` (Hoeffding 1956, Theorem 4) against random probability vectors, and the supremum in the gap k in (ne, ne+1) where the code returns 1 | `hoeff.out.txt`: 0 violations; gap supremum about 0.58–0.60 (the code's 1 is safe, not tight) |
| `seed0.py` | Outside the model: correlated misses and false alarms, and the independent-errors test against an AI aligned with fixed disputes | `seed0.out.txt`: correlated misses 0.198 false verified, correlated false alarms 0.201 false fail (alpha 0.05); independent-errors rule with an aligned AI 0.848 false fail |

Run from the repository root: `PYTHONPATH=. python validation/results/experiments/adversarial_review_3.32.2/<script>.py`.
`hoeff.py` takes about 45 minutes on a loaded laptop; the others 3–6 minutes.
