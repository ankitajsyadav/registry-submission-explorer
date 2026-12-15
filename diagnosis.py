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

    included, met = int(result["included"]), int(result["met"])
    left_out = int(result["missing_data"]) + int(result["excluded"])
    shown, cause, minimum = bool(result["shown"]), result["cause"], V.MIN_CASES
    rate = f"{result['rate']:.1%}" if included else "–"
    affecting = issues[issues["not_counted"] > 0].sort_values("not_counted", ascending=False)

    # Text uses **double stars** around the important numbers; the dashboard shows them in bold.

    # 1. What the practice would typically report
    if not shown:
        ticket = "Our Demo Measure isn't showing."
    elif left_out:
        ticket = "Some of our cases are missing from the measure."
    elif not issues.empty:
        ticket = "Do these warnings affect our measure?"
    else:
        ticket = "Is our submission OK?"

    # 2. What the data shows: a few short bullet points
    points = []
    if shown:
        points.append(f"Measure shown: **{rate}** ({met} of {included} cases met)")
    else:
        points.append(f"Only **{included}** cases count (minimum **{minimum}**)")
    for _, row in issues.head(2).iterrows():
        effect = f"**{row['not_counted']}** left out" if row["not_counted"] else "no effect on measure"
        points.append(f"**{row['records']}** records: {row['issue']} ({effect})")
    if not issues.empty:
        top = issues.iloc[0]
        onset = sudden_start(cases, findings.loc[findings["rule_id"] == top["rule_id"], "row_id"])
        if onset is not None:
            points.append(f"Started suddenly on **{onset:%d %b %Y}** → likely an export change")
    if cause == "Low volume":
        points.append(f"Data is fine, just **{minimum - included}** eligible cases short")
    if issues.empty and cause != "Low volume":
        points.append("No validation problems")

    # 3. Recommended action
    if cause == "Low volume" and affecting.empty:
        action = f"No fix needed. Explain the **{minimum}**-case minimum to the practice."
    elif not affecting.empty:
        first = affecting.iloc[0]
        action = f"{V.RULE_ACTIONS[first['rule_id']].rstrip('.')} → up to **{first['not_counted']}** more cases count."
    elif not issues.empty:
        action = V.RULE_ACTIONS[issues.iloc[0]["rule_id"]]
    else:
        action = "No action needed."

    # Key takeaway (includes a what-if calculated from the data)
    if not shown and cause != "Low volume":
        takeaway = (f"**{left_out}** cases aren't counted because of missing data, not because care was missed. "
                    f"Fixing them: **{included} → {included + left_out}** cases.")
    elif cause == "Low volume":
        takeaway = (f"Not a data problem: **{included}** eligible cases, "
                    f"**{minimum - included}** short of the minimum.")
    elif left_out:
        takeaway = f"Measure shown, but **{left_out}** cases are left out. Fixing them makes it more complete."
    elif not issues.empty:
        takeaway = f"Measure shown. The **{len(findings)}** warnings don't change it."
    else:
        takeaway = f"Clean: all **{included}** eligible cases are counted."

    # Next steps: one per problem found, biggest first
    next_steps = [f"{row['issue']} (**{row['records']}**): {V.RULE_ACTIONS[row['rule_id']]}"
                  for _, row in issues.iterrows()]
    if cause == "Low volume":
        next_steps.append("Confirm all eligible cases were submitted.")
    if not issues.empty:
        next_steps.append("Upload the corrected file → Run Validation.")
    if not next_steps:
        next_steps.append("Tell the practice the submission passed all checks.")

    return {"ticket": ticket, "points": points, "action": action, "takeaway": takeaway,
            "next_steps": next_steps, "issues": issues}
