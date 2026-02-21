# WHO Formulary Advisor

A clinical drug advisory system powered by the **WHO Model Formulary**.

Given a patient scenario, the system retrieves relevant drug monographs,
reasons over contraindications, interactions, and dosing rules, optionally
checks patient history, and returns a structured recommendation.

Deployed as a **Model Context Protocol (MCP) server** — any MCP-compatible
client (GitHub Copilot, Claude Desktop, etc.) connects and drives the
reasoning loop using the five provided tools.

---

## Architecture

```
MCP Client (GitHub Copilot / Claude Desktop / …)
  │  calls tools over MCP stdio transport
  ▼
FastMCP Server
  ├─► ChromaDB  (sentence-transformers embeddings — local, no API key)
  │     semantic search over WHO monograph text chunks
  └─► SQLite    (SQLAlchemy)
        structured monograph fields + patient history
```

No LLM runs server-side. The server is a pure retrieval layer.

---

## Tools

| Tool | Purpose |
|---|---|
| `search_drug_monographs` | Semantic search over WHO corpus — start here |
| `get_full_monograph` | Full monograph by drug ID |
| `check_interactions` | Drug–drug interaction lookup |
| `generate_sql_query` | Plain-language intent → SQL |
| `execute_sql_query` | Read-only patient history query |

---

## Prerequisites

- [uv](https://docs.astral.sh/uv/) ≥ 0.5
- Python ≥ 3.11
- `data/WHO-doc.pdf` — your copy of the WHO Model Formulary PDF

---

## Setup

```bash
# 1. Clone
git clone https://github.com/haro-ca/who-formulary-advisor.git
cd who-formulary-advisor

# 2. Install dependencies
uv sync

# 3. Configure paths (defaults work out-of-the-box)
cp .env.example .env

# 4. Place WHO PDF
cp /path/to/WHO-doc.pdf data/WHO-doc.pdf

# 5. Ingest formulary data
uv run python -m who_formulary_advisor.ingest

# 6. Seed demo patient records
uv run python scripts/seed_patients.py
```

---

## Running the server

```bash
# stdio transport — for MCP clients
uv run who-advisor

# HTTP transport with browser inspector — for development
uv run fastmcp dev src/who_formulary_advisor/server.py
```

---

## Connecting a client

### GitHub Copilot (VS Code)

Create `.vscode/mcp.json`:

```json
{
  "servers": {
    "who-formulary-advisor": {
      "type": "stdio",
      "command": "uv",
      "args": ["run", "who-advisor"],
      "cwd": "${workspaceFolder}"
    }
  }
}
```

### Claude Desktop

Add to `claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "who-formulary-advisor": {
      "command": "uv",
      "args": ["run", "who-advisor"],
      "cwd": "/absolute/path/to/who-formulary-advisor"
    }
  }
}
```

---

## Typical advisory session

```
Scenario:
  A 68-year-old woman (CKD stage 3, eGFR 45) with type 2 diabetes and
  hypertension. Currently on lisinopril and amlodipine. Needs better
  glycaemic control.

Agent calls:
  1. search_drug_monographs("type 2 diabetes oral hypoglycaemic CKD")
  2. get_full_monograph("metformin")
  3. get_full_monograph("glipizide")
  4. check_interactions(["metformin", "lisinopril", "amlodipine"])
  5. generate_sql_query("current medications and renal function for patient 1")
  6. execute_sql_query("SELECT ...")

Recommendation: USE WITH CAUTION
  Metformin can be used at eGFR 45 mL/min/1.73m² with dose reduction
  (max 1000 mg/day) and close monitoring. Discontinue if eGFR falls below
  30. Glipizide is an alternative; adjust dose to minimise hypoglycaemia
  risk. No major interactions with lisinopril or amlodipine detected.
```

---

## Development

```bash
uv run ruff check --fix src/
uv run ruff format src/
uv run pytest
```

See [AGENTS.md](AGENTS.md) for full contributor guidance.

---

## License

MIT
