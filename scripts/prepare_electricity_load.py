"""Prepare the UCI ElectricityLoadDiagrams 2011-2014 readings as a client panel.

    python -m scripts.prepare_electricity_load --raw <archive.zip> --out <csv>
    python -m scripts.prepare_electricity_load --raw <archive.zip> --grain day \
        --out panel.parquet

`--grain` chooses how finely the readings are rolled up, and it is the whole
point of this script having three of them. The month panel is 14,696 rows; the
same source at day is 435,306 and at hour is 10,377,071. They are the only
files in this project large enough to make the sampler cut a panel at all, so
they are how the scale claim is tested rather than asserted. The default stays
`month`, and its bytes are the ones pinned in the manifest.

Parquet is written when `--out` ends in .parquet, because a ten-million-row
CSV is slow to read back and no more reproducible for it.

370 Portuguese electricity clients, consumption every fifteen minutes from
2011 to 2014, in one 700 MB semicolon-separated file with comma decimals,
reduced in chunks so the file is never held in memory at once.

Every column is a property of how that meter behaved in that period, derived
from its own readings:

    kwh            what it consumed
    peak_kw        its highest quarter-hour
    min_kw         its lowest quarter-hour
    variability    spread of its readings about its own mean, relative to that
                   mean, so a large client and a small one are comparable
    night_share    the fraction of consumption drawn between midnight and 06:00
    weekend_ratio  its mean weekend rate over its mean weekday rate

The last two are only emitted where the period is long enough to contain the
contrast: night_share needs a period longer than an hour, weekend_ratio one
longer than a day.

No count of readings is emitted. That is metadata about how completely a period
was observed, not a measurement of the client, and persistence treats every
column as a measurement. It was also actively harmful: at day grain the count is
96 on every row but the 158 of 2011-01-01, where the source starts at 00:15 and
holds 95. Divided by its own standard deviation of 0.0372 that lone anomaly is
amplified 723-fold; it supplied 92% of the persistence score and split the panel
into meters present on the first day and meters not, returning `fail` on a key
this manifest documents as correct.

The source records zero for a client before its meter was installed. Periods in
which a client's every reading is zero are dropped: they are absence, not
consumption, and a run of exact zeros would read as an entity that does not
change. Values are kW per quarter-hour; kWh is the sum divided by four.
"""

from __future__ import annotations

import argparse
import hashlib
import sys
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

MEMBER = "LD2011_2014.txt"
CHUNK_ROWS = 20_000
# How each grain names a period. Fixed-width and sortable, so a string sort and
# a time sort are the same thing and the panel's period axis is unambiguous.
STAMP = {
    "month": "%Y-%m",
    "day": "%Y-%m-%d",
    "hour": "%Y-%m-%d %H",
    # The source's own resolution. One row per meter per reading, no rollup at
    # all, which is the 40-million-row scale gate of protocol 3.27.0. At this
    # grain a period holds one reading, so variability and min_kw within it
    # are degenerate and only kwh and peak_kw carry information.
    "quarter_hour": "%Y-%m-%d %H:%M",
}


# Which derived measurements a period is long enough to carry.
NIGHT_HOURS = 6  # midnight to 06:00
HAS_NIGHT = {"day", "month"}
HAS_WEEKEND = {"month"}


def columns(grain: str) -> list[str]:
    out = ["client", grain, "kwh", "peak_kw", "min_kw", "variability"]
    if grain in HAS_NIGHT:
        out.append("night_share")
    if grain in HAS_WEEKEND:
        out.append("weekend_ratio")
    return out


def period_totals(raw: Path, grain: str = "month") -> pd.DataFrame:
    """Reduce every reading to per-client, per-period statistics, chunk by chunk.

    The 700 MB member is never held whole. Each chunk is grouped and reduced to
    quantities that combine across chunks by addition or by max/min, so the
    statistics for a period split across two chunks are the same as if it had
    been read in one.

    `sumsq` carries the sum of squared readings, which with `sum` and `count`
    gives the within-period spread without a second pass over the file.
    """
    adds = ["sum", "count", "sumsq", "night_sum", "weekend_sum", "weekend_count"]
    pieces = []
    with zipfile.ZipFile(raw) as archive, archive.open(MEMBER) as handle:
        reader = pd.read_csv(
            handle, sep=";", decimal=",", index_col=0, chunksize=CHUNK_ROWS, low_memory=False
        )
        for chunk in reader:
            chunk.index = pd.to_datetime(chunk.index)
            period = chunk.index.strftime(STAMP[grain])
            values = chunk.astype("float64")
            # Row masks, not a masked copy: selecting the rows and grouping
            # those keeps the reduction to one pass and avoids materialising a
            # second frame the size of the chunk.
            is_night = np.asarray(chunk.index.hour < NIGHT_HOURS)
            is_weekend = np.asarray(chunk.index.dayofweek >= 5)
            night = values[is_night].groupby(period[is_night])
            weekend = values[is_weekend].groupby(period[is_weekend])
            grouped = values.groupby(period)
            pieces.append(
                pd.concat(
                    {
                        "sum": grouped.sum(),
                        "count": grouped.count(),
                        "sumsq": (values**2).groupby(period).sum(),
                        "night_sum": night.sum(),
                        "weekend_sum": weekend.sum(),
                        "weekend_count": weekend.count(),
                        "max": grouped.max(),
                        "min": grouped.min(),
                    },
                    axis=1,
                )
            )
    combined = pd.concat(pieces)
    parts = {name: combined[name].groupby(level=0).sum() for name in adds}
    parts["max"] = combined["max"].groupby(level=0).max()
    parts["min"] = combined["min"].groupby(level=0).min()
    return pd.DataFrame(pd.concat(parts, axis=1))


def panel(totals: pd.DataFrame, grain: str = "month") -> pd.DataFrame:
    """The statistics turned into one row per client and period."""
    long = totals.stack(level=1, future_stack=True).reset_index()
    long.columns = [
        grain,
        "client",
        "sum",
        "count",
        "sumsq",
        "night_sum",
        "weekend_sum",
        "weekend_count",
        "max",
        "min",
    ]
    long = long[(long["sum"] > 0) & np.isfinite(long["sum"]) & (long["count"] > 0)].copy()

    mean = long["sum"] / long["count"]
    long["kwh"] = long["sum"] / 4.0
    long["peak_kw"] = long["max"]
    long["min_kw"] = long["min"]
    # Spread about the meter's own mean, divided by that mean, so a large client
    # and a small one are on the same footing. Clipped at zero because rounding
    # can make the variance of a near-constant series very slightly negative.
    variance = (long["sumsq"] / long["count"] - mean**2).clip(lower=0.0)
    long["variability"] = np.sqrt(variance) / mean
    long["night_share"] = long["night_sum"] / long["sum"]
    weekday_sum = long["sum"] - long["weekend_sum"]
    weekday_count = long["count"] - long["weekend_count"]
    long["weekend_ratio"] = (long["weekend_sum"] / long["weekend_count"]) / (
        weekday_sum / weekday_count
    )

    out = long[columns(grain)].sort_values(["client", grain]).reset_index(drop=True)
    return pd.DataFrame(out)


def write(frame: pd.DataFrame, out: Path) -> str:
    out.parent.mkdir(parents=True, exist_ok=True)
    if out.suffix == ".parquet":
        frame.to_parquet(out, index=False)
    else:
        frame.to_csv(out, index=False, float_format="%.3f", lineterminator="\n")
    return hashlib.sha256(out.read_bytes()).hexdigest()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--raw", type=Path, required=True, help="the downloaded UCI archive")
    parser.add_argument("--out", type=Path, required=True, help="where to write the panel")
    parser.add_argument(
        "--grain",
        choices=sorted(STAMP),
        default="month",
        help="how finely to roll the readings up. Default: month, the pinned panel.",
    )
    args = parser.parse_args(argv)

    frame = panel(period_totals(args.raw, args.grain), args.grain)
    digest = write(frame, args.out)
    print(
        f"wrote {args.out} ({len(frame):,} rows, {frame['client'].nunique()} clients, "
        f"{frame[args.grain].nunique():,} {args.grain}s) sha256 {digest}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
