"""Registry Submission Quality Explorer -- Streamlit dashboard.

Run:  streamlit run app.py

This file only DISPLAYS results. All rules and measure logic live in validation.py.
"""
from __future__ import annotations

import re
from html import escape
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import diagnosis as D
import validation as V
from generate_data import PRACTICES

st.set_page_config(page_title="Registry Submission Quality Explorer", page_icon="🩺", layout="wide")

DATA_DIR = Path(__file__).parent / "data"
DEMO_NAME = "SUB-2026-001 (demo)"
ALL_PRACTICES = "All practices"
ALL_MONTHS = "All of 2026"
MAX_UPLOAD_BYTES = 5 * 1024 * 1024

# Colors. Status colors always appear next to a text label, never on their own.
PURPLE = "#7c6cf0"
STATUS_COLORS = {V.INCLUDED: "#0aac23", V.NOT_ELIGIBLE: "#fbb315", V.MISSING_DATA: "#dc3c3d", V.EXCLUDED: "#98a2b3"}
STATUS_LABELS = {
    V.INCLUDED: "Included in measure",
    V.NOT_ELIGIBLE: "Not eligible",
    V.MISSING_DATA: "Missing data (can't evaluate)",
    V.EXCLUDED: "Excluded (blocking issue)",
}
PILL_STYLES = {  # light background + dark text, used in tables
    V.INCLUDED: "background-color:#e7f6ea;color:#0a6b1a",
    V.NOT_ELIGIBLE: "background-color:#fff4d6;color:#7a4f00",
    V.MISSING_DATA: "background-color:#fde8e8;color:#a61b1b",
    V.EXCLUDED: "background-color:#eef0f3;color:#475467",
}

# --------------------------------------------------------------------------- styling
st.markdown("""
<style>
.block-container {padding-top: 1.2rem; padding-bottom: 2rem; max-width: 1500px;}
header[data-testid="stHeader"] {background: transparent;}

/* Dark top bar */
.st-key-topbar {background: #0f1b3d; border-radius: 14px; padding: 18px 22px;}
.topbar-title {display:flex; align-items:center; gap:14px;}
.topbar-icon {width:46px; height:46px; border-radius:10px; background:#1b2a55;
              display:flex; align-items:center; justify-content:center;}
.topbar-title h1 {color:#fff; font-size:1.55rem; font-weight:700; margin:0; padding:0;}
.topbar-sub {color:#b8c1dc; font-size:.92rem; margin-top:2px;}
.st-key-topbar [data-testid="stPopoverButton"] {background:#fff; color:#0f1b3d; border:none; font-weight:600;}

/* White cards */
[class*="st-key-card"] {background:#fff; border:1px solid #e4e7ef; border-radius:14px;
                        padding:18px 20px; box-shadow:0 1px 2px rgba(16,24,40,.04);}
.card-title {font-size:1.1rem; font-weight:700; color:#101828; margin-bottom:4px;}

/* KPI tiles */
.kpi-grid {display:grid; grid-template-columns:repeat(4, 1fr); gap:16px; margin:6px 0 4px;}
.kpi {display:flex; align-items:center; gap:16px; padding:18px 20px; border-radius:14px; border:1px solid;}
.kpi-icon {width:50px; height:50px; border-radius:50%; display:flex; align-items:center;
           justify-content:center; font-size:1.4rem; font-weight:700; flex-shrink:0;}
.kpi-value {font-size:1.6rem; font-weight:700; line-height:1.2;}
.kpi-value small {font-size:1rem; font-weight:600;}
.kpi-label {color:#475467; font-size:.95rem;}

/* Numbered investigation steps */
.step {display:flex; gap:14px; padding:10px 12px; border-radius:10px; margin-bottom:6px;}
.step.active {background:#eef2ff;}
.step-num {width:28px; height:28px; border-radius:50%; background:#4f46e5; color:#fff; font-weight:700;
           display:flex; align-items:center; justify-content:center; flex-shrink:0;}
.step-text ul {margin:2px 0 0 0; padding-left:18px;}
.step-text li {margin:3px 0;}
.next-steps {padding-left:20px; color:#344054;} .next-steps li {margin:8px 0;} .next-steps b {color:#101828;}
.step-text b, .callout b {color:#101828;}
.callout {background:#eef2ff; border-left:4px solid #4f46e5; border-radius:8px; padding:14px 16px;
          color:#344054; font-size:1rem; line-height:1.6;}
.step-title {font-weight:700; color:#101828;}
.step-text {color:#344054; font-size:.95rem;}
</style>
""", unsafe_allow_html=True)


# --------------------------------------------------------------------------- data & state
def run_validation(df: pd.DataFrame) -> dict:
    """Run the three steps from validation.py on one submission."""
    findings = V.validate(df)
    cases = V.classify_cases(df, findings)
    return {"findings": findings, "cases": cases, "practices": V.practice_results(cases)}


def init_state() -> None:
    if "submissions" not in st.session_state:
        demo = V.load_submission(DATA_DIR / "demo_submission.csv")
        st.session_state.submissions = {DEMO_NAME: demo}       # name -> raw data
        st.session_state.results = {DEMO_NAME: run_validation(demo)}  # name -> validation results
        st.session_state.f_submission = DEMO_NAME


def practice_name(practice_id: str) -> str:
    return PRACTICES.get(practice_id, (practice_id,))[0]


def practice_label(practice_id: str) -> str:
    if practice_id == ALL_PRACTICES:
        return practice_id
    name = practice_name(practice_id)
    return practice_id if name == practice_id else f"{practice_id} – {name}"


def month_label(month: str) -> str:
    return month if month == ALL_MONTHS else pd.Timestamp(month + "-01").strftime("%b %Y")


def selected_data():
    """The selected submission, and its validation results (None if not validated yet)."""
    name = st.session_state.f_submission
    return name, st.session_state.submissions[name], st.session_state.results.get(name)


def apply_filters(res: dict) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Cases and findings narrowed down to the selected practice and month."""
    cases = res["cases"]
    keep = pd.Series(True, index=cases.index)
    if st.session_state.f_practice != ALL_PRACTICES:
        keep &= cases["practice_id"] == st.session_state.f_practice
    if st.session_state.f_period != ALL_MONTHS:
        keep &= cases["date_of_service"].str[:7] == st.session_state.f_period
    cases = cases[keep]
    findings = res["findings"][res["findings"]["row_id"].isin(cases.index)]
    return cases, findings


def require_validated():
    """Stop the page with a friendly message if the selected submission isn't validated yet."""
    name, df, res = selected_data()
    if res is None:
        st.info(f"**{name}** has been uploaded but not validated yet. Click **Run Validation** at the top.",
                icon="ℹ️")
        st.markdown("**Preview of the uploaded file (first 10 rows)**")
        st.dataframe(df.head(10), hide_index=True, width="stretch")
        st.stop()
    return res


def style_status(table: pd.DataFrame, column: str = "Measure Status"):
    return table.style.map(lambda v: PILL_STYLES.get(v, ""), subset=[column])


# --------------------------------------------------------------------------- top bar
def handle_upload(uploaded) -> None:
    if uploaded.size > MAX_UPLOAD_BYTES:
        st.error("File is larger than 5 MB.")
        return
    try:
        df = V.load_submission(uploaded)
    except Exception:
        st.error("This file couldn't be read as a CSV.")
        return
    if df.empty:
        st.error("The file has no records.")
        return
    missing = V.missing_columns(df)
    if missing:
        st.error("The file is missing required columns: " + ", ".join(missing))
        return
    name = f"SUB-UPLOAD-{len(st.session_state.submissions):03d} ({uploaded.name})"
    st.session_state.submissions[name] = df[V.REQUIRED_COLUMNS].reset_index(drop=True)
    st.session_state.f_submission = name
    st.rerun()


def top_bar() -> None:
    with st.container(key="topbar"):
        left, upload_col, run_col = st.columns([5, 1.9, 1.3], vertical_alignment="center")
        left.markdown("""
<div class="topbar-title">
  <div class="topbar-icon">
    <svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="#7dd3fc" stroke-width="2"
         stroke-linecap="round" stroke-linejoin="round"><polyline points="2 12 6 12 9 4 15 20 18 12 22 12"/></svg>
  </div>
  <div>
    <h1>Registry Submission Quality Explorer</h1>
    <div class="topbar-sub">Anesthesia registry data · Submission validation · Measure troubleshooting</div>
  </div>
</div>""", unsafe_allow_html=True)

        with upload_col.popover("Upload Submission (CSV)", icon=":material/upload:", width="stretch"):
            st.markdown("**Upload a submission file**")
            st.caption(f"CSV with the same {len(V.REQUIRED_COLUMNS)} columns as the demo file, up to 5 MB. "
                       "Synthetic data only.")
            st.download_button("Sample to try: PRAC-A fixed resubmission",
                               (DATA_DIR / "sample_upload_prac_a_fixed.csv").read_bytes(),
                               file_name="sample_upload_prac_a_fixed.csv", mime="text/csv",
                               icon=":material/download:", width="stretch")
            uploaded = st.file_uploader("Choose a CSV file", type=["csv"])
            if uploaded is not None and st.button("Add submission", type="primary", width="stretch"):
                handle_upload(uploaded)

        if run_col.button("Run Validation", icon=":material/play_arrow:", type="primary", width="stretch"):
            name, df, _ = selected_data()
            res = run_validation(df)
            st.session_state.results[name] = res
            st.toast(f"Validation complete: {len(res['findings'])} findings on "
                     f"{res['findings']['row_id'].nunique()} records.", icon="✅")


# --------------------------------------------------------------------------- page header + filters
def page_header(title: str, subtitle: str) -> None:
    _, df, _ = selected_data()
    practices = [ALL_PRACTICES] + sorted(df["practice_id"].unique())
    months = [ALL_MONTHS] + sorted(m for m in df["date_of_service"].str[:7].unique() if len(m) == 7 and m[4] == "-")
    # If the submission changed, reset filters that no longer apply.
    if st.session_state.get("f_practice") not in practices:
        st.session_state.f_practice = ALL_PRACTICES
    if st.session_state.get("f_period") not in months:
        st.session_state.f_period = ALL_MONTHS

    c_title, c_practice, c_sub, c_period = st.columns([3.2, 1.6, 1.8, 1.1], vertical_alignment="bottom")
    c_title.markdown(f"<h2 style='margin:0;padding:0'>{escape(title)}</h2>"
                     f"<div style='color:#475467'>{escape(subtitle)}</div>", unsafe_allow_html=True)
    c_practice.selectbox("Practice", practices, key="f_practice", format_func=practice_label)
    c_sub.selectbox("Submission", list(st.session_state.submissions), key="f_submission")
    c_period.selectbox("Period", months, key="f_period", format_func=month_label)


# --------------------------------------------------------------------------- diagnosis (shared by pages 1 and 3)
def diagnose(practice_id: str, res: dict) -> dict:
    """Data-driven investigation for one practice (logic lives in diagnosis.py)."""
    return D.diagnose(practice_id, res["cases"], res["findings"], res["practices"])


def pick_example_practice(res: dict) -> str:
    """For 'All practices', show the most interesting practice: a hidden measure caused by data first."""
    if st.session_state.f_practice != ALL_PRACTICES:
        return st.session_state.f_practice
    p = res["practices"]
    for cause in ["Missing data", "Excluded records", "Low volume"]:
        if (p["cause"] == cause).any():
            return p.loc[p["cause"] == cause, "practice_id"].iloc[0]
    counts = res["findings"]["practice_id"].value_counts()
    return counts.index[0] if len(counts) else p["practice_id"].iloc[0]


def rich(text: str) -> str:
    """Escape text for HTML, then turn **number** into bold."""
    return re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", escape(text))


def steps_html(steps: list[tuple[str, str | list[str]]], active: int = 1) -> str:
    """Numbered steps. A step's text can be one line or a list of short bullet points."""
    html = ""
    for i, (title, text) in enumerate(steps):
        body = (rich(text) if isinstance(text, str)
                else "<ul>" + "".join(f"<li>{rich(t)}</li>" for t in text) + "</ul>")
        cls = "step active" if i == active else "step"
        html += (f"<div class='{cls}'><div class='step-num'>{i + 1}</div><div>"
                 f"<div class='step-title'>{escape(title)}</div><div class='step-text'>{body}</div></div></div>")
    return html


# --------------------------------------------------------------------------- page 1
def kpi_tiles(cases: pd.DataFrame, findings: pd.DataFrame) -> None:
    total = len(cases)
    blocking = findings.loc[findings["severity"] == V.BLOCKING, "row_id"].nunique()
    warnings_only = findings["row_id"].nunique() - blocking
    valid = total - findings["row_id"].nunique()
    pct = (lambda n: f"{n / total:.1%}") if total else (lambda n: "–")
    tiles = [
        ("▤", f"{total:,}", "", "Total Records", "#eef4ff", "#c7d7fe", "#dbe6ff", "#3b5bdb"),
        ("✓", f"{valid:,}", f"({pct(valid)})", "Valid Records (no issues)", "#ecfdf0", "#b7ebc3", "#c9f2d3", "#0a8a1f"),
        ("!", f"{warnings_only:,}", f"({pct(warnings_only)})", "Records with Warnings", "#fffaeb", "#fde4a6", "#fdeec4", "#b77900"),
        ("✕", f"{blocking:,}", f"({pct(blocking)})", "Records with Blocking Issues", "#fef3f2", "#fcc9c5", "#fddcd9", "#c4302b"),
    ]
    html = "<div class='kpi-grid'>"
    for icon, value, sub, label, bg, border, icon_bg, color in tiles:
        html += (f"<div class='kpi' style='background:{bg};border-color:{border}'>"
                 f"<div class='kpi-icon' style='background:{icon_bg};color:{color}'>{icon}</div>"
                 f"<div><div class='kpi-value' style='color:{color if sub else '#101828'}'>{value} "
                 f"<small>{sub}</small></div><div class='kpi-label'>{label}</div></div></div>")
    st.markdown(html + "</div>", unsafe_allow_html=True)


def findings_chart(findings: pd.DataFrame) -> None:
    st.markdown("<div class='card-title'>Validation Findings</div>", unsafe_allow_html=True)
    if findings.empty:
        st.success("No validation findings for this selection.", icon="✅")
        return
    by_issue = (findings.groupby("issue")["row_id"].nunique().sort_values(ascending=False)
                .rename("records").reset_index())
    fig = go.Figure(go.Bar(
        x=by_issue["records"], y=by_issue["issue"], orientation="h",
        marker=dict(color=PURPLE, cornerradius=4, line=dict(color="white", width=2)),
        text=by_issue["records"], textposition="outside", cliponaxis=False,
        hovertemplate="%{y}: %{x} records<extra></extra>"))
    fig.update_yaxes(autorange="reversed", ticksuffix="  ")
    fig.update_xaxes(title="Number of records", gridcolor="#e7e7e7", zeroline=False)
    fig.update_layout(height=70 + 42 * len(by_issue), margin=dict(l=0, r=30, t=10, b=10),
                      plot_bgcolor="white", paper_bgcolor="white", font=dict(color="#344054", size=13),
                      hoverlabel=dict(bgcolor="white"))
    st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})
    with st.expander("View as table"):
        st.dataframe(by_issue.rename(columns={"issue": "Issue", "records": "Records"}),
                     hide_index=True, width="stretch")


def eligibility_donut(cases: pd.DataFrame) -> None:
    st.markdown("<div class='card-title'>Measure Eligibility – Demo Measure</div>", unsafe_allow_html=True)
    st.caption(V.MEASURE_NAME.replace("Demo Measure: ", ""))
    counts = cases["measure_status"].value_counts().reindex(V.STATUS_ORDER, fill_value=0)
    total = int(counts.sum())
    if total == 0:
        st.info("No cases for this selection.")
        return
    legend = [f"{STATUS_LABELS[s]} – {n:,} ({n / total:.1%})" for s, n in counts.items()]
    fig = go.Figure(go.Pie(
        labels=legend, values=counts.values, hole=0.62, sort=False, direction="clockwise",
        marker=dict(colors=[STATUS_COLORS[s] for s in counts.index], line=dict(color="white", width=2)),
        textinfo="none", hovertemplate="%{label}<extra></extra>"))
    fig.update_layout(
        height=290, margin=dict(l=0, r=0, t=10, b=10), paper_bgcolor="white",
        legend=dict(x=1.02, y=0.5, yanchor="middle", font=dict(size=13, color="#344054")),
        annotations=[dict(text=f"<b style='font-size:26px'>{total:,}</b><br>Cases", showarrow=False,
                          font=dict(size=14, color="#101828"))])
    st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})
    with st.expander("View as table"):
        st.dataframe(pd.DataFrame({"Status": [STATUS_LABELS[s] for s in counts.index], "Cases": counts.values}),
                     hide_index=True, width="stretch")


def page_overview() -> None:
    res = require_validated()
    cases, findings = apply_filters(res)
    kpi_tiles(cases, findings)
    st.write("")

    left, right = st.columns([1.15, 1], gap="medium")
    with left, st.container(key="card_findings"):
        findings_chart(findings)
    with right, st.container(key="card_donut"):
        eligibility_donut(cases)

    st.write("")
    practice_id = pick_example_practice(res)
    d = diagnose(practice_id, res)
    left, right = st.columns([1, 1.25], gap="medium")
    with left, st.container(key="card_investigation"):
        t1, t2, t3 = st.tabs([":material/search: Example Investigation", ":material/lightbulb: Key Takeaway",
                              ":material/arrow_forward: Next Steps"])
        with t1:
            st.markdown(f"<div class='card-title'>{escape(practice_label(practice_id))}</div>",
                        unsafe_allow_html=True)
            st.markdown(steps_html([("Participant issue", f"\u201c{d['ticket']}\u201d"),
                                    ("What we found", d["points"]),
                                    ("Recommended action", d["action"])]), unsafe_allow_html=True)
        with t2:
            st.markdown(f"<div class='callout'>{rich(d['takeaway'])}</div>", unsafe_allow_html=True)
        with t3:
            st.markdown("<ol class='next-steps'>" + "".join(f"<li>{rich(s)}</li>" for s in d["next_steps"])
                        + "</ol>", unsafe_allow_html=True)
        st.caption("Auto-generated from the data.")

    with right, st.container(key="card_affected"):
        st.markdown(f"<div class='card-title'>Affected Records (Sample) – {escape(practice_id)}</div>",
                    unsafe_allow_html=True)
        f = res["findings"][res["findings"]["practice_id"] == practice_id]
        if f.empty:
            st.success("No affected records for this practice.", icon="✅")
        else:
            sample = f.head(8).join(res["cases"]["measure_status"], on="row_id")
            table = sample.rename(columns={"case_id": "Case ID", "issue": "Issue", "details": "Details",
                                           "measure_status": "Measure Status"})[
                ["Case ID", "Issue", "Details", "Measure Status"]]
            st.dataframe(style_status(table), hide_index=True, width="stretch")
            st.caption(f"Showing {len(sample)} of {len(f)} findings. See **Investigate Records** for all of them.")


# --------------------------------------------------------------------------- page 2
def simple_tiles(tiles: list[tuple[str, str, str, str, str]]) -> None:
    """A row of small number tiles: (value, label, text color, background, border)."""
    html = f"<div class='kpi-grid' style='grid-template-columns:repeat({len(tiles)}, 1fr)'>"
    for value, label, color, bg, border in tiles:
        html += (f"<div class='kpi' style='background:{bg};border-color:{border};padding:14px 20px'><div>"
                 f"<div class='kpi-value' style='color:{color}'>{value}</div>"
                 f"<div class='kpi-label'>{label}</div></div></div>")
    st.markdown(html + "</div>", unsafe_allow_html=True)


def csv_safe(table: pd.DataFrame) -> bytes:
    """CSV for download. Cells starting with = + - @ are prefixed with ' so spreadsheets
    don't treat uploaded text as a formula."""
    safe = table.astype(str).apply(lambda col: col.where(~col.str.match(r"^[=+\-@]"), "'" + col))
    return safe.to_csv(index=False).encode("utf-8")


def record_detail(practice_id: str, case_id: str, res: dict) -> None:
    """Every field of one record, problem fields highlighted, plus each problem explained."""
    cases, findings = res["cases"], res["findings"]
    rows = cases[(cases["practice_id"] == practice_id) & (cases["case_id"] == case_id)]
    f = findings[findings["row_id"].isin(rows.index)]
    status, reason = rows.iloc[0]["measure_status"], rows.iloc[0]["status_reason"]
    bad_fields = {field for rule in f["rule_id"] for field in V.RULE_FIELDS[rule]}

    st.markdown(f"<div class='card-title'>Record {escape(case_id)} · {escape(practice_label(practice_id))}</div>",
                unsafe_allow_html=True)
    pill = PILL_STYLES.get(status, "")
    st.markdown(f"Measure status: <span style='{pill};padding:3px 10px;border-radius:999px;font-weight:600'>"
                f"{escape(status)}</span> &nbsp;{escape(reason)}", unsafe_allow_html=True)
    if len(rows) > 1:
        st.warning(f"{len(rows)} records share case ID {case_id}. All copies are shown and all are excluded "
                   "until the practice confirms which one is correct.", icon="⚠️")

    left, right = st.columns([1.1, 1], gap="large")
    with left:
        st.markdown("**Submitted values** (problem fields highlighted)")
        table = pd.DataFrame({"Field": V.REQUIRED_COLUMNS})
        for n, (_, row) in enumerate(rows.iterrows(), 1):
            label = "Value" if len(rows) == 1 else f"Copy {n}"
            table[label] = [row[c] if row[c] != "" else "(blank)" for c in V.REQUIRED_COLUMNS]
        highlight = lambda r: ["background-color:#fde8e8;color:#a61b1b;font-weight:600"
                               if r["Field"] in bad_fields else ""] * len(r)
        st.dataframe(table.style.apply(highlight, axis=1), hide_index=True, width="stretch",
                     height=35 * len(table) + 38)
    with right:
        st.markdown(f"**Problems found ({f['rule_id'].nunique()})**")
        if f.empty:
            st.success("No problems found in this record.", icon="✅")
        for rule_id, group in f.groupby("rule_id", sort=True):
            issue, severity, explanation = V.RULES[rule_id]
            color = "#c4302b" if severity == V.BLOCKING else "#b77900"
            with st.container(border=True):
                st.markdown(f"<span style='color:{color};font-weight:700'>{severity.upper()}</span> · "
                            f"<b>{escape(issue)}</b><br><span style='color:#475467'>"
                            f"{escape(group.iloc[0]['details'])}</span>", unsafe_allow_html=True)
                st.markdown(f"**Why it matters:** {escape(explanation)}  \n"
                            f"**Suggested fix:** {escape(V.RULE_ACTIONS[rule_id])}")


def page_investigate() -> None:
    res = require_validated()
    cases, findings = apply_filters(res)
    if findings.empty:
        st.success("No validation findings for this selection.", icon="✅")
        return
    f = findings.join(cases[["measure_status", "status_reason"]], on="row_id")

    # Filter bar (an empty filter means "all")
    with st.container(key="card_filters"):
        c1, c2, c3, c4 = st.columns([2.2, 1.2, 1.6, 1.4])
        issue_options = [V.RULES[r][0] for r in V.RULES if V.RULES[r][0] in set(f["issue"])]
        issues = c1.multiselect("Issue", issue_options, placeholder="All issues")
        severities = c2.multiselect("Severity", [s for s in [V.BLOCKING, V.WARNING] if s in set(f["severity"])],
                                    placeholder="All")
        statuses = c3.multiselect("Measure status", [s for s in V.STATUS_ORDER if s in set(f["measure_status"])],
                                  placeholder="All statuses")
        search = c4.text_input("Search case ID", placeholder="e.g. A-10024").strip()
    if issues:
        f = f[f["issue"].isin(issues)]
    if severities:
        f = f[f["severity"].isin(severities)]
    if statuses:
        f = f[f["measure_status"].isin(statuses)]
    if search:
        f = f[f["case_id"].str.contains(search, case=False, regex=False)]

    left_out = f.loc[f["measure_status"].isin([V.MISSING_DATA, V.EXCLUDED]), "row_id"].nunique()
    st.write("")
    simple_tiles([
        (f"{len(f):,}", "Findings shown", "#3b5bdb", "#eef4ff", "#c7d7fe"),
        (f"{f['row_id'].nunique():,}", "Records affected", "#b77900", "#fffaeb", "#fde4a6"),
        (f"{left_out:,}", "Records left out of the measure", "#c4302b", "#fef3f2", "#fcc9c5"),
    ])
    st.write("")
    if f.empty:
        st.info("No findings match these filters.")
        return

    # Findings table
    with st.container(key="card_table"):
        head, button = st.columns([4, 1], vertical_alignment="center")
        head.markdown("<div class='card-title'>Findings</div>", unsafe_allow_html=True)
        head.caption("Click a row to open the record below.")
        table = f.rename(columns={"case_id": "Case ID", "practice_id": "Practice", "issue": "Issue",
                                  "severity": "Severity", "details": "Details", "measure_status": "Measure Status"})[
            ["Case ID", "Practice", "Issue", "Severity", "Details", "Measure Status"]].reset_index(drop=True)
        export = table.assign(**{"Suggested fix": f["rule_id"].map(V.RULE_ACTIONS).values})
        button.download_button("Download CSV", csv_safe(export), file_name="affected_records.csv",
                               mime="text/csv", icon=":material/download:", width="stretch")
        picked = st.dataframe(style_status(table), hide_index=True, width="stretch", height=380,
                              on_select="rerun", selection_mode="single-row", key="findings_table")

    # Record detail: the clicked row, or the first one
    selected = picked.selection.rows if picked and picked.selection else []
    first = f.iloc[selected[0]] if selected and selected[0] < len(f) else f.iloc[0]
    st.write("")
    with st.container(key="card_detail"):
        record_detail(first["practice_id"], first["case_id"], res)


# --------------------------------------------------------------------------- page 3
def chart_layout(fig: go.Figure, height: int, **kw) -> go.Figure:
    fig.update_layout(height=height, margin=dict(l=0, r=10, t=30, b=10), plot_bgcolor="white",
                      paper_bgcolor="white", font=dict(color="#344054", size=13), hoverlabel=dict(bgcolor="white"),
                      legend=dict(orientation="h", y=1.12, x=0, traceorder="normal"), **kw)
    fig.update_xaxes(gridcolor="#e7e7e7", zeroline=False)
    fig.update_yaxes(gridcolor="#e7e7e7", zeroline=False)
    return fig


def results_table(practices: pd.DataFrame) -> None:
    table = pd.DataFrame({
        "Practice": practices["practice_id"],
        "Result": practices["shown"].map({True: "Shown", False: "Hidden"}),
        "Rate": [f"{r:.1%}" if s else "–" for r, s in zip(practices["rate"], practices["shown"])],
        "Met / Included": [f"{m} / {i}" for m, i in zip(practices["met"], practices["included"])],
        "Reason hidden": practices["cause"].replace("", "–"),
    })
    style = {"Shown": "background-color:#e7f6ea;color:#0a6b1a", "Hidden": "background-color:#fde8e8;color:#a61b1b"}
    st.dataframe(table.style.map(lambda v: style.get(v, ""), subset=["Result"]), hide_index=True, width="stretch")


def monthly_status_chart(cases: pd.DataFrame) -> None:
    """Cases per month, colored by measure status. A sudden color change = a system change."""
    dated = cases.assign(month=pd.to_datetime(cases["date_of_service"], format="%Y-%m-%d", errors="coerce")
                         .dt.to_period("M")).dropna(subset=["month"])
    if dated.empty:
        st.info("No valid dates to chart.")
        return
    counts = (dated.groupby(["month", "measure_status"]).size().unstack(fill_value=0)
              .reindex(columns=V.STATUS_ORDER, fill_value=0).sort_index())
    months = [m.strftime("%b") for m in counts.index]
    fig = go.Figure()
    for status in V.STATUS_ORDER:
        fig.add_bar(x=months, y=counts[status], name=STATUS_LABELS[status],
                    marker=dict(color=STATUS_COLORS[status], line=dict(color="white", width=1)),
                    hovertemplate="%{x}<br>" + STATUS_LABELS[status] + ": %{y} cases<extra></extra>")
    fig.update_yaxes(title="Cases")
    chart_layout(fig, 300, barmode="stack")
    st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})
    missing_no_date = len(cases) - len(dated)
    if missing_no_date:
        st.caption(f"{missing_no_date} case(s) without a valid date are not shown in this chart.")


def page_measure() -> None:
    res = require_validated()
    practices = res["practices"]
    st.caption(f"A measure is shown only when a practice has at least {V.MIN_CASES} included cases. "
               "Uses the full year (the Period filter doesn't apply).")

    # 1. Every practice at a glance
    with st.container(key="card_results_table"):
        st.markdown("<div class='card-title'>Measure Results by Practice</div>", unsafe_allow_html=True)
        st.caption(f"{int(practices['shown'].sum())} of {len(practices)} practices have their measure shown.")
        results_table(practices)

    # 2. One practice in detail
    practice_id = pick_example_practice(res)
    result = practices.set_index("practice_id").loc[practice_id]
    cases = res["cases"][res["cases"]["practice_id"] == practice_id]
    issues = D.issue_summary(cases, res["findings"][res["findings"]["practice_id"] == practice_id])
    st.write("")
    with st.container(key="card_practice_detail"):
        st.markdown(f"<div class='card-title' style='font-size:1.3rem'>"
                    f"{escape(practice_label(practice_id))}</div>", unsafe_allow_html=True)
        if st.session_state.f_practice == ALL_PRACTICES:
            st.caption("Showing the practice that most needs attention. Pick another in the Practice filter.")
        if result["shown"]:
            st.success(f"**Measure shown: {result['rate']:.1%}** ({result['met']} of {result['included']} cases met)",
                       icon="✅")
        else:
            st.error(f"**Measure hidden: {result['cause'].lower()}**", icon="⛔")

        potential = int(result["included"]) + int(result["missing_data"]) + int(result["excluded"])
        simple_tiles([
            (f"{result['included']}", "Included now", "#0a8a1f" if result["shown"] else "#c4302b", "#f8fafc", "#e4e7ef"),
            (f"up to {potential}", "Included if data problems were fixed", "#3b5bdb", "#eef4ff", "#c7d7fe"),
            (f"{V.MIN_CASES}", "Minimum needed", "#101828", "#f8fafc", "#e4e7ef"),
        ])
        st.write("")

        left, right = st.columns([1.2, 1], gap="large")
        with left:
            st.markdown("**Cases by month**")
            monthly_status_chart(cases)
        with right:
            st.markdown("**Problems affecting this practice**")
            if issues.empty:
                st.success("No validation problems.", icon="✅")
            else:
                st.dataframe(issues.rename(columns={
                    "issue": "Problem", "records": "Records", "not_counted": "Left out of measure"})[
                    ["Problem", "Records", "Left out of measure"]], hide_index=True, width="stretch")


# --------------------------------------------------------------------------- navigation
PAGES = {
    "Submission Overview": ("Summary of the selected submission and its validation results",
                            page_overview, ":material/dashboard:", "overview"),
    "Investigate Records": ("Which records have problems, and what exactly is wrong",
                            page_investigate, ":material/search:", "investigate"),
    "Why Is My Measure Missing?": ("Why each practice's measure is shown or hidden",
                                   page_measure, ":material/help:", "measure"),
}

init_state()
nav = st.navigation([st.Page(func, title=title, icon=icon, url_path=path, default=(i == 0))
                     for i, (title, (_sub, func, icon, path)) in enumerate(PAGES.items())])
with st.sidebar:
    st.caption("Synthetic data only · Fictional demo measure · Not affiliated with any registry · "
               "Not for clinical or regulatory use.")
top_bar()
st.write("")
page_header(nav.title, PAGES[nav.title][0])
st.write("")
nav.run()
