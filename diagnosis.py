"""Turn validation results into a plain-language investigation for one practice.

Every sentence is built from the data: counts, dates, rules found and their fixes.
Nothing is hand-written per practice, so it works for any uploaded submission too.
It is rule-based on purpose: each statement can be traced back to a number.
"""
from __future__ import annotations

import pandas as pd

import validation as V


def issue_summary(cases: pd.DataFrame, findings: pd.DataFrame) -> pd.DataFrame:
    """One row per problem type: how many records have it, and how many of those
    are left out of the measure (Missing data or Excluded). Biggest first."""
    columns = ["rule_id", "issue", "severity", "records", "not_counted"]
    if findings.empty:
        return pd.DataFrame(columns=columns)
    f = findings.join(cases["measure_status"], on="row_id")
    f["not_counted"] = f["measure_status"].isin([V.MISSING_DATA, V.EXCLUDED])
    summary = (f.groupby(["rule_id", "issue", "severity"])
               .agg(records=("row_id", "nunique"), not_counted=("not_counted", "sum"))
               .reset_index())
    summary["not_counted"] = summary["not_counted"].astype(int)
    return summary.sort_values(["records", "rule_id"], ascending=[False, True]).reset_index(drop=True)[columns]


def sudden_start(cases: pd.DataFrame, row_ids) -> pd.Timestamp | None:
    """If a problem starts on one date and hits almost every case after it, return that date.
    That pattern usually means a system / export change, not random human error."""
    all_dates = pd.to_datetime(cases["date_of_service"], format="%Y-%m-%d", errors="coerce")
    dates = all_dates[all_dates.index.isin(row_ids)].dropna()
    if len(dates) < 5:
        return None
    start = dates.min()
    before, after = cases.index[all_dates < start], cases.index[all_dates >= start]
    if len(before) < 5:  # problem from day one -> not a "sudden" change
        return None
    return start if after.isin(row_ids).mean() >= 0.9 else None


def diagnose(practice_id: str, cases_all: pd.DataFrame, findings_all: pd.DataFrame,
             practices: pd.DataFrame) -> dict:
    """Build the investigation for one practice from its full submission."""
    result = practices.set_index("practice_id").loc[practice_id]
    cases = cases_all[cases_all["practice_id"] == practice_id]
    findings = findings_all[findings_all["practice_id"] == practice_id]
    issues = issue_summary(cases, findings)

    total, included, met = len(cases), int(result["included"]), int(result["met"])
    left_out = int(result["missing_data"]) + int(result["excluded"])
    shown, cause, minimum = bool(result["shown"]), result["cause"], V.MIN_CASES
    rate = f"{result['rate']:.1%}" if included else "–"
    affecting = issues[issues["not_counted"] > 0].sort_values("not_counted", ascending=False)

    # 1. What the practice would typically report
    if not shown:
        ticket = "Our Demo Measure isn't showing on our dashboard."
    elif left_out:
        ticket = "Some of our cases seem to be missing from the Demo Measure."
    elif not issues.empty:
        ticket = "We got validation warnings on our file. Do they affect our measure?"
    else:
        ticket = "Can you confirm our submission looks OK?"

    # 2. What the data shows
    if shown:
        finding = f"The measure is shown: {rate} ({met} of {included} included cases). "
    else:
        finding = f"The measure is hidden: only {included} cases can be included and the minimum is {minimum}. "
    if issues.empty:
        finding += "There are no validation findings."
    else:
        top = issues.iloc[0]
        finding += (f"{len(findings)} findings on {findings['row_id'].nunique()} records; the most common is "
                    f"“{top['issue']}” ({top['records']} records, ")
        finding += (f"{top['not_counted']} of them left out of the measure)." if top["not_counted"]
                    else "none of them affect the measure).")
        onset = sudden_start(cases, findings.loc[findings["rule_id"] == top["rule_id"], "row_id"])
        if onset is not None:
            finding += (f" It starts suddenly on {onset:%d %b %Y} and affects almost every case after that "
                        "date, which points to an export or mapping change rather than random omissions.")
    if cause == "Low volume":
        finding += (f" The practice has {total} records in total, of which {included} are eligible, "
                    f"so it needs {minimum - included} more eligible cases.")

    # 3. Recommended action
    if cause == "Low volume" and affecting.empty:
        action = (f"No data fix needed. Explain the minimum-case rule: the measure appears once the practice "
                  f"has {minimum} eligible cases.")
    elif not affecting.empty:
        first = affecting.iloc[0]
        action = (f"{V.RULE_ACTIONS[first['rule_id']]} That would let up to {first['not_counted']} more "
                  "cases be counted.")
    elif not issues.empty:
        action = V.RULE_ACTIONS[issues.iloc[0]["rule_id"]]
    else:
        action = "No action needed. Let the practice know the submission passed all checks."

    # Key takeaway (includes a what-if calculated from the data)
    if not shown and cause != "Low volume":
        takeaway = (f"{left_out} of {total} cases are not counted because of data problems, not because the "
                    "care step was missed. Missing data is not the same as “not met”.")
        if included + left_out >= minimum:
            takeaway += (f" Fixing them could lift the practice from {included} to up to {included + left_out} "
                         f"included cases, above the minimum of {minimum}.")
    elif cause == "Low volume":
        takeaway = (f"Not every missing measure is a data problem. This practice has {included} eligible "
                    f"cases, {minimum - included} short of the minimum of {minimum}.")
    elif left_out:
        takeaway = (f"The measure is shown ({rate}), but {left_out} cases are left out because of data "
                    "problems. Fixing them would make the result more complete.")
    elif not issues.empty:
        takeaway = (f"The measure is shown ({rate}) and none of the {len(findings)} findings change it. "
                    "They are data-quality warnings to clean up, not measure problems.")
    else:
        takeaway = f"Clean submission: all {included} eligible cases are counted ({rate})."

    # Next steps: one per problem found, biggest first
    next_steps = [f"{row['issue']} ({row['records']} records): {V.RULE_ACTIONS[row['rule_id']]}"
                  for _, row in issues.iterrows()]
    if cause == "Low volume":
        next_steps.append("Confirm with the practice that all of their eligible cases were submitted.")
    if not issues.empty:
        next_steps.append("When the corrected file arrives, upload it and click Run Validation to confirm the fix.")
    if not next_steps:
        next_steps.append("Let the practice know the submission passed all checks.")

    return {"ticket": ticket, "finding": finding, "action": action, "takeaway": takeaway,
            "next_steps": next_steps, "issues": issues}
