# Break detector: development evaluation, results

Run once on 2026-11-30, on the evaluation half of `plan.json` (gasoline, cigar,
snmesp, laborsupply, parity, online_retail_ii), with the detector frozen in
`freeze.json` (paneldx/breaks.py sha256 `85e4b51d...ed73`, the same hash the
run recorded). 2,880 cases, 483 s. Nothing was re-run or adjusted afterwards.

## In plain words

- **It rarely cries wolf.** On clean sub-panels it warned 1.9% of the time
  (pooled), and on every negative control - shocks that recover, one column
  rescaled by 0.5 or 1000, a shift shared by half or all IDs, a 5% or 10% a
  year trend, gaps of 2 or 4 periods - at most 2%. Both preregistered gates
  pass.
- **It finds few of the planted breaks.** A switch to a random other entity was
  flagged 3.6% of the time over all planted IDs (5.4% of those it could scan),
  far below the 0.5 the plan set for turning it on by default. With one broken
  ID per panel it found 9.3% (53% on cigar); with three, 0.9%.
- **So it ships off by default**, as the preregistered rule requires. It is
  available with `KeyValidationPolicy(break_scan=True)` or
  `paneldx audit --breaks`, and `paneldx anchor` always runs it to target
  lookups.
- **Its ranking is better than its flags.** At a threshold flagging 1% of clean
  IDs (exploratory, not a shipped setting), a random switch was found 79% of the
  time on snmesp, 38% on laborsupply and 22% on cigar. The multiplicity control
  over thousands of IDs at q <= 0.01 is what keeps the flags rare.
- **Two panels could not be scanned at all**: gasoline (18 countries) and
  parity (17) are under the 20-ID minimum, so every case there is unmeasured
  and counts as a miss in the "all planted" recall.
- **online_retail_ii found nothing**: 0 of 120 random switches, and 2 of 120
  even at the 1%-false-alarm threshold. A customer's month-to-month purchases
  move as far as a switch to another customer does.

## Gates (plan.json)

| Gate | Line | Result | |
|---|---|---|---|
| G1 clean sub-panels warned (pooled) | <= 0.05 | 0.019 | passed |
| G2 transient, 1 period | <= 0.05 | 0.000 | passed |
| G2 transient, 2 periods | <= 0.05 | 0.000 | passed |
| G2 one column x 0.5 | <= 0.05 | 0.017 | passed |
| G2 one column x 1000 | <= 0.05 | 0.017 | passed |
| G2 shift shared by half the IDs | <= 0.05 | 0.017 | passed |
| G2 shift shared by all IDs | <= 0.05 | 0.017 | passed |
| G2 trend 5% a period | <= 0.05 | 0.017 | passed |
| G2 trend 10% a period | <= 0.05 | 0.000 | passed |
| G2 gap of 2, re-entry | <= 0.05 | 0.000 | passed |
| G2 gap of 4, re-entry | <= 0.05 | 0.020 | passed |
| G3 kinds below 0.5 recall | named | all five | measured limit |
| Default on: G1, G2, switch recall >= 0.5, <= 5 s | | switch recall 0.036 | **off** |

G2 counts a control case when an ID the control touched is flagged. Any flag
anywhere in a control case: at most 0.05 (gap_4 and macro_half), and touched IDs
flagged at most 0.0083 (trend_5).

## Clean sub-panels, per panel (60 each)

| Panel | Warned | Wilson 95% | IDs flagged / scanned |
|---|---|---|---|
| gasoline | not scanned (18 IDs) | | |
| cigar | 7 / 60 = 0.117 | 0.058-0.222 | 8 / 2,220 |
| snmesp | 0 / 60 | 0.000-0.060 | 0 / 35,400 |
| laborsupply | 0 / 60 | 0.000-0.060 | 0 / 25,560 |
| parity | not scanned (17 IDs) | | |
| online_retail_ii | 0 / 60 | 0.000-0.060 | 0 / 54,333 |

The pooled 0.019 is the mean over six panels, two of which were not scanned
(they count 0). Over the four scanned panels it is 0.029. **cigar is above the
line on its own**: 7 of 60 clean sub-panels warned. Under the plan a clean case
is the documented key; whether cigar holds a genuine entity change was not
investigated, because doing so would be tuning on a real-world break.

## Recall by kind (share of planted IDs flagged)

| Kind | All planted | Scannable only | cigar | snmesp | laborsupply | online_retail_ii |
|---|---|---|---|---|---|---|
| switch, random donor | 0.036 | 0.054 | 0.167 | 0.033 | 0.017 | 0 |
| switch, nearest donor | 0.022 | 0.033 | 0.133 | 0 | 0 | 0 |
| merge (sizes summed) | 0.025 | 0.038 | 0.142 | 0.008 | 0 | 0 |
| split keeping 50% | 0.108 | 0.108 | 0.217 | - | - | 0 |
| split keeping 25% | 0.071 | 0.071 | 0.142 | - | - | 0 |

Splits were planted only on panels with two or more extensive columns (cigar,
online_retail_ii). By date: early 0.042, middle 0.014, late 0.034. By number
broken: one ID 0.093, three IDs 0.009 - three breaks in one sub-panel raise the
panel's own tail and hide each other.

## Date accuracy (flagged planted IDs)

| Panel | Flagged | Exact | Within 1 | Within 2 |
|---|---|---|---|---|
| cigar | 96 | 0.50 | 0.63 | 0.75 |
| snmesp | 5 | 0.80 | 0.80 | 1.00 |
| laborsupply | 2 | 1.00 | 1.00 | 1.00 |

## Other measurements

- Collateral flags in break cases (unplanted IDs flagged): 0.0001.
- Runtime per call: median 0.03-0.42 s, at most 4.1 s (online_retail_ii,
  ~4,700 IDs), inside the 5 s the default rule allowed. **Not fast at a
  million rows**: scanning all 50,000 IDs of a synthetic 1,000,000-row panel
  took 86-102 s and 0.8 GB (`runtime.json`). After the evaluation, the scan
  inside `validate_key` was given the measurement's own sampling budget
  (200,000 cells, 5,000 IDs), which adds 25 s to a 113 s `validate_key` on that
  panel and scans a tenth of its IDs. `paneldx/breaks.py` was not changed, and
  every evaluation sub-panel was under both budgets.
- Recall at a 1% per-ID false-alarm threshold (exploratory): cigar 0.22, snmesp
  0.79, laborsupply 0.38, online_retail_ii 0.02.

## What this means for 0.7.0

- `entity_break_suspected` ships as a **warning that is off by default**. On
  the evidence here, turning it on would rarely mislead (1.9% clean, at most 2%
  on every control) and would rarely help (3.6% of random switches found).
- It **never fails a key**. The rule a later version would need - a natural
  flag rate measured per ID on correctly keyed panels not used here, and a
  binomial excess over its upper bound - is in `plan.json`.
- Its most useful output may be the **ranking**: the per-ID scores order planted
  IDs well on snmesp and laborsupply, which is what anchor targeting needs. The
  shipped anchor score is 1 - q, which is near 0 for every unflagged ID and so
  keeps little of that ranking; scoring by 1 - p would keep it. That is a
  post-evaluation observation and was not changed.
- Not measured here, and not claimed: recall on real recycled codes, mergers or
  splits. Planted breaks are not documented breaks.

## Files

- `evaluation/summary.json`: every rate in this file, per panel, with Wilson intervals.
- `evaluation/cases.jsonl.gz`: one line per case (gzip of the file the run
  wrote; sha256 of the uncompressed file
  `ad670266c032c3193b65780b2191825c432a38356eee4833426765e4a12a1099`).
- `tuning/`: what was tried before the freeze, on synthetic panels and the
  tuning half only.
