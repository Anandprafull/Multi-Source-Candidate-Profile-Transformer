"""Pipeline orchestration: detect -> extract -> normalize -> resolve -> merge -> project -> validate.

run_pipeline is the single entry point.
"""
from __future__ import annotations

import json
import logging
import os
from typing import Any

from src import llm, normalize
from src.detect import detect_source_type
from src.resolve import resolve_entities
from src.identity import build_candidate_id
from src.identity_check import check_plausibility
from src.merge import merge_records
from src.project import project_all
from src.validate import validate_output
from src.models import RawRecord, CanonicalProfile
from src.extractors import (
    extract_csv,
    extract_ats,
    extract_github,
    extract_linkedin,
    extract_resume,
    extract_notes,
    extract_notes_from_text,
)
from src.extractors.linkedin_extractor import extract_from_url


logger = logging.getLogger("eightfold.pipeline")

_DEFAULT_CONFIG_PATH = os.path.join(
    os.path.dirname(os.path.dirname(__file__)), "configs", "default.json")

_EXTRACTOR_DISPATCH = {
    "csv": extract_csv,
    "ats_json": extract_ats,
    "linkedin": extract_linkedin,
    "resume": extract_resume,
    "notes": extract_notes,
}


def load_default_config() -> dict:
    if os.path.exists(_DEFAULT_CONFIG_PATH):
        with open(_DEFAULT_CONFIG_PATH, "r", encoding="utf-8") as fh:
            return json.load(fh)
    return {
        "include_confidence": True,
        "on_missing": "null",
        "fields": []
    }


def run_pipeline(
    files: list[str] | None = None,
    config: dict | None = None,
    github_username: str | None = None,
    linkedin_json_text: str | None = None,
    linkedin_url: str | None = None,
    notes_text: str | None = None,
    access_level: str = "recruiter",
) -> dict[str, Any]:
    """Run the full pipeline. Returns a JSON-serializable result dict."""
    files = files or []
    if config is None:
        config = load_default_config()

    raw_records: list[RawRecord] = []
    sources: list[dict[str, Any]] = []
    global_warnings: list[str] = []

    # 1. Process files
    for path in files:
        sources.append(_process_file(path, raw_records))

    # 2. Process secondary input channels
    if github_username and github_username.strip():
        sources.append(_process_github(github_username.strip(), raw_records))

    if linkedin_json_text and linkedin_json_text.strip():
        sources.append(_process_linkedin_text(linkedin_json_text, raw_records))

    if linkedin_url and linkedin_url.strip():
        sources.append(_process_linkedin_url(linkedin_url.strip(), raw_records))

    if notes_text and notes_text.strip():
        sources.append(_process_notes_text(notes_text, raw_records))

    if not llm.is_configured():
        global_warnings.append(
            "GEMINI_API_KEY not set — falling back to local offline heuristics for resume/notes free-text extraction.")


    # 3. Normalize records
    for rec in raw_records:
        try:
            normalize.normalize_record(rec)
        except Exception as exc:
            logger.warning("Normalization failed for %s: %s", rec.source_id, exc)
            rec.warnings.append(f"normalization error: {type(exc).__name__}")

    # 4. Resolve Entities (DSU Clustering)
    clusters = resolve_entities(raw_records)

    # 5. Merge each cluster into a CanonicalProfile
    canonical_profiles: list[CanonicalProfile] = []
    for cluster_id, cluster_recs in clusters.items():
        raw_fields_list = [r.fields for r in cluster_recs]
        id_res = build_candidate_id(raw_fields_list)
        plausibility_info = check_plausibility(raw_fields_list)

        candidate_id = id_res.candidate_id or f"cand_{cluster_id}"
        merged = merge_records(
            records=cluster_recs,
            candidate_id=candidate_id,
            identity_method=id_res.method,
            plausibility_info=plausibility_info
        )
        canonical_profiles.append(merged)

    # Convert CanonicalProfile list to dict representation
    canonicals_dict = [p.model_dump() for p in canonical_profiles]

    # 6. Project
    profiles = project_all(canonicals_dict, config, access_level=access_level)

    # 7. Validate
    validations = []
    for canonical, profile in zip(canonicals_dict, profiles):
        ok, errors = validate_output(profile, config)
        validations.append({
            "candidate_id": canonical.get("candidate_id"),
            "ok": ok,
            "errors": errors,
        })

    return {
        "profiles": profiles,
        "canonical": canonicals_dict,
        "sources": sources,
        "validations": validations,
        "warnings": global_warnings,
        "config": config,
        "llm_enabled": llm.is_configured(),
        "candidate_count": len(canonical_profiles),
    }


def _process_file(path: str, raw_records: list[RawRecord]) -> dict[str, Any]:
    name = os.path.basename(path)
    src_type, note = detect_source_type(path)
    status: dict[str, Any] = {"source": name, "type": src_type,
                              "status": "ok", "warnings": [], "records": 0}

    if src_type == "unknown":
        status["status"] = "skipped"
        status["warnings"].append(note)
        logger.warning("Skipping %s: %s", name, note)
        return status

    extractor = _EXTRACTOR_DISPATCH.get(src_type)
    if extractor is None:
        status["status"] = "skipped"
        status["warnings"].append(f"no extractor for {src_type}")
        return status

    try:
        records = extractor(path)
    except Exception as exc:
        status["status"] = "failed"
        status["warnings"].append(f"extractor error: {type(exc).__name__}: {exc}")
        logger.warning("Extractor failed for %s: %s", name, exc)
        return status

    for rec in records:
        raw_records.append(rec)
        status["warnings"].extend(rec.warnings)
    status["records"] = len(records)
    if not records:
        status["status"] = "empty"
        status["warnings"].append("no usable records extracted")
    return status


def _process_github(username: str, raw_records: list[RawRecord]) -> dict[str, Any]:
    status: dict[str, Any] = {"source": f"github:{username}", "type": "github",
                              "status": "ok", "warnings": [], "records": 0}
    try:
        records = extract_github(username)
    except Exception as exc:
        status["status"] = "failed"
        status["warnings"].append(f"github error: {type(exc).__name__}")
        return status
    for rec in records:
        raw_records.append(rec)
        status["warnings"].extend(rec.warnings)
    status["records"] = len(records)
    if not records:
        status["status"] = "empty"
        status["warnings"].append(f"no GitHub data for '{username}'")
    return status


def _process_linkedin_text(text: str, raw_records: list[RawRecord]) -> dict[str, Any]:
    status: dict[str, Any] = {"source": "linkedin (pasted)", "type": "linkedin",
                              "status": "ok", "warnings": [], "records": 0}
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        status["status"] = "failed"
        status["warnings"].append(f"invalid LinkedIn JSON: {exc}")
        return status
    from src.extractors.linkedin_extractor import extract_from_obj
    records = extract_from_obj(data, source_id="linkedin-pasted")
    for rec in records:
        raw_records.append(rec)
        status["warnings"].extend(rec.warnings)
    status["records"] = len(records)
    if not records:
        status["status"] = "empty"
    return status


def _process_linkedin_url(url: str, raw_records: list[RawRecord]) -> dict[str, Any]:
    status: dict[str, Any] = {"source": f"linkedin:{url}", "type": "linkedin",
                              "status": "ok", "warnings": [], "records": 0}
    try:
        records = extract_from_url(url)
    except Exception as exc:
        status["status"] = "failed"
        status["warnings"].append(f"linkedin url error: {type(exc).__name__}")
        return status
    for rec in records:
        raw_records.append(rec)
        status["warnings"].extend(rec.warnings)
    status["records"] = len(records)
    if not records:
        status["status"] = "empty"
        status["warnings"].append("no LinkedIn data returned from URL resolver")
    return status


def _process_notes_text(text: str, raw_records: list[RawRecord]) -> dict[str, Any]:

    status: dict[str, Any] = {"source": "notes (pasted)", "type": "notes",
                              "status": "ok", "warnings": [], "records": 0}
    records = extract_notes_from_text(text, source_id="pasted")
    for rec in records:
        raw_records.append(rec)
        status["warnings"].extend(rec.warnings)
    status["records"] = len(records)
    if not records:
        status["status"] = "empty"
        status["warnings"].append("no fields extracted from notes (LLM disabled or no content)")
    return status


def run_pipeline_on_dir(
    input_dir: str,
    config: dict | None = None,
    github_username: str | None = None,
    access_level: str = "recruiter",
) -> dict[str, Any]:
    """Convenience: run over every file in a directory."""
    files = []
    if os.path.isdir(input_dir):
        for entry in sorted(os.listdir(input_dir)):
            full = os.path.join(input_dir, entry)
            if os.path.isfile(full):
                files.append(full)
    return run_pipeline(files, config=config, github_username=github_username,
                        access_level=access_level)
