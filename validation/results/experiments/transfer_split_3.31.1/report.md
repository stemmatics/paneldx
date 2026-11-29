# Transfer and unique-split candidates: rejected

Counts are flagged / assessable / attempted. A refusal is never counted as detection.

| Condition | Level | Transfer model | Unique split check |
|---|---|---|---|
| none | 0 | 0 / 45 / 65 | 5 / 5 / 65 |
| partial_corruption | 0.1 | 2 / 45 / 65 | 5 / 5 / 65 |
| partial_corruption | 0.2 | 8 / 45 / 65 | 5 / 5 / 65 |
| partial_corruption | 0.5 | 34 / 45 / 65 | 4 / 5 / 65 |
| period_gaps | 0.1 | 0 / 45 / 65 | 5 / 5 / 65 |
| panel_attrition | 0.1 | 0 / 45 / 65 | 5 / 10 / 65 |
| missing_entity_keys | 0.1 | 0 / 45 / 65 | 5 / 5 / 65 |
| missing_time_values | 0.1 | 0 / 45 / 65 | 5 / 5 / 65 |
| entity_split | 0.1 | 0 / 46 / 65 | 25 / 39 / 65 |
| entity_split | 0.3 | 0 / 55 / 65 | 34 / 48 / 65 |

Transfer thresholds were fitted using nested family exclusion; target-family data
never entered training or threshold selection. The model missed all five 10% cases
on each of the five clean gate panels, retail, and electricity. Its control performance
does not compensate for that failed sensitivity gate.

Unique nearest continuations still flag clean retail and its correct-key controls.
That candidate fails the false-alarm gate. Neither candidate is shipped.
