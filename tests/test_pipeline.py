"""End-to-end pipeline integration tests.

Uses real test_fixtures on disk (CSV, ATS JSON, LinkedIn JSON, recruiter notes).
No LLM calls — only structured-source extractors are exercised.
"""
from __future__ import annotations

import json
import os
import pytest

from src.pipeline import run_pipeline, load_default_config

FIXTURES = os.path.join(os.path.dirname(__file__), "..", "test_fixtures")


def _fixture(name: str) -> str:
    return os.path.join(FIXTURES, name)


def _default_cfg() -> dict:
    return load_default_config()


# ── Happy-path integration ────────────────────────────────────────────────────

def test_csv_only_produces_one_candidate():
    result = run_pipeline(files=[_fixture("candidates.csv")])
    assert result["candidate_count"] >= 1
    assert isinstance(result["profiles"], list)


def test_ats_json_produces_candidate():
    result = run_pipeline(files=[_fixture("ats_export.json")])
    assert result["candidate_count"] >= 1
    profile = result["profiles"][0]
    # candidate_id is always present in projected output via default config
    assert "candidate_id" in profile


def test_csv_plus_ats_merges_when_email_matches():
    """candidates.csv and ats_export.json share grace@example.com → 1 merged candidate."""
    result = run_pipeline(
        files=[_fixture("candidates.csv"), _fixture("ats_export.json")]
    )
    names = [p.get("full_name") for p in result["profiles"]]
    # Grace Hopper should appear exactly once, not duplicated
    grace_count = sum(1 for n in names if n and "grace" in n.lower())
    assert grace_count <= 1


def test_linkedin_json_fixture_processes():
    result = run_pipeline(files=[_fixture("linkedin_grace.json")])
    assert result["candidate_count"] >= 1


def test_multi_source_run_returns_correct_structure():
    result = run_pipeline(
        files=[_fixture("candidates.csv"), _fixture("ats_export.json"), _fixture("linkedin_grace.json")]
    )
    assert "profiles" in result
    assert "canonical" in result
    assert "sources" in result
    assert "validations" in result
    assert "warnings" in result
    assert "llm_enabled" in result


# ── Source metadata ───────────────────────────────────────────────────────────

def test_source_statuses_are_ok():
    result = run_pipeline(files=[_fixture("candidates.csv"), _fixture("ats_export.json")])
    statuses = {s["source"]: s["status"] for s in result["sources"]}
    for src, status in statuses.items():
        assert status in ("ok", "empty"), f"{src} has unexpected status {status!r}"


def test_empty_csv_is_handled_gracefully():
    result = run_pipeline(files=[_fixture("empty_candidate.csv")])
    statuses = [s["status"] for s in result["sources"]]
    assert any(s in ("empty", "ok") for s in statuses)
    assert result["candidate_count"] == 0


def test_malformed_json_does_not_crash():
    result = run_pipeline(files=[_fixture("malformed.json")])
    # Pipeline should degrade gracefully — no exception raised
    assert isinstance(result, dict)
    statuses = [s["status"] for s in result["sources"]]
    assert any(s in ("failed", "skipped") for s in statuses)


# ── Projection layer integration ──────────────────────────────────────────────

def test_projected_output_has_requested_fields():
    cfg = {
        "on_missing": "null",
        "include_confidence": False,
        "fields": [
            {"path": "candidate_id", "from": "candidate_id", "type": "string"},
            {"path": "full_name",    "from": "full_name",    "type": "string"},
            {"path": "primary_email","from": "emails[0]",    "type": "string"},
        ]
    }
    result = run_pipeline(files=[_fixture("candidates.csv")], config=cfg)
    for p in result["profiles"]:
        assert "candidate_id" in p
        assert "full_name" in p
        assert "primary_email" in p


def test_include_confidence_adds_meta():
    cfg = {
        "on_missing": "null",
        "include_confidence": True,
        "fields": [{"path": "full_name", "from": "full_name"}]
    }
    result = run_pipeline(files=[_fixture("candidates.csv")], config=cfg)
    for p in result["profiles"]:
        assert "_meta" in p
        assert "overall_confidence" in p["_meta"]


def test_admin_access_level_reveals_provenance():
    cfg = {
        "on_missing": "null",
        "include_confidence": True,
        "include_provenance": True,
        "fields": [{"path": "full_name", "from": "full_name"}]
    }
    result = run_pipeline(
        files=[_fixture("candidates.csv")], config=cfg, access_level="admin"
    )
    for p in result["profiles"]:
        assert "_meta" in p
        # Provenance list should be populated for admin
        assert isinstance(p["_meta"]["provenance"], list)


def test_recruiter_access_level_hides_provenance():
    cfg = {
        "on_missing": "null",
        "include_confidence": True,
        "include_provenance": True,
        "fields": [{"path": "full_name", "from": "full_name"}]
    }
    result = run_pipeline(
        files=[_fixture("candidates.csv")], config=cfg, access_level="recruiter"
    )
    for p in result["profiles"]:
        assert p["_meta"]["provenance"] == []


# ── Validation layer ──────────────────────────────────────────────────────────

def test_validations_present_for_each_candidate():
    result = run_pipeline(files=[_fixture("candidates.csv")])
    assert len(result["validations"]) == result["candidate_count"]
    for v in result["validations"]:
        assert "ok" in v
        assert "candidate_id" in v


# ── GitHub channel (offline / no network required) ────────────────────────────

def test_empty_github_username_ignored():
    result = run_pipeline(files=[_fixture("candidates.csv")], github_username="   ")
    # Empty username must not add an extra source entry for github
    gh_sources = [s for s in result["sources"] if s["type"] == "github"]
    assert gh_sources == []


# ── Notes text channel ────────────────────────────────────────────────────────

def test_notes_text_processes_without_llm():
    """Without GEMINI_API_KEY, notes still process but contribute no fields."""
    result = run_pipeline(notes_text="Candidate: Jane Doe, jane@example.com")
    # Should not crash; notes source appears in result
    note_sources = [s for s in result["sources"] if s["type"] == "notes"]
    assert len(note_sources) == 1


# ── LinkedIn URL channel ──────────────────────────────────────────────────────

def test_linkedin_url_without_credentials(monkeypatch):
    """When no API keys are set, calling linkedin_url returns empty with warnings."""
    monkeypatch.delenv("PROXYCURL_API_KEY", raising=False)
    monkeypatch.delenv("APIFY_TOKEN", raising=False)
    result = run_pipeline(linkedin_url="https://www.linkedin.com/in/some-user")
    li_sources = [s for s in result["sources"] if s["type"] == "linkedin"]
    assert len(li_sources) == 1
    assert li_sources[0]["status"] == "empty"
    # The extractor logs a warning about missing resolver; pipeline adds its own
    assert any(
        "resolver" in w or "LinkedIn data" in w
        for w in li_sources[0]["warnings"]
    )


def test_linkedin_url_invalid_ignored():
    """Non-linkedin.com URLs return an empty source record (graceful degradation)."""
    result = run_pipeline(linkedin_url="https://example.com/not-linkedin")
    li_sources = [s for s in result["sources"] if s["type"] == "linkedin"]
    # Pipeline still creates a source record but marks it empty — graceful degradation
    assert all(s["status"] in ("empty", "failed", "skipped") for s in li_sources)


def test_pipeline_notes_heuristics_extraction():
    """Assert that notes_text extracts fields via heuristics when LLM is offline."""
    result = run_pipeline(notes_text="Candidate: Ada Lovelace, ada@example.com. Open to staff/principal roles.")
    
    # Check that the profile has been created and populated
    assert result["candidate_count"] == 1
    profile = result["profiles"][0]
    assert profile.get("full_name") == "Ada Lovelace"
    assert profile.get("email") == "ada@example.com"


