"""Recruiter-notes extractor — .txt/.md -> Gemini extraction (lighter prompt).

Extracts candidate details from unstructured textual recruiter notes.
"""
from __future__ import annotations

import logging
import os

from src import llm
from src.models import RawRecord
from src.extractors.resume_extractor import populate_from_llm

logger = logging.getLogger("eightfold.extract.notes")


def extract(path: str, source_id: str | None = None) -> list[RawRecord]:
    source_id = source_id or os.path.basename(path)
    rec = RawRecord(source_type="notes", source_id=f"notes:{source_id}")

    try:
        with open(path, "r", encoding="utf-8-sig", errors="replace") as fh:
            text = fh.read().strip()
    except OSError as exc:
        logger.warning("Failed to read notes %s: %s", source_id, exc)
        return []

    if not text:
        rec.warnings.append("empty notes file")
        return []

    data, warnings = llm.extract_from_text(text, kind="recruiter notes")
    rec.warnings.extend(warnings)
    populate_from_llm(rec, data)

    return [rec] if rec.fields else []


def extract_from_text(text: str, source_id: str = "notes") -> list[RawRecord]:
    """Extract from an in-memory notes string (used by API for pasted notes)."""
    rec = RawRecord(source_type="notes", source_id=f"notes:{source_id}")
    if not text or not text.strip():
        return []
    data, warnings = llm.extract_from_text(text, kind="recruiter notes")
    rec.warnings.extend(warnings)
    populate_from_llm(rec, data)
    return [rec] if rec.fields else []
