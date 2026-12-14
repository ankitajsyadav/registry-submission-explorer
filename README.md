# Registry Submission Quality Explorer

> **Interview prototype. Synthetic data only. Fictional demonstration measure.
> Not affiliated with any registry. Not for clinical or regulatory use.**

A small Streamlit dashboard that answers one common registry support question:

> "We submitted our data, but our measure is missing (or lower than expected). Why?"

## Pages

1. **Submission Overview**: what arrived and how clean it is.
2. **Investigate Records**: which records have problems, and what exactly is wrong.
3. **Why Is My Measure Missing?**: why a practice's measure is not showing.

You can also **upload your own CSV submission** and run validation on it.

## Quick start

```bash
python -m venv .venv
.venv\Scripts\Activate.ps1        # Windows PowerShell
pip install -r requirements.txt
streamlit run app.py
```

## Status

Work in progress. Being built step by step.
