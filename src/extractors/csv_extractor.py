"""CSV extractor — fuzzy header mapping, NOT fixed column names.

Reads any recruiter-style CSV/TSV, maps its arbitrary headers to canonical
staging fields via field_mapper, and emits one RawRecord per data row.
"""
from __future__ import annotations

import csv
import logging
import os
from typing import Any

from src.field_mapper import map_headers
from src.models import RawRecord
from src.extractors.common import apply_mapped_value, combine_name

logger = logging.getLogger("eightfold.extract.csv")


def _sniff_dialect(sample: str, ext: str) -> csv.Dialect | type[csv.Dialect]:
    if ext == ".tsv":
        return csv.excel_tab
    try:
        return csv.Sniffer().sniff(sample, delimiters=",;\t|")
    except csv.Error:
        return csv.excel


def extract(path: str, source_id: str | None = None) -> list[RawRecord]:
    source_id = source_id or os.path.basename(path)
    records: list[RawRecord] = []

    try:
        with open(path, "r", encoding="utf-8-sig", newline="") as fh:
            sample = fh.read(4096)
            fh.seek(0)
            if not sample.strip():
                logger.warning("CSV %s is empty", source_id)
                return []
            ext = os.path.splitext(path)[1].lower()
            dialect = _sniff_dialect(sample, ext)
            reader = csv.DictReader(fh, dialect=dialect)
            headers = reader.fieldnames or []
            if not headers:
                logger.warning("CSV %s has no header row", source_id)
                return []

            mappings = map_headers([h for h in headers if h is not None])

            for i, row in enumerate(reader):
                rec = _row_to_record(row, mappings, f"{source_id}:row{i + 1}")
                if rec.fields:
                    records.append(rec)
    except (OSError, UnicodeDecodeError, csv.Error) as exc:
        logger.warning("Failed to read CSV %s: %s", source_id, exc)
        return records

    return records


def _row_to_record(row: dict[str, Any], mappings, rec_source_id: str) -> RawRecord:
    rec = RawRecord(source_type="csv", source_id=rec_source_id)
    name_parts: dict[str, str] = {}

    for col, value in row.items():
        if col is None:
            continue
        mapping = mappings.get(col)
        if mapping is None:
            rec.unmapped[col] = value
            continue
        method = "fuzzy_matched" if mapping.method == "fuzzy" else "direct"
        apply_mapped_value(rec, mapping, value, method=method, name_parts=name_parts)

    if "full_name" not in rec.fields and name_parts:
        full = combine_name(name_parts.get("first_name"), name_parts.get("last_name"))
        if full:
            rec.set("full_name", full, method="direct")

    _synthesize_experience(rec)
    return rec


def _synthesize_experience(rec: RawRecord) -> None:
    company = rec.fields.pop("current_company", None)
    title = rec.fields.pop("current_title", None)
    if company or title:
        entry = {"company": company, "title": title,
                 "start": None, "end": "present", "summary": None}
        rec.fields.setdefault("experience", [])
        rec.fields["experience"].insert(0, entry)
        rec.methods["experience"] = rec.methods.get("experience", "direct")
        if title and "headline" not in rec.fields:
            rec.set("headline", title, method="direct")
