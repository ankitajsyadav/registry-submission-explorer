"""Registry Submission Quality Explorer -- Streamlit dashboard.

Run:  streamlit run app.py

This file only DISPLAYS results. All rules and measure logic live in validation.py.
"""
from __future__ import annotations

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
.badge {background:#6d5dfc; color:#fff; font-size:.8rem; font-weight:600;
        padding:3px 12px; border-radius:999px; margin-left:10px; vertical-align:middle;}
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
.step-num {width:28px; height:28px; border-radius:50%; background:#c7cdf9; color:#fff; font-weight:700;
           display:flex; align-items:center; justify-content:center; flex-shrink:0;}
.step.active .step-num, .step-num.done {background:#4f46e5;}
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
    <h1>Registry Submission Quality Explorer <span class="badge">Interview Prototype</span></h1>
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


def steps_html(steps: list[tuple[str, str]], active: int = 1) -> str:
    html = ""
    for i, (title, text) in enumerate(steps):
        cls = "step active" if i == active else "step"
        num_cls = "step-num done" if i < active else "step-num"
        html += (f"<div class='{cls}'><div class='{num_cls}'>{i + 1}</div><div>"
                 f"<div class='step-title'>{escape(title)}</div><div class='step-text'>{escape(text)}</div></div></div>")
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
            st.markdown(f"<div class='card-title'>Investigation: {escape(practice_label(practice_id))}</div>",
                        unsafe_allow_html=True)
            st.markdown(steps_html([("Participant issue", f"“{d['ticket']}”"),
                                    ("Investigation findings", d["finding"]),
                                    ("Recommended action", d["action"])]), unsafe_allow_html=True)
        with t2:
            st.markdown(f"**{escape(d['takeaway'])}**")
            if not d["issues"].empty:
                st.markdown("Which problems actually affect the measure?")
                st.dataframe(d["issues"].rename(columns={
                    "issue": "Problem", "severity": "Severity", "records": "Records",
                    "not_counted": "Left out of measure"})[["Problem", "Severity", "Records", "Left out of measure"]],
                    hide_index=True, width="stretch")
        with t3:
            st.markdown("\n".join(f"{i}. {escape(s)}" for i, s in enumerate(d["next_steps"], 1)))
        st.caption("Generated from the data: every number, date and recommendation is calculated from the "
                   "selected submission (full year).")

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


# --------------------------------------------------------------------------- pages 2 and 3 (next steps)
def page_investigate() -> None:
    require_validated()
    st.info("Coming in the next step: filter and inspect individual records.", icon="🚧")


def page_measure() -> None:
    require_validated()
    st.info("Coming in a later step: why each practice's measure is shown or missing.", icon="🚧")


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
