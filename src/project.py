"""Runtime config projection layer (Stage 6).

Stateless: reads the canonical merged record + a runtime config and produces the
requested output shape.
"""
from __future__ import annotations

import re
from typing import Any
from src import normalize

_PART_RE = re.compile(r"^([A-Za-z0-9_]+)(\[(\d*)\])?$")

_NORMALIZERS = {
    "phone": lambda v: normalize.normalize_phone(v),
    "country": lambda v: normalize.normalize_country(v),
    "date": lambda v: normalize.normalize_date(v),
    "skill": lambda v: normalize.normalize_skill(v),
}


class ProjectionError(Exception):
    """Raised when on_missing='error' and a required field is genuinely missing."""


def _resolve(data: Any, parts: list[str]) -> tuple[Any, bool]:
    """Resolve a parsed `from` path against the canonical record."""
    if not parts:
        return data, True
    part, rest = parts[0], parts[1:]
    m = _PART_RE.match(part)
    if not m:
        return None, False
    name, bracket, idx = m.group(1), m.group(2), m.group(3)

    if not isinstance(data, dict) or name not in data:
        return None, False
    val = data[name]

    if bracket is None:
        return _resolve(val, rest)

    if not isinstance(val, list):
        return None, False

    if idx == "":  # array projection: apply rest to every element
        out = []
        for item in val:
            sub, found = _resolve(item, rest)
            if found and sub is not None:
                out.append(sub)
        return out, True

    try:
        i = int(idx)
        if i >= len(val):
            return None, False
        return _resolve(val[i], rest)
    except (ValueError, TypeError):
        return None, False


def resolve_from(canonical: dict, from_path: str) -> tuple[Any, bool]:
    return _resolve(canonical, from_path.split("."))


def _apply_normalize(value: Any, kind: str) -> Any:
    fn = _NORMALIZERS.get(kind)
    if fn is None:
        return value
    if isinstance(value, list):
        out = []
        for v in value:
            res = fn(v)
            out.append(res.value if res.ok else v)
        return out
    res = fn(value)
    return res.value if res.ok else value


def _set_path(out: dict, path: str, value: Any) -> None:
    parts = path.split(".")
    node = out
    for p in parts[:-1]:
        node = node.setdefault(p, {})
    node[parts[-1]] = value


def _is_empty(value: Any) -> bool:
    return value is None or value == "" or value == [] or value == {}


# Access levels that may view provenance detail
_PROVENANCE_ACCESS_LEVELS = {"admin", "recruiter_lead"}


def project(
    canonical: dict,
    config: dict,
    access_level: str = "recruiter",
) -> dict[str, Any]:
    """Project a single canonical record through a config.

    Args:
        canonical:    The fully merged canonical profile dict.
        config:       Projection config (fields, on_missing, include_confidence, include_provenance).
        access_level: Caller's access level. Provenance is gated to 'admin' / 'recruiter_lead'.

    Returns:
        Projected output dict.
    """
    on_missing = config.get("on_missing", "null")
    include_confidence = bool(config.get("include_confidence", False))
    include_provenance = bool(config.get("include_provenance", False))
    fields = config.get("fields", [])

    out: dict[str, Any] = {}

    for spec in fields:
        path = spec.get("path")
        from_path = spec.get("from", path)
        if not path or not from_path:
            continue

        value, found = resolve_from(canonical, from_path)
        if found and spec.get("normalize") and not _is_empty(value):
            value = _apply_normalize(value, spec["normalize"])

        if not found or _is_empty(value):
            required = bool(spec.get("required", False))
            if on_missing == "error" and required:
                raise ProjectionError(
                    f"required field '{path}' (from '{from_path}') is missing")
            if on_missing == "omit":
                continue
            _set_path(out, path, None)
            continue

        _set_path(out, path, value)

    if include_confidence:
        can_see_provenance = (
            include_provenance
            and access_level in _PROVENANCE_ACCESS_LEVELS
        )
        out["_meta"] = {
            "overall_confidence": canonical.get("overall_confidence"),
            "candidate_id": canonical.get("candidate_id"),
            "identity_method": canonical.get("identity_method"),
            "identity_plausibility": canonical.get("identity_plausibility"),
            "plausibility_flags": canonical.get("plausibility_flags"),
            "provenance": canonical.get("provenance", []) if can_see_provenance else [],
            "decision_log": canonical.get("decision_log", []) if can_see_provenance else [],
        }

    return out


def project_all(
    canonicals: list[dict],
    config: dict,
    access_level: str = "recruiter",
) -> list[dict]:
    """Project many candidates; an error on one becomes an inline error entry."""
    results = []
    for canonical in canonicals:
        try:
            results.append(project(canonical, config, access_level=access_level))
        except ProjectionError as exc:
            results.append({
                "_error": str(exc),
                "candidate_id": canonical.get("candidate_id"),
            })
    return results
