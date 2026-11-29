# How it works

## The problem

A panel dataset asserts that each row belongs to an entity observed repeatedly
over time. Almost nothing verifies that assertion. When it is false, the failure
is silent: `groupby(entity).shift()` still returns a column, a GRU still trains,
grouped cross-validation still splits. The numbers are just meaningless.

Common ways the assertion breaks:

- Rows joined by position across exports that were sorted differently
- A sequence number reused between periods
- An ID that is stable in the source system but not in the extract
- A join that silently fanned out

## Key validation

A correct entity key reveals structure an incorrect one cannot.

**Invariants.** Some attributes cannot change for a real entity: a birth date,
an account opening timestamp, a species. Under the correct key they hold still
within an entity. Under a wrong key they flicker.

**Counters.** Some measures only accumulate: lifetime totals, visit counts.
Under the correct key their within-entity differences are non-negative. Under a
wrong key they wander up and down.

Neither property is known in advance unless you declare it (see "Getting to
`fail`"). So `paneldx` measures how much of this structure a candidate key
reveals, then compares it against a null.

### The null

Take the entity labels and permute them **within each period**. This preserves
the panel's shape exactly, the same number of entities and the same rows per
period, while destroying any true correspondence between rows. It is the
distribution a fabricated key is drawn from.

A column counts as evidence only if the key explains it *and* the null does not.
That second half matters: a column that barely varies looks invariant under any
labelling, and would otherwise inflate every key's score equally.

### Share, not count

The verdict uses the **share** of usable columns supporting the key rather than
the raw number.

This distinction decides the headline case. A key built from row position in a
table sorted by rank explains the two columns that drive the sort order, and
nothing else. A genuine key explains most of the table. Counting columns, both
look like they found something. Counting the share, the separation is 7% against
45%.

## What counts as evidence

A key earns support from three kinds of column. Each counts towards the
supported share; only the first two can lift a key to `pass` (see the verdict
table).

**Invariants.** A column that does not change within an entity, and does change
under shuffled labels. A birth date, a region, an account opening date.

**Counters.** A column that only rises within an entity, and moves in both
directions under shuffled labels. A lifetime total.

**Persistence.** A column whose value is closer to the same entity's previous
value than to another entity's. This is the one added in 0.6.0, and it is what
lets the check work on a panel where nothing is constant and nothing only
rises — which is most panels.

Persistence is measured against the same null as the other two: entity labels
permuted within each period, which breaks the linkage while leaving each
period's composition alone. For a numeric column it is the within-entity lag-1
correlation over adjacent periods, gaps excluded, because a gap is missing time
rather than a small change. For a categorical column it is the share of
adjacent within-entity steps whose value does not change. Columns with more
than half their values distinct are skipped: a near-identifier is stable under
any key that contains it, so it cannot be evidence for one.

A column supports the key when it beats that null at `alpha` (0.05), corrected
across the panel's usable columns with Benjamini-Hochberg over 199 permutations.

The correction is a step-up one because what gets reported is a *fraction* of
columns, which is a false-discovery-rate quantity. A step-down correction was
tried first and could not work at any practical cost: a permutation test cannot
report a p below 1/(n+1), and multiplying that floor by the column count put
the smallest reachable adjusted p above `alpha` on every panel wider than two
columns, so no column could be supported however strongly it persisted.

### The verdict table

`supported_frac` is the share of usable columns that support the key.

| Condition | Verdict |
|---|---|
| ≥ 0.40 supporting, at least 2 columns, **and** an invariant or counter among them | `pass` |
| ≥ 0.40 supporting but persistence only | `warn` — reason `persistence_only` |
| `supported_frac` ≥ 0.15 | `warn` — inspect the listed columns |
| fewer than 3 usable columns, or nothing supporting | `inconclusive` |
| a contradiction (below) | `fail` |

**Why persistence alone stops at `warn`.** It cannot separate a correct key from
a partly corrupted one. Both beat the shuffled reference decisively, because
that reference asks only whether *any* linkage exists and a key with half its
labels deranged still has plenty. On the benchmark, persistence accepted 70% of
partially corrupted keys at every corruption level from 1% to 50% — the same
counts at each level, so the verdict did not move with the damage at all. An
invariant or a counter is different in kind: it can be *broken*, and a corrupted
key breaks it. So one of those is what lifts a key to `pass`.

The two-column minimum on `pass` exists because one column reaching
significance out of three is a thin basis for a verdict, and the multiplicity
correction alone does not express that. The three-column minimum on being
judged at all is there for the same reason: a fraction computed over one or two
columns swings between 0 and 1 on a single result. A narrow panel is reported
`inconclusive` rather than given a verdict its width cannot support.

A low share is **not** a rejection. It means the panel did not supply enough to
support the key, which is a statement about the data. Only a contradiction
rejects a key.

### Getting to `fail`

`fail` means the data, or a source you consulted, contradicts the key. These
are all the ways to reach it:

1. **Duplicate entity-period cells** above `duplicate_cell_rate` (1%), or two
   entities that each hold two *different* rows in at least three of their
   periods (merge-shaped; reason `duplicate_entity_period` either way). One
   entity cannot hold two observations in one period. A duplicated cell whose
   rows are identical is a copy, a double load, and counts only towards the
   1% tolerance.
2. **A declared invariant that changes.** Pass `invariant_cols=["birth_date"]`
   and a key under which birth dates move is contradicted.
3. **A declared counter that falls.** Pass `monotone_cols=["total_visits"]` and
   a key under which a lifetime total drops is contradicted.
4. **The rekey fingerprint.** A key manufactured by sorting each period and
   numbering the rows leaves a signature, described below.
5. **A rise in the mislinked share** whose lower bound clears the line
   (`entity_discontinuity`), against a reference; see "Entity continuity".
6. **Anchor lookups** that say "not one entity" more often than a correct key
   allows (`anchor_mislinked`); see "Anchor lookups".
7. **A reviewed history marked different** by a trusted external source
   (`reviewed_history_mismatch`).

Two and three are domain knowledge, and they are the reason the parameters
exist. Without them the tool can only say how much the data supports the key;
with them it can say the data rules the key out.

### The rekey fingerprint

A positional key *is* a rank. For every numeric column, paneldx computes the
absolute rank correlation between the key and the column inside each period. If
the **weakest** period reaches 0.98, across at least three periods, the key is a
row numbering and the column is the one it was sorted on.

The weakest period decides rather than the average. Identifiers are often handed
out in order of size when a panel is created, so a genuine key really does track
size early on; what separates it is drift, and an average would hide that.

This runs before the entity-count minimum, because a row numbering is a
structural fact rather than a rate that needs entities to estimate. It yields to
declared knowledge: if you declared an invariant and the key breaks it, you are
told about the rule you stated. Both are `fail`.

The check reports `positional_key_detected` and names the column, so the user
learns what happened rather than that something is wrong.

### Entity continuity: how much of the panel is mislinked

A key can pass the tests above with a tenth of its labels wrong. The
panel-level reference asks whether *any* linkage exists, and a partly corrupted
key has plenty. So paneldx also estimates **how many entities were linked to the
wrong rows**, as a mixture: one component is known exactly — a stranger has the
score distribution the shuffled labels produce — and the fit only has to say
how much of the panel is drawn from it. The report gives the estimate, a 95%
bootstrap interval, and the entities most likely responsible.

**The estimate judges nothing on its own; a rise does.** A heterogeneous panel
reads well above zero on a perfectly correct key (`crime` and `laborsupply`
read 0.26; a retail panel 0.34), so a fixed line would measure the panel's
shape rather than its damage. A verdict therefore needs a **reference**, and
compares the estimate with it. Three sources, strongest first: entities a
person confirmed (at least twenty histories that contribute scores), a level
stored from a trusted earlier run, and the file's own earlier periods (at least
20 entities in both halves, 6 periods, and a fit that completes on both).

- `warn`, reason `partial_discontinuity`: the rise above the reference reaches
  `contamination_rise_warn` (0.10).
- `fail`, reason `entity_discontinuity`: the **lower bound** of the rise
  reaches 0.10, so even the most favourable reading leaves the panel
  materially worse than its reference.

Either way the flagged entities must also behave like strangers: they must have
lost their within-entity persistence the way a swapped entity does. Half a
panel of restless entities and half a panel of swapped ones give the same step
sizes, and only that second check tells them apart. When it says the flagged
entities are restless rather than mislinked, the estimate is reported and the
verdict is left alone. With no reference, the estimate and its interval are
reported and no contamination verdict is given.

The within-file reference cannot see damage that was there from the first
period: both halves carry it, so nothing rises. No rise means "no deterioration
detected", never "key verified". Confirmed entities and anchor lookups do not
have that blind spot.

`KeyValidationPolicy.fail_contaminated_low` (0.35) and the other absolute lines
are still on the policy, so the frozen calibration grids name real fields, but
no verdict has read them since protocol 3.16.0.

### No linkage: when the key does no better than chance

A separate test asks whether each row's assigned next row, under the key, is
closer than 20 alternatives drawn from the rows it could have been swapped
with. A correct key wins far more often than 1 in 21; a fully shuffled key
does not. When the key cannot beat chance and no invariant or counter
corroborates it, the verdict is `inconclusive`, reason
`no_linkage_information`. It is not called damage, because a correctly keyed
panel of pure noise looks exactly the same; but it is `inconclusive`, so the
command exits 2 and a pipeline stops.

### Review: twenty answers from a person

Where the file cannot settle a question, a person can look:

```bash
paneldx review data.csv --key patient_id --time quarter --n 20
paneldx audit  data.csv --key patient_id --time quarter --review data.csv.paneldx-review.json
```

The first command shows, for each candidate entity, its least convincing pair
of adjacent rows, every column, and asks `same entity? [y/n/skip]`. Candidates
come from the entities the estimate flagged, then the least convincing
transitions anywhere in the panel, then a fifth at random, so a review can start
even when the model flagged nothing. The answers are written next to the data
and bound to it by its SHA-256, so a review made from one file is refused for
another.

What an answer covers depends on its scope:

- **A pair** (what `paneldx review` records): these two rows, and nothing else.
  A `same` answer never clears the entity's whole history, because periods one
  and two can match while period twenty onward is mislinked. A `different`
  answer warns, reason `reviewed_pair_mismatch`: your judgement, which the
  report says is not a contradiction the tool established.
- **A history** (`paneldx.review.label(..., scope="history")`, from an external
  source such as the system that issued the IDs): the entity's whole sequence.
  Only histories may hold an entity in the real component or form a
  confirmed-entity reference, and at least twenty histories that contribute
  scores are needed for that. A `different` history fails the key, reason
  `reviewed_history_mismatch`.

When confirmed histories re-fit the estimate, the report shows both numbers,
and a review never changes a verdict silently. What the confirmations do is
generalise: they show *where restless-but-real entities sit* on the score
scale, and a third component is fixed there (its position taken from the
confirmations, only its weight fitted) so every entity in that band is read as
restless rather than mislinked. Fixed rather than fitted is the point: a freely
fitted second real component drifted onto genuine strangers when it was tried.

Pair answers do not teach the model; human discovery is reported apart from
model detection. On damaged files the model missed, a person answering twenty
tool-chosen pair questions found a broken pair 54% of the time.

### Anchor lookups: checking IDs against the system that issued them

Every check above compares an entity with its own past, so a key that was wrong
from the first period agrees with itself. The system that issued the IDs does
not have that blind spot: it can say, for one ID at a time, whether the rows
under it belong to one entity. Looking up every ID is a full audit; the anchor
picks a few and makes their answers count.

**Measure your source first** (next section). The error bounds below are only
as good as the source error you state.

```bash
paneldx anchor data.csv --key patient_id --time quarter --budget 30 --source-error 0.06
# fill the `answer` column of data.csv.paneldx-anchor.csv: same / different / blank
paneldx audit  data.csv --key patient_id --time quarter --anchor data.csv.paneldx-anchor.json
```

**The draw.** The first command draws the IDs and writes two files: a design
(`.paneldx-anchor.json`), bound to the data by its SHA-256 and to the key and
period columns, holding every ID's suspicion score and its probability of being
asked; and a lookup sheet (`.paneldx-anchor.csv`) listing the IDs to look up,
most suspicious first. The population is every ID with at least two rows. Half
the expected budget is a uniform random sample of IDs; the other half is drawn
in proportion to a suspicion score. The score comes from `--scores` (a CSV of
`id,score` in [0, 1]) when given; otherwise from paneldx's own contamination
fit, each entity's probability of belonging to the stranger component, when the
fit separated its components and flagged at least one entity; otherwise there
is no score and the whole budget is uniform. Whatever supplies the score is
called "the AI" below and in the code, after the active-inference literature
this design follows. The design file says which, and
the command prints how many `different` answers would fail the key and how many
uniform lookups a `verified` needs.

- **Uniform fallback.** If the budget is no larger than the number of
  `different` answers the default fail test needs over all the panel's IDs,
  targeted lookups could never fail the key on their own and would only take
  lookups away from the uniform part. The whole budget is then drawn uniformly,
  and the design note says why. At e = 0.05 that number is 7 on 50 IDs, 19 on
  217 and 30 on 400, so on 400 IDs a budget of 30 is drawn all uniformly.
- **A random seed, recorded.** Without `--seed`, a fresh seed is drawn from the
  operating system and written into the design. Draw once, before any answer,
  and keep the design. Redrawing until the verdict suits voids alpha. `--seed`
  is for reproducing a draw, not for choosing one.
- **Settings are fixed at the draw.** `--source-error` (e, default 0.05), alpha
  (0.05), the 10% verified claim and the fail rule are written into the design.
  At audit time `--source-error` may raise e, never lower it: a smaller e chosen
  after reading the answers would make `fail` easier than its stated rate.

**What e means.** `source_error` = e bounds how often a lookup is wrong, in
either direction: a false alarm (a correct ID answered `different`) or a miss
(a mislinked ID answered `same`). The tests assume:

1. each ID has its own chance of a false alarm, fixed or random, and those
   chances average at most e over the panel's IDs;
2. each mislinked ID's chance of a miss averages at most e over *this panel's*
   mislinked IDs;
3. IDs err independently of one another.

A register that is wrong on particular IDs every time is inside this model, and
so is an AI that knows which IDs those are. A source whose errors move together
is not: a definitional difference that makes the same entities disagree year
after year, or an outage that answers every lookup wrongly at once. If every
lookup said `different` together with probability e, a correct key would fail
with probability e, whatever alpha says.

**The fail test (default).** On a correct key every `different` answer is a
false alarm, and the AI choosing half the lookups may have chosen exactly the
IDs the source disputes: what makes an ID look odd (a revised year, an outlier)
can also make it disagree with the register. Two counts are bounded whatever
the AI chose (Hoeffding 1956, Theorem 4):

- the uniform part's `different` answers: every ID entered that part with the
  same probability q, so the count is compared with Binomial(N, q·e), N the
  number of IDs in the panel;
- all `different` answers: they cannot outnumber the false alarms the source
  would raise over all N IDs, compared with Binomial(N, e).

The two p-values are Bonferroni-combined; with no targeted lookup the uniform
count is used alone. At p ≤ alpha the key fails with reason `anchor_mislinked`.
**A correct key fails this way at most alpha of the time if the source errs at
most e**, under the three assumptions above. The anchor fail overrides `pass`,
`warn` and `inconclusive`; an existing `fail` keeps its own reason.

The price is power. At e = 0.05 the targeted lookups count only once all
`different` answers exceed what a source wrong on 5% of *all* IDs could give: 7
on a 46-ID panel, 12 on a 125-ID one. Gross damage (a shuffled or renumbered
key) is still found with 10 lookups; damage on a few IDs often is not, unless e
is small. Measured with real sources at a stated e = 0.01 (exploratory, on two
sources that disputed nothing), 10% partial or late-window damage was found
70–100% of the time at budget 10 when paneldx's suspicion chose half the
lookups (25–27% by uniform lookups alone), with no false fail.

**`--independent-errors`** (on `paneldx anchor`, or `independent_errors=True`)
declares that the source's errors are random slips, independent of which IDs
are asked: a lookup service with occasional typos, not a register with
standing disputes. The `different` answers among the asked IDs are then
compared with Binomial(asked, e), which needs only 3 of 10. It is far more
powerful, and it is broken by an AI that singles out the disputed IDs: in
simulation a correct key failed 96–100% of the time that way, on a real source
64%, and in the locked final test, on the two panels whose sources disputed
many IDs, 100%. Declare it only when you know the
errors are not tied to particular IDs. It is recorded in the design and cannot
be switched on after the answers are in.

**verified**: from the uniform part alone, a Chernoff upper bound on the share
of `different` answers, divided by 1 − e to allow for misses, bounds the share
of mislinked IDs. Below 10% at 95% confidence, anchor lookups become a source
the verdict was checked against (`checked against anchor lookups in the issuing
system`). A key that is `verified` while more than 10% of its IDs are mislinked
is reported so at most alpha of the time if the source misses damage at most e
of the time. It does not cancel a structural `fail` or a `warn` that names
damage; those stand, with the anchor recorded beside them. A key the
measurement could not judge (`inconclusive`) becomes `pass` with reason
`anchor_verified`. Verifying below 10% with no `different` answer needs about
29 uniform lookups at e = 0, more as e grows, so a budget of 30 split half and
half can fail a key but not verify it.

Otherwise the anchor is **inconclusive**: it changes nothing and is still
reported, with its reason. A blank answer counts against whichever claim is
being made: as `same` for the fail test, as `different` for the bound.
Unanswered lookups alone can never produce a verdict.

The report also gives an estimate of the mislinked share (augmented
inverse-probability weighting over the answered lookups) with a 95% interval.
That interval is asymptotic, is labelled approximate, and drives no verdict.

The anchor runs whether or not the measurement did: lookups need no estimator.
In Python, `validate_key(df, key, time, anchor="data.csv.paneldx-anchor.json")`
or `anchor=load_anchor(path, data_path=..., answers=...)`; the result is on
`report.anchor`.

### Measure your source first

The anchor's error bound is conditional: *a correct key fails at most alpha of
the time **if the source errs at most e***. Nothing in paneldx can check the
"if". A figure from the source's documentation is not a measurement, and in the
locked final test (protocol 3.33.1) it was wrong twice out of three:

| Panel | Second source | Stated e | Measured on the correct key |
|---|---|---|---|
| BEA state income | Census state population | 0.05 | 0 of 51 states (0.000) |
| World Bank WDI population | UN World Population Prospects | 0.05 | 17 of 217 economies (0.078) |
| IMF World Economic Outlook | UN World Population Prospects | 0.10 | 42 of 197 economies (0.213) |

The error bounds had been set from documentation, and the documentation
understated the definitional differences between international population
series. Where the source was as good as stated (Census), a correct key was
wrongly failed in none of 24 cells × 2,000 draws, including an AI aimed at the
source's disputes. Where it was not, the default rule wrongly failed the
correct key up to 7% of the time (WDI) and 45% (IMF), and the independent-errors
rule 100% with an aligned AI.

So before relying on lookups:

1. **Take a trusted sample.** IDs whose key you know is right: entities you
   have checked by hand, an extract you trust, a subset reconciled before.
   Thirty is a floor; fifty to a hundred is better.
2. **Look each one up with the rule you will use** for the anchor: the same
   source, the same fields, the same tolerance, written down before you start.
3. **Count the disagreements**, k out of n.
4. **Use an upper confidence bound as `--source-error`**, not k / n. The
   one-sided 95% Clopper-Pearson bound is `scipy.stats.beta.ppf(0.95, k + 1, n - k)`;
   with k = 0 it is 1 − 0.05^(1/n). Without scipy,
   `paneldx.active_anchor.chernoff_upper(k, n, 0.05)` is valid and a little
   larger.

| Trusted sample | Disagreements | 95% upper bound (Clopper-Pearson) |
|---|---|---|
| 30 | 0 | 0.095 |
| 50 | 0 | 0.058 |
| 50 | 1 | 0.091 |
| 100 | 0 | 0.030 |
| 100 | 2 | 0.062 |
| 100 | 5 | 0.102 |
| 217 | 17 (the WDI case) | 0.115 |

5. **Look at where the disagreements fall.** If they recur for the same
   entities across years, or crowd into one period, the source's errors are
   not independent and the error bound does not cover them (WDI's disputes
   recurred for the same economies). Fix the lookup rule, or choose another
   source.

A larger e costs power, not validity: the fail test needs more `different`
answers and `verified` needs more lookups. That is the cost of a noisy
source. If the bound comes out near 0.5, the source cannot check this key.

### What a large panel is measured on

The statistical work has a budget of 200,000 entity-period cells, spent on both
axes: entities first, capped at 5,000, then whatever periods remain, never
fewer than 30 per entity. Periods come in **consecutive blocks** spread across
the record, because persistence compares a value with the same entity's
previous one and scattered periods would manufacture gaps where there are none.
The report says what was used, down to the first and last period of each window.

The structural checks are never sampled. One duplicate entity-period cell
anywhere is a contradiction, and no sample can rule one out.

## Discovery

With no key supplied, `discover_keys` tries every combination of up to
`max_columns` columns.

Individual columns are not filtered by cardinality. Real keys often pair a coarse
column with a fine one, a four-valued specialty with a timestamp, and dropping
the coarse half loses the key. Only per-row-unique columns are excluded, since
they make every row its own entity.

Shape is screened before scoring, because screening is far cheaper: a candidate
must appear at most once per period and leave enough entities with enough
observations to measure a rate.

Ranking discounts explanatory power by coverage. A key specific enough to
fragment the panel into slivers is not useful even when every sliver looks
clean. Ties break toward the finer partition, since two keys can score alike
while one quietly merges entities that share a value.

## The three traps

Key validation answers whether within-entity arithmetic is meaningful. These
answer whether the resulting numbers will mislead you.

### Cumulative features

Lifetime totals barely move between periods, so a target built from them is
near-perfectly autocorrelated. A model fitted to it reports excellent R² for
restating its own inputs. `detect_counters` flags them along with their lag-1
autocorrelation. Difference them into per-period flows.

### Target composition

When the target is computed from columns that are also features, the model is
not predicting, it is recovering arithmetic.

`target_leakage` fits least squares on half the rows and scores the other half.
The model is deliberately linear: the point is not to predict the target well,
it is to show no prediction was ever required. A held-out R² above 0.99 means
the target is a deterministic function of its features; above 0.90 means it is
largely reconstructible and worth checking how it was built.

### Missing naive baseline

On autocorrelated panels, carrying the last value forward is often unbeatable.
`persistence_baseline` scores it so a model always has something honest to beat.

## Why order matters

These checks are not independent, and running one alone can mislead.

A broken key does not only corrupt features. It disarms the baseline. Under a
fabricated key the carry-forward forecast compares unrelated entities, so it
scores badly and looks useless. Nobody then thinks to compare a model against
it. Under a well-supported key the same baseline is close to unbeatable.

On the dataset that motivated this package:

| Key used | Persistence MAE | R² |
|----------|-----------------|-----|
| Positional key | 0.4717 | 0.191 |
| Best-supported candidate key | 0.0320 | 0.971 |

The published model scored 0.0942. Against the positional key's baseline it
looked strong. Against the candidate key's baseline it lost by a factor of 2.9.
These figures come from a paneldx audit carried out after the 2025 paper was
published; they were not reported in the paper.

This is why `audit()` establishes the key first and reports every other result
underneath it.

## Limits

The method is a consistency check, not a proof. A passing verdict says the data
is consistent with the key, not that the key is correct.

Tolerances exist because real keys collide, so a key that accidentally merges a
couple of entities can score like a clean one. Leakage detection is linear, so a
target built from its features by a non-linear rule can slip through. A high
leakage score is strong evidence; a low one is not a clearance.

## Policies

Every threshold lives in `paneldx.policy`. `KeyValidationPolicy` holds the
tolerances and minimum sizes for key validation and discovery;
`TrapPolicy` holds the counter, leakage and baseline cut-offs. Pass a modified
policy to `validate_key`, `discover_keys`, `detect_counters`,
`target_leakage`, `persistence_baseline`, or to `audit` as `key_policy` and
`trap_policy`. The defaults and their calibration status are described in
[limitations.md](limitations.md).

## Cadence

Two observations of an entity are adjacent when their periods are exactly one
`period_step` apart. The step is never inferred from the data: a panel observed
only at periods 1 and 100 has no adjacent pairs, not a step of 99. Numeric
periods default to a step of 1; datetime periods need a declared pandas
frequency such as `"QS"` or `"MS"`.
