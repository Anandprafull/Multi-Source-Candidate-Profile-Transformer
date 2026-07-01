"""Fuzzy header / key -> canonical field mapping.

Used by the CSV, ATS-JSON and LinkedIn extractors so they tolerate *arbitrary*
real-world column / key names instead of being hardcoded to one file's shape.
"""
from __future__ import annotations

import re
import json
import os
from dataclasses import dataclass
from rapidfuzz import fuzz, process

# Canonical staging field -> list of alias phrases (already lowercase).
# These are *staging* names; nested canonical structures use dotted keys.
ALIAS_TABLE: dict[str, list[str]] = {
    "full_name": [
        "full name", "name", "candidate name", "candidate", "applicant name",
        "applicant", "contact name", "person name", "fullname",
        "given name and surname", "first and last name", "employee name",
    ],
    "first_name": ["first name", "firstname", "given name", "fname"],
    "last_name": ["last name", "lastname", "surname", "family name", "lname"],
    "emails": [
        "email", "e-mail", "email address", "emailaddress", "mail",
        "contact email", "primary email", "work email", "e mail",
    ],
    "phones": [
        "phone", "phone number", "telephone", "mobile", "mobile number",
        "cell", "cell phone", "contact number", "tel", "phone no", "mobile no",
    ],
    "location.city": ["city", "town", "city name", "current city", "location city"],
    "location.region": [
        "region", "state", "province", "county", "state/region", "state province",
    ],
    "location.country": ["country", "nation", "country name", "country code", "location country"],
    "location.city_region_country": [
        "location", "address", "current location", "based in", "geo", "place",
    ],
    "links.linkedin": [
        "linkedin", "linkedin url", "linkedin profile", "linkedin link",
        "li profile", "linked in",
    ],
    "links.github": [
        "github", "github url", "github profile", "github username", "git hub",
        "gh username", "github handle",
    ],
    "links.portfolio": [
        "portfolio", "website", "personal website", "portfolio url", "blog",
        "homepage", "personal site",
    ],
    "headline": [
        "headline", "title", "current title", "job title", "role", "position",
        "designation", "current role", "professional headline", "summary headline",
    ],
    "current_company": [
        "current company", "company", "employer", "organization", "organisation",
        "current employer", "company name", "current organization", "workplace",
    ],
    "current_title": [
        "current title", "current position", "current role", "current job title",
    ],
    "years_experience": [
        "years experience", "years of experience", "experience years",
        "total experience", "yoe", "exp years", "years exp", "experience (years)",
    ],
    "skills": [
        "skills", "skill set", "skillset", "key skills", "technical skills",
        "competencies", "technologies", "tech stack", "tools", "expertise",
    ],
    "education": [
        "education", "degree", "qualification", "academics", "education history",
        "schooling", "university",
    ],
    "experience": [
        "experience", "work experience", "employment history", "work history",
        "professional experience", "career history",
    ],
    "headline_summary": ["bio", "about", "summary", "profile summary", "overview"],
}


def load_overrides():
    paths = [
        os.path.join(os.path.dirname(__file__), "..", "configs", "field_aliases_override.json"),
        os.path.normpath("configs/field_aliases_override.json"),
    ]
    for path in paths:
        if os.path.exists(path):
            try:
                with open(path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    for key, canon in data.items():
                        canon_field = canon.strip()
                        key_clean = key.strip().lower()
                        if canon_field in ALIAS_TABLE:
                            if key_clean not in ALIAS_TABLE[canon_field]:
                                ALIAS_TABLE[canon_field].append(key_clean)
            except Exception:
                pass


# Load any config overrides before precomputing dictionaries
load_overrides()

# Precompute (alias_phrase -> canonical) for fast lookup, and a flat alias list.
_ALIAS_TO_CANON: dict[str, str] = {}
for _canon, _aliases in ALIAS_TABLE.items():
    for _a in _aliases:
        _ALIAS_TO_CANON[_a.lower()] = _canon
_ALL_ALIASES: list[str] = list(_ALIAS_TO_CANON.keys())


@dataclass
class FieldMapping:
    source_name: str            # original column/key name as the user provided it
    canonical: str | None       # canonical staging field, or None if unmapped
    score: float                # 0..1 confidence in this mapping
    method: str                 # "exact" | "alias" | "fuzzy" | "unmapped"

    @property
    def mapped(self) -> bool:
        return self.canonical is not None


def _norm(name: str) -> str:
    """Lowercase and collapse punctuation/underscores to single spaces."""
    s = (name or "").strip().lower()
    s = re.sub(r"[_\-./\\]+", " ", s)
    s = re.sub(r"[^a-z0-9 ]+", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def map_field(name: str, threshold: float = 0.80) -> FieldMapping:
    """Map a single column/key name to its closest canonical staging field."""
    norm = _norm(name)
    if not norm:
        return FieldMapping(name, None, 0.0, "unmapped")

    # 1. Exact alias hit.
    if norm in _ALIAS_TO_CANON:
        return FieldMapping(name, _ALIAS_TO_CANON[norm], 1.0, "exact")

    # 1b. Last-segment exact hit: handles dotted/flattened keys like
    # "location.state" -> "state", "contact.home_country" -> "country".
    words = norm.split(" ")
    if len(words) > 1:
        last = words[-1]
        if last in _ALIAS_TO_CANON:
            return FieldMapping(name, _ALIAS_TO_CANON[last], 0.9, "alias")
        last_two = " ".join(words[-2:])
        if last_two in _ALIAS_TO_CANON:
            return FieldMapping(name, _ALIAS_TO_CANON[last_two], 0.92, "alias")

    # 2. Fuzzy match against all aliases (token_sort handles word reordering).
    match = process.extractOne(
        norm, _ALL_ALIASES, scorer=fuzz.token_sort_ratio
    )
    if match:
        alias, raw_score, _ = match
        score = raw_score / 100.0
        if score >= threshold:
            return FieldMapping(name, _ALIAS_TO_CANON[alias], score, "fuzzy")

    return FieldMapping(name, None, (match[1] / 100.0 if match else 0.0), "unmapped")


def map_headers(
    names: list[str], threshold: float = 0.80
) -> dict[str, FieldMapping]:
    """Map every column/key name. Returns {source_name: FieldMapping}."""
    return {n: map_field(n, threshold) for n in names}


# Canonical staging fields that are inherently multi-valued (list-shaped).
LIST_FIELDS = {"emails", "phones", "skills", "experience", "education"}
