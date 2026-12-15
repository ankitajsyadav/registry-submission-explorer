"""Checks that the investigation text is built from the data, for each practice story."""
from pathlib import Path

import pytest

import diagnosis as D
import validation as V

DATA = Path(__file__).resolve().parent.parent / "data"


@pytest.fixture(scope="module")
def demo():
    df = V.load_submission(DATA / "demo_submission.csv")
    findings = V.validate(df)
    cases = V.classify_cases(df, findings)
    return cases, findings, V.practice_results(cases)


def run(demo, practice_id):
    return D.diagnose(practice_id, *demo)


def test_practice_a_detects_sudden_start_and_what_if(demo):
    d = run(demo, "PRAC-A")
    assert any("01 Mar 2026" in p for p in d["points"])
    assert "**18 → 135**" in d["takeaway"]
    assert d["issues"].iloc[0]["issue"] == "Missing procedure code"
    assert d["issues"].iloc[0]["not_counted"] == 117


def test_practice_c_lists_one_step_per_problem(demo):
    steps = " ".join(run(demo, "PRAC-C")["next_steps"])
    assert "Missing or duplicate case ID (**12**)" in steps
    assert "Missing or invalid date of service (**6**)" in steps


def test_practice_d_is_low_volume_not_a_data_problem(demo):
    d = run(demo, "PRAC-D")
    assert d["action"].startswith("No fix needed")
    assert "**16** short" in d["takeaway"]


def test_practice_e_shows_warnings_that_do_not_affect_measure(demo):
    issues = run(demo, "PRAC-E")["issues"].set_index("issue")
    assert issues.loc["End time before start time", "not_counted"] == 0
    assert issues.loc["Missing or invalid measure response", "not_counted"] == 3


def test_clean_practice(demo):
    d = run(demo, "PRAC-B")
    assert d["issues"].empty
    assert d["takeaway"].startswith("Clean")


def test_findings_stay_short(demo):
    """Keeps the panel readable: at most 4 bullet points per practice."""
    for practice_id in ["PRAC-A", "PRAC-B", "PRAC-C", "PRAC-D", "PRAC-E"]:
        assert len(run(demo, practice_id)["points"]) <= 4
