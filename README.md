# Registry Submission Quality Explorer

> **Interview prototype. Synthetic data only. Fictional demonstration measure.
> Not affiliated with any registry. Not for clinical or regulatory use.**

A Streamlit dashboard that answers one common registry support question:

## Streamlit URL: https://registry-submission-explorer.streamlit.app/

> "We submitted our data, but our measure is missing (or lower than expected). Why?"

## Pages

1. **Submission Overview**: what arrived and how clean it is. Shows summary tiles, the most common
   problems, how cases split across measure statuses, and an example investigation.
2. **Investigate Records**: which records have problems and exactly what is wrong. You can filter,
   open a record with the problem fields highlighted, and download the list for the practice.
3. **Why Is My Measure Missing?**: a results table for every practice (shown or hidden, and why), plus a
   practice view with a what-if, cases by month and the problems that affect the measure.

**Upload:** add your own CSV submission (same 14 columns as the demo file) and click **Run Validation**.

## Quick start

```bash
python -m venv .venv
.venv\Scripts\Activate.ps1        # Windows PowerShell
pip install -r requirements.txt
streamlit run app.py
python -m pytest                  # automated checks
```

## How it works

```
generate_data.py   creates the synthetic submission (5 practices, 508 cases)
        │
validation.py      1. validate()          → one row per problem found (6 rules)
                   2. classify_cases()    → one measure status per case
                   3. practice_results()  → one measure result per practice
        │
diagnosis.py       turns the results into a plain-language investigation (rule-based)
        │
app.py             the dashboard: only displays what the files above work out
```

The submitted data is never changed. Validation only describes it.

## Data

Each row is one anesthesia case: practice, facility, provider, date of service, patient age and sex,
ASA class, anesthesia type, procedure code and description, anesthesia start and end, and a measure
response (Y/N). The layout is modelled on the kind of fields an anesthesia registry submission typically
contains. It is simplified, and every value is synthetic.

| Practice | Story | Measure |
|---|---|---|
| PRAC-A | Export problem: procedure code blank from 1 March (117 cases) | Hidden: missing data |
| PRAC-B | Clean data | Shown |
| PRAC-C | Duplicate case IDs and missing dates of service | Shown, 18 records excluded |
| PRAC-D | Clean, but a small practice | Hidden: low volume |
| PRAC-E | Data-entry errors (swapped times, invalid ASA class, blank responses) | Shown, with warnings |

`data/sample_upload_prac_a_fixed.csv` is PRAC-A after fixing its export. Upload it to see the measure appear.

## Rules

| Rule | Problem | Severity |
|---|---|---|
| V1 | Missing or duplicate case ID | Blocking |
| V2 | Missing or invalid date of service | Blocking |
| V3 | End time before start time | Warning |
| V4 | Invalid ASA class (must be 1–6) | Warning |
| V5 | Missing procedure code | Warning |
| V6 | Missing or invalid measure response (must be Y/N) | Warning |

**Blocking** means the record can't be used. **Warning** means the record is accepted but needs review.

## Demo measure (fictional)

*Of the surgical procedures, what percentage had the safety checklist completed?*

Each case gets exactly one status, checked in this order:

1. **Excluded**: has a blocking problem
2. **Missing data**: procedure code blank (eligibility unknown)
3. **Not eligible**: not a surgical procedure (endoscopy, colonoscopy, labor epidural)
4. **Missing data**: measure response blank
5. **Included**: counted as **Met** (Y) or **Not met** (N)

A practice's result (Met ÷ Included) is shown only when it has **at least 30 included cases**.
Missing data is not the same as "not met": those cases are simply not counted.

## Limitations

- The rules, the measure, the procedure list and the minimum-case threshold are invented to illustrate the workflow.
- The app runs locally on in-memory data. It has no login, database or audit trail.
- It is not an official registry tool or a regulatory reporting system.
