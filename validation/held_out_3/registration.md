# held_out_3: the 0.7.0 locked split, registered (2026-11-29)

**Status: registered, not run.** Nine panels are registered in
`validation/manifests/datasets.json` with role `held_out_3`, each with its
SHA-256, shape, licence, family, domain, universe and the SHA-256 of every raw
input (and, for three of them, of every second-source file). This was done
before any 0.7 code ran on any data. paneldx, the benchmark harness
(`cases.py`), the real-source harness, `locked_final.py` and every LLM component
have never been run on any of these panels. No panel value has been compared with
any second-source value. The proposed amendment text is in
`amendment_3.34.0_draft.md` beside this file.

## What changed while registering

The 0.7 plan (a private maintainer's note, not part of the repository)
described held_out_3 as the locked split for the LLM features. During
registration the maintainer changed the plan: **0.7.0 is LLM-free** (paper 1). It adds
curated domain packs (auto-declared invariants, counters and orderings for
hospital/patient, lab, finance, geography code-change lists, education/HR),
source cards with a measured source error e, and a shape-aware lookup rule. The
LLM features move to 0.8.0, which gets its own held_out_4. held_out_3 therefore
needs:

1. panels with an official second source from another issuer (source cards,
   shape-aware lookup), and
2. panels in the domain-pack domains with semantic columns, several per domain,
   so the packs' effect on the inconclusive rate can be judged.

It must also stay clean for the 0.8.0 comparisons, so it is on the LLM-training
exclusion list, and it is disjoint from the prevalence study and from the
natural-experiments study (documented breaks: country splits, recycled tickers,
US county FIPS changes, register ID reuse).

## The panels

| Panel | Family | Domain | Key x time | Shape (rows; entities x periods) | Second source |
|---|---|---|---|---|---|
| `faostat_crops` | `faostat` | geography (country codes) | FAO area code + item code x year, 2012-2023 | 11,460; 994 x 12 | USDA FAS PSD (`usda_psd`): production, area, yield by marketing year |
| `nces_ccd_wa` | `nces_ccd` | education | NCES LEAID x fall year, 2016-2021 | 1,955; 345 x 6 | WA OSPI Report Card Enrollment (`wa_ospi_enrollment`), district, all grades |
| `fdic_banks` | `fdic_call_reports` | finance | FDIC CERT x 31 Dec, 2015-2024 | 52,655; 6,339 x 10 | FFIEC CDR bulk call reports (`ffiec_cdr_call_reports`), RC total assets, POR IDRSSD-CERT |
| `cms_nursing_homes` | `cms_nursing_home_compare` | clinical (facility) | CCN x December snapshot, 2019-2025 | 105,671; 15,814 x 7 | none |
| `eicu_demo_labs` | `physionet_eicu_crd_demo` | clinical (patient, lab) | ICU stay x lab offset (minutes) | 20,075; 2,408 x 11,246 | none |
| `ncua_credit_unions` | `ncua_call_reports` | finance | NCUA charter number x December cycle, 2019-2024 | 29,719; 5,431 x 6 | none |
| `irs_soi_county` | `irs_soi_county_income` | geography (county FIPS) | county FIPS x tax year, 2015-2022 | 23,240; 2,905 x 8 (balanced) | none |
| `ipeds_institutions` | `ipeds` | education | UNITID x year, 2015-2023 | 60,885; 8,670 x 9 | none |
| `gss_panel_2010` | `gss_panel` | education/HR (persons) | respondent (id_1) x wave year, 2010-2014 | 4,899; 2,044 x 3 | none |

Semantic columns kept for the domain packs (identifiers beside the key are
dropped, as for held_out_2):

- clinical: CMS state, SSA county code, ownership type, provider type, in-hospital,
  CCRC, date first approved; eICU gender, age, ethnicity, hospital id, unit type,
  admission height, and twelve routine labs (a lab panel with natural
  orderings).
- finance: FDIC assets, deposits, equity, net income; NCUA state, credit-union
  type, charter state, year opened, peer group, assets, shares, loans, members,
  net worth.
- geography: FAO area and item codes (compound key); IRS state postal code.
- education/HR: CCD grade-level membership PK-12 (grade progression is a natural
  ordering); IPEDS state, sector, control, level, locale, HBCU, tribal,
  degree-granting, highest level offered, size category; GSS sex, race, Hispanic,
  birth cohort, born in US, region at 16 (invariants), age (counter, +2 per wave),
  years of school and degree (near-monotone), marital status, region, children,
  household size, labour force status, hours, occupational prestige, income.

Domains covered: clinical 2, finance 2 (3 counting the second-source FDIC panel
in both lists), geography 2, education/HR 3. Second-source panels: 3.

Universes (the 0.7 plan's rule that at least half come from universes absent
from development training): new universes are school districts, nursing homes,
US counties and postsecondary institutions (4 of 9); banks and credit unions are
arguably part of U3 firms; FAOSTAT shares U2 countries; eICU and GSS are U4
persons/patients. With the LLM features moved to 0.8.0 the rule matters less, but
it is recorded per entry (`universe`).

## How the files were obtained

Every raw file was downloaded once on 2026-11-29 into
`tests/validation/data/heldout3_raw/` of the registering worktree (gitignored)
and hashed. The panels were built by `scripts/prepare_heldout3.py` into
`tests/validation/data/heldout3_bundle/` (with `prepared.json`), then built a
second time into another directory: all nine files were byte-identical. Raw
volume: about 880 MB of panel inputs and 88 MB of second-source files.

- FAOSTAT bulk QCL zip; USDA PSD `psd_alldata_csv.zip`.
- NCES CCD LEA membership (survey 052) 2016-17 to 2021-22, from the CCD file API;
  OSPI enrollment through the data.wa.gov Socrata API (district, All Grades).
- FDIC BankFind API (`financials`, one CSV per 31 December); FFIEC CDR bulk call
  reports through the CDR download form (scripted ASP.NET postbacks).
- CMS Provider Data Catalog archive (December snapshot of each year).
- eICU-CRD demo 2.0.1 from PhysioNet (open access, ODbL).
- NCUA call report zips, December cycles.
- IRS SOI county 'noagi' CSVs (the by-AGI-class files were downloaded first,
  then deleted unread, because the all-returns files are the county totals).
- IPEDS HD and EFFY complete data files.
- GSS 2010 panel, Stata file.

## Exclusions

**From LLM training (0.7 and 0.8):** `validation/held_out_3/llm_training_exclusion.json`
(schema `paneldx-llm-training-exclusion/1`, the format of
`scripts/check_training_leakage.py` on `exp/prevalence-registry`, which discovers
it by default). It lists the twelve families (nine panel families and the three
second-source families), every dataset with its source URLs, the SHA-256 of
every raw, second-source and prepared file, and for each prepared panel its
column-set hash and a 64-row bottom-k sketch of row fingerprints. The
fingerprints were checked to be identical to those of the prevalence registry's
own implementation on four panels. `validation/llm_training_guard.py` refuses
held_out_3 by role, id, family, file digest and row fingerprints, and is the
hook any training-data generator must call.

**From the prevalence study:** agreed with the prevalence-registry agent, who
reserves all twelve families (plus `ffiec_nic`) as `reserved_held_out_3` and
matches mirrors on Kaggle and Socrata by title.

**From the natural-experiments study:** each entry's `excluded_from` lists
`natural_experiments_study`. No panel was chosen for a documented ID break:
FAOSTAT starts in 2012, after the last country split (South Sudan, 2011); the
IRS county panel leaves out Alaska, Connecticut, South Dakota and Virginia, the
states with county code changes in or next to 2015-2022 (Wade Hampton to
Kusilvak and Shannon to Oglala Lakota 2015, Valdez-Cordova 2019, Bedford city
2013, Connecticut planning regions 2022); no ticker- or CUSIP-keyed panel was
registered. Those breaks are left to the natural-experiments study.

**Families not overlapping anything registered:** none of the nine panel
families or three second-source families appears in any other role, in
`excluded_candidates`, among the second sources of 3.32.1/3.33.0 (FRED/BLS, CDC
tobacco tax, PWT 5.6, UN WPP, Census population estimates), or in the 0.7 plan's
training universes as a family (WDI, IMF WEO, BEA, PWT, PSID, NLSY). FAOSTAT is
a separate issuer from WDI (WDI republishes some FAO series; the registered WDI
panel uses only population and GDP).

## Substitutions (recorded in `excluded_candidates`)

- **HRS RAND (B1):** registration required and no redistribution; cannot be
  pinned. Replaced by `gss_panel_2010`.
- **California CDE enrollment** (second source for CCD): www.cde.ca.gov sent every
  scripted request to a bot-management page. Replaced by Washington: CCD WA LEAs
  with OSPI as second source. This gives 345 IDs rather than the thousands the
  plan hoped for.
- **Eurostat NUTS-2 (A4):** dropped; NUTS recodings are geography-code changes,
  material for the natural-experiments study.
- **Federal Reserve LBR** (considered as FDIC's second source): lists only banks
  above $300M, so most CERTs would be unresolved; FFIEC CDR used instead.
- **SEC financial statement data sets** (finance, security issuers): not
  registered; ticker- or CUSIP-keyed panels carry recycled identifiers. The
  finance domain is covered by banks and credit unions, so **no
  security-identifier (ticker/CUSIP) panel is in held_out_3**; the finance pack's
  recycled-ticker rules can be judged only by the natural-experiments study.
- **B4 anonymous numeric control** (smart-meter households): no fetchable public
  panel was found in the time available. If 0.7.0's preregistration wants a
  numeric-only control, it can be the registered panels with their semantic
  columns removed (a view, not a new file).
- CCD 2015-16 (a different wide layout) and 2022-23 on (1.4 GB national files)
  are not used.

## Substitution rule for the locked run (written now)

If a raw file's SHA-256 no longer matches at the locked run (it will not be
re-downloaded; the recorded files are used), the panel is dropped, not replaced,
and the drop is reported. If a second source cannot support a crosswalk fixed
from code lists alone, that panel runs Stage 1 only and is reported as such. No
panel is added after this registration.

## Seen before this registration (everything looked at)

1. **Structure of raw files:** SHA-256, sizes, zip member lists, CSV/Stata column
   names, row counts.
2. **Prepared panels:** SHA-256, bytes, column names, dtypes, per-column missing
   counts, entity and period counts, period ranges, balance. No panel value was
   printed.
3. **Code lists and documentation:** FAOSTAT item, element, flag and area code
   files; CCD TOTAL_INDICATOR, GRADE and DMS_FLAG categories for WA and their
   row counts; OSPI organizationlevel x gradelevel row counts and district-row
   counts per school year (Socrata metadata and group-by queries); CDR Schedule
   RC column codes and their description row; FDIC API metadata (4,658
   institutions at 2023-12-31); NCUA AcctDesc entries for seven accounts and the
   FOICU field descriptions; CMS ProviderInfo headers for every snapshot; IPEDS
   HD and EFFY headers; IRS SOI headers; GSS variable names and labels; eICU
   table columns, lab row and stay counts (434,660 lab rows, 2,444 stays) and the
   frequencies of the 25 most common lab names; the CCD, CMS and Fed LBR file
   index pages.
4. **By accident, one FDIC row:** a probe of the FDIC API printed one
   2023-12-31 row with every digit run masked; its state ('WI') was readable, no
   number was.
5. **By accident, one CDR POR row:** the 2023-12-31 POR file has no description
   row, so a header probe printed its first data row: one bank's identifiers
   (IDRSSD, FDIC certificate number, OCC and OTS numbers, ABA), name, address,
   filing type and submission time. No financial value. This is second-source
   data.
6. **Licences read:** FAO database terms (CC BY 4.0); eICU LICENSE.txt (ODbL);
   GSS download page (states no licence); data.wa.gov metadata (no licence
   field). Federal works rely on 17 U.S.C. 105.
7. **Fingerprints:** row hashes of the prepared panels were computed for the
   exclusion list (hashes only, no value displayed) and compared, as hashes, with
   the prevalence registry's implementation.
8. **Earlier project use:** none of these files or families was used before.
   The 0.6.0 plans named the eICU demo as an alternative to the MIMIC-IV demo
   (MIMIC was chosen; eICU was never downloaded), and the 0.7 plan named
   FAOSTAT, NCES CCD, FDIC, IPEDS, CMS nursing homes and HRS as candidates.
9. **Not run on any held_out_3 panel:** paneldx (validate_key, audit, anchor,
   lookup), the benchmark harness, the real-source harness, `locked_final.py`,
   and any LLM. The unit tests use synthetic frames and read only the manifest's
   ids, families and digests.

## Locks (code)

- `validation/manifest.py`: role `held_out_3`, `HELD_OUT_3_ROLES`, `LOCKED_ROLES`;
  the fetcher's selection refuses the role whatever flags are given; a
  held_out_3 entry must list `llm_training` and `prevalence_study` in
  `excluded_from`; `held_out_3_digests()` lists every registered panel, raw and
  second-source digest.
- `validation/harness/cases.py`: `refuse_gated`, `work_plan` and `load_panel`
  refuse the role, and `load_panel` refuses held_out_3 bytes under any name; no
  profile selects it.
- `validation/harness/locked_final.py` (0.6.0's runner): refuses held_out_3
  entries and any bundle file with a held_out_3 digest.
- `validation/harness/real_source_anchor.py`: `load_panel` refuses a held_out_3
  id or bytes.
- `scripts/threshold_sensitivity.py`, `continuity_calibration.py`: skip every
  gated role.
- `scripts/check_validation_setup.py`: exempts held_out_3 from split membership
  until protocol.json names the split, and prints its status line.
- `validation/llm_training_guard.py`: the training-data refusal.
- Tests: `tests/unit/test_heldout3.py`.

## Maintainer actions with the amendment

- protocol.json: add `"held_out_3": [...]` (the nine ids) to `splits` (the setup
  check then requires every held_out_3 panel to be listed) and optionally
  `"held_out_3_status"`.
- protocol.md: insert the 3.34.0 text; stamp 3.34.0 in protocol.md,
  protocol.json and datasets.json (`protocol_version`).
