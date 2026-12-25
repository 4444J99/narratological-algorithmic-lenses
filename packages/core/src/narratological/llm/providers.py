"""LLM provider protocol and implementations.

Provides a unified interface for different LLM providers (Anthropic, OpenAI)
and a MockProvider for testing without API calls.
"""

from __future__ import annotations

import json
import math
import re
from abc import abstractmethod
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Protocol, TypeVar, runtime_checkable

from pydantic import BaseModel

if TYPE_CHECKING:
    from openai.types.chat import ChatCompletionMessageParam


T = TypeVar("T", bound=BaseModel)

# Private schema key: the definitions a merged ``allOf`` property was expanded from.
_ORIGIN = "x-mock-origin"
# When ``allOf`` branches repeat a bound, the strictest one applies.
_LOWER_BOUNDS = ("minimum", "exclusiveMinimum", "minLength", "minItems")
_UPPER_BOUNDS = ("maximum", "exclusiveMaximum", "maxLength", "maxItems")


def _clean_json_content(content: str) -> str:
    """Clean LLM output to ensure valid JSON.

    Strips markdown code blocks, balances braces, and handles raw newlines.
    """
    content = content.strip()

    # Normalize smart quotes to straight quotes
    content = content.replace("“", '"').replace("”", '"').replace("‘", "'").replace("’", "'")

    # Remove markdown code blocks if present
    if "```" in content:
        match = re.search(r"```(?:json)?\s*(.*?)\s*```", content, re.DOTALL)
        if match:
            content = match.group(1)
        else:
            # Fallback for messy markdown
            content = re.sub(r"```[a-z]*", "", content)
            content = content.replace("```", "")

    content = content.strip()

    # BRACE BALANCING: Find the first '{' and the matching last '}'
    # This strips conversational preamble and trailing chatter.
    start_idx = content.find("{")
    if start_idx != -1:
        # Find the outermost balanced closing brace
        brace_count = 0
        end_idx = -1
        for i in range(start_idx, len(content)):
            if content[i] == "{":
                brace_count += 1
            elif content[i] == "}":
                brace_count -= 1
                if brace_count == 0:
                    end_idx = i + 1
                    break

        if end_idx != -1:
            content = content[start_idx:end_idx]

    # Remove non-printable control characters EXCEPT newline, tab, cr
    content = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", content)

    # Surgical repair for common local LLM errors
    # 1. Python-style booleans
    content = re.sub(r":\s*True\b", ": true", content)
    content = re.sub(r":\s*False\b", ": false", content)
    content = re.sub(r":\s*None\b", ": null", content)

    # 2. Heuristic for internal newlines in strings:
    lines = content.split("\n")
    repaired_lines = []
    for i, line in enumerate(lines):
        stripped = line.strip()
        # If line ends with a structural char OR a primitive value
        if stripped and (
            re.search(r'[:,\[\{\}\]\"]\s*$', stripped) or
            re.search(r'(true|false|null|-?\d+(\.\d+)?)\s*$', stripped, re.IGNORECASE)
        ):
            repaired_lines.append(line + "\n")
        else:
            # Potential raw newline inside a string value
            if i < len(lines) - 1:
                repaired_lines.append(line + "\\n")
                continue
            repaired_lines.append(line + "\n")

    content = "".join(repaired_lines)

    return content.strip()


@dataclass
class CompletionResult:
    """Result from an LLM completion request."""

    content: str
    model: str
    usage: dict[str, int] = field(default_factory=dict)
    raw_response: Any = None


@runtime_checkable
class LLMProvider(Protocol):
    """Protocol for LLM providers.

    Providers must implement methods for text completion and structured output.
    """

    @abstractmethod
    def complete(self, prompt: str, *, system: str | None = None) -> CompletionResult:
        """Generate a text completion.

        Args:
            prompt: The user prompt to complete.
            system: Optional system prompt.

        Returns:
            CompletionResult with the generated text.
        """
        ...

    @abstractmethod
    def complete_structured(
        self,
        prompt: str,
        schema: type[T],
        *,
        system: str | None = None,
    ) -> T:
        """Generate a structured completion matching a Pydantic schema.

        Args:
            prompt: The user prompt.
            schema: A Pydantic model class for the expected output.
            system: Optional system prompt.

        Returns:
            An instance of the schema class populated with LLM output.
        """
        ...


class AnthropicProvider:
    """LLM provider using Anthropic's Claude API.

    Requires the 'anthropic' package and ANTHROPIC_API_KEY environment variable.
    """

    def __init__(
        self,
        model: str = "claude-sonnet-4-20250514",
        max_tokens: int = 4096,
    ):
        """Initialize the Anthropic provider.

        Args:
            model: The Claude model to use.
            max_tokens: Maximum tokens in the response.
        """
        try:
            import anthropic
        except ImportError as e:
            raise ImportError(
                "anthropic package required. Install with: pip install anthropic"
            ) from e

        self.client = anthropic.Anthropic()
        self.model = model
        self.max_tokens = max_tokens

    def complete(self, prompt: str, *, system: str | None = None) -> CompletionResult:
        """Generate a text completion using Claude."""
        messages = [{"role": "user", "content": prompt}]

        kwargs: dict[str, Any] = {
            "model": self.model,
            "max_tokens": self.max_tokens,
            "messages": messages,
        }
        if system:
            kwargs["system"] = system

        response = self.client.messages.create(**kwargs)

        return CompletionResult(
            content=response.content[0].text,
            model=response.model,
            usage={
                "input_tokens": response.usage.input_tokens,
                "output_tokens": response.usage.output_tokens,
            },
            raw_response=response,
        )

    def complete_structured(
        self,
        prompt: str,
        schema: type[T],
        *,
        system: str | None = None,
    ) -> T:
        """Generate a structured completion matching a Pydantic schema."""
        schema_json = json.dumps(schema.model_json_schema(), indent=2)
        structured_prompt = f"""{prompt}

Respond with valid JSON matching this schema:
{schema_json}

        Return ONLY the JSON object, no additional text."""

        result = self.complete(structured_prompt, system=system)
        content = _clean_json_content(result.content)
        data = json.loads(content)
        return schema.model_validate(data)

class OllamaProvider:
    """LLM provider using Ollama's OpenAI-compatible API.

    Works with Ollama and other OpenAI-compatible local LLM servers
    (LiteLLM, vLLM, LocalAI, etc.). No API key required for local models.
    """

    def __init__(
        self,
        model: str = "llama3.2",
        base_url: str | None = None,
        max_tokens: int = 4096,
    ):
        """Initialize the Ollama provider.

        Args:
            model: The model to use (e.g., 'llama3.2', 'mistral', 'codellama').
            base_url: API endpoint URL. Defaults to OLLAMA_HOST env var or localhost.
            max_tokens: Maximum tokens in the response.
        """
        import os

        try:
            import openai
        except ImportError as e:
            raise ImportError(
                "openai package required for Ollama provider. Install with: pip install openai"
            ) from e

        # Resolve base URL: parameter > env var > default
        if base_url is None:
            base_url = os.environ.get("OLLAMA_HOST", "http://localhost:11434")

        # Ensure /v1 suffix for OpenAI compatibility
        if not base_url.endswith("/v1"):
            base_url = base_url.rstrip("/") + "/v1"

        self.client = openai.OpenAI(
            base_url=base_url,
            api_key="ollama",  # allow-secret: Ollama doesn't require a key but openai client needs one
        )
        self.model = model
        self.max_tokens = max_tokens
        self.base_url = base_url

    def complete(self, prompt: str, *, system: str | None = None) -> CompletionResult:
        """Generate a text completion using Ollama."""
        messages: list[ChatCompletionMessageParam] = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})

        response = self.client.chat.completions.create(
            model=self.model,
            max_tokens=self.max_tokens,
            messages=messages,
        )

        content = response.choices[0].message.content or ""
        usage = {}
        if response.usage:
            usage = {
                "input_tokens": response.usage.prompt_tokens,
                "output_tokens": response.usage.completion_tokens,
            }

        return CompletionResult(
            content=content,
            model=response.model,
            usage=usage,
            raw_response=response,
        )

    def complete_structured(
        self,
        prompt: str,
        schema: type[T],
        *,
        system: str | None = None,
    ) -> T:
        """Generate a structured completion matching a Pydantic schema."""
        schema_json = json.dumps(schema.model_json_schema(), indent=2)

        # Simpler prompt for local models
        structured_prompt = f"""{prompt}

RETURN ONLY A VALID JSON OBJECT MATCHING THIS SCHEMA:
{schema_json}

NO PREAMBLE. NO EXPLANATION. NO MARKDOWN. ONLY THE JSON OBJECT.
"""

        result = self.complete(structured_prompt, system=system)
        content = _clean_json_content(result.content)

        try:
            data = json.loads(content)
            # Handle cases where model wraps result in another object
            if isinstance(data, dict) and len(data) == 1 and list(data.keys())[0] in ("data", "result", "output"):
                data = list(data.values())[0]

            return schema.model_validate(data)
        except Exception as e:
            # Enhanced debugging for JSON errors
            if isinstance(e, json.JSONDecodeError):
                print(f"\n[DEBUG] JSON Decode Error: {e.msg} at pos {e.pos}")
                snippet = content[max(0, e.pos-40):min(len(content), e.pos+40)]
                print(f"[DEBUG] Snippet around error: {snippet!r}")
            else:
                print(f"\n[DEBUG] Validation Error: {e}")
                print(f"[DEBUG] Raw Content: {content!r}")

            raise


class OpenAIProvider:
    """LLM provider using OpenAI's API.

    Requires the 'openai' package and OPENAI_API_KEY environment variable.
    """

    def __init__(
        self,
        model: str = "gpt-4o",
        max_tokens: int = 4096,
        base_url: str | None = None,
    ):
        """Initialize the OpenAI provider.

        Args:
            model: The OpenAI model to use.
            max_tokens: Maximum tokens in the response.
            base_url: Optional custom API endpoint for OpenAI-compatible services.
        """
        try:
            import openai
        except ImportError as e:
            raise ImportError(
                "openai package required. Install with: pip install openai"
            ) from e

        # None lets the client fall back to OPENAI_BASE_URL or its default.
        self.client = openai.OpenAI(base_url=base_url or None)
        self.model = model
        self.max_tokens = max_tokens
        self.base_url = base_url

    def complete(self, prompt: str, *, system: str | None = None) -> CompletionResult:
        """Generate a text completion using OpenAI."""
        messages: list[ChatCompletionMessageParam] = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})

        response = self.client.chat.completions.create(
            model=self.model,
            max_tokens=self.max_tokens,
            messages=messages,
        )

        content = response.choices[0].message.content or ""
        usage = {}
        if response.usage:
            usage = {
                "input_tokens": response.usage.prompt_tokens,
                "output_tokens": response.usage.completion_tokens,
            }

        return CompletionResult(
            content=content,
            model=response.model,
            usage=usage,
            raw_response=response,
        )

    def complete_structured(
        self,
        prompt: str,
        schema: type[T],
        *,
        system: str | None = None,
    ) -> T:
        """Generate a structured completion matching a Pydantic schema."""
        schema_json = json.dumps(schema.model_json_schema(), indent=2)
        structured_prompt = f"""{prompt}

Respond with valid JSON matching this schema:
{schema_json}

        Return ONLY the JSON object, no additional text."""

        result = self.complete(structured_prompt, system=system)
        content = _clean_json_content(result.content)
        data = json.loads(content)
        return schema.model_validate(data)

@dataclass
class MockResponse:
    """A mock response for testing."""

    content: str
    structured_data: dict[str, Any] | None = None


class MockProvider:
    """Mock LLM provider for testing.

    Allows setting up expected responses and validating prompts
    without making actual API calls.
    """

    def __init__(self, default_response: str = "Mock response"):
        """Initialize the mock provider.

        Args:
            default_response: Default text response when no specific response is set.
        """
        self.default_response = default_response
        self.responses: list[MockResponse] = []
        self.calls: list[dict[str, Any]] = []
        self._response_index = 0

    def set_response(self, content: str, structured_data: dict[str, Any] | None = None) -> None:
        """Set a response to return on the next call.

        Args:
            content: Text content to return.
            structured_data: Optional structured data for structured completions.
        """
        self.responses.append(MockResponse(content, structured_data))

    def set_responses(self, responses: list[MockResponse]) -> None:
        """Set multiple responses to return in sequence.

        Args:
            responses: List of MockResponse objects.
        """
        self.responses = responses

    def get_calls(self) -> list[dict[str, Any]]:
        """Get all calls made to this provider."""
        return self.calls

    def get_last_call(self) -> dict[str, Any] | None:
        """Get the most recent call made to this provider."""
        return self.calls[-1] if self.calls else None

    def reset(self) -> None:
        """Reset call history and response queue."""
        self.calls = []
        self.responses = []
        self._response_index = 0

    def _get_next_response(self) -> MockResponse:
        """Get the next response from the queue."""
        if self._response_index < len(self.responses):
            response = self.responses[self._response_index]
            self._response_index += 1
            return response
        return MockResponse(self.default_response)

    def complete(self, prompt: str, *, system: str | None = None) -> CompletionResult:
        """Return a mock completion."""
        self.calls.append({
            "method": "complete",
            "prompt": prompt,
            "system": system,
        })

        response = self._get_next_response()
        return CompletionResult(
            content=response.content,
            model="mock-model",
            usage={"input_tokens": len(prompt.split()), "output_tokens": 10},
        )

    def complete_structured(
        self,
        prompt: str,
        schema: type[T],
        *,
        system: str | None = None,
    ) -> T:
        """Return a mock structured completion."""
        self.calls.append({
            "method": "complete_structured",
            "prompt": prompt,
            "schema": schema,
            "system": system,
        })

        response = self._get_next_response()
        if response.structured_data:
            return schema.model_validate(response.structured_data)

        # Generate minimal valid data from schema
        schema_info = schema.model_json_schema()
        minimal_data = self._generate_minimal_data(schema_info)
        return schema.model_validate(minimal_data)

    def _generate_minimal_data(
        self,
        schema: dict[str, Any],
        defs: dict[str, Any] | None = None,
        seen_refs: frozenset[str] = frozenset(),
    ) -> dict[str, Any]:
        """Generate minimal valid data from a JSON schema."""
        root_defs = schema.get("$defs", {}) if defs is None else defs
        # A self-referencing model's root schema is only a pointer into $defs.
        root_ref = schema.get("$ref", "").removeprefix("#/$defs/")
        if "properties" not in schema and root_ref in root_defs:
            schema = root_defs[root_ref]
            seen_refs = seen_refs | {root_ref}
        result: dict[str, Any] = {}
        properties = schema.get("properties", {})
        required = schema.get("required", [])

        for prop_name, prop_schema in properties.items():
            if prop_name in required:
                result[prop_name] = self._generate_minimal_value(
                    prop_name, prop_schema, root_defs, seen_refs
                )

        return result

    def _generate_minimal_value(
        self,
        prop_name: str,
        prop_schema: dict[str, Any],
        defs: dict[str, Any],
        seen_refs: frozenset[str],
    ) -> Any:
        """Generate a minimal valid value for a JSON schema property.

        String ``pattern`` and numeric ``multipleOf`` constraints are not
        synthesized; queue explicit data with ``set_response`` for those.
        """
        seen_refs = seen_refs | prop_schema.get(_ORIGIN, frozenset())
        ref = prop_schema.get("$ref")
        if isinstance(ref, str) and ref.startswith("#/$defs/"):
            def_name = ref.removeprefix("#/$defs/")
            if def_name in defs and def_name not in seen_refs:
                target = defs[def_name]
                if "properties" in target:
                    return self._generate_minimal_data(target, defs, seen_refs | {def_name})
                return self._generate_minimal_value(
                    prop_name, target, defs, seen_refs | {def_name}
                )
            return {}

        if "allOf" in prop_schema:
            merged = self._merge_all_of(prop_schema, defs, seen_refs)
            if not merged:
                return {}  # every branch points back to an enclosing model
            return self._generate_minimal_value(prop_name, merged, defs, seen_refs)

        if "const" in prop_schema:
            return prop_schema["const"]

        if "enum" in prop_schema and prop_schema["enum"]:
            return prop_schema["enum"][0]

        if "anyOf" in prop_schema:
            non_null = [b for b in prop_schema["anyOf"] if b.get("type") != "null"]
            # A branch that leads back to an enclosing model is used only as a last resort.
            finite = [b for b in non_null if not self._leads_back(b, seen_refs)]
            if not finite and (not non_null or len(non_null) < len(prop_schema["anyOf"])):
                return None
            return self._generate_minimal_value(prop_name, (finite or non_null)[0], defs, seen_refs)

        default_type = "object" if "properties" in prop_schema else "string"
        prop_type = prop_schema.get("type", default_type)
        if prop_type == "string":
            value = f"mock_{prop_name}".ljust(prop_schema.get("minLength", 0), "x")
            return value[: prop_schema.get("maxLength")]
        if prop_type in ("integer", "number"):
            return self._generate_minimal_number(prop_schema, prop_type == "integer")
        if prop_type == "boolean":
            return False
        if prop_type == "array":
            prefix = prop_schema.get("prefixItems", [])
            length = self._array_length(prop_schema)
            item_schema = prop_schema.get("items") or {}
            return [
                self._generate_minimal_value(
                    prop_name,
                    prefix[i] if i < len(prefix) else item_schema,
                    defs,
                    seen_refs,
                )
                for i in range(length)
            ]
        if prop_type == "object":
            if "properties" in prop_schema:
                return self._generate_minimal_data(prop_schema, defs, seen_refs)
            return {}
        return None

    def _merge_all_of(
        self,
        schema: dict[str, Any],
        defs: dict[str, Any],
        seen_refs: frozenset[str],
    ) -> dict[str, Any]:
        """Flatten ``allOf`` branches (and their references) into one schema."""
        merged: dict[str, Any] = {}
        expanded: set[str] = set()
        own = {k: v for k, v in schema.items() if k not in ("allOf", _ORIGIN)}
        pending: list[tuple[dict[str, Any], frozenset[str]]] = [
            (branch, frozenset()) for branch in (own, *schema["allOf"])
        ]
        while pending:
            branch, origin = pending.pop(0)
            branch = dict(branch)
            ref = branch.pop("$ref", None)
            if isinstance(ref, str):
                def_name = ref.removeprefix("#/$defs/")
                if def_name in defs and def_name not in seen_refs | expanded:
                    expanded.add(def_name)
                    pending.append((defs[def_name], origin | {def_name}))
            pending.extend((nested, origin) for nested in branch.pop("allOf", []))
            for key, value in branch.items():
                if key == "properties":
                    properties = merged.setdefault(key, {})
                    for name, prop in value.items():
                        prop = {**prop, _ORIGIN: origin | prop.get(_ORIGIN, frozenset())}
                        if name in properties:
                            prop = {"allOf": [properties[name], prop]}
                        properties[name] = prop
                elif key == "required":
                    merged[key] = [*merged.get(key, []), *value]
                elif key in _LOWER_BOUNDS and key in merged:
                    merged[key] = max(merged[key], value)
                elif key in _UPPER_BOUNDS and key in merged:
                    merged[key] = min(merged[key], value)
                elif key == "enum" and key in merged:
                    merged[key] = [
                        item
                        for item in merged[key]
                        if any(_json_equal(item, other) for other in value)
                    ]
                    if not merged[key]:
                        raise ValueError("allOf enum branches share no value")
                else:
                    merged[key] = value
        # Without properties to carry it, the expanded ancestry rides on the schema itself.
        if merged and expanded and "properties" not in merged:
            merged[_ORIGIN] = frozenset(expanded)
        return merged

    def _leads_back(self, schema: dict[str, Any], seen_refs: frozenset[str]) -> bool:
        """Whether generating ``schema`` must re-enter an enclosing model."""
        if schema.get("$ref", "").removeprefix("#/$defs/") in seen_refs:
            return True
        if any(self._leads_back(branch, seen_refs) for branch in schema.get("allOf", [])):
            return True
        # Look at the array positions that would actually be generated.
        length = self._array_length(schema)
        positions = schema.get("prefixItems", [])[:length]
        if length > len(positions):
            positions = [*positions, schema.get("items") or {}]
        return any(self._leads_back(item, seen_refs) for item in positions)

    @staticmethod
    def _array_length(schema: dict[str, Any]) -> int:
        """Items to generate: prefixItems binds existing positions, maxItems may allow fewer."""
        prefix = len(schema.get("prefixItems", []))
        return max(schema.get("minItems", 0), min(prefix, schema.get("maxItems", prefix)))

    def _generate_minimal_number(self, schema: dict[str, Any], integer: bool) -> int | float:
        """Pick 1 when allowed, otherwise a value inside the strictest bounds."""
        low: Any = schema.get("minimum")
        high: Any = schema.get("maximum")
        above: Any = schema.get("exclusiveMinimum")
        below: Any = schema.get("exclusiveMaximum")

        if integer:
            lows = [math.ceil(low)] if low is not None else []
            lows += [math.floor(above) + 1] if above is not None else []
            highs = [math.floor(high)] if high is not None else []
            highs += [math.ceil(below) - 1] if below is not None else []
            value = max([1, *lows])
            return min([value, *highs])

        # An exclusive bound replaces an inclusive one only when at least as strict.
        if above is not None and low is not None:
            low, above = (None, above) if above >= low else (low, None)
        if below is not None and high is not None:
            high, below = (None, below) if below <= high else (high, None)

        number = 1.0
        too_low = (low is not None and number < low) or (above is not None and number <= above)
        too_high = (high is not None and number > high) or (below is not None and number >= below)
        if not (too_low or too_high):
            return number
        if low is not None:
            return float(low)
        if high is not None:
            return float(high)
        if above is None:
            return min(below - 1.0, math.nextafter(below, -math.inf))
        if below is None:
            return max(above + 1.0, math.nextafter(above, math.inf))
        return above / 2 + below / 2


def _json_equal(left: Any, right: Any) -> bool:
    """JSON Schema equality: booleans are not numbers, at any depth."""
    if isinstance(left, bool) or isinstance(right, bool):
        return left is right
    if isinstance(left, list | tuple) and isinstance(right, list | tuple):
        return len(left) == len(right) and all(map(_json_equal, left, right))
    if isinstance(left, dict) and isinstance(right, dict):
        return left.keys() == right.keys() and all(_json_equal(v, right[k]) for k, v in left.items())
    return bool(left == right)


def get_provider(provider_name: str, **kwargs: Any) -> LLMProvider:
    """Factory function to get an LLM provider by name.

    Args:
        provider_name: One of 'ollama', 'anthropic', 'openai', or 'mock'.
        **kwargs: Additional arguments to pass to the provider constructor.

    Returns:
        An LLMProvider instance.

    Raises:
        ValueError: If the provider name is not recognized.
    """
    providers = {
        "ollama": OllamaProvider,
        "anthropic": AnthropicProvider,
        "openai": OpenAIProvider,
        "mock": MockProvider,
    }

    if provider_name not in providers:
        available = ", ".join(providers.keys())
        raise ValueError(f"Unknown provider '{provider_name}'. Available: {available}")

    return providers[provider_name](**kwargs)
