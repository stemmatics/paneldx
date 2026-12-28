# Prevalence study: candidate registration criteria

Written and committed **before any candidate was collected**. The registry
(`candidates.json`) and the record of everything considered and turned away
(`excluded.json`) are produced by applying these rules mechanically, in the
order given. A rule changed after collection starts is an amendment: it is
dated, appended to the end of this file, and applied to every dataset
considered, not only to the ones that follow it.

The study asks how often the entity ID column of a real public panel dataset
stops referring to one entity over time. The registry is the population of
that study. Its credibility depends on two things fixed here: the population
was chosen without looking at the answer, and it stays out of any data the
0.7.0 LLM features are trained or tuned on.

## 1. What may and may not be looked at

Allowed, and recorded per dataset in a `seen` field:

- platform metadata: title, subtitle, description, tags, owner, licence,
  version, update date, download and vote counts, file listings and sizes;
- schema: column names and declared or pandas-inferred dtypes;
- counts needed to decide whether the file is a panel: number of rows, number
  of columns, number of distinct non-missing values in the inferred entity
  column, number of distinct non-missing values in the inferred time column;
- SHA-256 of every downloaded file;
- a hashed value fingerprint of every downloaded file (column-name-set hash and
  a bottom-k sketch of normalised row hashes), computed by
  `scripts/check_training_leakage.py fingerprint` and never displayed as values.

Forbidden until the run authorised by the plan (`plan_draft.md`), which
starts only after the 0.7.0 method freeze:

- running paneldx on a candidate in any form (`validate_key`, `audit`, the CLI,
  the validation harness, any benchmark profile);
- printing, plotting or otherwise looking at individual values of the entity
  or time column, or at rows;
- any per-entity or per-(entity, period) statistic: duplicate checks, rows per
  entity, periods per entity, balance, gaps, entities entering or leaving;
- any count derived from two of the allowed counts (for example rows divided
  by entities). The three counts are recorded side by side and nothing is
  computed from them at registration.

Panel-ness is judged on schema and on the three counts only. A dataset whose
ID turns out at run time to identify rows rather than entities is handled by
the pre-specified run-time eligibility rule of the plan, not by an inspection
now: excluding datasets on how often their IDs repeat would exclude exactly the
most fragmented keys and bias the rate the study estimates.

## 2. Sources and discovery

Four source types, so the population is not one platform's sample:

| source_type | sources |
| --- | --- |
| `kaggle` | Kaggle datasets, through the authenticated Kaggle CLI |
| `government_portal` | Socrata-based US federal, state and city portals (Socrata discovery API), data.gov CKAN, World Bank API (databases other than WDI), OECD SDMX, Eurostat SDMX, UK ONS API, data.gouv.fr |
| `research_archive` | Harvard Dataverse search API, OpenML, Zenodo, UCI Machine Learning Repository |
| `r_python_collection` | Rdatasets (every package except plm, AER and wooldridge), statsmodels and other Python dataset modules |

Discovery uses fixed query lists, recorded with their date in the registry's
`discovery` block. For Kaggle the queries include *panel, longitudinal, panel
data, yearly by country, by state, by county, firm year, company annual,
patient visits, repeated measures, time series by id, annual statistics,
season stats, monthly by store, station daily, school year*, each run with
`--sort-by votes` and paged. Every dataset a query returned and that was
examined gets an entry in either the registry or `excluded.json` with a reason.

Processing order, which settles ties and quotas: source types in the order of
the table above; within a source, the order the source returns (Kaggle by
votes, descending); within a dataset, files in lexicographic path order.

## 3. Unit of registration

One candidate is one tabular file from one dataset. If a dataset has several
files that qualify, the first qualifying file in lexicographic path order is
registered and the rest are not (they share the dataset's family). At most
five files per dataset are examined.

Tabular formats: `.csv`, `.tsv`, `.tab`, `.txt` (delimited), `.xlsx`, `.xls`,
`.parquet`, and SDMX-CSV or JSON responses of statistical APIs, which are stored
as received and converted to a table by a rule fixed in the plan.

## 4. Inclusion criteria (all must hold)

1. **Long format with an entity column and a time column identifiable from
   metadata or schema.** Declared columns are used when the source declares
   them (SDMX dimensions, UCI variable roles, Rdatasets documentation).
   Otherwise both are inferred by the name rules of section 5. Wide files with
   periods as columns are excluded (`wide_format`); they are not reshaped.
2. **At least 20 entities and at least 4 periods**: distinct non-missing
   values of the entity column (or of the composite key, for SDMX-style data)
   and of the time column.
3. **Tabular file under 2 GB.** Files under 200 MB are downloaded where the
   licence allows (section 7) and their SHA-256 fixed. Files from 200 MB to
   2 GB are registered with URL, size and the source's version or metadata
   hash, without download. Files of 2 GB or more are excluded (`too_large`).
4. **Licence allowing research use.** The licence is recorded as stated by the
   source. A missing, "unknown", "other" or "© original authors" licence is
   registered with `licence.unclear = true`, not excluded. A dataset is
   excluded (`licence_forbids`) only when its terms forbid research use or
   access requires credentials, registration or a signed agreement.
5. **Real data.** Datasets described as synthetic, simulated, generated, fake
   or mock are excluded (`synthetic`), as are files of model output or
   forecasts only.
6. **Not already used by this project**, and not of a used family (section 6).
7. **Not reserved for another locked split.** Families reserved for the 0.7
   `held_out_3` split are excluded (`reserved_held_out_3`): NCES Common Core of
   Data (`nces_ccd`) and the state education agency enrollment files used as
   its second source, FDIC BankFind / call reports (`fdic_call_reports`),
   FFIEC NIC (`ffiec_nic`), IPEDS (`ipeds`), CMS nursing home provider
   information (`cms_nursing_home_compare`), FAOSTAT (`faostat`), USDA FAS PSD
   (`usda_psd`), Eurostat NUTS-2 regional population.

## 5. Name rules for entity and time columns

Column names are normalised: lower case, accents removed, every run of
non-alphanumeric characters replaced by `_`, leading and trailing `_` removed.

**Never an entity or time column:** `rownames`, `index`, `unnamed_*`, `x`
(Rdatasets row index), empty names, and names of row or event identifiers:
`row_id`, `record_id`, `obs`, `observation`, `transaction_id`, `order_id`,
`invoice*`, `trip_id`, `event_id`, `incident_id`, `match_id`, `game_id`,
`ticket_id`, `uuid`.

**Time column**, first match wins, by rule then by column order:

1. exact: `year`, `yr`, `yearid`, `year_id`, `fiscal_year`, `fy`, `survey_year`,
   `school_year`, `academic_year`, `season`, `time_period`, `period`, `date`,
   `time`, `month`, `year_month`, `yearmonth`, `quarter`, `year_quarter`,
   `week`, `wave`, `round`, `visit`, `day`, `annee`, `mois`, `jahr`, `ano`,
   `anio`, `datum`, `fecha`, `trimestre`;
2. suffix or prefix: `*_year`, `year_*`, `*_date`, `date_*`, `*_month`,
   `*_period`, `*_time`, `*_quarter`, `*_week`, `*_season`;
3. a column the reader parsed as a datetime dtype.

A wave, visit or round column is a time column for repeated-measures data.

**Entity column**, first match wins, by rule then by column order, and never
the chosen time column:

1. exact: `id`, `entity`, `entity_id`, `unit`, `unit_id`, `country`,
   `country_code`, `countrycode`, `country_name`, `iso3`, `iso_code`, `iso`,
   `iso3c`, `iso_a3`, `ccode`, `cowcode`, `geo`, `ref_area`, `state`,
   `state_code`, `state_name`, `statefip`, `stfips`, `fips`, `county`,
   `county_fips`, `county_name`, `region`, `province`, `district`,
   `municipality`, `city`, `commune`, `code_commune`, `code_insee`,
   `departement`, `code_departement`, `firm`, `firm_id`, `company`,
   `company_id`, `gvkey`, `permno`, `cik`, `ticker`, `symbol`, `stock`, `bank`,
   `team`, `team_id`, `teamid`, `club`, `player`, `player_id`, `playerid`,
   `athlete`, `driver`, `driverid`, `school`, `school_id`, `patient`,
   `patient_id`, `subject`, `subject_id`, `person_id`, `pid`, `individual`,
   `household`, `hhid`, `station`, `station_id`, `site`, `site_id`,
   `sensor_id`, `store`, `store_id`, `product_id`, `item_id`, `sku`,
   `hospital`, `provider_id`, `agency`, `airport`, `airline`, `route`,
   `name`;
2. suffix: `*_id`, `*_code`, `*_fips`, `*id` where the stem is a word of
   rule 1 (`countryid`, `stateid`, ...);
3. no other rule. A file with a time column but no entity column by these rules
   is excluded (`no_entity_column`).

**Declared columns override the name rules.** For SDMX-style data (OECD,
Eurostat, ONS), the time column is `TIME_PERIOD` (or the source's declared time
dimension) and the entity is the composite of every other dimension column;
the geographic dimension is recorded as `entity_column_primary`. For UCI the
variable with role `ID` and the variable of type `Date` are used when
declared. For Rdatasets, the documented panel index (`index = c(...)`) or the
documented "id"/"time" variables are used when the documentation names them.

The chosen columns, their basis (`declared` or `name_rule:<n>`) and the
alternatives that also matched are recorded.

## 6. Families and project exclusions

Every candidate gets a `family_id`: datasets drawn from the same underlying
source series share one. Rules, in order:

1. a known upstream series named in the title, description or file names gets
   that upstream's family (for example `gapminder`, `owid_covid`,
   `jhu_csse_covid`, `world_happiness_report`, `lahman_baseball`,
   `ergast_f1`, `fifa_ratings`, `bls_laus`, `world_bank_wdi`);
2. the same Rdatasets item name in two packages is one family;
3. on Kaggle, Zenodo and Dataverse, two files with the same normalised column
   set of five or more columns are one family;
4. otherwise the dataset is its own family (`<source>:<ref>`).

At most **one candidate per family**: the first in processing order is
registered, later ones are excluded (`same_family_duplicate`).

**Excluded as already used by this project** (`project_used`), with every
dataset and family in `validation/manifests/datasets.json` (all roles,
including `held_out`, `held_out_2`, `external`, `case_study` and
`excluded_candidates`):

- the plm, AER and wooldridge Rdatasets packages in full, and any copy of their
  datasets elsewhere (Grunfeld, EmplUK, Produc, Gasoline, Cigar, Crime,
  LaborSupply, Parity, Snmesp, SumHes, Males, USSeatBelts, Municipalities,
  airfare, jtrain, murder, Guns, Fatalities, Wages, RiceFarms);
- Penn World Table (any mark), PSID, NLSY, FARS traffic fatalities, FBI UCR
  state murder rates;
- the second sources of the real-source panels: FRED / BLS CES state nonfarm
  employment, BLS LAUS unemployment (any geography), the CDC Tax Burden on
  Tobacco (data.cdc.gov `7nwe-3aj9` and any copy of Orzechowski and Walker),
  PWT 5.6;
- held_out_2 and its second sources: World Bank WDI (every WDI indicator, since
  they share one database and one economy code list), IMF World Economic
  Outlook, BEA regional accounts, Census Bureau population estimates, UN World
  Population Prospects;
- UCI Beijing multi-site air quality, Online Retail II, ElectricityLoadDiagrams
  2011-2014, MIMIC-IV (demo or full), PopNet.

World Bank databases other than WDI are eligible, one indicator per database,
with `shared_id_system = "world_bank_economy_codes"` recorded so the analysis
can report the rate with and without them.

## 7. Downloads

Files under 200 MB are downloaded into
`tests/validation/data/prevalence/<candidate id>/` (gitignored) where the
source's terms permit downloading for analysis: an open licence, or a platform
whose terms of use permit download (Kaggle, public government portals) when the
dataset's own licence is unclear. Nothing is redistributed. Downloads are
capped at 6 GB in total; beyond that, files are registered by URL, size and
version as if they were over 200 MB. Downloaded files are treated as untrusted
input: read with pandas only, never executed.

## 8. Quotas and stratification

Target 300-500 registered candidates. Per source type, at most 175 (Kaggle and
government portals) and 125 (research archives and R/Python collections). At
most 3 candidates per Kaggle owner and at most 40 per individual portal or
archive. Each candidate gets one domain from: economics, health, education,
environment, sports, business, transport, other, assigned by keyword rules on
title, subtitle and tags in this priority order: sports, health, education,
transport, environment, business, economics, other. Eligible datasets beyond a
quota are recorded in `excluded.json` as `quota_reached`, not silently
dropped.

## 9. Freezing

The registry is frozen at the commit that adds it. Later additions are a
dated amendment with their own commit, made before any run, and reported
separately. Every candidate, its family and its fingerprint go into
`llm_training_exclusion.json` in the same commit.

## Amendments

All amendments were made on 2026-11-29 and 2026-11-30, during collection,
before the registry was assembled or committed, and before anything was run on
any candidate. Each one changes how a rule is applied, and each is applied to
every dataset considered, including the ones examined before it.

**A1. Record-keeping timestamps are not observation periods.** These columns
are added to the *never an entity or time column* list: names containing
`modified`, `created`, `updated`, `uploaded`, `published`, `scraped`,
`retrieved`, `crawled`, `last_update(d)`, `load_date` or `timestamp` as a
`_`-separated token; names ending in `_at`; and birth dates (`dob`,
`date_of_birth`, `birth_date`, `birthday`, `birth_year`, `year_of_birth`).
Reason: the first Kaggle file examined (a Wikipedia article dump) qualified on
`date_modified`, which dates the record, not a period of observation.
Application: the pass that produced the registry (A12) applied A1 from its
first dataset.

**A2. More held_out_3 reservations.** The held_out_3 registry added these
families after section 4 was written: `ncua_call_reports`,
`irs_soi_county_income`, `physionet_eicu_crd_demo`, `gss_panel`,
`wa_ospi_enrollment`, `ffiec_cdr_call_reports`. They are excluded as
`reserved_held_out_3` and checked against the recorded metadata of every
dataset considered. Eurostat NUTS-2 regional population stays excluded as
originally written, although held_out_3 no longer reserves it.

**A3. Quotas inside the government-portal stratum.** Section 8's caps would
let the first portal in processing order fill the government stratum alone.
Sub-caps: Socrata portals 60 in total, World Bank 20, OECD 20, Eurostat 30,
ONS 20, data.gouv.fr 25 (175 in all). How the per-portal cap of 40 is counted:
per Socrata domain, per R package for Rdatasets, per owner on Kaggle (where the
stricter cap of 3 applies, and the whole platform is bounded by its 175), and
per source elsewhere. data.gouv.fr gets the same cap of 3 per publishing
organisation that Kaggle has per owner.

**A4. Processing order for sources without a relevance ranking.** Rdatasets,
the Eurostat table of contents and OECD dataflows are processed in SHA-256
order of their identifier (`package/item`, dataset code,
`agency,id,version`). The others are processed in the order they return:

- UCI and OpenML by numeric id;
- ONS in its listing order;
- World Bank by source id;
- Kaggle, Socrata, data.gouv.fr, Dataverse and Zenodo query by query, in the
  query order listed in `candidates.json` (`discovery`), each query's results
  in rank order.

Each source is examined over a fixed prefix of that order, recorded in
`candidates.json` (`discovery`). Each prefix was sized from the source's
quotas, before the pass that produced the registry (A12). Datasets beyond a
prefix were never examined. They are counted in `discovery` and are not in
`excluded.json`.

**A5. Family rule 3 also covers Socrata, within one portal.** One portal
publishing the same table once per year (for example, annual salary
snapshots) is one series.

**A6. Rdatasets documentation.** For rule 1, each qualifying Rdatasets item's
documentation page is read (metadata), and the family rules are applied to its
text. Two copies that no rule names are aliased explicitly: Ecdat `Fatality`
(AER `Fatalities`, project-used) and Ecdat `Cigarette` (AER `CigarettesSW`,
from a package excluded in full).

**A7. Archives and files without a schema.** A `.zip` file is unpacked and its
members are examined as files, in lexicographic order. A file of 200 MB to
2 GB whose source publishes no schema (Kaggle, Zenodo, Dataverse, data.gouv.fr)
cannot meet criterion 1 without a download, so it is recorded as
`schema_unavailable_over_200mb` and the next file is examined. Socrata
publishes schemas, so its counts come from the API (`count(*)` and
`count(distinct column)`). A Socrata file is downloaded when its estimated
size is under 200 MB; otherwise it is registered by URL and version.

**A8. World Bank.** These sources are excluded:

- source 2 (WDI) and source 57 (WDI archives), both family `world_bank_wdi`;
- source 40 (population estimates and projections), the series of the
  held_out_2 panel;
- any indicator whose code is also a WDI indicator code.

Sources with four or more concepts are not an entity x time layout and are
recorded as such. For each other source, up to three indicators are tried in
SHA-256 order of indicator id, and the first that qualifies is registered. The
raw API response is kept and hashed. The registered file is its flattening to
`country_id, country_name, countryiso3code, date, value, indicator_id`.

**A9. OpenML versions.** Several versions of one OpenML dataset name are one
family.

**A10. Where the caps and deduplication run.** Every source was examined by
parallel workers over its fixed prefix. Owner, publisher, portal, source and
source-type caps, and family deduplication, are therefore applied when the
registry is assembled, in processing order, not while the datasets are
examined. The registered set is the same as a serial pass over the same
prefixes would give.

**A11. Reserved for the natural-experiments study.** The natural-experiments
study (branch `exp/natural-experiments`, `validation/natural/`) reads the
Correlates of War state-system and National Material Capabilities files, and
the Census Bureau's lists of substantial changes to counties. Its case
registry (`validation/natural/cases.json` at commit `5354931`, read with
`git show`) adds four panels:

- COW NMC v6.0;
- BLS QCEW county annual averages;
- FINRA Reg SHO short-sale volume;
- the ASA Data Expo 2009 copy of BTS airline on-time performance.

Anything drawn from these sources is excluded as
`reserved_natural_experiments`. The match is by name, on title, keywords and
references, and by SHA-256 against every digest in that file.
The held_out_3 exclusion list (branch `exp/held-out-3` at `3907f62`,
`validation/held_out_3/llm_training_exclusion.json`) was read with `git show`.
Its twelve families are the ones listed in section 4 and A2, and every SHA-256
it lists is checked against the candidates' files.

**A12. A second, complete pass.** A machine restart part-way through the first
collection pass erased its working records (the downloaded files survived).
Collection was therefore run again from the start, under every rule above,
over the fixed prefixes of A4. A file left by the first pass is reused only
when the source states its size and the file matches it; every other file is
downloaded again. The first pass's records were never assembled into a
registry. Because those leftover files still sit in the download directory,
the 6 GB cap of section 7 is checked against everything on disk with a
12 GB ceiling. Files of datasets that are not registered are deleted once the
registry is assembled.

**A13. Domain keywords.** The domain of section 8 is assigned by the keyword
lists stored in `candidates.json` (`domain_rules`). They were extended during
the first pass, using titles only, to cover terms the original lists missed
(French terms, clinical terms, energy). The domain is a stratification label
and is never an inclusion criterion.

**A14. The split.** After assembly, the registry is split 50/50 at random
into halves A and B, stratified by source type and domain, with a recorded
seed (`split.json`, `plan_draft.md` section 2.2). Half A is run with paneldx
0.7.0 and half B with 0.8.0.

**A15. One retry of transient failures.** After the pass, every dataset whose
only outcome was a transient failure (`download_failed`, `api_failed`,
`api_count_failed`, `metadata_unavailable`, `file_listing_unavailable`) was
examined once more under the same rules. The second outcome is the recorded
one.

## Supplement S1: declared-target panels (2026-12-01)

Written and committed **after registry 1.0.0 and before any S1 dataset is
examined**, and before anything is run on any candidate. Sections 1 to 9 and
amendments A1 to A15 are unchanged and apply to S1 unless a rule below says
otherwise. Registry 1.0.0, its split and its exclusions are not re-decided.

**Why.** The plan adds a leakage estimand (`plan_draft.md`, section 1.1):
how often a panel's prediction target can be rebuilt from the other columns of
the same row. A leakage question needs a target that someone intends to
predict. Registry 1.0.0 records none, and a name rule over its schemas finds a
target in 0 half-A candidates and 3 half-B candidates (counted from column
names and dtypes only). S1 adds panels whose **publisher declares the target**
in machine-readable metadata, so no target is chosen by this project.

**S1.1 Source.** OpenML, the only source examined in 1.0.0 that flags a
target per column (`is_target` in `data/features/{did}`). UCI also declares
target roles, but all 690 UCI datasets were examined in 1.0.0 and none was
turned away by a quota, so it adds nothing. The S1 prefix is every active
OpenML dataset **not in 1.0.0's examined prefix** (dids above the first 980 of
the active list) whose listing reports `NumberOfInstances` of at least 5,000,
processed in ascending did. Listing qualities are platform metadata
(section 1).

**S1.2 Inclusion: sections 4 to 6 as written, and all of these:**

1. exactly one column flagged `is_target`, or else `default_target_attribute`
   naming exactly one column (`no_declared_target`,
   `multiple_declared_targets`);
2. the target's declared `data_type` is `numeric` (`target_not_numeric`);
3. the target is neither the entity nor the time column (`target_is_key`);
4. at least one column declared `numeric` other than the entity, time and
   target columns and the columns OpenML flags `is_row_identifier` or
   `is_ignore` (`no_numeric_feature`);
5. at least 5,000 rows (`too_few_rows_for_leakage`) and at least 50 entities
   (`too_few_entities_for_leakage`): the non-linear screen's minimum size
   (`TrapPolicy.nonlinear_minimum_rows`, `nonlinear_minimum_entities`), so a
   registered S1 panel can be screened at all.

A column OpenML flags `is_row_identifier` or `is_ignore` is never an entity,
time or feature column. Criterion 4.5 is applied mechanically: a dataset is
`synthetic` when its name starts with `BNG(` or `fri_c` or contains
`friedman`, or when its tags or description contain `artificial`,
`synthetic`, `simulated`, `simulation`, `generated` or `generator` as a word.

**S1.3 What may be looked at.** Section 1 unchanged. The target column adds
no allowed count: no distinct count, missing count or value of the target is
computed at registration. The declared `data_type` and the flags are metadata.

**S1.4 Families.** A9 as written (versions of one OpenML name are one family).
An S1 dataset whose family is already in registry 1.0.0 or in `excluded.json`
is `same_family_duplicate`. Project-used, `reserved_held_out_3` and
`reserved_natural_experiments` are applied as in section 6, A2 and A11, by name
and by SHA-256 against every `llm_training_exclusion.json` under `validation/`,
the manifest's digests, and the natural-experiments case registry.

**S1.5 Quotas.** At most 150 S1 candidates and at most 10 per OpenML uploader,
applied at assembly in processing order (A10); eligible datasets beyond them
are `quota_reached`. Downloads: OpenML's parquet file when under 200 MB, its
MD5 checked against the dataset description and its SHA-256 recorded; larger
files are registered by URL. S1 downloads are capped at 4 GB.

**S1.6 Domain** by `domain_rules` of registry 1.0.0, unchanged (A13).

**S1.7 Split.** Rule 2.2 of the plan, with the same seed, applied to S1 alone,
with strata named `S1:<source_type>|<domain>`. Registry 1.0.0's assignments
do not change. S1 is reported as its own stratum (plan section 2).

**S1.8 Targets of 1.0.0 candidates.** The 15 candidates of registry 1.0.0 from
OpenML and UCI get their declared target recorded (OpenML `is_target`, UCI
variable role `Target`) by the same rules 1 to 4, in `targets.json`. Their
half and every other field stay as they are. Size rule 5 is not applied to
them at registration; the screen's own minimums decide at run time.

**S1.9 Freezing.** S1 is assembled in one commit that also writes its
`excluded` records, its split, its training-data exclusion entries and the
collector code (`scripts/prevalence/`), so the pass can be re-run. Registry
1.0.0's collectors were not committed; that is recorded as a limitation of
1.0.0.

## Supplement S2: Kaggle panels whose page names a target (2026-12-01)

Written and committed **before any S2 dataset is listed or examined**, while
the S1 pass is running and before anything is run on any candidate. Decided
because S1's partial count (9 eligible in its first 558 datasets) projects a
leakage-eligible population below the plan's 30-per-half line. Sections 1 to 9,
A1 to A15 and S1.3 to S1.9 apply to S2 unless a rule below says otherwise.

**S2.1 Source and prefix.** Kaggle datasets (not competitions: competition
data needs accepting rules, which criterion 4.4 excludes), through the Kaggle
CLI, `datasets list --search Q --sort-by votes`, pages 1 to 5 (20 per page) of
each query below, in query order, then rank; duplicates keep their first
place. A dataset registry 1.0.0 examined (registered or excluded) is skipped,
not re-decided. Queries, fixed now:

*sales forecasting, store sales, demand forecasting, energy consumption
prediction, building energy, air quality prediction, crop yield prediction,
student performance, house prices by year, customer churn, patient
readmission, traffic prediction, regression time series, panel regression,
predict by country, forecasting by region.*

**S2.2 The page names a target.** The *page text* is the title, subtitle and
description (keywords are not part of it). Page text and column names are
compared as token sequences: lower case, accents removed, every run of
non-alphanumeric characters a single separator (`Weekly_Sales`, `**weekly
sales**` and `weekly-sales` are all `weekly sales`).

1. *Screen, before any download:* the page text contains a cue: `target`,
   `label`, `outcome`, `dependent variable`, `response variable`, or a word
   starting `predict` or `forecast`. Otherwise `no_named_target`.
2. *Naming, from the schema:* a column is named as the target when its token
   sequence occurs within the 6 tokens after a cue, or a cue among `target`,
   `label`, `outcome`, `dependent variable`, `response variable` occurs within
   the 6 tokens after it. A column whose normalised name is itself `target`,
   `label` or `outcome` is named when the screen passed. Columns that are never
   entity or time columns (section 5, A1), the chosen entity and time columns,
   and single-token names of one or two characters are never named.
3. Exactly one named column is the target (`target_column_basis`
   `page:named` or `page:column_name`). Several: `multiple_named_targets`.
   None: `no_named_target`.

**S2.3 Inclusion.** Sections 4 to 6 as written, the S2.2 target, and S1.2
rules 2 to 5 with types taken from the pandas-inferred dtypes (section 1):
a numeric target, at least one other numeric column, at least 5,000 rows and
50 entities. Criterion 4.5 is applied by S1's mechanical rule to the page text.
Section 3's file rule holds: the first file in lexicographic order that meets
every criterion, at most five files examined. A file of 200 MB or more is
`schema_unavailable_over_200mb` (A7).

**S2.4 Families, quotas, downloads.** Section 6 and S1.4 apply, with S1's
candidates counted as existing families. At most 150 S2 candidates and 3 per
Kaggle owner (section 8), applied at assembly in processing order (A10). S2
downloads are capped at 4 GB.

**S2.5 Split.** As S1.7, with strata `S2:kaggle|<domain>`.

**S2.6 What this population is.** S2 is *Kaggle datasets whose own page names
what to predict*, which is narrower than S1's machine-readable declaration and
depends on how the page is written. It is reported as its own stratum, beside
S1 and never merged into it, and the leakage rate is given with and without it.

**S1.10 (2026-12-01, at S1 assembly, before anything is run on any candidate).**
Three points found while assembling, each applied to every S1 and S2 dataset:

- *Uploader cap.* OpenML's data description (`/data/{did}`) carries no
  uploader, so S1.5's cap of 10 per uploader cannot be applied. It is not:
  families (A9) and the total cap remain. An owner cap applies only where the
  source names the owner (S2: the Kaggle owner, cap 3).
- *Copies across supplements.* The S2 pass examined while S1 was still being
  collected, so its copy check could not see S1. At assembly, every
  supplement's files are checked again, by the S1.4 rule (digest, column set of
  five or more, five or more shared sketched rows), against the stored
  fingerprints of registry 1.0.0 and every earlier supplement; a copy is
  `same_family_duplicate`.
- *Licence wording.* OpenML writes CC0 as `CCZero`; it is read as an open
  licence. This changes only the `licence_unclear` flag, never inclusion.

**S2.7 (2026-12-01, during the S2 pass, before anything is run on any candidate).**
Two failures of the collector, not of the datasets, are corrected and the
datasets they touched examined again under the unchanged rules:

- *Rate limit.* From the 467th dataset in processing order, every Kaggle
  metadata call failed (`metadata_unavailable`, 897 datasets): the Kaggle API
  was refusing calls, and the same calls succeeded later. These datasets were
  not examined at all, so their one examination is the paced re-run (one
  dataset at a time, two seconds apart), and A15's retry still applies to it.
- *Files in subfolders.* The CLI saves `dir/name.csv` under `dir/`, where the
  collector did not look, so 9 datasets read `download_failed`. Fixed in the
  collector; those datasets are examined again.

Every first outcome is kept beside the work records (`first_outcomes/`).

**S2.8 (2026-12-02, after the S2 pass, before assembly and before anything is run on any candidate).**
Two more failures of the collector, corrected the same way as S2.7:

- *The download cap counted deleted files.* Section 7 and A12 cap what is kept
  on disk. The collector added up every file it downloaded, including those it
  deleted at once for failing a rule, and reached "4 GB" with 0.37 GB stored:
  164 datasets read `download_cap_reached` without being examined. The cap now
  counts kept files only; those datasets are examined again.
- *A file kept in a folder of its own name* (`city_day.csv/city_day.csv`)
  could not be moved out of it (1 dataset, `examine_error`). Fixed; examined
  again.

Two datasets read `metadata_unavailable` on their first examination; they get
A15's one retry. Every first outcome is kept (`first_outcomes_2/`).

*Interruption.* The re-examination was stopped by the machine at the 1,242nd
recorded dataset, mid-download of `daveianhickey/2000-16-traffic-flow-england-scotland-wales`,
which had no outcome. Its partial folder was deleted unread and the pass resumed
under the same settings; the 101 datasets without an outcome, that one among
them, had their single examination then. No recorded outcome was changed. The
retry of `bigquery/cms-medicare` also read `metadata_unavailable`, which stands.

## Supplement S3: a larger Kaggle pass (2026-12-02, before any listing and before anything is run on any candidate)

**S3.0 Why.** After S1 and S2 the leakage-eligible population (plan 1.1) is 16
per half, below the plan's 30 (plan 5.1). S3 enlarges it with the S2 rules,
unchanged, applied to more Kaggle datasets. The goal, fixed now, is 60
leakage-eligible candidates per half at registration; the plan's rule of 30
applies to whatever is reached. Nothing about any paneldx verdict is known: no
candidate of any supplement has been run.

**S3.1 Source and prefix.** As S2.1, with these queries, fixed now, pages 1 to
10 of each, in query order then rank, first place kept. A dataset examined in
registry 1.0.0 or in S2 (registered or excluded) is skipped, not re-decided.

*weekly sales, monthly sales, sales prediction, retail sales, product demand,
item demand forecasting, inventory demand, restaurant visitors, bike sharing
demand, taxi demand, hotel bookings, airline passengers, flight delays
prediction, e-commerce sales, supermarket sales, price prediction, stock price
prediction, cryptocurrency price prediction, commodity prices, real estate
prices, rent prices, insurance claims, loan default, electricity load
forecasting, electricity consumption, power consumption, solar power
generation, wind power forecasting, household energy, smart meter, gas
consumption, water consumption, pm2.5, pollution by city, weather prediction,
rainfall prediction, temperature forecasting, river flow, co2 emissions by
country, wildfire, covid cases by country, covid-19 forecasting, hospital
admissions, disease incidence, life expectancy, mortality by country, dengue,
influenza, gdp prediction, gdp by country, inflation by country, unemployment
rate, economic indicators, world development indicators, exports by country,
poverty, income by state, happiness score, tourism arrivals, school
performance, test scores by school, university rankings, crime by city, crime
prediction, election results by county, population by country, migration,
agricultural production, rice yield, wheat production, food prices, traffic
volume, road accidents, public transport ridership, parking occupancy, player
statistics by season, nba player stats, football match prediction, longitudinal
data, panel data, time series prediction, multivariate time series, forecasting
dataset, time series by country, time series by city, monthly data by state,
yearly data by district, target variable, regression dataset.*

**S3.2 Rules.** S2.2, S2.3 and S2.6 as written, with A7, A10, A12 and A15.
The page screen (S2.2 rule 1, with criterion 4.5 and the section 6
reservations) is applied before the file listing is requested; a dataset the
page screen excludes is not listed. This changes no outcome, only the number
of calls.

**S3.3 Caps.** At most 100 S3 candidates. At most 3 per Kaggle owner, counting
the owner's S2 candidates. Section 6 families and the copy rule (S1.4, S1.10)
against registry 1.0.0, S1 and S2. Downloads kept on disk are capped at 8 GB.
Caps are applied at assembly in processing order (A10).

**S3.4 Where the pass stops.** The pass examines datasets in processing order
and may stop early: assembly uses only the longest run of positions from the
first with every dataset examined, so a stop never skips a dataset ahead of one
registered. If that run does not reach 100 registered, the pass resumes from
where it stopped. The stop point and its reason are recorded.

**S3.5 Rate limits and interruptions.** A Kaggle call refused with HTTP 429
(rate limit) is a refusal, not an outcome: the collector waits (60 seconds,
up to 60 times) and calls again; this is not A15's retry. Any other failure is
recorded as in S2, and A15's one retry applies after the pass. A pass stopped by
the machine resumes from the recorded outcomes; a dataset's partial download
with no outcome is deleted unread and the dataset examined from the start.

**S3.6 Split and version.** As S2.5, with strata `S3:kaggle|<domain>`. The
registry with S3 is version 1.2.0; 1.0.0, S1 and S2 entries and halves are
unchanged.

**S3.7 (2026-12-02, where the pass runs, before any dataset is examined).**
The pass runs in a private Kaggle notebook (`paneldx-prevalence-s3`,
script in `scripts/prevalence/kaggle_s3/`) on the repository at 2ea3826, with
the collector's packages pinned as on the local machine (pandas 3.1.1, numpy
2.5.5, pyarrow 25.0.1, openpyxl 3.1.5, Kaggle CLI 2.2.5; Python 3.13). The
natural-experiments digests, which the collector reads with git, are supplied
as a file computed from the same commit. A local start was stopped during its
listing, before any prefix was saved or any dataset examined. Each session stops
at 11 hours (`--deadline`); the next resumes from its output (S3.5).

*Sessions without supervision (same day, before any dataset is examined).* The
notebook is a fixed starter that loads `s3_driver.py` from the private input
dataset. Each session restores the pass from the private dataset
`paneldx-s3-state`, examines for at most 10 hours, and saves the pass back;
Kaggle's daily schedule starts the next session. When the pass is finished
(S3.4), the session runs A15's one retry, marks the pass done and later sessions
stop at once. The first notebook run under the earlier script was stopped during
its listing, before any prefix was saved or any dataset examined.

**S3.8 (2026-12-03, a collector fault found after the first session).** The
first session (2026-12-02, 3,072 datasets examined) recorded 26 datasets as
`examine_error:IndexError` and none as eligible. The fault was in the
collector, not in the data: the rule that writes a kept file's registry path
took the checkout as the data folder's fourth parent, and `/kaggle/working/s3_data`
has only three. That step runs only for a dataset whose file has passed every
check, so every dataset that would have been eligible crashed there. The rule
now spells the path out (`tests/validation/data/prevalence/<id>/<file>`), which
gives the same paths as before on the local machine (all 491 registered paths
checked). The 26 crash records are kept in `_s3_work/collector_fault/` and the
26 datasets are examined again from the start in the next session; their
earlier downloads are deleted unread (S3.5). No criterion, rule or order
changes; the other 3,046 outcomes stand. Two of the 26, re-examined locally with
the fixed rule before the next session, came out eligible.

**S3.9 (2026-12-05, a session lost at the save, before the session then running
had saved anything).** The third session (2026-12-03 19:01 UTC) examined for its
full window and was then killed by Kaggle's 12-hour limit before its save
finished: no state version was published, the lease was never released, and none
of its outcomes reached the pass. The pass therefore still stood where the second
session left it (7,227 datasets examined, 36 eligible, of 120 sought). The cause
was the session's own budget: examining ran to 11 hours (S3.7) and A15's retry
could start as late as 11.25 hours, leaving under an hour to archive and upload
roughly a gigabyte of collected files, which is not enough.

Three changes to the driver, none to any criterion, rule, order, or any outcome
already recorded. (i) Examining now stops at 9.5 hours and the retry does not
start after 9.75 hours, so the save has about 2.25 hours. (ii) The pass is saved
as two private datasets instead of one: the examination index (the outcomes and
the prefix; megabytes) to `paneldx-s3-work` first, then the collected files
(gigabytes) to `paneldx-s3-state`. A session that runs out of time in the second
upload therefore keeps the record of which datasets it examined. (iii) An upload
refused (429 included) is attempted three times, 2 and 4 minutes apart.

Saving the two separately lets them disagree, in one direction only: the index
may record an eligible dataset whose files never reached `paneldx-s3-state`.
Each session reconciles the pair before examining anything: an eligible outcome
with no saved files is set aside in `_s3_work/data_missing/` and the dataset is
examined again from the start, its partial download deleted unread. This is the
mirror of S3.5, which deletes a download that has no outcome, and it leaves the
pass in the state it would have had if the lost session had never run. No
outcome that keeps its files is touched, and no dataset is dropped.

The lost session's examining is simply done again. The prefix is fixed and
examined in its recorded order, so re-examining a position yields the same
outcome except where a failure is transient, which A15's retry already covers;
the loss costs time, not datasets, and no result is selected by it. The fourth
session (2026-12-04 15:48 UTC) ran under the previous driver and so may be lost
the same way; whatever it saved stands, and the changes above take effect from
the session after it.

**S3.10 (2026-12-08, the pass's record, written at assembly; nothing has been
run on any candidate).** The pass ended by S3.4's other exit: the whole prefix
of 9,525 was examined (2026-12-05 02:12 UTC, fifth session) with 48 eligible
(0.50%), short of the 120 sought, and A15's one retry then ran (02:19). Sessions:
the first examined 3,072 (S3.8); the second reached 7,227 with 36 eligible; the
third was lost at its save (S3.9); the fourth, under the previous driver, was
stopped by hand before it saved and published nothing; the fifth, under S3.9,
found nothing to reconcile, examined the rest and saved both datasets. Every
session's stop and reason is in `_s3_work/passes.jsonl`; the first outcomes of
the 16 datasets A15 retried are kept in `_s3_work/first_outcomes/`.

At assembly (registry 1.2.0) one of the 48,
`alexandrelemercier/urban-air-pollution-challenge`, is a copy under the copy
rule (S1.4, S1.10) and is excluded as `same_family_duplicate`; 47 are
registered, 23 in half A and 24 in half B. The 494 earlier assignments are
unchanged. The goal of S3.0 (60 per half) is not reached by S3; S4 follows.

## Supplement S4: prediction-framed Kaggle searches (2026-12-03, before any S4 listing and before anything is run on any candidate)

**S4.0 Why.** S3's first 6,845 datasets gave 35 eligible (0.5%); projected over
its prefix, 1.0.0 to S3 reach about 40 leakage-eligible per half, short of
S3.0's goal of 60. S4 adds datasets under the same rules. Nothing about any
paneldx verdict is known: no candidate of any supplement has been run.

**S4.1 How the queries were chosen.** From outcomes of S2 and of S3's first
session only (datasets of other passes, none of S4): the share of examined
datasets that passed every check, per query. Queries naming a prediction or
forecasting task, or an entity (`by region`, `store`), gave 1 to 6%; topic-only
queries gave about 0%, most failing the page screen with no named target.
S4 therefore uses (a) S2's queries that gave an eligible dataset, at pages 6 to
10 (S2 read pages 1 to 5); (b) S3's queries that gave 2 or more, at pages 11
to 15 (S3 read 1 to 10); (c) new prediction- or forecasting-framed queries,
pages 1 to 10. This selects datasets whose page frames a prediction task. The
S4 population is that, not Kaggle at large, and the paper reports S4's
prevalence separately as well as pooled.

**S4.2 Source and prefix.** As S3.1, sorted by votes, in the order below
(groups a, b, c), then rank, first place kept. Skipped, not re-decided: any
dataset examined in registry 1.0.0, S2 or S3 (all of S3's listed prefix, examined
or not, so the two passes never share a dataset).

(a) pages 6–10: *forecasting by region, demand forecasting, traffic prediction,
house prices by year, air quality prediction, store sales, panel regression.*

(b) pages 11–15: *sales prediction, price prediction, monthly sales, product
demand, loan default.*

(c) pages 1–10: *sales forecasting by store, store item demand forecasting,
demand prediction, sales forecast, store sales prediction, retail demand
forecasting, forecasting by state, forecasting by country, prediction by
region, regional sales prediction, house price prediction, car price
prediction, flight price prediction, rental price prediction, crop yield
forecasting, yield prediction by district, air quality forecasting, pollution
prediction, traffic forecasting, traffic flow prediction, energy demand
forecasting, load forecasting by region, ride demand prediction, footfall
prediction, occupancy prediction, web traffic forecasting, credit default
prediction, loan approval prediction, insurance cost prediction, claim amount
prediction, medical cost prediction, hospital demand forecasting, covid
prediction by state, cases forecasting, student grade prediction, salary
prediction, price forecasting, commodity price forecasting, agricultural price
prediction, fuel price prediction, electricity price forecasting, sales by
region, demand by city.*

**S4.3 Rules and caps.** S3.2, S3.4, S3.5, S3.7 and S3.8 as written. At most 60
S4 candidates; at most 3 per Kaggle owner, counting the owner's S2 and S3
candidates; 8 GB kept. Families and the copy rule against 1.0.0, S1, S2 and S3:
S3 is assembled after its pass, so on Kaggle the copy check covers 1.0.0 to S2
and assembly repeats it on stored fingerprints with S3 included.

**S4.4 Where the pass stops.** As S3.4, with the early stop at 50 eligible in
the contiguous run (the margin covers owner caps and copies of S3 found at
assembly). If the prefix ends first, the pass ends there and the counts are
what they are.

**S4.5 Sessions.** S4 runs in the same notebook after S3 is done, in the same
session when time remains. A session now examines for up to 11 hours (was
10); saving takes minutes. Sessions may be started by hand from the notebook
editor between scheduled runs; the lease (S3.7) keeps them from overlapping.

**S4.6 Split and version.** As S2.5, strata `S4:kaggle|<domain>`. The registry
with S4 is version 1.3.0; earlier entries and halves are unchanged.

**S4.7 (2026-12-08, the pass's record, written at assembly; nothing has been
run on any candidate).** The pass ended by S4.4's last clause: the whole prefix
of 2,438 was examined (2026-12-05 14:26 UTC) with 20 eligible (0.82%), short of
the early stop at 50, and A15's one retry then ran (14:27). It ran in two
sessions: the fifth (after S3 finished, 588 examined, 5 eligible) and the
sixth, started by hand (S4.5), which examined the rest and saved both datasets.
Stops and reasons are in `_s4_work/passes.jsonl`. At assembly (registry 1.3.0)
the copy check with S3 included (S4.3) finds three of the 20 to be copies:
`amithasanshuvo/slashing-the-lowest-prices`,
`colearninglounge/used-cars-price-prediction` and
`nitishjolly/used-car-price-prediction`, excluded as `same_family_duplicate`.
17 are registered, 10 in half A and 7 in half B. The 541 earlier assignments
are unchanged. The scheduled sessions after the sixth ran for minutes and
published nothing (both datasets' last versions are the sixth session's, of
2026-12-05); the notebook's daily schedule was cancelled on 2026-12-08.
