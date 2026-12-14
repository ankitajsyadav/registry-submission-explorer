"""Create the synthetic (fake) registry submission used by the dashboard.

Run:  python generate_data.py

Everything is invented: practices, facilities, providers, patients and values are
fictional. The layout is modelled on the kind of fields an anesthesia registry
submission typically contains, simplified for a demo. A fixed random seed means
every run produces exactly the same data.

Each row is one anesthesia case. Columns:
    case_id                unique ID for the case within a practice
    practice_id            practice (anesthesia group) that sent the case
    facility_id            hospital / surgery center where the case happened
    provider_id            anesthesia provider (fictional ID)
    date_of_service        date of the procedure (YYYY-MM-DD)
    patient_age            age in years
    patient_sex            M / F
    asa_class              patient health score, valid values 1-6
    anesthesia_type        General / MAC (sedation) / Regional / Neuraxial
    procedure_code         anesthesia procedure code (CPT-style, 5 digits)
    procedure_description  short description of the procedure
    anesthesia_start       YYYY-MM-DD HH:MM
    anesthesia_end         YYYY-MM-DD HH:MM
    measure_response       Y / N  -> was the demo care step (safety checklist) done?

Demo measure (fictional): of the SURGICAL procedures, what % had the safety checklist
completed? The procedure code decides eligibility: endoscopies and labor epidurals are
not surgical, so they are not eligible.

Five practices, each telling ONE simple story:
    PRAC-A  Export problem: procedure code is blank from 1 March onward
            -> eligibility unknown for most cases -> measure not shown.
    PRAC-B  Clean data -> measure shown.
    PRAC-C  Duplicate case IDs and missing dates of service -> those records excluded.
    PRAC-D  Clean but very small practice -> too few cases -> measure not shown.
    PRAC-E  Data-entry mistakes: end time before start time, invalid ASA class,
            missing measure response.
"""
from __future__ import annotations

import csv
import random
from datetime import date, datetime, timedelta
from pathlib import Path

SEED = 2026
REPORTING_YEAR = 2026
EXPORT_PROBLEM_START = date(2026, 3, 1)  # PRAC-A's procedure code goes blank from this date

COLUMNS = [
    "case_id", "practice_id", "facility_id", "provider_id", "date_of_service",
    "patient_age", "patient_sex", "asa_class", "anesthesia_type",
    "procedure_code", "procedure_description", "anesthesia_start", "anesthesia_end",
    "measure_response",
]

# practice_id: (name, number of cases, short prefix used in IDs)
PRACTICES = {
    "PRAC-A": ("Lakeview Anesthesia Associates", 140, "A"),
    "PRAC-B": ("Riverbend Surgical Anesthesia", 120, "B"),
    "PRAC-C": ("Summit Anesthesia Group", 110, "C"),
    "PRAC-D": ("Harbor Anesthesia Partners", 22, "D"),
    "PRAC-E": ("Valley Regional Anesthesia", 110, "E"),
}

# code: (description, usual anesthesia type, eligible for demo measure?, how common)
PROCEDURES = {
    "00790": ("Upper abdominal surgery (laparoscopic)", "General", True, 14),
    "00840": ("Lower abdominal surgery", "General", True, 12),
    "01400": ("Knee surgery", "Regional", True, 12),
    "01214": ("Hip replacement", "Neuraxial", True, 8),
    "00160": ("Nose / sinus surgery", "General", True, 6),
    "00400": ("Skin / soft tissue surgery", "General", True, 10),
    "00142": ("Eye (cataract) surgery", "MAC", True, 10),
    "00731": ("Upper GI endoscopy", "MAC", False, 12),
    "00811": ("Colonoscopy", "MAC", False, 10),
    "01967": ("Labor epidural", "Neuraxial", False, 6),
}
ELIGIBLE_PROCEDURES = {code for code, (_d, _t, eligible, _w) in PROCEDURES.items() if eligible}

DATA_DIR = Path(__file__).parent / "data"


def make_clean_cases(rng: random.Random, practice_id: str, n_cases: int, prefix: str) -> list[dict]:
    """Create n_cases correct records, spread evenly across the reporting year."""
    codes = list(PROCEDURES)
    weights = [PROCEDURES[c][3] for c in codes]
    cases = []
    for i in range(n_cases):
        day = date(REPORTING_YEAR, 1, 1) + timedelta(days=int(i * 365 / n_cases))
        code = rng.choices(codes, weights=weights)[0]
        description, anesthesia_type, _eligible, _w = PROCEDURES[code]
        if anesthesia_type == "Regional" and rng.random() < 0.4:
            anesthesia_type = "General"  # some knee cases are done under general
        start = datetime(day.year, day.month, day.day, rng.randint(7, 15), rng.choice([0, 15, 30, 45]))
        end = start + timedelta(minutes=rng.randint(20, 240))
        cases.append({
            "case_id": f"{prefix}-{10001 + i}",
            "practice_id": practice_id,
            "facility_id": f"FAC-{prefix}{rng.randint(1, 2)}",
            "provider_id": f"PRV-{prefix}{rng.randint(1, 8):02d}",
            "date_of_service": day.isoformat(),
            "patient_age": str(rng.randint(18, 89)),
            "patient_sex": rng.choice(["M", "F"]) if code != "01967" else "F",
            "asa_class": str(rng.choice([1, 2, 2, 3, 3, 4])),
            "anesthesia_type": anesthesia_type,
            "procedure_code": code,
            "procedure_description": description,
            "anesthesia_start": start.strftime("%Y-%m-%d %H:%M"),
            "anesthesia_end": end.strftime("%Y-%m-%d %H:%M"),
            "measure_response": "Y" if rng.random() < 0.85 else "N",
        })
    return cases


def add_problems(cases: list[dict], practice_id: str, rng: random.Random) -> list[dict]:
    """Deliberately break some records so the dashboard has something to find."""
    if practice_id == "PRAC-A":
        # Export/mapping change: the procedure fields stop coming through.
        for c in cases:
            if date.fromisoformat(c["date_of_service"]) >= EXPORT_PROBLEM_START:
                c["procedure_code"] = ""
                c["procedure_description"] = ""

    elif practice_id == "PRAC-C":
        # 6 cases sent twice (duplicate case ID) -> 12 rows affected.
        duplicated = rng.sample(range(len(cases)), 6)
        # 6 other cases with a missing date of service.
        others = [i for i in range(len(cases)) if i not in duplicated]
        for i in rng.sample(others, 6):
            cases[i]["date_of_service"] = ""
        result = []
        for i, c in enumerate(cases):
            result.append(c)
            if i in duplicated:
                result.append(dict(c))  # exact copy right after the original
        return result

    elif practice_id == "PRAC-E":
        picks = rng.sample(range(len(cases)), 17)
        for i in picks[:8]:  # end time before start time (times swapped)
            c = cases[i]
            c["anesthesia_start"], c["anesthesia_end"] = c["anesthesia_end"], c["anesthesia_start"]
        for i, bad in zip(picks[8:12], ["7", "0", "9", "7"]):  # ASA class outside 1-6
            cases[i]["asa_class"] = bad
        for i in picks[12:]:  # measure response left blank
            cases[i]["measure_response"] = ""

    return cases


def build_submission() -> list[dict]:
    rng = random.Random(SEED)
    rows = []
    for practice_id, (_name, n_cases, prefix) in PRACTICES.items():
        cases = make_clean_cases(rng, practice_id, n_cases, prefix)
        rows += add_problems(cases, practice_id, rng)
    return rows


def build_prac_a_resubmission() -> list[dict]:
    """PRAC-A after fixing their export: same cases, procedure fields restored.
    Used to demo the upload feature. (PRAC-A is generated first, so the same seed
    reproduces exactly the same cases.)"""
    rng = random.Random(SEED)
    _name, n_cases, prefix = PRACTICES["PRAC-A"]
    return make_clean_cases(rng, "PRAC-A", n_cases, prefix)


def write_csv(rows: list[dict], path: Path) -> None:
    path.parent.mkdir(exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    submission = build_submission()
    write_csv(submission, DATA_DIR / "demo_submission.csv")
    resubmission = build_prac_a_resubmission()
    write_csv(resubmission, DATA_DIR / "sample_upload_prac_a_fixed.csv")
    print(f"demo_submission.csv: {len(submission)} rows")
    print(f"sample_upload_prac_a_fixed.csv: {len(resubmission)} rows")
