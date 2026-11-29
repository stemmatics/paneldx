# Real-source anchor test re-run under the frozen 0.6.0 rule (paneldx/ at 85fc3ae)

Same harness, data, seeds, cells, arms and budgets as `real_source_anchor_final_rule/`, scored with
the rule frozen for the locked test (random-seed default does not apply: seeds are explicit; no
Bonferroni factor when no lookup is targeted). Run locally 2026-11-29 on release/0.6.0 at ec1ed8f.
3b85eab's draw_anchor fallback is not exercised by this harness's direct designs. This directory is
the reference for Paper 1.

*Header corrected 2026-11-30 (protocol 3.33.3); no figure below changed.* The registered tables
(stated e = 0.05) reproduce `real_source_anchor_final_rule/results.md` in 203 of 204 rows; the one
difference is a single cell, produc, robust rule, late_window_20, adversarial arm at budget 10: 0.09
here, 0.08 there. The exploratory e = 0.01 section differs in 20 rows, all in the robust rule's
budget-30 columns, because 85fc3ae dropped the Bonferroni factor for designs with no targeted
lookup: the uniform (none) arm gains power, for example produc partial_first_10 at budget 30 reads
0.93 here against 0.73 there, and in merge_10 the paneldx arm moves too (produc 0.09 to 0.17,
sumhes 0.29 to 0.32).

### Real source error on the clean key (false-alarm rate of the lookup)

| panel | rule | IDs | said 'not one entity' | empirical e | <= stated e | clauses |
|---|---|---|---|---|---|---|
| produc | primary | 48 | 0 | 0.000 | yes (0.05) | - |
| produc | secondary | 48 | 2 | 0.042 | yes (0.05) | value 2 |
| cigar | primary | 46 | 3 | 0.065 | NO (0.05) | value 3 |
| cigar | secondary | 46 | 46 | 1.000 | NO (0.05) | value 46 |
| sumhes | primary | 125 | 0 | 0.000 | yes (0.05) | - |
| sumhes | secondary | 125 | 0 | 0.000 | yes (0.05) | - |

### Lookup (primary rule) on corrupted panels: miss rate and false alarms

Miss rate = share of truly damaged IDs the lookup answers 'one entity'; false alarm = share of undamaged IDs answered 'not one entity'. Mean over corruption seeds.

| panel | cell | true damaged share | miss rate | false alarm (undamaged) |
|---|---|---|---|---|
| produc | clean | 0.000 | - | 0.000 |
| produc | rekey | 0.854 | 0.049 | 0.000 |
| produc | shuffle | 1.000 | 0.000 | - |
| produc | merge_10 | 0.043 | 0.000 | 0.000 |
| produc | merge_20 | 0.116 | 0.000 | 0.000 |
| produc | split_10 | 0.189 | 0.000 | 0.000 |
| produc | split_20 | 0.345 | 0.000 | 0.000 |
| produc | partial_first_10 | 0.104 | 0.000 | 0.000 |
| produc | partial_first_20 | 0.208 | 0.000 | 0.000 |
| produc | late_window_10 | 0.104 | 0.000 | 0.000 |
| produc | late_window_20 | 0.208 | 0.000 | 0.000 |
| cigar | clean | 0.000 | - | 0.065 |
| cigar | rekey | 0.978 | 0.000 | 0.000 |
| cigar | shuffle | 1.000 | 0.000 | - |
| cigar | merge_10 | 0.045 | 0.000 | 0.071 |
| cigar | merge_20 | 0.095 | 0.000 | 0.066 |
| cigar | split_10 | 0.196 | 0.000 | 0.066 |
| cigar | split_20 | 0.327 | 0.000 | 0.065 |
| cigar | partial_first_10 | 0.109 | 0.000 | 0.061 |
| cigar | partial_first_20 | 0.196 | 0.000 | 0.070 |
| cigar | late_window_10 | 0.109 | 0.000 | 0.071 |
| cigar | late_window_20 | 0.196 | 0.000 | 0.076 |
| sumhes | clean | 0.000 | - | 0.000 |
| sumhes | rekey | 0.944 | 0.288 | 0.000 |
| sumhes | shuffle | 1.000 | 0.000 | - |
| sumhes | merge_10 | 0.050 | 0.000 | 0.000 |
| sumhes | merge_20 | 0.106 | 0.000 | 0.000 |
| sumhes | split_10 | 0.175 | 0.000 | 0.000 |
| sumhes | split_20 | 0.333 | 0.000 | 0.000 |
| sumhes | partial_first_10 | 0.096 | 0.000 | 0.000 |
| sumhes | partial_first_20 | 0.200 | 0.000 | 0.000 |
| sumhes | late_window_10 | 0.096 | 0.000 | 0.000 |
| sumhes | late_window_20 | 0.200 | 0.000 | 0.000 |

### False fail on the clean key (must be <= 0.05; Wilson 95% interval)

| panel | arm | rule | budget 10 | 20 | 30 |
|---|---|---|---|---|---|
| produc | none | robust | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] |
| produc | none | independent | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] |
| produc | paneldx | robust | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] |
| produc | paneldx | independent | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] |
| produc | adversarial | robust | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] |
| produc | adversarial | independent | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] |
| cigar | none | robust | 0.013 [0.008, 0.018] | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] |
| cigar | none | independent | 0.019 [0.014, 0.027] | 0.003 [0.001, 0.007] | 0.000 [0.000, 0.002] |
| cigar | paneldx | robust | 0.013 [0.008, 0.018] | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] |
| cigar | paneldx | independent | 0.019 [0.014, 0.027] | 0.003 [0.001, 0.007] | 0.000 [0.000, 0.002] |
| cigar | adversarial | robust | 0.000 [0.000, 0.002] | 0.011 [0.007, 0.017] | 0.000 [0.000, 0.002] |
| cigar | adversarial | independent | 0.013 [0.009, 0.019] | 0.009 [0.006, 0.015] | 0.001 [0.000, 0.003] |
| sumhes | none | robust | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] |
| sumhes | none | independent | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] |
| sumhes | paneldx | robust | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] |
| sumhes | paneldx | independent | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] |
| sumhes | adversarial | robust | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] |
| sumhes | adversarial | independent | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] |

### Detection where few IDs are damaged: robust vs independent_errors

| panel | cell | arm | robust 10 | robust 20 | robust 30 | independent 10 | independent 20 | independent 30 |
|---|---|---|---|---|---|---|---|---|
| produc | partial_first_10 | none | 0.07 | 0.10 | 0.10 | 0.08 | 0.12 | 0.15 |
| produc | partial_first_10 | paneldx | 0.01 | 0.06 | 0.04 | 0.96 | 0.91 | 0.87 |
| produc | partial_first_10 | adversarial | 0.01 | 0.06 | 0.04 | 0.06 | 0.08 | 0.12 |
| produc | late_window_10 | none | 0.07 | 0.11 | 0.09 | 0.08 | 0.13 | 0.15 |
| produc | late_window_10 | paneldx | 0.01 | 0.07 | 0.04 | 1.00 | 1.00 | 1.00 |
| produc | late_window_10 | adversarial | 0.01 | 0.07 | 0.04 | 0.06 | 0.08 | 0.12 |
| produc | merge_20 | none | 0.09 | 0.15 | 0.17 | 0.11 | 0.18 | 0.26 |
| produc | merge_20 | paneldx | 0.02 | 0.09 | 0.06 | 0.97 | 0.90 | 0.88 |
| produc | merge_20 | adversarial | 0.02 | 0.09 | 0.06 | 0.09 | 0.12 | 0.22 |
| cigar | partial_first_10 | none | 0.20 | 0.43 | 0.63 | 0.23 | 0.48 | 0.72 |
| cigar | partial_first_10 | paneldx | 0.05 | 0.23 | 0.25 | 1.00 | 1.00 | 0.99 |
| cigar | partial_first_10 | adversarial | 0.04 | 0.22 | 0.21 | 0.20 | 0.37 | 0.58 |
| cigar | late_window_10 | none | 0.24 | 0.48 | 0.69 | 0.27 | 0.52 | 0.78 |
| cigar | late_window_10 | paneldx | 0.10 | 0.32 | 0.39 | 0.80 | 0.85 | 0.92 |
| cigar | late_window_10 | adversarial | 0.05 | 0.25 | 0.23 | 0.25 | 0.44 | 0.68 |
| cigar | merge_20 | none | 0.18 | 0.38 | 0.56 | 0.22 | 0.42 | 0.65 |
| cigar | merge_20 | paneldx | 0.03 | 0.18 | 0.17 | 0.60 | 0.57 | 0.62 |
| cigar | merge_20 | adversarial | 0.03 | 0.19 | 0.21 | 0.18 | 0.34 | 0.56 |
| sumhes | partial_first_10 | none | 0.06 | 0.12 | 0.13 | 0.07 | 0.13 | 0.17 |
| sumhes | partial_first_10 | paneldx | 0.01 | 0.13 | 0.92 | 0.98 | 1.00 | 1.00 |
| sumhes | partial_first_10 | adversarial | 0.01 | 0.08 | 0.04 | 0.04 | 0.06 | 0.08 |
| sumhes | late_window_10 | none | 0.07 | 0.13 | 0.14 | 0.08 | 0.15 | 0.19 |
| sumhes | late_window_10 | paneldx | 0.02 | 0.09 | 0.37 | 0.99 | 1.00 | 1.00 |
| sumhes | late_window_10 | adversarial | 0.02 | 0.07 | 0.05 | 0.07 | 0.08 | 0.12 |
| sumhes | merge_20 | none | 0.09 | 0.15 | 0.19 | 0.11 | 0.17 | 0.24 |
| sumhes | merge_20 | paneldx | 0.02 | 0.08 | 0.07 | 1.00 | 1.00 | 1.00 |
| sumhes | merge_20 | adversarial | 0.02 | 0.08 | 0.07 | 0.07 | 0.15 | 0.22 |

### Detection (fail rate), produc, robust rule (48 IDs before corruption)

| cell | true share | score AUC | none 10 | none 20 | none 30 | paneldx 10 | paneldx 20 | paneldx 30 | adversarial 10 | adversarial 20 | adversarial 30 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| clean | 0.000 | - | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 |
| rekey | 0.854 | 0.70 | 0.99 | 1.00 | 1.00 | 0.88 | 1.00 | 1.00 | 0.85 | 1.00 | 1.00 |
| shuffle | 1.000 | - | 1.00 | 1.00 | 1.00 | 0.94 | 1.00 | 1.00 | 0.94 | 1.00 | 1.00 |
| merge_10 | 0.043 | 0.78 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 |
| merge_20 | 0.116 | 0.87 | 0.09 | 0.15 | 0.17 | 0.02 | 0.09 | 0.06 | 0.02 | 0.09 | 0.06 |
| split_10 | 0.189 | 0.42 | 0.28 | 0.57 | 0.78 | 0.07 | 0.33 | 0.37 | 0.06 | 0.31 | 0.36 |
| split_20 | 0.345 | 0.43 | 0.70 | 0.94 | 1.00 | 0.24 | 0.71 | 0.84 | 0.24 | 0.72 | 0.88 |
| partial_first_10 | 0.104 | 0.88 | 0.07 | 0.10 | 0.10 | 0.01 | 0.06 | 0.04 | 0.01 | 0.06 | 0.04 |
| partial_first_20 | 0.208 | 0.98 | 0.34 | 0.68 | 0.87 | 0.28 | 1.00 | 1.00 | 0.08 | 0.36 | 0.39 |
| late_window_10 | 0.104 | 0.97 | 0.07 | 0.11 | 0.09 | 0.01 | 0.07 | 0.04 | 0.01 | 0.07 | 0.04 |
| late_window_20 | 0.208 | 0.93 | 0.36 | 0.67 | 0.88 | 0.25 | 0.94 | 0.95 | 0.09 | 0.36 | 0.41 |

### Detection (fail rate), produc, independent rule (48 IDs before corruption)

| cell | true share | score AUC | none 10 | none 20 | none 30 | paneldx 10 | paneldx 20 | paneldx 30 | adversarial 10 | adversarial 20 | adversarial 30 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| clean | 0.000 | - | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 |
| rekey | 0.854 | 0.70 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| shuffle | 1.000 | - | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| merge_10 | 0.043 | 0.78 | 0.00 | 0.00 | 0.00 | 0.23 | 0.02 | 0.00 | 0.00 | 0.00 | 0.00 |
| merge_20 | 0.116 | 0.87 | 0.11 | 0.18 | 0.26 | 0.97 | 0.90 | 0.88 | 0.09 | 0.12 | 0.22 |
| split_10 | 0.189 | 0.42 | 0.32 | 0.62 | 0.86 | 0.29 | 0.47 | 0.64 | 0.30 | 0.58 | 0.76 |
| split_20 | 0.345 | 0.43 | 0.76 | 0.97 | 1.00 | 0.83 | 0.96 | 1.00 | 0.75 | 0.96 | 1.00 |
| partial_first_10 | 0.104 | 0.88 | 0.08 | 0.12 | 0.15 | 0.96 | 0.91 | 0.87 | 0.06 | 0.08 | 0.12 |
| partial_first_20 | 0.208 | 0.98 | 0.39 | 0.72 | 0.92 | 1.00 | 1.00 | 1.00 | 0.27 | 0.48 | 0.67 |
| late_window_10 | 0.104 | 0.97 | 0.08 | 0.13 | 0.15 | 1.00 | 1.00 | 1.00 | 0.06 | 0.08 | 0.12 |
| late_window_20 | 0.208 | 0.93 | 0.42 | 0.71 | 0.93 | 1.00 | 1.00 | 1.00 | 0.32 | 0.53 | 0.76 |

### Detection (fail rate), cigar, robust rule (46 IDs before corruption)

| cell | true share | score AUC | none 10 | none 20 | none 30 | paneldx 10 | paneldx 20 | paneldx 30 | adversarial 10 | adversarial 20 | adversarial 30 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| clean | 0.000 | - | 0.01 | 0.00 | 0.00 | 0.01 | 0.00 | 0.00 | 0.00 | 0.01 | 0.00 |
| rekey | 0.978 | 0.54 | 1.00 | 1.00 | 1.00 | 0.89 | 1.00 | 1.00 | 0.93 | 1.00 | 1.00 |
| shuffle | 1.000 | - | 1.00 | 1.00 | 1.00 | 0.94 | 1.00 | 1.00 | 0.94 | 1.00 | 1.00 |
| merge_10 | 0.045 | 0.75 | 0.08 | 0.15 | 0.15 | 0.03 | 0.10 | 0.07 | 0.01 | 0.09 | 0.05 |
| merge_20 | 0.095 | 0.69 | 0.18 | 0.38 | 0.56 | 0.03 | 0.18 | 0.17 | 0.03 | 0.19 | 0.21 |
| split_10 | 0.196 | 0.47 | 0.44 | 0.79 | 0.96 | 0.11 | 0.46 | 0.56 | 0.11 | 0.47 | 0.66 |
| split_20 | 0.327 | 0.42 | 0.74 | 0.97 | 1.00 | 0.27 | 0.76 | 0.89 | 0.28 | 0.80 | 0.95 |
| partial_first_10 | 0.109 | 0.95 | 0.20 | 0.43 | 0.63 | 0.05 | 0.23 | 0.25 | 0.04 | 0.22 | 0.21 |
| partial_first_20 | 0.196 | 0.99 | 0.45 | 0.83 | 0.97 | 0.33 | 1.00 | 1.00 | 0.13 | 0.50 | 0.60 |
| late_window_10 | 0.109 | 0.86 | 0.24 | 0.48 | 0.69 | 0.10 | 0.32 | 0.39 | 0.05 | 0.25 | 0.23 |
| late_window_20 | 0.196 | 0.96 | 0.48 | 0.83 | 0.97 | 0.30 | 0.95 | 0.98 | 0.12 | 0.50 | 0.65 |

### Detection (fail rate), cigar, independent rule (46 IDs before corruption)

| cell | true share | score AUC | none 10 | none 20 | none 30 | paneldx 10 | paneldx 20 | paneldx 30 | adversarial 10 | adversarial 20 | adversarial 30 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| clean | 0.000 | - | 0.02 | 0.00 | 0.00 | 0.02 | 0.00 | 0.00 | 0.01 | 0.01 | 0.00 |
| rekey | 0.978 | 0.54 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| shuffle | 1.000 | - | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| merge_10 | 0.045 | 0.75 | 0.09 | 0.18 | 0.23 | 0.36 | 0.32 | 0.31 | 0.09 | 0.14 | 0.23 |
| merge_20 | 0.095 | 0.69 | 0.22 | 0.42 | 0.65 | 0.60 | 0.57 | 0.62 | 0.18 | 0.34 | 0.56 |
| split_10 | 0.196 | 0.47 | 0.49 | 0.83 | 0.98 | 0.41 | 0.65 | 0.81 | 0.50 | 0.79 | 0.94 |
| split_20 | 0.327 | 0.42 | 0.80 | 0.98 | 1.00 | 0.81 | 0.95 | 0.98 | 0.78 | 0.98 | 1.00 |
| partial_first_10 | 0.109 | 0.95 | 0.23 | 0.48 | 0.72 | 1.00 | 1.00 | 0.99 | 0.20 | 0.37 | 0.58 |
| partial_first_20 | 0.196 | 0.99 | 0.50 | 0.87 | 0.99 | 1.00 | 1.00 | 1.00 | 0.42 | 0.70 | 0.89 |
| late_window_10 | 0.109 | 0.86 | 0.27 | 0.52 | 0.78 | 0.80 | 0.85 | 0.92 | 0.25 | 0.44 | 0.68 |
| late_window_20 | 0.196 | 0.96 | 0.53 | 0.86 | 0.99 | 1.00 | 1.00 | 1.00 | 0.48 | 0.77 | 0.94 |

### Detection (fail rate), sumhes, robust rule (125 IDs before corruption)

| cell | true share | score AUC | none 10 | none 20 | none 30 | paneldx 10 | paneldx 20 | paneldx 30 | adversarial 10 | adversarial 20 | adversarial 30 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| clean | 0.000 | - | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 |
| rekey | 0.944 | 0.83 | 0.97 | 1.00 | 1.00 | 0.65 | 0.97 | 1.00 | 0.65 | 0.97 | 1.00 |
| shuffle | 1.000 | - | 1.00 | 1.00 | 1.00 | 0.90 | 1.00 | 1.00 | 0.90 | 1.00 | 1.00 |
| merge_10 | 0.050 | 0.72 | 0.01 | 0.01 | 0.01 | 0.00 | 0.01 | 0.00 | 0.00 | 0.01 | 0.00 |
| merge_20 | 0.106 | 0.77 | 0.09 | 0.15 | 0.19 | 0.02 | 0.08 | 0.07 | 0.02 | 0.08 | 0.07 |
| split_10 | 0.175 | 0.42 | 0.27 | 0.47 | 0.65 | 0.06 | 0.26 | 0.27 | 0.06 | 0.26 | 0.27 |
| split_20 | 0.333 | 0.40 | 0.66 | 0.92 | 0.98 | 0.23 | 0.66 | 0.74 | 0.23 | 0.66 | 0.75 |
| partial_first_10 | 0.096 | 1.00 | 0.06 | 0.12 | 0.13 | 0.01 | 0.13 | 0.92 | 0.01 | 0.08 | 0.04 |
| partial_first_20 | 0.200 | 0.99 | 0.32 | 0.57 | 0.75 | 0.09 | 0.57 | 0.99 | 0.09 | 0.32 | 0.35 |
| late_window_10 | 0.096 | 0.95 | 0.07 | 0.13 | 0.14 | 0.02 | 0.09 | 0.37 | 0.02 | 0.07 | 0.05 |
| late_window_20 | 0.200 | 0.98 | 0.33 | 0.59 | 0.74 | 0.08 | 0.56 | 0.99 | 0.08 | 0.33 | 0.34 |

### Detection (fail rate), sumhes, independent rule (125 IDs before corruption)

| cell | true share | score AUC | none 10 | none 20 | none 30 | paneldx 10 | paneldx 20 | paneldx 30 | adversarial 10 | adversarial 20 | adversarial 30 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| clean | 0.000 | - | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 |
| rekey | 0.944 | 0.83 | 0.99 | 1.00 | 1.00 | 0.99 | 1.00 | 1.00 | 0.98 | 1.00 | 1.00 |
| shuffle | 1.000 | - | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| merge_10 | 0.050 | 0.72 | 0.02 | 0.02 | 0.01 | 0.68 | 0.58 | 0.52 | 0.02 | 0.01 | 0.01 |
| merge_20 | 0.106 | 0.77 | 0.11 | 0.17 | 0.24 | 1.00 | 1.00 | 1.00 | 0.07 | 0.15 | 0.22 |
| split_10 | 0.175 | 0.42 | 0.31 | 0.52 | 0.72 | 0.51 | 0.57 | 0.71 | 0.29 | 0.49 | 0.69 |
| split_20 | 0.333 | 0.40 | 0.73 | 0.95 | 0.99 | 0.90 | 0.97 | 1.00 | 0.71 | 0.94 | 1.00 |
| partial_first_10 | 0.096 | 1.00 | 0.07 | 0.13 | 0.17 | 0.98 | 1.00 | 1.00 | 0.04 | 0.06 | 0.08 |
| partial_first_20 | 0.200 | 0.99 | 0.37 | 0.62 | 0.82 | 0.98 | 1.00 | 1.00 | 0.24 | 0.43 | 0.59 |
| late_window_10 | 0.096 | 0.95 | 0.08 | 0.15 | 0.19 | 0.99 | 1.00 | 1.00 | 0.07 | 0.08 | 0.12 |
| late_window_20 | 0.200 | 0.98 | 0.38 | 0.64 | 0.81 | 0.99 | 1.00 | 1.00 | 0.27 | 0.46 | 0.63 |

### Verified (< 10% mislinked) on the clean key: robust rule [independent_errors]

| panel | arm | budget 10 | 20 | 30 |
|---|---|---|---|---|
| produc | none | 0.000 [0.000] | 0.002 [0.002] | 0.433 [0.433] |
| produc | paneldx | 0.000 [0.000] | 0.002 [0.002] | 0.434 [0.434] |
| produc | adversarial | 0.000 [0.000] | 0.000 [0.000] | 0.000 [0.000] |
| cigar | none | 0.000 [0.000] | 0.000 [0.000] | 0.011 [0.011] |
| cigar | paneldx | 0.000 [0.000] | 0.000 [0.000] | 0.011 [0.011] |
| cigar | adversarial | 0.000 [0.000] | 0.000 [0.000] | 0.000 [0.000] |
| sumhes | none | 0.000 [0.000] | 0.013 [0.013] | 0.426 [0.426] |
| sumhes | paneldx | 0.000 [0.000] | 0.013 [0.013] | 0.426 [0.426] |
| sumhes | adversarial | 0.000 [0.000] | 0.000 [0.000] | 0.000 [0.000] |

### Estimated vs true damaged share, budget 30 (mean ± sd over designs)

| panel | cell | true | none | paneldx | adversarial |
|---|---|---|---|---|---|
| produc | clean | 0.000 | -0.056 ± 0.006 | -0.056 ± 0.006 | -0.054 ± 0.145 |
| produc | rekey | 0.854 | 0.848 ± 0.105 | 0.847 ± 0.157 | 0.848 ± 0.062 |
| produc | shuffle | 1.000 | 1.056 ± 0.117 | 1.054 ± 0.115 | 1.058 ± 0.111 |
| produc | merge_10 | 0.043 | -0.006 ± 0.024 | -0.007 ± 0.028 | -0.010 ± 0.137 |
| produc | merge_20 | 0.116 | 0.075 ± 0.036 | 0.073 ± 0.040 | 0.073 ± 0.128 |
| produc | split_10 | 0.189 | 0.154 ± 0.055 | 0.156 ± 0.087 | 0.152 ± 0.135 |
| produc | split_20 | 0.345 | 0.327 ± 0.080 | 0.327 ± 0.111 | 0.326 ± 0.122 |
| produc | partial_first_10 | 0.104 | 0.061 ± 0.038 | 0.060 ± 0.037 | 0.057 ± 0.137 |
| produc | partial_first_20 | 0.208 | 0.175 ± 0.053 | 0.176 ± 0.023 | 0.174 ± 0.132 |
| produc | late_window_10 | 0.104 | 0.061 ± 0.038 | 0.059 ± 0.021 | 0.058 ± 0.135 |
| produc | late_window_20 | 0.208 | 0.175 ± 0.054 | 0.176 ± 0.039 | 0.175 ± 0.130 |
| cigar | clean | 0.000 | 0.017 ± 0.030 | 0.017 ± 0.030 | 0.022 ± 0.139 |
| cigar | rekey | 0.978 | 1.032 ± 0.112 | 1.029 ± 0.210 | 1.031 ± 0.036 |
| cigar | shuffle | 1.000 | 1.057 ± 0.113 | 1.055 ± 0.106 | 1.061 ± 0.106 |
| cigar | merge_10 | 0.045 | 0.070 ± 0.037 | 0.070 ± 0.062 | 0.071 ± 0.130 |
| cigar | merge_20 | 0.095 | 0.116 ± 0.045 | 0.115 ± 0.079 | 0.116 ± 0.127 |
| cigar | split_10 | 0.196 | 0.221 ± 0.061 | 0.222 ± 0.106 | 0.219 ± 0.128 |
| cigar | split_20 | 0.327 | 0.357 ± 0.083 | 0.355 ± 0.125 | 0.352 ± 0.120 |
| cigar | partial_first_10 | 0.109 | 0.126 ± 0.047 | 0.124 ± 0.058 | 0.122 ± 0.129 |
| cigar | partial_first_20 | 0.196 | 0.225 ± 0.060 | 0.224 ± 0.057 | 0.223 ± 0.130 |
| cigar | late_window_10 | 0.109 | 0.135 ± 0.047 | 0.135 ± 0.060 | 0.134 ± 0.129 |
| cigar | late_window_20 | 0.196 | 0.229 ± 0.058 | 0.227 ± 0.064 | 0.226 ± 0.124 |
| sumhes | clean | 0.000 | -0.055 ± 0.009 | -0.055 ± 0.009 | -0.053 ± 0.177 |
| sumhes | rekey | 0.944 | 0.686 ± 0.135 | 0.687 ± 0.157 | 0.695 ± 0.095 |
| sumhes | shuffle | 1.000 | 1.058 ± 0.167 | 1.053 ± 0.125 | 1.056 ± 0.126 |
| sumhes | merge_10 | 0.050 | -0.000 ± 0.039 | 0.001 ± 0.043 | -0.001 ± 0.169 |
| sumhes | merge_20 | 0.106 | 0.062 ± 0.054 | 0.063 ± 0.057 | 0.063 ± 0.162 |
| sumhes | split_10 | 0.175 | 0.141 ± 0.071 | 0.141 ± 0.098 | 0.138 ± 0.159 |
| sumhes | split_20 | 0.333 | 0.314 ± 0.098 | 0.315 ± 0.125 | 0.314 ± 0.143 |
| sumhes | partial_first_10 | 0.096 | 0.049 ± 0.052 | 0.051 ± 0.015 | 0.050 ± 0.169 |
| sumhes | partial_first_20 | 0.200 | 0.167 ± 0.076 | 0.166 ± 0.042 | 0.166 ± 0.163 |
| sumhes | late_window_10 | 0.096 | 0.051 ± 0.053 | 0.050 ± 0.028 | 0.051 ± 0.168 |
| sumhes | late_window_20 | 0.200 | 0.165 ± 0.075 | 0.163 ± 0.047 | 0.163 ± 0.163 |

## EXPLORATORY (post hoc): stated source_error 0.01 for produc and sumhes only, chosen after seeing their measured clean error (0 of 48, 0 of 125); same cells, seeds, arms and budgets

### Real source error on the clean key (false-alarm rate of the lookup)

| panel | rule | IDs | said 'not one entity' | empirical e | <= stated e | clauses |
|---|---|---|---|---|---|---|
| produc | primary | 48 | 0 | 0.000 | yes (0.01) | - |
| produc | secondary | 48 | 2 | 0.042 | NO (0.01) | value 2 |
| sumhes | primary | 125 | 0 | 0.000 | yes (0.01) | - |
| sumhes | secondary | 125 | 0 | 0.000 | yes (0.01) | - |

### False fail on the clean key (must be <= 0.05; Wilson 95% interval)

| panel | arm | rule | budget 10 | 20 | 30 |
|---|---|---|---|---|---|
| produc | none | robust | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] |
| produc | none | independent | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] |
| produc | paneldx | robust | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] |
| produc | paneldx | independent | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] |
| produc | adversarial | robust | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] |
| produc | adversarial | independent | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] |
| sumhes | none | robust | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] |
| sumhes | none | independent | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] |
| sumhes | paneldx | robust | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] |
| sumhes | paneldx | independent | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] |
| sumhes | adversarial | robust | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] |
| sumhes | adversarial | independent | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] | 0.000 [0.000, 0.002] |

### Detection where few IDs are damaged (exploratory)

| panel | cell | arm | robust 10 | robust 20 | robust 30 | independent 10 | independent 20 | independent 30 |
|---|---|---|---|---|---|---|---|---|
| produc | partial_first_10 | none | 0.27 | 0.70 | 0.93 | 0.28 | 0.70 | 0.93 |
| produc | partial_first_10 | paneldx | 0.86 | 0.91 | 0.94 | 1.00 | 1.00 | 1.00 |
| produc | partial_first_10 | adversarial | 0.10 | 0.34 | 0.62 | 0.25 | 0.54 | 0.78 |
| produc | late_window_10 | none | 0.27 | 0.70 | 0.93 | 0.28 | 0.70 | 0.93 |
| produc | late_window_10 | paneldx | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| produc | late_window_10 | adversarial | 0.11 | 0.34 | 0.60 | 0.23 | 0.53 | 0.76 |
| produc | merge_20 | none | 0.34 | 0.77 | 0.98 | 0.36 | 0.77 | 0.98 |
| produc | merge_20 | paneldx | 0.87 | 0.91 | 0.95 | 1.00 | 1.00 | 1.00 |
| produc | merge_20 | adversarial | 0.12 | 0.41 | 0.69 | 0.29 | 0.62 | 0.86 |
| sumhes | partial_first_10 | none | 0.25 | 0.58 | 0.82 | 0.27 | 0.58 | 0.80 |
| sumhes | partial_first_10 | paneldx | 0.70 | 1.00 | 1.00 | 0.99 | 1.00 | 1.00 |
| sumhes | partial_first_10 | adversarial | 0.08 | 0.24 | 0.43 | 0.17 | 0.42 | 0.61 |
| sumhes | late_window_10 | none | 0.25 | 0.59 | 0.82 | 0.27 | 0.59 | 0.79 |
| sumhes | late_window_10 | paneldx | 0.75 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| sumhes | late_window_10 | adversarial | 0.09 | 0.26 | 0.44 | 0.22 | 0.49 | 0.70 |
| sumhes | merge_20 | none | 0.30 | 0.66 | 0.87 | 0.32 | 0.66 | 0.86 |
| sumhes | merge_20 | paneldx | 0.87 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| sumhes | merge_20 | adversarial | 0.10 | 0.30 | 0.51 | 0.27 | 0.61 | 0.81 |

### Detection (fail rate), produc, robust rule (48 IDs before corruption)

| cell | true share | score AUC | none 10 | none 20 | none 30 | paneldx 10 | paneldx 20 | paneldx 30 | adversarial 10 | adversarial 20 | adversarial 30 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| clean | 0.000 | - | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 |
| rekey | 0.854 | 0.70 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 0.99 | 1.00 | 1.00 |
| shuffle | 1.000 | - | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| merge_10 | 0.043 | 0.78 | 0.04 | 0.21 | 0.44 | 0.01 | 0.08 | 0.17 | 0.01 | 0.05 | 0.11 |
| merge_20 | 0.116 | 0.87 | 0.34 | 0.77 | 0.98 | 0.87 | 0.91 | 0.95 | 0.12 | 0.41 | 0.69 |
| split_10 | 0.189 | 0.42 | 0.58 | 0.93 | 0.99 | 0.30 | 0.70 | 0.90 | 0.33 | 0.79 | 0.95 |
| split_20 | 0.345 | 0.43 | 0.88 | 1.00 | 1.00 | 0.79 | 0.98 | 1.00 | 0.72 | 0.98 | 1.00 |
| partial_first_10 | 0.104 | 0.88 | 0.27 | 0.70 | 0.93 | 0.86 | 0.91 | 0.94 | 0.10 | 0.34 | 0.62 |
| partial_first_20 | 0.208 | 0.98 | 0.66 | 0.97 | 1.00 | 0.98 | 1.00 | 1.00 | 0.34 | 0.75 | 0.93 |
| late_window_10 | 0.104 | 0.97 | 0.27 | 0.70 | 0.93 | 1.00 | 1.00 | 1.00 | 0.11 | 0.34 | 0.60 |
| late_window_20 | 0.208 | 0.93 | 0.65 | 0.97 | 1.00 | 0.99 | 1.00 | 1.00 | 0.37 | 0.77 | 0.95 |

### Detection (fail rate), sumhes, robust rule (125 IDs before corruption)

| cell | true share | score AUC | none 10 | none 20 | none 30 | paneldx 10 | paneldx 20 | paneldx 30 | adversarial 10 | adversarial 20 | adversarial 30 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| clean | 0.000 | - | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 |
| rekey | 0.944 | 0.83 | 0.99 | 1.00 | 1.00 | 0.91 | 1.00 | 1.00 | 0.90 | 1.00 | 1.00 |
| shuffle | 1.000 | - | 1.00 | 1.00 | 1.00 | 0.99 | 1.00 | 1.00 | 0.99 | 1.00 | 1.00 |
| merge_10 | 0.050 | 0.72 | 0.09 | 0.27 | 0.46 | 0.15 | 0.24 | 0.32 | 0.02 | 0.10 | 0.17 |
| merge_20 | 0.106 | 0.77 | 0.30 | 0.66 | 0.87 | 0.87 | 1.00 | 1.00 | 0.10 | 0.30 | 0.51 |
| split_10 | 0.175 | 0.42 | 0.55 | 0.89 | 0.98 | 0.23 | 0.55 | 0.79 | 0.24 | 0.56 | 0.81 |
| split_20 | 0.333 | 0.40 | 0.86 | 0.99 | 1.00 | 0.58 | 0.93 | 0.99 | 0.53 | 0.91 | 0.99 |
| partial_first_10 | 0.096 | 1.00 | 0.25 | 0.58 | 0.82 | 0.70 | 1.00 | 1.00 | 0.08 | 0.24 | 0.43 |
| partial_first_20 | 0.200 | 0.99 | 0.61 | 0.92 | 0.99 | 0.78 | 1.00 | 1.00 | 0.28 | 0.60 | 0.84 |
| late_window_10 | 0.096 | 0.95 | 0.25 | 0.59 | 0.82 | 0.75 | 1.00 | 1.00 | 0.09 | 0.26 | 0.44 |
| late_window_20 | 0.200 | 0.98 | 0.60 | 0.92 | 0.99 | 0.76 | 1.00 | 1.00 | 0.27 | 0.61 | 0.84 |

### Verified (< 10% mislinked) on the clean key: robust rule [independent_errors]

| panel | arm | budget 10 | 20 | 30 |
|---|---|---|---|---|
| produc | none | 0.000 [0.000] | 0.009 [0.009] | 0.690 [0.690] |
| produc | paneldx | 0.000 [0.000] | 0.009 [0.009] | 0.690 [0.690] |
| produc | adversarial | 0.000 [0.000] | 0.000 [0.000] | 0.001 [0.001] |
| sumhes | none | 0.000 [0.000] | 0.022 [0.022] | 0.607 [0.607] |
| sumhes | paneldx | 0.000 [0.000] | 0.022 [0.022] | 0.606 [0.606] |
| sumhes | adversarial | 0.000 [0.000] | 0.000 [0.000] | 0.000 [0.000] |
