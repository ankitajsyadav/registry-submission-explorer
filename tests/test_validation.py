"""Automated checks: does validation find exactly the problems we planted in the demo data?

Run:  python -m pytest
"""
from pathlib import Path

import pandas as pd
import pytest

import generate_data
import validation as V

DATA = Path(__file__).resolve().parent.parent / "data"


@pytest.fixture(scope="module")
def demo():
    df = V.load_submission(DATA / "demo_submission.csv")
    findings = V.validate(df)
    cases = V.classify_cases(df, findings)
    results = V.practice_results(cases).set_index("practice_id")
    return df, findings, cases, results


def test_demo_file_has_all_required_columns(demo):
    df, *_ = demo
    assert V.missing_columns(df) == []
    assert len(df) == 508


def test_each_rule_finds_the_planted_problems(demo):
    _, findings, _, _ = demo
    counts = findings["rule_id"].value_counts().to_dict()
    assert counts == {"V5": 117, "V1": 12, "V3": 8, "V2": 6, "V6": 5, "V4": 4}


def test_clean_practices_have_no_findings(demo):
    _, findings, _, _ = demo
    assert not findings["practice_id"].isin(["PRAC-B", "PRAC-D"]).any()


def test_practice_a_measure_missing_because_of_missing_data(demo):
    *_, results = demo
    a = results.loc["PRAC-A"]
    assert not a["shown"]
    assert a["cause"] == "Missing data"
    assert a["included"] == 18 and a["missing_data"] == 117


def test_practice_d_measure_missing_because_of_low_volume(demo):
    *_, results = demo
    d = results.loc["PRAC-D"]
    assert not d["shown"]
    assert d["cause"] == "Low volume"


def test_other_practices_are_shown(demo):
    *_, results = demo
    assert results.loc[["PRAC-B", "PRAC-C", "PRAC-E"], "shown"].all()


def test_duplicates_and_missing_dates_are_excluded(demo):
    *_, results = demo
    assert results.loc["PRAC-C", "excluded"] == 18  # 12 duplicate rows + 6 missing dates


def test_fixed_resubmission_makes_practice_a_measure_appear():
    df = V.load_submission(DATA / "sample_upload_prac_a_fixed.csv")
    findings = V.validate(df)
    assert findings.empty
    result = V.practice_results(V.classify_cases(df, findings)).iloc[0]
    assert result["shown"] and result["included"] == 99


def test_status_order_blocking_beats_everything():
    """A duplicate case is Excluded even though its procedure code is also blank."""
    row = {c: "" for c in V.REQUIRED_COLUMNS} | {
        "case_id": "X-1", "practice_id": "P", "date_of_service": "2026-01-01",
        "asa_class": "2", "measure_response": "Y"}
    df = pd.DataFrame([row, row])  # same case twice -> duplicate
    cases = V.classify_cases(df, V.validate(df))
    assert (cases["measure_status"] == V.EXCLUDED).all()


def test_not_eligible_procedure_ignores_missing_response():
    """A colonoscopy is Not eligible, so a blank response doesn't matter for the measure."""
    row = {c: "" for c in V.REQUIRED_COLUMNS} | {
        "case_id": "X-1", "practice_id": "P", "date_of_service": "2026-01-01",
        "asa_class": "2", "procedure_code": "00811"}
    df = pd.DataFrame([row])
    cases = V.classify_cases(df, V.validate(df))
    assert cases.iloc[0]["measure_status"] == V.NOT_ELIGIBLE


def test_missing_columns_are_reported():
    df = pd.DataFrame({"case_id": ["X-1"]})
    assert "practice_id" in V.missing_columns(df)


def test_generator_and_measure_agree_on_eligible_procedures():
    assert generate_data.ELIGIBLE_PROCEDURES == V.ELIGIBLE_PROCEDURE_CODES


def test_every_rule_has_an_action_and_fields():
    assert set(V.RULE_ACTIONS) == set(V.RULES)
    assert set(V.RULE_FIELDS) == set(V.RULES)
    assert all(field in V.REQUIRED_COLUMNS for fields in V.RULE_FIELDS.values() for field in fields)
