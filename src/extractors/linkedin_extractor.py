"""LinkedIn extractor — parses a pasted/uploaded JSON export or runs URL resolution.

Supports:
  - JSON exports (standard LinkedIn schema or nubela/Apify structures).
  - ZIP exports containing CSVs (Profile.csv, Positions.csv, Education.csv, Email Addresses.csv, Skills.csv).
  - URL resolution via Proxycurl or Apify APIs.
"""
from __future__ import annotations

import json
import logging
import os
import zipfile
import io
import csv
from typing import Any

from src.field_mapper import map_headers
from src.models import RawRecord
from src.extractors.ats_json_extractor import _map_education_item, _map_experience_item, _pick
from src.extractors.common import apply_mapped_value, combine_name

logger = logging.getLogger("eightfold.extract.linkedin")


def extract_from_obj(data: Any, source_id: str = "linkedin") -> list[RawRecord]:
    """Build a RawRecord from an already-parsed LinkedIn JSON object."""
    if isinstance(data, list):
        data = data[0] if data else {}
    if not isinstance(data, dict):
        logger.warning("LinkedIn fixture %s not an object", source_id)
        return []

    rec = RawRecord(source_type="linkedin_export", source_id=source_id)

    # Pull structured experience/education lists out first.
    exp_src = (_first_list(data, "experiences", "experience", "positions", "position"))
    edu_src = (_first_list(data, "educations", "education", "schools"))

    scalars = {k: v for k, v in data.items() if not isinstance(v, (list, dict))}
    mappings = map_headers(list(scalars.keys()))
    name_parts: dict[str, str] = {}
    for key, value in scalars.items():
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

    # Nested location object?
    loc = data.get("location") if isinstance(data.get("location"), dict) else None
    if loc:
        for canon, src_keys in (
            ("location.city", ("city",)),
            ("location.region", ("region", "state")),
            ("location.country", ("country", "countryName", "country_code")),
        ):
            val = _pick(loc, *src_keys)
            if val:
                rec.set(canon, val, method="direct")

    if exp_src:
        exp = [_map_experience_item(it) for it in exp_src if isinstance(it, dict)]
        exp = [e for e in exp if any(e.values())]
        if exp:
            rec.set("experience", exp, method="direct")
    if edu_src:
        edu = [_map_education_item(it) for it in edu_src if isinstance(it, dict)]
        edu = [e for e in edu if any(e.values())]
        if edu:
            rec.set("education", edu, method="direct")

    skills_src = _first_list(data, "skills", "skill", "skillset")
    if skills_src:
        names = []
        for it in skills_src:
            if isinstance(it, str) and it.strip():
                names.append(it.strip())
            elif isinstance(it, dict):
                n = it.get("name") or it.get("skill") or it.get("title")
                if n:
                    names.append(str(n).strip())
        if names:
            rec.set("skills", names, method="direct")

    li_url = _pick(data, "profileurl", "profile_url", "publicprofileurl", "url", "vanityname")
    if li_url:
        if not str(li_url).startswith("http"):
            li_url = f"https://www.linkedin.com/in/{li_url}"
        rec.set("links.linkedin", li_url, method="direct")

    return [rec] if rec.fields else []


def extract_from_zip(path: str, source_id: str) -> list[RawRecord]:
    """In-memory extraction and parsing of LinkedIn export ZIP archive."""
    rec = RawRecord(source_type="linkedin_export", source_id=source_id)
    try:
        with zipfile.ZipFile(path, 'r') as zf:
            filenames = zf.namelist()
            file_map = {os.path.basename(f).lower(): f for f in filenames}

            # 1. Parse Profile.csv
            if "profile.csv" in file_map:
                try:
                    with zf.open(file_map["profile.csv"]) as f:
                        content = f.read().decode("utf-8-sig")
                        reader = csv.DictReader(io.StringIO(content))
                        for row in reader:
                            first_name = row.get("First Name")
                            last_name = row.get("Last Name")
                            if first_name or last_name:
                                rec.set("full_name", f"{first_name or ''} {last_name or ''}".strip(), method="direct")
                            if row.get("Headline"):
                                rec.set("headline", row.get("Headline"), method="direct")
                            if row.get("Summary"):
                                rec.set("headline_summary", row.get("Summary"), method="direct")
                            city = row.get("Address") or row.get("Geo Location")
                            if city:
                                rec.set("location.city_region_country", city, method="direct")
                except Exception as e:
                    logger.warning("Failed to parse Profile.csv inside ZIP: %s", e)

            # 2. Parse Positions.csv
            if "positions.csv" in file_map:
                try:
                    with zf.open(file_map["positions.csv"]) as f:
                        content = f.read().decode("utf-8-sig")
                        reader = csv.DictReader(io.StringIO(content))
                        experiences = []
                        for row in reader:
                            comp = row.get("Company Name")
                            title = row.get("Title")
                            if comp or title:
                                experiences.append({
                                    "company": comp,
                                    "title": title,
                                    "start": row.get("Started On"),
                                    "end": row.get("Finished On") or "present",
                                    "summary": row.get("Description")
                                })
                        if experiences:
                            rec.set("experience", experiences, method="direct")
                except Exception as e:
                    logger.warning("Failed to parse Positions.csv inside ZIP: %s", e)

            # 3. Parse Education.csv
            if "education.csv" in file_map:
                try:
                    with zf.open(file_map["education.csv"]) as f:
                        content = f.read().decode("utf-8-sig")
                        reader = csv.DictReader(io.StringIO(content))
                        educations = []
                        for row in reader:
                            school = row.get("School Name")
                            degree = row.get("Degree Name")
                            if school or degree:
                                educations.append({
                                    "institution": school,
                                    "degree": degree,
                                    "field": row.get("Notes"),
                                    "end_year": row.get("Finished On")
                                })
                        if educations:
                            rec.set("education", educations, method="direct")
                except Exception as e:
                    logger.warning("Failed to parse Education.csv inside ZIP: %s", e)

            # 4. Parse Email Addresses.csv
            if "email addresses.csv" in file_map:
                try:
                    with zf.open(file_map["email addresses.csv"]) as f:
                        content = f.read().decode("utf-8-sig")
                        reader = csv.DictReader(io.StringIO(content))
                        emails = []
                        for row in reader:
                            email = row.get("Email Address")
                            if email:
                                emails.append(email.strip())
                        if emails:
                            rec.set("emails", emails, method="direct")
                except Exception as e:
                    logger.warning("Failed to parse Email Addresses.csv inside ZIP: %s", e)

            # 5. Parse Skills.csv
            if "skills.csv" in file_map:
                try:
                    with zf.open(file_map["skills.csv"]) as f:
                        content = f.read().decode("utf-8-sig")
                        reader = csv.DictReader(io.StringIO(content))
                        skills = []
                        for row in reader:
                            s = row.get("Name")
                            if s:
                                skills.append(s.strip())
                        if skills:
                            rec.set("skills", skills, method="direct")
                except Exception as e:
                    logger.warning("Failed to parse Skills.csv inside ZIP: %s", e)
    except Exception as e:
        logger.warning("Failed to read ZIP file %s: %s", source_id, e)

    return [rec] if rec.fields else []


def extract(path: str, source_id: str | None = None) -> list[RawRecord]:
    source_id = source_id or os.path.basename(path)
    if path.lower().endswith(".zip"):
        return extract_from_zip(path, source_id)

    try:
        with open(path, "r", encoding="utf-8-sig") as fh:
            data = json.load(fh)
    except (OSError, json.JSONDecodeError, UnicodeDecodeError) as exc:
        logger.warning("Failed to read LinkedIn fixture %s: %s", source_id, exc)
        return []
    
    if _looks_like_harvestapi(data):
        data = _transform_harvestapi(data)

    return extract_from_obj(data, source_id=source_id)


def _first_list(data: dict, *keys) -> list | None:
    for k in keys:
        v = data.get(k)
        if isinstance(v, list) and v:
            return v
    return None


# ---------------------------------------------------------------------------
# Proxycurl & Apify scraper integration
# ---------------------------------------------------------------------------
_PROXYCURL_ENDPOINT = "https://nubela.co/proxycurl/api/v2/linkedin"


def _fmt_proxycurl_date(d) -> str | None:
    if not isinstance(d, dict) or not d.get("year"):
        return None
    year = int(d["year"])
    month = d.get("month")
    return f"{year:04d}-{int(month):02d}" if month else f"{year:04d}"


def _transform_proxycurl(data: dict, url: str) -> dict:
    experiences = []
    for it in data.get("experiences", []) or []:
        if not isinstance(it, dict):
            continue
        experiences.append({
            "company": it.get("company"),
            "title": it.get("title"),
            "start": _fmt_proxycurl_date(it.get("starts_at")),
            "end": _fmt_proxycurl_date(it.get("ends_at")) or "present",
            "summary": it.get("description"),
        })
    educations = []
    for it in data.get("education", []) or []:
        if not isinstance(it, dict):
            continue
        educations.append({
            "school": it.get("school"),
            "degree": it.get("degree_name"),
            "field": it.get("field_of_study"),
            "end_year": (it.get("ends_at") or {}).get("year"),
        })
    return {
        "full_name": data.get("full_name")
        or " ".join(p for p in (data.get("first_name"), data.get("last_name")) if p),
        "headline": data.get("headline") or data.get("occupation"),
        "location": {
            "city": data.get("city"),
            "region": data.get("state"),
            "country": data.get("country_full_name") or data.get("country"),
        },
        "experiences": experiences,
        "educations": educations,
        "skills": data.get("skills"),
        "profileUrl": url,
    }


def extract_from_url(url: str, source_id: str | None = None) -> list[RawRecord]:
    url = (url or "").strip()
    if not url:
        return []
    if "linkedin.com/" not in url:
        logger.warning("Ignoring non-linkedin.com URL: %s", url)
        return []

    if os.getenv("PROXYCURL_API_KEY"):
        return _resolve_via_proxycurl(url, source_id)
    if os.getenv("APIFY_TOKEN"):
        return _resolve_via_apify(url, source_id)

    logger.warning("LinkedIn URL given but no resolver configured (set PROXYCURL_API_KEY or APIFY_TOKEN)")
    return []


def _resolve_via_proxycurl(url: str, source_id: str | None) -> list[RawRecord]:
    import requests
    api_key = os.getenv("PROXYCURL_API_KEY")
    try:
        resp = requests.get(
            _PROXYCURL_ENDPOINT,
            params={"linkedin_profile_url": url, "skills": "include"},
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=30,
        )
    except requests.RequestException as exc:
        logger.warning("Proxycurl request failed: %s", exc)
        return []

    if resp.status_code != 200:
        logger.warning("Proxycurl returned HTTP %s for %s", resp.status_code, url)
        return []
    try:
        data = resp.json()
    except ValueError:
        logger.warning("Proxycurl returned invalid JSON")
        return []

    transformed = _transform_proxycurl(data, url)
    return extract_from_obj(transformed, source_id=source_id or "linkedin:proxycurl")


def _resolve_via_apify(url: str, source_id: str | None) -> list[RawRecord]:
    import requests
    token = os.getenv("APIFY_TOKEN")
    actor = os.getenv("APIFY_LINKEDIN_ACTOR")
    if not actor:
        logger.warning("APIFY_TOKEN set but APIFY_LINKEDIN_ACTOR is not")
        return []

    url_field = os.getenv("APIFY_URL_FIELD", "queries")
    payload = {url_field: [url] if url_field.endswith("s") else url}

    extra = os.getenv("APIFY_EXTRA_INPUT")
    if extra:
        try:
            parsed = json.loads(extra)
            if isinstance(parsed, dict):
                payload.update(parsed)
        except json.JSONDecodeError:
            pass

    endpoint = f"https://api.apify.com/v2/acts/{actor}/run-sync-get-dataset-items"
    try:
        resp = requests.post(endpoint, params={"token": token}, json=payload, timeout=120)
    except requests.RequestException as exc:
        logger.warning("Apify request failed: %s", exc)
        return []

    if resp.status_code not in (200, 201):
        return []
    try:
        items = resp.json()
    except ValueError:
        return []
    if not isinstance(items, list):
        items = [items] if isinstance(items, dict) else []

    errors = [
        str(it.get("error")) for it in items
        if isinstance(it, dict) and it.get("error")
        and not (it.get("linkedinUrl") or it.get("firstName"))
    ]
    if errors:
        logger.warning("Apify actor returned error: %s", errors[0])
        err_rec = RawRecord(source_type="linkedin_export", source_id="linkedin:apify")
        err_rec.warnings.append(f"Apify actor error: {errors[0]}")
        return [err_rec]

    records: list[RawRecord] = []
    for i, item in enumerate(items):
        if not isinstance(item, dict):
            continue
        sid = source_id or f"linkedin:apify#{i + 1}"
        try:
            obj = _transform_harvestapi(item) if _looks_like_harvestapi(item) else item
            records += extract_from_obj(obj, source_id=sid)
        except Exception as exc:
            logger.warning("Failed to map Apify item %s: %s", sid, exc)
    return records


def _looks_like_harvestapi(item: dict) -> bool:
    if not isinstance(item, dict):
        return False
    keys = set(item.keys())
    return "linkedinUrl" in keys and bool(keys & {"publicIdentifier", "currentPosition", "experience"})


_MONTH_NAMES = ["january", "february", "march", "april", "may", "june", "july",
                "august", "september", "october", "november", "december"]
_MONTHS: dict[str, int] = {}
for _i, _name in enumerate(_MONTH_NAMES, start=1):
    _MONTHS[_name] = _i
    _MONTHS[_name[:3]] = _i


def _month_num(month) -> int | None:
    if month is None:
        return None
    if isinstance(month, (int, float)):
        return int(month)
    s = str(month).strip().lower()
    if s.isdigit():
        n = int(s)
        return n if 1 <= n <= 12 else None
    return _MONTHS.get(s) or _MONTHS.get(s[:3])


def _hv_date(d) -> str | None:
    if not isinstance(d, dict):
        return None
    if d.get("year"):
        try:
            year = int(d["year"])
        except (ValueError, TypeError):
            return None
        month = _month_num(d.get("month"))
        return f"{year:04d}-{month:02d}" if month else f"{year:04d}"
    text = str(d.get("text") or "").strip().lower()
    if text in ("present", "current"):
        return "present"
    return None


def _hv_skills(item: dict) -> list[str]:
    names: list[str] = []
    for src in (item.get("skills"), item.get("topSkills")):
        for s in src or []:
            if isinstance(s, str) and s.strip():
                names.append(s.strip())
            elif isinstance(s, dict):
                n = s.get("name") or s.get("title") or s.get("skill")
                if n:
                    names.append(str(n).strip())
    seen, out = set(), []
    for n in names:
        if n.lower() not in seen:
            seen.add(n.lower())
            out.append(n)
    return out


def _transform_harvestapi(item: dict) -> dict:
    exp_src = item.get("experience") or item.get("currentPosition") or []
    experiences = []
    for it in exp_src:
        if not isinstance(it, dict):
            continue
        try:
            end = _hv_date(it.get("endDate"))
            experiences.append({
                "company": it.get("companyName") or it.get("company"),
                "title": it.get("position") or it.get("title"),
                "start": _hv_date(it.get("startDate")),
                "end": end or ("present" if it.get("endDate") else None),
                "summary": it.get("description"),
            })
        except Exception:
            continue

    educations = []
    for it in item.get("education") or []:
        if not isinstance(it, dict):
            continue
        try:
            end = _hv_date(it.get("endDate"))
            educations.append({
                "school": it.get("schoolName") or it.get("school"),
                "degree": it.get("degree"),
                "field": it.get("fieldOfStudy") or it.get("field"),
                "end_year": end.split("-")[0] if end else None,
            })
        except Exception:
            continue

    parsed = (item.get("location") or {}).get("parsed") or {}
    loc_top = item.get("location") or {}
    location = {
        "city": parsed.get("city"),
        "region": parsed.get("state"),
        "country": parsed.get("country") or parsed.get("countryFull") or loc_top.get("countryCode"),
    }

    websites = item.get("websites") or []
    portfolio = websites[0] if isinstance(websites, list) and websites else None

    return {
        "full_name": " ".join(p for p in (item.get("firstName"), item.get("lastName")) if p) or None,
        "headline": item.get("headline"),
        "emails": item.get("emails") or [],
        "location": location,
        "experiences": experiences,
        "educations": educations,
        "skills": _hv_skills(item),
        "portfolio": portfolio,
        "profileUrl": item.get("linkedinUrl"),
    }
