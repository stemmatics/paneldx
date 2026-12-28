# Natural experiments: registration criteria

Written and committed before the case registry (`cases.json`), the runner
(`validation/harness/natural.py`) and the preregistration (`plan.json`). A rule
changed after this commit is an amendment: dated, appended at the end, and
applied to every case, not only to the ones registered after it.

## 0. The question

Reviewers of Paper 1 ask: *show paneldx catching a real broken ID, not one you
planted.* Every benchmark so far damaged real panels synthetically. This study
uses IDs whose meaning changed in the world, inside public panels that kept the
same code across the change, where an official, dated record of the change
exists independently of paneldx and of the panel's values.

The run happens once, after the paneldx 0.7.0 method freeze (LLM-free Stage 1
and Stage 2 only), at the commit named in `plan.json`, and is published as found.

Disclosure: before this file was committed, documentation was read to learn
whether the study is feasible: the Correlates of War state-system membership
list (`states2016.csv`), the NMC v6.0 codebook, the Census Bureau's lists of
substantial changes to counties (1990s, 2000s, 2010s, 2020s), and issuer and
fund pages on ticker changes. No panel value was looked at. Section 2 applies
to everything before and after this commit; what was seen is recorded in
`cases.json` (`seen`).

## 1. What a case is

A **case** is one ID in one panel, with:

1. **A public panel** keyed by an entity code and a period, downloadable without
   credentials, registration or a signed agreement, under a licence or terms that
   allow research use. The panel is prepared by a deterministic script from raw
   files whose SHA-256 is recorded.
2. **A documented change in what the ID refers to**, at a dated point inside
   the panel's period range, recorded by an official source: the issuer of the
   code, the statistical agency or registry that maintains the code list, the
   government act that made the change, or the exchange or issuer that
   reassigned a ticker. Encyclopedias and news are context, never the record.
3. **A panel that keeps the code across the change**: the publisher's own
   documentation says (or its code list shows) that the code continues and that
   values follow the entity as it was at each date. A panel whose documentation
   says it back-casts to current boundaries, harmonises the series, or gives the
   successor a new code is not eligible for that case (it may still serve as a
   negative control or be listed as considered and excluded). This is checked on
   documentation only, never on values.

Kinds (at least four must be represented):

| kind | example |
| --- | --- |
| `territorial` | a state splits, merges, or absorbs another; one code continues (country-year panels) |
| `county_fips` | a US county gains or loses territory, or absorbs an independent city, under an unchanged FIPS code |
| `ticker_recycle` | an exchange ticker passes from one issuer to an unrelated one |
| `register_code_reuse` | a registry code (for example an airport location identifier) moves to a different facility |

## 2. What may and may not be looked at before the run

Allowed, and recorded in `cases.json` under `seen`:

- documentation: codebooks, code lists, change lists, notices, filings, press
  releases, metadata pages, licences;
- panel schema: column names and dtypes; row count; the list of distinct IDs and
  the distinct periods; whether a registered case ID is in the ID list;
- SHA-256 and byte size of every raw and prepared file;
- runtime measured on synthetic frames of the same shapes.

Forbidden until the run:

- running paneldx (`validate_key`, `audit`, `draw_anchor`, the CLI), the benchmark
  harness, the real-source harness or `natural.py` on any registered panel;
- looking at any value of any registered ID, at rows, plots or per-ID summaries,
  and in particular at values around a change date;
- choosing or dropping a case, a window or a column because of how paneldx or
  the values would behave.

An accidental exposure is recorded in `seen`. A case whose own values were seen
is excluded and listed with the reason. A panel family exposed in this way is
dropped if the exposure touches any registered ID.

## 3. Truth labels

The truth of each case comes from the official record alone.

- `merge`: from the change on, the ID's rows also cover another entity (an
  absorbed state, county or city).
- `split`: from the change on, part of what the ID covered is under another ID or
  outside the panel.
- `merge_and_split`: both, at one or several dated changes.
- `recycle`: the code passed to an unrelated entity, with or without a gap.
- `recode` (secondary kind): the same entity continues under a new code; each
  code's rows are one entity, and the entity is split across two IDs. Scored
  separately and never pooled with the cases above.

Primary cases are those labelled `merge`, `split`, `merge_and_split` or
`recycle`: their ID's rows belong to two or more entities.

## 4. Negative controls

IDs paneldx must not flag, each with an official dated record that the entity
did **not** change while something else did:

- `rename`: the name changed, the code and the entity did not;
- `shock`: a documented real event moved the ID's values sharply (war, disaster,
  a stock split) while the entity stayed the same;
- `gap`: the same entity left the panel and came back;
- `recode_group`: a whole set of codes ended and another set began covering
  different units (each ID is one entity, and no ID continues another).

## 5. Exclusions

Not eligible as a panel, family or second source, whether as case or control:

- everything in `validation/manifests/datasets.json` (all roles) and its families,
  and the second sources of the real-source and `held_out_2` work: plm, AER and
  wooldridge Rdatasets; Penn World Table (any mark); PSID; NLSY; FARS; FBI UCR
  state murder rates; FRED/BLS CES state employment; BLS LAUS (any geography);
  the CDC Tax Burden on Tobacco; World Bank WDI (every indicator); IMF World
  Economic Outlook; BEA regional accounts; Census Bureau population estimates;
  UN World Population Prospects; UCI Beijing air quality, Online Retail II,
  ElectricityLoadDiagrams; MIMIC-IV; PopNet;
- the families reserved for `held_out_3`: NCES Common Core of Data and the state
  education agency enrollment files, FDIC BankFind and call reports, FFIEC NIC,
  IPEDS, CMS nursing home provider information, FAOSTAT, USDA FAS PSD, Eurostat
  NUTS-2 regional population;
- anything registered on `exp/held-out-3` or `exp/prevalence-registry` when this
  study's registry is committed (checked with `git show <branch>:<path>` and
  recorded in `cases.json`).

A panel is not excluded for being related to one of these by subject (for
example country-year data) when its issuer, series and code list differ.

## 6. Windows and the unregistered-change rule

A panel may be cut to a period window chosen from documentation, before any
value is seen, so that the registered changes are the documented changes of
that kind in the window (for example, post-1945 country-years, where nineteenth-
century unifications would otherwise be unregistered breaks). Changes the
documentation lists inside the window are registered as cases when they meet
section 1, and listed under `documented_not_registered` with the reason when
they do not (too small to matter on the panel's own scale, or the panel's
handling is undocumented).

paneldx flags on IDs that are neither cases nor controls are reported as
`other_flags`, never as false alarms or detections; after the run each is looked
up in documentation and labelled, and that labelling is marked exploratory.

## 7. Stage 2: the official record as the lookup

For each panel the lookup a user would make (does this ID's history belong to
one entity?) is answered from the registered official records alone: "not one
entity" for an ID with a registered primary change strictly inside the span of
its rows (first period < change <= last period), "one entity" otherwise. The
answer never reads the panel's values. Its false-alarm rate on correct IDs is
bounded by the registration's own errors; its miss rate by unregistered
changes. Both are disclosed in `plan.json`, which also fixes the stated source
error, budgets, seeds and rules before the run.

## 8. Scoring (definitions; numbers in `plan.json`)

- **Named (Stage 1)**: paneldx's shipped output names the ID, either as flagged
  by the contamination fit (stranger probability at least 0.5), or in a split
  pair whose period lies inside the case's change window.
- **Caught (Stage 1)**: named, and the key's status is `fail`, or `warn` with a
  damage reason (`partial_discontinuity`, `entity_discontinuity`).
- **Caught (Stage 2)**: the anchor's `fail` on the panel, under the plan's
  stated source error and rule.
- **False alarm**: a negative control named as above; separately, a negative
  control named in a split pair (the split check never drives a verdict).

## 9. Reporting

Every registered case and control is reported, caught or missed, flagged or
not, in one table, with panels kept apart and never pooled with the benchmark.
No re-run, no new case, window, column, tolerance or threshold after the run
starts. Infrastructure failures are re-run with the same code and bundle and
recorded.
