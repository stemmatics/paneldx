# Domain packs

Status: design for 0.7.0, implemented in `paneldx/packs/`. Every shipped rule
is **warn-only**: a rule becomes able to fail a key only once its natural
violation rate has been measured on development panels and it has met the
promotion rule written before the run (see "Natural rates" below and
`validation/results/experiments/domain_packs/plan.md`). The development run
could measure one rule on one local panel and promoted none
(`validation/results/experiments/domain_packs/summary.md`). LLM-free: every
rule, name list and registry entry is fixed text in the package.

## Why

Stage 1 decides a key from the file alone, and on a large share of real panels
it cannot. The 0.6.0 held-out run left the external clinical panel
(`mimic_iv_demo_omr`) abstaining on 16 of 22 late-window cases and 9 of 15
partial-corruption cases (`validation/results/held_out/v0.6.0/report.md`), and
the locked final test's Stage 1 arm ran at an inconclusive rate of 0.572
(`validation/results/held_out_2/v0.6.0/report.md`). The strongest route to a
definite answer already exists: a declared invariant or counter
(`invariant_cols=`, `monotone_cols=`, `paneldx/keys.py::_contradicted`) turns
"the data could not decide" into "the data rules this key out". Almost nobody
declares one. They are the user's domain knowledge, and the user has to know
to write it down.

A domain pack writes it down for them, once, for a kind of panel whose rules
are well known: a patient has one date of birth and is not admitted after
death; a laboratory result does not move further between two draws than
biology allows; a ticker is lent out again after a delisting; Sudan's code
named a different territory after 9 July 2011.

## What a pack is

A pack (`paneldx.packs.Pack`) is a named, versioned, immutable set of

- **roles** - the columns it knows how to recognise (`birth_date`, `sodium`,
  `ticker`), each with a kind (date, year, number, category, code), a list of
  normalised column names, optional name patterns, and for codes the registry
  their values belong to;
- **rules** - each with a stable id (`hospital.birth_date_invariant`), one
  sentence, a **source citation**, an optional **expected rate** stated by the
  source for its own population, and an optional **measured natural rate**;
- a **signature** - the roles whose presence makes the pack worth suggesting.

Packs are Python dataclasses rather than YAML: the base install is numpy and
pandas only, and a pack has to be typed, importable and reviewable like the
rest of the code. A user can build their own `Pack` from the same parts and
pass it to `validate_key(..., packs=my_pack)`.

Shipped packs (`paneldx packs` lists them; `paneldx packs NAME` prints every
role and rule with its source):

| Pack | Rules | What it checks | Sources |
|---|---|---|---|
| `hospital` v1 | 11 | birth date, sex and death date invariant; no admission, clinical event or observation period after death; no admission before birth; no overlapping stays; age advances one year a year (±1); visit count never falls; admission not after discharge within a record (data quality) | Hagger-Johnson et al. 2015; Finney et al. 2011; definitional |
| `lab` v1 | 18 | delta checks on ALT, albumin, ALP, AST, bilirubin, calcium, creatinine, glucose, GGT, potassium, sodium, urea, RBC, haemoglobin, haematocrit, MCV, WBC, platelets: relative change between consecutive results within a year inside the published p5-p95 band | Castro-Castro and Sanchez-Navarro 2021 (limits); Nosanchuk and Gottmann 1974, Ladenson 1975, Iizuka et al. 1982, Ovens and Naugler 2012 (method and its limits) |
| `finance` v1 | 6 | CIK, PERMNO, PERMCO, GVKEY and first-listing date invariant within an entity; ticker reassignments from a dated registry | SEC EDGAR; CRSP; Compustat; Jarmin and Miranda 2002 |
| `geography` v1 | 3 | ISO 3166-1 alpha-2 and alpha-3 and US county FIPS codes checked against dated registries of splits, merges, renames and reuse | ISO 3166 Maintenance Agency / ISO 3166-3; U.S. Census Bureau county changes; Federal Register 2022-12063 |
| `education_hr` v1 | 7 | birth year, hire date and enrolment date invariant; tenure and grade level never fall; no observation period ending before the hire date; born before hired | definitional |

## How a pack is selected

**Never silently.** No pack runs unless asked for, so a 0.6.0 call gives a
0.6.0 answer: `packs=None` is the default everywhere.

1. **Explicit**: `validate_key(df, key, time, packs="hospital")`,
   `audit(..., packs=["lab", "hospital"])`, `paneldx audit ... --pack hospital`.
2. **Suggested**: `suggest_packs(df, key, time)` matches every pack's roles by
   name and type. A suggestion is *confident* when at least the pack's
   `min_signature` signature roles (2 for hospital, finance and education_hr,
   3 for lab, 1 for geography, whose code formats are themselves strict) each
   match exactly one column. `audit` always records the suggestions in
   `AuditResult.pack_suggestions`, and the CLI prints confident ones:

   ```
   note: this file looks like hospital (dob -> birth_date, sex -> sex). Not applied.
   Run again with --pack hospital, or --auto-pack, to apply.
   ```

   Nothing is applied to a verdict from a suggestion.

   Measured on the columns of the 13 development and calibration panels, with
   and without the key: no confident suggestion on any of them, so the CLI
   printed nothing. One non-confident suggestion was recorded and was wrong:
   snmesp's `k` (log of real capital stock) matched `lab.potassium`. None of
   the 13 panels belongs to a pack's domain, so how often a suggestion finds
   a pack that does apply is not measured; parity's ISO alpha-3 `country`
   column fits `geography.iso3` when mapped but is not suggested, because
   `country` is not one of the role's names. **Applied in lab v2**: the one-
   and two-character names (`k`, `na`, `ca`, `cr`, `hb`) no longer match
   automatically and are kept for `--pack-map` - `k`, `n`, `w`, `y` and `i`
   are conventional econometric names for capital, employment, wages, output
   and investment. **Not applied**: `country` as a geography name gated by the
   code check, which would need its own evaluation.
3. **Auto, by consent**: `packs="auto"` / `--auto-pack` applies the confident
   suggestions and records `applied: "auto"` on every pack run, so a report
   says how the pack got there.

**Column matching**, per role, in this order:

1. The user's map, `pack_map={"born": "birth_date"}` / `--pack-map
   born=birth_date` (or `born=hospital.birth_date` to name one pack). A mapped
   column is still type-checked, and a map that does not fit, names an unknown
   role or a missing column is an error, not a skip.
2. Exactly one column whose normalised name (lower case, accents removed,
   other characters to `_`) is in the role's names or patterns **and** whose
   values have the role's type: at least 90% of a 500-value sample parse as
   dates; are whole years in 1800-2100; are numeric; have at most 20 distinct
   values (categories); are text or whole numbers (identifiers such as a CIK,
   compared as text so `40730` and `40730.0` are one value); or match the code
   system's format (`[A-Z]{2}`, `[A-Z]{3}`, five digits after restoring lost
   leading zeros, a ticker).
3. Two columns that both fit is an **ambiguity**: the role stays unmatched and
   the report says which columns competed. A guess here would become a verdict.

The period column never plays a role; a key column plays one only if the role
can be a key (a country code can, a birth date cannot). The period itself is
available to orderings as `@time`, read at the start of its period on the
earlier side and at the end on the later side, so an annual panel is never
faulted for something that happened partway through the year it is labelled
with.

## Rule types

Each rule counts the units it could check, the units that broke it, and the
entities responsible (the first ten are named in every report).

| Type | Unit | Broken when | Key-dependent |
|---|---|---|---|
| `Invariant(role)` | entities with the role observed at least twice | more than one distinct value, after normalisation (dates to the day, categories case-folded with declared synonyms such as `male` -> `m`, codes to the registry's form) | yes |
| `Monotone(role)` | steps between consecutive periods of an entity | the value falls | yes |
| `Ordering(earlier, later, scope="row")` | rows | `earlier > later + tolerance` in one record | **no** |
| `Ordering(..., scope="entity")` | entities | the entity's latest `earlier` is after its first `later` (an admission after the death date) | yes |
| `Ordering(..., scope="sequence")` | steps between an entity's distinct records, ordered by `later` | a record's `later` is before the previous record's `earlier` (a stay begins before the last one ended) | yes |
| `DeltaLimit(role, low, high, relative, expected_per_year, window_days)` | steps between consecutive observations, within the window | the change (or change over the earlier value), less `expected_per_year` x calendar years elapsed, leaves `[low, high]` | yes |
| `CodeChange(role, registry)` | distinct codes | a dated registry event touches a code the panel holds inside its span | **no** |

Elapsed time is measured in calendar years (2011-01-01 is 2011.0), not days
over 365.25, so two annual periods are exactly one year apart; age's
tolerance of one year is the rounding to completed years at both
observations. Rules that need dates (`@time` orderings, delta windows, age,
registries) are reported `not_run` with the reason when the period column
cannot be read as dates or years.

A **row-scope ordering** cannot be broken by a wrong key - it reads one record
- so it never touches the key's verdict; it becomes an audit finding
(`pack_data_quality`, `warn`). A **code change** is not a linkage error - the
key is right by the source's own definition and the unit changed under it -
so it becomes a finding (`pack_code_change`, `warn`), never a key verdict. A
**ticker reuse** is the one case where the code genuinely names two
securities; it is still reported as a finding, because whether the panel's
entity is "the security" or "the symbol" is the analyst's call.

### The code-change registries (`paneldx/packs/codes.py`)

Each event is `(kind, effective date, codes before, codes after, note, source)`
with kind `split`, `merge`, `rename` or `reuse`. Against the span of dates in
which each code appears, an event yields:

- a **continuing code across the date** (`SD` before and after 2011-07-09):
  "continues but changes meaning";
- a **reused code across the date** (`CS`: Czechoslovakia to 1993, Serbia and
  Montenegro from 2003; ticker `GM` before 2009 and from the 2010 IPO): "is reused";
- a **retired code used after the date**: "used after it was retired";
- a **retired code before and a successor after** (`ANT` to 2010, `CUW` from
  2011; county `02270` to 2014, `02158` from 2015): one unit split across codes,
  which the key treats as different entities.

ISO events: Burma 1989, Yemen 1990, Germany 1990, USSR 1991, Czechoslovakia
1993, Zaire 1997, East Timor 2002, Yugoslavia to Serbia and Montenegro 2003
(and the alpha-2 reuse of `CS`), Serbia and Montenegro 2006, Netherlands
Antilles 2010, Sudan 2011 - dates are when the change took effect; ISO's
newsletter can follow by weeks or months (about five and a half for Serbia and
Montenegro), which an annual panel cannot see. County
events, each checked against the Census Bureau's change lists: Dade to
Miami-Dade 1997, Clifton Forge 2001, Broomfield 2001, Skagway-Hoonah-Angoon
2007, Prince of Wales 2008, Wrangell-Petersburg 2008, Bedford city 2013,
Shannon to Oglala Lakota 2015, Wade Hampton to Kusilvak 2015, Valdez-Cordova
2019, and Connecticut's counties replaced by nine planning regions in 2022.
The ticker registry holds three documented reassignments (`C`, `T`, `GM`) and
is labelled illustrative; real use should pass the CRSP stocknames history as
extra events (`Registry.with_events`).

## How a rule maps to a verdict

For a rule with `n` units checked and `k` broken (`rate = k / n`):

- **Floor** = the policy's tolerance for a declared column:
  `invariant_violation_rate` (0.02) for invariants, orderings and deltas,
  `monotone_violation_rate` (0.05) for counters - the same numbers a
  user-declared column is held to today.
- **Warning line** = max(floor, 2 x the source's stated rate, the measured
  natural rate's upper bound). The lab limits are the source's p5/p95, broken by
  10% of consecutive results on its population by construction, so their
  warning line is 20%.
- **Contradiction line** = max(floor, 2 x the measured natural rate's upper
  bound). It exists only for a rule whose natural rate was measured.

| Outcome | Condition | Effect on the key |
|---|---|---|
| `too_few` | `n` below `minimum_entities` (20) for entity rules, `minimum_steps` (20) for step rules | none |
| `held` | not `warning` or `contradiction` | none; a rule that holds is **not** counted as support |
| `warning` | rate above the warning line **and** a binomial test of `k` against the warning line at `alpha` (0.05) | `warn / pack_rule_violated` (verification `damage_suspected`) from `pass`, `inconclusive`, or a `warn` that names no damage |
| `contradiction` | rate above the contradiction line **and** a binomial test of `k` against the natural rate's upper bound at `alpha` | `fail / pack_rule_broken` |
| `not_run` / `flagged` | a role not matched; dates not readable / a registry event in span | none (`flagged` is an audit finding) |

Pack rules are counted before the measurement - they read only the rows, so a
bad `--pack-map` fails before a measurement is paid for - and applied to the
verdict after it and before the anchor, so the measurement still runs and is
still reported. An existing `fail` (duplicate cells, a
declared column, a row numbering) keeps its own reason, the more specific
finding; the pack results sit beside it. An anchor's exact tests are applied
last, as in 0.6.0. The verdict sentence always says what the key read without
the pack (`Without the pack the key read pass (supported)`), and the
binomial test is what stops one broken entity among 38 - 2.6%, over a 2% line,
and what a 2% rate gives about half the time - from warning.

**A rule that holds adds nothing.** Holding a curated rule is not evidence the
key is right; the measurement already counts any column that does not change
within an entity, and counting it twice would turn packs into a route to
`pass` that has never been measured. Packs can only move a verdict towards
damage.

**`pack_rule_violated` is in `paneldx.verify.DAMAGE_REASONS`**, so the
benchmark harness would count it as a flag; the harness runs no pack, so no
recorded result moves.

## Natural rates: what they are and how they are measured

The **natural violation rate** of a rule is how often it is broken on panels
whose key is correct - data-entry errors, re-hires, gender re-registration,
retrospective corrections of a death date. It is the line between "this file
has typos" and "this key mixes people". It cannot be read off the literature
for a panel in general, so it is measured.

**No rule in this release carries a natural rate**, and every report says so
("natural rate not measured on development data"). Without one a rule can
warn and cannot fail a key. The one rate stated by a source - the lab limits'
10% on the Bellvitge 2018 inpatient population - raises the lab warning line
and is never used as a natural rate.

The development run (plan `validation/results/experiments/domain_packs/plan.md`,
committed before it; results in `summary.md`, `results.csv` and `run.json`
beside it) could only use the local development and calibration panels, and
those are econometric, sensor, retail and utility panels. One rule found a
column:

| Pack | Rules | Measured | Natural rate (one-sided 95% upper) | Contradiction-capable |
|---|---|---|---|---|
| hospital | 11 | `age_advances_with_time` on laborsupply (PSID, 4,788 annual steps); the other 10 have no local panel | 25 of 4,788 steps, 0.52% (0.73%) | no: one panel, one family (needs two of each) |
| lab | 18 | none: no local panel holds an analyte | - (source states 10% on its own population) | no |
| finance | 5 invariants + 1 registry | none: no local panel holds a permanent security id | - | no |
| geography | 3 registries | not applicable: registries never move a verdict | - | - |
| education_hr | 7 | none: no birth year, hire date, enrolment date, tenure or grade column | - | no |

Of the 25 natural breaks of the age rule, 24 are a single step of 2 or 3
years either way (recording or interview timing), one a fall of 19 years.
Under the shipped warning line (2%) the rule holds on the correct key and on
all 161 correct-key variants (attrition, gaps, missing keys and periods). On
planted damage it warned on every within-period shuffle, the positional
rekey and every late-window case, on partial corruption from 5% of entities
and entity merges from 5%, and on no entity split (each half of a split is
one person, so its ages stay consistent). Applying the pack cut unsafe
acceptance on laborsupply's broken-key cases from 63.2% to 28.7%, with no
false rejection. With the candidate rate installed (a copy, not shipped) it
would have contradicted all ten shuffles and no correct-key case - but the
promotion rule needs two panels from two families, so it stays warn-only.

How rates are measured (`plan.md` sections 4 and 5):

1. On **development** panels only, under their documented correct key, with
   no corruption applied, after the role mapping has been written down per
   panel in the plan.
2. Per rule and panel, `k` and `n` exactly as the shipped code counts them
   (`run_packs`), and a one-sided 95% Clopper-Pearson upper bound.
3. A rule's candidate `NaturalRate` is the **largest** upper bound U across
   its panels, recorded with `n`, the panel ids and the method.
4. It is written into the rule, as a new pack version that every report
   names, only if all of: measured on at least two panels from two families
   with at least 1,000 units in total; U at most 0.25; with the candidate
   installed, no contradiction on any correct-key case of the corruption plan;
   and a contradiction on every within-period shuffle. Otherwise the rule
   stays warn-only and its numbers are published here only.

## Avoiding circularity

- **Rules before data.** The rules, names, limits and registries in this
  release were written from the cited sources before any panel was evaluated
  with them. The pack version (`v1`) and a hash of `paneldx/packs/` were
  recorded in the plan before the first measurement, and the run refuses to
  start if the hash differs; the measurement changed no rule.
- **Limits are not fitted.** Delta limits are copied from the published table;
  floors are the policy's existing declared-column tolerances; the factor of
  two and the binomial test at `alpha` are fixed here. Development data sets
  only the natural rates, and only by the procedure above.
- **Held-out data is never used.** The held-out, held_out_2 and external panels
  (`validation/manifests/datasets.json`, all roles), the held_out_3
  registration, the prevalence registry and the natural-experiment cases are
  excluded from rate measurement and from any change to a rule. If a rule is
  changed after any of them has been looked at with a pack, that is a new pack
  version and its rates are measured again on development data.
- **Registries are records, not detections.** The geography and ticker
  registries are built from the same official change lists that the
  natural-experiments study (`exp/natural-experiments`) uses as truth. A
  registry flag on one of its panels is a lookup in the official record and
  must be scored as such, never as Stage 1 detecting a broken ID. With packs
  off, the default, nothing in that study changes.
- **One direction.** Because a rule that holds adds nothing, a pack cannot
  manufacture `pass`; the only verdicts it can produce are ones a correct key
  would get at the measured natural rate with probability at most `alpha`
  (contradiction) or a stated warning.

## Prior art

- **Delta checks.** Comparing a patient's result with their previous one to
  catch a specimen filed under the wrong patient is the original
  "patients as their own controls" idea (Nosanchuk and Gottmann 1974,
  doi:10.1093/ajcp/62.5.707; Ladenson 1975, doi:10.1093/clinchem/21.11.1648),
  extended to several analytes at once by Iizuka, Kume and Kitamura (1982,
  doi:10.1093/clinchem/28.11.2244), who name specimen mix-up the most frequent
  and serious laboratory error. Limits are local: there is no
  one-size-fits-all table (CLSI EP33, 2016; Straseski, ADLM Scientific Short,
  2011). Ovens and Naugler (2012, doi:10.4103/2153-3539.93402) found
  single-analyte delta checks insensitive to an individual mix-up except for
  creatinine - one reason a pack reads a **rate** across the panel rather than
  one step. The shipped limits are Castro-Castro and Sanchez-Navarro's (2021,
  doi:10.1515/almed-2020-0114) p5/p95 of relative change between consecutive
  inpatient results, chosen because they are relative (no unit conversion) and
  published per analyte with their derivation. MCV and sodium (±4%) are the
  tightest limits, though not the most effective: in the same study potassium
  and albumin caught the most mix-ups, and sodium limits are known to catch few
  (Straseski 2011).
- **Implausible scenarios in hospital data.** Hagger-Johnson et al. (2015,
  doi:10.1111/1475-6773.12272) screened English Hospital Episode Statistics
  for linkage errors with six clinically implausible scenarios - re-admission
  after death, simultaneous admissions at different hospitals, multiple birth
  episodes among them - and found them in 0.1% of 507,778 infants. The hospital
  pack's orderings are those scenarios restated as rules on a panel.
- **Identifier error detection.** Finney et al. (2011,
  doi:10.1186/1472-6947-11-7) link 250 million UK hospital records by
  high-cardinality identifiers and then use graph structure to find erroneous
  ones; demographic fields such as date of birth are what make an identifier's
  history checkable.
- **Recycled identifiers.** Jarmin and Miranda (2002, CES-WP-02-17) build the
  Longitudinal Business Database because Business Register identifiers change,
  so establishment histories have to be relinked. Tickers
  are the securities version: exchanges reassign them, which is why CRSP keys
  its files by the never-reassigned PERMNO and the SEC by CIK.
- **Code lists.** ISO 3166-3 records formerly used country codes, including
  alpha-2 codes later reused (`CS`, and also `AI`, `BQ`, `GE` and `SK`; the
  registry records the reuse of `CS` only). The Census Bureau's "Substantial
  Changes to Counties and County Equivalent Entities" lists the substantial
  FIPS changes since 1970, not every one.

## API and command line

```python
from paneldx import validate_key, audit, to_json
from paneldx.packs import suggest_packs, PACKS

rep = validate_key(df, "patient_id", "year", packs="hospital",
                   pack_map={"born": "birth_date"})
rep.status, rep.reason          # e.g. ("warn", "pack_rule_violated")
rep.packs.runs[0].matches       # role -> column, how it was matched, or why not
rep.packs.warnings              # key-dependent rules over their warning line
rep.pack_before                 # what the key read without the pack

audit(df, "year", key="patient_id", packs="auto")   # only with consent
suggest_packs(df, "patient_id", "year")             # never applied
```

```
paneldx packs                     # list packs
paneldx packs lab                 # every role and rule, natural rate and source
paneldx audit visits.csv --time year --key patient_id --pack hospital \
    --pack-map born=birth_date --json out.json --html out.html
paneldx audit visits.csv --time year --key patient_id --auto-pack
```

The text report adds one line per pack (`pack hospital v1 (explicit):
dob->birth_date, ...`) and one per rule that ran; the HTML key card has the
same rows; the JSON key carries `packs` (every role with its column or the
reason it has none, every rule with its outcome, counts, lines, natural rate,
examples and source) and `pack_before`. All three show nothing new when no
pack was asked for (`"packs": null` in JSON).

## Limits

- Wide panels only for the lab pack: one column per analyte. A long table
  (analyte, value) has to be pivoted first.
- The lab check is univariate. Iizuka's multivariate delta check is the
  obvious next rule type; it is not here.
- A delta check sees mislabelling draw by draw, not a clean relabel. When two
  patients' labels swap from one date on, each history crosses between people
  at one step only, and one step in ten breaking a p5/p95 limit is what correct
  data does anyway (tests: `test_lab_delta_check_holds_on_clean_results_and_fires_on_a_mixup`).
  An invariant (date of birth) or an entity-scope ordering (death) is what
  catches that kind of mix-up.
- An age frozen at its first value stays within the one-year tolerance at every
  annual step; only an age that jumps (a different person's) breaks the rule.
- Registries are short on purpose; a code absent from a registry is not
  evidence that nothing happened to it.
- A rule that holds says nothing; a pack can only report damage.
- Packs change `inconclusive` and `pass` into `warn` at most: no rule has met
  the promotion rule. Ten of the eleven hospital rules and every lab, finance
  and education_hr rule have never been run on a real panel of their domain;
  the one measurement is a person panel from economics (PSID).
