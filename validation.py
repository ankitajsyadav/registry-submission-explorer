"""Validation rules and demo measure logic. The dashboard only DISPLAYS what this file works out.

Three steps, each building on the last:

    1. validate(df)              -> one row per problem found (a "finding")
    2. classify_cases(df, f)     -> one measure status per case (row level)
    3. practice_results(cases)   -> one measure result per practice (practice level)

Nothing here changes the submitted data. It only describes it.
"""
from __future__ import annotations

from typing import IO

import pandas as pd

# --------------------------------------------------------------------------- settings
REQUIRED_COLUMNS = [
    "case_id", "practice_id", "facility_id", "provider_id", "date_of_service",
    "patient_age", "patient_sex", "asa_class", "anesthesia_type",
    "procedure_code", "procedure_description", "anesthesia_start", "anesthesia_end",
    "measure_response",
]

BLOCKING = "Blocking"  # record can't be used at all
WARNING = "Warning"    # record is accepted, but something needs review

# rule_id: (issue name, severity, plain-language explanation)
RULES = {
    "V1": ("Missing or duplicate case ID", BLOCKING,
           "Each case needs its own ID. Duplicates are all held back until the practice confirms which one is correct."),
    "V2": ("Missing or invalid date of service", BLOCKING,
           "Without a valid date the case can't be placed in a reporting period."),
    "V3": ("End time before start time", WARNING,
           "Anesthesia can't end before it starts. The times were probably swapped or mistyped."),
    "V4": ("Invalid ASA class", WARNING,
           "ASA class must be a number from 1 to 6."),
    "V5": ("Missing procedure code", WARNING,
           "Without a procedure code we can't tell whether the case is eligible for the measure."),
    "V6": ("Missing or invalid measure response", WARNING,
           "The checklist question must be answered Y or N."),
}

# rule_id: what to ask the practice to do about it (used to build "next steps")
RULE_ACTIONS = {
    "V1": "Ask the practice which copy is correct (or to add the missing ID) and resend.",
    "V2": "Ask the practice to add the missing date of service and resend.",
    "V3": "Ask the practice to check the start and end times; they may be swapped.",
    "V4": "Ask the practice to correct the ASA class to a value from 1 to 6.",
    "V5": "Ask the practice to check their export for the procedure code field and resend.",
    "V6": "Ask the practice to complete the checklist response (Y or N).",
}

# rule_id: which field(s) the rule checks (used to highlight the problem in a record)
RULE_FIELDS = {
    "V1": ["case_id"],
    "V2": ["date_of_service"],
    "V3": ["anesthesia_start", "anesthesia_end"],
    "V4": ["asa_class"],
    "V5": ["procedure_code", "procedure_description"],
    "V6": ["measure_response"],
}

# Demo measure (fictional): % of SURGICAL procedures with the safety checklist completed.
MEASURE_NAME = "Demo Measure: Safety checklist completed (surgical procedures)"
ELIGIBLE_PROCEDURE_CODES = {"00790", "00840", "01400", "01214", "00160", "00400", "00142"}
MIN_CASES = 30  # a practice's result is hidden below this many included cases

# Case statuses (exactly one per case), checked in this order:
EXCLUDED = "Excluded"          # 1. has a blocking issue -> record not accepted
MISSING_DATA = "Missing data"  # 2. procedure code or response blank -> can't be evaluated
NOT_ELIGIBLE = "Not eligible"  # 3. procedure is not a surgery -> measure doesn't apply
INCLUDED = "Included"          # 4. counts in the measure (Met if Y, Not met if N)
STATUS_ORDER = [INCLUDED, NOT_ELIGIBLE, MISSING_DATA, EXCLUDED]


# --------------------------------------------------------------------------- loading
def load_submission(file: str | IO) -> pd.DataFrame:
    """Read a submission CSV. Every value is kept as text; blanks become ''."""
    df = pd.read_csv(file, dtype=str, keep_default_na=False)
    df.columns = [c.strip().lower() for c in df.columns]
    return df.apply(lambda col: col.str.strip())


def missing_columns(df: pd.DataFrame) -> list[str]:
    """Required columns that are not in the file (an empty list means the file is OK)."""
    return [c for c in REQUIRED_COLUMNS if c not in df.columns]


# --------------------------------------------------------------------------- 1. validation
def validate(df: pd.DataFrame) -> pd.DataFrame:
    """Check every record against the rules. Returns one row per finding."""
    findings = []

    def add(row_id, rule_id, details):
        issue, severity, _ = RULES[rule_id]
        findings.append({"row_id": row_id, "case_id": df.at[row_id, "case_id"],
                         "practice_id": df.at[row_id, "practice_id"], "rule_id": rule_id,
                         "issue": issue, "severity": severity, "details": details})

    is_duplicate = df.duplicated(["practice_id", "case_id"], keep=False)
    dates = pd.to_datetime(df["date_of_service"], format="%Y-%m-%d", errors="coerce")
    starts = pd.to_datetime(df["anesthesia_start"], errors="coerce")
    ends = pd.to_datetime(df["anesthesia_end"], errors="coerce")

    for i, row in df.iterrows():
        # V1 -- case ID
        if row["case_id"] == "":
            add(i, "V1", "case_id is blank")
        elif is_duplicate[i]:
            add(i, "V1", f"case_id {row['case_id']} appears more than once")
        # V2 -- date of service
        if row["date_of_service"] == "":
            add(i, "V2", "date_of_service is blank")
        elif pd.isna(dates[i]):
            add(i, "V2", f"date_of_service '{row['date_of_service']}' is not a valid date")
        # V3 -- times
        if pd.notna(starts[i]) and pd.notna(ends[i]) and ends[i] < starts[i]:
            add(i, "V3", f"Start {starts[i]:%H:%M}, End {ends[i]:%H:%M}")
        # V4 -- ASA class
        if row["asa_class"] not in {"1", "2", "3", "4", "5", "6"}:
            add(i, "V4", f"asa_class is '{row['asa_class']}'")
        # V5 -- procedure code (the eligibility field)
        if row["procedure_code"] == "":
            add(i, "V5", "procedure_code is blank")
        # V6 -- measure response
        if row["measure_response"] not in {"Y", "N"}:
            value = row["measure_response"]
            add(i, "V6", "measure_response is blank" if value == "" else f"measure_response is '{value}'")

    return pd.DataFrame(findings, columns=["row_id", "case_id", "practice_id", "rule_id",
                                           "issue", "severity", "details"])


# --------------------------------------------------------------------------- 2. row level
def classify_cases(df: pd.DataFrame, findings: pd.DataFrame) -> pd.DataFrame:
    """Give every case exactly one measure status (and Met / Not met if included)."""
    blocked = set(findings.loc[findings["severity"] == BLOCKING, "row_id"])
    statuses, results, reasons = [], [], []
    for i, row in df.iterrows():
        code, response = row["procedure_code"], row["measure_response"]
        if i in blocked:
            status, result, reason = EXCLUDED, "", "Record has a blocking issue"
        elif code == "":
            status, result, reason = MISSING_DATA, "", "Procedure code is blank, so eligibility is unknown"
        elif code not in ELIGIBLE_PROCEDURE_CODES:
            status, result, reason = NOT_ELIGIBLE, "", f"Procedure {code} is not a surgical procedure"
        elif response not in {"Y", "N"}:
            status, result, reason = MISSING_DATA, "", "Measure response is missing"
        else:
            status = INCLUDED
            result = "Met" if response == "Y" else "Not met"
            reason = "Checklist completed" if response == "Y" else "Checklist not completed"
        statuses.append(status)
        results.append(result)
        reasons.append(reason)

    cases = df.copy()
    cases["measure_status"] = statuses
    cases["measure_result"] = results
    cases["status_reason"] = reasons
    return cases


# --------------------------------------------------------------------------- 3. practice level
def practice_results(cases: pd.DataFrame) -> pd.DataFrame:
    """Add up each practice's cases: Met / Included, and is the measure shown?"""
    rows = []
    for practice_id, group in cases.groupby("practice_id", sort=True):
        counts = group["measure_status"].value_counts()
        included = int(counts.get(INCLUDED, 0))
        missing = int(counts.get(MISSING_DATA, 0))
        excluded = int(counts.get(EXCLUDED, 0))
        met = int((group["measure_result"] == "Met").sum())
        shown = included >= MIN_CASES

        if shown:
            cause = ""
            explanation = f"Shown: {met} of {included} included cases met the measure."
        elif included + missing + excluded >= MIN_CASES:
            # Fixing the data would bring the practice over the minimum -> data problem.
            cause = "Missing data" if missing >= excluded else "Excluded records"
            explanation = (f"Not shown: only {included} cases can be included (minimum {MIN_CASES}). "
                           f"{missing} cases have missing data and {excluded} were excluded.")
        else:
            cause = "Low volume"
            explanation = (f"Not shown: only {included} cases can be included (minimum {MIN_CASES}). "
                           "The data is fine; the practice simply doesn't have enough eligible cases yet.")

        rows.append({
            "practice_id": practice_id,
            "total_records": len(group),
            "included": included,
            "met": met,
            "not_met": included - met,
            "not_eligible": int(counts.get(NOT_ELIGIBLE, 0)),
            "missing_data": missing,
            "excluded": excluded,
            "rate": met / included if included else None,
            "shown": shown,
            "cause": cause,
            "explanation": explanation,
        })
    return pd.DataFrame(rows)
