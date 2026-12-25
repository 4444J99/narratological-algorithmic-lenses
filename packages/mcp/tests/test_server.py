"""Tests for the FastMCP server tools and provider resolution."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest
from narratological_mcp.server import (
    _resolve_provider,
    consult_script_doctor,
    diagnose_script,
    get_available_studies,
    mcp,
    search_axioms,
)

from narratological.llm.providers import MockProvider, OllamaProvider
from narratological.models.analyst import CoAuthoringPair, ScriptDoctorResult

SAMPLE_SCRIPT = """INT. WORKSHOP - NIGHT

ALICE
We cannot ship a broken check.

BOB
Then fix it before we merge.
"""


def _call_tool(tool: Any, *args: Any, **kwargs: Any) -> Any:
    """Invoke either a FastMCP FunctionTool wrapper or a plain function."""
    fn = getattr(tool, "fn", tool)
    return fn(*args, **kwargs)


def test_resolve_provider_mock_ignores_model() -> None:
    """MockProvider does not take a model kwarg and must work with or without one."""
    assert isinstance(_resolve_provider("mock", None), MockProvider)
    assert isinstance(_resolve_provider("MOCK", "ignored-model"), MockProvider)


def test_resolve_provider_preserves_ollama_default_model() -> None:
    """Passing model=None must preserve OllamaProvider's default model string."""
    default_provider = _resolve_provider("ollama", None)
    assert isinstance(default_provider, OllamaProvider)
    assert default_provider.model == "llama3.2"

    explicit_provider = _resolve_provider("ollama", "mistral")
    assert isinstance(explicit_provider, OllamaProvider)
    assert explicit_provider.model == "mistral"


def test_resolve_provider_rejects_unknown_provider() -> None:
    """Unknown provider names should raise ValueError."""
    with pytest.raises(ValueError, match="Unknown provider"):
        _resolve_provider("nonexistent", None)


def test_mcp_registers_expected_tools() -> None:
    """FastMCP server should expose all four expected narratological tools."""
    tools = asyncio.run(mcp.list_tools())
    tool_names = {tool.name for tool in tools}
    assert tool_names == {
        "get_available_studies",
        "search_axioms",
        "diagnose_script",
        "consult_script_doctor",
    }


def test_mcp_compendium_tools() -> None:
    """Compendium listing and axiom search tools should return populated records."""
    studies = _call_tool(get_available_studies)
    assert len(studies) >= 14
    assert any(s["id"] == "aristotle" for s in studies)

    axioms = _call_tool(search_axioms, "mimesis")
    assert len(axioms) >= 1
    assert any(a["study_id"] == "aristotle" for a in axioms)


def test_mcp_diagnose_script_with_mock_provider() -> None:
    """diagnose_script should run end-to-end with provider='mock' and default model=None."""
    report = _call_tool(diagnose_script, SAMPLE_SCRIPT, title="Workshop Draft", provider="mock")
    assert report["title"] == "Workshop Draft"
    assert "overall_health" in report
    assert "causal_binding_ratio" in report


def test_mcp_consult_script_doctor_with_mock_provider() -> None:
    """consult_script_doctor should run end-to-end with provider='mock'."""
    result = _call_tool(
        consult_script_doctor,
        SAMPLE_SCRIPT,
        "aristotle",
        "pixar",
        provider="mock",
    )
    assert "error" not in result
    assert "pair" in result
    assert "primary_id" in result["pair"]
    assert "final_prescription" in result


def test_mcp_consult_script_doctor_unknown_study() -> None:
    """consult_script_doctor should return an error payload when a study ID is missing."""
    result = _call_tool(
        consult_script_doctor,
        SAMPLE_SCRIPT,
        "no-such-study",
        "pixar",
        provider="mock",
    )
    assert "error" in result
    assert "no-such-study" in result["error"]


def test_mock_provider_generates_nested_ref_models() -> None:
    """MockProvider.complete_structured should resolve $ref sub-models such as CoAuthoringPair."""
    result = MockProvider().complete_structured("Analyze script", ScriptDoctorResult)
    assert isinstance(result, ScriptDoctorResult)
    assert isinstance(result.pair, CoAuthoringPair)
    assert result.pair.primary_id.startswith("mock_")
    assert result.pair.secondary_id.startswith("mock_")
