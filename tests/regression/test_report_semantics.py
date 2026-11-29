"""How a decision is explained, once it has been made.

0.5.2 reached the right verdict in both cases below and then described it
badly: it printed evidence from a measurement that never ran, glued a sentence
onto a lowercase fragment, and told the reader only that something had failed.
These tests pin the explanations, not the decisions.
"""

from __future__ import annotations

import re

import pandas as pd
import pytest

from paneldx import audit, to_html, validate_key
from paneldx.status import MEASUREMENT_STATES
from tests.factories import make_panel


def positional(df):
    out = df.sort_values(["period", "total_spend"], ascending=[True, False]).reset_index(drop=True)
    out["pos_id"] = out.groupby("period").cumcount()
    return out.drop(columns=["uid"])


def banner_of(html: str) -> str:
    return re.search(r"class='banner [a-z]+'>(.*?)</div>", html).group(1)


# --------------------------------------------------------------------------
# a contradicted key was never measured, and must not report measurements
# --------------------------------------------------------------------------


def test_a_contradicted_key_records_that_it_was_not_measured():
    rep = validate_key(positional(make_panel()), "pos_id", "period", invariant_cols=["birth_year"])

    assert rep.status == "fail"
    assert rep.measurement == "skipped_contradiction"
    assert rep.blocked_by == "declared_invariant_broken"
    assert rep.was_measured is False


def test_a_measured_key_says_so():
    rep = validate_key(make_panel(), "uid", "period")

    assert rep.measurement == "complete"
    assert rep.blocked_by is None
    assert rep.was_measured is True


@pytest.mark.parametrize(
    ("frame", "key", "expected"),
    [
        (make_panel(n_entities=8), "uid", "too_few_entities"),
        (make_panel()[["uid", "period"]], "uid", "no_usable_columns"),
    ],
)
def test_an_unmeasurable_key_records_which_minimum_it_missed(frame, key, expected):
    rep = validate_key(frame, key, "period")

    assert rep.measurement == "skipped_insufficient"
    assert rep.blocked_by == expected


def test_every_measurement_state_is_declared():
    frames = [
        validate_key(make_panel(), "uid", "period"),
        validate_key(make_panel(n_entities=8), "uid", "period"),
        validate_key(positional(make_panel()), "pos_id", "period", invariant_cols=["birth_year"]),
    ]

    assert {rep.measurement for rep in frames} <= set(MEASUREMENT_STATES)


def test_the_report_shows_no_measurement_it_did_not_take():
    """`0 of 0 columns explained` is a measurement that never happened."""
    result = audit(positional(make_panel()), "period", key="pos_id", invariant_cols=["birth_year"])

    html = to_html(result)

    assert "0 of 0" not in html
    assert "columns supporting" not in html
    assert "invariance breach" not in html
    assert "not available" not in html


def test_the_report_says_why_the_measurement_was_skipped():
    result = audit(positional(make_panel()), "period", key="pos_id", invariant_cols=["birth_year"])

    html = to_html(result)

    assert "skipped - the key was already contradicted by the declared invariant" in html


def test_the_report_keeps_the_evidence_that_does_exist():
    """The declared column, the breach and how many entities it touched."""
    result = audit(positional(make_panel()), "period", key="pos_id", invariant_cols=["birth_year"])

    html = to_html(result)

    assert "declared column broken: birth_year" in html
    assert "96.4%" in html
    assert "241 affected" in html


def test_a_measured_key_still_shows_its_measurements():
    html = to_html(audit(make_panel(), "period", key="uid"))

    assert "columns supporting" in html
    assert "invariance breach" in html
    assert "skipped -" not in html


# --------------------------------------------------------------------------
# the sentence reads as a sentence
# --------------------------------------------------------------------------


def test_the_finding_does_not_glue_prose_onto_a_verdict_fragment():
    result = audit(positional(make_panel()), "period", key="pos_id", invariant_cols=["birth_year"])
    detail = result.findings[0].detail

    assert ". contradicted -" not in detail
    assert detail.startswith("'birth_year' was declared invariant")
    assert detail.endswith("unreliable.")


@pytest.mark.parametrize(
    "result_factory",
    [
        lambda: audit(
            positional(make_panel()), "period", key="pos_id", invariant_cols=["birth_year"]
        ),
        lambda: audit(positional(make_panel()), "period", key="pos_id"),
        lambda: audit(make_panel(n_entities=8), "period", key="uid"),
        lambda: audit(make_panel(), "period", key="uid", target="rating"),
    ],
)
def test_no_report_ever_contains_a_glued_verdict(result_factory):
    result = result_factory()
    html = to_html(result)

    for fragment in (". contradicted -", ". INCONCLUSIVE -", ". invalid -"):
        assert fragment not in html
        assert all(fragment not in f.detail for f in result.findings)


def test_every_finding_detail_is_a_sentence():
    result = audit(positional(make_panel()), "period", key="pos_id", invariant_cols=["birth_year"])

    for finding in result.findings:
        assert finding.detail[0].isupper() or finding.detail.startswith("'")
        assert finding.detail.endswith(".")


# --------------------------------------------------------------------------
# the banner names the check, and `worst` still drives the exit code
# --------------------------------------------------------------------------


def test_the_banner_reports_a_status_for_each_check():
    result = audit(
        positional(make_panel()),
        "period",
        key="pos_id",
        target="rating",
        invariant_cols=["birth_year"],
    )

    banner = banner_of(to_html(result))

    assert "Entity key: FAIL" in banner
    assert "Target reconstruction:" in banner


def test_the_banner_distinguishes_a_failing_check_from_a_passing_one():
    """The old banner said only that something failed, not which."""
    banner = banner_of(to_html(audit(make_panel(), "period", key="uid", target="rating")))

    # The banner names the check and its status. The status stays PASS - the
    # four statuses are unchanged by protocol 3.23.0 - while the finding's own
    # headline is what carries `not verified`, so the banner must still show the
    # entity key rather than folding it into "Other checks".
    assert "Entity key: PASS" in banner
    assert "FAIL" not in banner


def test_the_overall_worst_status_is_unchanged():
    """Exit codes and machine decisions still read `worst`."""
    contradicted = audit(
        positional(make_panel()), "period", key="pos_id", invariant_cols=["birth_year"]
    )
    supported = audit(make_panel(), "period", key="uid")

    assert contradicted.worst == "fail"
    assert supported.worst in ("pass", "warn")


# --------------------------------------------------------------------------
# escaping
# --------------------------------------------------------------------------


def test_a_declared_column_name_is_escaped_in_the_report():
    df = make_panel()
    hostile = "<script>alert('x')</script>"
    df[hostile] = df["birth_year"]
    broken = positional(df)

    html = to_html(audit(broken, "period", key="pos_id", invariant_cols=[hostile]))

    assert "<script>" not in html
    assert "&lt;script&gt;" in html


def test_a_declared_column_name_is_escaped_in_the_finding():
    df = make_panel()
    hostile = 'birth" onmouseover="x'
    df[hostile] = df["birth_year"]

    html = to_html(audit(positional(df), "period", key="pos_id", invariant_cols=[hostile]))

    assert 'onmouseover="x"' not in html
    assert "onmouseover=&quot;x" in html


def test_a_hostile_key_name_is_escaped():
    df = make_panel().rename(columns={"uid": "<b>uid</b>"})

    html = to_html(audit(df, "period", key="<b>uid</b>"))

    assert "<b>uid</b>" not in html
    assert "&lt;b&gt;uid&lt;/b&gt;" in html


def test_duplicate_cells_are_reported_as_a_contradiction_not_a_measurement():
    df = make_panel()
    dup = pd.concat([df, df.head(200)], ignore_index=True)

    result = audit(dup, "period", key="uid")
    html = to_html(result)

    assert result.findings[0].code == "key_contradicted"
    assert "skipped - the key already repeats within a period" in html
    assert "0 of 0" not in html
