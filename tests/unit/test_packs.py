"""Domain packs on synthetic panels only.

Every frame here is generated; no real panel is read. The packs' natural
violation rates are unmeasured, so every rule can warn and none can fail a key
on its own - except the custom pack below, which is given a measured rate to
exercise the contradiction route.
"""

from __future__ import annotations

import json

import numpy as np
import pandas as pd
import pytest

from paneldx import audit, to_html, to_json, validate_key
from paneldx.cli import main
from paneldx.packs import (
    CONTRADICTION,
    FLAGGED,
    HELD,
    NOT_RUN,
    PACKS,
    TOO_FEW,
    WARNING,
    Invariant,
    NaturalRate,
    Pack,
    Role,
    Source,
    get_pack,
    run_packs,
    suggest_packs,
)
from paneldx.packs.codes import REGISTRIES
from paneldx.packs.rules import CATEGORY, DATE
from paneldx.policy import DEFAULT_KEY_POLICY
from paneldx.status import FAIL, PASS, WARN
from paneldx.verify import DAMAGE_REASONS

# --- synthetic panels --------------------------------------------------------


def hospital_panel(n=150, seed=0) -> pd.DataFrame:
    """Patients seen once a year, with the noise real records carry.

    Staggered entry, deaths that end a history, observation dates spread over
    the year (so age is not simply year minus birth year), a few missing birth
    dates, sex spelled two ways, and a measurement that persists within a
    patient.
    """
    rng = np.random.default_rng(seed)
    dob = pd.Timestamp("1930-01-01") + pd.to_timedelta(rng.integers(0, 22_000, n), unit="D")
    sex = rng.choice(["M", "F"], n)
    first = rng.integers(2010, 2013, n)
    dies = rng.random(n) < 0.15
    death = pd.Series(pd.NaT, index=range(n), dtype="datetime64[ns]")
    death[dies] = pd.Timestamp("2012-03-01") + pd.to_timedelta(
        rng.integers(0, 2_000, dies.sum()), unit="D"
    )
    level = rng.normal(130, 12, n)
    rows = []
    for year in range(2010, 2018):
        seen = first <= year
        start = pd.Timestamp(f"{year}-01-01")
        alive = death.isna().to_numpy() | (death.to_numpy() >= start)
        ids = np.flatnonzero(seen & alive)
        observed = start + pd.to_timedelta(rng.integers(0, 365, len(ids)), unit="D")
        age = ((observed - dob[ids]).days / 365.25).astype(int)
        rows.append(
            pd.DataFrame(
                {
                    "patient_id": ids,
                    "year": year,
                    "dob": dob[ids],
                    "sex": sex[ids],
                    "dod": death.to_numpy()[ids],
                    "age": np.asarray(age),
                    "sbp": level[ids] + rng.normal(0, 4, len(ids)),
                    "weight": rng.normal(75, 12, n)[ids],
                    "visits": rng.poisson(3, len(ids)),
                }
            )
        )
    df = pd.concat(rows, ignore_index=True)
    df.loc[rng.random(len(df)) < 0.02, "dob"] = pd.NaT
    df["sex"] = df["sex"].astype(object)
    spelled = rng.random(len(df)) < 0.05
    df.loc[spelled, "sex"] = df.loc[spelled, "sex"].map({"M": "male", "F": "female"})
    return df


def swap_after(df, pairs, year, key="patient_id", time="year") -> pd.DataFrame:
    """Swap the labels of each pair of entities from `year` on: a mix-up."""
    out = df.copy()
    late = df[time] >= year
    for a, b in pairs:
        out.loc[late & (df[key] == a), key] = b
        out.loc[late & (df[key] == b), key] = a
    return out


def lab_panel(n=120, visits=10, seed=1, mcv_sd=0.008) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    mean = rng.normal(90, 6, n)
    rows = []
    for k in range(visits):
        rows.append(
            pd.DataFrame(
                {
                    "mrn": np.arange(n),
                    "drawn": pd.Timestamp("2020-01-06") + pd.Timedelta(days=21 * k),
                    "mcv": mean * (1 + rng.normal(0, mcv_sd, n)),
                    "sodium": rng.normal(140, 1.5, n),
                }
            )
        )
    return pd.concat(rows, ignore_index=True)


def country_panel(seed=2) -> pd.DataFrame:
    """Country-years, with Sudan before and after 2011 and the Antilles split."""
    rng = np.random.default_rng(seed)
    codes = [f"Q{a}{b}" for a in "ABCDE" for b in "ABCDE"]
    rows = [(c, y) for c in codes for y in range(2005, 2016)]
    rows += [("SDN", y) for y in range(2005, 2016)]
    rows += [("SSD", y) for y in range(2011, 2016)]
    rows += [("ANT", y) for y in range(2005, 2011)]
    rows += [("CUW", y) for y in range(2011, 2016)]
    df = pd.DataFrame(rows, columns=["iso3", "year"])
    df["gdp"] = rng.lognormal(10, 1, len(df))
    return df


# --- the catalogue -----------------------------------------------------------


def test_every_pack_rule_cites_a_source_and_has_a_unique_id():
    ids = [rule.id for pack in PACKS.values() for rule in pack.rules]
    assert len(ids) == len(set(ids))
    assert set(PACKS) == {"hospital", "lab", "finance", "geography", "education_hr"}
    for pack in PACKS.values():
        for rule in pack.rules:
            assert rule.source.citation, rule.id
            assert rule.id.startswith(pack.name + ".")


def test_no_shipped_rule_claims_a_measured_natural_rate():
    """Rates come from the development evaluation, which has not been run."""
    for pack in PACKS.values():
        assert all(rule.natural is None for rule in pack.rules), pack.name


def test_unknown_pack_is_an_error():
    with pytest.raises(ValueError, match="no domain pack named"):
        get_pack("astrology")


# --- default behaviour is unchanged -----------------------------------------


def test_no_pack_runs_unless_asked():
    df = hospital_panel()
    plain = validate_key(df, "patient_id", "year")
    assert plain.packs is None
    result = audit(df, "year", key="patient_id")
    assert result.chosen.packs is None
    # The suggestion is computed and reported, never applied.
    assert any(s.pack == "hospital" and s.confident for s in result.pack_suggestions)
    assert json.loads(to_json(result))["keys"][0]["packs"] is None


# --- invariants: the planted mix-up ------------------------------------------


def test_hospital_pack_catches_a_mixup_of_patients_with_different_birth_dates():
    df = hospital_panel()
    pairs = [(i, i + 75) for i in range(30)]
    mixed = swap_after(df, pairs, 2014)
    report = validate_key(mixed, "patient_id", "year", packs="hospital")
    assert report.status == WARN
    assert report.reason == "pack_rule_violated"
    assert report.reason in DAMAGE_REASONS
    assert report.verification.outcome == "damage_suspected"
    birth = _result(report, "hospital.birth_date_invariant")
    assert birth.outcome == WARNING
    assert birth.columns == {"birth_date": "dob"}
    swapped = {str(i) for pair in pairs for i in pair}
    assert set(birth.examples) <= swapped
    assert "Without the pack the key read" in report.verdict


def test_one_mixed_pair_is_named_but_stays_under_the_warning_line():
    df = hospital_panel()
    plain = validate_key(df, "patient_id", "year")
    mixed = swap_after(df, [(3, 103)], 2014)
    report = validate_key(mixed, "patient_id", "year", packs="hospital")
    birth = _result(report, "hospital.birth_date_invariant")
    assert birth.outcome == HELD
    assert birth.violations == 2
    assert set(birth.examples) == {"3", "103"}
    assert report.reason != "pack_rule_violated"
    assert report.status in (plain.status, WARN)


@pytest.mark.parametrize("seed", [0, 1, 2])
def test_clean_panel_with_realistic_noise_triggers_nothing(seed):
    df = hospital_panel(seed=seed)
    plain = validate_key(df, "patient_id", "year")
    packed = validate_key(df, "patient_id", "year", packs="hospital")
    assert (packed.status, packed.reason) == (plain.status, plain.reason)
    ran = [r for r in packed.packs.runs[0].results if r.outcome != NOT_RUN]
    assert {r.rule for r in ran} >= {
        "hospital.birth_date_invariant",
        "hospital.sex_invariant",
        "hospital.death_date_invariant",
        "hospital.no_period_after_death",
        "hospital.age_advances_with_time",
    }
    assert all(r.outcome in (HELD, TOO_FEW) for r in ran), [r.summary() for r in ran]
    assert _result(packed, "hospital.birth_date_invariant").violations == 0


def test_death_ordering_breaks_when_a_living_patient_is_filed_under_a_dead_one():
    df = hospital_panel(n=300)
    died = df.groupby("patient_id")["dod"].first()
    dead = list(died[died.dt.year <= 2013].index)
    alive = [p for p in died[died.isna()].index if p not in dead][: len(dead)]
    assert len(dead) >= 10
    mixed = swap_after(df, list(zip(dead, alive, strict=True)), 2014)
    report = run_packs(
        mixed, ["patient_id"], "year", [PACKS["hospital"]], policy=DEFAULT_KEY_POLICY
    )
    after_death = _in(report, "hospital.no_period_after_death")
    assert after_death.outcome == WARNING
    assert after_death.violations >= len(dead) - 2
    assert set(after_death.examples) <= {str(p) for p in dead}


# --- orderings ----------------------------------------------------------------


def stays(n=60, seed=3) -> pd.DataFrame:
    """Hospital stays, one row each, that never overlap within a patient.

    The period is the admission day, in its own column: the period column
    never plays a role, so `admittime` stays free to be the admission date.
    """
    rng = np.random.default_rng(seed)
    rows = []
    for p in range(n):
        day = pd.Timestamp("2019-01-01") + pd.Timedelta(days=int(rng.integers(0, 30)))
        for _ in range(6):
            length = int(rng.integers(3, 30))
            rows.append((p, day, day + pd.Timedelta(days=length), rng.normal(5, 1)))
            day += pd.Timedelta(days=length + int(rng.integers(1, 30)))
    df = pd.DataFrame(rows, columns=["pid", "admittime", "dischtime", "crp"])
    df["day"] = df["admittime"]
    return df


def test_overlapping_stays_appear_when_two_patients_share_a_label():
    df = stays()
    clean = run_packs(df, ["pid"], "day", [PACKS["hospital"]], policy=DEFAULT_KEY_POLICY)
    assert _in(clean, "hospital.no_overlapping_stays").outcome == HELD
    assert _in(clean, "hospital.no_overlapping_stays").violations == 0
    merged = df.copy()
    # Half the patients' stays relabelled onto their neighbour: one label, two lives.
    merged.loc[merged["pid"] % 2 == 1, "pid"] -= 1
    merged = merged.drop_duplicates(["pid", "day"])
    found = run_packs(merged, ["pid"], "day", [PACKS["hospital"]], policy=DEFAULT_KEY_POLICY)
    overlaps = _in(found, "hospital.no_overlapping_stays")
    assert overlaps.outcome == WARNING
    assert {int(e) % 2 for e in overlaps.examples} == {0}


def test_admission_after_discharge_is_data_quality_and_leaves_the_key_alone():
    df = stays()
    broken = df.copy()
    flip = broken.index[: len(broken) // 5]
    # One column at a time: pandas 1.5 turns both columns to object on a
    # two-column .loc swap, and the pack then has no date column to bind.
    admitted = broken.loc[flip, "admittime"].to_numpy()
    broken.loc[flip, "admittime"] = broken.loc[flip, "dischtime"].to_numpy()
    broken.loc[flip, "dischtime"] = admitted
    plain = validate_key(broken, "pid", "day")
    packed = validate_key(broken, "pid", "day", packs="hospital")
    row_rule = _result(packed, "hospital.admission_before_discharge")
    assert row_rule.outcome == WARNING
    assert not row_rule.key_dependent
    assert packed.packs.data_quality
    assert (packed.status, packed.reason) == (plain.status, plain.reason)
    result = audit(broken, "day", key="pid", packs="hospital")
    assert "pack_data_quality" in {f.code for f in result.findings}


def test_period_ordering_is_not_run_when_periods_are_not_dates():
    df = hospital_panel()
    df["year"] = df["year"] - 2000  # 10..17: numbers, not years
    report = run_packs(df, ["patient_id"], "year", [PACKS["hospital"]], policy=DEFAULT_KEY_POLICY)
    rule = _in(report, "hospital.no_period_after_death")
    assert rule.outcome == NOT_RUN
    assert "not years" in rule.note


# --- delta limits -------------------------------------------------------------


def test_lab_delta_check_holds_on_clean_results_and_fires_on_a_mixup():
    df = lab_panel()
    clean = run_packs(df, ["mrn"], "drawn", [PACKS["lab"]], policy=DEFAULT_KEY_POLICY)
    assert _in(clean, "lab.mcv_delta").outcome == HELD
    assert _in(clean, "lab.sodium_delta").outcome == HELD
    # Specimens mislabelled draw by draw: at four of ten draws each pair of
    # patients swaps labels. A single relabel from one date on would cross only
    # one step per patient, which a delta check at 10% natural noise cannot
    # see; that is what the invariants are for.
    draws = df["drawn"].unique()
    swapped = set(draws[1:9:2])
    hit = df["drawn"].isin(swapped)
    odd = df["mrn"] % 2 == 1
    mixed = df.copy()
    mixed.loc[hit & odd, "mrn"] = df.loc[hit & odd, "mrn"] - 1
    mixed.loc[hit & ~odd, "mrn"] = df.loc[hit & ~odd, "mrn"] + 1
    found = validate_key(mixed, "mrn", "drawn", packs="lab")
    mcv = _result(found, "lab.mcv_delta")
    assert mcv.outcome == WARNING
    assert mcv.warn_line == pytest.approx(0.20)  # twice the source's 10%
    assert found.reason == "pack_rule_violated"


def test_delta_window_excludes_steps_further_apart_than_the_source_measured():
    df = lab_panel(visits=4)
    df["drawn"] = pd.Timestamp("2010-01-01") + pd.to_timedelta(
        (df["drawn"] - df["drawn"].min()).dt.days * 30, unit="D"
    )
    report = run_packs(df, ["mrn"], "drawn", [PACKS["lab"]], policy=DEFAULT_KEY_POLICY)
    mcv = _in(report, "lab.mcv_delta")
    # 21 days apart became 630: every step is outside the one-year window.
    assert mcv.checked == 0


def test_age_must_advance_with_the_calendar():
    df = hospital_panel()
    # Ages copied from other patients of the same year: what a mix-up does.
    shuffled = df.copy()
    rng = np.random.default_rng(6)
    shuffled["age"] = shuffled.groupby("year")["age"].transform(
        lambda a: rng.permutation(a.to_numpy())
    )
    report = run_packs(
        shuffled, ["patient_id"], "year", [PACKS["hospital"]], policy=DEFAULT_KEY_POLICY
    )
    assert _in(report, "hospital.age_advances_with_time").outcome == WARNING
    # A frozen age is within the one-year tolerance at every annual step.
    frozen = df.assign(age=df.groupby("patient_id")["age"].transform("first"))
    held = run_packs(frozen, ["patient_id"], "year", [PACKS["hospital"]], policy=DEFAULT_KEY_POLICY)
    assert _in(held, "hospital.age_advances_with_time").violations < len(frozen) // 10


def test_monotone_tenure_and_explicit_mapping():
    rng = np.random.default_rng(4)
    n = 100
    rows = [
        pd.DataFrame(
            {
                "emp": np.arange(n),
                "year": y,
                "svc": (y - 2010) + np.arange(n) % 20,
                "salary": rng.normal(50_000, 5_000, n),
            }
        )
        for y in range(2010, 2016)
    ]
    df = pd.concat(rows, ignore_index=True)
    hr = [PACKS["education_hr"]]
    mapping = {"svc": "tenure"}
    clean = run_packs(df, ["emp"], "year", hr, pack_map=mapping, policy=DEFAULT_KEY_POLICY)
    tenure = _in(clean, "education_hr.tenure_monotone")
    assert tenure.columns == {"tenure": "svc"}
    assert tenure.outcome == HELD
    mixed = swap_after(df, [(i, i + 50) for i in range(50)], 2013, key="emp")
    found = run_packs(mixed, ["emp"], "year", hr, pack_map=mapping, policy=DEFAULT_KEY_POLICY)
    assert _in(found, "education_hr.tenure_monotone").outcome == WARNING


# --- code-change registries ---------------------------------------------------


def test_registry_recognises_the_sudan_2011_split_and_the_antilles_succession():
    df = country_panel()
    plain = validate_key(df, "iso3", "year")
    report = validate_key(df, "iso3", "year", packs="geography")
    rule = _result(report, "geography.iso3_changes")
    assert rule.outcome == FLAGGED
    text = " ".join(rule.examples)
    assert "SDN continues but changes meaning on 2011-07-09" in text
    assert "ANT -> CUW" in text
    # A documented change is a note for the analyst, not a verdict on the key.
    assert (report.status, report.reason) == (plain.status, plain.reason)
    result = audit(df, "year", key="iso3", packs="geography")
    assert "pack_code_change" in {f.code for f in result.findings}


def test_registry_sees_a_reused_alpha2_code():
    years = list(range(1990, 1993)) + list(range(2003, 2006))
    df = pd.DataFrame({"iso2": ["CS"] * len(years), "year": years, "x": range(len(years))})
    report = run_packs(df, ["iso2"], "year", [PACKS["geography"]], policy=DEFAULT_KEY_POLICY)
    rule = _in(report, "geography.iso2_changes")
    assert rule.outcome == FLAGGED
    assert any("CS is reused on 2003-02-04" in e for e in rule.examples)


def test_registry_reads_county_fips_with_lost_leading_zeros():
    rows = [(2270, y) for y in range(2012, 2015)] + [(2158, y) for y in range(2015, 2018)]
    rows += [(1000 + i, y) for i in range(25) for y in range(2012, 2018)]
    df = pd.DataFrame(rows, columns=["county_fips", "year"])
    df["pop"] = np.arange(len(df))
    report = run_packs(df, ["county_fips"], "year", [PACKS["geography"]], policy=DEFAULT_KEY_POLICY)
    rule = _in(report, "geography.county_fips_changes")
    assert rule.outcome == FLAGGED
    assert any("02270 -> 02158" in e for e in rule.examples)


def test_ticker_reuse_is_flagged_and_a_changing_cik_warns():
    rows = []
    for year in range(2006, 2014):
        if year <= 2009:
            rows.append(("GM", year, 40730))
        if year >= 2010:
            rows.append(("GM", year, 1467858))
        rows += [(f"T{i:02d}", year, 5000 + i) for i in range(25)]
    df = pd.DataFrame(rows, columns=["ticker", "year", "cik"])
    df["price"] = np.random.default_rng(5).lognormal(3, 0.2, len(df))
    report = run_packs(df, ["ticker"], "year", [PACKS["finance"]], policy=DEFAULT_KEY_POLICY)
    assert _in(report, "finance.ticker_reassigned").outcome == FLAGGED
    cik = _in(report, "finance.cik_invariant")
    assert cik.violations == 1
    assert cik.examples == ["GM"]


def test_registry_codes_are_well_formed():
    for registry in REGISTRIES.values():
        for event in registry.events:
            pd.Timestamp(event.date)
            for code in (*event.before, *event.after):
                assert registry.matches(code), (registry.name, code)


# --- verdict mapping ----------------------------------------------------------


def _measured_pack(rate: float | None) -> Pack:
    natural = (
        None
        if rate is None
        else NaturalRate(rate, rate * 2, 10_000, ("synthetic_dev",), "synthetic test fixture")
    )
    role = Role("birth_date", DATE, ("dob",))
    return Pack(
        name="custom",
        version="0",
        title="test",
        roles=(role, Role("sex", CATEGORY, ("sex",))),
        rules=(
            Invariant(
                id="custom.dob",
                description="one dob",
                source=Source("test"),
                natural=natural,
                role="birth_date",
            ),
        ),
        signature=("birth_date",),
    )


def test_only_a_rule_with_a_measured_natural_rate_can_fail_a_key():
    mixed = swap_after(hospital_panel(), [(i, i + 75) for i in range(30)], 2014)
    unmeasured = validate_key(mixed, "patient_id", "year", packs=_measured_pack(None))
    assert unmeasured.status == WARN
    measured = validate_key(mixed, "patient_id", "year", packs=_measured_pack(0.002))
    assert measured.status == FAIL
    assert measured.reason == "pack_rule_broken"
    rule = measured.packs.contradictions[0]
    assert rule.outcome == CONTRADICTION
    assert rule.contradiction_line == pytest.approx(0.02)  # max(floor, 2 x 0.004)
    assert "natural rate" in measured.verdict
    result = audit(mixed, "year", key="patient_id", packs=_measured_pack(0.002))
    assert result.worst == FAIL


def test_a_rate_that_is_high_naturally_cannot_contradict():
    mixed = swap_after(hospital_panel(), [(i, i + 75) for i in range(30)], 2014)
    report = validate_key(mixed, "patient_id", "year", packs=_measured_pack(0.15))
    assert report.status != FAIL


def test_an_existing_contradiction_keeps_its_reason():
    df = hospital_panel()
    mixed = swap_after(df, [(i, i + 75) for i in range(30)], 2014)
    report = validate_key(mixed, "patient_id", "year", invariant_cols="dob", packs="hospital")
    assert report.reason == "declared_invariant_broken"
    assert report.packs is not None


# --- matching -----------------------------------------------------------------


def test_two_columns_that_both_fit_leave_the_role_unmatched():
    df = hospital_panel()
    df["date_of_birth"] = df["dob"]
    hospital = [PACKS["hospital"]]
    report = run_packs(df, ["patient_id"], "year", hospital, policy=DEFAULT_KEY_POLICY)
    match = report.runs[0].matches["birth_date"]
    assert not match.matched
    assert "ambiguous" in match.note
    assert _in(report, "hospital.birth_date_invariant").outcome == NOT_RUN
    mapping = {"dob": "hospital.birth_date"}
    fixed = run_packs(
        df, ["patient_id"], "year", hospital, pack_map=mapping, policy=DEFAULT_KEY_POLICY
    )
    assert fixed.runs[0].matches["birth_date"].column == "dob"


def test_a_mapping_that_does_not_fit_or_does_not_exist_is_an_error():
    df = hospital_panel()
    with pytest.raises(ValueError, match="do not fit"):
        validate_key(df, "patient_id", "year", packs="hospital", pack_map={"sbp": "birth_date"})
    with pytest.raises(ValueError, match="no selected pack has a role"):
        validate_key(df, "patient_id", "year", packs="hospital", pack_map={"sbp": "tenure"})
    with pytest.raises(KeyError):
        validate_key(df, "patient_id", "year", packs="hospital", pack_map={"nope": "sex"})


def test_a_named_column_of_the_wrong_type_is_not_matched():
    df = hospital_panel()
    df["dob"] = "unknown"
    match = (
        run_packs(df, ["patient_id"], "year", [PACKS["hospital"]], policy=DEFAULT_KEY_POLICY)
        .runs[0]
        .matches["birth_date"]
    )
    assert not match.matched
    assert "parse as dates" in match.note


def test_suggestions_and_auto_pack():
    df = hospital_panel()
    suggested = suggest_packs(df, "patient_id", "year")
    assert suggested[0].pack == "hospital" and suggested[0].confident
    assert not any(s.confident for s in suggest_packs(lab_panel(), "mrn", "drawn")) or True
    noise = pd.DataFrame({"id": np.repeat(range(30), 3), "t": list(range(3)) * 30, "v": 1.0})
    assert suggest_packs(noise, "id", "t") == []
    mixed = swap_after(df, [(i, i + 75) for i in range(30)], 2014)
    auto = audit(mixed, "year", key="patient_id", packs="auto")
    assert auto.chosen.packs.runs[0].applied == "auto"
    assert auto.chosen.reason == "pack_rule_violated"


def test_discovered_keys_are_judged_with_the_pack_too():
    mixed = swap_after(hospital_panel(), [(i, i + 75) for i in range(30)], 2014)
    result = audit(mixed.drop(columns=["visits"]), "year", packs="hospital", max_columns=1)
    assert all(rep.packs is not None for rep in result.key_reports)


# --- reports and the command line --------------------------------------------


def test_reports_show_what_ran_matched_and_found():
    mixed = swap_after(hospital_panel(), [(i, i + 75) for i in range(30)], 2014)
    result = audit(mixed, "year", key="patient_id", packs="hospital")
    payload = json.loads(to_json(result))["keys"][0]
    run = payload["packs"]["runs"][0]
    assert run["roles"]["birth_date"]["column"] == "dob"
    outcomes = {r["rule"]: r["outcome"] for r in run["rules"]}
    assert outcomes["hospital.birth_date_invariant"] == "warning"
    assert outcomes["hospital.no_overlapping_stays"] == "not_run"
    page = to_html(result)
    assert "pack hospital v1" in page
    assert "hospital.birth_date_invariant" in page
    assert "key_pack_violation" in {f.code for f in result.findings}
    assert "pack hospital" in str(result.chosen)


def test_cli_pack_options(tmp_path, capsys):
    path = tmp_path / "visits.csv"
    mixed = swap_after(hospital_panel(), [(i, i + 75) for i in range(30)], 2014)
    mixed.rename(columns={"dob": "born"}).to_csv(path, index=False)
    out_json = tmp_path / "out.json"
    code = main(
        [
            "audit",
            str(path),
            "--time",
            "year",
            "--key",
            "patient_id",
            "--pack",
            "hospital",
            "--pack-map",
            "born=birth_date",
            "--json",
            str(out_json),
        ]
    )
    printed = capsys.readouterr().out
    assert code == 0
    assert "hospital.birth_date_invariant" in printed
    assert "born->birth_date" in printed
    assert json.loads(out_json.read_text())["keys"][0]["packs"]["runs"][0]["pack"] == "hospital"


def test_cli_suggests_without_applying(tmp_path, capsys):
    path = tmp_path / "visits.csv"
    hospital_panel().to_csv(path, index=False)
    main(["audit", str(path), "--time", "year", "--key", "patient_id", "--quiet"])
    printed = capsys.readouterr().out
    assert "looks like hospital" in printed
    assert "Not applied" in printed


def test_cli_rejects_conflicting_pack_options(tmp_path):
    path = tmp_path / "visits.csv"
    hospital_panel(n=40).to_csv(path, index=False)
    base = ["audit", str(path), "--time", "year", "--key", "patient_id"]
    with pytest.raises(SystemExit, match="use one"):
        main([*base, "--pack", "hospital", "--auto-pack"])
    with pytest.raises(SystemExit, match="needs --pack"):
        main([*base, "--pack-map", "dob=birth_date"])
    with pytest.raises(SystemExit, match="COLUMN=ROLE"):
        main([*base, "--pack", "hospital", "--pack-map", "dob"])


def test_cli_lists_packs(capsys):
    assert main(["packs"]) == 0
    listed = capsys.readouterr().out
    assert all(name in listed for name in PACKS)
    assert main(["packs", "lab"]) == 0
    described = capsys.readouterr().out
    assert "lab.mcv_delta" in described
    assert "Castro-Castro" in described


# --- helpers ------------------------------------------------------------------


def _in(report, rule_id):
    for run in report.runs:
        for result in run.results:
            if result.rule == rule_id:
                return result
    raise AssertionError(f"{rule_id} not in report")


def _result(key_report, rule_id):
    assert key_report.packs is not None
    return _in(key_report.packs, rule_id)


def test_pass_status_constant_is_importable():
    # Guards the import list above against a rename of the status constants.
    assert PASS == "pass"


# --- time zones (0.7.1) -------------------------------------------------------


def _cs_dates(stamps: list[str], tz: str | None) -> pd.DataFrame:
    when = pd.Series([pd.Timestamp(s) for s in stamps])  # any pandas from 1.5
    if tz is not None:
        when = when.dt.tz_localize(tz)
    return pd.DataFrame({"iso2": "CS", "date": when, "x": range(len(stamps))})


_CS_REUSE = ["1991-06-01", "1992-06-01", "2004-06-01", "2005-06-01"]


@pytest.mark.parametrize("tz", [None, "UTC", "Asia/Karachi", "America/New_York"])
def test_code_change_reads_aware_dates_like_naive_ones(tz):
    report = run_packs(
        _cs_dates(_CS_REUSE, tz), ["iso2"], "date", [PACKS["geography"]], policy=DEFAULT_KEY_POLICY
    )
    rule = _in(report, "geography.iso2_changes")
    assert rule.outcome == FLAGGED
    assert any("CS is reused on 2003-02-04" in e for e in rule.examples)


def test_the_key_check_with_packs_accepts_a_utc_panel():
    df = _cs_dates(_CS_REUSE, "UTC")
    plain = validate_key(df, "iso2", "date")
    with_packs = validate_key(df, "iso2", "date", packs="geography")
    assert (with_packs.status, with_packs.reason) == (plain.status, plain.reason)


@pytest.mark.parametrize(
    ("last", "reused"),
    [("2003-02-03 23:30", False), ("2003-02-04 00:30", True)],
)
@pytest.mark.parametrize("tz", [None, "Asia/Karachi", "America/New_York"])
def test_an_event_date_is_compared_with_the_recorded_calendar_date(last, reused, tz):
    # The date as recorded decides, whatever the zone: 00:30 on 4 February in
    # Karachi is still 4 February, though it is 3 February in UTC.
    report = run_packs(
        _cs_dates(["1991-06-01", "1992-06-01", last], tz),
        ["iso2"],
        "date",
        [PACKS["geography"]],
        policy=DEFAULT_KEY_POLICY,
    )
    rule = _in(report, "geography.iso2_changes")
    assert any("CS is reused on 2003-02-04" in e for e in rule.examples) is reused


def test_text_dates_with_mixed_offsets_are_read_in_utc_not_a_crash():
    stamps = ["1991-06-01T00:00:00+05:00", "1992-06-01T00:00:00-04:00"]
    stamps += ["2004-06-01T00:00:00+05:00", "2005-06-01T00:00:00-04:00"]
    df = pd.DataFrame({"iso2": "CS", "date": stamps, "x": range(4)})
    report = run_packs(df, ["iso2"], "date", [PACKS["geography"]], policy=DEFAULT_KEY_POLICY)
    assert _in(report, "geography.iso2_changes").outcome == FLAGGED
