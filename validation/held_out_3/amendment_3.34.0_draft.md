## 3.34.0 — held_out_3 registered (2026-11-29, draft)

*Draft for the maintainer to insert into protocol.md and protocol.json. The
binding record is the `held_out_3` entries of `validation/manifests/datasets.json`
(manifest 1.5.0) and `validation/held_out_3/registration.md`, committed before
any 0.7 code ran on any data.*

0.7.0 is LLM-free: it adds curated domain packs (declared invariants, counters
and orderings for clinical, finance, geography and education/HR panels), source
cards with a measured source error, and a shape-aware lookup rule. Its locked
test needs panels nobody in this project has used, registered before any of that
code exists. This amendment registers them. It sets no gate, threshold or
prediction; those come in the 0.7.0 freeze amendment, which may not change the
panel list.

**The split.** A new role, `held_out_3`, holds nine panels:

| Panel | Family | Domain | Shape | Second source |
|---|---|---|---|---|
| `faostat_crops` | `faostat` | geography | 994 country-crop pairs x 12 years (2012-2023) | USDA FAS PSD |
| `nces_ccd_wa` | `nces_ccd` | education | 345 Washington LEAs x 6 school years (2016-2021) | WA OSPI enrollment |
| `fdic_banks` | `fdic_call_reports` | finance | 6,339 institutions x 10 year-ends (2015-2024) | FFIEC CDR call reports |
| `cms_nursing_homes` | `cms_nursing_home_compare` | clinical | 15,814 CCNs x 7 December snapshots (2019-2025) | none |
| `eicu_demo_labs` | `physionet_eicu_crd_demo` | clinical | 2,408 ICU stays x lab offsets | none |
| `ncua_credit_unions` | `ncua_call_reports` | finance | 5,431 credit unions x 6 December cycles (2019-2024) | none |
| `irs_soi_county` | `irs_soi_county_income` | geography | 2,905 counties x 8 tax years (2015-2022), balanced | none |
| `ipeds_institutions` | `ipeds` | education | 8,670 institutions x 9 years (2015-2023) | none |
| `gss_panel_2010` | `gss_panel` | education/HR | 2,044 respondents x 3 waves (2010-2014) | none |

Each entry records the prepared file's SHA-256 and shape, the SHA-256 of every
raw input and second-source file, the licence, the family, the domain and the
entity universe. The panels are built by `scripts/prepare_heldout3.py` from the
recorded raw files (built twice; byte-identical). They are never fetched: the
fetcher refuses the role whatever flags it is given, no benchmark profile selects
it, `cases.py` refuses to plan or load it (by role and by file digest), and the
0.6.0 locked runner and the real-source harness refuse it. Only the 0.7.0 locked
runner, under a plan committed beforehand, will open it.

**Families.** All twelve families (nine panels, three second sources) are new:
none is used by any other split, by an excluded candidate, or as a second source
of 3.32.1 or 3.33.0. No panel was chosen for a documented ID break: FAOSTAT
starts after the last country split (2011), and the county panel leaves out the
four states whose county codes changed in or next to its years. Those breaks
belong to the natural-experiments study.

**Exclusions.** The split is excluded from LLM training and development for
0.7.0 and 0.8.0 (`validation/held_out_3/llm_training_exclusion.json`, enforced by
`validation/llm_training_guard.py` and `scripts/check_training_leakage.py`), from
the prevalence study, and from the natural-experiments study. Every entry says so
in `excluded_from`.

**Substitutions.** The RAND HRS file (registration required, no redistribution),
California's enrollment files (the site refuses scripted downloads; Washington is
used instead), Eurostat NUTS-2 (geography recodings), the Federal Reserve LBR
(large banks only) and the SEC financial statement data (recycled security
identifiers) were considered and not registered; all are in
`excluded_candidates`. No ticker- or CUSIP-keyed panel is in the split. If a raw
file no longer matches its digest at the locked run, the panel is dropped and
the drop reported; nothing is added.

**Seen before registration.** File structure, column names, code lists, row
counts, prepared shapes and missing counts. By accident: one FDIC API row with
its digits masked, and the identifier row of one bank in a second-source CDR file
(no financial value). No panel value was compared with any second-source value,
and nothing — paneldx, the harnesses or any model — was run on any of these
panels. The full list is in `registration.md`.

protocol.json: add `"held_out_3": ["faostat_crops", "nces_ccd_wa", "fdic_banks",
"cms_nursing_homes", "eicu_demo_labs", "ncua_credit_unions", "irs_soi_county",
"ipeds_institutions", "gss_panel_2010"]` to `splits`, and
`"held_out_3_status": "registered, not run; protocol 3.34.0"`; amendment summary:
"held_out_3 registered before any 0.7 code ran: nine panels (three with official
second sources; clinical, finance, geography and education/HR domain panels),
families new, excluded from LLM training, the prevalence study and the
natural-experiments study; nothing run on them."
