"""End-to-end edge-case tests: bad inputs must never crash the run."""
import json
import os

import pytest

from src import project, validate
from src.pipeline import load_default_config, run_pipeline, run_pipeline_on_dir

FIXTURES = os.path.join(os.path.dirname(os.path.dirname(__file__)), "test_fixtures")


def test_full_run_on_fixtures_does_not_crash():
    result = run_pipeline_on_dir(FIXTURES)
    assert result["candidate_count"] >= 3
    names = {c.get("full_name") for c in result["canonical"]}
    assert "Ada Lovelace" in names


def test_garbage_and_empty_files_are_skipped_not_fatal():
    result = run_pipeline_on_dir(FIXTURES)
    statuses = {s["source"]: s["status"] for s in result["sources"]}
    assert statuses.get("malformed.json") in ("skipped", "failed", "empty")
    assert statuses.get("empty_candidate.csv") in ("skipped", "empty")
    assert result["candidate_count"] >= 3


def test_truncated_pdf_yields_no_invented_values():
    result = run_pipeline([os.path.join(FIXTURES, "truncated_no_text.pdf")])
    assert result["candidate_count"] == 0


def test_candidate_with_no_email_still_built():
    result = run_pipeline_on_dir(FIXTURES)
    turing = [c for c in result["canonical"] if c.get("full_name") == "Alan Turing"]
    assert turing, "candidate with no email should still be built"
    assert turing[0]["emails"] == []


def test_missing_value_is_null_never_guessed():
    result = run_pipeline_on_dir(FIXTURES)
    for c in result["canonical"]:
        country = c["location"]["country"]
        assert country is None or (isinstance(country, str) and len(country) == 2)


def test_on_missing_omit_drops_field():
    canonical = {"full_name": "NoEmail Person", "emails": [],
                 "location": {}, "links": {}, "skills": [], "experience": [],
                 "education": [], "provenance": [], "overall_confidence": 0.5,
                 "candidate_id": "x"}
    cfg = {"on_missing": "omit", "fields": [
        {"path": "name", "from": "full_name"},
        {"path": "email", "from": "emails[0]"},
    ]}
    out = project.project(canonical, cfg)
    assert out["name"] == "NoEmail Person"
    assert "email" not in out


def test_on_missing_error_raises_for_required():
    canonical = {"full_name": None, "emails": [], "location": {}, "links": {},
                 "skills": [], "experience": [], "education": [], "provenance": [],
                 "overall_confidence": 0.0, "candidate_id": "x"}
    cfg = {"on_missing": "error", "fields": [
        {"path": "name", "from": "full_name", "required": True},
    ]}
    with pytest.raises(project.ProjectionError):
        project.project(canonical, cfg)


def test_projection_path_resolution():
    canonical = {
        "emails": ["a@x.io", "b@x.io"],
        "skills": [{"name": "Python"}, {"name": "SQL"}],
        "experience": [{"company": "Acme", "title": "Eng"}],
        "location": {"city": "SF"},
    }
    assert project.resolve_from(canonical, "emails[0]") == ("a@x.io", True)
    assert project.resolve_from(canonical, "skills[].name") == (["Python", "SQL"], True)
    assert project.resolve_from(canonical, "experience[0].company") == ("Acme", True)
    assert project.resolve_from(canonical, "location.city") == ("SF", True)
    assert project.resolve_from(canonical, "nope.nope")[1] is False


def test_default_config_validates_against_output():
    result = run_pipeline_on_dir(FIXTURES, config=load_default_config())
    for prof, val in zip(result["profiles"], result["validations"]):
        assert val["ok"], val["errors"]


def test_llm_output_maps_into_record_without_network():
    from src.extractors.resume_extractor import populate_from_llm
    from src.models import RawRecord

    rec = RawRecord(source_type="resume", source_id="resume:test")
    populate_from_llm(rec, {
        "full_name": "Linus Torvalds",
        "headline": "Principal Software Engineer",
        "emails": ["linus@kernel.example"],
        "skills": ["C", "Git", "Linux"],
        "location": {"city": "Portland", "country": "United States"},
        "experience": [{"company": "Linux Foundation", "title": "Fellow", "end": "present"}],
        "hallucinated_field": "should be ignored",
    })
    assert rec.fields["full_name"] == "Linus Torvalds"
    assert rec.methods["full_name"] == "llm_extracted"
    assert rec.fields["emails"] == ["linus@kernel.example"]
    assert "C" in rec.fields["skills"]
    assert rec.fields["location.country"] == "United States"
    assert "hallucinated_field" not in rec.fields


def test_harvestapi_apify_shape_maps_correctly():
    from src.extractors.linkedin_extractor import (
        _looks_like_harvestapi, _transform_harvestapi)
    from src.extractors.linkedin_extractor import extract_from_obj

    item = {
        "linkedinUrl": "https://www.linkedin.com/in/williamhgates",
        "publicIdentifier": "williamhgates",
        "firstName": "Bill", "lastName": "Gates",
        "headline": "Chair, Gates Foundation",
        "emails": [], "websites": ["https://gatesnot.es/tgn"],
        "location": {"countryCode": "US",
                     "parsed": {"city": "Seattle", "state": "Washington",
                                "country": "United States"}},
        "experience": [{"position": "Co-chair", "companyName": "Gates Foundation",
                        "startDate": {"year": 2000, "text": "2000"},
                        "endDate": {"text": "Present"}, "description": None}],
        "education": [{"schoolName": "Harvard University", "degree": None,
                       "fieldOfStudy": None, "endDate": {"year": 1975}}],
        "skills": [{"name": "Philanthropy"}], "topSkills": [],
    }
    assert _looks_like_harvestapi(item)
    rec = extract_from_obj(_transform_harvestapi(item), source_id="linkedin:apify")[0]
    assert rec.fields["full_name"] == "Bill Gates"
    assert rec.fields["location.city"] == "Seattle"
    assert rec.fields["links.linkedin"].endswith("williamhgates")
    exp = rec.fields["experience"][0]
    assert exp["company"] == "Gates Foundation" and exp["title"] == "Co-chair"
    assert exp["start"] == "2000" and exp["end"] == "present"
    assert rec.fields["education"][0]["institution"] == "Harvard University"
    assert any(s == "Philanthropy" or (isinstance(s, dict) and s.get("name") == "Philanthropy")
               for s in rec.fields["skills"])


def test_harvestapi_date_handles_month_names_without_crashing():
    from src.extractors.linkedin_extractor import _hv_date, _transform_harvestapi

    assert _hv_date({"year": 2026, "month": "Apr"}) == "2026-04"
    assert _hv_date({"year": 2026, "month": 4}) == "2026-04"
    assert _hv_date({"year": 2026, "month": "April"}) == "2026-04"
    assert _hv_date({"year": 2026}) == "2026"
    assert _hv_date({"text": "Present"}) == "present"
    assert _hv_date({"text": "garbage"}) is None

    out = _transform_harvestapi({
        "linkedinUrl": "https://linkedin.com/in/x", "publicIdentifier": "x",
        "firstName": "A", "lastName": "B",
        "experience": [{"position": "Eng", "companyName": "Co",
                        "startDate": {"year": 2026, "month": "Apr"},
                        "endDate": {"text": "Present"}}],
    })
    assert out["experiences"][0]["start"] == "2026-04"


def test_arbitrary_shaped_csv_generalizes(tmp_path):
    p = tmp_path / "weird.csv"
    p.write_text(
        "Applicant,Contact Mail,Cell,Employer,Tech Stack\n"
        "Jane Roe,jane@roe.dev,+1 212 555 0199,Roe Labs,\"Go, Kubernetes, Terraform\"\n",
        encoding="utf-8",
    )
    result = run_pipeline([str(p)])
    assert result["candidate_count"] == 1
    cand = result["canonical"][0]
    assert cand["full_name"] == "Jane Roe"
    assert cand["emails"] == ["jane@roe.dev"]
    assert any(s["name"] in ("Go", "Kubernetes", "Terraform") for s in cand["skills"])
