# Scale gate: 41 million rows on a laptop

Protocol 3.27.0, publication step 2. The 15-minute electricity panel, built by
`scripts/prepare_electricity_load.py --grain quarter_hour` from the pinned UCI
archive (sha256 of the built file `5bee9c6c…374d3685`).

## What ran

| | |
|---|---|
| rows | **41,437,378** |
| entities × periods | 370 × 140,256 = 51,894,720 cells |
| columns | client, quarter_hour, kwh, peak_kw, min_kw, variability |
| file on disk | 333 MB Parquet |
| build | 4.8 min wall, **8.8 GB peak** |
| load | 2.1 s |
| validate | **147 s** |
| peak memory, validate process | **7.9 GB** (8.3 GB footprint) |
| machine | macOS, Python 3.12, one process |

## What it decided

| | |
|---|---|
| verdict | `warn` / `persistence_only` |
| verification | **`not_verified`** |
| contamination estimate | 0.019 [0.005, 0.035], measured |
| within-file reference | usable, rise +0.008 |
| usable columns | 3 of 4 |

The key is documented correct. No contradiction was found, and the headline says
`not verified`, which is right: nothing independent was checked against.

## This was a sampled run, and here is exactly what that means

**The period cut fired.** The panel is 259× the 200,000-cell budget, so the
persistence measurement ran on **540 of 140,256 periods in 20 consecutive
windows** — at most 199,800 entity-period cells, which is **0.48% of the rows**.

| check | ran on |
|---|---|
| duplicate entity-period cells | the whole file |
| missing keys and missing periods | the whole file |
| rekey fingerprint | the whole file |
| persistence evidence | the 540-period sample |
| contamination estimate | the 540-period sample |
| within-file reference | the 540-period sample |

So "tested on 41 million rows on a laptop" is true and "judged 41 million rows"
is not. The structural checks saw every row. The statistical checks saw a
fixed-size sample, and would have seen the same-sized sample of a 10-million-row
or a 400-million-row file. **Scale does not change the verdict path from the
cut onward**, which is what protocol 3.27.0 said this gate does and does not
prove.

## Two things this grain omits

`variability` has **one distinct value** — with one reading per period there is
no spread within a period to measure — and `min_kw` equals `kwh` for the same
reason. Two of the six measurements the day and month grains carry are
degenerate at this one, leaving three usable columns. That is a property of the
grain, not of the tool, and it is why the day and month panels are the ones the
benchmark scores.

## The memory number is the risk

**7.9 GB in the validating process and 8.8 GB to build.** On a 16 GB laptop
with a browser open, the build is the step that fails first. Neither number is
sampled down: the whole frame is in memory before the cut happens, because the
structural checks need every row. A customer with a file this size should
expect to need 16 GB free, and a file twice this size will not fit.
