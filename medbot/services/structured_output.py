"""Provider-compatible JSON schemas with strict local Pydantic validation."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel


def gemini_json_schema(model: type[BaseModel]) -> dict[str, Any]:
    """Return JSON Schema without keywords rejected by some Gemini endpoints.

    ``extra='forbid'`` intentionally adds ``additionalProperties: false`` to the
    Pydantic schema.  The Gemini endpoint used by this project currently rejects that
    keyword in generation configuration.  We remove it only from the provider hint;
    parsing still uses the original strict Pydantic model and rejects extra fields.
    """
    schema = model.model_json_schema()

    def clean(value: Any) -> Any:
        if isinstance(value, dict):
            return {
                key: clean(item)
                for key, item in value.items()
                if key != "additionalProperties"
            }
        if isinstance(value, list):
            return [clean(item) for item in value]
        return value

    return clean(schema)
