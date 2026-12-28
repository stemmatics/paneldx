"""Students and employees: fixed facts of a person, and service that accrues.

A person has one birth year. An employee has one hire date and a student one
enrolment date for a spell - a re-hire or a re-enrolment legitimately changes
it, which is why the natural rate has to be measured before either can fail a
key. Tenure only accrues, and a grade level does not go down except by
demotion. Under a key that swaps two people across periods, all four break.
"""

from __future__ import annotations

from .rules import DATE, NUMBER, TIME, YEAR, Invariant, Monotone, Ordering, Pack, Role
from .sources import DEFINITIONAL

ROLES = (
    Role(
        "birth_year",
        YEAR,
        ("birth_year", "year_of_birth", "yob", "birthyear", "byear", "birth_yr"),
        description="year of birth",
    ),
    Role(
        "hire_date",
        DATE,
        ("hire_date", "date_of_hire", "hiredate", "date_hired", "start_date", "employment_start"),
        description="date the employee was hired",
    ),
    Role(
        "enrolment_date",
        DATE,
        (
            "enrolment_date",
            "enrollment_date",
            "enrol_date",
            "enroll_date",
            "matriculation_date",
            "entry_date",
        ),
        description="date the student enrolled",
    ),
    Role(
        "tenure",
        NUMBER,
        (
            "tenure",
            "tenure_years",
            "years_of_service",
            "service_years",
            "seniority",
            "tenure_months",
        ),
        description="accumulated length of service",
    ),
    Role(
        "grade_level",
        NUMBER,
        ("grade", "grade_level", "school_grade", "class_level", "year_level"),
        description="school grade",
    ),
)

RULES = (
    Invariant(
        id="education_hr.birth_year_invariant",
        description="one birth year per person",
        source=DEFINITIONAL,
        role="birth_year",
    ),
    Invariant(
        id="education_hr.hire_date_invariant",
        description="one hire date per employee (a re-hire legitimately breaks this)",
        source=DEFINITIONAL,
        role="hire_date",
    ),
    Invariant(
        id="education_hr.enrolment_date_invariant",
        description="one enrolment date per student (a re-enrolment legitimately breaks this)",
        source=DEFINITIONAL,
        role="enrolment_date",
    ),
    Monotone(
        id="education_hr.tenure_monotone",
        description="tenure never falls",
        source=DEFINITIONAL,
        role="tenure",
    ),
    Monotone(
        id="education_hr.grade_monotone",
        description="grade level never falls (demotion is rare)",
        source=DEFINITIONAL,
        role="grade_level",
    ),
    Ordering(
        id="education_hr.no_period_before_hire",
        description="no observation period ends before the hire date",
        source=DEFINITIONAL,
        earlier="hire_date",
        later=TIME,
    ),
    Ordering(
        id="education_hr.born_before_hire",
        description="born before hired",
        source=DEFINITIONAL,
        earlier="birth_year",
        later="hire_date",
    ),
)

PACK = Pack(
    name="education_hr",
    version="1",
    title="Education and workforce panels",
    roles=ROLES,
    rules=RULES,
    signature=("birth_year", "hire_date", "enrolment_date", "tenure", "grade_level"),
    min_signature=2,
)
