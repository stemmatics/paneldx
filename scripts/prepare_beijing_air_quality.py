"""Prepare the UCI Beijing Multi-Site Air Quality archive as a station-day panel.

    python -m scripts.prepare_beijing_air_quality --raw <archive.zip> --out <csv>

Twelve monitoring stations, hourly readings from 1 March 2013 to 28 February
2017. The panel is station x calendar day: the mean of every numeric reading
over the hours observed that day, and the count of hours that contributed, so a
day with three readings is not mistaken for a day with twenty-four.

Deterministic by construction: rows sorted by station then date, columns in a
fixed order, floats written with a fixed precision. The same archive always
produces the same bytes, and the manifest records that file's SHA-256.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import sys
import zipfile
from pathlib import Path

import pandas as pd

INNER = "PRSA2017_Data_20130301-20170228.zip"
READINGS = ["PM2.5", "PM10", "SO2", "NO2", "CO", "O3", "TEMP", "PRES", "DEWP", "RAIN", "WSPM"]
COLUMNS = ["station", "date", "hours_observed", *READINGS]


def load_hourly(raw: Path) -> pd.DataFrame:
    """Every station's hourly file, from the archive nested inside the archive."""
    frames = []
    with zipfile.ZipFile(raw) as outer, outer.open(INNER) as inner_bytes:
        inner_archive = io.BytesIO(inner_bytes.read())
    with zipfile.ZipFile(inner_archive) as inner:
        for name in sorted(inner.namelist()):
            if not name.endswith(".csv"):
                continue
            with inner.open(name) as handle:
                frames.append(pd.read_csv(handle))
    return pd.concat(frames, ignore_index=True)


def daily(hourly: pd.DataFrame) -> pd.DataFrame:
    hourly = hourly.copy()
    hourly["date"] = pd.to_datetime(hourly[["year", "month", "day"]]).dt.strftime("%Y-%m-%d")
    grouped = hourly.groupby(["station", "date"], sort=True)
    out = grouped[READINGS].mean()
    out.insert(0, "hours_observed", grouped.size())
    out = out.reset_index()[COLUMNS]
    return out.sort_values(["station", "date"]).reset_index(drop=True)


def write(frame: pd.DataFrame, out: Path) -> str:
    out.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(out, index=False, float_format="%.4f", lineterminator="\n")
    return hashlib.sha256(out.read_bytes()).hexdigest()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--raw", type=Path, required=True, help="the downloaded UCI archive")
    parser.add_argument("--out", type=Path, required=True, help="where to write the panel CSV")
    args = parser.parse_args(argv)

    frame = daily(load_hourly(args.raw))
    digest = write(frame, args.out)
    print(
        f"wrote {args.out} ({len(frame):,} rows, {frame['station'].nunique()} stations, "
        f"{frame['date'].nunique()} days) sha256 {digest}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
