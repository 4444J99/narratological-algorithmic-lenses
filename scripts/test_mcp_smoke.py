import asyncio
import os
import sys
from typing import Any

# Add package source directories to path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../packages/core/src")))
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../packages/mcp/src")))

from narratological_mcp.server import (
    consult_script_doctor,
    diagnose_script,
    get_available_studies,
    mcp,
    search_axioms,
)

EXPECTED_TOOLS = {
    "get_available_studies",
    "search_axioms",
    "diagnose_script",
    "consult_script_doctor",
}

SAMPLE_SCRIPT = "INT. ROOM - DAY\n\nALICE\nHello.\n"


def call_tool(tool: Any, *args: Any, **kwargs: Any) -> Any:
    """Call either a FastMCP Tool wrapper or a plain function."""
    fn = getattr(tool, "fn", tool)
    return fn(*args, **kwargs)


async def list_registered_tool_names() -> list[str]:
    """Fetch registered tool names via the FastMCP public API."""
    if hasattr(mcp, "list_tools"):
        tools = await mcp.list_tools()
        return [tool.name for tool in tools]
    if hasattr(mcp, "get_tools"):
        tools_map = await mcp.get_tools()
        return list(tools_map.keys())
    raise RuntimeError("FastMCP instance exposes neither list_tools() nor get_tools()")


def main() -> None:
    print("Testing MCP tool: get_available_studies...")
    studies = call_tool(get_available_studies)
    assert len(studies) > 0, "Expected at least one study"
    print(f"PASS: Found {len(studies)} studies.")

    print("Testing MCP tool: search_axioms...")
    axioms = call_tool(search_axioms, "mimesis")
    assert len(axioms) > 0, "Expected at least one axiom matching 'mimesis'"
    print(f"PASS: Found {len(axioms)} axioms matching 'mimesis'.")
    for a in axioms:
        print(f" - [{a['study_id']}] {a['name']}: {a['statement']}")

    print("Testing MCP tool: diagnose_script (mock provider)...")
    diag = call_tool(diagnose_script, SAMPLE_SCRIPT, title="Smoke Test", provider="mock")
    assert diag["title"] == "Smoke Test", f"Unexpected diagnostic title: {diag!r}"
    assert "overall_health" in diag, f"Missing overall_health in diagnostic report: {diag!r}"
    print(f"PASS: diagnose_script returned health={diag['overall_health']}.")

    print("Testing MCP tool: consult_script_doctor (mock provider)...")
    consult = call_tool(
        consult_script_doctor,
        SAMPLE_SCRIPT,
        "aristotle",
        "pixar",
        provider="mock",
    )
    assert "error" not in consult, f"consult_script_doctor returned error: {consult!r}"
    assert "pair" in consult and "final_prescription" in consult, (
        f"Incomplete script-doctor result: {consult!r}"
    )
    print("PASS: consult_script_doctor returned structured consultation.")

    print("Checking tool registration on FastMCP instance...")
    tool_names = asyncio.run(list_registered_tool_names())
    missing = EXPECTED_TOOLS - set(tool_names)
    assert not missing, f"Missing registered MCP tools: {sorted(missing)} (found: {tool_names})"
    print(f"Registered tools: {tool_names}")
    print("All MCP server tools smoke-tested successfully!")


if __name__ == "__main__":
    main()
