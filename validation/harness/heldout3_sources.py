"""The second sources of the 0.7.0 locked test (`held_out_3`, Stage 2), and how a lookup reads them.

Three panels, each checked against a second issuer (validation/freeze_0.7.0_draft.md 3.2):

- ``fdic_banks`` (FDIC BankFind, total assets at 31 December) against the FFIEC
  Central Data Repository's bulk Call Reports: Schedule RC item 12, total assets,
  ``RCFD2170`` where present, else ``RCON2170``; the FDIC certificate number is
  linked to the filer through the same quarter's POR file. Relative tolerance 0.01.
- ``nces_ccd_wa`` (NCES Common Core of Data, Washington LEA membership) against the
  Washington OSPI Report Card enrollment file, district level, all grades. School
  years 2017-18 to 2020-21 only. A district disagrees when the gap is over 5% *and*
  over 10 students. The NCES LEAID is linked to OSPI's district code through the
  state LEA ID (``ST_LEAID`` = ``WA-<district code>``) in the CCD files of the same
  school years.
- ``faostat_crops`` (FAOSTAT QCL, production in tonnes) against USDA PSD
  production (1,000 t x 1,000). Relative tolerance 0.25. Crops: wheat, maize,
  barley, sorghum, oats, rye, rice (PSD rough production against FAO paddy) and
  soybeans; millet is not compared. PSD market year Y is FAO year Y in the
  northern hemisphere and Y + 1 in the southern. EU members, China/Taiwan and
  Belgium/Luxembourg are excluded as ambiguous units. The FAO area code is linked
  to PSD's country code by name, from the two code lists.

Every tolerance, crosswalk and exclusion here was fixed from the issuers'
documentation and code lists before any panel value was compared with any source
value. Two settings were decided while writing this module, also before any
comparison:

- **Hemisphere.** The freeze draft names "PSD's marketing-year table" for the
  hemisphere rule. That table is not among the registered raw files, so the
  hemisphere is fixed by geography: a country is "southern" when most of its
  land lies south of the equator (``SOUTHERN``).
- **Scope.** `paneldx.lookup` answers "not one entity" for an ID the source does
  not cover (R1, unresolved). A user measures a source card only on IDs the
  source covers, so Stage 2 keeps the IDs whose crosswalk entity appears in the
  official extract. That is a property of the code lists, not of any value.

``build_extracts`` turns the raw files into the small extracts the locked run
reads; the run itself needs neither the raw files nor a network.
"""

from __future__ import annotations

import io
import re
import unicodedata
import zipfile
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from paneldx.lookup import Check
from validation.harness.heldout2_sources import SourceSpec

# --------------------------------------------------------------------------
# A tolerance with an absolute floor (NCES: 5%, or 10 students or fewer)
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class RelativeWithFloor(Check):
    """Disagrees only when the relative gap exceeds ``tolerance`` *and* the
    absolute gap exceeds ``floor``. A missing value on either side is not a
    disagreement, as in `paneldx.lookup.Check`."""

    floor: float = 0.0

    def disagrees(self, x: np.ndarray, o: np.ndarray) -> np.ndarray:
        relative = super().disagrees(x, o)
        both = np.isfinite(x) & np.isfinite(o)
        return np.asarray(relative & both & (np.abs(x - o) > self.floor))


# --------------------------------------------------------------------------
# The three panels
# --------------------------------------------------------------------------

FFIEC_FILE = "official_ffiec_total_assets.csv"
OSPI_FILE = "official_ospi_enrollment.csv"
NCES_CROSSWALK_FILE = "crosswalk_nces_leaid_ospi.csv"
PSD_FILE = "official_psd_production.csv"
FAO_CROSSWALK_FILE = "crosswalk_fao_area_psd.csv"
EXTRACT_FILES = (FFIEC_FILE, OSPI_FILE, NCES_CROSSWALK_FILE, PSD_FILE, FAO_CROSSWALK_FILE)

FAO_KEY = "area_item"  # the compound key as one column, "area_code|item_code"

SPECS: dict[str, SourceSpec] = {
    "fdic_banks": SourceSpec(
        panel="fdic_banks",
        file="fdic_banks.csv",
        key="cert",
        time_column="year",
        checks=(Check("asset", "total_assets", 0.01),),
        official_file=FFIEC_FILE,
        stated_source_error=0.0,  # measured by the source card, never stated
        tolerance_basis=(
            "Both series are the same Call Report item (RC-12, thousands of dollars). "
            "Differences come only from amended filings taken up at different times. 1%."
        ),
        source_error_basis="measured: one-sided Clopper-Pearson bound on 60 random IDs",
    ),
    "nces_ccd_wa": SourceSpec(
        panel="nces_ccd_wa",
        file="nces_ccd_wa.csv",
        key="leaid",
        time_column="year",
        checks=(RelativeWithFloor("total", "all_students", 0.05, floor=10.0),),
        official_file=OSPI_FILE,
        stated_source_error=0.0,
        tolerance_basis=(
            "Both count October enrollment, but NCES receives it through EDFacts and "
            "OSPI publishes its own Report Card count; tribal-compact, institutional "
            "and ALE students are counted differently. 5%, or 10 students or fewer."
        ),
        source_error_basis="measured: one-sided Clopper-Pearson bound on 60 random IDs",
    ),
    "faostat_crops": SourceSpec(
        panel="faostat_crops",
        file="faostat_crops.csv",
        key=FAO_KEY,
        time_column="year",
        checks=(Check("production_t", "production_t", 0.25),),
        official_file=PSD_FILE,
        stated_source_error=0.0,
        tolerance_basis=(
            "Different issuers and calendars: FAO harvest year from national returns, "
            "PSD market year from attache estimates. Coarse on purpose (25%): it "
            "catches a wrong country or crop, not a small disagreement."
        ),
        source_error_basis="measured: one-sided Clopper-Pearson bound on 60 random IDs",
    ),
}

NCES_YEARS = (2017, 2018, 2019, 2020)  # school years 2017-18 .. 2020-21
FFIEC_YEARS = tuple(range(2015, 2025))


def stage2_frame(panel: str, frame: pd.DataFrame) -> pd.DataFrame:
    """The panel as Stage 2 reads it: one key column (FAOSTAT's compound key joined)."""
    if panel != "faostat_crops":
        return frame
    out = frame.copy()
    out.insert(0, FAO_KEY, out["area_code"].astype(str) + "|" + out["item_code"].astype(str))
    return out.drop(columns=["area_code", "item_code"])


# --------------------------------------------------------------------------
# Official records and crosswalks, as the locked run reads them from the bundle
# --------------------------------------------------------------------------


def official_for(panel: str, data_dir: Path) -> pd.DataFrame:
    """The official extract indexed by (entity, period)."""
    spec = SPECS[panel]
    frame = pd.read_csv(data_dir / spec.official_file, dtype={"entity": str})
    return frame.set_index(["entity", "period"]).sort_index()


def crosswalk(panel: str, ids, data_dir: Path) -> dict:
    """Panel ID -> official entity. IDs outside the table are unresolved (R1)."""
    if panel == "fdic_banks":
        return {i: str(int(i)) for i in ids}
    if panel == "nces_ccd_wa":
        table = pd.read_csv(data_dir / NCES_CROSSWALK_FILE, dtype=str)
        link = dict(zip(table["leaid"], table["district"], strict=True))
        return {i: link[str(int(i))] for i in ids if str(int(i)) in link}
    if panel == "faostat_crops":
        table = pd.read_csv(data_dir / FAO_CROSSWALK_FILE, dtype=str)
        link = dict(zip(table["area_code"], table["psd_code"], strict=True))
        out = {}
        for i in ids:
            area, item = str(i).split("|")
            if area in link and int(item) in PSD_COMMODITIES.values():
                out[i] = f"{link[area]}|{item}"
        return out
    raise ValueError(f"no crosswalk for {panel!r}")


def in_scope(ids, cw: dict, official: pd.DataFrame) -> list:
    """IDs whose crosswalk entity is in the official extract (module docstring, Scope)."""
    known = set(official.index.get_level_values(0))
    return [i for i in ids if cw.get(i) in known]


# --------------------------------------------------------------------------
# Raw files -> extracts (run once by build_extracts, never by the test)
# --------------------------------------------------------------------------


def _read_ffiec_table(archive: zipfile.ZipFile, prefix: str, columns: list[str]) -> pd.DataFrame:
    name = next(n for n in archive.namelist() if n.startswith(prefix))
    text = archive.read(name).decode("utf-8", errors="replace")
    frame = pd.read_csv(io.StringIO(text), sep="\t", dtype=str, low_memory=False)
    frame.columns = [c.strip().strip('"') for c in frame.columns]
    frame = frame[frame["IDRSSD"].str.strip().str.fullmatch(r"\d+", na=False)]
    return frame[[c for c in columns if c in frame.columns]]


def ffiec_extract(raw: Path) -> pd.DataFrame:
    """Total assets (thousands) by FDIC certificate and year, from the bulk Call Reports."""
    rows = []
    for year in FFIEC_YEARS:
        path = raw / "ffiec_cdr" / f"FFIEC_CDR_Call_Bulk_All_Schedules_1231{year}.zip"
        with zipfile.ZipFile(path) as archive:
            por = _read_ffiec_table(
                archive, "FFIEC CDR Call Bulk POR", ["IDRSSD", "FDIC Certificate Number"]
            )
            rc = _read_ffiec_table(
                archive, "FFIEC CDR Call Schedule RC ", ["IDRSSD", "RCFD2170", "RCON2170"]
            )
        rcfd = pd.to_numeric(rc.get("RCFD2170"), errors="coerce")
        rcon = pd.to_numeric(rc.get("RCON2170"), errors="coerce")
        rc = rc.assign(total_assets=rcfd.where(rcfd.notna(), rcon))
        merged = rc.merge(por, on="IDRSSD", how="inner")
        cert = pd.to_numeric(merged["FDIC Certificate Number"], errors="coerce")
        merged = merged.assign(entity=cert).dropna(subset=["entity", "total_assets"])
        merged = merged[merged["entity"] > 0]
        # A certificate filed by two filers in one year is ambiguous: unresolved.
        merged = merged[~merged["entity"].duplicated(keep=False)]
        rows.append(
            pd.DataFrame(
                {
                    "entity": merged["entity"].astype(int).astype(str),
                    "period": year,
                    "total_assets": merged["total_assets"].astype(float),
                }
            )
        )
    return pd.concat(rows, ignore_index=True)


def ospi_extract(raw: Path) -> pd.DataFrame:
    """District enrollment, all grades, school years 2017-18 .. 2020-21."""
    path = raw / "ospi" / "ospi_report_card_enrollment_district_all_grades.csv"
    o = pd.read_csv(path, dtype=str)
    o = o[(o["organizationlevel"] == "District") & (o["gradelevel"] == "All Grades")]
    year = pd.to_numeric(o["schoolyear"].str[:4], errors="coerce")
    o = o.assign(period=year)[year.isin(NCES_YEARS)]
    o = o.assign(all_students=pd.to_numeric(o["all_students"], errors="coerce"))
    o = o.dropna(subset=["all_students"])
    key = o["districtcode"].str.strip()
    o = o.assign(entity=key)[~o.duplicated(subset=["districtcode", "period"], keep=False)]
    return o[["entity", "period", "all_students"]].reset_index(drop=True)


CCD_FILES = {
    2017: "ccd_lea_052_1718_l_1a_083118.zip",
    2018: "ccd_lea_052_1819_l_1a_091019.zip",
    2019: "ccd_lea_052_1920_l_1a_082120.zip",
    2020: "ccd_lea_052_2021_l_1a_080621.zip",
}


def nces_crosswalk(raw: Path) -> pd.DataFrame:
    """LEAID -> OSPI district code through ST_LEAID ("WA-<code>"), from the CCD code lists."""
    pairs = []
    for file in CCD_FILES.values():
        with zipfile.ZipFile(raw / "ccd" / file) as archive:
            name = next(n for n in archive.namelist() if n.lower().endswith(".csv"))
            for chunk in pd.read_csv(
                archive.open(name),
                dtype=str,
                usecols=["ST", "LEAID", "ST_LEAID"],
                chunksize=1_000_000,
            ):
                wa = chunk[chunk["ST"] == "WA"].drop_duplicates()
                pairs.append(wa[["LEAID", "ST_LEAID"]])
    links = pd.concat(pairs).drop_duplicates()
    links = links[links["ST_LEAID"].str.match(r"^WA-\d+$", na=False)]
    links = links.assign(district=links["ST_LEAID"].str[3:])
    # A LEAID linked to two district codes over the years is ambiguous: unresolved.
    links = links[~links["LEAID"].duplicated(keep=False)]
    return links.rename(columns={"LEAID": "leaid"})[["leaid", "district"]].reset_index(drop=True)


# PSD commodity (and the attribute compared) -> FAO item code.
PSD_COMMODITIES: dict[tuple[str, str], int] = {
    ("Wheat", "Production"): 15,
    ("Corn", "Production"): 56,
    ("Barley", "Production"): 44,
    ("Sorghum", "Production"): 83,
    ("Oats", "Production"): 75,
    ("Rye", "Production"): 71,
    ("Rice, Milled", "Rough Production"): 27,
    ("Oilseed, Soybean", "Production"): 236,
}

# FAO area names (as in the FAO area code list) whose territory lies mostly south
# of the equator: PSD market year Y is their harvest year Y + 1.
SOUTHERN = frozenset(
    {
        "Angola",
        "Argentina",
        "Australia",
        "Bolivia (Plurinational State of)",
        "Botswana",
        "Brazil",
        "Burundi",
        "Chile",
        "Comoros",
        "Congo",
        "Democratic Republic of the Congo",
        "Ecuador",
        "Eswatini",
        "Fiji",
        "Gabon",
        "Indonesia",
        "Lesotho",
        "Madagascar",
        "Malawi",
        "Mauritius",
        "Mozambique",
        "Namibia",
        "New Caledonia",
        "New Zealand",
        "Papua New Guinea",
        "Paraguay",
        "Peru",
        "Réunion",
        "Rwanda",
        "Samoa",
        "Solomon Islands",
        "South Africa",
        "United Republic of Tanzania",
        "Timor-Leste",
        "Tonga",
        "Uruguay",
        "Vanuatu",
        "Zambia",
        "Zimbabwe",
    }
)

# Excluded as ambiguous units (freeze draft 3.2): EU members (PSD reports the EU as
# one unit after 1999/00; the UK was a member for most of the 2012-2023 window),
# China/Taiwan, Belgium/Luxembourg, and FAO aggregates.
EXCLUDED_AREAS = frozenset(
    {
        "Austria",
        "Belgium",
        "Bulgaria",
        "Croatia",
        "Cyprus",
        "Czechia",
        "Denmark",
        "Estonia",
        "Finland",
        "France",
        "Germany",
        "Greece",
        "Hungary",
        "Ireland",
        "Italy",
        "Latvia",
        "Lithuania",
        "Luxembourg",
        "Malta",
        "Netherlands (Kingdom of the)",
        "Poland",
        "Portugal",
        "Romania",
        "Slovakia",
        "Slovenia",
        "Spain",
        "Sweden",
        "United Kingdom of Great Britain and Northern Ireland",
        "Réunion",
        "French Guiana",
        "Guadeloupe",
        "Martinique",
        "Mayotte",
        "China",
        "China; mainland",
        "China; Taiwan Province of",
        "Belgium-Luxembourg",
    }
)

# FAO area name -> PSD country name, where the two lists spell a country differently.
FAO_TO_PSD_NAME: dict[str, str] = {
    "Bahamas": "Bahamas, The",
    "Bolivia (Plurinational State of)": "Bolivia",
    "Brunei Darussalam": "Brunei",
    "China; Hong Kong SAR": "Hong Kong",
    "China; Macao SAR": "Macau",
    "Congo": "Congo (Brazzaville)",
    "Democratic Republic of the Congo": "Congo (Kinshasa)",
    "Côte d'Ivoire": "Cote d'Ivoire",
    "Democratic People's Republic of Korea": "Korea, North",
    "Republic of Korea": "Korea, South",
    "Gambia": "Gambia, The",
    "Iran (Islamic Republic of)": "Iran",
    "Lao People's Democratic Republic": "Laos",
    "Myanmar": "Burma",
    "Republic of Moldova": "Moldova",
    "Russian Federation": "Russia",
    "Saint Kitts and Nevis": "St. Kitts and Nevis",
    "Saint Lucia": "St. Lucia",
    "Syrian Arab Republic": "Syria",
    "United Republic of Tanzania": "Tanzania",
    "Türkiye": "Turkey",
    "United States of America": "United States",
    "Venezuela (Bolivarian Republic of)": "Venezuela",
    "Vanuatu": "Vanuatu/New Hebrides",
}


def _norm(name: str) -> str:
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z]", "", ascii_name.lower())


def fao_psd_crosswalk(fao_areas: pd.DataFrame, psd_countries: pd.DataFrame) -> pd.DataFrame:
    """FAO area code -> PSD country code, by name (exact after normalising, else the
    fixed table), countries only (FAO codes below 5000), exclusions applied."""
    psd = {_norm(n): c for c, n in zip(psd_countries["code"], psd_countries["name"], strict=True)}
    rows = []
    for code, name in zip(fao_areas["Area Code"], fao_areas["Area"], strict=True):
        if int(code) >= 5000 or name in EXCLUDED_AREAS:
            continue
        target = psd.get(_norm(FAO_TO_PSD_NAME.get(name, name)))
        if target:
            rows.append(
                {
                    "area_code": str(code),
                    "area": name,
                    "psd_code": target,
                    "southern": name in SOUTHERN,
                }
            )
    return pd.DataFrame(rows)


def _psd_frame(raw: Path) -> pd.DataFrame:
    with zipfile.ZipFile(raw / "usda_psd" / "psd_alldata_csv.zip") as archive:
        return pd.read_csv(archive.open("psd_alldata.csv"), dtype=str)


def _fao_areas(raw: Path) -> pd.DataFrame:
    name = "faostat/Production_Crops_Livestock_E_All_Data_(Normalized).zip"
    with zipfile.ZipFile(raw / name) as archive:
        return pd.read_csv(
            archive.open("Production_Crops_Livestock_E_AreaCodes.csv"),
            dtype=str,
            keep_default_na=False,
            encoding="utf-8",
        )


def psd_extract(psd: pd.DataFrame, cw: pd.DataFrame) -> pd.DataFrame:
    """PSD production in tonnes by "<PSD country>|<FAO item>" and harvest year."""
    keep = [
        (psd["Commodity_Description"] == c) & (psd["Attribute_Description"] == a)
        for (c, a) in PSD_COMMODITIES
    ]
    p = psd[np.logical_or.reduce(keep)].copy()
    p["item"] = [
        PSD_COMMODITIES[(c, a)]
        for c, a in zip(p["Commodity_Description"], p["Attribute_Description"], strict=True)
    ]
    p = p[p["Unit_Description"].str.contains("1000 MT", na=False)]
    for col in ("Market_Year", "Calendar_Year", "Month"):
        p[col] = pd.to_numeric(p[col], errors="coerce")
    p = p.sort_values(["Calendar_Year", "Month"]).drop_duplicates(
        subset=["Country_Code", "item", "Market_Year"], keep="last"
    )
    southern = set(cw.loc[cw["southern"], "psd_code"])
    shift = p["Country_Code"].isin(southern).astype(int)
    return pd.DataFrame(
        {
            "entity": p["Country_Code"] + "|" + p["item"].astype(str),
            "period": (p["Market_Year"] + shift).astype(int),
            "production_t": pd.to_numeric(p["Value"], errors="coerce") * 1000.0,
        }
    ).dropna()


def build_extracts(raw: Path, out: Path) -> dict[str, int]:
    """Write every extract the locked run reads into ``out``; return row counts."""
    out.mkdir(parents=True, exist_ok=True)
    psd = _psd_frame(raw)
    countries = psd[["Country_Code", "Country_Name"]].drop_duplicates()
    countries = countries.rename(columns={"Country_Code": "code", "Country_Name": "name"})
    fao_cw = fao_psd_crosswalk(_fao_areas(raw), countries.dropna())
    tables = {
        FFIEC_FILE: ffiec_extract(raw),
        OSPI_FILE: ospi_extract(raw),
        NCES_CROSSWALK_FILE: nces_crosswalk(raw),
        FAO_CROSSWALK_FILE: fao_cw,
        PSD_FILE: psd_extract(psd, fao_cw),
    }
    for name, table in tables.items():
        table.to_csv(out / name, index=False)
    return {name: len(table) for name, table in tables.items()}
