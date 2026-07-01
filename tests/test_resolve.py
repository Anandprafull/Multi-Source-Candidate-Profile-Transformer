"""Tests for resolve.py — DSU correctness and 3-pass entity matching edge cases."""
from __future__ import annotations

import pytest
from src.models import RawRecord
from src.resolve import resolve_entities, _companies, _handle


# ── helpers ──────────────────────────────────────────────────────────────────

def _make(source_type: str, source_id: str, **fields) -> RawRecord:
    r = RawRecord(source_type=source_type, source_id=source_id)
    for k, v in fields.items():
        r.set(k, v)
    return r


# ── Pass 1: email index ───────────────────────────────────────────────────────

def test_exact_email_match_merges():
    a = _make("csv", "csv:1", full_name="Alice", emails=["alice@example.com"])
    b = _make("ats_json", "ats:1", full_name="Alice B", emails=["alice@example.com"])
    groups = resolve_entities([a, b])
    assert len(groups) == 1


def test_no_shared_email_stays_separate():
    a = _make("csv", "csv:1", full_name="Alice", emails=["alice@a.com"])
    b = _make("csv", "csv:2", full_name="Bob",   emails=["bob@b.com"])
    groups = resolve_entities([a, b])
    assert len(groups) == 2


def test_email_case_insensitive():
    a = _make("csv", "a", emails=["Alice@CORP.COM"])
    b = _make("ats_json", "b", emails=["alice@corp.com"])
    groups = resolve_entities([a, b])
    assert len(groups) == 1


def test_three_way_email_chain_merges():
    a = _make("csv", "a", emails=["x@x.com"])
    b = _make("csv", "b", emails=["x@x.com", "y@y.com"])
    c = _make("csv", "c", emails=["y@y.com"])
    groups = resolve_entities([a, b, c])
    assert len(groups) == 1


# ── Multiplex-email guard ─────────────────────────────────────────────────────

def test_multiplex_email_splits_on_name_divergence():
    """shared generic email but very different names → should NOT merge."""
    a = _make("csv", "a", full_name="Alice Smith", emails=["hr@company.com"])
    b = _make("csv", "b", full_name="Bob Johnson", emails=["hr@company.com"])
    groups = resolve_entities([a, b])
    assert len(groups) == 2


def test_shared_email_same_name_merges():
    a = _make("csv", "a", full_name="Alice Smith", emails=["shared@company.com"])
    b = _make("csv", "b", full_name="Alice Smith", emails=["shared@company.com"])
    groups = resolve_entities([a, b])
    assert len(groups) == 1


# ── Pass 2: phone index ───────────────────────────────────────────────────────

def test_phone_merges_when_no_email():
    a = _make("csv", "a", full_name="Carol", phones=["+15550001234"])
    b = _make("csv", "b", full_name="Carol D", phones=["+15550001234"])
    groups = resolve_entities([a, b])
    assert len(groups) == 1


def test_phone_does_not_override_conflicting_emails():
    """Both have emails but different ones — phone match should NOT override."""
    a = _make("csv", "a", full_name="Alice", emails=["a@a.com"], phones=["+15550001234"])
    b = _make("csv", "b", full_name="Alice", emails=["b@b.com"], phones=["+15550001234"])
    groups = resolve_entities([a, b])
    # They have emails that conflict, phone guard keeps them separate
    assert len(groups) == 2


# ── Pass 3: fuzzy name + corroboration ───────────────────────────────────────

def test_name_plus_experience_company_merges():
    a = _make("csv", "a", full_name="Grace Hopper",
              experience=[{"company": "US Navy", "title": "Admiral", "start": None, "end": None, "summary": None}])
    b = _make("linkedin", "b", full_name="Grace Hopper",
              experience=[{"company": "US Navy", "title": "Rear Admiral", "start": None, "end": None, "summary": None}])
    groups = resolve_entities([a, b])
    assert len(groups) == 1


def test_name_plus_github_handle_merges():
    a = _make("csv", "a", full_name="Dev Patel", **{"links.github": "https://github.com/devpatel"})
    b = _make("resume", "b", full_name="Dev Patel", **{"links.github": "https://github.com/devpatel"})
    groups = resolve_entities([a, b])
    assert len(groups) == 1


def test_name_alone_does_not_merge():
    """Name match without any corroborating signal must NOT merge."""
    a = _make("csv", "a", full_name="John Smith")
    b = _make("csv", "b", full_name="John Smith")
    groups = resolve_entities([a, b])
    assert len(groups) == 2


def test_conflicting_emails_prevent_fuzzy_merge():
    """If both have emails but they differ, fuzzy name+company should NOT merge."""
    a = _make("csv", "a", full_name="Alice Jones", emails=["alice@old.com"],
              experience=[{"company": "Acme Corp", "title": "Engineer", "start": None, "end": None, "summary": None}])
    b = _make("csv", "b", full_name="Alice Jones", emails=["alice@new.com"],
              experience=[{"company": "Acme Corp", "title": "Engineer", "start": None, "end": None, "summary": None}])
    groups = resolve_entities([a, b])
    assert len(groups) == 2


# ── Helper functions ──────────────────────────────────────────────────────────

def test_companies_from_experience_list():
    r = _make("csv", "x",
              experience=[{"company": "Google LLC", "title": "SWE", "start": None, "end": None, "summary": None},
                          {"company": "Meta", "title": "SWE", "start": None, "end": None, "summary": None}])
    result = _companies(r)
    assert "google llc" in result
    assert "meta" in result


def test_companies_from_current_company():
    r = _make("csv", "x", current_company="Stripe Inc")
    result = _companies(r)
    assert "stripe inc" in result


def test_handle_extracts_username():
    assert _handle("https://github.com/torvalds") == "torvalds"
    assert _handle("https://github.com/torvalds/") == "torvalds"
    assert _handle(None) is None


def test_empty_input_returns_empty():
    groups = resolve_entities([])
    assert groups == {}
