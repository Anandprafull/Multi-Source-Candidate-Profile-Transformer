"""Shared helpers used by multiple extractors."""
from __future__ import annotations

import re
from typing import Any
from src.field_mapper import FieldMapping, LIST_FIELDS
from src.models import RawRecord

_SPLIT_RE = re.compile(r"[;,|/]| and ")
_EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_URL_RE = re.compile(r"https?://[^\s,;]+", re.I)


def split_multi(value: Any) -> list[str]:
    """Split a delimited string (skills, emails) into a clean list of strings."""
    if value is None:
        return []
    if isinstance(value, list):
        items = [str(v).strip() for v in value]
    else:
        items = [p.strip() for p in _SPLIT_RE.split(str(value))]
    return [i for i in items if i]


def parse_location_blob(value: Any) -> dict[str, str]:
    """Best-effort split of 'City, Region, Country' without inventing parts."""
    if value is None:
        return {}
    s = str(value).strip()
    if not s:
        return {}
    parts = [p.strip() for p in s.split(",") if p.strip()]
    out: dict[str, str] = {}
    if len(parts) == 1:
        out["location.city"] = parts[0]
    elif len(parts) == 2:
        out["location.city"], out["location.country"] = parts
    elif len(parts) >= 3:
        out["location.city"] = parts[0]
        out["location.region"] = parts[1]
        out["location.country"] = parts[2]
    return out


def combine_name(first: str | None, last: str | None) -> str | None:
    full = " ".join(p.strip() for p in (first, last) if p and str(p).strip())
    return full or None


def coerce_scalar(value: Any) -> Any:
    """Trim strings; leave other types as-is."""
    if isinstance(value, str):
        return value.strip()
    return value


def apply_mapped_value(
    record: RawRecord,
    mapping: FieldMapping,
    value: Any,
    method: str = "direct",
    name_parts: dict[str, str] | None = None,
) -> None:
    """Write a single source column's value into the RawRecord under its
    canonical staging field, handling special cases (names, location blobs,
    list fields). `name_parts` accumulates first/last for later combination.
    """
    if value is None or (isinstance(value, str) and not value.strip()):
        return
    canon = mapping.canonical
    if canon is None:
        record.unmapped[mapping.source_name] = value
        return

    score = mapping.score

    if canon in ("first_name", "last_name") and name_parts is not None:
        name_parts[canon] = str(value).strip()
        return

    if canon == "location.city_region_country":
        for loc_field, loc_val in parse_location_blob(value).items():
            record.set(loc_field, loc_val, method=method, map_score=score)
        return

    if canon == "headline_summary":
        record.set("headline", coerce_scalar(value), method=method, map_score=score)
        return

    if canon in ("emails", "phones", "skills"):
        existing = record.fields.get(canon, [])
        merged = list(existing) + split_multi(value)
        seen, out = set(), []
        for item in merged:
            k = item.lower()
            if k not in seen:
                seen.add(k)
                out.append(item)
        if out:
            record.fields[canon] = out
            record.methods[canon] = method
            record.map_scores[canon] = score
        return

    if canon in LIST_FIELDS and not isinstance(value, list):
        record.set(canon, split_multi(value), method=method, map_score=score)
        return

    record.set(canon, coerce_scalar(value), method=method, map_score=score)


def find_emails(text: str) -> list[str]:
    return list(dict.fromkeys(_EMAIL_RE.findall(text or "")))


def find_urls(text: str) -> list[str]:
    return list(dict.fromkeys(_URL_RE.findall(text or "")))
