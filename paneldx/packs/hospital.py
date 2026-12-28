"""Patients: demographics that cannot change, and events that cannot happen.

The scenarios are the ones record linkage already treats as implausible: a
patient re-admitted after death, two stays at once (Hagger-Johnson et al.
2015), a person whose date of birth or sex moves between records (Finney et
al. 2011). Under a
correct key they are rare data-entry errors; under a key that mixes two
patients they are what the mix-up looks like.
"""

from __future__ import annotations

from .rules import (
    CATEGORY,
    DATE,
    NUMBER,
    ROW,
    SEQUENCE,
    TIME,
    DeltaLimit,
    Invariant,
    Monotone,
    Ordering,
    Pack,
    Role,
)
from .sources import DEFINITIONAL, FINNEY_2011, HAGGER_JOHNSON_2015

ROLES = (
    Role(
        "birth_date",
        DATE,
        ("dob", "birth_date", "date_of_birth", "birthdate", "birth_dt", "dateofbirth", "bdate"),
        ("*_dob", "*_birth_date", "*_date_of_birth"),
        description="date of birth",
    ),
    Role(
        "sex",
        CATEGORY,
        ("sex", "gender", "sex_at_birth", "patient_sex", "gender_code", "sex_code"),
        canon=(("male", "m"), ("female", "f"), ("man", "m"), ("woman", "f")),
        description="recorded sex",
    ),
    Role(
        "death_date",
        DATE,
        ("dod", "death_date", "date_of_death", "deathdate", "death_dt", "deathtime"),
        description="date of death",
    ),
    Role(
        "age",
        NUMBER,
        ("age", "age_years", "age_at_visit", "age_at_admission", "patient_age", "current_age"),
        description="age in years at the observation",
    ),
    Role(
        "admission_date",
        DATE,
        (
            "admittime",
            "admission_date",
            "admit_date",
            "admission_time",
            "admitdate",
            "date_of_admission",
            "adm_date",
            "admission_dt",
            "admit_dt",
        ),
        description="start of a stay",
    ),
    Role(
        "discharge_date",
        DATE,
        (
            "dischtime",
            "discharge_date",
            "disch_date",
            "discharge_time",
            "dischargedate",
            "date_of_discharge",
            "discharge_dt",
            "disch_dt",
        ),
        description="end of a stay",
    ),
    Role(
        "event_date",
        DATE,
        (
            "visit_date",
            "encounter_date",
            "chartdate",
            "chart_date",
            "event_date",
            "service_date",
            "episode_date",
            "attendance_date",
            "consultation_date",
        ),
        description="date of a clinical event recorded on the row",
    ),
    Role(
        "visit_number",
        NUMBER,
        (
            "visit_number",
            "visit_no",
            "visit_num",
            "encounter_number",
            "admission_number",
            "admission_count",
            "n_admissions",
            "prior_admissions",
            "episode_number",
        ),
        description="running count of a patient's visits",
    ),
)

_DIED = "after the death date (re-admission after death, Hagger-Johnson et al. 2015)"

RULES = (
    Invariant(
        id="hospital.birth_date_invariant",
        description="one date of birth per patient",
        source=FINNEY_2011,
        role="birth_date",
    ),
    Invariant(
        id="hospital.sex_invariant",
        description="one recorded sex per patient",
        source=FINNEY_2011,
        role="sex",
    ),
    Invariant(
        id="hospital.death_date_invariant",
        description="one date of death per patient",
        source=HAGGER_JOHNSON_2015,
        role="death_date",
    ),
    Ordering(
        id="hospital.no_admission_after_death",
        description="no admission " + _DIED,
        source=HAGGER_JOHNSON_2015,
        earlier="admission_date",
        later="death_date",
        tolerance_days=1,
    ),
    Ordering(
        id="hospital.no_event_after_death",
        description="no clinical event " + _DIED,
        source=HAGGER_JOHNSON_2015,
        earlier="event_date",
        later="death_date",
        tolerance_days=1,
    ),
    Ordering(
        id="hospital.no_period_after_death",
        description="no observation period beginning " + _DIED,
        source=HAGGER_JOHNSON_2015,
        earlier=TIME,
        later="death_date",
        tolerance_days=1,
    ),
    Ordering(
        id="hospital.no_admission_before_birth",
        description="no admission before the date of birth",
        source=HAGGER_JOHNSON_2015,
        earlier="birth_date",
        later="admission_date",
        tolerance_days=1,
    ),
    Ordering(
        id="hospital.no_overlapping_stays",
        description="a stay does not begin before the previous one ended "
        "(simultaneous admission, Hagger-Johnson et al. 2015)",
        source=HAGGER_JOHNSON_2015,
        earlier="discharge_date",
        later="admission_date",
        scope=SEQUENCE,
        tolerance_days=1,
    ),
    Ordering(
        id="hospital.admission_before_discharge",
        description="admission is not after discharge within one record (data quality; "
        "says nothing about the key)",
        source=DEFINITIONAL,
        earlier="admission_date",
        later="discharge_date",
        scope=ROW,
    ),
    DeltaLimit(
        id="hospital.age_advances_with_time",
        description="age advances by one a year, within one year either way (rounding to "
        "completed years at both observations)",
        source=DEFINITIONAL,
        role="age",
        low=-1.0,
        high=1.0,
        expected_per_year=1.0,
    ),
    Monotone(
        id="hospital.visit_number_monotone",
        description="a patient's running visit count never falls",
        source=DEFINITIONAL,
        role="visit_number",
    ),
)

PACK = Pack(
    name="hospital",
    version="1",
    title="Hospital and patient panels",
    roles=ROLES,
    rules=RULES,
    signature=("birth_date", "death_date", "admission_date", "discharge_date", "sex"),
    min_signature=2,
    sources=(HAGGER_JOHNSON_2015, FINNEY_2011),
)
