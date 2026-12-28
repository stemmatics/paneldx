"""Download and prepare the four panels of the natural-experiments study.

    python -m scripts.prepare_natural --raw tests/validation/data/natural_raw \
        --out tests/validation/data/natural_bundle

Writes one long (key, period, values) CSV per panel and `bundle.json`: the
SHA-256 and size of every prepared file, and the URL, SHA-256 and size of every
raw file it was built from. `validation/harness/natural.py` re-verifies every
hash against `bundle.json` and `validation/natural/cases.json` before it runs
anything. Raw files already in the raw directory are reused, not downloaded again.

Nothing here runs paneldx and nothing here prints a value. The panels:

- **cow_nmc** - Correlates of War National Material Capabilities v6.0
  (abridged), 1946-2016, key `ccode` (COW state code), period `year`. The
  codebook's missing-value code -9 becomes empty. `stateabb` is kept (fixed per
  code in the COW state list).
- **qcew_county** - BLS Quarterly Census of Employment and Wages, annual
  averages 1990-2025, county level, total covered (aggregation level 70), key
  `area_fips`, period `year`. Rows whose disclosure code is "N" (not disclosable)
  have their values emptied; the "999" unknown-county codes are dropped.
- **finra_monthly** - FINRA Reg SHO consolidated NMS daily short-sale volume
  files (CNMSshvol), the first published trading day of each month from 2018-08
  to 2026-11, key `symbol`, period `month` (yyyymm). The day each snapshot was
  taken is in the raw file names recorded in bundle.json, not a panel column.
- **asa_airports** - the ASA Data Expo 2009 copy of BTS Airline On-Time
  Performance ("Data Expo 2009: Airline on time data", Harvard Dataverse
  doi:10.7910/DVN/HG7NV7, CC0), 1993-2000,
  aggregated to origin airport x month: key `origin`, period `month` (yyyymm).
"""

from __future__ import annotations

import argparse
import bz2
import hashlib
import io
import json
import time
import urllib.error
import urllib.request
import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pandas as pd

USER_AGENT = "paneldx-validation-client"
FORMAT = "paneldx-natural-bundle"
BUNDLE_FILE = "bundle.json"
RETRIES = 5
RANGE_BUFFER = 4 * 1024 * 1024  # one request per 4 MB of a remote zip

COW_URL = "https://correlatesofwar.org/wp-content/uploads/NMC_Documentation-6.0.zip"
COW_INNER = "NMC-60-abridged.zip"
COW_MEMBER = "NMC-60-abridged.csv"
COW_YEARS = (1946, 2016)
COW_COLUMNS = [
    "ccode",
    "year",
    "stateabb",
    "milex",
    "milper",
    "irst",
    "pec",
    "tpop",
    "upop",
    "cinc",
]
COW_MISSING = ["milex", "milper", "irst", "pec", "tpop", "upop", "cinc"]

QCEW_URL = "https://data.bls.gov/cew/data/files/{y}/csv/{y}_annual_by_industry.zip"
QCEW_MEMBER = "{y}.annual.by_industry/{y}.annual 10 Total, all industries.csv"
QCEW_MEMBER_SUFFIX = " 10 Total, all industries.csv"
QCEW_YEARS = range(1990, 2026)
QCEW_VALUES = {
    "annual_avg_estabs_count": "estabs",
    "annual_avg_estabs": "estabs",
    "annual_avg_emplvl": "employment",
    "total_annual_wages": "total_wages",
    "annual_avg_wkly_wage": "avg_weekly_wage",
    "avg_annual_pay": "avg_annual_pay",
}

FINRA_URL = "https://cdn.finra.org/equity/regsho/daily/CNMSshvol{d}.txt"
FINRA_MONTHS = ((2018, 8), (2026, 11))

ASA_URL = "https://dataverse.harvard.edu/api/access/datafile/{id}"
ASA_FILES = {  # Dataverse file id and the MD5 Dataverse publishes for it
    1993: (1374999, "deb91bafad00b8f40609553349539545"),
    1994: (1374998, "d2ca7209c75ee572f9033d620041327c"),
    1995: (1374997, "949dea36c5cfde671325ba52ff86cb2f"),
    1996: (1374996, "7af30b0699a490b759fa9d39ed507174"),
    1997: (1374995, "41bd1e5e7916ec6d6722ec9002d526ca"),
    1998: (1374994, "442ce082e94021d3def5311ac75b9066"),
    1999: (1374993, "c3878258681bf5b05912ffee23199f9c"),
    2000: (1374929, "26624e97a6b83d7600666dc065bb2dd5"),
}
ASA_COLUMNS = [
    "Year",
    "Month",
    "UniqueCarrier",
    "ArrDelay",
    "DepDelay",
    "Origin",
    "Dest",
    "Distance",
    "CRSElapsedTime",
    "Cancelled",
]

PANELS = ("cow_nmc", "qcew_county", "finra_monthly", "asa_airports")


# --------------------------------------------------------------------------
# Bytes, hashes, downloads
# --------------------------------------------------------------------------


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def csv_bytes(frame: pd.DataFrame) -> bytes:
    """One fixed serialisation, so the same frame always hashes the same."""
    return frame.to_csv(index=False, lineterminator="\n", float_format="%.10g").encode()


def _request(url: str, method: str = "GET", headers: dict | None = None):
    req = urllib.request.Request(url, method=method, headers={"User-Agent": USER_AGENT})
    for name, value in (headers or {}).items():
        req.add_header(name, value)
    return urllib.request.urlopen(req, timeout=120)


def _read(url: str, method: str = "GET", headers: dict | None = None) -> tuple[bytes, dict]:
    """Body and headers, retried on dropped connections (not on HTTP errors)."""
    for attempt in range(RETRIES):
        try:
            with _request(url, method, headers) as response:
                return bytes(response.read()), dict(response.headers)
        except urllib.error.HTTPError:
            raise
        except (urllib.error.URLError, OSError):
            if attempt == RETRIES - 1:
                raise
            time.sleep(2.0 * (attempt + 1))
    raise AssertionError("unreachable")


def download(url: str) -> bytes | None:
    """The body at ``url``, or None when the server says there is no such file."""
    try:
        return _read(url)[0]
    except urllib.error.HTTPError as error:
        if error.code in (403, 404):
            return None
        raise


def record_of(url: str, data: bytes) -> dict:
    return {"url": url, "sha256": sha256_bytes(data), "bytes": len(data)}


class HTTPRangeFile(io.RawIOBase):
    """A remote file read by HTTP range requests, so one zip member can be taken
    from a large archive without downloading the rest."""

    def __init__(self, url: str) -> None:
        self.url, self.pos = url, 0
        _, headers = _read(url, "HEAD")
        self.size = int(headers["Content-Length"])
        self.last_modified = headers.get("Last-Modified", "")

    def seekable(self) -> bool:
        return True

    def readable(self) -> bool:
        return True

    def tell(self) -> int:
        return self.pos

    def seek(self, offset: int, whence: int = 0) -> int:
        self.pos = {0: offset, 1: self.pos + offset, 2: self.size + offset}[whence]
        return self.pos

    def readinto(self, buffer) -> int:  # type: ignore[no-untyped-def]
        if self.pos >= self.size or not len(buffer):
            return 0
        end = min(self.size, self.pos + len(buffer)) - 1
        data, _ = _read(self.url, headers={"Range": f"bytes={self.pos}-{end}"})
        buffer[: len(data)] = data
        self.pos += len(data)
        return len(data)


# --------------------------------------------------------------------------
# cow_nmc
# --------------------------------------------------------------------------


def fetch_cow(raw: Path) -> dict:
    target = raw / "cow" / Path(COW_URL).name
    if not target.exists():
        data = download(COW_URL)
        if data is None:
            raise SystemExit(f"could not download {COW_URL}")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    return {target.name: record_of(COW_URL, target.read_bytes())}


def build_cow(raw: Path) -> pd.DataFrame:
    with zipfile.ZipFile(raw / "cow" / Path(COW_URL).name) as outer:
        inner = zipfile.ZipFile(io.BytesIO(outer.read(COW_INNER)))
        frame = pd.read_csv(io.BytesIO(inner.read(COW_MEMBER)), keep_default_na=False)
    frame = frame[frame["year"].between(*COW_YEARS)][COW_COLUMNS].copy()
    for column in COW_MISSING:
        values = pd.to_numeric(frame[column], errors="coerce")
        frame[column] = values.where(values != -9)
    return frame.sort_values(["ccode", "year"], kind="stable").reset_index(drop=True)


# --------------------------------------------------------------------------
# qcew_county
# --------------------------------------------------------------------------


def _qcew_member(year: int) -> tuple[bytes, dict]:
    url = QCEW_URL.format(y=year)
    remote = HTTPRangeFile(url)
    with zipfile.ZipFile(io.BufferedReader(remote, RANGE_BUFFER)) as archive:
        # "<y>.annual 10 Total, all industries.csv" to 2015, "<y>.annual 10 10 Total, ..." after
        names = [n for n in archive.namelist() if n.endswith(QCEW_MEMBER_SUFFIX)]
        if len(names) != 1:
            raise SystemExit(f"{url}: expected one total-all-industries member, found {names}")
        data = archive.read(names[0])
    info = {
        "zip_url": url,
        "zip_bytes": remote.size,
        "zip_last_modified": remote.last_modified,
        "member": names[0],
    }
    return data, info


def fetch_qcew(raw: Path) -> dict:
    out = {}
    folder = raw / "qcew"
    folder.mkdir(parents=True, exist_ok=True)
    for year in QCEW_YEARS:
        target = folder / f"{year}_10.csv"
        meta = folder / f"{year}_10.json"
        if not target.exists():
            data, info = _qcew_member(year)
            target.write_bytes(data)
            meta.write_text(json.dumps(info) + "\n")
        info = json.loads(meta.read_text())
        info.setdefault("member", QCEW_MEMBER.format(y=year))
        out[target.name] = record_of(info["zip_url"], target.read_bytes())
        out[target.name].update({k: v for k, v in info.items() if k != "zip_url"})
    return out


def _qcew_year(path: Path) -> pd.DataFrame:
    frame = pd.read_csv(path, dtype={"area_fips": str}, keep_default_na=False, low_memory=False)
    frame = frame[
        (frame["agglvl_code"].astype(str) == "70") & ~frame["area_fips"].str.endswith("999")
    ]
    frame = frame.rename(columns=QCEW_VALUES)
    values = sorted(set(QCEW_VALUES.values()))
    hidden = frame["disclosure_code"].astype(str).str.strip() == "N"
    out = frame[["area_fips", "year", "area_title"]].copy()
    for column in values:
        out[column] = pd.to_numeric(frame[column], errors="coerce").where(~hidden)
    return out.reset_index(drop=True)


def build_qcew(raw: Path) -> pd.DataFrame:
    frames = [_qcew_year(raw / "qcew" / f"{year}_10.csv") for year in QCEW_YEARS]
    frame = pd.concat(frames, ignore_index=True)
    frame["year"] = frame["year"].astype(int)
    return frame.sort_values(["area_fips", "year"], kind="stable").reset_index(drop=True)


# --------------------------------------------------------------------------
# finra_monthly
# --------------------------------------------------------------------------


def months(first: tuple[int, int], last: tuple[int, int]) -> list[tuple[int, int]]:
    out, (year, month) = [], first
    while (year, month) <= last:
        out.append((year, month))
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    return out


def fetch_finra(raw: Path) -> dict:
    """The first published file of each month (days 1-10 tried in order)."""
    folder = raw / "finra"
    folder.mkdir(parents=True, exist_ok=True)
    out = {}
    for year, month in months(*FINRA_MONTHS):
        found = sorted(folder.glob(f"CNMSshvol{year}{month:02d}*.txt"))
        if not found:
            for day in range(1, 11):
                stamp = f"{year}{month:02d}{day:02d}"
                data = download(FINRA_URL.format(d=stamp))
                if data is not None:
                    (folder / f"CNMSshvol{stamp}.txt").write_bytes(data)
                    break
            found = sorted(folder.glob(f"CNMSshvol{year}{month:02d}*.txt"))
        if not found:
            raise SystemExit(f"no FINRA file in the first ten days of {year}-{month:02d}")
        stamp = found[0].stem.removeprefix("CNMSshvol")
        out[found[0].name] = record_of(FINRA_URL.format(d=stamp), found[0].read_bytes())
    return out


def _finra_file(path: Path) -> pd.DataFrame:
    frame = pd.read_csv(path, sep="|", dtype=str, keep_default_na=False)
    frame = frame[frame["Date"].str.fullmatch(r"\d{8}")]
    out = pd.DataFrame(
        {
            "symbol": frame["Symbol"],
            "month": frame["Date"].str[:6].astype(int),
            "short_volume": pd.to_numeric(frame["ShortVolume"], errors="coerce"),
            "short_exempt_volume": pd.to_numeric(frame["ShortExemptVolume"], errors="coerce"),
            "total_volume": pd.to_numeric(frame["TotalVolume"], errors="coerce"),
            "market": frame["Market"],
        }
    )
    return out


def build_finra(raw: Path) -> pd.DataFrame:
    folder = raw / "finra"
    files = []
    for year, month in months(*FINRA_MONTHS):
        found = sorted(folder.glob(f"CNMSshvol{year}{month:02d}*.txt"))
        files.append(found[0])
    frame = pd.concat([_finra_file(p) for p in files], ignore_index=True)
    return frame.sort_values(["symbol", "month"], kind="stable").reset_index(drop=True)


# --------------------------------------------------------------------------
# asa_airports
# --------------------------------------------------------------------------


def fetch_asa(raw: Path) -> dict:
    folder = raw / "asa"
    folder.mkdir(parents=True, exist_ok=True)
    out = {}
    for year, (file_id, md5) in ASA_FILES.items():
        target = folder / f"{year}.csv.bz2"
        url = ASA_URL.format(id=file_id)
        if not target.exists():
            data = download(url)
            if data is None:
                raise SystemExit(f"could not download {url}")
            target.write_bytes(data)
        data = target.read_bytes()
        if hashlib.md5(data).hexdigest() != md5:
            raise SystemExit(f"{target} does not match the MD5 Dataverse publishes")
        out[target.name] = {**record_of(url, data), "md5_dataverse": md5}
    return out


def _asa_year(path: Path) -> pd.DataFrame:
    with bz2.open(path, "rb") as handle:
        flights = pd.read_csv(
            handle, usecols=ASA_COLUMNS, dtype={"Origin": str, "Dest": str, "UniqueCarrier": str}
        )
    flights["month"] = flights["Year"] * 100 + flights["Month"]
    flown = flights["Cancelled"] == 0
    grouped = flights.groupby(["Origin", "month"], sort=True)
    out = pd.DataFrame(
        {
            "flights": grouped.size(),
            "cancelled_share": grouped["Cancelled"].mean(),
            "destinations": grouped["Dest"].nunique(),
            "carriers": grouped["UniqueCarrier"].nunique(),
            "distance_mean": grouped["Distance"].mean(),
            "crs_elapsed_mean": grouped["CRSElapsedTime"].mean(),
        }
    )
    delays = flights[flown].groupby(["Origin", "month"], sort=True)[["DepDelay", "ArrDelay"]]
    out[["dep_delay_mean", "arr_delay_mean"]] = delays.mean()
    return out.reset_index().rename(columns={"Origin": "origin"})


def build_asa(raw: Path) -> pd.DataFrame:
    frames = [_asa_year(raw / "asa" / f"{year}.csv.bz2") for year in ASA_FILES]
    frame = pd.concat(frames, ignore_index=True)
    return frame.sort_values(["origin", "month"], kind="stable").reset_index(drop=True)


# --------------------------------------------------------------------------
# The bundle
# --------------------------------------------------------------------------

STEPS: dict[str, tuple[Callable[[Path], dict], Callable[[Path], pd.DataFrame], str, str]] = {
    "cow_nmc": (fetch_cow, build_cow, "ccode", "year"),
    "qcew_county": (fetch_qcew, build_qcew, "area_fips", "year"),
    "finra_monthly": (fetch_finra, build_finra, "symbol", "month"),
    "asa_airports": (fetch_asa, build_asa, "origin", "month"),
}


def shape_of(frame: pd.DataFrame, key: str, time: str) -> dict:
    """Counts only: rows, columns, distinct IDs and periods, the period range."""
    return {
        "rows": len(frame),
        "columns": list(frame.columns),
        "ids": int(frame[key].nunique()),
        "periods": int(frame[time].nunique()),
        "period_range": [int(frame[time].min()), int(frame[time].max())],
    }


def prepare(panel: str, raw: Path, out: Path) -> dict:
    fetch, build, key, time = STEPS[panel]
    inputs = fetch(raw)
    frame = build(raw)
    data = csv_bytes(frame)
    (out / f"{panel}.csv").write_bytes(data)
    return {
        "file": f"{panel}.csv",
        "sha256": sha256_bytes(data),
        "bytes": len(data),
        "key": key,
        "time": time,
        "shape": shape_of(frame, key, time),
        "inputs": inputs,
    }


def file_table(directory: Path) -> dict:
    table = {}
    for path in sorted(directory.iterdir()):
        if path.is_file() and path.name != BUNDLE_FILE:
            data = path.read_bytes()
            table[path.name] = {"sha256": sha256_bytes(data), "bytes": len(data)}
    return table


def build_bundle(raw: Path, out: Path, panels: list[str]) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    path = out / BUNDLE_FILE
    record: dict[str, Any] = (
        json.loads(path.read_text()) if path.exists() else {"format": FORMAT, "panels": {}}
    )
    for panel in panels:
        record["panels"][panel] = prepare(panel, raw, out)
    record["files"] = file_table(out)
    path.write_text(json.dumps(record, indent=1, sort_keys=True) + "\n")
    return record


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--raw", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--panels", nargs="*", default=list(PANELS), choices=PANELS)
    args = parser.parse_args(argv)
    record = build_bundle(args.raw, args.out, args.panels)
    for name, info in record["files"].items():
        print(f"{info['sha256']}  {info['bytes']:>10}  {name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
