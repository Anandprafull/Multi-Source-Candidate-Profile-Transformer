"""Deterministic normalization functions (NO LLM).

Each function is pure and unit-testable. On unrecognized/ambiguous input they
return a NormResult with ok=False and the original value preserved in `.raw`,
so the merge stage can keep a `_raw` shadow and emit null (confidence 0) rather
than a wrong-but-confident value.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from typing import Any

import phonenumbers
import pycountry
from urllib.parse import urlparse, urlunparse
from dateutil import parser as date_parser
from rapidfuzz import fuzz, process

_TAXONOMY_PATH = os.path.join(os.path.dirname(__file__), "skills_taxonomy.json")


@dataclass
class NormResult:
    value: Any           # normalized value, or None if normalization failed
    ok: bool             # True if normalization succeeded
    raw: Any             # the original input (kept for _raw shadow on failure)
    method: str = "normalized"   # "normalized" | "direct" | "fuzzy_matched"
    fuzzy: bool = False  # True if a fuzzy match was used (confidence should drop)


# ---------------------------------------------------------------------------
# Dates -> YYYY-MM
# ---------------------------------------------------------------------------
_PRESENT_RE = re.compile(r"^(present|current|now|ongoing|till date|to date)$", re.I)
_YEAR_ONLY_RE = re.compile(r"^\s*(19|20)\d{2}\s*$")


def normalize_date(value: Any) -> NormResult:
    """Normalize a date-ish string to 'YYYY-MM'. 'present'/'current' -> 'present'.

    A bare year ('2019') normalizes to '2019' (no month invented)."""
    if value is None:
        return NormResult(None, False, value)
    s = str(value).strip()
    if not s:
        return NormResult(None, False, value)

    if _PRESENT_RE.match(s):
        return NormResult("present", True, value)

    if _YEAR_ONLY_RE.match(s):
        return NormResult(s.strip(), True, value)

    try:
        dt = date_parser.parse(s, default=date_parser.parse("2000-01-01"))
        return NormResult(f"{dt.year:04d}-{dt.month:02d}", True, value)
    except (ValueError, OverflowError, TypeError):
        return NormResult(None, False, value)


# ---------------------------------------------------------------------------
# Phones -> E.164
# ---------------------------------------------------------------------------
def normalize_phone(value: Any, default_region: str | None = None) -> NormResult:
    """Normalize a phone number to E.164 ('+14155552671')."""
    if value is None:
        return NormResult(None, False, value)
    s = str(value).strip()
    if not s:
        return NormResult(None, False, value)

    def _fmt(parsed) -> str:
        return phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164)

    explicit_regions: list[str | None] = []
    if s.startswith("+"):
        explicit_regions.append(None)
    if default_region:
        explicit_regions.append(default_region.upper())

    possible_fallback: str | None = None
    for region in explicit_regions:
        try:
            parsed = phonenumbers.parse(s, region)
        except phonenumbers.NumberParseException:
            continue
        if phonenumbers.is_valid_number(parsed):
            return NormResult(_fmt(parsed), True, value)
        if possible_fallback is None and phonenumbers.is_possible_number(parsed):
            possible_fallback = _fmt(parsed)
    if possible_fallback is not None:
        return NormResult(possible_fallback, True, value)

    if not explicit_regions:
        for region in ("US", "GB", "IN"):
            try:
                parsed = phonenumbers.parse(s, region)
            except phonenumbers.NumberParseException:
                continue
            if phonenumbers.is_valid_number(parsed):
                return NormResult(_fmt(parsed), True, value)

    return NormResult(None, False, value)


# ---------------------------------------------------------------------------
# Country -> ISO-3166 alpha-2
# ---------------------------------------------------------------------------
_COUNTRY_TO_ISO2: dict[str, str] = {
    "united states": "US", "united states of america": "US", "usa": "US",
    "u.s.a.": "US", "u.s.": "US", "us": "US", "america": "US",
    "united kingdom": "GB", "uk": "GB", "u.k.": "GB", "great britain": "GB",
    "britain": "GB", "england": "GB", "gb": "GB",
    "india": "IN", "in": "IN", "bharat": "IN",
    "canada": "CA", "ca": "CA",
    "australia": "AU", "au": "AU",
    "germany": "DE", "deutschland": "DE", "de": "DE",
    "france": "FR", "fr": "FR",
    "spain": "ES", "españa": "ES", "espana": "ES", "es": "ES",
    "italy": "IT", "it": "IT",
    "netherlands": "NL", "holland": "NL", "nl": "NL",
    "ireland": "IE", "ie": "IE",
    "singapore": "SG", "sg": "SG",
    "japan": "JP", "jp": "JP",
    "china": "CN", "cn": "CN",
    "brazil": "BR", "brasil": "BR", "br": "BR",
    "mexico": "MX", "méxico": "MX", "mx": "MX",
    "poland": "PL", "pl": "PL",
    "sweden": "SE", "se": "SE",
    "switzerland": "CH", "ch": "CH",
    "united arab emirates": "AE", "uae": "AE", "ae": "AE",
    "new zealand": "NZ", "nz": "NZ",
    "south africa": "ZA", "za": "ZA",
    "israel": "IL", "il": "IL",
    "portugal": "PT", "pt": "PT",
    "norway": "NO", "no": "NO",
    "denmark": "DK", "dk": "DK",
    "finland": "FI", "fi": "FI",
    "ukraine": "UA", "ua": "UA",
}
_VALID_ISO2 = set(_COUNTRY_TO_ISO2.values())


def normalize_country(value: Any) -> NormResult:
    """Normalize a country name/code to ISO-3166 alpha-2 (e.g. 'US')."""
    if value is None:
        return NormResult(None, False, value)
    s = str(value).strip()
    if not s:
        return NormResult(None, False, value)

    lookup_key = s.lower().strip().rstrip(".")
    if lookup_key in _COUNTRY_TO_ISO2:
        return NormResult(_COUNTRY_TO_ISO2[lookup_key], True, value)

    # Try exact Alpha-2 match
    if len(s) == 2:
        try:
            country = pycountry.countries.get(alpha_2=s.upper())
            if country:
                return NormResult(country.alpha_2, True, value)
        except (KeyError, AttributeError):
            pass

    # Try Alpha-3 match
    if len(s) == 3:
        try:
            country = pycountry.countries.get(alpha_3=s.upper())
            if country:
                return NormResult(country.alpha_2, True, value)
        except (KeyError, AttributeError):
            pass

    # Try full name lookup via pycountry
    try:
        country = pycountry.countries.get(name=s)
        if country:
            return NormResult(country.alpha_2, True, value)
    except (KeyError, AttributeError):
        pass

    # Try official_name lookup
    try:
        country = pycountry.countries.get(official_name=s)
        if country:
            return NormResult(country.alpha_2, True, value)
    except (KeyError, AttributeError):
        pass

    # Try fuzzy search as last resort via pycountry
    try:
        results = pycountry.countries.search_fuzzy(s)
        if results:
            return NormResult(results[0].alpha_2, True, value, method="fuzzy_matched", fuzzy=True)
    except Exception:
        pass

    # Fallback to static mapping with fuzzy matching
    match = process.extractOne(lookup_key, list(_COUNTRY_TO_ISO2.keys()), scorer=fuzz.ratio)
    if match and match[1] >= 90:
        return NormResult(_COUNTRY_TO_ISO2[match[0]], True, value, method="fuzzy_matched", fuzzy=True)

    return NormResult(None, False, value)


# ---------------------------------------------------------------------------
# Name Normalization (Smart Title Case)
# ---------------------------------------------------------------------------
_NAME_PREFIXES: set[str] = {
    "mc", "mac", "de", "di", "da", "del", "van", "von",
    "le", "la", "el", "al", "bin", "ibn",
}


def _title_case_name_part(part: str) -> str:
    if not part:
        return ""
    # Handle hyphenated parts: "smith-jones" -> "Smith-Jones"
    if "-" in part:
        return "-".join(_title_case_name_part(p) for p in part.split("-"))
    # Handle apostrophes: "o'connor" -> "O'Connor"
    if "'" in part:
        return "'".join(_title_case_name_part(p) for p in part.split("'"))

    lower = part.lower()
    # Check prefixes like Mc/Mac
    for prefix in ("mc", "mac"):
        if lower.startswith(prefix) and len(lower) > len(prefix):
            return prefix.capitalize() + lower[len(prefix):].capitalize()

    # Check standalone lowercase prefixes (e.g. van, von, de)
    if lower in _NAME_PREFIXES:
        return lower

    return part.capitalize()


def normalize_name(value: Any) -> NormResult:
    """Normalize a person's name to title case, preserving special prefixes."""
    if value is None:
        return NormResult(None, False, value)
    s = str(value).strip()
    if not s:
        return NormResult(None, False, value)

    # Collapse multiple whitespace
    cleaned = re.sub(r"\s+", " ", s)
    
    parts = []
    for part in cleaned.split(" "):
        parts.append(_title_case_name_part(part))
    
    normalized = " ".join(parts)
    return NormResult(normalized, True, value)


# ---------------------------------------------------------------------------
# URL Normalization
# ---------------------------------------------------------------------------
def normalize_url(value: Any) -> NormResult:
    """Normalize a URL: ensure scheme, lowercase domain, strip trailing slash."""
    if value is None:
        return NormResult(None, False, value)
    s = str(value).strip()
    if not s:
        return NormResult(None, False, value)

    cleaned = s
    if not re.match(r"^https?://", cleaned, re.IGNORECASE):
        cleaned = f"https://{cleaned}"

    try:
        parsed = urlparse(cleaned)
    except ValueError:
        return NormResult(None, False, value)

    if not parsed.netloc:
        return NormResult(None, False, value)

    scheme = parsed.scheme.lower()
    netloc = parsed.netloc.lower()
    path = parsed.path.rstrip("/")

    normalized = urlunparse((
        scheme,
        netloc,
        path,
        parsed.params,
        parsed.query,
        parsed.fragment,
    ))
    return NormResult(normalized, True, value)


# ---------------------------------------------------------------------------
# Skills -> canonical taxonomy name
# ---------------------------------------------------------------------------
_taxonomy_cache: dict[str, str] | None = None
_canonical_names_cache: list[str] | None = None


def _load_taxonomy() -> tuple[dict[str, str], list[str]]:
    global _taxonomy_cache, _canonical_names_cache
    if _taxonomy_cache is not None and _canonical_names_cache is not None:
        return _taxonomy_cache, _canonical_names_cache

    with open(_TAXONOMY_PATH, "r", encoding="utf-8") as fh:
        raw = json.load(fh)

    alias_to_canon: dict[str, str] = {}
    for canon, aliases in raw.items():
        alias_to_canon[canon.lower()] = canon
        for alias in aliases:
            alias_to_canon[str(alias).lower()] = canon
    _taxonomy_cache = alias_to_canon
    _canonical_names_cache = list(raw.keys())
    return _taxonomy_cache, _canonical_names_cache


def normalize_skill(value: Any, threshold: int = 85) -> NormResult:
    """Canonicalize a skill name via the taxonomy, fuzzy fallback at `threshold`."""
    if value is None:
        return NormResult(None, False, value)
    s = str(value).strip()
    if not s:
        return NormResult(None, False, value)

    alias_to_canon, _ = _load_taxonomy()
    key = s.lower().strip()

    if key in alias_to_canon:
        return NormResult(alias_to_canon[key], True, value, method="normalized")

    match = process.extractOne(key, list(alias_to_canon.keys()), scorer=fuzz.token_sort_ratio)
    if match and match[1] >= threshold:
        return NormResult(alias_to_canon[match[0]], True, value, method="fuzzy_matched", fuzzy=True)

    cleaned = re.sub(r"\s+", " ", s).strip()
    return NormResult(cleaned, True, value, method="direct")


# ---------------------------------------------------------------------------
# Company and Title Cleanups (Fuzzy keys)
# ---------------------------------------------------------------------------
_COMPANY_SUFFIX = re.compile(
    r"\b(corp|corporation|inc|incorporated|llc|ltd|limited|co|gmbh|plc)\b\.?",
    re.IGNORECASE,
)


def clean_company_name(name: str) -> str:
    """Normalize a company name for dedup ('Globex Corp' ~ 'Globex')."""
    s = _COMPANY_SUFFIX.sub("", (name or "").lower())
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


_TITLE_QUALIFIER = re.compile(
    r"\b(senior|sr\.?|junior|jr\.?|lead|staff|principal|chief|head|vp|intern"
    r"|backend|frontend|fullstack|full-stack|full stack|software|platform"
    r"|infrastructure|devops|site reliability|sre|data|ml|ai)\b",
    re.IGNORECASE,
)


def clean_job_title(title: str) -> str:
    """Normalize a job title for dedup ('Senior Backend Engineer' ~ 'Software Engineer')."""
    s = _TITLE_QUALIFIER.sub("", (title or "").lower())
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


# ---------------------------------------------------------------------------
# Record-level normalization stage
# ---------------------------------------------------------------------------
def normalize_record(rec: Any) -> None:
    """Normalize a RawRecord's fields in place."""
    fields = rec.fields
    raw_shadow: dict[str, Any] = {}

    # Name -> Title Case
    if fields.get("full_name"):
        res = normalize_name(fields["full_name"])
        if res.ok:
            fields["full_name"] = res.value
            rec.methods["full_name"] = res.method
        else:
            raw_shadow["full_name"] = fields["full_name"]
            fields.pop("full_name", None)

    # Links -> Normalized URL
    for canon in ("links.linkedin", "links.github", "links.portfolio"):
        if fields.get(canon):
            res = normalize_url(fields[canon])
            if res.ok:
                fields[canon] = res.value
                rec.methods[canon] = res.method
            else:
                raw_shadow[canon] = fields[canon]
                fields.pop(canon, None)

    region_hint = _iso_region_hint(fields.get("location.country"))

    # Phones -> E.164
    if isinstance(fields.get("phones"), list):
        good, bad = [], []
        for p in fields["phones"]:
            res = normalize_phone(p, default_region=region_hint)
            (good if res.ok else bad).append(res.value if res.ok else p)
        if good:
            fields["phones"] = good
            rec.methods["phones"] = "normalized"
        else:
            fields.pop("phones", None)
        if bad:
            raw_shadow["phones"] = bad

    # Country -> ISO-3166 alpha-2
    if fields.get("location.country"):
        res = normalize_country(fields["location.country"])
        if res.ok:
            fields["location.country"] = res.value
            rec.methods["location.country"] = res.method
        else:
            raw_shadow["location.country"] = fields["location.country"]
            fields.pop("location.country", None)

    # Experience/education dates -> YYYY-MM
    for entry in fields.get("experience", []) or []:
        if isinstance(entry, dict):
            for key in ("start", "end"):
                if entry.get(key):
                    res = normalize_date(entry[key])
                    if res.ok:
                        entry[key] = res.value
    for entry in fields.get("education", []) or []:
        if not isinstance(entry, dict):
            continue

        end_year = entry.get("end_year")
        if not end_year:
            continue

        res = normalize_date(end_year)

        if not res.ok:
            continue

        if res.value == "present":
            entry["end_year"] = None
        else:
            entry["end_year"] = int(res.value.split("-")[0])

    # Skills -> [{name, method}]
    skills = fields.get("skills")
    if isinstance(skills, list) and skills and isinstance(skills[0], str):
        norm_skills = []
        seen = set()
        for raw_skill in skills:
            res = normalize_skill(raw_skill)
            if not res.ok or not res.value:
                continue
            key = res.value.lower()
            if key in seen:
                continue
            seen.add(key)
            norm_skills.append({"name": res.value, "method": res.method})
        if norm_skills:
            fields["skills"] = norm_skills
        else:
            fields.pop("skills", None)

    if raw_shadow:
        fields["_raw"] = {**fields.get("_raw", {}), **raw_shadow}


def _iso_region_hint(country_value: Any) -> str | None:
    if not country_value:
        return None
    res = normalize_country(country_value)
    return res.value if res.ok else None
