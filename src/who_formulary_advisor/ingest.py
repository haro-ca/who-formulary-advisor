"""
WHO Model Formulary ingestion pipeline.

Reads data/WHO-doc.pdf, segments text into per-drug sections,
parses structured fields, and writes to both:
  • ChromaDB  — for semantic search (search_drug_monographs tool)
  • SQLite    — for structured retrieval (get_full_monograph tool)

Usage:
    uv run python -m who_formulary_advisor.ingest

Environment variables (via .env):
    PDF_PATH    path to WHO-doc.pdf   (default: ./data/WHO-doc.pdf)
    CHROMA_PATH path to chromadb dir  (default: ./data/chroma)
    DB_PATH     path to .db file      (default: ./data/formulary.db)
"""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path

import polars as pl
import pdfplumber
from dotenv import load_dotenv

load_dotenv()

_PDF_PATH = Path(os.getenv("PDF_PATH", "./data/WHO-doc.pdf"))
_CHROMA_PATH = Path(os.getenv("CHROMA_PATH", "./data/chroma"))
_DB_PATH = Path(os.getenv("DB_PATH", "./data/formulary.db"))

# ---------------------------------------------------------------------------
# PDF text extraction
# ---------------------------------------------------------------------------

# The WHO Model Formulary uses ALL-CAPS section headings for drug names.
# We detect them by the pattern: line in all-caps with ≥ 3 chars, possibly
# followed by dosage form info on the same line.
_DRUG_HEADING = re.compile(r"^([A-Z][A-Z\s\-\(\)\/]{2,})$")

# Sub-section labels found inside each monograph
_SECTION_LABELS: list[tuple[str, str]] = [
    ("indications", r"Indications?"),
    ("contraindications", r"Contra[- ]?indications?"),
    ("dosing_adult", r"Dosage (and administration|in adults?)"),
    ("dosing_paediatric", r"Dosage in children|Paediatric dose"),
    ("dosing_renal", r"Renal impairment|Dosage in renal"),
    ("dosing_hepatic", r"Hepatic impairment|Dosage in hepatic"),
    ("adverse_effects", r"Adverse (effects?|reactions?)"),
    ("pregnancy_notes", r"Pregnancy"),
    ("lactation_notes", r"Breastfeeding|Lactation"),
    ("interactions", r"Interactions?"),
    ("storage", r"Storage"),
]
_SECTION_RE = {
    key: re.compile(pattern, re.IGNORECASE) for key, pattern in _SECTION_LABELS
}


def extract_text_from_pdf(pdf_path: Path) -> str:
    """Return concatenated plain text from all pages."""
    pages: list[str] = []
    with pdfplumber.open(pdf_path) as pdf:
        for page in pdf.pages:
            page_text = page.extract_text(x_tolerance=2, y_tolerance=2)
            if page_text:
                pages.append(page_text)
    return "\n".join(pages)


# ---------------------------------------------------------------------------
# Drug section segmentation
# ---------------------------------------------------------------------------


def segment_into_drug_sections(full_text: str) -> list[tuple[str, str]]:
    """
    Split *full_text* into (drug_name, section_text) pairs.

    Heuristic: new drug section starts when a line matches _DRUG_HEADING,
    is ≥ 3 chars, and is preceded by a blank line.
    """
    lines = full_text.splitlines()
    sections: list[tuple[str, str]] = []
    current_name: str | None = None
    current_lines: list[str] = []

    for i, line in enumerate(lines):
        stripped = line.strip()
        # Detect heading: all-caps, previous line blank or line number, ≥ 3 chars
        prev_blank = i == 0 or lines[i - 1].strip() == ""
        if prev_blank and _DRUG_HEADING.match(stripped) and len(stripped) >= 3:
            # Save previous section
            if current_name and current_lines:
                sections.append((current_name, "\n".join(current_lines)))
            current_name = stripped.title()
            current_lines = [stripped]
        elif current_name is not None:
            current_lines.append(line)

    # Flush last section
    if current_name and current_lines:
        sections.append((current_name, "\n".join(current_lines)))

    return sections


# ---------------------------------------------------------------------------
# Structured field parsing
# ---------------------------------------------------------------------------


def parse_section_fields(drug_name: str, section_text: str) -> dict:
    """
    Extract structured fields from a drug section's raw text using Polars
    for list/table transformations where applicable.
    """
    drug_id = drug_name.lower().replace(" ", "_").replace("-", "_")
    result: dict = {
        "drug_id": drug_id,
        "name": drug_name,
        "raw_text": section_text,
        "who_essential": 0,
    }

    lines = section_text.splitlines()

    # Map each line to the section it belongs to
    current_section: str | None = None
    section_lines: dict[str, list[str]] = {key: [] for key, _ in _SECTION_LABELS}

    for line in lines:
        stripped = line.strip()
        # Check if this line starts a new sub-section
        matched = False
        for key, pattern in _SECTION_RE.items():
            if pattern.match(stripped):
                current_section = key
                matched = True
                break
        if not matched and current_section:
            section_lines[current_section].append(stripped)

    # Use Polars to clean and join text blocks
    for key, _ in _SECTION_LABELS:
        raw_lines = pl.Series(section_lines[key]).filter(
            pl.Series(section_lines[key]).str.strip_chars() != ""
        )
        joined = " ".join(raw_lines.to_list())
        if key in ("indications", "contraindications", "adverse_effects"):
            # Split on semicolons or numbered list markers to produce a list
            items = re.split(r"[;•]\s*|\d+\.\s+", joined)
            result[key] = [i.strip() for i in items if i.strip()]
        else:
            result[key] = joined or None

    # Detect WHO Essential flag
    if "essential" in section_text.lower():
        result["who_essential"] = 1

    return result


# ---------------------------------------------------------------------------
# Chunking for ChromaDB
# ---------------------------------------------------------------------------

CHUNK_SIZE = 500  # characters
CHUNK_OVERLAP = 100


def chunk_text(drug_id: str, drug_name: str, text: str) -> list[dict]:
    """Split *text* into overlapping chunks for vector indexing."""
    chunks: list[dict] = []
    start = 0
    idx = 0
    while start < len(text):
        end = min(start + CHUNK_SIZE, len(text))
        chunks.append(
            {
                "id": f"{drug_id}_{idx}",
                "drug_id": drug_id,
                "name": drug_name,
                "text": text[start:end],
                "section": "full",
            }
        )
        start += CHUNK_SIZE - CHUNK_OVERLAP
        idx += 1
    return chunks


# ---------------------------------------------------------------------------
# Interaction extraction (heuristic)
# ---------------------------------------------------------------------------

_INTERACTION_SEVERITY = {
    "major": ["avoid", "contraindicated with", "serious", "fatal", "severe"],
    "moderate": ["caution", "monitor", "may increase", "may decrease", "reduces"],
    "minor": ["minor", "slight", "low risk"],
}


def extract_interactions(drug_id: str, interaction_text: str) -> list[dict]:
    """
    Attempt to parse interaction entries from the interaction sub-section.
    Returns a list of partial interaction dicts (drug_a only — drug_b is the
    mention in the text).
    """
    interactions: list[dict] = []
    if not interaction_text:
        return interactions

    sentences = re.split(r"[.;]\s+", interaction_text)
    for sentence in sentences:
        sentence = sentence.strip()
        if not sentence:
            continue
        # Determine severity from keywords
        severity = "minor"
        for sev, keywords in _INTERACTION_SEVERITY.items():
            if any(kw in sentence.lower() for kw in keywords):
                severity = sev
                break
        interactions.append(
            {
                "drug_a": drug_id,
                "drug_b": sentence[:80],  # placeholder until NER is added
                "severity": severity,
                "mechanism": sentence,
                "clinical_consequence": sentence,
            }
        )
    return interactions


# ---------------------------------------------------------------------------
# Main pipeline
# ---------------------------------------------------------------------------


def run_ingestion(
    pdf_path: Path = _PDF_PATH,
    chroma_path: Path = _CHROMA_PATH,
    db_path: Path = _DB_PATH,
) -> None:
    from who_formulary_advisor.chroma_store import get_chroma_store
    from who_formulary_advisor.sqlite_store import get_sqlite_store

    print(f"[ingest] Reading PDF: {pdf_path}")
    if not pdf_path.exists():
        print(
            f"[ingest] ERROR: PDF not found at {pdf_path}. "
            "Place WHO-doc.pdf in the data/ directory.",
            file=sys.stderr,
        )
        sys.exit(1)

    full_text = extract_text_from_pdf(pdf_path)
    print(f"[ingest] Extracted {len(full_text):,} characters from PDF.")

    sections = segment_into_drug_sections(full_text)
    print(f"[ingest] Detected {len(sections)} drug sections.")

    chroma = get_chroma_store(chroma_path)
    db = get_sqlite_store(db_path)

    all_chunks: list[dict] = []
    drug_count = 0

    for drug_name, section_text in sections:
        fields = parse_section_fields(drug_name, section_text)
        drug_id = fields["drug_id"]

        # Write to SQLite
        db.upsert_monograph(fields)

        # Extract and store interactions
        interaction_text = " ".join(fields.get("interactions") or [])  # type: ignore[arg-type]
        interactions = extract_interactions(drug_id, interaction_text)
        for ix in interactions:
            try:
                db.upsert_interaction(ix)
            except Exception:
                pass  # duplicates / malformed entries are skipped silently

        # Collect chunks for ChromaDB
        all_chunks.extend(chunk_text(drug_id, drug_name, section_text))
        drug_count += 1

        if drug_count % 20 == 0:
            print(f"[ingest]   ... processed {drug_count} drugs")

    # Batch upsert to ChromaDB in groups of 100
    batch_size = 100
    for i in range(0, len(all_chunks), batch_size):
        batch = all_chunks[i : i + batch_size]
        chroma.upsert_chunks(batch)

    print(
        f"[ingest] Done. {drug_count} drugs → SQLite, "
        f"{len(all_chunks)} chunks → ChromaDB "
        f"(collection size: {chroma.collection_count()})."
    )


if __name__ == "__main__":
    run_ingestion()
