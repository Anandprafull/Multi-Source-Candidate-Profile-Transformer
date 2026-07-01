"""Local heuristics-based candidate information extraction fallback (NO LLM).

Provides offline extraction for resumes and recruiter notes when GEMINI_API_KEY
is not configured or when API calls fail.
"""
from __future__ import annotations

import logging
import os
import re
from typing import Any

logger = logging.getLogger("eightfold.heuristics")

# Common regex patterns
_EMAIL_RE = re.compile(r"[\w.+\-]+@[\w\-]+\.[\w.\-]+")
_PHONE_RE = re.compile(r"[\+]?[\d][\d\s\-\(\)\.]{7,15}")
_LINKEDIN_RE = re.compile(r"(?:https?://)?(?:www\.)?linkedin\.com/in/[\w\-]+/?", re.IGNORECASE)
_GITHUB_RE = re.compile(r"(?:https?://)?(?:www\.)?github\.com/[\w\-]+/?", re.IGNORECASE)
_URL_RE = re.compile(r"https?://[^\s,;\"'<>\)]+")

# Month mapping for date normalization
_MONTH_MAP = {
    "january": "01", "february": "02", "march": "03", "april": "04",
    "may": "05", "june": "06", "july": "07", "august": "08",
    "september": "09", "october": "10", "november": "11", "december": "12",
    "jan": "01", "feb": "02", "mar": "03", "apr": "04",
    "jun": "06", "jul": "07", "aug": "08", "sep": "09",
    "oct": "10", "nov": "11", "dec": "12",
}

# Resume specific patterns
_EXPERIENCE_HEADERS = re.compile(
    r"(?:work\s+)?experience|employment(?:\s+history)?|professional\s+experience|career\s+history|work\s+history",
    re.IGNORECASE,
)
_EDUCATION_HEADERS = re.compile(
    r"education(?:al)?(?:\s+background)?|academic|degrees?|qualifications?",
    re.IGNORECASE,
)
_SKILLS_HEADERS = re.compile(
    r"(?:technical\s+)?skills|technologies|tech(?:nical)?\s+stack|competenc(?:ies|y)|tools?\s+(?:&|and)\s+technologies|programming\s+languages|proficienc(?:ies|y)",
    re.IGNORECASE,
)

# Date range regex using pure ASCII escapes for en-dash (\u2013) and em-dash (\u2014)
_DATE_RANGE_RE = re.compile(
    r"("
    r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
    r"[\s,]*\d{4}"
    r"|"
    r"\d{4}"
    r"|"
    r"\d{1,2}/\d{4}"
    r")"
    r"\s*[-\u2013\u2014to]+\s*"
    r"("
    r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
    r"[\s,]*\d{4}"
    r"|"
    r"\d{4}"
    r"|"
    r"\d{1,2}/\d{4}"
    r"|"
    r"[Pp]resent|[Cc]urrent|[Nn]ow"
    r")",
    re.IGNORECASE,
)

# Notes specific patterns
_NAME_PATTERNS = [
    re.compile(r"(?:Candidate|Name|Applicant)\s*:\s*([^,\n;]+)", re.IGNORECASE),
    re.compile(r"(?:Spoke|Talked|Met|Chatted)\s+with\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)+)", re.IGNORECASE),
    re.compile(r"(?:Interviewed|Screening|Screen(?:ed)?)\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)+)", re.IGNORECASE),
    re.compile(r"(?:Resume|CV|Profile)\s+(?:of|for|from)\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)+)", re.IGNORECASE),
]

_COMPANY_PATTERNS = [
    re.compile(r"(?:works?|working)\s+at\s+(.+?)(?:\.|,|$)", re.IGNORECASE),
    re.compile(r"currently\s+at\s+(.+?)(?:\.|,|$)", re.IGNORECASE),
    re.compile(r"(?:employed\s+)?at\s+(.+?)\s+(?:as|since|for)\s+", re.IGNORECASE),
    re.compile(r"(?:currently|presently)\s+(?:with|employed\s+by)\s+(.+?)(?:\.|,|$)", re.IGNORECASE),
    re.compile(r"(?:from|left|leaving|joined)\s+(.+?)(?:\.|,|\s+(?:to|in|as|where))", re.IGNORECASE),
    re.compile(r"(?:He(?:'s)?|She(?:'s)?|They(?:'re)?)\s+(?:currently\s+)?at\s+(.+?)(?:\s+as\s+|\.|,|$)", re.IGNORECASE),
]

_SKILL_PATTERNS = [
    re.compile(r"(?:knows?|knowledge\s+of)\s+(.+?)(?:\.|$|;)", re.IGNORECASE),
    re.compile(r"(?:experienced?|expertise)\s+(?:in|with)\s+(.+?)(?:\.|$|;)", re.IGNORECASE),
    re.compile(r"(?:proficient|proficiency)\s+(?:in|with)\s+(.+?)(?:\.|$|;)", re.IGNORECASE),
    re.compile(r"(?:skilled?|skills?)\s+(?:in|with)\s+(.+?)(?:\.|$|;)", re.IGNORECASE),
    re.compile(r"(?:strong|solid|good)\s+(?:on|in|with)\s+(.+?)(?:\.|$|;)", re.IGNORECASE),
    re.compile(r"(?:strong|solid|good)\s+(.+?)\s+background", re.IGNORECASE),
    re.compile(r"(.+?)\s+(?:expertise|expert)", re.IGNORECASE),
    re.compile(r"(?:familiar(?:ity)?)\s+with\s+(.+?)(?:\.|$|;)", re.IGNORECASE),
    re.compile(r"(?:has\s+)?(?:experience|background)\s+(?:in|with)\s+(.+?)(?:\.|$|;)", re.IGNORECASE),
]

_YOE_PATTERNS = [
    re.compile(r"(\d+)\+?\s*years?\s+(?:of\s+)?experience", re.IGNORECASE),
    re.compile(r"about\s+(\d+)\s+years?\s+(?:of\s+)?experience", re.IGNORECASE),
    re.compile(r"(\d+)\+?\s*years?\s+(?:in\s+(?:the\s+)?)?(?:industry|field|tech)", re.IGNORECASE),
    re.compile(r"(\d+)\+?\s*(?:yrs?|years?)\s+exp", re.IGNORECASE),
    re.compile(r"experience:\s*(\d+)\+?\s*(?:yrs?|years?)", re.IGNORECASE),
]

_LOCATION_PATTERNS = [
    re.compile(r"(?:based|located|location)\s+(?:in|:)\s+(.+?)(?:\.|,\s*(?:has|with|and)|$)", re.IGNORECASE),
    re.compile(r"(?:lives?|living|resides?|residing)\s+(?:in|at)\s+(.+?)(?:\.|$)", re.IGNORECASE),
    re.compile(r"(?:from)\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)*(?:,\s*[A-Z]{2})?)", re.IGNORECASE),
]

_TITLE_PATTERNS = [
    re.compile(r"(?:Title|Role|Position)\s*:\s*(.+)", re.IGNORECASE),
    re.compile(
        r"(?:as\s+(?:a\s+)?|is\s+(?:a\s+)?)("
        r"(?:Senior|Junior|Lead|Staff|Principal|Chief|Head|VP|Director|Manager|Sr\.?|Jr\.?)\s+.*?"
        r"(?:Engineer|Developer|Manager|Designer|Analyst|Consultant|Architect|Administrator|Coordinator|Specialist|Officer|Director)"
        r")",
        re.IGNORECASE,
    ),
]


def _extract_emails(text: str) -> list[str]:
    matches = _EMAIL_RE.findall(text)
    seen = set()
    result = []
    for email in matches:
        email = email.rstrip(".")
        lower = email.lower()
        if lower not in seen:
            seen.add(lower)
            result.append(email)
    return result


def _extract_phones(text: str) -> list[str]:
    matches = _PHONE_RE.findall(text)
    result = []
    seen = set()
    for phone in matches:
        cleaned = phone.strip()
        # Avoid matching YYYY-MM-DD/YYYY/MM/DD dates as phone numbers
        if re.match(r"^\d{4}[-/]\d{2}[-/]\d{2}$", cleaned) or re.match(r"^\d{2}[-/]\d{2}[-/]\d{4}$", cleaned):
            continue
        digits = re.sub(r"\D", "", cleaned)
        if len(digits) < 7 or len(digits) > 15:
            continue
        if digits not in seen:
            seen.add(digits)
            result.append(cleaned)
    return result


def _extract_links(text: str) -> dict[str, Any]:
    linkedin = ""
    github = ""
    portfolio = ""

    li_matches = _LINKEDIN_RE.findall(text)
    if li_matches:
        linkedin = li_matches[0].strip()

    gh_matches = _GITHUB_RE.findall(text)
    if gh_matches:
        github = gh_matches[0].strip()

    all_urls = _URL_RE.findall(text)
    for url in all_urls:
        url_clean = url.rstrip(".,;:)")
        lower = url_clean.lower()
        if "linkedin.com" in lower or "github.com" in lower:
            continue
        if not portfolio:
            portfolio = url_clean
            break

    return {"linkedin": linkedin or None, "github": github or None, "portfolio": portfolio or None}


def _normalise_date(raw: str) -> str:
    cleaned = raw.strip()
    if not cleaned:
        return ""
    if cleaned.lower() in ("present", "current", "now"):
        return "present"
    if re.match(r"^\d{4}-\d{2}$", cleaned):
        return cleaned
    match = re.match(r"^(\d{1,2})/(\d{4})$", cleaned)
    if match:
        month = match.group(1).zfill(2)
        year = match.group(2)
        return f"{year}-{month}"
    match = re.match(r"^([A-Za-z]+)[\s,]*(\d{4})$", cleaned)
    if match:
        month_str = match.group(1).lower()
        year = match.group(2)
        month_num = _MONTH_MAP.get(month_str)
        if month_num:
            return f"{year}-{month_num}"
        return year
    if re.match(r"^\d{4}$", cleaned):
        return cleaned
    return cleaned


def _extract_location(text: str) -> dict[str, str] | None:
    patterns = [
        re.compile(r"\b([A-Z][a-z]+(?:\s[A-Z][a-z]+)*),\s*([A-Z]{2})\b"),
        re.compile(r"\b([A-Z][a-z]+(?:\s[A-Z][a-z]+)*),\s*([A-Z][a-z]+(?:\s[A-Z][a-z]+)*),\s*(\w+)\b"),
    ]
    header_text = "\n".join(text.split("\n")[:10])
    for pattern in patterns:
        match = pattern.search(header_text)
        if match:
            groups = match.groups()
            city = groups[0] if len(groups) >= 1 else ""
            region = groups[1] if len(groups) >= 2 else ""
            country = groups[2] if len(groups) >= 3 else ""
            return {"city": city, "region": region, "country": country}
    return None


def _find_sections(text: str) -> dict[str, str]:
    lines = text.split("\n")
    sections = {}
    current_section = "_header"
    current_lines = []

    header_pattern = re.compile(
        r"^(?:#{1,3}\s+)?"
        r"("
        r"(?:work\s+)?experience|employment(?:\s+history)?|"
        r"professional\s+experience|career\s+history|work\s+history|"
        r"education(?:al)?(?:\s+background)?|academic|"
        r"(?:technical\s+)?skills|technologies|tech(?:nical)?\s+stack|"
        r"competenc(?:ies|y)|tools?\s+(?:&|and)\s+technologies|"
        r"programming\s+languages|proficienc(?:ies|y)|"
        r"summary|objective|profile|about(?:\s+me)?|"
        r"certifications?|awards?|projects?|publications?|"
        r"languages?|interests?|references?|"
        r"volunteer(?:ing)?|activities"
        r")"
        r"(?:\s*:\s*(.*)|\s*)$",
        re.IGNORECASE,
    )

    for line in lines:
        stripped = line.strip()
        match = header_pattern.match(stripped)
        is_all_caps_header = False
        if not match:
            is_all_caps_header = (
                len(stripped) >= 3
                and stripped.isupper()
                and stripped.replace(" ", "").isalpha()
            )

        if match or is_all_caps_header:
            if current_lines:
                sections[current_section.lower()] = "\n".join(current_lines)
            
            if match:
                current_section = match.group(1).rstrip(":").strip()
                remainder = match.group(2)
                current_lines = [remainder] if remainder and remainder.strip() else []
            else:
                current_section = stripped.rstrip(":").strip()
                current_lines = []
        else:
            current_lines.append(line)

    if current_lines:
        sections[current_section.lower()] = "\n".join(current_lines)
    return sections


def _extract_skills_from_section(section_text: str) -> list[str]:
    skills = []
    for line in section_text.split("\n"):
        stripped = line.strip()
        if not stripped:
            continue
        # Strip bullets safely using unicode escapes
        stripped = re.sub(r"^[\-\u2022\u25cf\u25cb\u25aa\u25b8\u25ba\u25e6*]\s*", "", stripped).strip()
        if not stripped:
            continue
        # Split on commas, semicolons, pipes, and "and"
        parts = [p.strip() for p in re.split(r",|;|\||\band\b", stripped, flags=re.IGNORECASE) if p.strip()]
        if parts:
            skills.extend(parts)
        else:
            if len(stripped) < 50:
                skills.append(stripped)

    seen = set()
    unique = []
    for skill in skills:
        lower = skill.lower()
        if lower not in seen and len(skill) < 100:
            seen.add(lower)
            unique.append(skill)
    return unique


def _extract_experience_from_section(section_text: str) -> list[dict[str, Any]]:
    experiences = []
    lines = section_text.split("\n")

    current_company = ""
    current_title = ""
    current_start = ""
    current_end = ""
    current_desc_lines = []

    def _flush():
        nonlocal current_company, current_title, current_start, current_end, current_desc_lines
        if current_company or current_title:
            experiences.append({
                "company": current_company or None,
                "title": current_title or None,
                "start": _normalise_date(current_start) or None,
                "end": _normalise_date(current_end) or None,
                "summary": " ".join(current_desc_lines).strip() or None,
            })
        current_company = ""
        current_title = ""
        current_start = ""
        current_end = ""
        current_desc_lines = []

    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue
        cleaned = re.sub(r"^[\-\u2022\u25cf\u25cb\u25aa\u25b8\u25ba\u25e6*]\s*", "", stripped).strip()

        date_match = _DATE_RANGE_RE.search(cleaned)
        if date_match:
            if current_company or current_title:
                _flush()
            current_start = date_match.group(1)
            current_end = date_match.group(2)
            before_date = cleaned[:date_match.start()].strip()
            after_date = cleaned[date_match.end():].strip()
            
            # Clean parentheses
            before_date = before_date.strip("()[]{}").strip().rstrip("\u2013\u2014-,")
            after_date = after_date.strip("()[]{}").strip().lstrip("\u2013\u2014-,").strip()
            
            if before_date:
                # Split by common company/title separators: at, @, |, -, –, —
                parts = [p.strip() for p in re.split(r"\s+at\s+|\s*[@|\-\u2013\u2014]\s*", before_date, flags=re.IGNORECASE) if p.strip()]
                if len(parts) >= 2:
                    current_company = parts[0]
                    current_title = parts[1]
                elif len(parts) == 1:
                    current_title = parts[0]
                    
            if after_date:
                if not current_company:
                    current_company = after_date
                elif not current_title:
                    current_title = after_date
            continue

        if not current_company and not current_title:
            at_match = re.match(r"^(.+?)(?:\s+at\s+|\s*[|@]\s*)(.+)$", cleaned, re.IGNORECASE)
            if at_match:
                current_title = at_match.group(1).strip()
                current_company = at_match.group(2).strip()
                continue
            if current_start or current_end:
                current_company = cleaned
            else:
                current_title = cleaned
            continue

        if current_title and not current_company:
            current_company = cleaned
            continue
        if current_company and not current_title:
            current_title = cleaned
            continue

        current_desc_lines.append(cleaned)

    _flush()
    return experiences


def _extract_education_from_section(section_text: str) -> list[dict[str, Any]]:
    educations = []
    lines = section_text.split("\n")

    current_institution = ""
    current_degree = ""
    current_field = ""
    current_year = ""

    def _flush():
        nonlocal current_institution, current_degree, current_field, current_year
        if current_institution or current_degree:
            year_val = None
            if current_year:
                try:
                    year_val = int(current_year)
                except ValueError:
                    year_val = current_year
            educations.append({
                "institution": current_institution or None,
                "degree": current_degree or None,
                "field": current_field or None,
                "end_year": year_val,
            })
        current_institution = ""
        current_degree = ""
        current_field = ""
        current_year = ""

    degree_pattern = re.compile(
        r"\b(?:B\.?S\.?|B\.?A\.?|M\.?S\.?|M\.?A\.?|M\.?B\.?A\.?|Ph\.?D\.?|M\.?Sc\.?|B\.?Sc\.?|MSc|BSc|Bachelor|Master|Doctor|Associate|Diploma|Certificate)\b",
        re.IGNORECASE,
    )

    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue
        cleaned = re.sub(r"^[\-\u2022\u25cf\u25cb\u25aa\u25b8\u25ba\u25e6*]\s*", "", stripped).strip()
        if not cleaned:
            continue

        year_match = re.search(r"\b((?:19|20)\d{2})\b", cleaned)
        has_degree = bool(degree_pattern.search(cleaned))

        if has_degree:
            if current_institution or current_degree:
                _flush()
            degree_match = degree_pattern.search(cleaned)
            if degree_match:
                current_degree = degree_match.group(0)
                remainder = cleaned[degree_match.end():].strip()
                remainder = re.sub(r"^(?:in|of|,)\s+", "", remainder, flags=re.IGNORECASE)
                if remainder:
                    # Strip year from remainder if present
                    rem_clean = re.sub(r"\b((?:19|20)\d{2})\b", "", remainder).strip()
                    rem_clean = rem_clean.strip("()[]{}").strip().rstrip(",- ")
                    current_field = rem_clean
                prefix = cleaned[:degree_match.start()].strip().rstrip(",- ")
                if prefix:
                    current_institution = prefix
            if year_match:
                current_year = year_match.group(1)
            continue

        if year_match and not current_year:
            current_year = year_match.group(1)

        if not current_institution:
            current_institution = cleaned
            continue

        if not current_degree:
            if degree_pattern.search(cleaned):
                current_degree = cleaned
            elif not current_field:
                current_field = cleaned
            continue

    _flush()
    return educations


def _extract_name_heuristics(text: str, emails: list[str]) -> str:
    lines = text.split("\n")
    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue
        if any(e.lower() in stripped.lower() for e in emails):
            continue
        if _PHONE_RE.search(stripped) or _URL_RE.search(stripped):
            continue
        if _EXPERIENCE_HEADERS.search(stripped) or _EDUCATION_HEADERS.search(stripped) or _SKILLS_HEADERS.search(stripped):
            continue
        if len(stripped) > 60:
            continue
        alpha_ratio = sum(1 for c in stripped if c.isalpha()) / max(len(stripped), 1)
        if alpha_ratio < 0.6:
            continue
        return stripped
    return ""


# ---------------------------------------------------------------------------
# Public heuristic entrypoints
# ---------------------------------------------------------------------------

def parse_resume_heuristically(text: str) -> dict[str, Any]:
    """Parse resume text heuristically without LLM."""
    cleaned_lines = []
    for line in (text or "").split("\n"):
        cleaned_lines.append(" ".join(line.split()))
    text = "\n".join(cleaned_lines)

    emails = _extract_emails(text)
    phones = _extract_phones(text)
    links = _extract_links(text)
    full_name = _extract_name_heuristics(text, emails)
    location = _extract_location(text)

    sections = _find_sections(text)

    skills = []
    for section_name, section_text in sections.items():
        if _SKILLS_HEADERS.search(section_name):
            skills = _extract_skills_from_section(section_text)
            break

    experience = []
    for section_name, section_text in sections.items():
        if _EXPERIENCE_HEADERS.search(section_name):
            experience = _extract_experience_from_section(section_text)
            break

    education = []
    for section_name, section_text in sections.items():
        if _EDUCATION_HEADERS.search(section_name):
            education = _extract_education_from_section(section_text)
            break

    headline = ""
    for section_name, section_text in sections.items():
        if re.search(r"summary|objective|profile|about", section_name, re.IGNORECASE):
            headline = " ".join(section_text.split()).strip()
            if len(headline) > 200:
                headline = headline[:200].rstrip() + "..."
            break

    current_company = ""
    if experience:
        latest = experience[0]
        if latest.get("end") and latest["end"].lower() in ("present", "current", "now", ""):
            current_company = latest["company"]

    return {
        "full_name": full_name or None,
        "headline": headline or None,
        "emails": emails,
        "phones": phones,
        "skills": skills,
        "location": location,
        "links": links,
        "experience": experience,
        "education": education,
        "current_company": current_company or None,
    }


def parse_notes_heuristically(text: str) -> dict[str, Any]:
    """Parse recruiter notes text block heuristically without LLM."""
    # Collapse whitespaces and newlines
    text = " ".join((text or "").split())

    full_name = ""
    for pattern in _NAME_PATTERNS:
        match = pattern.search(text)
        if match:
            name = match.group(1).strip().rstrip(".,;:")
            words = name.split()
            if 1 <= len(words) <= 5:
                alpha_ratio = sum(1 for c in name if c.isalpha() or c.isspace()) / max(len(name), 1)
                if alpha_ratio > 0.8:
                    full_name = name
                    break

    emails = _extract_emails(text)
    phones = _extract_phones(text)

    companies = []
    comp_pat = re.compile(r'\b(?:at|with|for)\s+([A-Z][a-zA-Z0-9\s\.\,\&]+?)(?:\s+(?:in|on|at|as|since|during)\s+|\.|\,|$)', re.IGNORECASE)
    for match in comp_pat.finditer(text):
        comp = match.group(1).strip().rstrip(".,;:")
        if comp and len(comp) < 80:
            companies.append(comp)

    for pattern in _COMPANY_PATTERNS:
        for match in pattern.finditer(text):
            comp = match.group(1).strip().rstrip(".,;:")
            if comp and len(comp) < 80:
                companies.append(comp)

    skills = []
    for pattern in _SKILL_PATTERNS:
        for match in pattern.finditer(text):
            raw = match.group(1).strip().rstrip(".,;:")
            parts = [p.strip() for p in re.split(r",|;|\||\band\b", raw, flags=re.IGNORECASE) if p.strip()]
            for s in parts:
                s_clean = s.strip().rstrip(".,;:")
                if s_clean and len(s_clean) < 60:
                    skills.append(s_clean)

    yoe = None
    for pattern in _YOE_PATTERNS:
        match = pattern.search(text)
        if match:
            try:
                yoe = float(match.group(1))
                break
            except ValueError:
                pass

    location = None
    for pattern in _LOCATION_PATTERNS:
        match = pattern.search(text)
        if match:
            loc_str = match.group(1).strip().rstrip(".,;:")
            if loc_str:
                parts = [p.strip() for p in loc_str.split(",")]
                city = parts[0] if len(parts) >= 1 else ""
                region = parts[1] if len(parts) >= 2 else ""
                country = parts[2] if len(parts) >= 3 else ""
                location = {"city": city, "region": region, "country": country}
                break

    links = _extract_links(text)

    title = ""
    title_pat = re.compile(r'\b(?:as\s+(?:a\s+)?|is\s+(?:a\s+)?|currently\s+)(Senior|Junior|Lead|Staff|Principal|Chief|Head|VP|Director|Manager|Sr\.?|Jr\.?)\s+([A-Z][a-zA-Z\s]+?)(?:\s+(?:at|with|in|for)\s+|\.|\,|$)', re.IGNORECASE)
    match = title_pat.search(text)
    if match:
        title = match.group(1) + " " + match.group(2)
        title = title.strip().rstrip(".,;:")

    if not title:
        for pattern in _TITLE_PATTERNS:
            match = pattern.search(text)
            if match:
                t = match.group(1).strip().rstrip(".,;:")
                if t and len(t) < 80:
                    title = t
                    break

    current_company = companies[0] if companies else None

    # Synthesize experience
    experience = []
    if current_company or title:
        experience.append({
            "company": current_company,
            "title": title or None,
            "start": None,
            "end": "present",
            "summary": None,
        })

    return {
        "full_name": full_name or None,
        "headline": title or None,
        "emails": emails,
        "phones": phones,
        "skills": skills,
        "years_experience": yoe,
        "location": location,
        "links": links,
        "experience": experience,
        "education": [],
    }
