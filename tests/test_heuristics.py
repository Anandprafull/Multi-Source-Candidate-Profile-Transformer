"""Unit tests for local heuristics-based extraction fallback."""
from __future__ import annotations

from src.heuristics import parse_resume_heuristically, parse_notes_heuristically


def test_parse_resume_heuristically():
    resume_text = """
    Linus Torvalds
    Principal Software Engineer
    Portland, Oregon, United States
    Email: linus@kernel.example   Phone: +1 503 555 0177
    GitHub: https://github.com/torvalds
    
    Summary:
    Creator and lead maintainer of large open-source systems software.
    
    Skills: C, Git, Linux, Kernel Development, Distributed Systems
    
    Experience:
    Linux Foundation - Fellow (2012 - present)
    Transmeta - Engineer (1997 - 2003)
    
    Education:
    University of Helsinki - MSc, Computer Science (1996)
    """

    res = parse_resume_heuristically(resume_text)
    assert res["full_name"] == "Linus Torvalds"
    assert "linus@kernel.example" in res["emails"]
    assert "+1 503 555 0177" in res["phones"]
    assert res["links"]["github"] == "https://github.com/torvalds"
    assert "C" in res["skills"]
    assert "Linux" in res["skills"]
    
    # Check experience extraction
    assert len(res["experience"]) == 2
    assert res["experience"][0]["company"] == "Linux Foundation"
    assert res["experience"][0]["title"] == "Fellow"
    assert res["experience"][0]["start"] == "2012"
    assert res["experience"][0]["end"] == "present"

    # Check education extraction
    assert len(res["education"]) == 1
    assert res["education"][0]["institution"] == "University of Helsinki"
    assert res["education"][0]["degree"] == "MSc"
    assert res["education"][0]["field"] == "Computer Science"
    assert res["education"][0]["end_year"] == 1996


def test_parse_notes_heuristically():
    notes_text = """
    Call notes — 2024-12-01
    
    Spoke with Ada Lovelace (reachable at ada@analytical.io). She is currently
    Chief Scientist at Babbage Computing in San Francisco. Strong on Python and
    machine learning; also mentioned she's been doing a lot of distributed systems
    and Rust lately. ~12 years of experience. Open to staff/principal roles.
    Portfolio: https://ada.dev
    """

    res = parse_notes_heuristically(notes_text)
    assert res["full_name"] == "Ada Lovelace"
    assert "ada@analytical.io" in res["emails"]
    assert "Python" in res["skills"]
    assert "machine learning" in res["skills"]
    assert res["years_experience"] == 12.0
    assert res["links"]["portfolio"] == "https://ada.dev"
    assert len(res["experience"]) == 1
    assert res["experience"][0]["company"] == "Babbage Computing"
    assert res["experience"][0]["title"] == "Chief Scientist"
