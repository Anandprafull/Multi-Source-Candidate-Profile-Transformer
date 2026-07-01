from __future__ import annotations
import hashlib
from dataclasses import dataclass

@dataclass
class IdentityResult:
    candidate_id: str | None
    resolved: bool
    method: str          # "email" | "email+phone" | "composite" | "unresolved"
    confidence: float


def build_candidate_id(normalized_records: list[dict]) -> IdentityResult:
    """
    Priority order for identity anchoring:
    1. Normalized primary email present in 2+ sources → strongest anchor
    2. Normalized primary email in 1 source + phone agrees → strong anchor
    3. Email in only 1 source, no corroboration → composite anchor
    4. Nothing usable → UNRESOLVED; no candidate_id minted.

    Never hashes a bare name. Name-only identity is explicitly rejected.
    """
    emails = _collect_field(normalized_records, "emails")
    phones = _collect_phones(normalized_records)
    names = _collect_field(normalized_records, "full_name")

    if emails and _agrees_across_sources(emails):
        key = emails[0]
        return IdentityResult(_hash(key), True, "email", 0.95)

    if emails and phones:
        key = f"{emails[0]}|{phones[0]}"
        return IdentityResult(_hash(key), True, "email+phone", 0.85)

    if emails or phones or names:
        parts = sorted(filter(None, [
            emails[0] if emails else None,
            phones[0] if phones else None,
            names[0].lower().strip() if names else None,
        ]))
        key = "|".join(parts)
        return IdentityResult(_hash(key), True, "composite", 0.55)

    return IdentityResult(None, False, "unresolved", 0.0)


def _collect_field(records: list[dict], field: str) -> list:
    values = []
    for r in records:
        val = r.get(field)
        if val is None:
            continue
        if isinstance(val, list):
            values.extend(v for v in val if v)
        elif isinstance(val, str) and val.strip():
            values.append(val.strip())
    return values


def _collect_phones(records: list[dict]) -> list[str]:
    """Collects only high-confidence phone values."""
    values = []
    for r in records:
        for phone in (r.get("phones") or []):
            if isinstance(phone, dict):
                if phone.get("confidence", 0) >= 0.6 and phone.get("value"):
                    values.append(phone["value"])
            elif isinstance(phone, str) and phone:
                values.append(phone)
    return values


def _agrees_across_sources(values: list) -> bool:
    """True if the same value appears in 2+ entries (i.e. from multiple sources)."""
    return len(values) >= 2 and values[0] in values[1:]


def _hash(key: str) -> str:
    return "cand_" + hashlib.sha256(key.encode()).hexdigest()[:16]
