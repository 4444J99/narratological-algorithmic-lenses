"""MockProvider must satisfy the constraints a response schema declares."""

from __future__ import annotations

from typing import Any, Literal

import pytest
from pydantic import BaseModel, Field

from narratological.llm.providers import MockProvider


class Fixed(BaseModel):
    kind: Literal["beat"]


class Sized(BaseModel):
    title: str = Field(min_length=30)
    code: str = Field(max_length=3)
    beats: list[int] = Field(min_length=3)
    pair: tuple[int, bool]


class Bounded(BaseModel):
    above: int = Field(gt=5)
    at_most: int = Field(le=0)
    below: int = Field(lt=-3)
    ratio: float = Field(gt=0, lt=1)
    weight: float = Field(le=0.5)
    large: float = Field(gt=10)
    negative: float = Field(lt=0)
    both_int: int = Field(ge=10, gt=0)
    both_float: float = Field(ge=10, gt=0, le=20, lt=11)
    huge_above: float = Field(gt=1e16)
    huge_below: float = Field(lt=-1e16)
    huge_range: float = Field(ge=1e308, le=1.5e308)
    tightened: int = Field(ge=10, json_schema_extra={"allOf": [{"minimum": 0}]})


class Node(BaseModel):
    name: str
    parent: Node | None


@pytest.mark.parametrize("schema", [Fixed, Sized, Bounded, Node])
def test_mock_data_satisfies_schema_constraints(schema: type[BaseModel]) -> None:
    assert isinstance(MockProvider().complete_structured("prompt", schema), schema)


def test_mock_data_merges_all_of_branches() -> None:
    schema: dict[str, Any] = {
        "type": "object",
        "required": ["beat"],
        "properties": {
            "beat": {
                "allOf": [{"$ref": "#/$defs/Named"}, {"$ref": "#/$defs/Counted"}],
            }
        },
        "$defs": {
            "Named": {
                "type": "object",
                "required": ["name"],
                "properties": {"name": {"type": "string"}},
            },
            "Counted": {
                "type": "object",
                "required": ["count"],
                "properties": {"count": {"type": "integer"}},
            },
        },
    }

    data = MockProvider()._generate_minimal_data(schema)

    assert data == {"beat": {"name": "mock_name", "count": 1}}


def test_mock_data_all_of_sibling_and_self_references() -> None:
    def obj(**properties: Any) -> dict[str, Any]:
        return {"type": "object", "required": list(properties), "properties": properties}

    def ref(name: str) -> dict[str, Any]:
        return {"$ref": f"#/$defs/{name}"}

    schema = obj(
        beat={"allOf": [ref("Named"), ref("Counted")]},
        loop={"allOf": [ref("Loop")]},
        chain={"allOf": [ref("Chain")]},
    )
    schema["$defs"] = {
        "Named": obj(child=ref("Counted")),
        "Counted": obj(count={"type": "integer"}),
        "Loop": {"allOf": [ref("Loop")], **obj(size={"type": "integer"})},
        "Chain": obj(next={"allOf": [ref("Chain")]}),
    }

    data = MockProvider()._generate_minimal_data(schema)

    assert data == {
        "beat": {"child": {"count": 1}, "count": 1},
        "loop": {"size": 1},
        "chain": {"next": {}},
    }


def test_mock_data_recursive_arrays_prefix_length_and_enums() -> None:
    nested_ref = {"allOf": [{"$ref": "#/$defs/Nested"}]}
    node_array = {"type": "array", "minItems": 1, "items": {"$ref": "#/$defs/Node"}}
    node: dict[str, Any] = {
        "type": "object",
        "required": ["children"],
        "properties": {"children": {"anyOf": [node_array, {"type": "null"}]}},
    }
    schema: dict[str, Any] = {
        "type": "object",
        "required": ["nested", "node", "short", "choice"],
        "properties": {
            "nested": nested_ref,
            "node": {"$ref": "#/$defs/Node"},
            "short": {
                "type": "array",
                "maxItems": 1,
                "prefixItems": [{"type": "integer"}, {"type": "integer"}],
            },
            "choice": {"allOf": [{"enum": ["a", "b"]}, {"enum": ["c", "a"]}]},
        },
        "$defs": {
            "Nested": {
                "anyOf": [
                    {"type": "array", "minItems": 1, "items": nested_ref},
                    {"type": "string"},
                ]
            },
            "Node": node,
        },
    }

    data = MockProvider()._generate_minimal_data(schema)

    assert data == {
        "nested": "mock_nested",
        "node": {"children": None},
        "short": [1],
        "choice": "a",
    }


def test_mock_data_intersects_an_enum_beside_all_of() -> None:
    schema = {"enum": ["a", "b"], "allOf": [{"enum": ["b"]}]}

    assert MockProvider()._generate_minimal_value("choice", schema, {}, frozenset()) == "b"


def test_mock_data_rejects_disjoint_enum_branches() -> None:
    schema = {"allOf": [{"enum": ["a"]}, {"enum": ["b"]}]}

    with pytest.raises(ValueError, match="share no value"):
        MockProvider()._generate_minimal_value("choice", schema, {}, frozenset())


def test_mock_data_enum_types_and_recursive_prefix_items() -> None:
    choice = {"allOf": [{"enum": [True, 1]}, {"enum": [1]}]}
    value = MockProvider()._generate_minimal_value("choice", choice, {}, frozenset())
    assert value == 1
    assert type(value) is int

    nested = {"allOf": [{"enum": [[True], {"a": False}, "ok"]}, {"enum": ["ok", [1], {"a": 0}]}]}
    assert MockProvider()._generate_minimal_value("choice", nested, {}, frozenset()) == "ok"

    array = {"type": "array", "minItems": 1, "prefixItems": [{"$ref": "#/$defs/Node"}]}
    children = {"anyOf": [array, {"type": "null"}]}
    seen = frozenset({"Node"})
    assert MockProvider()._generate_minimal_value("children", children, {}, seen) is None
