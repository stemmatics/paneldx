# Transition experiment, protocol 3.26.0: `transition-3.26.0`

| gate | measured | |
|---|---|---|
| 1 no false fail on clean-key controls | 0 of 140 controls at or over a 0.1 rise; worst gasoline panel_attrition +0.029; 0 unmeasured | pass |
| 2 false-positive transitions <= 5% on clean | clean files call 4.3% to 34.6% of transitions wrong (median 18.2%); 30 of 35 panel-seeds over 5% | **FAIL** |
| 3 monotone in damage | beijing_air_quality: 0.345 -> 0.583; electricity_load: 0.182 -> 0.255 -> 0.319 -> 0.513; emplUK: 0.085 -> 0.163 -> 0.248 -> 0.503; gasoline: 0.063 -> 0.191 -> 0.469; grunfeld: 0.239 -> 0.504; online_retail_ii: 0.244 -> 0.259 -> 0.271 -> 0.292; produc: 0.044 -> 0.122 -> 0.220 -> 0.513 | pass |
| 4 both customer panels separate 0.2 (NON-NEGOTIABLE) | online_retail_ii @0.2: min 0.264 vs clean max 0.247; electricity_load @0.2: min 0.318 vs clean max 0.183 | pass |
| 5 a customer panel separates 0.1 | online_retail_ii @0.1: min 0.258 vs clean max 0.247; electricity_load @0.1: min 0.250 vs clean max 0.183 | pass |
| 6 AUROC >= 0.75 at 0.2 on both customer panels | online_retail_ii: 0.617 to 0.650 over 5 seeds; electricity_load: 0.899 to 0.914 over 5 seeds | **FAIL** |
| 7 everything unmeasurable counted | 38,455 unmeasurable transitions across 80 cases; 25 cases where the corruption moved nothing; 0 cases with no fit | pass |
| 8 no threshold moved after results | none moved | pass |

**GATES FAIL.**

## Estimated share by panel and level (median over seeds, scorable cases)

| panel | 0.0 | 0.1 | 0.2 | 0.5 |
|---|---|---|---|---|
| beijing_air_quality | 0.345 | - | - | 0.583 |
| electricity_load | 0.182 | 0.255 | 0.319 | 0.513 |
| emplUK | 0.085 | 0.163 | 0.248 | 0.503 |
| gasoline | 0.063 | - | 0.191 | 0.469 |
| grunfeld | 0.239 | - | - | 0.504 |
| online_retail_ii | 0.244 | 0.259 | 0.271 | 0.292 |
| produc | 0.044 | 0.122 | 0.220 | 0.513 |

## AUROC by panel and level (median over seeds)

| panel | 0.0 | 0.1 | 0.2 | 0.5 |
|---|---|---|---|---|
| beijing_air_quality | - | - | - | 0.863 |
| electricity_load | - | 0.912 | 0.909 | 0.906 |
| emplUK | - | 0.969 | 0.964 | 0.967 |
| gasoline | - | - | 0.981 | 0.983 |
| grunfeld | - | - | - | 0.912 |
| online_retail_ii | - | 0.629 | 0.647 | 0.625 |
| produc | - | 0.982 | 0.986 | 0.981 |
