"""
Natural-language → SQL generator for the patient history database.

Strategy: template-matching on key phrases extracted from the intent string.
If no template matches, a schema-hinted fallback SQL is returned so the
calling MCP client (LLM) can further refine it.

Patient DB schema (for reference and for embedding into the fallback hint):
  patients(id, name, age, sex, weight_kg, renal_function_egfr, hepatic_status)
  conditions(id, patient_id, icd10_code, description, onset_date)
  medications(id, patient_id, drug_name, dose, frequency, start_date, end_date)
  allergies(id, patient_id, allergen, reaction_type, severity)
"""

from __future__ import annotations

import re

# ---------------------------------------------------------------------------
# Template rules — list of (pattern, sql_template) pairs.
# Patterns are matched case-insensitively against the intent string.
# Named groups (?P<name>...) are extracted and substituted into the SQL.
# ---------------------------------------------------------------------------

_TEMPLATES: list[tuple[re.Pattern, str]] = [
    # current / active medications for a patient
    (
        re.compile(
            r"(current|active)\s+medications?\s+for\s+patient\s+(?P<pid>\d+)",
            re.I,
        ),
        (
            "SELECT m.drug_name, m.dose, m.frequency, m.start_date "
            "FROM medications m "
            "WHERE m.patient_id = {pid} AND m.end_date IS NULL "
            "ORDER BY m.start_date DESC"
        ),
    ),
    # all medications (including past) for a patient
    (
        re.compile(
            r"(all\s+)?medications?\s+for\s+patient\s+(?P<pid>\d+)",
            re.I,
        ),
        (
            "SELECT m.drug_name, m.dose, m.frequency, m.start_date, m.end_date "
            "FROM medications m "
            "WHERE m.patient_id = {pid} "
            "ORDER BY m.start_date DESC"
        ),
    ),
    # allergies for a patient
    (
        re.compile(
            r"allergies\s+for\s+patient\s+(?P<pid>\d+)",
            re.I,
        ),
        (
            "SELECT a.allergen, a.reaction_type, a.severity "
            "FROM allergies a "
            "WHERE a.patient_id = {pid}"
        ),
    ),
    # conditions / diagnoses for a patient
    (
        re.compile(
            r"(conditions?|diagnoses?)\s+for\s+patient\s+(?P<pid>\d+)",
            re.I,
        ),
        (
            "SELECT c.icd10_code, c.description, c.onset_date "
            "FROM conditions c "
            "WHERE c.patient_id = {pid} "
            "ORDER BY c.onset_date DESC"
        ),
    ),
    # full patient profile
    (
        re.compile(
            r"(profile|details?|info(rmation)?)\s+for\s+patient\s+(?P<pid>\d+)",
            re.I,
        ),
        (
            "SELECT p.id, p.name, p.age, p.sex, p.weight_kg, "
            "p.renal_function_egfr, p.hepatic_status "
            "FROM patients p WHERE p.id = {pid}"
        ),
    ),
    # renal function for a patient
    (
        re.compile(
            r"renal\s+(function|egfr)\s+(for\s+)?patient\s+(?P<pid>\d+)",
            re.I,
        ),
        (
            "SELECT p.id, p.name, p.renal_function_egfr, p.hepatic_status "
            "FROM patients p WHERE p.id = {pid}"
        ),
    ),
    # patients with a specific allergy (e.g. penicillin allergy)
    (
        re.compile(
            r"patients?\s+with\s+(?P<allergen>\w+)\s+allergy",
            re.I,
        ),
        (
            "SELECT p.id, p.name, a.allergen, a.reaction_type, a.severity "
            "FROM patients p "
            "JOIN allergies a ON a.patient_id = p.id "
            "WHERE LOWER(a.allergen) LIKE LOWER('%{allergen}%')"
        ),
    ),
    # patients on a specific drug
    (
        re.compile(
            r"patients?\s+(on|taking|using|prescribed)\s+(?P<drug>[\w\s\-]+?)(\s+currently|\s+now)?$",
            re.I,
        ),
        (
            "SELECT p.id, p.name, m.drug_name, m.dose, m.frequency, m.start_date "
            "FROM patients p "
            "JOIN medications m ON m.patient_id = p.id "
            "WHERE LOWER(m.drug_name) LIKE LOWER('%{drug}%') AND m.end_date IS NULL"
        ),
    ),
    # patients over/under a given age
    (
        re.compile(
            r"patients?\s+(over|older\s+than|>)\s+(?P<age>\d+)",
            re.I,
        ),
        (
            "SELECT p.id, p.name, p.age, p.sex "
            "FROM patients p WHERE p.age > {age}"
        ),
    ),
    (
        re.compile(
            r"patients?\s+(under|younger\s+than|<)\s+(?P<age>\d+)",
            re.I,
        ),
        (
            "SELECT p.id, p.name, p.age, p.sex "
            "FROM patients p WHERE p.age < {age}"
        ),
    ),
]

# ---------------------------------------------------------------------------
# Schema hint returned when no template matches
# ---------------------------------------------------------------------------

_SCHEMA_HINT = """\
-- No template matched. Schema for reference:
-- patients(id, name, age, sex, weight_kg, renal_function_egfr, hepatic_status)
-- conditions(id, patient_id, icd10_code, description, onset_date)
-- medications(id, patient_id, drug_name, dose, frequency, start_date, end_date)
-- allergies(id, patient_id, allergen, reaction_type, severity)
--
-- TODO: write your SELECT query here based on the intent:
-- {intent}
SELECT 'No template matched — please write a custom SELECT query' AS message;
"""


def generate_sql(intent: str) -> str:
    """
    Match *intent* against known templates and return the best SQL string.

    Falls back to a schema-hinted comment stub that the calling LLM can
    use to write a custom query.
    """
    for pattern, template in _TEMPLATES:
        match = pattern.search(intent)
        if match:
            groups = match.groupdict()
            # Strip whitespace from captured groups
            groups = {k: v.strip() if v else v for k, v in groups.items()}
            return template.format(**groups)

    return _SCHEMA_HINT.format(intent=intent)
