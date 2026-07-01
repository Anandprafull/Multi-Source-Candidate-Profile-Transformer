"""Resume extractor — PDF/DOCX -> raw text -> Gemini extraction.

Extracts text from files and prompts LLM to structure the content.
"""
from __future__ import annotations

import logging
import os
from typing import Any

from src import llm
from src.models import RawRecord
from src.extractors.common import parse_location_blob

logger = logging.getLogger("eightfold.extract.resume")


def extract_text(path: str) -> tuple[str, list[str]]:
    """Extract raw text from a PDF or DOCX. Returns (text, warnings)."""
    ext = os.path.splitext(path)[1].lower()
    warnings: list[str] = []
    try:
        if ext == ".pdf":
            return _pdf_text(path, warnings), warnings
        if ext in (".docx", ".doc"):
            return _docx_text(path, warnings), warnings
    except Exception as exc:
        warnings.append(f"text extraction failed: {type(exc).__name__}")
        logger.warning("Resume text extraction failed for %s: %s", path, exc)
        return "", warnings
    warnings.append(f"unsupported resume extension: {ext}")
    return "", warnings


def _pdf_text(path: str, warnings: list[str]) -> str:
    try:
        import pdfplumber
    except ImportError:
        warnings.append("pdfplumber not installed; cannot parse PDF resume")
        logger.warning("pdfplumber is missing, PDF extraction skipped for %s", path)
        return ""

    parts: list[str] = []
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages:
            txt = page.extract_text() or ""
            # Extract hyperlinks
            links = []
            try:
                for link in getattr(page, "hyperlinks", []):
                    uri = link.get("uri")
                    if uri and uri not in links:
                        links.append(uri)
            except Exception:
                pass
            if links:
                txt += "\n[Hyperlinks: " + ", ".join(links) + "]"
            if txt:
                parts.append(txt)
    return "\n".join(parts).strip()



def _docx_text(path: str, warnings: list[str]) -> str:
    try:
        import docx
    except ImportError:
        warnings.append("python-docx not installed; cannot parse DOCX resume")
        logger.warning("python-docx is missing, DOCX extraction skipped for %s", path)
        return ""

    document = docx.Document(path)
    parts = [p.text for p in document.paragraphs if p.text and p.text.strip()]
    for table in document.tables:
        for row in table.rows:
            cells = [c.text.strip() for c in row.cells if c.text and c.text.strip()]
            if cells:
                parts.append(" | ".join(cells))
    return "\n".join(parts).strip()


def extract(path: str, source_id: str | None = None) -> list[RawRecord]:
    source_id = source_id or os.path.basename(path)
    rec = RawRecord(source_type="resume", source_id=f"resume:{source_id}")

    text, warnings = extract_text(path)
    rec.warnings.extend(warnings)
    if not text:
        rec.warnings.append("no extractable text")
        logger.warning("Resume %s yielded no text", source_id)
        return []

    data, llm_warnings = llm.extract_from_text(text, kind="resume")
    rec.warnings.extend(llm_warnings)
    populate_from_llm(rec, data)

    return [rec] if rec.fields else []


def populate_from_llm(rec: RawRecord, data: dict[str, Any]) -> None:
    """Map the LLM's structured JSON output into RawRecord staging fields."""
    if not isinstance(data, dict):
        return
    m = "llm_extracted"

    if data.get("full_name"):
        rec.set("full_name", str(data["full_name"]).strip(), method=m)
    if data.get("headline"):
        rec.set("headline", str(data["headline"]).strip(), method=m)
    if data.get("emails"):
        rec.set("emails", _as_str_list(data["emails"]), method=m)
    if data.get("phones"):
        rec.set("phones", _as_str_list(data["phones"]), method=m)
    if data.get("skills"):
        rec.set("skills", _as_str_list(data["skills"]), method=m)
    if isinstance(data.get("years_experience"), (int, float)):
        rec.set("years_experience", data["years_experience"], method=m)

    loc = data.get("location")
    if isinstance(loc, dict):
        for canon, key in (("location.city", "city"),
                            ("location.region", "region"),
                            ("location.country", "country")):
            if loc.get(key):
                rec.set(canon, str(loc[key]).strip(), method=m)
    elif isinstance(loc, str) and loc.strip():
        for k, v in parse_location_blob(loc).items():
            rec.set(k, v, method=m)

    links = data.get("links")
    if isinstance(links, dict):
        for canon, key in (("links.linkedin", "linkedin"),
                           ("links.github", "github"),
                           ("links.portfolio", "portfolio")):
            if links.get(key):
                rec.set(canon, str(links[key]).strip(), method=m)

    exp = data.get("experience")
    if isinstance(exp, list):
        items = [_clean_exp(it) for it in exp if isinstance(it, dict)]
        items = [it for it in items if any(it.values())]
        if items:
            rec.set("experience", items, method=m)

    edu = data.get("education")
    if isinstance(edu, list):
        items = [_clean_edu(it) for it in edu if isinstance(it, dict)]
        items = [it for it in items if any(it.values())]
        if items:
            rec.set("education", items, method=m)

    if "experience" not in rec.fields and (data.get("current_company") or data.get("current_title")):
        rec.set("experience", [{
            "company": data.get("current_company"),
            "title": data.get("current_title"),
            "start": None, "end": "present", "summary": None,
        }], method=m)


def _as_str_list(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(v).strip() for v in value if str(v).strip()]
    if value:
        return [str(value).strip()]
    return []


def _clean_exp(it: dict) -> dict:
    return {
        "company": it.get("company"),
        "title": it.get("title") or it.get("role") or it.get("position"),
        "start": it.get("start") or it.get("start_date"),
        "end": it.get("end") or it.get("end_date"),
        "summary": it.get("summary") or it.get("description"),
    }


def _clean_edu(it: dict) -> dict:
    return {
        "institution": it.get("institution") or it.get("school") or it.get("university"),
        "degree": it.get("degree"),
        "field": it.get("field") or it.get("field_of_study") or it.get("major"),
        "end_year": it.get("end_year") or it.get("year") or it.get("graduation_year"),
    }
