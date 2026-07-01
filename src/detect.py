"""Source-type detection.

Classifies each input file by extension and, when ambiguous (e.g. a `.json`
that is actually a LinkedIn export vs a generic ATS blob), by light shape
inspection. Unknown/empty/corrupt inputs return ("unknown", reason) so the
pipeline can log + skip them instead of crashing.
"""
from __future__ import annotations

import json
import os

# extension -> source_type
_EXT_MAP = {
    ".csv": "csv",
    ".tsv": "csv",
    ".json": "ats_json",   # may be reclassified to "linkedin" by shape
    ".pdf": "resume",
    ".docx": "resume",
    ".doc": "resume",
    ".txt": "notes",
    ".md": "notes",
    ".zip": "linkedin",
}

# Keys that strongly suggest a LinkedIn-style export rather than a generic ATS blob.
_LINKEDIN_HINT_KEYS = {
    "headline", "positions", "educations", "experiences",
    "publicidentifier", "vanityname", "miniprofile",
}


def detect_source_type(path: str) -> tuple[str, str]:
    """Return (source_type, note). source_type is one of SOURCE_TYPES or 'unknown'."""
    if not os.path.exists(path):
        return "unknown", f"file not found: {path}"

    try:
        if os.path.getsize(path) == 0:
            return "unknown", "empty file"
    except OSError as exc:
        return "unknown", f"cannot stat file: {exc}"

    ext = os.path.splitext(path)[1].lower()
    base_type = _EXT_MAP.get(ext)
    if base_type is None:
        return "unknown", f"unsupported extension: {ext or '(none)'}"

    if base_type == "ats_json":
        return _classify_json(path)

    return base_type, ext


def _classify_json(path: str) -> tuple[str, str]:
    """Distinguish a LinkedIn-style export from a generic ATS JSON blob."""
    try:
        with open(path, "r", encoding="utf-8-sig") as fh:
            data = json.load(fh)
    except (json.JSONDecodeError, UnicodeDecodeError, OSError) as exc:
        return "unknown", f"invalid JSON: {exc}"

    candidate = data
    if isinstance(data, list) and data:
        candidate = data[0]

    if isinstance(candidate, dict):
        lower_keys = {str(k).lower() for k in candidate.keys()}
        if lower_keys & _LINKEDIN_HINT_KEYS:
            return "linkedin", "json with linkedin-shaped keys"

    return "ats_json", ".json"
