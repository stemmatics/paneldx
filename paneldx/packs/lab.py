"""Laboratory results: delta checks, the oldest specimen mix-up detector.

A delta check compares a patient's result with the previous one and flags a
change larger than biology allows (Nosanchuk and Gottmann 1974, Ladenson 1975;
multivariate form, Iizuka et al. 1982). It was built to catch exactly what a
wrong entity key does - one patient's value filed under another - so it ports
to panels directly.

The limits are the published 5th and 95th percentiles of the relative change
between consecutive inpatient results within one year (Castro-Castro and
Sanchez-Navarro 2021, Tables 1 and 2). Relative limits need no units. By
construction 10% of consecutive results break them on the source population,
so that is each rule's expected rate and the warning line sits at twice it.
Ovens and Naugler (2012) found single-analyte delta checks insensitive to an
individual mix-up except for creatinine; a panel-level rate is a different
question - how much more often the limits break under this key than they should
- but the warning is there to be read with that in mind.

Wide panels only: one column per analyte. A long table (analyte, value) has to
be pivoted first.
"""

from __future__ import annotations

from .rules import NUMBER, DeltaLimit, Pack, Role
from .sources import CASTRO_CASTRO_2021, IIZUKA_1982, LADENSON_1975, NOSANCHUK_1974, OVENS_2012

# role, extra column names, p5 and p95 of the relative change (Castro-Castro and
# Sanchez-Navarro 2021, Tables 1-2), as fractions. Version 2 dropped the one- and
# two-letter names (ca, cr, k, na, hb) from automatic matching: the domain-packs
# development run matched a capital-stock column `k` to potassium. Such columns
# can still be mapped with --pack-map.
_LIMITS: tuple[tuple[str, tuple[str, ...], float, float], ...] = (
    ("alt", ("alat", "sgpt", "alanine_aminotransferase"), -0.57, 1.09),
    ("albumin", ("alb", "serum_albumin"), -0.17, 0.21),
    ("alp", ("alkaline_phosphatase", "alk_phos"), -0.39, 0.38),
    ("ast", ("asat", "sgot", "aspartate_aminotransferase"), -0.54, 1.44),
    ("bilirubin", ("total_bilirubin", "tbil", "bili", "bilirubin_total"), -0.46, 1.01),
    ("calcium", ("serum_calcium", "total_calcium"), -0.10, 0.10),
    ("creatinine", ("creat", "scr", "crea", "serum_creatinine"), -0.25, 0.40),
    ("glucose", ("glu", "blood_glucose", "serum_glucose"), -0.37, 0.68),
    ("ggt", ("gamma_gt", "ggtp", "gamma_glutamyltransferase"), -0.58, 0.62),
    ("potassium", ("serum_potassium",), -0.19, 0.22),
    ("sodium", ("serum_sodium",), -0.04, 0.04),
    ("urea", ("bun", "blood_urea_nitrogen", "urea_nitrogen"), -0.44, 0.77),
    ("rbc", ("erythrocytes", "red_blood_cells", "red_cell_count"), -0.18, 0.20),
    ("hemoglobin", ("haemoglobin", "hgb"), -0.18, 0.20),
    ("hematocrit", ("haematocrit", "hct", "pcv"), -0.18, 0.20),
    ("mcv", ("mean_corpuscular_volume", "mean_cell_volume"), -0.04, 0.04),
    ("wbc", ("leukocytes", "leucocytes", "white_blood_cells", "white_cell_count"), -0.43, 0.77),
    ("platelets", ("plt", "platelet_count", "thrombocytes"), -0.43, 0.60),
)

ROLES = tuple(
    Role(name, NUMBER, (name, *names), description=f"{name} result")
    for name, names, _, _ in _LIMITS
)

RULES = tuple(
    DeltaLimit(
        id=f"lab.{name}_delta",
        description=f"{name}: consecutive results within a year change by "
        f"{low:+.0%} to {high:+.0%}",
        source=CASTRO_CASTRO_2021,
        expected_rate=0.10,
        role=name,
        low=low,
        high=high,
        relative=True,
        window_days=365,
    )
    for name, _, low, high in _LIMITS
)

PACK = Pack(
    name="lab",
    version="2",
    title="Laboratory result panels (delta checks)",
    roles=ROLES,
    rules=RULES,
    signature=tuple(name for name, _, _, _ in _LIMITS),
    min_signature=3,
    sources=(CASTRO_CASTRO_2021, NOSANCHUK_1974, LADENSON_1975, IIZUKA_1982, OVENS_2012),
)
