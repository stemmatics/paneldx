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

**Not evidence: row identifiers.** A row index (the `rownames` column R
writes out) or a record number is set aside before anything is measured. A
file is usually sorted by its key and then by time, so the row number rises by
one inside every entity: it reads as a counter, and it agrees with whatever key
the file was sorted by, right or wrong. On the raw Snmesp file it was one of
seven supporting columns and made `firm` read `pass / supported`, where the
file without it reads `warn / persistence_only`. A column is a row identifier
when it is numeric, present on at least half the rows, all distinct across the
frame, on one arithmetic progression (consecutive integers in any unit and
step), and fills at least half of that progression, so a filtered file with
gaps is still caught. Neither the key nor the row order is read, so a shuffled
file gives the same answer. An `age` that rises by one each period is *not* a
row identifier: it repeats across people, and it is a measurement of the
person, so it still counts. A declared column is never set aside. What was set
aside is listed in `KeyReport.row_index_columns` and in every report (see
[limitations](limitations.md#raw-files-and-row-identifiers)).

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

Domain packs (0.7.0, opt-in, [domain-packs.md](domain-packs.md)) write that
knowledge down for recognised kinds of panel - patients, laboratory results,
securities, places, students and employees. A pack rule broken well above its
warning line makes the key `warn / pack_rule_violated`; it can fail a key
(`pack_rule_broken`) only once its natural violation rate has been measured on
development data, which no shipped rule has yet.

### The rekey fingerprint

A positional key *is* a rank. For every numeric column, paneldx computes the
absolute rank correlation between the key and the column inside each period. If
the **weakest** period reaches 0.98, across at least three periods, the key
*may* be a row numbering and the column is the one it was sorted on.

The weakest period decides rather than the average. Identifiers are often handed
out in order of size when a panel is created, so a genuine key really does track
size early on; what separates it is drift, and an average would hide that.

It yields to declared knowledge: if you declared an invariant and the key
breaks it, you are told about the rule you stated, and that is `fail`.

From 0.7.1 the label order is a warning, `positional_key_suspected`, named with
the column, as the rank lock below is. A correct key numbered once in the order
of a column its entities never cross (IDs given by size, sizes under a common
trend) reproduces that order in every period too, so the labels alone cannot
prove a changed identity. The key is measured without the column, and a
contradiction from that measurement, a declared invariant or counter, or anchor
lookups still fails it. Through 0.7.0 the label order failed the key
(`positional_key_detected`), a false rejection the 0.7.0 publication review
reproduced on that correct panel.

**Without the labels.** That test reads the key's label values, so a row
numbering mapped through a lookup table or a hash slips past it. When it finds
nothing, a second test reads only which rows share an ID (`paneldx/rank_lock.py`).
For each column, inside each period, an ID's rank is one plus the number of rows
strictly above it; rows tied with another are left out, because the order
among ties is arbitrary. Under a row numbering an ID's rank on the sort column
is its row number in every period it appears, balanced panel or not, so every
ID keeps one rank. If every ID judged on a column (at least 20, each with three
or more untied periods) keeps one rank in either direction, and the column is
not a fixed function of the key, the key *may* be a row numbering:
`warn`, reason `positional_key_suspected`, with `fingerprint.evidence ==
"rank_lock"`. Not `fail`, because a correct key whose entities never cross on
that column keeps every rank too (each entity's size under a common trend, for
example), and the lock alone cannot tell the two apart. The key is still
measured, without the locked column, which under a row numbering would
corroborate the key it is suspected of manufacturing; the report says what that
measurement read. A `fail` from anything else stands, and so does a warning that
already names damage.
The rule and its development evaluation are in
[validation/results/experiments/rank_lock](../validation/results/experiments/rank_lock/summary.md);
what it misses is in [limitations](limitations.md#a-row-numbering-behind-a-lookup-table-the-rank-lock).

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
is not: an outage that answers every lookup wrongly at once, or a source file
replaced by another vintage. A definitional difference that makes the same
entities disagree every year is a fixed error on those IDs, which is allowed,
as long as e counts it. If every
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

The two p-values are Bonferroni-combined; when the design aims no lookup the
uniform count is used alone. Which of the two applies is fixed before the draw. At p ≤ alpha the key fails with reason `anchor_mislinked`.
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

1. **Take a trusted sample of your own IDs, at random.** IDs of the panel you
   will anchor whose key you know is right: entities you have checked by hand,
   an extract you trust, a subset reconciled before. Draw them at random from
   the panel, not the ones easiest to check. Thirty is a floor; fifty to a
   hundred is better. A rate measured on someone else's panel, or published
   with the source, is not a substitute. In E1 (`validation/results/experiments/e1/run/summary.md`)
   a binomial bound measured on half of a panel's IDs often failed to cover
   the other half. When each ID's dispute is fixed, a binomial bound is not a
   bound for the rest of a finite population, and the shortfall grows as the
   sample nears half the IDs; with 60 IDs out of 326 or more it was small
   (`validation/results/experiments/e1_posthoc_finite_population/`, post hoc).
   Keep the sample a small share of the IDs you will anchor, or use the
   finite-population bound of step 4. Set the sampled IDs aside: anchor the others.
2. **Look each one up with the rule you will use** for the anchor: the same
   source, the same fields, the same tolerance, written down before you start.
3. **Count the disagreements**, k out of n.
4. **Use an upper confidence bound as `--source-error`**, not k / n. The
   one-sided 95% Clopper-Pearson bound is `scipy.stats.beta.ppf(0.95, k + 1, n - k)`;
   with k = 0 it is 1 − 0.05^(1/n). Without scipy,
   `paneldx.sources.clopper_pearson_upper(k, n, 0.05)` gives the same number.
   When each ID's disagreement is fixed and the sample is more than a small
   share of the panel's N IDs, use
   `paneldx.sources.finite_population_upper(k, n, N, 0.05)`, which bounds the
   share among the IDs you did not measure.

   This measures false alarms only, which is what `fail` needs. A `verified`
   verdict also rests on the miss rate. Used for both, one number *assumes* that
   the source misses no more often than it raises false alarms. To support
   `verified`, look up mislinkages you know are wrong, count the ones answered
   `same`, and pass that bound apart (`miss=` in `draw_anchor`).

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
   entities, each is a fixed error: a random sample measures how many there
   are, but only while the source stays the same (WDI's disputes recurred for
   the same economies). If they crowd into one period or one vintage, a change
   there moves them all at once and the bound does not cover it. Use the same
   copy of the source for both steps, fix the lookup rule, or choose another
   source. A rule that forgives a stable level difference is not that fix:
   E1 tested one (the shape rule), found that it let through renumbered keys
   the default rule caught, and it was removed before release.

A source card (`paneldx.sources`, `paneldx anchor --source-card`) records
these counts with their bounds. It is an exact count on the IDs it measured.
Build it from your own sample. Matching a card's population and lookup rule
says where it was measured, not that its bound covers other IDs (step 1).

A larger e costs power, not validity: the fail test needs more `different`
answers and `verified` needs more lookups. That is the cost of a noisy
source. If the bound comes out near 0.5, the source cannot check this key.

### Single-ID breaks: one code, two entities

The entity score above is a trimmed mean of an entity's steps with the largest
tenth dropped. That protects a verdict against shocks, and it makes a single
break invisible: a country that split but kept its code, a county that absorbed
a city, a ticker or an airport code handed to someone else. Each is one large
step in an otherwise steady history, and the trim drops it. The break scan
(`paneldx.breaks.detect_breaks`, or `KeyValidationPolicy(break_scan=True)`, or
`paneldx audit --breaks`) looks for exactly that step, one ID at a time.

1. **Positions, not values.** Each numeric column becomes the row's distance
   from its period's median, in the column's pooled spread (logged first when
   the column is non-negative). Units, inflation and anything that moves
   every ID together are gone; what is left is where the ID sits among the
   others.
2. **Each entity on its own scale.** Positions are divided by the history's
   own step volatility (the median absolute step, shrunk towards the panel's),
   so a restless entity is judged against its own restlessness.
3. **A jump at each date.** For every date with at least three of the ID's rows
   on each side, up to six rows each side give a robust level (a median), each
   side's own robust slope (the median step) is removed, and the two lines are
   compared at the date. An entity that starts growing has no jump; a shock
   shorter than half a window does not move a median; a level that changes at
   one date does.
4. **Against the panel's own entities.** Each column's jump is divided by a
   scale measured on every other date of the same shape (gap, window sizes) in
   the panel, matched to the 50th, 90th and 99th percentiles of those jumps so a
   heavy-tailed column counts for less. A shift shared by many IDs at one date
   is taken out first (each date is centred on its median jump and shrunk by how
   much wider its spread is than the panel's).
5. **Several columns at once.** A switch to another entity moves several
   columns; a stock split or a change of units moves one. The statistic is the
   mean squared standardised jump *after the largest column is dropped*.
6. **A calibrated p-value.** The statistic's null is the panel's own: below its
   upper decile, the share of dates at least as large; above it, a generalized
   Pareto tail read from the 90th, 95th and 99th percentiles (the top 1%, where
   a break's dates sit, is never read). Each ID's dates are tested against a
   null fitted to the *other* IDs' dates, because a break lights up a run of
   neighbouring dates that would otherwise raise its own bar. An ID's p-value is
   its smallest over its dates times their number (Bonferroni); IDs are then
   corrected together by Benjamini-Hochberg, and those at or below `alpha`
   (0.01; `KeyValidationPolicy.break_alpha`) are flagged. On a panel with more
   than 100 IDs each suspicious ID's p-value is also calibrated against the
   other IDs' and the larger kept.
7. **The date.** Median windows leave a plateau around a break, so the reported
   date is the least-squares change point (Bai 1994) within the plateau.

Each flag names the ID, the first period of the new history, the p- and
q-value, and the columns that moved with their medians before and after.

**What it does to a verdict.** A flag turns `pass`, `inconclusive`, or a `warn`
that names no damage into `warn`, reason `entity_break_suspected`, which is
`damage_suspected`. A `fail` keeps its own reason, and so does a warn that
already names damage; the scan is reported beside them. **It never fails a
key.** A real entity can change abruptly (an acquisition is a real merger), and
no natural false-alarm rate has been measured on panels with documented breaks;
as with domain-pack rules, a rule may fail a key only through a measured
natural rate. The rule a later version would need is recorded in
`validation/results/experiments/break_detector/plan.json`.

**Off by default, and why.** The preregistered development evaluation
(`validation/results/experiments/break_detector/`, run once on six panels the
detector was not tuned on) found it rarely misleads: 1.9% of clean sub-panels
warned, and at most 2% on every negative control (shocks that recover, one
column rescaled by 0.5 or 1000, shifts shared by half or all IDs, trends of 5%
and 10% a period, gaps and re-entry). It also found it rarely helps: 3.6% of
planted switches to a random other entity were flagged (9.3% with one broken ID
per panel), none on the customer panel. The plan turned it on by default only
at 50%, so it is opt-in. Its ranking is better than its flags (at a threshold
flagging 1% of clean IDs it found 79% of switches on one panel), which is why
`paneldx anchor` uses it.

**On a large panel** the scan inside `validate_key` covers what the measurement
covers: 200,000 entity-period cells and at most 5,000 IDs
(`break_sample_cells`, `break_sample_entities`), whole IDs and blocks of
periods. A break in an ID outside the sample is not seen, and the report says
how many IDs were scanned. `detect_breaks` on its own scans up to 2,000,000
cells; on 50,000 IDs x 20 periods that took 102 s and 0.8 GB.

**Anchor lookups use it only under `--independent-errors`.** There
`paneldx anchor` runs the scan, and an ID it flagged gets a suspicion score of
1 - q (the larger of that and the contamination fit's score), so targeted
lookups go to the named IDs first. Measured against the 0.6.0 suspicion and
uniform designs (`validation/results/experiments/anchor_targeting/`), this did
not pay under the default fail test: the scan names one to three IDs, too few
to reach the all-lookups count, and where it alone flagged, targeting halved
the uniform part and lowered power by about half. Under independent errors it
raised power (12 to 64 fails per 100 designs at budget 10 where it alone
flagged). So the default anchor targets as 0.6.0 did. Validity was unaffected
either way.

**What it cannot see.** A break inside a gap longer than six periods (the
history is scanned as two pieces), a break within three rows of either end, a
switch to an entity that sits where the old one sat in every column, a split or
merge that changes only one column, and any panel with fewer than 20 IDs or 100
candidate dates, where it reports why and stays silent.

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
must appear at most once per period, leave enough entities with enough
observations to measure a rate, and place at least half the panel's rows in
entities seen in two or more periods (`MINIMUM_KEY_COVERAGE`). A panel's key
identifies every row; a combination that places a minority of them describes a
minority of the data. Without this, two measurements that happen to repeat on
a few rows (a meter's monthly peak and minimum) were ranked first with `pass`
above the documented key.

A candidate may not lean on a coarser key. A column that is a key by itself,
and is constant within every entity of the candidate, is withheld from that
candidate's evidence: the candidate can only be cutting that column's
histories into pieces, so the column being constant inside the pieces says
nothing about whether each piece is one entity. Declared columns are never
withheld, and `validate_key` on a key you name is unaffected.

Ranking discounts explanatory power by coverage. A key specific enough to
fragment the panel into slivers is not useful even when every sliver looks
clean. Ties break toward the finer partition, since two keys can score alike
while one quietly merges entities that share a value.

When nothing qualifies, `audit` tells two cases apart. If some combination
would be a key but identifies fewer entities than the search needs to judge one
(`minimum_entities`, 20), the panel is too small to search and the finding is
`discovery_inconclusive`, naming that combination: pass it as the key. Only
when no combination behaves like a key at all is the finding `key_missing`.
The search is evaluated in `validation/results/experiments/discovery/`.

## The three traps

Key validation answers whether within-entity arithmetic is meaningful. These
answer whether the resulting numbers will mislead you.

### Cumulative features

Lifetime totals barely move between periods, so a target built from them is
near-perfectly autocorrelated. A model fitted to it reports excellent R² for
restating its own inputs. `detect_counters` flags them along with their lag-1
autocorrelation. Difference them into per-period flows. `audit` runs it only
with `counters=True` (`--counters`): it also flags levels that trend up and row
numbers ([limitations](limitations.md#counters)).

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
couple of entities can score like a clean one. The default leakage screen is linear,
so a target built from its features by a non-linear rule can slip through it;
`nonlinear_leakage` (opt-in, 5,000 rows or more) covers products, ratios and
thresholds. A high leakage score is strong evidence; a low one is not a
clearance.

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
