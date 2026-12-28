# Reference check

Checked 2026-11-30 to 2026-12-01 on branch `qa/references` (based on
`release/0.7.0`, fb69247). Every scholarly citation, standard, registry and
data-source reference in the repository was located and checked against the
work itself or its registry record.

- **Identifiers (DOI, arXiv)** were resolved with
  `python -m scripts.check_references` (new in this change): Crossref, then
  doi.org content negotiation for DataCite DOIs, then the DOI handle system;
  arXiv through its API. The registered title is compared with the title
  written next to the citation.
- **Citations without an identifier** (classic papers, standards, working
  papers, web sources) were looked up in Crossref by bibliographic search and
  confirmed on the publisher, PubMed/Europe PMC, PMLR, ACL Anthology, JMLR,
  Census Bureau, Federal Register, SEC EDGAR or ISO 3166-3 records.
- **Claims attributed to a source** were checked against the source's text
  (full text where it is open: Castro-Castro and Sanchez-Navarro 2021, Finney
  et al. 2011, Jarmin and Miranda 2002, Zrnic and Candès 2024, the Census
  change lists, the Federal Register notice; abstracts otherwise).

Scope: `README.md`, `ROADMAP.md`, `CITATION.cff`, `.zenodo.json`, `docs/`,
`paneldx/` (docstrings, comments, `packs/` rule sources and registries),
`validation/protocol/`, `validation/manifests/datasets.json`, `case_studies/`
and `scripts/`. Not in scope: the 467 candidate records in
`validation/prevalence/` (dataset metadata harvested from repositories, not
citations made by this project), and test fixtures.

## Totals

| | Count |
|---|---|
| Items checked (85 table rows below; the ISO row holds 11 events and the FIPS row 9) | 103 |
| Verified as written (OK) | 83 |
| Corrected in this change (F1-F7; 8 rows, the dead CNN link appears twice) | 8 |
| Reported, not edited (PROBLEM rows) | 7 |
| Verified with a caveat (NOTE rows) | 5 |

The ten reported items P1-P10 below cover the PROBLEM and NOTE rows: in five
the source does not support the text as written or could not be confirmed
(P1 theorem number, P2, P3, P4, P5), one is unverifiable (P10), and four are
wording or judgment calls (P6-P9).

Identifier run, after the corrections: 29 DOI/arXiv occurrences (19 distinct
identifiers), 29 OK, 0 MISMATCH, 0 NOT FOUND, 0 UNREACHABLE.

## Corrections made

| # | Location | Was | Now | Evidence |
|---|---|---|---|---|
| F1 | `validation/manifests/datasets.json` (jtrain) | Holzer et al. (1993) "Are training subsidies effective? The Michigan experience", ILRR 46, 625-636 | "Are training subsidies for firms effective? The Michigan experience", ILRR 46(4), 625-636 | Crossref doi:10.1177/001979399304600403 |
| F2 | `validation/manifests/datasets.json` (produc) | Munnell (1990), New England Economic Review, **September/October**, 3-22 | **January/February**, 3-22 | Boston Fed NEER 1990 issue page; RePEc fip:fedbne:y:1990:i:jan:p:3-22 |
| F3 | `validation/manifests/datasets.json` (laborsupply) | Ziliak (1997) title without its subtitle | subtitle "An empirical comparison of moment-condition estimators" added | Crossref doi:10.1080/07350015.1997.10524720 |
| F4 | `validation/manifests/datasets.json` (produc) | Baltagi and Pinnoi (1995) title without its subtitle | subtitle "Further Evidence from an Error Components Model" added | Crossref doi:10.1007/BF01205444 |
| F5 | `paneldx/packs/codes.py` (ticker C) | "CNN Money, 'Ticker symbols', 3 February 2005", https://money.cnn.com/2005/02/03/markets/ticker_symbols/ | "Anderson GT, 'On Wall St., alphabet is up for grabs', CNN/Money, 3 February 2005 (archived copy)", Wayback Machine URL | The live URL returns HTTP 503 (also to the Wayback crawler since 2026-02); "Ticker symbols" is the URL slug, not the title. Archived copy (HTTP 200): https://web.archive.org/web/20050331093926/http://money.cnn.com/2005/02/03/markets/ticker_symbols/ |
| F6 | `paneldx/packs/codes.py` (ticker T) | same citation and dead URL as F5 | same correction as F5 | as F5 |
| F7 | `scripts/prepare_natural.py` docstring | Dataverse DOI cited with a description only | the record's title "Data Expo 2009: Airline on time data" added next to the DOI | doi:10.7910/DVN/HG7NV7 (DataCite) |

No scientific claim, number, rule or registry entry was changed.

## Problems reported, not edited

| # | Location | Citation | Finding | Suggested action |
|---|---|---|---|---|
| P1 | `paneldx/active_anchor.py:66`, `:286`; `docs/how-it-works.md:342`; `validation/protocol/protocol.md:1575` | Hoeffding 1956, **Theorem 4** | The **result** is confirmed: for a sum S of n independent Bernoullis with mean n p̄, P(S ≥ c) ≤ P(Bin(n, p̄) ≥ c) for integer c ≥ n p̄ + 1 (stated from Hoeffding 1956 in Tang and Tang, arXiv:1908.10024, Thm 2.1(1); same threshold in arXiv:2510.19726, eq. 4). The **theorem number** could not be confirmed: the paper (Ann. Math. Statist. 27(3):713-721, doi:10.1214/aoms/1177728178) is behind a bot wall, and secondary sources disagree (Wiklund, arXiv:2308.05435, calls the two-sided interval form "Theorem 5 of Hoeffding"; Choi and Xia 2002 cite the comparison as Theorem 4). | Check the theorem number against the original PDF before submission. The code's use (one-sided tail, threshold k ≥ n·mean + 1, monotonicity of the binomial tail in p) is correct. |
| P2 | `paneldx/packs/sources.py:54-58` (`JARMIN_MIRANDA_2002`); `docs/domain-packs.md:304-306`; `paneldx/packs/finance.py:5-7` | Jarmin and Miranda 2002, CES-WP-02-17 | Number, year and title confirmed. The paper says establishment identifiers (CFN, PPN) **change** and links break, repaired by name and address matching. It does not say identifiers are **reassigned** or recycled to a different business. `finance.py` ("the same recycled-identifier problem Jarmin and Miranda (2002) describe") is the least supported. | Reword to "identifiers change, so longitudinal links break and have to be repaired". |
| P3 | `paneldx/packs/hospital.py:3-5` | Hagger-Johnson et al. 2015 | The six scenarios are: multiple births sharing an ID, re-admission after death, two birth episodes, simultaneous admission at different hospitals, infant episodes coded as deliveries, adolescent episodes coded as births. "A person whose date of birth or sex moves between records" is not one of them (Finney et al. 2011 is the better source for demographic inconsistency). `docs/domain-packs.md` and `sources.py` describe the paper correctly. | Attribute the date-of-birth/sex invariant to Finney et al. 2011 or to "definitional". |
| P4 | `docs/domain-packs.md:291-292` | Castro-Castro and Sanchez-Navarro 2021 | "MCV and sodium (±4%) are the tightest" is verified. "and do the most work" is not supported for sodium: in the paper's Table 3 sodium flagged 22 of 43 erroneous reports and MCV 10 of 42, while potassium (64%) and albumin (61%) did best; Straseski (2011) says sodium and potassium limits are unlikely to identify mislabelling. All 18 limits in `paneldx/packs/lab.py` match Tables 1-2 exactly. | Reword or drop "do the most work". |
| P5 | `docs/domain-packs.md:309-310` | ISO 3166-3 | "the one alpha-2 code ever reused (`CS`)" is false. AI (French Afars and Issas, then Anguilla), BQ (British Antarctic Territory, then Bonaire, Sint Eustatius and Saba), GE (Gilbert and Ellice Islands, then Georgia) and SK (Sikkim, then Slovakia) were also reused. CS is the only code reassigned while transitionally reserved, and the only one deleted twice. The alpha-2 registry in `codes.py` has a REUSE event for CS only, although GE, SK and BQ appear as successor codes in its own events. | Reword the docs; decide whether to add REUSE events (a registry change, so a new pack version). |
| P6 | `docs/domain-packs.md:155-156` (and `codes.py:101`) | ISO 3166 newsletters | Docs say ISO's newsletter "can follow by weeks"; `codes.py` says "weeks or months". Measured lags: Serbia and Montenegro about 5.5 months (Newsletter V-8, 2003-07-23), Netherlands Antilles about 2 months, South Sudan 1 month. | Use "weeks or months" in the docs. |
| P7 | `paneldx/packs/codes.py` (`_CT`, Connecticut, 2022-06-06) | Federal Register 2022-12063 | Codes 09001-09015 to 09110-09190 confirmed. 2022-06-06 is the publication date; the notice has no effective date (data "referenced to 2022 and all years thereafter"). Consistent with the note "(Census products from the 2022 ACS)". | Judgment call; no change needed. |
| P8 | `paneldx/packs/codes.py` (`_FIPS`, 02201 to 02198, 2008-05-19) | Census county changes | Code and date confirmed. Census lists 02201 as deleted: part annexed by Ketchikan Gateway (02130), part to the new Wrangell (02275), remainder renamed 02198. RENAME is a simplification; 02201 is also a predecessor of Wrangell 02275, and the 2013 Petersburg Borough change (02195 gained part of 02105) is not in the registry. All eleven FIPS events otherwise match the Census pages. The docs' "lists every FIPS change since 1970" overstates a page titled "Substantial Changes". | Judgment call. |
| P9 | `docs/domain-packs.md:284` | CLSI EP33 (2016); Straseski, ADLM Scientific Short (2011) | Both exist and support "no one-size-fits-all table" (Straseski: "there is not a 'one size fits all' answer"). EP33 1st ed. is 2016; a 2nd edition was published in 2023. The Straseski piece was published by AACC (renamed ADLM in 2023). | Optional: "AACC (now ADLM)"; mention EP33 2nd ed. |
| P10 | `case_studies/popnet_reanalysis/README.md:9` | "the PopNet paper ... published in 2025" | No author, title or venue given, so it cannot be verified. | Add a full reference if the paper may be named. |

Notes that need no action: `paneldx/breaks.py:39` describes Efron's empirical
null as "a normal fitted to the centre ... by median and interquartile range";
Efron (2004) fits the centre by central matching, so the median/IQR fit is
paneldx's implementation of the idea, which the sentence can be read as
saying. `paneldx/packs/codes.py:223` calls the ticker examples "NYSE
symbols"; true when they were reassigned, although General Motors Co moved its
listing to Nasdaq on 2026-11-16 (EDGAR Form 25 and 8-A12B).

## Every citation

Status: **OK** verified as written; **FIXED** corrected above; **PROBLEM**
reported above; **NOTE** verified with a caveat.

### Identifiers resolved by `scripts/check_references.py`

| Location | Identifier | Registered title (year) | Checked | Result |
|---|---|---|---|---|
| `README.md:7`, `:384`; `CITATION.cff:16`; `scripts/check_release_metadata.py:32`; `CHANGELOG.md:438` | 10.5281/zenodo.22339487 | paneldx: structural validation for longitudinal datasets (2026) | resolves (DataCite) to Zenodo record 22340279; title matches CITATION.cff | OK |
| `CITATION.cff:31-43` | 10.1016/j.patter.2023.100804 | Leakage and the reproducibility crisis in machine-learning-based science (2023) | title, authors, Patterns 4(9), 2023 | OK |
| `paneldx/packs/sources.py:46`; `docs/domain-packs.md:280` | 10.1093/ajcp/62.5.707 | CUMS and Delta Checks: A Systematic Approach to Quality Control (1974) | title, authors, AJCP 62(5):707-712; Iizuka 1982 credits it as the first delta check | OK |
| `paneldx/packs/sources.py:41`; `docs/domain-packs.md:280` | 10.1093/clinchem/21.11.1648 | Patients as Their Own Controls: Use of the Computer to Identify "Laboratory Error" (1975) | title, Clin Chem 21(11):1648-1653; "patients as their own controls" is its title | OK |
| `paneldx/packs/sources.py:36`; `docs/domain-packs.md:282` | 10.1093/clinchem/28.11.2244 | Multivariate delta check method for detecting specimen mix-up (1982) | title, authors, 28(11):2244-2248; abstract: specimen mix-up "is the most frequent and the most serious" | OK |
| `paneldx/packs/sources.py:51`; `docs/domain-packs.md:285` | 10.4103/2153-3539.93402 | How useful are delta checks in the 21st century? ... (2012) | title, J Pathol Inform 3:5; sensitivities "generally below 20% with the exception of creatinine" (simulation, five analytes) | OK |
| `paneldx/packs/sources.py:29`; `docs/domain-packs.md:289`; `paneldx/packs/lab.py` | 10.1515/almed-2020-0114 | Estimation of change limits (deltacheck) in clinical laboratory (2021) | title, Adv Lab Med 2(3):417-423; p5/p95 of relative change, scheduled inpatients, Bellvitge 2018, one-year window, Tables 1-2; all 18 limits in `lab.py` match | OK (see P4 for one docs sentence) |
| `paneldx/packs/sources.py:12`; `docs/domain-packs.md:294` | 10.1111/1475-6773.12272 | Identifying Possible False Matches in Anonymized Hospital Administrative Data without Patient Identifiers (2014 online / 2015 print) | title, HSR 50(4):1162-1178; six scenarios; 433 of 507,778 infants (0.1%); HES England | OK (see P3 for `hospital.py`) |
| `paneldx/packs/sources.py:17`; `docs/domain-packs.md:300` | 10.1186/1472-6947-11-7 | An efficient record linkage scheme using graphical analysis for identifier error detection (2011) | title, authors, BMC MIDM 11:7; "over 250 million health records ... within a large UK hospital group"; high-cardinality identifiers then a graph algorithm "detecting erroneous identifiers" | OK |
| `scripts/prepare_natural.py:27` | 10.7910/DVN/HG7NV7 | Data Expo 2009: Airline on time data (2008) | resolves (DataCite) | FIXED (F7) |
| `validation/protocol/protocol.json:1237` | arXiv:1908.06049 | ZeroER: Entity Resolution using Zero Labeled Examples (2019; SIGMOD 2020, pp. 1149-1164) | title; "unsupervised entity resolution" matches | OK |
| `validation/manifests/datasets.json` (emplUK) | 10.2307/2297968 | Some Tests of Specification for Panel Data ... (1991) | title, REStud 58(2):277-297 | OK |
| `validation/manifests/datasets.json` (gasoline) | 10.1016/0014-2921(83)90077-6 | Gasoline demand in the OECD (1983) | title (registered without the subtitle), EER 22(2):117-137 | OK |
| `validation/manifests/datasets.json` (sumhes) | 10.2307/2937941 | The Penn World Table (Mark 5) ... 1950-1988 (1991) | title, QJE 106(2):327-368 | OK |
| `validation/manifests/datasets.json` (beijing) | 10.24432/C5RK5G | Beijing Multi-Site Air Quality (2017) | title, year | OK |
| `validation/manifests/datasets.json` (online retail) | 10.24432/C5CG6D | Online Retail II (2012) | title, year | OK |
| `validation/manifests/datasets.json` (electricity) | 10.24432/C58C86 | ElectricityLoadDiagrams20112014 (2015) | title, year | OK |
| `validation/manifests/datasets.json` (MIMIC-IV demo) | 10.13026/dp1f-ex47 | MIMIC-IV Clinical Database Demo (2023) | title, year | OK |
| `validation/manifests/datasets.json` (eICU demo) | 10.13026/4mxk-na84 | eICU Collaborative Research Database Demo (2021) | title, year | OK |

### Statistics and method citations without an identifier

| Location | Citation as written | Checked against | Claim attributed | Result |
|---|---|---|---|---|
| `active_anchor.py:66`, `:286`; `how-it-works.md:342`; `protocol.md:1575` | Hoeffding 1956, Theorem 4 | Ann. Math. Statist. 27(3):713-721, doi:10.1214/aoms/1177728178 | binomial comparison of the upper tail for k ≥ n·mean + 1 | PROBLEM (P1: result confirmed, theorem number not) |
| `active_anchor.py:356` | Hoeffding 1963 | JASA 58(301):13-30, doi:10.1080/01621459.1963.10500830 | sampling without replacement is dominated in convex order by sampling with replacement (Sec. 6), so the Chernoff bound holds | OK |
| `active_anchor.py:76`, `:392`; `how-it-works.md:377`; `protocol.md:1527` | Chernoff (relative-entropy) bound | Chernoff 1952, Ann. Math. Statist. 23(4):493-507, doi:10.1214/aoms/1177729330 | exp(-n KL) tail bound for Bernoulli means | OK |
| `sources.py` (paneldx) `:19`, `:28`, `:80`, `:190`, `:327`; `how-it-works.md:434-439`; `domain-packs.md:239` | Clopper-Pearson one-sided bound; `beta.ppf(0.95, k+1, n-k)` | Clopper and Pearson 1934, Biometrika 26(4):404-413, doi:10.1093/biomet/26.4.404 | exact binomial bound; the formula and the k = 0 case 1 − 0.05^(1/n) are the standard Clopper-Pearson upper limit | OK |
| `README.md:172`; `how-it-works.md:82`, `:499`; `limitations.md:470`; `roadmap-0.6.0.md:72`, `:93`; `protocol.md:485`, `:755`, `:849`; `policy.py:141`; `evidence.py:447`, `:953`; `breaks.py:43`, `:75`, `:1221` | Benjamini-Hochberg | Benjamini and Hochberg 1995, JRSS B 57(1):289-300, doi:10.1111/j.2517-6161.1995.tb02031.x | step-up FDR adjustment | OK |
| `protocol.md:329`, `:1699` | Wilson intervals | Wilson 1927, JASA 22(158):209-212, doi:10.1080/01621459.1927.10502953 | score interval for one binomial proportion | OK |
| `breaks.py:39`, `:998` | Efron (2004) empirical null | JASA 99(465):96-104, doi:10.1198/016214504000000089 | the centre of many statistics fixes the null when the theoretical null does not fit | NOTE (fit method; see notes) |
| `breaks.py:1005` | Box (1954) | Ann. Math. Statist. 25(2):290-302, doi:10.1214/aoms/1177728786 | a quadratic form is close to a scaled chi-square a·χ²(v) | OK |
| `breaks.py:962` | Pickands 1975 | Ann. Statist. 3(1):119-131, doi:10.1214/aos/1176343003 | generalized Pareto tail above a high threshold | OK |
| `breaks.py:963` | Knijnenburg et al. 2009 | Bioinformatics 25(12):i161-i168, doi:10.1093/bioinformatics/btp211 ("Fewer permutations, more accurate P-values") | GPD tail for permutation p-values | OK |
| `breaks.py:932` | Castillo and Hadi 1997 | JASA 92(440):1609-1620, doi:10.1080/01621459.1997.10473683 ("Fitting the generalized Pareto distribution to data") | GPD fitted by percentiles (elemental percentile method) | OK |
| `how-it-works.md:504` | Bai 1994 | J. Time Ser. Anal. 15(5):453-472, doi:10.1111/j.1467-9892.1994.tb00204.x | least-squares change-point estimate | OK |
| `active_anchor.py:27`, `:107` | Zrnic & Candès, *Active Statistical Inference*, ICML 2024 | PMLR 235:62993-63010; arXiv:2403.03208 | optimal rule π ∝ sqrt(E[(Y − f(X))² given X]), which is sqrt(s(1 − s)) for a calibrated yes/no score; mixing with a uniform rule "helps to stabilize" it; the interval is asymptotic | OK |
| `active_anchor.py:28` | Gligorić et al., NAACL 2025 | "Can Unconfident LLM Annotations Be Used for Confident Conclusions?", NAACL 2025 (long), pp. 3514-3533, doi:10.18653/v1/2025.naacl-long.179 | LLM confidence in active inference | OK |
| `protocol.json:1237` | SMERED (PMLR v33) | Steorts, Hall and Fienberg, AISTATS 2014, PMLR 33:922-930 | Bayesian graphical record linkage | OK |
| `CITATION.cff` references | Kapoor and Narayanan 2023 | Patterns 4(9):100804 | title, authors, journal, volume, issue, year | OK |

### Domain packs: literature, standards and registries

| Location | Citation | Checked against | Result |
|---|---|---|---|
| `packs/sources.py:54-58`; `domain-packs.md:304-306`; `packs/finance.py:7` | Jarmin and Miranda 2002, CES-WP-02-17 | census.gov working paper (July 16, 2002) | PROBLEM (P2) |
| `packs/hospital.py:3-5` | Hagger-Johnson et al. 2015 (scenario list) | abstract, PMC4545352 | PROBLEM (P3) |
| `domain-packs.md:291-292` | Castro-Castro and Sanchez-Navarro 2021 ("do the most work") | full text, Table 3 | PROBLEM (P4) |
| `packs/lab.py` delta-limit table (18 analytes) | Castro-Castro and Sanchez-Navarro 2021, Tables 1-2 | full text, PMC10197470 | OK (all 18 p5/p95 values match) |
| `domain-packs.md:284` | CLSI EP33, 2016 | CLSI catalogue; cited as EP33 1st ed. 2016 by Castro-Castro 2021 | NOTE (P9: 2nd ed. 2023) |
| `domain-packs.md:284` | Straseski, ADLM Scientific Short, 2011 | "What limits should I use for my delta checks?", 27 Sep 2011, myadlm.org | NOTE (P9: AACC at the time) |
| `packs/sources.py` `SEC_CIK`; `codes.py` GM | SEC EDGAR, CIK not reassigned; CIK 40730 and 1467858 | EDGAR submissions: 40730 "Motors Liquidation Co" (formerly General Motors Corp to 2009-07-13); 1467858 "General Motors Co", 424B1 2010-11-18 | OK |
| `packs/sources.py` `CRSP_IDS`, `codes.py` `_CRSP` | CRSP: PERMNO/PERMCO permanent, tickers reassigned | CRSP data descriptions (standard definition) | OK |
| `packs/sources.py` `COMPUSTAT_GVKEY` | GVKEY permanent company identifier | Compustat documentation (standard definition) | OK |
| `codes.py` ticker C (1998, approximate) | CNN/Money 3 Feb 2005 | archived article: Citigroup took "C" after Daimler-Benz acquired Chrysler in 1998 | FIXED (F5; event confirmed) |
| `codes.py` ticker T (2005-12-01, approximate) | CNN/Money 3 Feb 2005; AT&T filings | AT&T press release "New AT&T To Begin Trading Under 'T'", trading from 1 Dec 2005 | FIXED (F6; the 2005 article predates the event and supports only that AT&T Corp. held T) |
| `codes.py` ticker GM (2010-11-18) | SEC EDGAR | as above | OK |
| `codes.py` `_ISO`; `domain-packs.md:55`, `:152-156` | ISO 3166 Maintenance Agency / ISO 3166-3 | ISO 3166-3 code table; iso.org page (403 to automated clients, live in archive 2026-11-26) | OK (link live) |
| `codes.py` ISO events: Burma 1989-06-18, Yemen 1990-05-22, Germany 1990-10-03, USSR 1991-12-26 (13 successors; BY/UA already coded), Czechoslovakia 1993-01-01, Zaire 1997-05-17, East Timor 2002-05-20, Yugoslavia 2003-02-04, Serbia and Montenegro 2006-06-03, Netherlands Antilles 2010-10-10, Sudan 2011-07-09 (11 events) | ISO 3166-3 (BUMM, YDYE, DDDE, SUHH, CSHH, ZRCD, TPTL, YUCS, CSXX, ANHH) and the political record | all codes and dates | OK (11) |
| `codes.py` `_CS_REUSED`; `domain-packs.md:154` | CS reused; ISO 3166-3 CSHH and CSXX | ISO 3166-3 | OK |
| `domain-packs.md:309-310` | "the one alpha-2 code ever reused" | ISO 3166-1 alpha-2 / 3166-3 | PROBLEM (P5) |
| `domain-packs.md:155-156` | ISO newsletter lag "weeks" | ISO newsletters V-5, V-8, VI-8, VI-10 | PROBLEM (P6) |
| `codes.py` `_CENSUS`; `domain-packs.md:55`, `:157-160`, `:310-312` | Census "Substantial Changes to Counties and County Equivalent Entities: 1970-Present" | census.gov (200) and its 1990s, 2000s, 2010s, 2020s pages | OK (link live; see P8 for "every") |
| `codes.py` FIPS events: Dade/Miami-Dade 1997-07-22, Clifton Forge 2001-07-01, Broomfield 2001-11-15, Skagway-Hoonah-Angoon 2007-06-20, Wrangell-Petersburg 2008-06-01, Bedford city 2013-07-01, Shannon/Oglala Lakota 2015-05-01, Wade Hampton/Kusilvak 2015-07-01, Valdez-Cordova 2019-01-02 (9 events) | Census change lists | codes and effective dates | OK (9) |
| `codes.py` FIPS Prince of Wales-Outer Ketchikan 2008-05-19 | Census change lists | code and date OK; kind simplified | NOTE (P8) |
| `codes.py` `_CT`; `domain-packs.md:55` | Federal Register 2022-12063, 6 June 2022 | federalregister.gov API (document exists; the page redirects automated clients to a gate) | NOTE (P7) |

### Data-source citations (`validation/manifests/datasets.json`) without an identifier

| Dataset | Citation | Checked against | Result |
|---|---|---|---|
| grunfeld | Grunfeld 1958, PhD dissertation, University of Chicago | standard source of the plm `Grunfeld` data | OK |
| produc | Munnell 1990, NEER, 3-22 | Boston Fed; RePEc | FIXED (F2: issue) |
| produc | Baltagi and Pinnoi 1995, Empirical Economics 20, 351-359 | Crossref doi:10.1007/BF01205444 | FIXED (F4: subtitle) |
| cigar | Baltagi and Levin 1992, SCED 3(2), 321-335 | Crossref doi:10.1016/0954-349X(92)90010-4 | OK |
| crime | Cornwell and Trumbull 1994, REStat 76(2), 360-366 | Crossref doi:10.2307/2109893 | OK |
| crime | Baltagi 2006, JAE 21(4) | Crossref doi:10.1002/jae.861 (pp. 543-547) | OK |
| laborsupply | Ziliak 1997, JBES 15(4), 419-431 | Crossref | FIXED (F3: subtitle) |
| parity | Coakley, Fuertes and Smith 2006, CSDA 50(9), 2361-2380 | Crossref doi:10.1016/j.csda.2004.12.015 | OK |
| snmesp | Alonso-Borrego and Arellano 1999, JBES 17(1), 36-49 | Crossref doi:10.1080/07350015.1999.10524795 | OK |
| males | Vella and Verbeek 1998, JAE 13, 163-183 | Crossref (13(2)) | OK |
| usseatbelts | Cohen and Einav 2003, REStat 85(4), 828-843 | Crossref doi:10.1162/003465303772815754 | OK |
| municipalities | Dahlberg and Johansson 2000, JAE 15, 401-416 | Crossref (15(4); registered spelling "behaviour") | OK |
| jtrain | Holzer, Block, Cheatham and Knott 1993, ILRR 46, 625-636 | Crossref doi:10.1177/001979399304600403 | FIXED (F1: title) |
| airfare, murder | Wooldridge, *Introductory Econometrics*, datasets | textbook data sets, also in the R package `wooldridge` | OK |
| beijing | Zhang et al. 2017, Proc. R. Soc. A 473(2205), 20170457 | Crossref doi:10.1098/rspa.2017.0457 | OK |
| MIMIC-IV demo | Goldberger et al. 2000, Circulation 101(23), e215-e220 | Crossref doi:10.1161/01.CIR.101.23.e215 | OK |

### Data-source and standards URLs

| URL | HTTP | Result |
|---|---|---|
| https://www.iso.org/iso-3166-country-codes.html | 403 (blocks automated clients) | live (archived 2026-11-26 with 200) |
| https://www.census.gov/programs-surveys/geography/technical-documentation/county-changes.html | 200 | OK |
| https://www.federalregister.gov/documents/2022/06/06/2022-12063 | 302 to an automated-client gate | document exists (API 200) |
| https://money.cnn.com/2005/02/03/markets/ticker_symbols/ | 503 | dead; replaced (F5, F6) |
| https://www.sec.gov/edgar/search/ | 200 | OK |
| https://doi.org/10.5281/zenodo.22339487 | 200 | OK |
| https://github.com/stemmatics/paneldx and the README's v0.6.0 blob links | 200 | OK (also enforced by `scripts/check_readme_links.py`) |
| https://pypi.org/project/paneldx/, .../0.6.0/ | 200 | OK |
| https://apps.bea.gov/regional/, https://www.fao.org/faostat/en/#data/QCL, https://nces.ed.gov/ccd/, https://nces.ed.gov/ipeds/, https://api.fdic.gov/banks/financials, https://ncua.gov, https://www.irs.gov/statistics/soi-tax-stats-county-data, https://gss.norc.org | 200 | OK |
| https://data.worldbank.org, https://www.imf.org/external/datamapper, https://data.cms.gov/provider-data/ | 403 (block automated clients) | live sites; not dead |

### Other

| Location | Reference | Result |
|---|---|---|
| `case_studies/popnet_reanalysis/README.md:9` | "the PopNet paper ... 2025" | PROBLEM (P10: no details to verify) |
| `ROADMAP.md`, `docs/roadmap-0.6.0.md`, `roadmap-0.7.0.md`, `roadmap-0.8.0.md` | no scholarly citations beyond the named methods above | OK |
| `.zenodo.json` | no references; related identifiers are the GitHub and PyPI URLs above | OK |

## Re-running

```
python -m scripts.check_references                 # the repository's default file set
python -m scripts.check_references path/refs.bib   # any files or directories, BibTeX included
python -m scripts.check_references --offline       # list citations without network access
```

Exit status 1 when any identifier is MISMATCH or NOT FOUND; UNREACHABLE is a
network outcome, not a verdict. The checker covers identifiers only; the
author-year rows above were checked by hand and need re-checking when the text
around them changes.
