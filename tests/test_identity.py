"""Tests for identity.py (SHA-256 anchoring) and identity_check.py (plausibility)."""
from __future__ import annotations

import pytest
from src.identity import build_candidate_id, _hash
from src.identity_check import check_plausibility


# ── build_candidate_id ────────────────────────────────────────────────────────

def test_email_agreement_across_two_sources_gives_email_method():
    records = [
        {"emails": ["alice@example.com"], "full_name": "Alice"},
        {"emails": ["alice@example.com"], "full_name": "Alice A"},
    ]
    result = build_candidate_id(records)
    assert result.method == "email"
    assert result.candidate_id is not None
    assert result.candidate_id.startswith("cand_")
    assert result.confidence >= 0.90


def test_email_plus_phone_gives_email_phone_method():
    records = [
        {"emails": ["bob@example.com"], "phones": ["+15550001234"]},
        {"phones": ["+15550001234"]},
    ]
    result = build_candidate_id(records)
    assert result.method == "email+phone"
    assert result.confidence >= 0.80


def test_single_email_no_phone_gives_composite():
    records = [{"emails": ["carol@example.com"], "full_name": "Carol"}]
    result = build_candidate_id(records)
    assert result.method == "composite"
    assert 0.40 <= result.confidence <= 0.70


def test_no_usable_signals_gives_unresolved():
    """Completely empty record — no name, email, or phone — gives unresolved."""
    records = [{}]
    result = build_candidate_id(records)
    assert result.method == "unresolved"
    assert result.candidate_id is None
    assert result.resolved is False


def test_bare_name_gives_composite_not_unresolved():
    """A record with only a name gets a low-confidence composite anchor, not unresolved."""
    records = [{"full_name": "Ghost"}]
    result = build_candidate_id(records)
    # Per design: name alone → composite (confidence ~0.55), not outright rejected
    assert result.method == "composite"
    assert result.candidate_id is not None


def test_name_only_is_rejected_as_identity_anchor():
    """A bare name must never produce a strong identity."""
    records = [{"full_name": "Common Name"}, {"full_name": "Common Name"}]
    result = build_candidate_id(records)
    # Should not be "email" or "email+phone" — name alone is weak
    assert result.method not in ("email", "email+phone")


def test_deterministic_id():
    records = [{"emails": ["x@y.com"], "full_name": "Test"}]
    r1 = build_candidate_id(records)
    r2 = build_candidate_id(records)
    assert r1.candidate_id == r2.candidate_id


def test_hash_prefix():
    h = _hash("test")
    assert h.startswith("cand_")
    assert len(h) == 5 + 16  # "cand_" + 16 hex chars


# ── check_plausibility ────────────────────────────────────────────────────────

def test_plausible_shared_email():
    records = [
        {"emails": ["same@example.com"], "full_name": "Alice"},
        {"emails": ["same@example.com"], "full_name": "Alice"},
    ]
    result = check_plausibility(records)
    assert result["plausible"] is True
    assert result["action"] == "proceed"
    assert result["flags"] == []


def test_email_mismatch_flags_review():
    records = [
        {"emails": ["alice@a.com"], "full_name": "Alice"},
        {"emails": ["bob@b.com"], "full_name": "Alice"},
    ]
    result = check_plausibility(records)
    assert "EMAIL_MISMATCH_ACROSS_SOURCES" in result["flags"]
    assert result["action"] == "review_required"


def test_name_mismatch_flags_review():
    records = [
        {"emails": ["x@x.com"], "full_name": "Alice Smith"},
        {"emails": ["x@x.com"], "full_name": "Bob Johnson"},
    ]
    result = check_plausibility(records)
    assert "NAME_MISMATCH_ACROSS_SOURCES" in result["flags"]


def test_location_mismatch_is_soft_flag():
    """Location mismatch alone should NOT trigger review_required."""
    records = [
        {"location": {"country": "US"}, "full_name": "Alice"},
        {"location": {"country": "GB"}, "full_name": "Alice"},
    ]
    result = check_plausibility(records)
    assert "LOCATION_MISMATCH_ACROSS_SOURCES" in result["flags"]
    # Soft flag — should still be proceed unless also name/email mismatch
    assert result["action"] == "proceed"


def test_location_flat_fields_detected():
    """Check plausibility reads flat dot-notation location keys from RawRecord."""
    records = [
        {"location.country": "US", "full_name": "Alice"},
        {"location.country": "DE", "full_name": "Alice"},
    ]
    result = check_plausibility(records)
    assert "LOCATION_MISMATCH_ACROSS_SOURCES" in result["flags"]


def test_single_record_always_plausible():
    records = [{"emails": ["a@b.com"], "full_name": "Alice"}]
    result = check_plausibility(records)
    assert result["plausible"] is True
    assert result["flags"] == []


def test_missing_email_in_one_source_not_a_conflict():
    """One source has no email → cannot be a conflict."""
    records = [
        {"emails": ["alice@a.com"], "full_name": "Alice"},
        {"full_name": "Alice"},          # no email at all
    ]
    result = check_plausibility(records)
    assert "EMAIL_MISMATCH_ACROSS_SOURCES" not in result["flags"]
