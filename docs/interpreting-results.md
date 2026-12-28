# Interpreting results

What each verdict means and what to do about it.

## Read two things: the status, and what it rests on

Every key report carries a `status` (`pass`, `warn`, `fail`, `inconclusive`)
and a `verification` saying what that status was checked against:

| `verification` | Meaning |
|---|---|
| `checked_against` | Something independent of the file agreed: entities you confirmed, a trusted stored level, or anchor lookups. `checked_against` names which. |
| `not_verified` | No contradiction was found, **but nothing here can rule out damage that was present from the first period.** Never read this as fine, valid or correct. |
| `damage_suspected` | A `warn` whose reason names damage (`partial_discontinuity`, `reviewed_pair_mismatch`, `entity_break_suspected`, `positional_key_suspected`). |
| `contradicted` | A `fail`. |
| `checks_did_not_run` | An `inconclusive`. |

`not_verified` is the common case, and the important one. Every check compares
an entity with its own past, so a key that was already wrong when the file
began agrees with itself. On balanced academic panels a key that was partly
wrong from the start is usually accepted, as `pass / supported` or
`warn / persistence_only`. If you need more than
"nothing contradicted it", give the tool something independent: confirmed
entities, or anchor lookups (below).

## Key verdicts

### `supported by the data`

The key resolves 40% or more of the usable columns into evidence, including at
least one invariant or counter, well above what shuffled labels achieve. No
contradiction was found.

This is not a proof, and on its own it is `not verified`. If domain knowledge
says the key is wrong, trust domain knowledge.

### `weak - inspect manually`

Between 15% and 40% explained. Look at `invariant_cols` and `monotone_cols` on
the report and ask whether those columns *should* behave that way for a real
entity.

Common causes:

- The table is mostly volatile measurements with few stable attributes
- The key is correct but the extract dropped the columns that would prove it
- The key is nearly correct and merges a small number of entities

If the listed invariants are things like a birth date or a registration
timestamp, the key is probably fine and the table is just thin.

### `INCONCLUSIVE - too little is explained to support the key`

Below 15%. The data did not supply enough for the key to explain.

This is **not** a rejection, and reading it as one is the mistake 0.5.0 was
written to prevent. A correct key on a panel of purely time-varying
measurements lands here, and so does a broken one. What it tells you is that
within-entity quantities are *unverified*, not that they are wrong.

What to do: run `discover_keys` and see whether anything scores better. Declare
what you know with `invariant_cols` and `monotone_cols` — a single column that
should not move is often enough to settle the question in either direction. If
nothing in the table can ever support a key, the data may be repeated
cross-sections rather than a panel, in which case within-entity analysis was
never available.

### `INCONCLUSIVE - no linkage information` (`no_linkage_information`)

Each row's assigned next row is no closer than rows drawn at random from the
same period, and no invariant or counter corroborates the key.

This is what a fully shuffled key looks like. It is also what a panel of pure
noise looks like under a perfectly good key, which is why the verdict abstains
rather than rejects. It still exits 2, so a pipeline stops. Declare an
invariant column to tell the two apart: if one exists and the key breaks it,
the verdict becomes `fail`. A key built from row position or rank is a
different case; the fingerprint flags it (`positional_key_suspected`).

### `INCONCLUSIVE - no column holds its shape` (`no_within_entity_continuity`)

Every column was measurable, and none stays closer to the same entity's
previous value than to another entity's. Nothing in this panel can check a key
from continuity; that is a finding about the data. Declare what you know, or
use anchor lookups.

### `contradicted - <column> was declared invariant but changes`

The key is ruled out. You said a column cannot change within an entity, and
under this key it does. Reported as `fail`, with reason
`declared_invariant_broken`.

### `contradicted - <column> was declared monotone but falls`

As above for a declared counter. Reason `declared_monotone_broken`.

### `invalid - key repeats within a period`

The key appears more than once in the same period, so it does not identify a
single observation. Usually a missing column in a compound key, or a join that
fanned out. Reported as `fail`, with reason `duplicate_entity_period`.

### `too few entities to judge`

Fewer than 20 entities with at least two observations. Not a verdict, an
abstention.

### Reason codes

Every report carries a `reason` alongside its status, so a caller can branch on
the cause without matching on wording:

| Reason | Status | Meaning |
|---|---|---|
| `supported` | `pass` | Enough columns support the key, at least one an invariant or counter |
| `weak_support` | `warn` | 15–40% of usable columns support it; inspect them |
| `persistence_only` | `warn` | Supported by persistence alone, which cannot see a partly corrupted key; `not_verified`, not a damage claim |
| `partial_discontinuity` | `warn` | The mislinked share rose at least 0.10 above a reference and the flagged entities behave like strangers; evidence *against* the key |
| `reviewed_pair_mismatch` | `warn` | You marked a reviewed pair of rows as different entities; your judgement, not a contradiction the tool established |
| `entity_break_suspected` | `warn` | The single-ID break scan (when on) found IDs whose history looks like a different entity from one date on; the report names each ID, the date and the columns that moved. Never `fail`: a real entity can change abruptly. See [how-it-works](how-it-works.md#single-id-breaks-one-code-two-entities) |
| `positional_key_suspected` | `warn` | The key's labels reproduce a column's within-period order in every period, or every ID keeps one within-period rank on it, as a row numbering does. Never `fail`: a correct key whose entities never cross on that column does the same. The verdict names the column and what the key read when measured without it. See [how-it-works](how-it-works.md#the-rekey-fingerprint) |
| `insufficient_evidence` | `inconclusive` | Too few usable columns, or too little support, to judge |
| `no_within_entity_continuity` | `inconclusive` | No column holds its shape within an entity |
| `no_linkage_information` | `inconclusive` | The key does no better than chance and nothing corroborates it |
| `duplicate_entity_period` | `fail` | Duplicate entity-period cells above 1%, or two merge-shaped entities |
| `declared_invariant_broken` | `fail` | A column you declared invariant changes |
| `declared_monotone_broken` | `fail` | A column you declared monotone falls |
| `positional_key_detected` | `fail` | Through 0.7.0 only: the key reproduced a column's within-period order in every period. From 0.7.1 that is `positional_key_suspected` |
| `entity_discontinuity` | `fail` | The *lower bound* of the rise above a reference clears 0.10 and the flagged entities behave like strangers |
| `reviewed_history_mismatch` | `fail` | A trusted external source says an entity's history is not one entity |
| `anchor_mislinked` | `fail` | More anchor lookups said "not one entity" than a correct key gives at the stated source error, by an exact test at alpha |
| `anchor_verified` | `pass` | The measurement could not decide, and the uniform anchor lookups bound the mislinked share below the 10% claim |

The `fail` reasons above are the complete list. If a report says `fail`, one of
them holds. `entity_split_suspected` is defined but not emitted in 0.6.0: the
exit/re-entry split check is measured and shown in the report with
`drives_verdict: false`, because it failed its gate on the customer-shaped
panel (protocol 3.30.1).

## Anchor results

An anchor (`paneldx anchor`, then `audit --anchor`) is reported on its own,
whatever it did to the status: lookups asked and answered, `different`
answers, the fail test's p-value and which test was used (`independent_errors`),
the verified upper bound, and an estimate of the mislinked share whose interval
is approximate and drives nothing.

**First question: was the source error measured?** Every anchor verdict is
conditional on the `source_error` recorded in the design. If that number came
from documentation rather than from looking up IDs whose key you trust, treat
an anchor `fail` as a prompt to look, not a finding: in the locked final test a
correct key was wrongly failed up to 45% of the time with a source twice as
noisy as stated. See [Measure your source first](how-it-works.md#measure-your-source-first).

| Anchor verdict | What happens to the key | What to do |
|---|---|---|
| `fail` | `fail / anchor_mislinked`, unless it had already failed for another reason | Read the `different` answers: which IDs, which periods. Several in one period, or the same entities across years, point at a source problem rather than the key. Otherwise the key links rows of different entities. |
| `verified` | `checked_against` gains `anchor_lookups`; an `inconclusive` key becomes `pass / anchor_verified`; a structural `fail` or a damage `warn` stands | Fewer than 10% of IDs are mislinked, at 95% confidence, if the source misses damage at most e of the time. |
| `inconclusive` | Nothing | The lookups could neither fail nor verify the key. More lookups, or a source with a smaller measured error, are the only remedies; never redraw the design. |

A blank answer counts against whichever claim is being made: blanks can stop a
key being verified, but they can never fail one.

## Trap verdicts

### Cumulative counters detected

Reported only when asked for (`audit(counters=True)`, `paneldx audit
--counters`); off by default since 0.7.0, because on real panels it also flags
row numbers, ages, populations and price indices
([limitations](limitations.md#counters)). Check the list before acting on it.

The listed columns look like lifetime totals. Two consequences:

1. A target built from them is autocorrelated by construction, so a model will
   score well for restating its inputs.
2. As features they carry level information, not period information.

Difference them into flows before modelling:

```python
df["new_visits"] = df.groupby(entity)["total_visits"].diff().clip(lower=0)
```

Keep the level too if it is genuinely informative, but do not let it be the only
thing the model sees.

### Fail (R² ≥ 0.99)

The target is nearly deterministic under linear reconstruction. A model
fitted to it can score near-perfectly by restating its inputs.

Look at `top_contributors`. Usually the target is a composite index and the
named columns are its own components. Either drop those components from the
feature set, or use a target that is not computed from them.

### Warn (R² 0.90 to 0.99)

Strongly reconstructible. Sometimes legitimate, when features are genuinely
strong predictors. Often not, when the target shares components with them.

Check how the target was constructed. If any feature appears in its definition,
that is leakage regardless of the score.

Note the check is linear, so a low score does not clear you. A target built from
its features by a non-linear rule can pass.

### Persistence baseline

| R² | Meaning |
|----|---------|
| ≥ 0.95 | Carry-forward explains nearly all variance. Report your model against it, not against zero. |
| 0.70 to 0.95 | Strong baseline. Beating it is the bar. |
| < 0.70 | Real movement to predict. |

An R² of 0.97 does not mean the target is unpredictable. It means the naive
forecast already achieves 0.97, so a model at 0.98 has captured very little.
Report the improvement over persistence, not the raw score.

If the baseline looks weak, check the key verdict first. A broken key makes
carry-forward compare unrelated entities, which makes it look useless when it is
not.

## Working through a report

1. **Key first.** If it fails, nothing below it is trustworthy. Fix and rerun.
2. **Leakage next.** If the target is inside its features, no metric means
   anything until that is resolved.
3. **Counters** (with `--counters`). Difference the real ones, then rerun and see whether the persistence
   baseline changed.
4. **Baseline last.** Whatever it scores is the number your model has to beat.
