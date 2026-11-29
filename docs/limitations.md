# Limitations

`paneldx` is a heuristic diagnostic. It reports whether the available evidence
supports, contradicts, or cannot evaluate a proposed panel structure. It never
establishes that a key is correct.

## Damage present from the first period is not detected without help

This is the limitation to read first, because it is the one a user is most
likely to have and the one the tool is least able to see.

Every check paneldx runs compares an entity with its own past. A key that was
already wrong when the file began agrees with itself: the wrong rows follow the
wrong rows, consistently, forever. The tool sees a stable entity and says
nothing contradicted it.

How much of that is recoverable from the file alone was measured, three ways,
each preregistered with its threshold before it ran:

| experiment | what it asked | result |
|---|---|---|
| upper bound (protocol 3.20) | with the correct answer handed over free and no search, does the true linkage separate from the damaged one? | at 10% damage, **0 of 13 panels**; at 50%, 8 of 13; at 100%, 13 of 13 |
| adaptive-tail oracle (3.21, 3.22) | the same, letting the statistic choose its own tail and paying for the choice | 6 of 13 at 10%, 8 of 13 at 20% — and the customer-shaped panel at **neither** |
| transition-level detector (3.26) | score every transition separately and fit a stranger/genuine mixture | **failed 2 of 8 gates**: AUROC 0.62–0.65 on the customer-shaped panel against a bar of 0.75, and 18% of clean transitions called wrong against 5% |

The conclusion recorded in the protocol: **the current continuity-based method
cannot provide universal unanchored detection of day-one damage across the
tested panel types.** The transition detector found a real signal on balanced
panels — AUROC 0.96–0.99 on emplUK, gasoline and produc, 0.86–0.91 on beijing
and grunfeld — and on electricity at 0.91, and did not on retail.
That is a finding about what the file contains under its columns, not a
threshold to move. It says nothing about what a different algorithm might do.

### What the tool says instead of "fine"

A key that nothing contradicted is reported as **`not verified`**, with the
sentence *"no contradiction was found, but nothing here can rule out damage
that was present from the first period."* It is never called fine, valid,
correct or verified unless something independent was checked against. The
`status` field keeps its four values so existing callers are unaffected; the
new `verification` field and the headline carry the distinction.

The only sources that count as independent are entities a person has confirmed
(whole histories, at least twenty that contribute scores), a stored level
previously marked trusted (no store exists yet), and anchor lookups in the
system that issued the IDs. **The within-file split does not count**: no rise
between an early and a late window means "no deterioration detected", never
"key verified", because the measurements above show it cannot see damage that
was there before the file started.

### What human review can and cannot do

Review mode asks a person about pairs of rows. Its value was measured end to
end, with the tool choosing the questions and ground truth answering them
(protocol 3.24–3.25):

- **Pair review is safe.** Zero false rejections on clean files; the clean
  warn share is 15.4% before review and 15.4% after.
- **A confirmed pair covers those two rows only.** A `same` answer never clears
  the entity's whole history — periods one and two can match while period
  twenty onward is mislinked. Only a **confirmed history**, from an external
  source, may hold an entity in the real component or feed a reference.
- **A `different` pair is a warning from human review**, reason
  `reviewed_pair_mismatch`. It is not a structural contradiction, and the
  report says so. A `different` history from a trusted source is a
  contradiction and fails.
- **Pair answers do not teach the model.** Additional model detection after
  review is **0.0%**, by design and as measured. What review buys is **direct
  human discovery**: on damaged files the model missed, a person looking at
  twenty tool-chosen pairs found a broken one **54%** of the time — 87%
  excluding entity splits, which no transition can reveal. The two numbers are
  always reported apart, so a human finding a broken pair is never mistaken for
  the algorithm learning something.
- Review can now start even when nothing was flagged. Questions come from
  flagged entities first, then the least convincing transitions anywhere in the
  panel, then a small random share. Ranked questions find damage at 9%,
  random ones at 4.6%, the model's own flags at 55%. These three are rates per
  question asked at the 20-pair budget, with the questions asked on clean files
  in the denominator (`validation/results/experiments/review-workflow-2/`);
  the 54% and 87% above are per damaged file the model missed.

### The panel where everything fails

`online_retail_ii` is the one customer-shaped panel in the benchmark — 5,878
customers, 37.8% of them present from one month to the next. Eleven of the
other twelve panels are balanced academic data at 100% recurrence, where nobody
joins or leaves. Retail failed the within-file reference, both oracles and the
transition detector. Until the benchmark holds several such panels, no claim
about customer data here rests on more than one file. That is deferred to 0.7.0
and recorded as the most consequential deferral.

### Scale is tested, and it is sampled

The tool ran on 41,437,378 rows in 147 seconds at 7.9 GB. The duplicate,
missing-key and fingerprint checks saw every row. The persistence, contamination
and reference measurements saw **540 of 140,256 periods — 0.48% of the rows** —
and would see a sample of the same size in a file of any larger size. "Tested
on 41 million rows on a laptop" is true; "judged 41 million rows" is not. The
build needs 8.8 GB and the run 7.9 GB, and neither is sampled down.

## Anchor lookups: conditional error bounds

Anchor lookups are the remedy for the blind spot above, and their error bounds
are exact only under conditions nothing in paneldx can check:

> A correct key fails at most alpha of the time **if the source errs at most
> e**, and a key verified below 10% mislinked is wrong about that at most alpha
> of the time **if the source misses damage at most e**.

What the "if" requires (protocol 3.32.2): each ID's chance of a false alarm
averages at most e over the panel's IDs; each mislinked ID's chance of a miss
averages at most e over *this panel's* mislinked IDs; and **IDs err
independently of one another**. A register wrong on particular IDs every time is
inside the model, and so is an AI (whatever supplied the suspicion scores that
chose half the lookups) that knows which IDs those are. An
independent adversarial review searched 13,728 fail and 27,020 verified
configurations exactly, plus 3,852 more by Monte Carlo, and found no violation
inside the model (worst false fail 0.86α, worst false verified 0.29α).

**Outside the model, the bounds do not hold.**

- **Correlated errors.** If every lookup said `different` together with
  probability e, a correct key would fail with probability e, whatever alpha
  says. Definitional differences behave like this: the World Bank's population
  series disagreed with the UN's for the same economies year after year (the
  locked final test flagged it, C1).
- **A source worse than stated.** In the locked final test (3.33.1) the
  stated e came from documentation, and two of three sources exceeded it: UN
  population against the World Bank on 17 of 217 economies (0.078, stated
  0.05), against the IMF on 42 of 197 (0.213, stated 0.10). The default rule
  then wrongly failed the correct key up to 7% (WDI) and 45% (IMF) of the time.
  Where the source was as good as stated (Census against BEA, 0 of 51), a
  correct key was wrongly failed in none of 24 cells, including an AI aimed at
  the source's disputes. Hence the instruction in
  [how it works](how-it-works.md#measure-your-source-first): **measure e on IDs
  whose key you trust, and use its upper confidence bound.**
- **`--independent-errors`** assumes more: that the source's errors do not
  depend on which IDs are asked. An AI aligned with fixed disputes breaks it:
  a correct key failed 96–100% of the time in simulation, 64% on a real source
  below its stated error, and 100% in the locked final test where the source
  disputed many IDs.

**The bound costs power.** Under the default rule the AI's lookups count
only once all `different` answers exceed what a source wrong on e of *all* IDs
could give: at e = 0.05, 7 on a 50-ID panel and 12 on a 125-ID one. On state
panels of 46–48 IDs, 10% partial or late-window damage was found 1–10% of the
time with the AI at budget 10, against 80–100% under the old rule; uniform
lookups found it 7–24% of the time. Gross damage is still found: shuffled and
renumbered keys were caught 97–100% of the time by 10 uniform lookups on every
real source tested (65–94% when the AI chose half of them). A small e
restores power: at a stated e = 0.01 (exploratory, on two sources that disputed
nothing) 10% damage was found 70–100% of the time at budget 10 with the AI
choosing half the lookups, 25–27% by uniform lookups alone. A smaller e has to
be measured, not assumed.

## What has been measured out of sample

Every rate in this section is a rate for planted corruptions on particular
public panels, read under protocol rules fixed before the run. None is an
accuracy figure for an arbitrary user's data, and none may be quoted as one.

**Held-out split** (protocol 3.28.0 → 3.30.4). `males`, `usseatbelts`,
`municipalities`, `airfare`, `jtrain`, `murder` and the external MIMIC-IV demo
panel, opened once on 2026-09-19 under the frozen 3.27.0 method, publication
profile (200 shuffles), 2,716 cases.

| Run | unsafe acceptance | inconclusive | false rejection |
|---|---|---|---|
| development, 13 panels (`v0.6.0-publication`) | 0.308 [0.197, 0.412] | 0.329 | 0 of 13 |
| **held-out, 7 panels** | **0.456 [0.424, 0.494]** | **0.160** | **0 of 7** |

Worse than development on merge, late-window, partial corruption and split. The
finding not predicted: on these balanced panels a key that is partly wrong from
the first period is accepted, often as `pass / supported` (partial corruption
accepted 0.97 of the time against 0.67 on development), because an invariant
column corroborates persistence. Gate A on the held-out split: criteria 1, 2, 4c
and 4d pass; 3, 4a, 4b, 5 and 6 fail. The 3.30.x corrections were not in this
run and the split is not re-run for them. Report:
`validation/results/held_out/v0.6.0/report.md`.

**Locked final test** (3.33.0 → 3.33.1). A second held-out split,
`held_out_2`: World Bank WDI population, IMF World Economic Outlook and BEA
state income, each with an official second source, run once on 2026-11-29 with
the method at 85fc3ae.

- Stage 1, the file alone (development profile): 0 of 568 key-correct cases
  rejected, every rekey caught (3 of 3), unsafe acceptance 0.139 beside
  inconclusive 0.572. Gate A not green, as predicted (2, 3, 4a, 4c pass; 1, 4b,
  4d, 5, 6 fail). A fully shuffled key read `inconclusive`, not `fail`.
- Stage 2, anchor lookups against the second source: see the section above.
  Where the source met its stated error no correct key was wrongly failed in any
  cell; where it did not, the bound was not claimed. Shuffled and renumbered
  keys were caught 99–100% of the time with 10 lookups on all three panels; 20%
  partial and late-window damage at least half the time at budget 30 on all
  three.

Report: `validation/results/held_out_2/v0.6.0/report.md`. Both held-out splits
are now spent: their results stand as recorded, and no later version may be
tuned on them and report them as held out.

## Existing tools, on the same cases

Protocol 3.29.0 preregistered a comparison with Great Expectations, pandera and
deepchecks before it ran: the thirteen development panels, every corruption,
seed 0, each tool in its strongest reasonable configuration, A seeing only the
file and B also given the clean panel (more than unanchored paneldx gets). Any
failing check counts as a flag. Share of panels flagged
(`validation/results/baselines/v0.6.0-after/comparison.md`):

| Corruption | deepchecks A / B | Great Expectations A / B | pandera A / B | paneldx claims damage |
|---|---|---|---|---|
| none (clean) | 62% / 100% | 0% / 0% | 0% / 0% | **0%** |
| positional rekey | 62% / 100% | 0% / 0% | 0% / 0% | **100%** |
| within-period shuffle | 62% / 69% | 0% / 0% | 0% / 0% | 69%\* |
| partial corruption | 62% / 100% | 0% / 0% | 0% / 0% | **0%** |
| late-window damage | 62% / 100% | 0% / 0% | 0% / 0% | 54% |
| entity merge | 62% / 100% | 100% / 100% | 100% / 100% | 100% |
| entity split | 85% / 100% | 0% / 0% | 0% / 54% | 8% |
| duplicate entity-periods | 62% / 100% | 100% / 100% | 100% / 100% | 100% |

Read the clean row first: deepchecks flags the undamaged file on 62% of panels
(100% in setting B), so its flags elsewhere cannot be credited as detection.
Great Expectations and pandera never flag a clean file and catch exactly what a
uniqueness check catches (pandera B's 54% on entity splits is a dtype artefact
of how the benchmark writes split labels, not a detected split). On the four
modifications that leave the key correct (missing keys, missing periods, gaps,
attrition), paneldx claimed damage once, on 1 of 13 attrition panels. Partial
corruption from the first period is caught by nobody, paneldx included; that is
the blind spot of the first section, and anchor lookups are its remedy.

\* The paneldx column is the recorded `v0.6.0-final` run under 3.30.8, when a
fully shuffled key read `warn / no_linkage_information`. Since 3.30.9 that is
`inconclusive`: not a damage claim, but still exit code 2, so a pipeline stops
on it.

## What the development benchmark shows, and what it is not

`python -m validation.harness.cases --profile development` runs 5,044 cases:
thirteen panels, thirteen corruption procedures, ten seeds, and the documented
key of each panel uncorrupted. Every case that claims to break a key is checked
to have changed rows; levels a panel cannot express are recorded and excluded.
`--profile publication` is the same with 200 shuffles on the discovery null.
The full output is in [`validation/results/`](../validation/results/), failures
included.

**These are development results.** The rules and thresholds were written with
these panels in view, so agreement with them is expected and proves little. The
out-of-sample results are in the section above.

| Run (method) | unsafe acceptance | inconclusive | false rejection, undamaged panels |
|---|---|---|---|
| `v0.6.0-publication` (3.27.0, 200 shuffles) | 0.308 [0.197, 0.412] | 0.329 | 0 of 13 |
| `v0.6.0-final` (3.30.7, re-scored under 3.30.8) | 0.287 [0.181, 0.385] | 0.280 | 0 of 13 |

Unsafe acceptance weights each corruption procedure equally within a dataset,
then datasets and families, with a bootstrap over families, and is
reason-aware: a `warn` whose reason names damage is a flag. Beside it, 13 of
1,634 key-correct cases on judgeable panels were rejected, all on
`online_retail_ii`. Gate A is not green in either run: in `v0.6.0-final`
criteria 1, 2, 3 and 4c pass, and 4a, 4b, 4d, 5 and 6 fail (`gate_a.md` beside
each run). The method that ships also carries the 3.30.9 and 3.30.10
corrections (a shuffled key reads `inconclusive` rather than `warn`; confirmed
references need twenty scored histories); no full development run was recorded
after them, and the locked final test above is the run of the shipped method.

### History: 0.4.0 to 0.5.0

The table below is the 0.5.0 benchmark (ten panels, 3,480 cases,
`n_shuffles = 3`), kept as the record of what changed when `fail` began to mean
a contradiction. Read it as history; it does not describe 0.6.0.

| Measure | 0.4.0 | 0.5.0 |
|---|---|---|
| Documented keys reported `fail` | 4 of 10 | 0 of 10 |
| Correct keys with degraded evidence reported `fail` | 741 of 1,827 | 0 of 1,827 |
| Duplicate entity-period cells above tolerance detected | 320 of 320 | 320 of 320 |
| Broken keys accepted as `pass` or `warn` | 13.3% | 12.9% |
| **Procedure-weighted inconclusive rate** | **25.6%** | **69.9%** |

Read the last two rows together. Acceptance of broken keys barely moved; what
changed is that the procedure-weighted inconclusive rate increased from 25.6%
to 69.9%. A diagnostic can drive its error rate to zero by declining to answer,
so that rate is published beside the error rates, under the same weighting and
with the same interval — 0.53 to 0.87 over ten families.

It is not a raw share of cases. Weighting every case equally, 2,139 of 3,457
scored cases are `inconclusive`, or 61.9%. The two differ because procedures
declare different numbers of levels, and the weighted figure is the one the
protocol defines.

Both rates average each corruption procedure within a dataset before averaging
datasets and families. Weighting cases equally instead gives 15.8% acceptance,
which mostly reflects that `partial_corruption` declares six levels and
`positional_rekey` declares one. Both are recorded; only the first is a rate.

It is also not one number:

| Corruption procedure | Runs | Accepted |
|---|---:|---:|
| `within_period_shuffle` | 100 | 0.0% |
| `entity_merge` | 300 | 10.0% |
| `positional_rekey` | 10 | 10.0% |
| `partial_corruption` | 600 | 14.3% |
| `entity_split` | 300 | 30.0% |

Splitting one entity into two is the weakest case, and it is the one a
re-identification pass produces. Both halves keep a coherent history, so the
panel still looks well keyed; what is lost is that they are the same entity.

Most of the acceptance comes from the smallest corruptions — merging 1% of
entities, shuffling 1% of labels — which leave a panel's evidence almost
intact. A diagnostic that caught those would also reject correct keys.

[`validation/results/development/v0.5.0/comparison.md`](../validation/results/development/v0.5.0/comparison.md)
records what changed against 0.4.0 on the same 3,480 cases: 741 false
rejections of correct keys became zero, four documented keys stopped being
rejected, and acceptance of broken keys fell from 219 cases to 207. 1,313
verdicts changed in all, every one of them `fail` or `warn` becoming
`inconclusive`.

## Thresholds are provisional

Every verdict depends on the values in `paneldx.policy`:

| Policy field | Default | Used for |
|---|---|---|
| `invariant_violation_rate` | 0.02 | share of entities allowed to vary in an "invariant" column |
| `monotone_violation_rate` | 0.05 | share of within-entity steps allowed to decrease in a "counter" |
| `duplicate_cell_rate` | 0.01 | share of entity-period cells with more than one row before the key is invalid |
| `alpha` | 0.05 | adjusted p a column must reach to support the key |
| `pass_supported_fraction` | 0.40 | share of usable columns supporting for `pass` |
| `pass_minimum_supported_columns` | 2 | supporting columns required for `pass`, whatever the share |
| `warn_supported_fraction` | 0.15 | share of usable columns supporting for `warn` |
| `minimum_usable_columns` | 3 | below this the key is `inconclusive` whatever it explains |
| `minimum_entities` | 20 | below this every key check is `inconclusive` |
| `sample_cells` | 200,000 | entity-period cells the measurement runs on |
| `sample_entities` | 5,000 | most entities measured, whatever the budget buys |
| `sample_minimum_periods` | 30 | fewest periods per entity, however tight the budget |
| `contamination_rise_warn` | 0.10 | rise above a reference that flags (`warn`), or rejects when its lower bound clears it (`fail`) |
| `stranger_persistence_margin` | 0.50 | flagged entities below this share of the panel's persistence count as strangers |
| `linkage_alternatives` | 20 | alternatives each transition is compared with in the no-linkage test |
| `merge_entities` / `merge_periods` | 2 / 3 | merge-shaped entities, and conflicting periods each, that fail a key |
| `deterministic_r2` / `reconstructible_r2` | 0.99 / 0.90 | leakage `fail` / `warn` |
| `strong_persistence_r2` / `moderate_persistence_r2` | 0.95 / 0.70 | baseline `warn` levels |

The anchor's settings are not policy fields: `source_error` (default 0.05, and
it should be measured; see above), alpha 0.05 and the 10% verified claim are
chosen per draw and recorded in the design.

**One of these was calibrated, and one derived.** `stranger_persistence_margin`
was fitted on the calibration split under a grid frozen before the run
(`calibration_grid_0.6.0b.json`; unsafe acceptance 0.705 at 0, 0.471 at 0.5, no
false rejection at any setting). `contamination_rise_warn` was derived from
clean panels alone, written down before damaged results were consulted
(protocol 3.16.0): the largest clean rise plus the width of the clean band. The
rest were chosen while developing the rules. `fail_contaminated_low`,
`warn_contaminated_fraction`, `warn_contaminated_low`,
`fail_discontinuous_share` and `warn_discontinuous_share` are still on the
policy so the frozen grids name real fields, but no verdict reads them.

Through 0.5.x one threshold was calibrated:
`minimum_null_gap`, fitted on the calibration split over the 81-point grid
frozen in
[`validation/protocol/calibration_grid.json`](../validation/protocol/calibration_grid.json).
It was a crude stand-in for asking whether a column beats the shuffled
reference, and 0.6.0 removed it because `alpha` now asks that of every column
directly, with a permutation test. The 0.5.0 calibration is kept as a record of
what was decided then — see
[`validation/results/calibration/v0.5.0/calibration.json`](../validation/results/calibration/v0.5.0/calibration.json)
— and is marked superseded in the protocol rather than deleted. It cannot be
re-run against 0.6.0: one of its four axes no longer exists, and evidence now
counts persistence as well as invariants, so the quantity being measured is not
the same one.

Every threshold above was chosen while developing the rules on synthetic
panels. Treat a verdict near one of them as a prompt to look, not as a
decision.

### What the public panels show

`tests/validation` runs the documented key of seven public panels through
`validate_key` and records what the tool reports. The datasets are described in
[`validation/manifests/datasets.json`](../validation/manifests/datasets.json); the recorded
verdicts are in `tests/validation/expected_results.json`, and they are
regression expectations, not scientific truth.

**These panels are development data, not external validation.** Earlier
versions of this page called the first four external. That was wrong: all of
them were in use while the rules and thresholds were developed, so agreement is
expected and proves little, and disagreement is the more informative half. They
are here to make a change in behaviour visible, not to score the tool.

As of this version (the first four, and the three registered in 3.8.0):

- **Grunfeld** (10 firms), **Gasoline** (18 countries) and **Beijing** (12
  stations): `inconclusive`. All sit below the 20-entity minimum. Many classic
  econometrics panels do.
- **EmplUK** (140 firms) and **Produc** (48 US states): `pass`. Persistence
  reads the ordinary columns, and an invariant (`sector`, `region`) is among
  them. Produc was a false rejection under 0.4.0 and an honest abstention under
  0.5.x, when only the one invariant column counted.
- **ElectricityLoadDiagrams**: `warn / persistence_only`, supported by
  persistence alone and so `not_verified`.
- **Online Retail II**: recorded as `warn / partial_discontinuity` under 0.5.0
  expectations, and now `pass`: the within-file reference was fixed to compare
  the same customers in both halves. The test marks the old expectation as
  superseded, strictly, until it is re-baselined deliberately.

None of these is `verified`: nothing independent was checked. Produc
illustrates what persistence changed. Through 0.5.x a panel whose columns are
all genuinely time-varying offered little for the key to explain, and a correct
key could score like a broken one. Persistence evidence removes that for
panels with enough entities; it does not remove the blind spot for damage
present from the first period.

### Sensitivity

[threshold-selection.md](threshold-selection.md) is generated by
`scripts/threshold_sensitivity.py` and shows how each panel's verdict moves as
one threshold at a time is varied. Every case in it is development data, so it
is a sensitivity record and not a calibration.

## What a big panel is cut down to

The structural checks — duplicate entity-period cells, missing keys, missing
periods — always see every row. A duplicate anywhere is a contradiction, and a
sample cannot rule one out.

The statistical work runs on a budget of **200,000 entity-period cells**, spent
on both axes. Entities first, capped at 5,000; then whatever periods the rest of
the budget buys, never fewer than 30 per entity. A panel already inside the
budget is measured whole, which is every panel in the benchmark today.

Both axes, because a panel is big in two independent ways and capping only one
leaves half the shapes unhandled:

| Shape | Example | Measured on |
|---|---|---|
| few entities, few periods | 10 firms × 20 years | everything |
| many entities, few periods | 5,878 customers × 25 months | everything (147k cells) |
| few entities, many periods | 370 meters × 35,064 quarter-hours | 370 × 540, in 20 windows of 27 |
| many entities, many periods | 50,000 meters × 8,760 hours | 5,000 × 40 |

Two rows count as a step only when they are **one position apart on the period
axis**. A larger difference is a gap — a hole in an unbalanced panel, or the
space between two windows — and a gap is missing time rather than a small
change. Until protocol 3.11.0 the rule asked only for the same entity in a
different period, so both kinds of gap were counted as single steps and
persistence read up to 0.23 low, always downward.

**Periods are taken as consecutive blocks, never scattered.** Persistence
compares a value with the same entity's previous value, so a scattered cut
would manufacture gaps and destroy the thing being measured. The windows are
spread evenly so a change halfway through the record still lands inside one,
and the report names the first and last period of each, so the same answer can
be reproduced.

What this does **not** establish is that a sampled answer equals the whole-panel
answer on every panel. It is asserted on synthetic panels — the same panel
measured whole, at a fifth of the budget and at a twentieth, agreeing on
verdict, reason and estimate to within 0.05; and persistence itself agreeing to
within 0.02 at a tight budget, and to 0.002 at a realistic one. No benchmark
panel is large enough to exercise the cut, because none has yet needed it.

## What the permutation test does and does not control

Persistence evidence is a permutation test: each column's within-entity
behaviour is compared against the same column with entity labels shuffled
inside each period, over 199 draws, and the resulting p-values are corrected
across the panel's columns with Benjamini-Hochberg. That controls the false
discovery rate among the columns *called supporting*. It does not give the
verdict an error rate: the verdict comes from thresholds on the supported
fraction, and those are developed values, not calibrated ones.

The invariant and counter checks are still the older heuristic. They use two or
three shuffles as a sanity reference, with no p-value and no controlled error
rate, because a declared invariant that breaks is a contradiction that needs no
test and a discovered one is only ever positive evidence.

## Partial key corruption: what is measured, and what is not

A key with a fraction of its labels wrong still carries most of its linkage. The
panel-level shuffled reference asks whether *any* linkage exists, and a
half-corrupted key answers yes decisively. Measured over 3,480 benchmark cases,
persistence accepted 70% of `partial_corruption` cases at **every** level from
1% to 50% — the same counts at each level, so the verdict did not move with the
damage at all.

The answer is an **estimate**, not a threshold: the share of entities linked to
the wrong rows, with a 95% interval. One component of the mixture is known
rather than fitted — a stranger has exactly the score distribution the shuffled
labels produce — so the only questions left are how much of the panel is drawn
from it and how much tighter the rest sits. Measured on the ten 0.5.x
development panels, seed 0:

| panel | clean | 10% planted | 50% planted |
|---|---|---|---|
| emplUK | 0.00 [0.00–0.00] | 0.09 [0.05–0.14] | 0.51 [0.44–0.61] |
| produc | 0.00 [0.00–0.00] | 0.02 [0.00–0.06] | 0.50 [0.36–0.59] |
| cigar | 0.00 [0.00–0.00] | 0.11 [0.03–0.20] | 0.50 [0.38–0.63] |
| snmesp | 0.02 [0.01–0.03] | 0.12 [0.10–0.15] | 0.53 [0.48–0.56] |
| sumhes | 0.00 [0.00–0.00] | 0.10 [0.06–0.14] | 0.50 [0.40–0.58] |
| crime | 0.26 [0.17–0.36] | 0.33 [0.22–0.43] | 0.62 [0.51–0.72] |
| laborsupply | 0.26 [0.22–0.29] | 0.34 [0.30–0.38] | 0.64 [0.60–0.68] |
| gasoline | 0.00 [0.00–0.00] | 0.00 [0.00–0.00] | 0.44 [0.22–0.70] |
| grunfeld | 0.10 [0.00–0.35] | 0.10 [0.00–0.35] | 0.60 [0.30–0.90] |
| parity | 0.06 [0.00–0.21] | 0.06 [0.00–0.21] | 0.44 [0.18–0.66] |

On synthetic panels with planted corruption the estimate sits within 0.05 of
the planted level at 0, 10, 30 and 50% on three seeds, and the interval covers
it. The rest of the table:

- **`crime` and `laborsupply` read 0.26 on a completely correct key.** These
  panels hold genuinely restless entities. The estimate is not wrong about the
  step sizes; what it cannot know from step sizes alone is *why* they are
  large. This is the floor a heterogeneous panel has, and it is why the verdict
  needs a second condition (below), and why human review exists.
- **`gasoline` is blind at 10%** (18 countries, national aggregates), and
  `grunfeld` and `parity` are too small for the interval to say anything.
- **A two-scale real component was tried and rejected.** It lowered `crime`'s
  floor from 0.26 to 0.23 and `laborsupply`'s from 0.26 to 0.25, and at 50%
  corruption it absorbed the strangers into the second real component: `cigar`
  fell from 0.50 to 0.00 and `snmesp` from 0.53 to 0.10.

### A false flag on a retail panel (before the rise rule)

*This happened under the absolute contamination rule that 3.16.0 replaced. With
the rise rule, restricted to customers present in both halves, the same correct
key now reads `pass`. It stays here because the reason it happened still
applies to any customer-shaped panel.*

The first run on UCI Online Retail II — 5,878 customers by month, the customer
case this tool is pitched at, with a documented correct key — came back
`warn`, reason `partial_discontinuity`, with an estimated **19% [10–24%] of
customers mislinked**. They are not. Retail customers are as heterogeneous as
entities get, most appear in only a few months, and the flagged set kept too
little of the panel's persistence for the stranger check to spare it at the
provisional margin. It is a `warn`, not a rejection, and it is the case review
mode exists for; it is recorded here rather than tuned away, because a
threshold moved to clear it would be a threshold moved after seeing the
result. Beijing (12 stations) is `inconclusive` under the 20-entity floor, and
ElectricityLoadDiagrams reads 0% mislinked with `persistence_only`.

### False flags on clean panels under the calibrated margin

The margin of 0.5 buys detection at a price that shows on clean synthetic panels
too. The suite's own 300-entity panel — two invariants, two counters, one noise
column, a correct key — is flagged `warn`, reason `partial_discontinuity`, on
two of four seeds. Its noisiest entities' noise column reads as discontinuity,
and their persistence margin falls under the line: the four seeds sit at 0.61,
0.43, 0.53 and 0.48, so the calibrated line runs straight through the spread a
clean panel produces. No seed is rejected. This is the same phenomenon as the
retail flag above, on a panel with no heterogeneity at all, and it is the
clearest statement of what a `partial_discontinuity` warn means in 0.6.0:
*look*, not *wrong*.

### The stranger check

Half a panel of restless entities and half a panel of swapped ones give the
**same** step-size distribution, and the mixture alone read 50% [45–55%] on a
correct synthetic key with half its entities at ρ 0.3. What separates them is
that a swapped entity loses its within-entity persistence entirely, while a
restless one keeps some. So before either verdict route fires, the flagged
entities' mean persistence is placed between a stranger's (0) and the rest of
the panel's (1):

| case | margin |
|---|---|
| correct key, half at ρ 0.3 / 0.5 / 0.6 | 0.33 / 0.54 / 0.67 |
| correct key, `crime` / `laborsupply` | 0.50 / 0.58 |
| planted 50% | 0.00 |
| real panels at 50% corruption | −0.05 to 0.16, except `cigar` at 0.27 |

Below the margin line the flagged entities are strangers and a rise in the
estimate above its reference can drive the verdict; above it they are
restless, the estimate is still reported, and the verdict is untouched.

When no margin can be computed, three cases have to be told apart, and getting
this wrong costs a verdict either way:

- **The check could not run.** Two periods give one step per entity, and one
  step is not a history. Nothing was measured, so nothing follows.
- **A real unflagged group existed and the comparison still returned nothing.**
  An unanswered question is not evidence.
- **Nearly every entity is flagged**, so there is no unflagged group left for
  them to differ from. Here the estimate stands — but only if some column
  persists under the key. A fully shuffled panel reads 99.7% mislinked, and a
  *correctly keyed* panel whose columns are noise within an entity reads 998 of
  1000 flagged. Those two are indistinguishable from continuity alone. What
  separates them is whether the panel has any continuity to lose.

**The line was calibrated, and it was the only threshold that mattered.** On
the calibration split (six panels, 2,076 cases, grid frozen before the run),
unsafe acceptance was 0.705 with the estimate never driving a verdict, 0.597
at a margin of 0.25 and **0.471 at 0.5**, with zero false rejections at every
setting; the calibration chose 0.5. The absolute `fail` and `warn` lines on
the same grid were superseded by the rise rule (3.16.0) and no longer decide
anything. The cost was written into the grid
before it ran and is now real: the synthetic panel with half its entities at ρ
0.3 sits at 0.33 and is read as strangers. The calibration split holds no such
panel to penalise that, the corresponding test is an expected failure marked
strict so it is revisited the moment it passes, and human review is the
remedy.

**A fit that failed reports its failure, never a number.** The mixture works by
separating two groups, strangers and real entities drawn in by a scale. When
every entity is a stranger there is no second group to fit, the scale runs to
the edge of its range, and the share the search returns is wherever it started
rather than anything it found. On the benchmark that printed exactly `0.500`
with the scale pinned at `1.000` on 45 of 130 fully shuffled cases, and it read
as a measurement. Such a fit now reports `contamination_not_identifiable` and
no share at all.

**A panel where nothing holds its shape is told so.** When every column was
measurable and none of them persists within an entity, the reason is
`no_within_entity_continuity` rather than `insufficient_evidence` — the tool
looked, and there was nothing to find. That is a fact about the data worth
knowing: a panel like this cannot have any key checked from continuity, which
is itself a finding about whether the data can be audited at all.

**On a panel with no continuity anywhere the estimate is not identifiable.**
The real component collapses onto the stranger one (fitted scale ≥ 0.8), any
split of a single distribution fits equally well, and the report says so
instead of choosing. A correctly keyed panel of noise and a fully scrambled
key both land here; the answer for both is `inconclusive`.

**An entity split is barely detected** (8% of panels in the baseline
comparison), and no
threshold will fix it. When one entity is split in two, both halves keep
coherent histories, so neither looks like a stranger. The exit-then-re-entry
signature — an entity that stops appearing exactly when another starts — was
built under 3.30.0 and found 4 of 9 planted splits, but flagged 14 to 16 of 24
periods on the clean customer panel, where leaving customers genuinely resemble
arriving ones. It is reported with `drives_verdict: false` and moves no
verdict; a detector conditioned on the arriving population is later work.

Persistence alone still never reaches `pass`. An invariant or a counter is
different in kind: it can be broken, and a corrupted key breaks it.

## What the fingerprint does and does not catch

The rekey fingerprint asks one question: does the key reproduce some column's
within-period order, in every period — counting only columns that are not
already a fixed function of the key?

Without that last clause the check rejected **eight of the ten development
panels on their raw files**, every one of them because of `rownames`, the row
index R writes out. The benchmark could not see this: its harness drops that
column through the manifest's `drop_columns`, so the detector measured clean
there while failing on the files a user actually has. Every development panel is
now run on its raw file in a regression test.

Measured on the ten 0.5.x development panels, three seeds:

| | before the filter | after |
|---|---|---|
| false positives, raw files | 8 of 10 | **0 of 10** |
| rekeys caught, harness frames | 10 of 10 | 9 of 10 |

The tenth was `produc`, whose rekey was then generated by sorting on a column
constant within the entity, which left the key almost unchanged. That was a
defect in the corruption procedure rather than in the detector. The procedure
now sorts on a column that varies within entities, and `v0.6.0-final` caught
the rekey on all thirteen development panels.

It will not catch a row numbering with fewer than three periods, one whose key
mixes types so that no ordering exists, or a compound key. It also yields to
declared knowledge: if you declared an invariant that the key breaks, the report
names that rule rather than the fingerprint. Both are `fail`.

## The leakage screen is linear and row-random

`target_leakage` fits ordinary least squares on a random half of the rows and
scores the other half. It detects arithmetic composition of the target from its
features. It does not detect non-linear composition, it is not entity-grouped
predictive validation, and repeated measurements of one entity can land on both
sides of the split. With `features=None` it screens every numeric column, which
may include columns no model used. Coefficient rankings are unstable under
correlated features.

## Cadence must be declared

The persistence baseline scores only pairs exactly one `period_step` apart.
Numeric periods default to a step of 1; datetime periods are `inconclusive`
until a pandas frequency is declared; string periods are unsupported. An entity
observed twice in one period makes the baseline `inconclusive`, because there
is no single value to carry forward and choosing one would be an undeclared
aggregation.

## Counters

A "counter" is a non-negative numeric column that moves in at least half of
its within-entity steps and decreases in at most 5% of them. That describes
accumulation, not size of movement: a counter may double every period.

## `inconclusive` is now common

The 0.5.0 semantics moved a large share of verdicts from `fail` to
`inconclusive`: 1,313 of 3,480 benchmark cases, taking the procedure-weighted
inconclusive rate from 25.6% to 69.9%. Persistence evidence brought it down in
0.6.0, to 0.280 on the development benchmark and 0.160 on the first held-out
split; on the locked final test it was 0.572, because a shuffled key now reads
`inconclusive` and on two of its three panels the correct key itself read
`inconclusive / insufficient_evidence`. That is the intended direction for an
unsettled question, and it has a cost. A tool that abstains often is less useful
than one that decides, and a reader who treats `inconclusive` as "probably fine"
has misunderstood it exactly as badly as one who treated the old `fail` as
"proven broken".

Two things reduce it. Declaring `invariant_cols` or `monotone_cols` gives the
check something it can contradict. And a panel with more stable attributes —
more of the columns that describe the entity rather than the period — gives the
key more to explain.

## Weak keys

Counters and the persistence baseline run only under a key with `pass`
status. `allow_weak_key=True` extends this to `warn`; the key's own warning
still stands in the findings.
