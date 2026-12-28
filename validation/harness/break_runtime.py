"""Runtime of the break scan on a synthetic 1,000,000-row panel (plan.json, metrics.runtime).

    python -m validation.harness.break_runtime

50,000 IDs x 20 periods x 6 numeric columns, drifting slowly, with no break
planted. Prints the seconds for `detect_breaks` and for `validate_key` with and
without the scan, as JSON.
"""

from __future__ import annotations

import dataclasses
import json
import time

import numpy as np
import pandas as pd

from paneldx import validate_key
from paneldx.breaks import detect_breaks
from paneldx.policy import DEFAULT_KEY_POLICY


def panel(ids: int = 50_000, periods: int = 20, seed: int = 0) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    level = rng.normal(5, 1, (ids, 6))
    frames = []
    for t in range(periods):
        level = level + rng.normal(0, 0.05, level.shape)
        values = np.exp(level + rng.normal(0, 0.05, level.shape))
        frame = pd.DataFrame(values, columns=[f"x{i}" for i in range(6)])
        frame.insert(0, "period", t)
        frame.insert(0, "id", np.arange(ids))
        frames.append(frame)
    return pd.concat(frames, ignore_index=True)


def timed(call) -> tuple[float, object]:
    started = time.perf_counter()
    result = call()
    return round(time.perf_counter() - started, 2), result


def main() -> int:
    df = panel()
    scan_s, scan = timed(lambda: detect_breaks(df, "id", "period"))
    off_s, _ = timed(lambda: validate_key(df, "id", "period"))
    on = dataclasses.replace(DEFAULT_KEY_POLICY, break_scan=True)
    on_s, _ = timed(lambda: validate_key(df, "id", "period", policy=on))
    print(
        json.dumps(
            {
                "rows": len(df),
                "detect_breaks_s": scan_s,
                "ids_scanned": scan.ids_scanned,  # type: ignore[attr-defined]
                "flagged": len(scan.flagged),  # type: ignore[attr-defined]
                "validate_key_without_scan_s": off_s,
                "validate_key_with_scan_s": on_s,
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
