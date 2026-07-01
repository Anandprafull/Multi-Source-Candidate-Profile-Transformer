"""Tests for project.py — path resolution, on_missing modes, access-level provenance gate."""
from __future__ import annotations

import pytest
from src.project import project, project_all, ProjectionError

_CANONICAL = {
    "candidate_id": "cand_abc123",
    "full_name": "Ada Lovelace",
    "emails": ["ada@example.com", "ada@work.com"],
    "phones": ["+44701234567"],
    "location": {"city": "London", "region": "England", "country": "GB"},
    "links": {"github": "https://github.com/ada", "linkedin": None, "portfolio": None, "other": []},
    "headline": "Mathematician & First Programmer",
    "years_experience": 12.0,
    "skills": [
        {"name": "Python",     "confidence": 0.95, "sources": ["resume"]},
        {"name": "Algorithms", "confidence": 0.80, "sources": ["resume", "linkedin"]},
    ],
    "experience": [
        {"company": "Babbage Co", "title": "Chief Analyst", "start": "1840-01", "end": "1843-01", "summary": "Built the engine."},
    ],
    "education": [
        {"institution": "Oxford", "degree": "BSc Mathematics", "field": "Mathematics", "end_year": 1835},
    ],
    "overall_confidence": 0.88,
    "identity_method": "email",
    "identity_plausibility": "proceed",
    "plausibility_flags": [],
    "provenance": [{"field": "full_name", "source": "resume", "method": "direct", "value": "Ada Lovelace", "won": True}],
    "decision_log": [{"field": "full_name", "selected_value": "Ada Lovelace", "confidence": 0.85,
                      "provenance": ["resume"], "reason": "Only source", "all_candidates": [], "discarded_values": []}],
}


# ── Path resolution ───────────────────────────────────────────────────────────

def test_simple_scalar_field():
    out = project(_CANONICAL, {"fields": [{"path": "name", "from": "full_name"}]})
    assert out["name"] == "Ada Lovelace"


def test_dot_path_nested():
    cfg = {"fields": [{"path": "city", "from": "location.city"}]}
    out = project(_CANONICAL, cfg)
    assert out["city"] == "London"


def test_array_index():
    cfg = {"fields": [{"path": "email", "from": "emails[0]"}]}
    out = project(_CANONICAL, cfg)
    assert out["email"] == "ada@example.com"


def test_array_map_projection():
    cfg = {"fields": [{"path": "skill_names", "from": "skills[].name"}]}
    out = project(_CANONICAL, cfg)
    assert out["skill_names"] == ["Python", "Algorithms"]


def test_rename_path():
    cfg = {"fields": [{"path": "candidate_name", "from": "full_name"}]}
    out = project(_CANONICAL, cfg)
    assert "candidate_name" in out
    assert out["candidate_name"] == "Ada Lovelace"


# ── on_missing modes ──────────────────────────────────────────────────────────

def test_on_missing_null_gives_null():
    cfg = {"on_missing": "null", "fields": [{"path": "twitter", "from": "links.twitter"}]}
    out = project(_CANONICAL, cfg)
    assert out["twitter"] is None


def test_on_missing_omit_excludes_field():
    cfg = {"on_missing": "omit", "fields": [{"path": "twitter", "from": "links.twitter"}]}
    out = project(_CANONICAL, cfg)
    assert "twitter" not in out


def test_on_missing_error_raises_for_required():
    cfg = {
        "on_missing": "error",
        "fields": [{"path": "twitter", "from": "links.twitter", "required": True}]
    }
    with pytest.raises(ProjectionError):
        project(_CANONICAL, cfg)


def test_on_missing_error_does_not_raise_for_non_required():
    cfg = {
        "on_missing": "error",
        "fields": [{"path": "twitter", "from": "links.twitter", "required": False}]
    }
    out = project(_CANONICAL, cfg)
    assert out["twitter"] is None


# ── include_confidence + include_provenance ───────────────────────────────────

def test_include_confidence_adds_meta():
    cfg = {"include_confidence": True, "fields": []}
    out = project(_CANONICAL, cfg)
    assert "_meta" in out
    assert out["_meta"]["overall_confidence"] == 0.88


def test_provenance_hidden_for_recruiter_by_default():
    cfg = {"include_confidence": True, "include_provenance": True, "fields": []}
    out = project(_CANONICAL, cfg, access_level="recruiter")
    assert out["_meta"]["provenance"] == []
    assert out["_meta"]["decision_log"] == []


def test_provenance_visible_for_admin():
    cfg = {"include_confidence": True, "include_provenance": True, "fields": []}
    out = project(_CANONICAL, cfg, access_level="admin")
    assert len(out["_meta"]["provenance"]) > 0
    assert len(out["_meta"]["decision_log"]) > 0


def test_provenance_visible_for_recruiter_lead():
    cfg = {"include_confidence": True, "include_provenance": True, "fields": []}
    out = project(_CANONICAL, cfg, access_level="recruiter_lead")
    assert len(out["_meta"]["provenance"]) > 0


def test_provenance_hidden_when_flag_off():
    """Even with admin access, if include_provenance=False, provenance should be empty."""
    cfg = {"include_confidence": True, "include_provenance": False, "fields": []}
    out = project(_CANONICAL, cfg, access_level="admin")
    assert out["_meta"]["provenance"] == []


# ── project_all ───────────────────────────────────────────────────────────────

def test_project_all_returns_list():
    cfg = {"fields": [{"path": "name", "from": "full_name"}]}
    results = project_all([_CANONICAL], cfg)
    assert isinstance(results, list)
    assert results[0]["name"] == "Ada Lovelace"


def test_project_all_error_becomes_inline_error():
    cfg = {
        "on_missing": "error",
        "fields": [{"path": "missing", "from": "nonexistent_field", "required": True}]
    }
    results = project_all([_CANONICAL], cfg)
    assert "_error" in results[0]
