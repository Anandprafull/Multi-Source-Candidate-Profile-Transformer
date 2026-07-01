"""Validate a projected output against the requested config shape (jsonschema)."""
from __future__ import annotations

from typing import Any

try:
    import jsonschema
except ImportError:
    jsonschema = None

_TYPE_MAP = {
    "string": "string",
    "number": "number",
    "integer": "integer",
    "boolean": "boolean",
    "array": "array",
    "object": "object",
}


def build_schema(config: dict) -> dict[str, Any]:
    """Construct a JSON Schema from a projection config's field specs."""
    on_missing = config.get("on_missing", "null")
    properties: dict[str, Any] = {}
    required: list[str] = []

    for spec in config.get("fields", []):
        path = spec.get("path")
        if not path or "." in path:
            continue
        json_type = _TYPE_MAP.get(spec.get("type", "string"), "string")
        type_list = [json_type]
        if on_missing == "null":
            type_list.append("null")
        properties[path] = {"type": type_list}
        if spec.get("required") and on_missing != "null":
            required.append(path)

    return {
        "$schema": "http://json-schema.org/draft-07/schema#",
        "type": "object",
        "properties": properties,
        "required": required,
        "additionalProperties": True,
    }


def validate_output(output: dict, config: dict) -> tuple[bool, list[str]]:
    """Validate one projected record. Returns (ok, [error messages])."""
    if output.get("_error"):
        return False, [output["_error"]]

    if jsonschema is None:
        # Simple fallback validation
        return True, ["jsonschema package not installed; skipped full schema validation"]

    schema = build_schema(config)
    validator = jsonschema.Draft7Validator(schema)
    errors = sorted(validator.iter_errors(output), key=lambda e: list(e.path))
    if not errors:
        return True, []
    return False, [f"{'/'.join(str(p) for p in e.path) or '(root)'}: {e.message}"
                   for e in errors]
