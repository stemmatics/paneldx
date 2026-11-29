# Baseline comparison, protocol 3.29.0

Seed 0, 13 panels, 936 tool-runs. paneldx's column is the recorded `v0.6.0-publication` run, not re-run.

A = the tool sees only the file under test. B = the tool is also given the clean panel to profile or compare against, which is more than unanchored paneldx gets.

## Share of panels flagged

| corruption | key broken? | deepchecks A | deepchecks B | great_expectations A | great_expectations B | pandera A | pandera B | paneldx, any warn | **paneldx, claims damage** |
|---|---|---|---|---|---|---|---|---|---|
| `none` | clean | 62% | 100% | 0% | 0% | 0% | 0% | 15% | **0%** |
| `positional_rekey` | yes | 62% | 100% | 0% | 0% | 0% | 0% | 100% | **100%** |
| `within_period_shuffle` | yes | 62% | 69% | 0% | 0% | 0% | 0% | 0% | **0%** |
| `partial_corruption` | yes | 62% | 100% | 0% | 0% | 0% | 0% | 62% | **0%** |
| `late_window_damage` | yes | 62% | 100% | 0% | 0% | 0% | 0% | 69% | **54%** |
| `entity_merge` | yes | 62% | 100% | 100% | 100% | 100% | 100% | 92% | **92%** |
| `entity_split` | yes | 85% | 100% | 0% | 0% | 0% | 54% | 31% | **8%** |
| `duplicate_entity_periods` | yes | 62% | 100% | 100% | 100% | 100% | 100% | 100% | **100%** |
| `missing_entity_keys` | no, key correct | 62% | 100% | 100% | 100% | 100% | 100% | 15% | **0%** |
| `missing_time_values` | no, key correct | 62% | 100% | 100% | 100% | 100% | 100% | 15% | **0%** |
| `period_gaps` | no, key correct | 62% | 100% | 0% | 0% | 0% | 0% | 15% | **0%** |
| `panel_attrition` | no, key correct | 62% | 100% | 0% | 0% | 0% | 0% | 23% | **8%** |

Two paneldx columns. *Any warn* counts `warn` the way the other tools' failing checks are counted - the generous, symmetric reading. *Claims damage* is what the verdict actually asserts under protocol 3.23.0: `fail`, or `warn` with a reason that names damage. A `warn / persistence_only` is `not_verified` - the key held up and nothing corroborated it - and is not a claim of damage.

## Read the `none` row first

- **deepchecks A** flags the undamaged file on 62% of panels — via `Feature-Feature Correlation; Single Value in Column`.
- **deepchecks B** flags the undamaged file on 100% of panels — via `Feature-Feature Correlation; Single Value in Column; drift:Train Test Samples Mix`.
- **great_expectations A** flags the undamaged file on 0% of panels.
- **great_expectations B** flags the undamaged file on 0% of panels.
- **pandera A** flags the undamaged file on 0% of panels.
- **pandera B** flags the undamaged file on 0% of panels.

A tool that flags the clean file cannot be credited with detecting damage when it flags a damaged one by the same check. The preregistered rule counts any failing check as a flag - that is the generous reading - and this row is what makes it interpretable.

## Which check flagged, where one did

| corruption | tool | setting | check |
|---|---|---|---|
| `duplicate_entity_periods` | deepchecks | A | Feature-Feature Correlation |
| `duplicate_entity_periods` | deepchecks | A | Single Value in Column; Feature-Feature Correlation |
| `duplicate_entity_periods` | deepchecks | B | drift:Train Test Samples Mix |
| `duplicate_entity_periods` | deepchecks | B | Feature-Feature Correlation; drift:Train Test Samples Mix |
| `duplicate_entity_periods` | deepchecks | B | Single Value in Column; Feature-Feature Correlation; drift:Train Test Samples Mix |
| `duplicate_entity_periods` | great_expectations | A | expect_compound_columns_to_be_unique |
| `duplicate_entity_periods` | great_expectations | B | expect_compound_columns_to_be_unique |
| `duplicate_entity_periods` | pandera | A | multiple_fields_uniqueness |
| `duplicate_entity_periods` | pandera | B | multiple_fields_uniqueness |
| `entity_merge` | deepchecks | A | Feature-Feature Correlation |
| `entity_merge` | deepchecks | A | Single Value in Column; Feature-Feature Correlation |
| `entity_merge` | deepchecks | B | drift:Train Test Samples Mix |
| `entity_merge` | deepchecks | B | Feature-Feature Correlation; drift:Train Test Samples Mix |
| `entity_merge` | deepchecks | B | Single Value in Column; Feature-Feature Correlation; drift:Train Test Samples Mix |
| `entity_merge` | great_expectations | A | expect_compound_columns_to_be_unique |
| `entity_merge` | great_expectations | B | expect_compound_columns_to_be_unique |
| `entity_merge` | pandera | A | multiple_fields_uniqueness |
| `entity_merge` | pandera | B | multiple_fields_uniqueness |
| `entity_split` | deepchecks | A | Mixed Data Types |
| `entity_split` | deepchecks | A | Mixed Data Types; String Length Out Of Bounds |
| `entity_split` | deepchecks | A | Feature-Feature Correlation |
| `entity_split` | deepchecks | A | Feature-Feature Correlation; Mixed Data Types; String Length Out Of Bounds |
| `entity_split` | deepchecks | A | Feature-Feature Correlation; Mixed Data Types |
| `entity_split` | deepchecks | A | Feature-Feature Correlation; String Length Out Of Bounds |
| `entity_split` | deepchecks | A | Single Value in Column; Feature-Feature Correlation |
| `entity_split` | deepchecks | B | Mixed Data Types; drift:Train Test Samples Mix |
| `entity_split` | deepchecks | B | Mixed Data Types; String Length Out Of Bounds; drift:Train Test Samples Mix |
| `entity_split` | deepchecks | B | Feature-Feature Correlation; drift:Train Test Samples Mix |
| `entity_split` | deepchecks | B | drift:Train Test Samples Mix |
| `entity_split` | deepchecks | B | Feature-Feature Correlation; Mixed Data Types; String Length Out Of Bounds; drift:Train Test Samples Mix |
| `entity_split` | deepchecks | B | Feature-Feature Correlation; Mixed Data Types; drift:Train Test Samples Mix |
| `entity_split` | deepchecks | B | Feature-Feature Correlation; String Length Out Of Bounds; drift:Train Test Samples Mix |
| `entity_split` | deepchecks | B | Single Value in Column; Feature-Feature Correlation; drift:Train Test Samples Mix |
| `entity_split` | pandera | B | inferred:coerce_dtype('int64'); inferred:dtype('int64'); inferred:greater_than_or_equal_to(1.0); inferred:less |
| `entity_split` | pandera | B | inferred:coerce_dtype('int64'); inferred:dtype('int64'); inferred:greater_than_or_equal_to(1.0); inferred:less |
| `entity_split` | pandera | B | inferred:coerce_dtype('int64'); inferred:dtype('int64'); inferred:greater_than_or_equal_to(1.0); inferred:less |
| `entity_split` | pandera | B | inferred:coerce_dtype('int64'); inferred:dtype('int64'); inferred:greater_than_or_equal_to(1.0); inferred:less |
| `entity_split` | pandera | B | inferred:coerce_dtype('int64'); inferred:dtype('int64'); inferred:greater_than_or_equal_to(1.0); inferred:less |
| `entity_split` | pandera | B | inferred:coerce_dtype('int64'); inferred:dtype('int64'); inferred:greater_than_or_equal_to(1.0); inferred:less |
| `entity_split` | pandera | B | inferred:coerce_dtype('int64'); inferred:dtype('int64'); inferred:greater_than_or_equal_to(12346.0); inferred: |
| `late_window_damage` | deepchecks | A | Feature-Feature Correlation |
| `late_window_damage` | deepchecks | A | Single Value in Column; Feature-Feature Correlation |
| `late_window_damage` | deepchecks | B | drift:Train Test Samples Mix |
| `late_window_damage` | deepchecks | B | Feature-Feature Correlation; drift:Train Test Samples Mix |
| `late_window_damage` | deepchecks | B | Single Value in Column; Feature-Feature Correlation; drift:Train Test Samples Mix |
| `missing_entity_keys` | deepchecks | A | Feature-Feature Correlation |
| `missing_entity_keys` | deepchecks | A | Single Value in Column; Feature-Feature Correlation |
| `missing_entity_keys` | deepchecks | B | drift:Train Test Samples Mix |
| `missing_entity_keys` | deepchecks | B | Feature-Feature Correlation; drift:Train Test Samples Mix |
| `missing_entity_keys` | deepchecks | B | Single Value in Column; Feature-Feature Correlation; drift:Train Test Samples Mix |
| `missing_entity_keys` | great_expectations | A | expect_column_values_to_not_be_null; expect_compound_columns_to_be_unique |
| `missing_entity_keys` | great_expectations | B | expect_column_values_to_not_be_null; expect_compound_columns_to_be_unique |
| `missing_entity_keys` | pandera | A | multiple_fields_uniqueness; not_nullable |
| `missing_entity_keys` | pandera | B | multiple_fields_uniqueness; not_nullable; inferred:coerce_dtype('int64'); inferred:dtype('int64'); inferred:no |
| `missing_entity_keys` | pandera | B | multiple_fields_uniqueness; not_nullable; inferred:not_nullable |
| `missing_time_values` | deepchecks | A | Feature-Feature Correlation |
| `missing_time_values` | deepchecks | A | Single Value in Column; Feature-Feature Correlation |
| `missing_time_values` | deepchecks | B | drift:Train Test Samples Mix |
| `missing_time_values` | deepchecks | B | Feature-Feature Correlation; drift:Train Test Samples Mix |
| `missing_time_values` | deepchecks | B | Single Value in Column; Feature-Feature Correlation; drift:Train Test Samples Mix |
| `missing_time_values` | great_expectations | A | expect_column_values_to_not_be_null; expect_compound_columns_to_be_unique |
| `missing_time_values` | great_expectations | B | expect_column_values_to_not_be_null; expect_compound_columns_to_be_unique |
| `missing_time_values` | pandera | A | multiple_fields_uniqueness; not_nullable |
| `missing_time_values` | pandera | B | multiple_fields_uniqueness; not_nullable; inferred:coerce_dtype('int64'); inferred:dtype('int64'); inferred:no |
| `missing_time_values` | pandera | B | multiple_fields_uniqueness; not_nullable; inferred:not_nullable |
| `none` | deepchecks | A | Feature-Feature Correlation |
| `none` | deepchecks | A | Single Value in Column; Feature-Feature Correlation |
| `none` | deepchecks | B | drift:Train Test Samples Mix |
| `none` | deepchecks | B | Feature-Feature Correlation; drift:Train Test Samples Mix |
| `none` | deepchecks | B | Single Value in Column; Feature-Feature Correlation; drift:Train Test Samples Mix |
| `panel_attrition` | deepchecks | A | Feature-Feature Correlation |
| `panel_attrition` | deepchecks | A | Single Value in Column; Feature-Feature Correlation |
| `panel_attrition` | deepchecks | B | drift:Train Test Samples Mix |
| `panel_attrition` | deepchecks | B | Feature-Feature Correlation; drift:Train Test Samples Mix |
| `panel_attrition` | deepchecks | B | Single Value in Column; Feature-Feature Correlation; drift:Train Test Samples Mix |
| `partial_corruption` | deepchecks | A | Feature-Feature Correlation |
| `partial_corruption` | deepchecks | A | Single Value in Column; Feature-Feature Correlation |
| `partial_corruption` | deepchecks | B | drift:Train Test Samples Mix |
| `partial_corruption` | deepchecks | B | Feature-Feature Correlation; drift:Train Test Samples Mix |
| `partial_corruption` | deepchecks | B | Single Value in Column; Feature-Feature Correlation; drift:Train Test Samples Mix |
| `period_gaps` | deepchecks | A | Feature-Feature Correlation |
| `period_gaps` | deepchecks | A | Single Value in Column; Feature-Feature Correlation |
| `period_gaps` | deepchecks | B | drift:Train Test Samples Mix |
| `period_gaps` | deepchecks | B | Feature-Feature Correlation; drift:Train Test Samples Mix |
| `period_gaps` | deepchecks | B | Single Value in Column; Feature-Feature Correlation; drift:Train Test Samples Mix |
| `positional_rekey` | deepchecks | A | Feature-Feature Correlation |
| `positional_rekey` | deepchecks | A | Single Value in Column; Feature-Feature Correlation |
| `positional_rekey` | deepchecks | B | drift:Train Test Samples Mix |
| `positional_rekey` | deepchecks | B | Feature-Feature Correlation; drift:Train Test Samples Mix |
| `positional_rekey` | deepchecks | B | Single Value in Column; Feature-Feature Correlation; drift:Train Test Samples Mix |
| `within_period_shuffle` | deepchecks | A | Feature-Feature Correlation |
| `within_period_shuffle` | deepchecks | A | Single Value in Column; Feature-Feature Correlation |
| `within_period_shuffle` | deepchecks | B | drift:Multivariate Drift |
| `within_period_shuffle` | deepchecks | B | Feature-Feature Correlation |
| `within_period_shuffle` | deepchecks | B | Single Value in Column; Feature-Feature Correlation |

## Two rows that need reading with care

**`entity_merge`, paneldx 92% against 100%.** The one miss is `online_retail_ii`, where the merge produced duplicate entity-period cells at 0.994% of the panel. paneldx tolerates 1% because genuinely valid keys contain a few duplicates of their own; Great Expectations and pandera tolerate none. A zero-tolerance check catches this merge and also fails a real file with a handful of true duplicates. The line is not moved after seeing this result; the trade-off is recorded.

**`entity_split`, deepchecks 85% and pandera B 54% against paneldx 8%.** Neither tool detects a split. The corruption writes the new labels as `16__split` - a string in an integer column - and deepchecks flags `Mixed Data Types` and `String Length Out Of Bounds` while pandera's inferred `int64` dtype fails on the same strings. A real split, one customer becoming two identifiers of the same format, triggers none of that. This is a benchmark artefact that flatters the baselines, and it is recorded as one: no tool in this comparison detects an entity split, paneldx included. A same-format split and an exit/re-entry detector are deferred to 0.7.0.

## Tool errors: 0

None.
