"""Smoke test for all 5 MCP tools."""
from __future__ import annotations
import asyncio
from who_formulary_advisor.server import mcp


async def call(name: str, args: dict):
    result = await mcp.call_tool(name, args)
    # ToolResult.content is a list[TextContent]; grab the first item's text
    return result.content[0].text if result.content else "(empty)"


async def main() -> None:
    sep = "=" * 60
    print(sep)

    # 1 — search (empty corpus — no PDF ingested yet)
    print("\n[1] search_drug_monographs")
    r = await call("search_drug_monographs", {"scenario": "type 2 diabetes CKD"})
    print(r[:300])

    # 2 — full monograph (not ingested yet)
    print("\n[2] get_full_monograph")
    r = await call("get_full_monograph", {"drug_id": "metformin"})
    print(r[:300])

    # 3 — interactions (empty)
    print("\n[3] check_interactions")
    r = await call("check_interactions", {"drugs": ["warfarin", "aspirin"]})
    print(r[:300])

    # 4a — NL→SQL: current meds
    print("\n[4a] generate_sql_query — current meds")
    r = await call("generate_sql_query", {"intent": "current medications for patient 1"})
    print(r)

    # 4b — NL→SQL: allergies
    print("\n[4b] generate_sql_query — allergies")
    r = await call("generate_sql_query", {"intent": "allergies for patient 4"})
    print(r)

    # 4c — NL→SQL: patients with allergy
    print("\n[4c] generate_sql_query — patients with penicillin allergy")
    r = await call("generate_sql_query", {"intent": "patients with penicillin allergy"})
    print(r)

    # 4d — NL→SQL: no-match fallback
    print("\n[4d] generate_sql_query — fallback")
    r = await call("generate_sql_query", {"intent": "something completely unrelated"})
    print(r[:200])

    # 5a — live query
    print("\n[5a] execute_sql_query — patient profile")
    r = await call(
        "execute_sql_query",
        {"sql": "SELECT id, name, age, renal_function_egfr, hepatic_status FROM patients"},
    )
    print(r)

    # 5b — live join
    print("\n[5b] execute_sql_query — penicillin allergy join")
    r = await call(
        "execute_sql_query",
        {
            "sql": (
                "SELECT p.name, a.allergen, a.severity "
                "FROM patients p JOIN allergies a ON a.patient_id = p.id "
                "WHERE LOWER(a.allergen) = 'penicillin'"
            )
        },
    )
    print(r)

    # 5c — DML guard
    print("\n[5c] execute_sql_query — DML guard (should be blocked)")
    try:
        raw = await mcp.call_tool("execute_sql_query", {"sql": "DELETE FROM patients"})
        item = raw.content[0] if raw.content else None
        print(f"Response: {item.text[:120] if item else '(empty)'}")
    except Exception as exc:
        print(f"Correctly blocked with exception: {type(exc).__name__}: {str(exc)[:120]}")

    print(f"\n{sep}")
    print("Smoke test complete.")


if __name__ == "__main__":
    asyncio.run(main())
