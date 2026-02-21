"""
Seed the patient history database with demo data.

Creates a small but realistic set of patients with conditions,
medications, and allergies for testing the advisory tools.

Usage:
    uv run python scripts/seed_patients.py
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

# Allow running from repo root without installing the package
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from dotenv import load_dotenv

load_dotenv()

from who_formulary_advisor.sqlite_store import get_sqlite_store

_DB_PATH = Path(os.getenv("DB_PATH", "./data/formulary.db"))


PATIENTS = [
    {
        "id": 1,
        "name": "Alice Mbeki",
        "age": 68,
        "sex": "F",
        "weight_kg": 72.0,
        "renal_function_egfr": 45.0,  # CKD stage 3a
        "hepatic_status": "normal",
    },
    {
        "id": 2,
        "name": "Ben Okafor",
        "age": 45,
        "sex": "M",
        "weight_kg": 88.5,
        "renal_function_egfr": 78.0,
        "hepatic_status": "mild",
    },
    {
        "id": 3,
        "name": "Carla Nguyen",
        "age": 32,
        "sex": "F",
        "weight_kg": 60.0,
        "renal_function_egfr": 95.0,
        "hepatic_status": "normal",
    },
    {
        "id": 4,
        "name": "David Santos",
        "age": 75,
        "sex": "M",
        "weight_kg": 65.0,
        "renal_function_egfr": 28.0,  # CKD stage 4
        "hepatic_status": "normal",
    },
    {
        "id": 5,
        "name": "Emeka Osei",
        "age": 52,
        "sex": "M",
        "weight_kg": 95.0,
        "renal_function_egfr": 62.0,
        "hepatic_status": "moderate",
    },
]

CONDITIONS = [
    # Alice — T2DM + hypertension
    {"patient_id": 1, "icd10_code": "E11", "description": "Type 2 diabetes mellitus", "onset_date": "2018-03-15"},
    {"patient_id": 1, "icd10_code": "I10", "description": "Essential hypertension", "onset_date": "2016-07-20"},
    {"patient_id": 1, "icd10_code": "N18.3", "description": "Chronic kidney disease stage 3", "onset_date": "2021-01-10"},
    # Ben — T2DM + dyslipidaemia
    {"patient_id": 2, "icd10_code": "E11", "description": "Type 2 diabetes mellitus", "onset_date": "2020-05-01"},
    {"patient_id": 2, "icd10_code": "E78.5", "description": "Hyperlipidaemia", "onset_date": "2020-05-01"},
    # Carla — asthma
    {"patient_id": 3, "icd10_code": "J45.0", "description": "Predominantly allergic asthma", "onset_date": "2010-08-12"},
    # David — heart failure + AF + CKD 4
    {"patient_id": 4, "icd10_code": "I50.0", "description": "Congestive heart failure", "onset_date": "2019-11-03"},
    {"patient_id": 4, "icd10_code": "I48.0", "description": "Atrial fibrillation (paroxysmal)", "onset_date": "2022-02-18"},
    {"patient_id": 4, "icd10_code": "N18.4", "description": "Chronic kidney disease stage 4", "onset_date": "2023-06-05"},
    # Emeka — liver cirrhosis + T2DM
    {"patient_id": 5, "icd10_code": "K74.6", "description": "Liver cirrhosis (unspecified)", "onset_date": "2021-09-20"},
    {"patient_id": 5, "icd10_code": "E11", "description": "Type 2 diabetes mellitus", "onset_date": "2019-04-14"},
]

MEDICATIONS = [
    # Alice
    {"patient_id": 1, "drug_name": "metformin", "dose": "500 mg", "frequency": "twice daily", "start_date": "2018-03-20", "end_date": None},
    {"patient_id": 1, "drug_name": "lisinopril", "dose": "10 mg", "frequency": "once daily", "start_date": "2016-08-01", "end_date": None},
    {"patient_id": 1, "drug_name": "amlodipine", "dose": "5 mg", "frequency": "once daily", "start_date": "2020-01-15", "end_date": None},
    # Ben
    {"patient_id": 2, "drug_name": "metformin", "dose": "1000 mg", "frequency": "twice daily", "start_date": "2020-05-10", "end_date": None},
    {"patient_id": 2, "drug_name": "atorvastatin", "dose": "40 mg", "frequency": "once at night", "start_date": "2020-05-10", "end_date": None},
    {"patient_id": 2, "drug_name": "aspirin", "dose": "75 mg", "frequency": "once daily", "start_date": "2021-03-01", "end_date": None},
    # Carla
    {"patient_id": 3, "drug_name": "salbutamol", "dose": "100 mcg/puff", "frequency": "as needed", "start_date": "2010-08-20", "end_date": None},
    {"patient_id": 3, "drug_name": "beclometasone", "dose": "200 mcg", "frequency": "twice daily", "start_date": "2012-01-05", "end_date": None},
    # David
    {"patient_id": 4, "drug_name": "warfarin", "dose": "3 mg", "frequency": "once daily", "start_date": "2022-02-20", "end_date": None},
    {"patient_id": 4, "drug_name": "furosemide", "dose": "40 mg", "frequency": "once daily", "start_date": "2019-11-10", "end_date": None},
    {"patient_id": 4, "drug_name": "bisoprolol", "dose": "2.5 mg", "frequency": "once daily", "start_date": "2019-11-10", "end_date": None},
    {"patient_id": 4, "drug_name": "digoxin", "dose": "62.5 mcg", "frequency": "once daily", "start_date": "2022-06-01", "end_date": None},
    # Emeka
    {"patient_id": 5, "drug_name": "spironolactone", "dose": "100 mg", "frequency": "once daily", "start_date": "2021-10-01", "end_date": None},
    {"patient_id": 5, "drug_name": "propranolol", "dose": "40 mg", "frequency": "twice daily", "start_date": "2021-10-01", "end_date": None},
    {"patient_id": 5, "drug_name": "glipizide", "dose": "5 mg", "frequency": "once daily before breakfast", "start_date": "2022-01-15", "end_date": None},
    # Historic (ended)
    {"patient_id": 2, "drug_name": "glibenclamide", "dose": "5 mg", "frequency": "once daily", "start_date": "2020-05-10", "end_date": "2021-02-28"},
]

ALLERGIES = [
    {"patient_id": 1, "allergen": "penicillin", "reaction_type": "urticaria", "severity": "moderate"},
    {"patient_id": 2, "allergen": "sulfonamides", "reaction_type": "rash", "severity": "mild"},
    {"patient_id": 3, "allergen": "aspirin", "reaction_type": "bronchospasm", "severity": "severe"},
    {"patient_id": 4, "allergen": "penicillin", "reaction_type": "anaphylaxis", "severity": "severe"},
    {"patient_id": 5, "allergen": "cephalosporins", "reaction_type": "rash", "severity": "mild"},
]


def seed(db_path: Path = _DB_PATH) -> None:
    db = get_sqlite_store(db_path)

    print(f"[seed] Writing to {db_path}")

    for p in PATIENTS:
        db.insert_patient(p)
    print(f"[seed] Inserted {len(PATIENTS)} patients.")

    for c in CONDITIONS:
        db.insert_condition(c)
    print(f"[seed] Inserted {len(CONDITIONS)} conditions.")

    for m in MEDICATIONS:
        db.insert_medication(m)
    print(f"[seed] Inserted {len(MEDICATIONS)} medications.")

    for a in ALLERGIES:
        db.insert_allergy(a)
    print(f"[seed] Inserted {len(ALLERGIES)} allergies.")

    print("[seed] Done.")


if __name__ == "__main__":
    seed()
