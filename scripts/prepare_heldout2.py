"""Prepare the three `held_out_2` panels of the locked final test (protocol 3.33.0).

    python -m scripts.prepare_heldout2 \
        --raw tests/validation/data/heldout_candidates --out <dir>

Writes `wdi_population.csv`, `imf_weo.csv` and `bea_state_income.csv` plus
`prepared.json` (SHA-256, bytes and shape of every input and output). Nothing
here reads a second source and nothing here runs paneldx: the panels are long
(key, period, values) frames built from the issuers' files by fixed rules.

- **wdi_population** - World Bank WDI API, SP.POP.TOTL and NY.GDP.MKTP.CD,
  1990-2022, economies only: the 217 codes whose region is not "Aggregates" in
  the World Bank country classification (API `country` endpoint). Every
  economy-year the API returns is kept, value or not, so the panel is balanced.
- **imf_weo** - IMF DataMapper API (World Economic Outlook, October 2026), LP
  (population, millions) and NGDPD (GDP, billions of US dollars), the economies
  in the DataMapper `countries` list, 1980-2024 (2025 on are partly projections),
  one row per economy-year with at least one of the two values.
- **bea_state_income** - BEA SAINC1 (September 30, 2026 release), the 50 states
  and DC, 1950-2025 (Alaska and Hawaii are not published before 1950), lines 1-3:
  personal income (millions of dollars), population (persons), per-capita income.

Keys are the issuers' own identifiers: ISO3 / IMF codes and BEA state names
(footnote markers such as " *" removed). No identifier column besides the key
is kept, because an invariant code column beside a corrupted key would tell
the checker the truth.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import zipfile
from pathlib import Path

import pandas as pd

RAW_INPUTS: dict[str, dict[str, str]] = {
    "wdi_SP.POP.TOTL.json": {
        "url": "https://api.worldbank.org/v2/country/all/indicator/SP.POP.TOTL"
        "?format=json&date=1990:2022&per_page=20000",
        "vintage": "WDI lastupdated 2026-11-11 (living source; downloaded 2026-11-29)",
    },
    "wdi_NY.GDP.MKTP.CD.json": {
        "url": "https://api.worldbank.org/v2/country/all/indicator/NY.GDP.MKTP.CD"
        "?format=json&date=1990:2022&per_page=20000",
        "vintage": "WDI lastupdated 2026-11-11 (living source; downloaded 2026-11-29)",
    },
    "wb_country_classification.json": {
        "url": "https://api.worldbank.org/v2/country?format=json&per_page=400",
        "vintage": "World Bank country classification as served 2026-11-29",
    },
    "imf_LP.json": {
        "url": "https://www.imf.org/external/datamapper/api/v1/LP",
        "vintage": "World Economic Outlook (October 2026), last-modified 2026-10-08",
    },
    "imf_NGDPD.json": {
        "url": "https://www.imf.org/external/datamapper/api/v1/NGDPD",
        "vintage": "World Economic Outlook (October 2026), last-modified 2026-10-08",
    },
    "imf_countries.json": {
        "url": "https://www.imf.org/external/datamapper/api/v1/countries",
        "vintage": "IMF DataMapper country list as served 2026-11-29",
    },
    "SAINC.zip": {
        "url": "https://apps.bea.gov/regional/zip/SAINC.zip",
        "vintage": "BEA SAINC, last updated September 30, 2026 (revised 2009-2025)",
    },
}

WDI_YEARS = range(1990, 2023)
IMF_YEARS = range(1980, 2025)
BEA_YEARS = range(1950, 2026)
BEA_MEMBER = "SAINC1__ALL_AREAS_1929_2025.csv"
BEA_LINES = {"1": "personal_income", "2": "population", "3": "per_capita_income"}


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def wb_economies(classification: list) -> list[str]:
    """Codes the World Bank classifies as economies, i.e. whose region is not Aggregates."""
    return sorted(r["id"] for r in classification[1] if r["region"]["value"] != "Aggregates")


def _wdi_series(payload: list, column: str) -> pd.DataFrame:
    rows = [
        (r["countryiso3code"], int(r["date"]), r["value"])
        for r in payload[1]
        if r["countryiso3code"] and r["date"].isdigit()
    ]
    return pd.DataFrame(rows, columns=["country", "year", column])


def prepare_wdi(raw: Path) -> pd.DataFrame:
    economies = set(wb_economies(_read_json(raw / "wb_country_classification.json")))
    pop = _wdi_series(_read_json(raw / "wdi_SP.POP.TOTL.json"), "population")
    gdp = _wdi_series(_read_json(raw / "wdi_NY.GDP.MKTP.CD.json"), "gdp_usd")
    df = pop.merge(gdp, on=["country", "year"], how="outer")
    df = df[df["country"].isin(economies) & df["year"].isin(WDI_YEARS)]
    return _finish(df, "country", ["population", "gdp_usd"])


def prepare_imf(raw: Path) -> pd.DataFrame:
    countries = set(_read_json(raw / "imf_countries.json")["countries"])
    frames = []
    for name, column in (("LP", "population"), ("NGDPD", "gdp_usd_bn")):
        values = _read_json(raw / f"imf_{name}.json")["values"][name]
        rows = [
            (code, int(year), value)
            for code, series in values.items()
            for year, value in series.items()
        ]
        frames.append(pd.DataFrame(rows, columns=["country", "year", column]))
    df = frames[0].merge(frames[1], on=["country", "year"], how="outer")
    df = df[df["country"].isin(countries) & df["year"].isin(IMF_YEARS)]
    df = df.dropna(subset=["population", "gdp_usd_bn"], how="all")
    # Economies with no population at all are not in the population panel.
    has_pop = df.groupby("country")["population"].transform(lambda s: s.notna().any())
    return _finish(df[has_pop], "country", ["population", "gdp_usd_bn"])


def _bea_wide(raw: Path) -> pd.DataFrame:
    with zipfile.ZipFile(raw / "SAINC.zip") as archive:
        text = archive.read(BEA_MEMBER).decode("latin-1")
    wide = pd.read_csv(io.StringIO(text), dtype=str, skipinitialspace=True)
    wide = wide[wide["GeoFIPS"].notna() & wide["LineCode"].notna()]
    wide["GeoFIPS"] = wide["GeoFIPS"].str.strip().str.strip('"').str.strip()
    wide["GeoName"] = wide["GeoName"].str.replace("*", "", regex=False).str.strip()
    return wide


def prepare_bea(raw: Path) -> pd.DataFrame:
    """The 50 states and DC: FIPS 01000-56000 ending in 000, US (00000) and regions (9x) out."""
    wide = _bea_wide(raw)
    states = wide["GeoFIPS"].str.fullmatch(r"(0[1-9]|[1-5][0-9])000")
    wide = wide[states & wide["LineCode"].str.strip().isin(BEA_LINES)]
    years = [str(y) for y in BEA_YEARS]
    long = wide.melt(
        id_vars=["GeoName", "LineCode"], value_vars=years, var_name="year", value_name="v"
    )
    long["v"] = pd.to_numeric(long["v"].str.strip(), errors="coerce")  # "(NA)" -> NaN
    long["line"] = long["LineCode"].str.strip().map(BEA_LINES)
    df = long.pivot_table(
        index=["GeoName", "year"], columns="line", values="v", aggfunc="first", dropna=False
    ).reset_index()
    df = df.rename(columns={"GeoName": "state"}).astype({"year": int})
    # Persons and dollars per person are published as whole numbers.
    df = df.astype({"population": "Int64", "per_capita_income": "Int64"})
    return _finish(df, "state", list(BEA_LINES.values()))


def _finish(df: pd.DataFrame, key: str, values: list[str]) -> pd.DataFrame:
    out = df[[key, "year", *values]].astype({"year": int})
    out = out.sort_values([key, "year"], kind="stable").reset_index(drop=True)
    if out.duplicated([key, "year"]).any():
        raise ValueError(f"duplicate {key}-year rows")
    return out


def csv_bytes(df: pd.DataFrame) -> bytes:
    """Deterministic CSV: fixed column order, '\\n' line ends, shortest float repr."""
    return df.to_csv(index=False, lineterminator="\n").encode()


PANELS = {
    "wdi_population": ("wdi_population.csv", prepare_wdi, "country"),
    "imf_weo": ("imf_weo.csv", prepare_imf, "country"),
    "bea_state_income": ("bea_state_income.csv", prepare_bea, "state"),
}


def shape_of(df: pd.DataFrame, key: str) -> dict:
    per = df.groupby(key).size()
    return {
        "rows": len(df),
        "columns_after_drop": df.shape[1],
        "entities": int(df[key].nunique()),
        "periods": int(df["year"].nunique()),
        "period_range": f"{df['year'].min()}-{df['year'].max()}",
        "balanced": bool(per.nunique() == 1 and per.iloc[0] == df["year"].nunique()),
    }


def prepare_all(raw: Path, out: Path) -> dict:
    """Write the three panels and return what was written, with every SHA-256."""
    out.mkdir(parents=True, exist_ok=True)
    record: dict = {"inputs": {}, "panels": {}}
    for name, meta in RAW_INPUTS.items():
        data = (raw / name).read_bytes()
        record["inputs"][name] = {**meta, "sha256": sha256_bytes(data), "bytes": len(data)}
    for panel, (file, build, key) in PANELS.items():
        df = build(raw)
        data = csv_bytes(df)
        (out / file).write_bytes(data)
        record["panels"][panel] = {
            "file": file,
            "sha256": sha256_bytes(data),
            "bytes": len(data),
            "key": key,
            "time_column": "year",
            "columns": list(df.columns),
            "shape": shape_of(df, key),
            "ids": sorted(df[key].unique().tolist()),
        }
    (out / "prepared.json").write_text(json.dumps(record, indent=1) + "\n")
    return record


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--raw", type=Path, required=True, help="directory of RAW_INPUTS")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    record = prepare_all(args.raw, args.out)
    for panel, info in record["panels"].items():
        print(f"{panel}: {info['shape']} sha256 {info['sha256']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
