"""Prepare the `held_out_3` panels of the 0.7.0 locked test (protocol 3.34.0).

    python -m scripts.prepare_heldout3 --raw <heldout3_raw> --out <dir>

Writes one CSV per panel plus `prepared.json` (SHA-256, bytes and shape of
every raw input, second-source file and panel). Nothing here runs paneldx or
any harness, and nothing reads a second source beyond hashing it: the panels are
long (key, period, values) frames built from the issuers' files by the fixed
rules below, written once so their SHA-256 can be registered.

Every panel keeps its issuer's own entity identifier as the key and drops every
other identifier (names, addresses, ZIP codes, state agency codes), because an
invariant identifier beside a corrupted key would tell the checker the truth.
Semantic columns (state, ownership, sex, birth cohort, ...) are kept: the 0.7.0
domain packs declare invariants, counters and orderings on them.

Panels with an official second source (source cards, shape-aware lookup):

- faostat_crops: FAOSTAT QCL, country x crop x year, 2012-2023, nine cereals and
  soya beans; second source USDA FAS PSD (marketing years).
- nces_ccd_wa: NCES CCD LEA membership, Washington LEAs, school years 2016-17
  to 2021-22; second source OSPI Report Card Enrollment (district, all grades).
- fdic_banks: FDIC BankFind financials at each 31 December, 2015-2024; second
  source FFIEC CDR bulk call reports (Schedule RC, POR crosswalk IDRSSD-CERT).

Domain panels (0.7.0 domain packs):

- cms_nursing_homes (clinical, facility): CMS Provider Information, CCN x
  annual December archive, 2019-2025.
- eicu_demo_labs (clinical, patient/lab): eICU-CRD demo 2.0.1, ICU stay x lab
  draw offset, twelve routine labs, with the stay's patient fields.
- ncua_credit_unions (finance): NCUA 5300 call report at each December cycle,
  2019-2024.
- irs_soi_county (geography): IRS SOI county income, tax years 2015-2022, every
  county except those of AK, CT, SD and VA (the states with county code changes
  documented for these years; left to the natural-experiments study).
- ipeds_institutions (education): IPEDS HD directory and EFFY 12-month
  enrollment, 2015-2023.
- gss_panel_2010 (education/HR, persons): GSS 2010-2014 panel, respondent x
  wave.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import re
import zipfile
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

# --------------------------------------------------------------------------
# where every raw file came from
# --------------------------------------------------------------------------

FAO_URL = "https://bulks-faostat.fao.org/production/"
FAO_ZIP = "Production_Crops_Livestock_E_All_Data_(Normalized).zip"
CCD_URL = "https://nces.ed.gov/ccd/{}/zip/"
CCD_FILES = {
    2016: ("data", "ccd_lea_052_1617_l_2a_11212017.zip"),
    2017: ("Data", "ccd_lea_052_1718_l_1a_083118.zip"),
    2018: ("data", "ccd_lea_052_1819_l_1a_091019.zip"),
    2019: ("Data", "ccd_lea_052_1920_l_1a_082120.zip"),
    2020: ("Data", "ccd_lea_052_2021_l_1a_080621.zip"),
    2021: ("Data", "ccd_lea_052_2122_l_1a_071722.zip"),
}
FDIC_URL = (
    "https://api.fdic.gov/banks/financials?filters=REPDTE:{y}1231"
    "&fields=CERT,REPDTE,ASSET,DEP,EQ,NETINC&sort_by=CERT&sort_order=ASC&limit=10000&format=csv"
)
CDR_URL = (
    "https://cdr.ffiec.gov/public/PWS/DownloadBulkData.aspx (Call Reports -- Single Period, "
    "12/31/{y}, tab delimited)"
)
OSPI_URL = (
    "https://data.wa.gov/resource/rxjk-6ieq.csv?$where=organizationlevel=%27District%27"
    "%20AND%20gradelevel=%27All%20Grades%27&$order=schoolyear,districtcode&$limit=50000"
)
CMS_URL = (
    "https://data.cms.gov/provider-data/sites/default/files/dataset-archives/theme/"
    "nursing-homes/nursing-homes_{}.zip"
)
CMS_SNAPSHOTS = {
    2019: "2019-12-17",
    2020: "2020-12-21",
    2021: "2021-12-27",
    2022: "2022-12-02",
    2023: "2023-12-21",
    2024: "2024-12-20",
    2025: "2025-12-15",
}
EICU_ZIP = "eicu-collaborative-research-database-demo-2.0.1.zip"
EICU_URL = "https://physionet.org/content/eicu-crd-demo/get-zip/2.0.1/"
NCUA_URL = "https://ncua.gov/files/publications/analysis/call-report-data-{}-12.zip"
IRS_URL = "https://www.irs.gov/pub/irs-soi/{:02d}incyallnoagi.csv"
IPEDS_URL = "https://nces.ed.gov/ipeds/datacenter/data/{}.zip"
GSS_ZIP = "GSS_2010_Panel_stata.zip"
GSS_URL = "https://gss.norc.org/content/dam/gss/get-the-data/documents/stata/" + GSS_ZIP

FAO_YEARS = range(2012, 2024)
FDIC_YEARS = range(2015, 2025)
NCUA_YEARS = range(2019, 2025)
IRS_YEARS = range(2015, 2023)
IPEDS_YEARS = range(2015, 2024)


def _inputs(pairs: list[tuple[str, str]]) -> list[dict[str, str]]:
    return [{"file": f, "url": u} for f, u in pairs]


# --------------------------------------------------------------------------
# second-source panels
# --------------------------------------------------------------------------

# FAOSTAT item codes -> the PSD commodity each is compared with in Stage 2.
FAO_ITEMS = {
    15: "wheat",
    56: "maize (corn)",
    27: "rice (paddy; PSD reports milled)",
    44: "barley",
    83: "sorghum",
    75: "oats",
    71: "rye",
    79: "millet",
    236: "soya beans",
}
FAO_ELEMENTS = {5312: "area_harvested_ha", 5510: "production_t", 5412: "yield_kg_ha"}
FAO_CHINA_AGGREGATE = 351  # "China" = mainland + Taiwan + Hong Kong + Macao; the parts are kept


def prepare_faostat(raw: Path) -> pd.DataFrame:
    with zipfile.ZipFile(raw / "faostat" / FAO_ZIP) as z:
        member = FAO_ZIP.replace(".zip", ".csv")
        df = pd.read_csv(
            z.open(member),
            encoding="latin-1",
            usecols=["Area Code", "Item Code", "Element Code", "Year", "Value"],
        )
    keep = (
        (df["Area Code"] < 5000)
        & (df["Area Code"] != FAO_CHINA_AGGREGATE)
        & df["Item Code"].isin(FAO_ITEMS)
        & df["Element Code"].isin(FAO_ELEMENTS)
        & df["Year"].isin(FAO_YEARS)
    )
    df = df[keep].rename(
        columns={"Area Code": "area_code", "Item Code": "item_code", "Year": "year"}
    )
    wide = df.pivot_table(
        index=["area_code", "item_code", "year"],
        columns="Element Code",
        values="Value",
        aggfunc="first",
    )
    wide = wide.rename(columns=FAO_ELEMENTS).reset_index()
    wide.columns.name = None
    wide = wide.dropna(subset=list(FAO_ELEMENTS.values()), how="all")
    return _finish(wide, ["area_code", "item_code"], "year", list(FAO_ELEMENTS.values()))


CCD_GRADES = {
    "Pre-Kindergarten": "pk",
    "Kindergarten": "kg",
    **{f"Grade {g}": f"g{g:02d}" for g in range(1, 13)},
    "Ungraded": "ug",
}


def _ccd_frame(path: Path) -> pd.DataFrame:
    cols = ["ST", "LEAID", "GRADE", "TOTAL_INDICATOR", "STUDENT_COUNT"]
    with zipfile.ZipFile(path) as z:
        name = next(n for n in z.namelist() if n.lower().endswith((".csv", "_csv.zip")))
        if name.lower().endswith(".zip"):
            with zipfile.ZipFile(io.BytesIO(z.read(name))) as inner:
                csv_name = next(n for n in inner.namelist() if n.lower().endswith(".csv"))
                return pd.read_csv(inner.open(csv_name), usecols=cols, dtype=str)
        return pd.read_csv(z.open(name), usecols=cols, dtype=str)


def prepare_ccd(raw: Path) -> pd.DataFrame:
    frames = []
    for year, (_, file) in CCD_FILES.items():
        df = _ccd_frame(raw / "ccd" / file)
        df = df[df["ST"] == "WA"]
        df["STUDENT_COUNT"] = pd.to_numeric(df["STUDENT_COUNT"], errors="coerce")
        units = df[df["TOTAL_INDICATOR"] == "Education Unit Total"]
        total = units.set_index("LEAID")["STUDENT_COUNT"].rename("total")
        grades = df[
            (df["TOTAL_INDICATOR"] == "Subtotal 4 - By Grade") & df["GRADE"].isin(CCD_GRADES)
        ]
        wide = grades.pivot_table(
            index="LEAID", columns="GRADE", values="STUDENT_COUNT", aggfunc="first"
        )
        wide = wide.rename(columns=CCD_GRADES)
        out = pd.concat([total, wide], axis=1).reset_index().rename(columns={"index": "LEAID"})
        out.insert(1, "year", year)
        frames.append(out)
    df = pd.concat(frames, ignore_index=True).rename(columns={"LEAID": "leaid"})
    values = ["total", *[c for c in CCD_GRADES.values() if c in df.columns]]
    return _finish(df, ["leaid"], "year", values)


def prepare_fdic(raw: Path) -> pd.DataFrame:
    frames = []
    for year in FDIC_YEARS:
        df = pd.read_csv(raw / "fdic" / f"fdic_financials_{year}1231.csv")
        df["year"] = year
        frames.append(df)
    df = pd.concat(frames, ignore_index=True).rename(columns=str.lower)
    return _finish(df, ["cert"], "year", ["asset", "dep", "eq", "netinc"])


# --------------------------------------------------------------------------
# domain panels
# --------------------------------------------------------------------------

# 2019's archive uses short names; 2020 on the long ones (CCN renamed in 2023).
CMS_COLUMNS = {
    "ccn": ("PROVNUM", "Federal Provider Number", "CMS Certification Number (CCN)"),
    "state": ("STATE", "Provider State", "State"),
    "county_ssa": ("COUNTY_SSA", "Provider SSA County Code"),
    "ownership_type": ("OWNERSHIP", "Ownership Type"),
    "provider_type": ("CERTIFICATION", "Provider Type"),
    "in_hospital": ("INHOSP", "Provider Resides in Hospital"),
    "ccrc": ("CCRC_FACIL", "Continuing Care Retirement Community"),
    "first_approved": (
        "PARTICIPATION_DATE",
        "Date First Approved to Provide Medicare and Medicaid Services",
    ),
    "certified_beds": ("BEDCERT", "Number of Certified Beds"),
    "avg_residents": ("RESTOT", "Average Number of Residents per Day"),
    "overall_rating": ("Overall_Rating", "Overall Rating"),
    "total_nurse_hprd": (
        "TOTHRD",
        "Reported Total Nurse Staffing Hours per Resident per Day",
    ),
}


def _cms_snapshot(path: Path) -> pd.DataFrame:
    with zipfile.ZipFile(path) as z:
        name = next(n for n in z.namelist() if "ProviderInfo" in n and n.endswith(".csv"))
        df = pd.read_csv(z.open(name), encoding="latin-1", dtype=str)
    out = {}
    for target, sources in CMS_COLUMNS.items():
        source = next(s for s in sources if s in df.columns)
        out[target] = df[source]
    return pd.DataFrame(out)


def prepare_cms(raw: Path) -> pd.DataFrame:
    frames = []
    for year, stamp in CMS_SNAPSHOTS.items():
        df = _cms_snapshot(raw / "cms" / f"nursing-homes_{stamp}.zip")
        df.insert(1, "year", year)
        frames.append(df)
    df = pd.concat(frames, ignore_index=True)
    df["first_approved"] = pd.to_datetime(df["first_approved"], format="mixed").dt.strftime(
        "%Y-%m-%d"
    )
    for col in ("certified_beds", "avg_residents", "overall_rating", "total_nurse_hprd"):
        df[col] = pd.to_numeric(df[col], errors="coerce")
    values = [c for c in CMS_COLUMNS if c != "ccn"]
    return _finish(df, ["ccn"], "year", values)


EICU_LABS = {
    "sodium": "sodium",
    "potassium": "potassium",
    "chloride": "chloride",
    "bicarbonate": "bicarbonate",
    "BUN": "bun",
    "creatinine": "creatinine",
    "glucose": "glucose",
    "calcium": "calcium",
    "Hgb": "hgb",
    "Hct": "hct",
    "WBC x 1000": "wbc",
    "platelets x 1000": "platelets",
}
EICU_PATIENT = ["gender", "age", "ethnicity", "hospitalid", "unittype", "admissionheight"]


def prepare_eicu(raw: Path) -> pd.DataFrame:
    prefix = EICU_ZIP.removesuffix(".zip") + "/"
    with zipfile.ZipFile(raw / "eicu" / EICU_ZIP) as z:
        lab = pd.read_csv(
            z.open(prefix + "lab.csv.gz"),
            compression="gzip",
            usecols=["patientunitstayid", "labresultoffset", "labname", "labresult"],
        )
        patient = pd.read_csv(
            z.open(prefix + "patient.csv.gz"),
            compression="gzip",
            usecols=["patientunitstayid", *EICU_PATIENT],
            dtype={"age": str},
        )
    lab = lab[lab["labname"].isin(EICU_LABS)]
    wide = lab.pivot_table(
        index=["patientunitstayid", "labresultoffset"],
        columns="labname",
        values="labresult",
        aggfunc="mean",
    ).rename(columns=EICU_LABS)
    wide.columns.name = None
    df = wide.reset_index().merge(patient, on="patientunitstayid", how="left")
    values = [*EICU_PATIENT, *EICU_LABS.values()]
    return _finish(df, ["patientunitstayid"], "labresultoffset", values)


NCUA_FOICU = {
    "STATE": "state",
    "CU_TYPE": "cu_type",
    "CharterState": "charter_state",
    "YEAR_OPENED": "year_opened",
    "Peer_Group": "peer_group",
}
NCUA_ACCOUNTS = {
    "ACCT_010": "total_assets",
    "ACCT_018": "shares_deposits",
    "ACCT_025B": "loans_leases",
    "ACCT_083": "members",
    "ACCT_997": "net_worth",
}


def _ncua_year(path: Path) -> pd.DataFrame:
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        foicu = pd.read_csv(z.open("FOICU.txt"), encoding="latin-1", dtype=str)
        df = foicu[["CU_NUMBER", *NCUA_FOICU]].rename(columns=NCUA_FOICU)
        found: dict[str, pd.Series] = {}
        for name in sorted(n for n in names if n.upper().startswith("FS220")):
            table = pd.read_csv(z.open(name), encoding="latin-1", dtype=str)
            table.columns = [c.upper() for c in table.columns]
            for account in NCUA_ACCOUNTS:
                if account in table.columns and account not in found:
                    found[account] = table.set_index("CU_NUMBER")[account]
    missing = sorted(set(NCUA_ACCOUNTS) - set(found))
    if missing:
        raise ValueError(f"{path.name}: accounts not found: {missing}")
    accounts = pd.DataFrame(found).rename(columns=NCUA_ACCOUNTS)
    accounts = accounts.apply(pd.to_numeric, errors="coerce")
    return df.merge(accounts, left_on="CU_NUMBER", right_index=True, how="left")


def prepare_ncua(raw: Path) -> pd.DataFrame:
    frames = []
    for year in NCUA_YEARS:
        df = _ncua_year(raw / "ncua" / f"call-report-data-{year}-12.zip")
        df.insert(1, "year", year)
        frames.append(df)
    df = pd.concat(frames, ignore_index=True).rename(columns={"CU_NUMBER": "cu_number"})
    df["cu_number"] = df["cu_number"].astype(int)
    values = [*NCUA_FOICU.values(), *NCUA_ACCOUNTS.values()]
    return _finish(df, ["cu_number"], "year", values)


# States whose county codes changed in or near 2015-2022 (Census "substantial
# changes to counties"): Alaska (Wade Hampton -> Kusilvak 2015; Valdez-Cordova
# split 2019), South Dakota (Shannon -> Oglala Lakota 2015), Virginia (Bedford
# city into Bedford County 2013), Connecticut (planning regions 2022).
IRS_EXCLUDED_STATES = ("AK", "CT", "SD", "VA")
IRS_VALUES = ["n1", "n2", "a00100", "n00200", "a00200", "a00300", "a00600", "a00900"]


def prepare_irs(raw: Path) -> pd.DataFrame:
    frames = []
    for year in IRS_YEARS:
        df = pd.read_csv(raw / "irs_soi" / f"{year % 100:02d}incyallnoagi.csv", encoding="latin-1")
        df.columns = [c.lower() for c in df.columns]
        df = df[
            (df["statefips"] != 0)
            & (df["countyfips"] != 0)
            & ~df["state"].isin(IRS_EXCLUDED_STATES)
        ].copy()
        df["county_fips"] = df["statefips"].map("{:02d}".format) + df["countyfips"].map(
            "{:03d}".format
        )
        df["year"] = year
        frames.append(df[["county_fips", "year", "state", *IRS_VALUES]])
    df = pd.concat(frames, ignore_index=True)
    return _finish(df, ["county_fips"], "year", ["state", *IRS_VALUES])


IPEDS_HD = [
    "stabbr",
    "sector",
    "control",
    "iclevel",
    "locale",
    "hbcu",
    "tribal",
    "deggrant",
    "hloffer",
    "instsize",
]


def _ipeds_csv(path: Path, revised_first: bool) -> pd.DataFrame:
    with zipfile.ZipFile(path) as z:
        names = sorted(n for n in z.namelist() if n.lower().endswith(".csv"))
        revised = [n for n in names if n.lower().endswith("_rv.csv")]
        name = revised[0] if revised and revised_first else names[0]
        df = pd.read_csv(z.open(name), encoding="latin-1", low_memory=False)
    # Some years carry a byte-order mark before the first column name.
    df.columns = [re.sub(r"[^a-z0-9_]", "", c.lower()) for c in df.columns]
    return df


def prepare_ipeds(raw: Path) -> pd.DataFrame:
    frames = []
    for year in IPEDS_YEARS:
        hd = _ipeds_csv(raw / "ipeds" / f"HD{year}.zip", revised_first=True)
        effy = _ipeds_csv(raw / "ipeds" / f"EFFY{year}.zip", revised_first=True)
        total = effy[effy["effylev"] == 1].set_index("unitid")["efytotlt"].rename("enrollment_12m")
        df = hd[["unitid", *IPEDS_HD]].merge(total, left_on="unitid", right_index=True, how="left")
        df.insert(1, "year", year)
        frames.append(df)
    df = pd.concat(frames, ignore_index=True)
    return _finish(df, ["unitid"], "year", [*IPEDS_HD, "enrollment_12m"])


GSS_VARIABLES = [
    "sex",
    "race",
    "hispanic",
    "cohort",
    "born",
    "reg16",
    "age",
    "educ",
    "degree",
    "marital",
    "region",
    "childs",
    "hompop",
    "wrkstat",
    "hrs1",
    "prestg10",
    "realinc",
]


def prepare_gss(raw: Path) -> pd.DataFrame:
    with zipfile.ZipFile(raw / "gss" / GSS_ZIP) as z:
        name = next(n for n in z.namelist() if n.endswith(".dta"))
        wide = pd.read_stata(io.BytesIO(z.read(name)), convert_categoricals=False)
    frames = []
    for wave in (1, 2, 3):
        cols = {f"{v}_{wave}": v for v in GSS_VARIABLES}
        part = wide[["id_1", f"year_{wave}", *cols]].rename(
            columns={"id_1": "respondent", f"year_{wave}": "year", **cols}
        )
        frames.append(part[part["year"].notna()])
    df = pd.concat(frames, ignore_index=True)
    df["respondent"] = df["respondent"].astype(int)
    df["year"] = df["year"].astype(int)
    return _finish(df, ["respondent"], "year", GSS_VARIABLES)


# --------------------------------------------------------------------------
# the registry of panels
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class PanelSpec:
    file: str
    build: Callable[[Path], pd.DataFrame]
    key: list[str]
    time_column: str
    raw: list[dict[str, str]]
    second_source: list[dict[str, str]] = field(default_factory=list)


SPECS: dict[str, PanelSpec] = {
    "faostat_crops": PanelSpec(
        "faostat_crops.csv",
        prepare_faostat,
        ["area_code", "item_code"],
        "year",
        _inputs([(f"faostat/{FAO_ZIP}", FAO_URL + FAO_ZIP)]),
        _inputs(
            [
                (
                    "usda_psd/psd_alldata_csv.zip",
                    "https://apps.fas.usda.gov/psdonline/downloads/psd_alldata_csv.zip",
                )
            ]
        ),
    ),
    "nces_ccd_wa": PanelSpec(
        "nces_ccd_wa.csv",
        prepare_ccd,
        ["leaid"],
        "year",
        _inputs([(f"ccd/{f}", CCD_URL.format(d) + f) for d, f in CCD_FILES.values()]),
        _inputs([("ospi/ospi_report_card_enrollment_district_all_grades.csv", OSPI_URL)]),
    ),
    "fdic_banks": PanelSpec(
        "fdic_banks.csv",
        prepare_fdic,
        ["cert"],
        "year",
        _inputs([(f"fdic/fdic_financials_{y}1231.csv", FDIC_URL.format(y=y)) for y in FDIC_YEARS]),
        _inputs(
            [
                (f"ffiec_cdr/FFIEC_CDR_Call_Bulk_All_Schedules_1231{y}.zip", CDR_URL.format(y=y))
                for y in FDIC_YEARS
            ]
        ),
    ),
    "cms_nursing_homes": PanelSpec(
        "cms_nursing_homes.csv",
        prepare_cms,
        ["ccn"],
        "year",
        _inputs(
            [(f"cms/nursing-homes_{s}.zip", CMS_URL.format(s)) for s in CMS_SNAPSHOTS.values()]
        ),
    ),
    "eicu_demo_labs": PanelSpec(
        "eicu_demo_labs.csv",
        prepare_eicu,
        ["patientunitstayid"],
        "labresultoffset",
        _inputs([(f"eicu/{EICU_ZIP}", EICU_URL)]),
    ),
    "ncua_credit_unions": PanelSpec(
        "ncua_credit_unions.csv",
        prepare_ncua,
        ["cu_number"],
        "year",
        _inputs([(f"ncua/call-report-data-{y}-12.zip", NCUA_URL.format(y)) for y in NCUA_YEARS]),
    ),
    "irs_soi_county": PanelSpec(
        "irs_soi_county.csv",
        prepare_irs,
        ["county_fips"],
        "year",
        _inputs(
            [(f"irs_soi/{y % 100:02d}incyallnoagi.csv", IRS_URL.format(y % 100)) for y in IRS_YEARS]
        ),
    ),
    "ipeds_institutions": PanelSpec(
        "ipeds_institutions.csv",
        prepare_ipeds,
        ["unitid"],
        "year",
        _inputs(
            [
                (f"ipeds/{t}{y}.zip", IPEDS_URL.format(f"{t}{y}"))
                for y in IPEDS_YEARS
                for t in ("HD", "EFFY")
            ]
        ),
    ),
    "gss_panel_2010": PanelSpec(
        "gss_panel_2010.csv",
        prepare_gss,
        ["respondent"],
        "year",
        _inputs([(f"gss/{GSS_ZIP}", GSS_URL)]),
    ),
}


# --------------------------------------------------------------------------
# writing
# --------------------------------------------------------------------------


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_path(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _finish(df: pd.DataFrame, key: list[str], time: str, values: list[str]) -> pd.DataFrame:
    out = df[[*key, time, *values]].sort_values([*key, time], kind="stable")
    out = out.reset_index(drop=True)
    if out.duplicated([*key, time]).any():
        raise ValueError(f"duplicate {'+'.join(key)}-{time} rows")
    return out


def csv_bytes(df: pd.DataFrame) -> bytes:
    """Deterministic CSV: fixed column order, '\\n' line ends, shortest float repr."""
    return df.to_csv(index=False, lineterminator="\n").encode()


def shape_of(df: pd.DataFrame, key: list[str], time: str) -> dict:
    per = df.groupby(key).size()
    periods = int(df[time].nunique())
    return {
        "rows": len(df),
        "columns_after_drop": df.shape[1],
        "entities": len(per),
        "periods": periods,
        "period_range": f"{df[time].min()}-{df[time].max()}",
        "balanced": bool(per.nunique() == 1 and per.iloc[0] == periods),
    }


def _file_record(raw: Path, item: dict[str, str]) -> dict:
    path = raw / item["file"]
    return {**item, "sha256": sha256_path(path), "bytes": path.stat().st_size}


def prepare_one(name: str, raw: Path, out: Path) -> dict:
    spec = SPECS[name]
    df = spec.build(raw)
    data = csv_bytes(df)
    (out / spec.file).write_bytes(data)
    return {
        "file": spec.file,
        "sha256": sha256_bytes(data),
        "bytes": len(data),
        "key": spec.key,
        "time_column": spec.time_column,
        "columns": list(df.columns),
        "dtypes": {c: str(t) for c, t in df.dtypes.items()},
        "missing": {c: int(n) for c, n in df.isna().sum().items()},
        "shape": shape_of(df, spec.key, spec.time_column),
        "raw_inputs": [_file_record(raw, item) for item in spec.raw],
        "second_source_inputs": [_file_record(raw, item) for item in spec.second_source],
    }


def prepare_all(raw: Path, out: Path, names: list[str]) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    path = out / "prepared.json"
    record = json.loads(path.read_text()) if path.exists() else {"panels": {}}
    for name in names:
        record["panels"][name] = prepare_one(name, raw, out)
        path.write_text(json.dumps(record, indent=1, sort_keys=True) + "\n")
    return record


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--raw", type=Path, required=True, help="directory of the raw files")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--panels", nargs="*", default=list(SPECS), choices=list(SPECS))
    args = parser.parse_args(argv)
    record = prepare_all(args.raw, args.out, args.panels)
    for name in args.panels:
        info = record["panels"][name]
        print(f"{name}: {info['shape']} sha256 {info['sha256']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
