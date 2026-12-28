# What paneldx 0.7.1 would have said (sensitivity analysis, plan)

Written and committed on 2026-12-16, before any of the panels below was run
through 0.7.1. This is a **post hoc sensitivity analysis**, not a
preregistered study. The panels are spent and their 0.7.0 results are known.
The results registered for 0.7.0 stay as they are and stay the paper's
results. Nothing here may be reported as a held-out result of 0.7.1.

**Why.** An external review (2026-12-16) asked for a labelled sensitivity
analysis with the corrected version. Plan section 6, rule 6 of the prevalence
study allows it: "A bug found afterwards is fixed in a new, separately labelled
run, and both runs are reported." Amendment A2 had said that the affected
panels would not be re-run because they are spent. Amendment A3 records the
change of decision.

**What 0.7.1 changes in the key check** (`git diff` of `paneldx/keys.py` and
`paneldx/periods.py` between the two checkouts):

1. The label-order fingerprint gives `warn` instead of `fail`.
2. A time column of text dates that sorts out of time order is refused with
   `ValueError`.

Two other fixes (time zones in packs, the non-linear screen's constant target)
do not enter a key verdict without packs.

## Part 1: prevalence half A (207 eligible panels)

Arms, all through `scripts.prevalence.run_half.run_audit`, the registered
primary call, with the registered settings. The descriptive pack arm is left
out, as in A1's primary-only reading.

- **control**: the frozen 0.7.0 code, run again here. It must give the saved
  status and reason on every panel with a saved verdict. Any difference is
  reported and limits what the other arms can show.
- **shipped**: the 0.7.1 code. A refusal is counted as `refused`, its own
  category; it is not `fail` and not `inconclusive`.
- **parsed**: the 0.7.1 code on the panels `shipped` refuses and on the 17
  panels of `amendment_a2/text_periods.json`, with the time column replaced by
  `human_labelling.time_order`'s key (the rule fixed in A2). This is what a
  user who follows the error message would get. Every other panel keeps its
  `shipped` result.

Reported: verdict counts over 207 for the three arms, the list of panels whose
status or reason differs from 0.7.0, and Wilson 95% intervals for the fail
share. **Not recomputed:** the corrected prevalence. Its strata are the 0.7.0
verdicts the sample was drawn from, so a later version's verdicts do not enter
it, and its labels wait for the human review (A2).

Half B is not opened.

## Part 2: the two locked tests (12 panels)

In both locked tests every positional renumbering that failed did so by the
label-order fingerprint (8 of 9 on `held_out_3`, 3 of 3 on `held_out_2`), and
no other case did (saved `cases.csv.gz`). All 12 time columns are numbers, so
change 2 cannot act. The documented key and the positional renumbering of each
panel are re-run under both versions, with the saved settings (3 shuffles, the
default policy, no pack). The 0.7.0 arm must reproduce the saved status and
reason.

Reported: status and reason per panel and version, and the count of
renumberings that read `fail`, `warn` naming damage, or neither.

## Predictions

1. Control reproduces all saved verdicts of both parts.
2. `shipped` refuses the 17 A2 panels and no other.
3. In `parsed`, the 10 duplicate-cell fails stay `fail`. Of the other seven,
   at least four keep their status.
4. The one half-A panel failed by label order is no longer `fail`.
5. The half-A fail share moves by less than 2 points in `parsed`.
6. Of the 11 renumberings that 0.7.0 failed, most read `warn /
   positional_key_suspected` under 0.7.1; some may still fail on the other
   columns. No documented key fails.

Run by `scripts/sensitivity_071.py` in one private Kaggle job without internet
(`validation/kaggle/sensitivity_071/`), where the registered runs were made.
The job records the package versions it finds.

**Changed before any 0.7.1 verdict (2026-12-16).** This plan first named a
local macOS run. That run was stopped during the control arm, with no 0.7.1
case started, and its control outcomes were discarded.

**Status, 2026-12-16: not completed.** One Kaggle job was started at cdc443d.
Access to the account was lost while it ran, and no output was received. No
0.7.1 verdict on any of these panels has been seen, so the plan and its
predictions still stand for a later run elsewhere.

**Second attempt, 2026-12-16.** Run on the maintainer's Mac, from exports of
the same two commits (cdc443d for 0.7.0, 7057385 for 0.7.1), in an environment
with the half-A run's recorded package versions. Arms, reports and predictions
are unchanged. Written before the run was started.

**Completed 2026-12-16 17:40.** See `findings.md`.
