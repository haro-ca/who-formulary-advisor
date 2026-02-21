"""
SQLite store — DDL, read helpers, and write helpers for:
  • drug_monographs   structured formulary fields
  • interactions      drug–drug interaction pairs
  • patients          demo patient registry
  • conditions        patient diagnoses
  • medications       current/past prescriptions
  • allergies         known drug/substance allergies
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path
from typing import Any

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

# ---------------------------------------------------------------------------
# DDL
# ---------------------------------------------------------------------------

DDL = """
CREATE TABLE IF NOT EXISTS drug_monographs (
    drug_id             TEXT PRIMARY KEY,
    name                TEXT NOT NULL,
    indications         TEXT,   -- JSON array
    contraindications   TEXT,   -- JSON array
    dosing_adult        TEXT,
    dosing_paediatric   TEXT,
    dosing_renal        TEXT,
    dosing_hepatic      TEXT,
    adverse_effects     TEXT,   -- JSON array
    pregnancy_notes     TEXT,
    lactation_notes     TEXT,
    storage             TEXT,
    who_essential       INTEGER DEFAULT 0,
    raw_text            TEXT
);

CREATE TABLE IF NOT EXISTS interactions (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    drug_a              TEXT NOT NULL,
    drug_b              TEXT NOT NULL,
    severity            TEXT CHECK(severity IN ('major','moderate','minor')),
    mechanism           TEXT,
    clinical_consequence TEXT,
    UNIQUE(drug_a, drug_b)
);

CREATE TABLE IF NOT EXISTS patients (
    id                      INTEGER PRIMARY KEY,
    name                    TEXT NOT NULL,
    age                     INTEGER,
    sex                     TEXT CHECK(sex IN ('M','F','other')),
    weight_kg               REAL,
    renal_function_egfr     REAL,  -- mL/min/1.73m²
    hepatic_status          TEXT   -- 'normal','mild','moderate','severe'
);

CREATE TABLE IF NOT EXISTS conditions (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    patient_id  INTEGER REFERENCES patients(id),
    icd10_code  TEXT,
    description TEXT,
    onset_date  TEXT   -- ISO-8601
);

CREATE TABLE IF NOT EXISTS medications (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    patient_id  INTEGER REFERENCES patients(id),
    drug_name   TEXT NOT NULL,
    dose        TEXT,
    frequency   TEXT,
    start_date  TEXT,
    end_date    TEXT   -- NULL means currently active
);

CREATE TABLE IF NOT EXISTS allergies (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    patient_id    INTEGER REFERENCES patients(id),
    allergen      TEXT NOT NULL,
    reaction_type TEXT,
    severity      TEXT CHECK(severity IN ('mild','moderate','severe'))
);
"""

# SQL keywords that indicate a write operation — we block these
_WRITE_KEYWORDS = re.compile(
    r"\b(INSERT|UPDATE|DELETE|DROP|CREATE|ALTER|REPLACE|TRUNCATE|ATTACH|DETACH|PRAGMA)\b",
    re.IGNORECASE,
)


class SQLiteStore:
    """Thin SQLAlchemy wrapper around the formulary + patient SQLite database."""

    def __init__(self, db_path: Path) -> None:
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self._engine: Engine = create_engine(
            f"sqlite:///{db_path}",
            connect_args={"check_same_thread": False},
        )
        self._init_db()

    # ------------------------------------------------------------------
    # Setup
    # ------------------------------------------------------------------

    def _init_db(self) -> None:
        with self._engine.begin() as conn:
            for statement in DDL.strip().split(";"):
                stmt = statement.strip()
                if stmt:
                    conn.execute(text(stmt))

    # ------------------------------------------------------------------
    # Tool read helpers
    # ------------------------------------------------------------------

    def get_monograph(self, drug_id: str) -> dict[str, Any]:
        """Return the monograph row for *drug_id*, or a not-found dict."""
        import json

        with self._engine.connect() as conn:
            row = conn.execute(
                text("SELECT * FROM drug_monographs WHERE drug_id = :id"),
                {"id": drug_id.lower().strip()},
            ).mappings().first()

        if row is None:
            return {
                "error": f"No monograph found for '{drug_id}'. "
                "Run ingestion or check the drug_id spelling."
            }

        result = dict(row)
        # Decode JSON-encoded list fields
        for field in ("indications", "contraindications", "adverse_effects"):
            raw = result.get(field)
            if raw:
                try:
                    result[field] = json.loads(raw)
                except (ValueError, TypeError):
                    result[field] = [raw]
            else:
                result[field] = []

        result["who_essential"] = bool(result.get("who_essential"))
        return result

    def get_interactions(self, drugs: list[str]) -> list[dict[str, Any]]:
        """Return all known interaction pairs among *drugs*."""
        normalised = [d.lower().strip() for d in drugs]
        results: list[dict[str, Any]] = []

        with self._engine.connect() as conn:
            for i, a in enumerate(normalised):
                for b in normalised[i + 1 :]:
                    rows = conn.execute(
                        text(
                            """
                            SELECT * FROM interactions
                            WHERE (drug_a = :a AND drug_b = :b)
                               OR (drug_a = :b AND drug_b = :a)
                            """
                        ),
                        {"a": a, "b": b},
                    ).mappings().all()
                    results.extend(dict(r) for r in rows)

        return results

    def execute_readonly(self, sql: str) -> list[dict[str, Any]]:
        """
        Execute *sql* and return rows as a list of dicts.

        Raises ValueError for any non-SELECT statement.
        """
        stripped = sql.strip()
        if not stripped.upper().startswith("SELECT"):
            raise ValueError(
                "Only SELECT statements are allowed. "
                f"Received: {stripped[:80]!r}"
            )
        if _WRITE_KEYWORDS.search(stripped):
            raise ValueError(
                "Query contains forbidden keywords. Only read-only SELECT is permitted."
            )

        with self._engine.connect() as conn:
            rows = conn.execute(text(stripped)).mappings().all()

        return [dict(r) for r in rows]

    # ------------------------------------------------------------------
    # Write helpers (used by ingest.py and seed_patients.py only)
    # ------------------------------------------------------------------

    def upsert_monograph(self, data: dict[str, Any]) -> None:
        import json

        row = dict(data)
        for field in ("indications", "contraindications", "adverse_effects"):
            val = row.get(field, [])
            if isinstance(val, list):
                row[field] = json.dumps(val)

        with self._engine.begin() as conn:
            conn.execute(
                text(
                    """
                    INSERT INTO drug_monographs
                        (drug_id, name, indications, contraindications,
                         dosing_adult, dosing_paediatric, dosing_renal, dosing_hepatic,
                         adverse_effects, pregnancy_notes, lactation_notes,
                         storage, who_essential, raw_text)
                    VALUES
                        (:drug_id, :name, :indications, :contraindications,
                         :dosing_adult, :dosing_paediatric, :dosing_renal, :dosing_hepatic,
                         :adverse_effects, :pregnancy_notes, :lactation_notes,
                         :storage, :who_essential, :raw_text)
                    ON CONFLICT(drug_id) DO UPDATE SET
                        name = excluded.name,
                        indications = excluded.indications,
                        contraindications = excluded.contraindications,
                        dosing_adult = excluded.dosing_adult,
                        dosing_paediatric = excluded.dosing_paediatric,
                        dosing_renal = excluded.dosing_renal,
                        dosing_hepatic = excluded.dosing_hepatic,
                        adverse_effects = excluded.adverse_effects,
                        pregnancy_notes = excluded.pregnancy_notes,
                        lactation_notes = excluded.lactation_notes,
                        storage = excluded.storage,
                        who_essential = excluded.who_essential,
                        raw_text = excluded.raw_text
                    """
                ),
                {
                    "drug_id": row.get("drug_id", ""),
                    "name": row.get("name", ""),
                    "indications": row.get("indications", "[]"),
                    "contraindications": row.get("contraindications", "[]"),
                    "dosing_adult": row.get("dosing_adult", ""),
                    "dosing_paediatric": row.get("dosing_paediatric", ""),
                    "dosing_renal": row.get("dosing_renal", ""),
                    "dosing_hepatic": row.get("dosing_hepatic", ""),
                    "adverse_effects": row.get("adverse_effects", "[]"),
                    "pregnancy_notes": row.get("pregnancy_notes", ""),
                    "lactation_notes": row.get("lactation_notes", ""),
                    "storage": row.get("storage", ""),
                    "who_essential": int(row.get("who_essential", 0)),
                    "raw_text": row.get("raw_text", ""),
                },
            )

    def upsert_interaction(self, data: dict[str, Any]) -> None:
        with self._engine.begin() as conn:
            conn.execute(
                text(
                    """
                    INSERT INTO interactions
                        (drug_a, drug_b, severity, mechanism, clinical_consequence)
                    VALUES
                        (:drug_a, :drug_b, :severity, :mechanism, :clinical_consequence)
                    ON CONFLICT(drug_a, drug_b) DO UPDATE SET
                        severity = excluded.severity,
                        mechanism = excluded.mechanism,
                        clinical_consequence = excluded.clinical_consequence
                    """
                ),
                data,
            )

    def insert_patient(self, data: dict[str, Any]) -> None:
        with self._engine.begin() as conn:
            conn.execute(
                text(
                    """
                    INSERT OR REPLACE INTO patients
                        (id, name, age, sex, weight_kg,
                         renal_function_egfr, hepatic_status)
                    VALUES
                        (:id, :name, :age, :sex, :weight_kg,
                         :renal_function_egfr, :hepatic_status)
                    """
                ),
                data,
            )

    def insert_condition(self, data: dict[str, Any]) -> None:
        with self._engine.begin() as conn:
            conn.execute(
                text(
                    """
                    INSERT INTO conditions
                        (patient_id, icd10_code, description, onset_date)
                    VALUES (:patient_id, :icd10_code, :description, :onset_date)
                    """
                ),
                data,
            )

    def insert_medication(self, data: dict[str, Any]) -> None:
        with self._engine.begin() as conn:
            conn.execute(
                text(
                    """
                    INSERT INTO medications
                        (patient_id, drug_name, dose, frequency, start_date, end_date)
                    VALUES
                        (:patient_id, :drug_name, :dose, :frequency,
                         :start_date, :end_date)
                    """
                ),
                data,
            )

    def insert_allergy(self, data: dict[str, Any]) -> None:
        with self._engine.begin() as conn:
            conn.execute(
                text(
                    """
                    INSERT INTO allergies
                        (patient_id, allergen, reaction_type, severity)
                    VALUES (:patient_id, :allergen, :reaction_type, :severity)
                    """
                ),
                data,
            )


@lru_cache(maxsize=1)
def get_sqlite_store(db_path: Path) -> SQLiteStore:
    """Return a singleton SQLiteStore for the given path."""
    return SQLiteStore(db_path)
