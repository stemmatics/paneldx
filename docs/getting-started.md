# Getting started

## Install

```bash
pip install paneldx
```

Python 3.11 or newer. Runtime dependencies are `numpy` and `pandas`. Excel,
Parquet and Feather input need the `excel` and `parquet` extras; see
[dependencies](dependencies.md).

## Your first audit

Point it at a panel and tell it which column holds the period:

```bash
paneldx audit data.csv --time quarter
```

With no `--key`, it searches for one. On a table with many columns that search
is the slow part, so pass the key when you know it:

```bash
paneldx audit data.csv --time quarter --key patient_id
```

Add a target to test for leakage and score the naive baseline:

```bash
paneldx audit data.csv --time quarter --key patient_id --target risk_score
```

Add `--html report.html` for a self-contained page you can attach to a review.

If you know something about the panel, say so. Columns that cannot change
within an entity, and columns that can only rise, turn "could not judge" into a
definite answer:

```bash
paneldx audit data.csv --time quarter --key patient_id \
  --invariant birth_date enrolled_on --monotone total_visits
```

## Reading the output

Findings come out worst-first:

```
data.csv: 24,000 rows x 31 columns, 4 periods of 'quarter'

  [INCONCLUSIVE]  Entity key could not be judged (patient_id)
          Too little is explained to support the key (7% of usable columns);
          this is not evidence against it. Treat within-entity quantities as
          unverified rather than as wrong.

  [WARN]  4 cumulative counter(s) among the features
          Lifetime totals barely move between periods. Difference them into
          per-period flows before modelling.
```

| Severity       | Meaning |
|----------------|---------|
| `FAIL`         | The data contradicts the key, or a check found a defect. Fix before modelling. |
| `INCONCLUSIVE` | The data did not settle the question. No conclusion, favourable or otherwise. |
| `WARN`         | Something needs review before modelling; it may inflate apparent performance. |
| `PASS`         | No contradiction found. For the key, read what it was checked against. |

A key that passes with nothing independent behind it is reported as **not
verified**: no contradiction was found, but nothing in the file can rule out
damage that was present from the first period. That is the usual result, and
it is not the same as "correct".

The command exits `1` if any finding is `FAIL` and `2` if the evidence was
insufficient to judge (`INCONCLUSIVE`), which is what makes it usable as
a gate:

```yaml
- name: Validate panel
  run: paneldx audit data/panel.parquet --time period --key subject_id
```

## Checking the key against its source

If the IDs came from a system you can query (a registry, a CRM, an official
statistics series), a few lookups can fail the key or verify it, including
damage present from the first period, which nothing in the file can see.

**First, measure how often your source disagrees with a key you trust.** Look
up thirty to a hundred IDs whose key you know is right, using the exact rule
you will use for the anchor, and count the disagreements. Use the 95% upper
confidence bound, not the raw rate, as `--source-error`: 0 of 50 gives 0.058,
2 of 100 gives 0.062. The anchor's error bounds are only as good as this
number, and documentation is not a measurement; in the project's own final
test, two of three official sources disagreed more often than their
documentation stated (7.8% against 5%, 21% against 10%). The procedure is in
[how it works](how-it-works.md#measure-your-source-first).

Then:

```bash
paneldx anchor data.csv --key patient_id --time quarter --budget 30 --source-error 0.06
# look up each ID in data.csv.paneldx-anchor.csv; answer same / different / blank
paneldx audit  data.csv --key patient_id --time quarter --anchor data.csv.paneldx-anchor.json
```

Draw once, before any answer, and keep the design file; the command prints
how many `different` answers would fail the key and how many lookups a
`verified` needs. Add `--independent-errors` only if the source's mistakes are
random slips rather than standing disputes about particular IDs.

## As a library

```python
import pandas as pd
from paneldx import audit, to_html

df = pd.read_parquet("panel.parquet")
result = audit(df, time_col="period", key="subject_id", target="outcome")

if result.worst == "fail":
    raise SystemExit("panel is not safe to model")

with open("report.html", "w") as fh:
    fh.write(to_html(result))
```

Each check is also callable on its own. See [api.md](api.md).

## Supported formats

CSV, TSV, Excel (`.xlsx`), Parquet, Feather and JSON. Excel needs the `excel`
extra and Parquet and Feather the `parquet` extra. Excel files take `--sheet`
for a sheet name or index.

## Next

- [How it works](how-it-works.md) for the method behind the verdicts.
- [Interpreting results](interpreting-results.md) for what to do about each one.
