"""
WHO Model Formulary Advisor — FastMCP server.

Exposes five tools that a connected MCP client (e.g. GitHub Copilot,
Claude Desktop) can call to reason over clinical drug queries:

  1. search_drug_monographs  – semantic search over WHO monograph corpus
  2. get_full_monograph       – retrieve a complete drug monograph by ID
  3. check_interactions       – look up known interactions between drugs
  4. generate_sql_query       – translate plain-language intent to SQL
  5. execute_sql_query        – run a read-only query against the patient DB

Agent reasoning flow (driven by the MCP client):
  clinical scenario
    → search_drug_monographs   (candidates)
    → get_full_monograph       (1-N calls)
    → check_interactions       (if polypharmacy)
    → generate_sql_query +
      execute_sql_query        (if patient history needed)
    → RECOMMEND | CONTRAINDICATED | USE WITH CAUTION
"""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv
from fastmcp import FastMCP

load_dotenv()

_CHROMA_PATH = Path(os.getenv("CHROMA_PATH", "./data/chroma"))
_DB_PATH = Path(os.getenv("DB_PATH", "./data/formulary.db"))

mcp = FastMCP(
    name="WHO Formulary Advisor",
    instructions=(
        "You are a clinical drug advisory agent using WHO Model Formulary data. "
        "Always follow this tool sequence:\n"
        "1. search_drug_monographs — find candidate drugs for the scenario\n"
        "2. get_full_monograph — retrieve full details (call for each candidate)\n"
        "3. check_interactions — if two or more drugs are involved\n"
        "4. generate_sql_query + execute_sql_query — only if patient-specific "
        "history is needed\n"
        "End every response with a structured recommendation:\n"
        "  RECOMMEND | CONTRAINDICATED | USE WITH CAUTION\n"
        "followed by clear clinical reasoning."
    ),
)


# ---------------------------------------------------------------------------
# Tool 1 — semantic search
# ---------------------------------------------------------------------------


@mcp.tool()
def search_drug_monographs(scenario: str) -> list[dict]:
    """
    Search the WHO Model Formulary corpus for drugs relevant to a clinical scenario.

    Use this as the **first step** for any drug advisory query. It performs
    semantic similarity search over all ingested WHO monograph text.

    Args:
        scenario: Free-text description of the clinical situation — symptoms,
                  diagnosis, or therapeutic intent.
                  Examples:
                    - "first-line antibiotics for community-acquired pneumonia in adults"
                    - "oral hypoglycaemic agents for type 2 diabetes with CKD"
                    - "anticoagulation after hip replacement"

    Returns:
        List of candidate dicts, each containing:
          - drug_id (str): canonical identifier to pass to get_full_monograph
          - name (str): display name
          - snippet (str): relevant excerpt from the monograph
          - score (float): relevance score 0-1 (higher = more relevant)
    """
    from who_formulary_advisor.chroma_store import get_chroma_store

    store = get_chroma_store(_CHROMA_PATH)
    return store.semantic_search(scenario)


# ---------------------------------------------------------------------------
# Tool 2 — full monograph retrieval
# ---------------------------------------------------------------------------


@mcp.tool()
def get_full_monograph(drug_id: str) -> dict:
    """
    Retrieve the complete WHO monograph for a specific drug.

    Call this after search_drug_monographs for each relevant candidate.
    Returns all structured fields needed for clinical reasoning.

    Args:
        drug_id: Canonical drug identifier returned by search_drug_monographs
                 (e.g. "amoxicillin", "metformin", "warfarin").
                 Use the exact drug_id value from the search results.

    Returns:
        Dict with keys:
          - drug_id, name
          - indications (list[str])
          - contraindications (list[str])
          - dosing (dict): adult/paediatric/renal/hepatic adjustments
          - adverse_effects (list[str])
          - interactions (list[str]): brief notes; use check_interactions for detail
          - pregnancy_notes (str)
          - lactation_notes (str)
          - storage (str)
          - who_essential (bool): whether on WHO Essential Medicines List
    """
    from who_formulary_advisor.sqlite_store import get_sqlite_store

    store = get_sqlite_store(_DB_PATH)
    return store.get_monograph(drug_id)


# ---------------------------------------------------------------------------
# Tool 3 — interaction checker
# ---------------------------------------------------------------------------


@mcp.tool()
def check_interactions(drugs: list[str]) -> list[dict]:
    """
    Check for known drug–drug interactions among a set of drugs.

    Call this whenever a patient scenario involves two or more drugs,
    or when get_full_monograph surfaces an interactions warning.

    Args:
        drugs: Two or more drug names or identifiers to check
               (e.g. ["warfarin", "aspirin", "ibuprofen"]).
               Names are matched case-insensitively against the formulary.

    Returns:
        List of interaction records (empty list if none found), each with:
          - drug_a (str)
          - drug_b (str)
          - severity (str): "major" | "moderate" | "minor"
          - mechanism (str): pharmacodynamic or pharmacokinetic explanation
          - clinical_consequence (str): what to watch for / do
    """
    from who_formulary_advisor.sqlite_store import get_sqlite_store

    store = get_sqlite_store(_DB_PATH)
    return store.get_interactions(drugs)


# ---------------------------------------------------------------------------
# Tool 4 — NL to SQL
# ---------------------------------------------------------------------------


@mcp.tool()
def generate_sql_query(intent: str) -> str:
    """
    Translate a plain-language data intent into a SQL query for the patient database.

    Use this before execute_sql_query when patient-specific data is needed
    (e.g. current medications, allergies, renal function, comorbidities).

    Patient database schema:
      patients(id, name, age, sex, weight_kg, renal_function_egfr, hepatic_status)
      conditions(id, patient_id, icd10_code, description, onset_date)
      medications(id, patient_id, drug_name, dose, frequency, start_date, end_date)
      allergies(id, patient_id, allergen, reaction_type, severity)

    Args:
        intent: Natural-language description of the desired patient data.
                Examples:
                  - "current active medications for patient 42"
                  - "all patients with penicillin allergy"
                  - "renal function and current drugs for patient 7"
                  - "patients over 65 with diabetes diagnosis"

    Returns:
        A read-only SQL SELECT string ready to pass to execute_sql_query.
    """
    from who_formulary_advisor.sql_generator import generate_sql

    return generate_sql(intent)


# ---------------------------------------------------------------------------
# Tool 5 — SQL execution
# ---------------------------------------------------------------------------


@mcp.tool()
def execute_sql_query(sql: str) -> list[dict]:
    """
    Execute a read-only SQL query against the patient history SQLite database.

    Only SELECT statements are permitted. Any DDL or DML (INSERT, UPDATE,
    DELETE, DROP, CREATE, ALTER, …) will be rejected with an error message.

    Always call generate_sql_query first unless you are confident in the
    exact schema and SQL syntax.

    Args:
        sql: A valid SQLite SELECT statement, typically produced by
             generate_sql_query.

    Returns:
        Query results as a list of row dicts (column name → value).
        Returns an empty list if no rows match.
    """
    from who_formulary_advisor.sqlite_store import get_sqlite_store

    store = get_sqlite_store(_DB_PATH)
    return store.execute_readonly(sql)


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
