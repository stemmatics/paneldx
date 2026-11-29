"""Prepare the MIMIC-IV Clinical Database Demo's outpatient measurements as a panel.

    python -m scripts.prepare_mimic_iv_demo_omr --raw <demo.zip> --out <csv>

`hosp/omr.csv.gz` holds one row per subject, date and measurement: weight,
height, BMI and blood pressure, recorded at outpatient visits. The panel is
subject x visit date, one column per measurement, blood pressure split into
its systolic and diastolic parts. Where a subject has more than one reading of
a measurement on one date, the last by `seq_num` is kept, as the source's own
ordering intends.

This is an `external` panel: registered and checksummed, and evaluated once,
in the held-out run of protocol 3.30.4. Released under the Open Data Commons
Open Database License v1.0; the prepared file is a derived database and
carries the same licence.
"""

from __future__ import annotations

import argparse
import hashlib
import sys
import zipfile
from pathlib import Path

import pandas as pd

MEMBER = "mimic-iv-clinical-database-demo-2.2/hosp/omr.csv.gz"
NAMES = {
    "Weight (Lbs)": "weight_lbs",
    "Height (Inches)": "height_inches",
    "BMI (kg/m2)": "bmi",
}
COLUMNS = ["subject_id", "chartdate", "weight_lbs", "height_inches", "bmi", "systolic", "diastolic"]


def load(raw: Path) -> pd.DataFrame:
    with zipfile.ZipFile(raw) as archive, archive.open(MEMBER) as handle:
        return pd.read_csv(handle, compression="gzip")


def panel(omr: pd.DataFrame) -> pd.DataFrame:
    omr = omr.sort_values(["subject_id", "chartdate", "result_name", "seq_num"])
    last = omr.drop_duplicates(["subject_id", "chartdate", "result_name"], keep="last")

    numeric = last[last["result_name"].isin(NAMES)].copy()
    numeric["column"] = numeric["result_name"].map(NAMES)
    numeric["value"] = pd.to_numeric(numeric["result_value"], errors="coerce")
    wide = numeric.pivot(index=["subject_id", "chartdate"], columns="column", values="value")

    # Sitting, lying and standing readings are separate names in the source;
    # only the unqualified reading is taken, so a visit contributes one pair.
    pressure = last[last["result_name"] == "Blood Pressure"].copy()
    parts = pressure["result_value"].astype(str).str.split("/", n=1, expand=True)
    pressure["systolic"] = pd.to_numeric(parts[0], errors="coerce")
    pressure["diastolic"] = pd.to_numeric(parts[1], errors="coerce")
    pressure = pressure.set_index(["subject_id", "chartdate"])[["systolic", "diastolic"]]

    out = wide.join(pressure, how="outer").reset_index()
    for column in COLUMNS:
        if column not in out.columns:
            out[column] = float("nan")
    return out[COLUMNS].sort_values(["subject_id", "chartdate"]).reset_index(drop=True)


def write(frame: pd.DataFrame, out: Path) -> str:
    out.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(out, index=False, float_format="%.2f", lineterminator="\n")
    return hashlib.sha256(out.read_bytes()).hexdigest()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--raw", type=Path, required=True, help="the PhysioNet demo zip")
    parser.add_argument("--out", type=Path, required=True, help="where to write the panel CSV")
    args = parser.parse_args(argv)

    frame = panel(load(args.raw))
    digest = write(frame, args.out)
    print(
        f"wrote {args.out} ({len(frame):,} rows, {frame['subject_id'].nunique()} subjects, "
        f"{frame['chartdate'].nunique()} distinct dates) sha256 {digest}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
