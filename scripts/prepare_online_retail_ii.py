"""Prepare the UCI Online Retail II transactions as a customer-month panel.

    python -m scripts.prepare_online_retail_ii --raw <online+retail+ii.zip> --out <csv>

Two years of invoices from a UK online retailer, one row per invoice line, in
one workbook with a sheet per year. The panel is customer x calendar month:
invoices, line items, units, revenue, distinct products, and the country on the
customer's invoices that month. Cancellations (invoice numbers beginning with
C) and lines with no customer identifier are dropped first; a cancellation is a
reversal, not a purchase, and a line with no customer belongs to no entity.

Only customer-months with at least one purchase appear. Months a customer did
not buy in are not rows of zeros; that absence is what the panel is for.
"""

from __future__ import annotations

import argparse
import hashlib
import sys
import zipfile
from pathlib import Path
from typing import Any, cast

import pandas as pd

MEMBER = "online_retail_II.xlsx"
SHEETS = ("Year 2009-2010", "Year 2010-2011")
COLUMNS = [
    "customer_id",
    "month",
    "invoices",
    "line_items",
    "units",
    "revenue",
    "distinct_products",
    "country",
]


def load(raw: Path) -> pd.DataFrame:
    with zipfile.ZipFile(raw) as archive, archive.open(MEMBER) as handle:
        sheets = pd.read_excel(handle, sheet_name=list(SHEETS), engine="openpyxl")
    return pd.concat(sheets.values(), ignore_index=True)


def panel(lines: pd.DataFrame) -> pd.DataFrame:
    lines = lines.rename(columns={"Customer ID": "customer_id"})
    lines = lines.dropna(subset=["customer_id"])
    lines = lines[~lines["Invoice"].astype(str).str.startswith("C")]
    lines = lines[(lines["Quantity"] > 0) & (lines["Price"] > 0)].copy()
    lines["customer_id"] = lines["customer_id"].astype(int)
    lines["month"] = pd.to_datetime(lines["InvoiceDate"]).dt.strftime("%Y-%m")
    lines["revenue"] = lines["Quantity"] * lines["Price"]

    grouped = lines.groupby(["customer_id", "month"], sort=True)
    out = pd.DataFrame(
        {
            "invoices": grouped["Invoice"].nunique(),
            "line_items": grouped.size(),
            "units": grouped["Quantity"].sum(),
            "revenue": grouped["revenue"].sum(),
            "distinct_products": grouped["StockCode"].nunique(),
            # The most frequent country on that month's lines; a customer's
            # country almost never changes, and this is what makes it a
            # column the key check can read as invariant.
            "country": grouped["Country"].agg(lambda s: cast(Any, s.value_counts().idxmax())),
        }
    ).reset_index()
    return out[COLUMNS].sort_values(["customer_id", "month"]).reset_index(drop=True)


def write(frame: pd.DataFrame, out: Path) -> str:
    out.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(out, index=False, float_format="%.2f", lineterminator="\n")
    return hashlib.sha256(out.read_bytes()).hexdigest()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--raw", type=Path, required=True, help="the downloaded UCI archive")
    parser.add_argument("--out", type=Path, required=True, help="where to write the panel CSV")
    args = parser.parse_args(argv)

    frame = panel(load(args.raw))
    digest = write(frame, args.out)
    print(
        f"wrote {args.out} ({len(frame):,} rows, {frame['customer_id'].nunique():,} customers, "
        f"{frame['month'].nunique()} months) sha256 {digest}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
