"""
ChromaDB wrapper for WHO monograph semantic search.

Provides a thin, lazily-initialised client that:
  - connects to a persistent ChromaDB directory
  - uses sentence-transformers (all-MiniLM-L6-v2) for local embeddings
  - exposes a single semantic_search() method consumed by server.py
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

import chromadb
from chromadb.utils.embedding_functions import DefaultEmbeddingFunction

COLLECTION_NAME = "drug_monographs"
EMBEDDING_MODEL = "all-MiniLM-L6-v2"  # used by DefaultEmbeddingFunction via ONNX
DEFAULT_N_RESULTS = 5


class ChromaStore:
    """Persistent ChromaDB store for drug monograph text chunks."""

    def __init__(self, chroma_path: Path) -> None:
        chroma_path.mkdir(parents=True, exist_ok=True)
        self._client = chromadb.PersistentClient(path=str(chroma_path))
        # DefaultEmbeddingFunction uses all-MiniLM-L6-v2 via ONNXRuntime —
        # no PyTorch / CUDA dependency required.
        self._ef = DefaultEmbeddingFunction()
        self._collection = self._client.get_or_create_collection(
            name=COLLECTION_NAME,
            embedding_function=self._ef,
            metadata={"hnsw:space": "cosine"},
        )

    # ------------------------------------------------------------------
    # Read API (used by server tools)
    # ------------------------------------------------------------------

    def semantic_search(
        self, query: str, n_results: int = DEFAULT_N_RESULTS
    ) -> list[dict[str, Any]]:
        """
        Search the monograph corpus for chunks relevant to *query*.

        Returns a list of candidate dicts sorted by relevance (best first):
          {drug_id, name, snippet, score}
        """
        if self._collection.count() == 0:
            return [
                {
                    "drug_id": "",
                    "name": "",
                    "snippet": (
                        "Formulary data not yet ingested. "
                        "Run: uv run python -m who_formulary_advisor.ingest"
                    ),
                    "score": 0.0,
                }
            ]

        results = self._collection.query(
            query_texts=[query],
            n_results=min(n_results, self._collection.count()),
            include=["documents", "metadatas", "distances"],
        )

        candidates: list[dict[str, Any]] = []
        docs = results["documents"][0]
        metas = results["metadatas"][0]
        dists = results["distances"][0]

        for doc, meta, dist in zip(docs, metas, dists):
            # ChromaDB cosine distance: 0 = identical, 2 = opposite
            score = round(1.0 - dist / 2.0, 4)
            candidates.append(
                {
                    "drug_id": meta.get("drug_id", ""),
                    "name": meta.get("name", ""),
                    "snippet": doc[:400],
                    "score": score,
                }
            )

        return candidates

    # ------------------------------------------------------------------
    # Write API (used by ingest.py only)
    # ------------------------------------------------------------------

    def upsert_chunks(self, chunks: list[dict[str, Any]]) -> None:
        """
        Insert or update text chunks into the collection.

        Each chunk dict must have:
          - id (str): unique chunk identifier, e.g. "amoxicillin_0"
          - text (str): the raw monograph text for this chunk
          - drug_id (str): canonical drug slug
          - name (str): human-readable drug name
          - section (str): monograph section name (optional)
        """
        self._collection.upsert(
            ids=[c["id"] for c in chunks],
            documents=[c["text"] for c in chunks],
            metadatas=[
                {
                    "drug_id": c["drug_id"],
                    "name": c["name"],
                    "section": c.get("section", ""),
                }
                for c in chunks
            ],
        )

    def collection_count(self) -> int:
        return self._collection.count()


@lru_cache(maxsize=1)
def get_chroma_store(chroma_path: Path) -> ChromaStore:
    """Return a singleton ChromaStore for the given path."""
    return ChromaStore(chroma_path)
