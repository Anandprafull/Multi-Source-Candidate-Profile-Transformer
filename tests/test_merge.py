"""Tests for matching + conflict resolution + provenance + confidence."""
from src.resolve import resolve_entities
from src.identity import build_candidate_id
from src.identity_check import check_plausibility
from src.merge import merge_records
from src.models import RawRecord


def _csv(fields, sid="people.csv:row1", ts=None):
    r = RawRecord(source_type="csv", source_id=sid, source_timestamp=ts)
    for k, v in fields.items():
        r.set(k, v)
    return r


def _ats(fields, sid="ats.json:#1", ts=None):
    r = RawRecord(source_type="ats_json", source_id=sid, source_timestamp=ts)
    for k, v in fields.items():
        r.set(k, v)
    return r


def merge_pipeline(records: list[RawRecord]):
    clusters = resolve_entities(records)
    canonical_profiles = []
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
        canonical_profiles.append(merged.model_dump())
    return canonical_profiles


def test_email_match_merges_into_one_candidate():
    a = _csv({"full_name": "Ada Lovelace", "emails": ["ada@x.io"]})
    b = _ats({"full_name": "Ada Lovelace", "emails": ["ada@x.io"]}, sid="ats:#1")
    out = merge_pipeline([a, b])
    assert len(out) == 1
    assert out[0]["emails"] == ["ada@x.io"]


def test_conflicting_value_resolved_and_loser_in_provenance():
    csv = _csv({"full_name": "Ada", "emails": ["a@x.io"], "headline": "Principal Engineer"},
               ts="2022-01-01")
    ats = _ats({"full_name": "Ada", "emails": ["a@x.io"], "headline": "Chief Scientist"},
               ts="2024-11-01")
    out = merge_pipeline([csv, ats])
    assert len(out) == 1
    cand = out[0]
    assert cand["headline"] == "Chief Scientist"
    headline_prov = [p for p in cand["provenance"] if p["field"] == "headline"]
    values = {p["value"] for p in headline_prov}
    assert "Principal Engineer" in values and "Chief Scientist" in values
    assert any(p["won"] for p in headline_prov)
    assert any(not p["won"] for p in headline_prov)


def test_no_email_overlap_no_corroboration_stays_separate():
    a = _csv({"full_name": "John Smith", "emails": []}, sid="csv:1")
    b = _csv({"full_name": "John Smith", "emails": []}, sid="csv:2")
    out = merge_pipeline([a, b])
    assert len(out) == 2


def test_name_plus_company_corroboration_merges():
    a = _csv({"full_name": "Grace Hopper",
              "experience": [{"company": "US Navy", "title": "Admiral", "start": None, "end": None, "summary": None}]}, sid="csv:1")
    b = RawRecord(source_type="linkedin", source_id="li:1")
    b.set("full_name", "Grace Hopper")
    b.set("experience", [{"company": "US Navy", "title": "Rear Admiral", "start": None, "end": None, "summary": None}])
    out = merge_pipeline([a, b])
    assert len(out) == 1


def test_skills_unioned_with_confidence_and_sources():
    a = _csv({"full_name": "Ada", "emails": ["a@x.io"],
              "skills": ["Python"]})
    b = _ats({"full_name": "Ada", "emails": ["a@x.io"],
              "skills": ["Python", "SQL"]}, sid="ats:#1")
    out = merge_pipeline([a, b])
    skills = {s["name"]: s for s in out[0]["skills"]}
    assert set(skills) == {"Python", "SQL"}
    assert len(skills["Python"]["sources"]) == 2
    assert skills["Python"]["confidence"] >= skills["SQL"]["confidence"]


def test_agreement_boosts_confidence_over_single_source():
    single = _csv({"full_name": "Solo", "emails": ["s@x.io"], "headline": "Engineer"})
    out_single = merge_pipeline([single])[0]
    c_single = next(p for p in out_single["provenance"] if p["field"] == "headline")

    a = _csv({"full_name": "Duo", "emails": ["d@x.io"], "headline": "Engineer"}, sid="csv:1")
    b = _ats({"full_name": "Duo", "emails": ["d@x.io"], "headline": "Engineer"}, sid="ats:1")
    out_agree = merge_pipeline([a, b])[0]
    assert out_agree["overall_confidence"] >= out_single["overall_confidence"]
    assert c_single is not None


def test_github_authoritative_for_links_github():
    csv = _csv({"full_name": "Dev", "emails": ["d@x.io"],
                "links.github": "https://github.com/wrong"})
    gh = RawRecord(source_type="github", source_id="github:dev")
    gh.set("full_name", "Dev")
    gh.set("emails", ["d@x.io"])
    gh.set("links.github", "https://github.com/dev")
    out = merge_pipeline([csv, gh])[0]
    assert out["links"]["github"] == "https://github.com/dev"


def test_provenance_entry_shape():
    out = merge_pipeline([_csv({"full_name": "X", "emails": ["x@x.io"]})])[0]
    for p in out["provenance"]:
        assert set(["field", "source", "method"]).issubset(p.keys())
        assert p["method"] in ("direct", "normalized", "llm_extracted", "fuzzy_matched")
