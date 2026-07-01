"""ATS JSON extractor — fuzzy key mapping, NOT a fixed shape.

Accepts a single candidate object, a list of candidates, or a wrapper object.
Flattens nested keys and maps arbitrary key names to canonical fields via field_mapper.
"""
from __future__ import annotations

import json
import logging
import os
from typing import Any

from src.field_mapper import map_headers
from src.models import RawRecord
from src.extractors.common import apply_mapped_value, combine_name

logger = logging.getLogger("eightfold.extract.ats")

_WRAPPER_KEYS = ("candidates", "results", "data", "records", "people", "items")

# Top-level keys that are pipeline metadata, never candidate data.
# Skipping these prevents confidence scores from being mapped to name/city fields.
_SKIP_KEYS: frozenset[str] = frozenset({
    "field_confidence", "overall_confidence", "provenance", "decision_log",
    "_meta", "count", "candidate_id",
})


def _load(path: str) -> Any:
    with open(path, "r", encoding="utf-8-sig") as fh:
        return json.load(fh)


def _unwrap(data: Any) -> list[dict[str, Any]]:
    """Return a list of candidate dicts regardless of top-level shape."""
    if isinstance(data, list):
        return [d for d in data if isinstance(d, dict)]
    if isinstance(data, dict):
        for key in _WRAPPER_KEYS:
            if isinstance(data.get(key), list):
                return [d for d in data[key] if isinstance(d, dict)]
        return [data]
    return []


def _flatten(obj: Any, prefix: str = "") -> dict[str, Any]:
    """Flatten nested dicts to dotted keys; keep lists of scalars/objects intact."""
    out: dict[str, Any] = {}
    if isinstance(obj, dict):
        for k, v in obj.items():
            key = f"{prefix}.{k}" if prefix else str(k)
            if isinstance(v, dict):
                out.update(_flatten(v, key))
            else:
                out[key] = v
    return out


def extract(path: str, source_id: str | None = None) -> list[RawRecord]:
    source_id = source_id or os.path.basename(path)
    try:
        data = _load(path)
    except (OSError, json.JSONDecodeError, UnicodeDecodeError) as exc:
        logger.warning("Failed to read ATS JSON %s: %s", source_id, exc)
        return []

    candidates = _unwrap(data)
    if not candidates:
        logger.warning("ATS JSON %s contained no candidate objects", source_id)
        return []

    records: list[RawRecord] = []
    for i, cand in enumerate(candidates):
        rec = _candidate_to_record(cand, f"{source_id}:#{i + 1}")
        if rec.fields:
            records.append(rec)
    return records


def _candidate_to_record(cand: dict[str, Any], rec_source_id: str) -> RawRecord:
    rec = RawRecord(source_type="ats_json", source_id=rec_source_id)

    for ts_key in ("updated_at", "last_modified", "modified", "timestamp"):
        if cand.get(ts_key):
            rec.source_timestamp = str(cand[ts_key])
            break

    structured = {}
    for list_key in ("experience", "experiences", "work_experience", "work_history",
                     "employment_history", "positions", "jobs", "roles",
                     "education", "educations", "education_history", "skills"):
        if isinstance(cand.get(list_key), list):
            structured[list_key] = cand[list_key]

    flat = _flatten(cand)
    for key in list(flat.keys()):
        top = key.split(".")[0]
        # Drop structured list fields and pipeline-level metadata keys
        if top in structured or top in _SKIP_KEYS:
            flat.pop(key, None)

    mappings = map_headers(list(flat.keys()))
    name_parts: dict[str, str] = {}
    for key, value in flat.items():
        mapping = mappings.get(key)
        if mapping is None:
            rec.unmapped[key] = value
            continue
        method = "fuzzy_matched" if mapping.method == "fuzzy" else "direct"
        apply_mapped_value(rec, mapping, value, method=method, name_parts=name_parts)

    if "full_name" not in rec.fields and name_parts:
        full = combine_name(name_parts.get("first_name"), name_parts.get("last_name"))
        if full:
            rec.set("full_name", full, method="direct")

    _apply_structured(rec, structured)
    return rec


def _apply_structured(rec: RawRecord, structured: dict[str, list]) -> None:
    """Map already-structured list fields with light per-item key mapping."""
    exp_src = (structured.get("experience") or structured.get("experiences")
               or structured.get("work_experience") or structured.get("work_history")
               or structured.get("employment_history") or structured.get("positions")
               or structured.get("jobs") or structured.get("roles"))
    if exp_src:
        exp = [_map_experience_item(it) for it in exp_src if isinstance(it, dict)]
        # Require at least a title, start date, or summary — a company+end alone
        # is a ghost/stub row that carries no useful information.
        exp = [
            e for e in exp
            if e.get("title") or e.get("start") or e.get("summary")
        ]
        if exp:
            rec.set("experience", exp, method="direct")

    edu_src = (structured.get("education") or structured.get("educations")
               or structured.get("education_history"))
    if edu_src:
        edu = [_map_education_item(it) for it in edu_src if isinstance(it, dict)]
        edu = [e for e in edu if any(e.values())]
        if edu:
            rec.set("education", edu, method="direct")

    skills_src = structured.get("skills")
    if skills_src:
        names = []
        for it in skills_src:
            if isinstance(it, str):
                names.append(it.strip())
            elif isinstance(it, dict):
                n = it.get("name") or it.get("skill") or it.get("title")
                if n:
                    names.append(str(n).strip())
        names = [n for n in names if n]
        if names:
            rec.set("skills", names, method="direct")


def _pick(d: dict, *keys) -> Any:
    lowered = {str(k).lower(): v for k, v in d.items()}
    for key in keys:
        if lowered.get(key) not in (None, ""):
            return lowered[key]
    return None


def _map_experience_item(it: dict) -> dict:
    return {
        "company": _pick(it, "company", "employer", "organization", "organisation", "company_name"),
        "title": _pick(it, "title", "role", "position", "job_title"),
        "start": _pick(it, "start", "start_date", "from", "started"),
        "end": _pick(it, "end", "end_date", "to", "ended"),
        "summary": _pick(it, "summary", "description", "details"),
    }


def _map_education_item(it: dict) -> dict:
    return {
        "institution": _pick(it, "institution", "school", "university", "college", "name"),
        "degree": _pick(it, "degree", "qualification"),
        "field": _pick(it, "field", "field_of_study", "major", "specialization"),
        "end_year": _pick(it, "end_year", "graduation_year", "year", "end", "graduated"),
    }
