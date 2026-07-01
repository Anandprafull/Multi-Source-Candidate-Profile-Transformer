from __future__ import annotations
import json
import os
from typing import List, Dict, Any, Tuple
from src.models import (
    CanonicalProfile,
    Location,
    Links,
    Skill,
    Experience,
    Education,
    ProvenanceRecord,
    RawRecord
)
from src.decision_log import DecisionLog
from src.normalize import clean_company_name, clean_job_title
from src.confidence import get_field_confidence, calculate_overall_confidence

# Common university abbreviation -> canonical expansion for dedup keying.
_INSTITUTION_ABBREVS: dict[str, str] = {
    "mit": "massachusetts institute of technology",
    "caltech": "california institute of technology",
    "cit": "california institute of technology",
    "iit": "indian institute of technology",
    "iim": "indian institute of management",
    "ucb": "university of california berkeley",
    "uc berkeley": "university of california berkeley",
    "ucla": "university of california los angeles",
    "nyu": "new york university",
    "usc": "university of southern california",
    "cmu": "carnegie mellon university",
    "asu": "arizona state university",
    "lsu": "louisiana state university",
    "vt": "virginia tech",
    "gt": "georgia tech",
    "georgia tech": "georgia institute of technology",
    "penn state": "pennsylvania state university",
    "umich": "university of michigan",
    "osu": "ohio state university",
    "unc": "university of north carolina",
    "uva": "university of virginia",
    "wfu": "wake forest university",
    "ufl": "university of florida",
    "bu": "boston university",
    "bc": "boston college",
    "tu": "tulane university",
    "ru": "rutgers university",
    "rutgers": "rutgers university",
    "rit": "rochester institute of technology",
    "wpi": "worcester polytechnic institute",
    "rpi": "rensselaer polytechnic institute",
    "isu": "iowa state university",
    "ksu": "kansas state university",
    "msu": "michigan state university",
    "psu": "pennsylvania state university",
    "tamu": "texas a&m university",
    "uta": "university of texas at arlington",
    "utd": "university of texas at dallas",
    "utsa": "university of texas at san antonio",
    "uci": "university of california irvine",
    "ucsd": "university of california san diego",
    "ucsb": "university of california santa barbara",
    "ucsc": "university of california santa cruz",
    "ucdavis": "university of california davis",
}


def _normalize_institution(name: str) -> str:
    """Expand common university abbreviations for consistent dedup keying."""
    s = (name or "").strip().lower()
    return _INSTITUTION_ABBREVS.get(s, s)


# Common degree abbreviation -> canonical expansion for dedup keying.
_DEGREE_ABBREVS: dict[str, str] = {
    # Bachelor's
    "bs": "bachelor of science",
    "b.s.": "bachelor of science",
    "b.s": "bachelor of science",
    "bsc": "bachelor of science",
    "b.sc.": "bachelor of science",
    "ba": "bachelor of arts",
    "b.a.": "bachelor of arts",
    "b.a": "bachelor of arts",
    "beng": "bachelor of engineering",
    "b.eng.": "bachelor of engineering",
    "be": "bachelor of engineering",
    "b.e.": "bachelor of engineering",
    "btech": "bachelor of technology",
    "b.tech.": "bachelor of technology",
    "b.tech": "bachelor of technology",
    "bcs": "bachelor of computer science",
    # Master's
    "ms": "master of science",
    "m.s.": "master of science",
    "m.s": "master of science",
    "msc": "master of science",
    "m.sc.": "master of science",
    "ma": "master of arts",
    "m.a.": "master of arts",
    "meng": "master of engineering",
    "m.eng.": "master of engineering",
    "me": "master of engineering",
    "mtech": "master of technology",
    "m.tech.": "master of technology",
    "m.tech": "master of technology",
    "mba": "master of business administration",
    "m.b.a.": "master of business administration",
    # Doctorate
    "phd": "doctor of philosophy",
    "ph.d.": "doctor of philosophy",
    "ph.d": "doctor of philosophy",
    "dphil": "doctor of philosophy",
    # Associate
    "as": "associate of science",
    "aa": "associate of arts",
    "ae": "associate of engineering",
}


def _normalize_degree(degree: str) -> str:
    """Expand common degree abbreviations for consistent dedup keying."""
    s = (degree or "").strip().lower().rstrip(".")
    # Remove trailing periods from abbreviations like "B.S." -> "b.s"
    return _DEGREE_ABBREVS.get(s, s)

# Default priority ranks (lower is higher priority)
DEFAULT_PRIORITIES = ["ats_json", "linkedin_export", "linkedin_pdf", "github", "resume", "csv", "notes"]

FIELD_PRIORITIES = {
    "full_name": ["resume", "ats_json", "linkedin_export", "linkedin_pdf", "csv", "notes"],
    "emails": ["ats_json", "resume", "linkedin_export", "linkedin_pdf", "csv", "notes"],
    "phones": ["ats_json", "resume", "linkedin_export", "linkedin_pdf", "csv", "notes"],
    "location": ["ats_json", "linkedin_export", "linkedin_pdf", "resume", "csv", "notes"],
    "links": ["linkedin_export", "linkedin_pdf", "github", "resume", "csv", "notes"],
    "headline": ["linkedin_export", "linkedin_pdf", "resume", "ats_json", "csv", "notes"],
    "skills": ["resume", "github", "linkedin_export", "linkedin_pdf", "ats_json", "csv", "notes"],
    "experience": ["linkedin_export", "linkedin_pdf", "resume", "ats_json", "csv", "notes"],
    "education": ["resume", "linkedin_export", "linkedin_pdf", "ats_json", "csv", "notes"],
}


def load_priority_overrides():
    paths = [
        os.path.join(os.path.dirname(__file__), "..", "configs", "priority_overrides.json"),
        os.path.normpath("configs/priority_overrides.json"),
    ]
    for path in paths:
        if os.path.exists(path):
            try:
                with open(path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    for key, val in data.items():
                        if isinstance(val, list):
                            FIELD_PRIORITIES[key] = [str(x).strip() for x in val]
            except Exception:
                pass


load_priority_overrides()


def get_priority_rank(field: str, source_type: str) -> int:
    plist = FIELD_PRIORITIES.get(field, DEFAULT_PRIORITIES)
    if source_type in plist:
        return plist.index(source_type)
    return 99


def merge_records(records: list[RawRecord], candidate_id: str, identity_method: str = "unresolved", plausibility_info: dict | None = None) -> CanonicalProfile:
    """Consolidate multiple raw records into a single CanonicalProfile."""
    decision_logger = DecisionLog()
    provenance: list[ProvenanceRecord] = []
    field_confidences: dict[str, float] = {}
    conflicts_count = 0

    if plausibility_info is None:
        plausibility_info = {"plausible": True, "flags": [], "action": "proceed"}

    # 1. Resolve full_name (Scalar)
    name_candidates = []
    for r in records:
        val = r.fields.get("full_name")
        if val and str(val).strip():
            name_candidates.append({
                "value": str(val).strip(),
                "source": r.source_id,
                "source_type": r.source_type,
                "method": r.methods.get("full_name", "direct")
            })

    final_name = None
    if name_candidates:
        # Sort: priority rank first, then by extraction method confidence
        name_candidates.sort(key=lambda x: (
            get_priority_rank("full_name", x["source_type"]),
            -get_field_confidence(x["source_type"], x["method"])
        ))
        winner = name_candidates[0]
        final_name = winner["value"]
        win_conf = get_field_confidence(winner["source_type"], winner["method"])
        field_confidences["full_name"] = win_conf

        provenance.append(ProvenanceRecord(
            field="full_name",
            source=winner["source"],
            method=winner["method"],
            value=winner["value"],
            won=True
        ))

        discarded = []
        for c in name_candidates[1:]:
            provenance.append(ProvenanceRecord(
                field="full_name",
                source=c["source"],
                method=c["method"],
                value=c["value"],
                won=False
            ))
            if c["value"].lower() != winner["value"].lower():
                discarded.append(c["value"])
                conflicts_count += 1

        decision_logger.record_decision(
            field="full_name",
            selected_value=final_name,
            confidence=win_conf,
            provenance=[winner["source"]],
            reason=f"Selected from highest priority source type '{winner['source_type']}'",
            all_candidates=name_candidates,
            discarded_values=discarded
        )

    # 2. Resolve headline (Scalar)
    headline_candidates = []
    for r in records:
        val = r.fields.get("headline")
        if val and str(val).strip():
            headline_candidates.append({
                "value": str(val).strip(),
                "source": r.source_id,
                "source_type": r.source_type,
                "method": r.methods.get("headline", "direct")
            })

    final_headline = None
    if headline_candidates:
        headline_candidates.sort(key=lambda x: (
            get_priority_rank("headline", x["source_type"]),
            -get_field_confidence(x["source_type"], x["method"])
        ))
        winner = headline_candidates[0]
        final_headline = winner["value"]
        win_conf = get_field_confidence(winner["source_type"], winner["method"])
        field_confidences["headline"] = win_conf

        provenance.append(ProvenanceRecord(
            field="headline",
            source=winner["source"],
            method=winner["method"],
            value=winner["value"],
            won=True
        ))

        discarded = []
        for c in headline_candidates[1:]:
            provenance.append(ProvenanceRecord(
                field="headline",
                source=c["source"],
                method=c["method"],
                value=c["value"],
                won=False
            ))
            if c["value"].lower() != winner["value"].lower():
                discarded.append(c["value"])
                conflicts_count += 1

        decision_logger.record_decision(
            field="headline",
            selected_value=final_headline,
            confidence=win_conf,
            provenance=[winner["source"]],
            reason=f"Selected from source type '{winner['source_type']}'",
            all_candidates=headline_candidates,
            discarded_values=discarded
        )

    # 3. Resolve years_experience (Scalar)
    yoe_candidates = []
    for r in records:
        val = r.fields.get("years_experience")
        if val is not None:
            try:
                yoe_candidates.append({
                    "value": float(val),
                    "source": r.source_id,
                    "source_type": r.source_type,
                    "method": r.methods.get("years_experience", "direct")
                })
            except (ValueError, TypeError):
                pass

    final_yoe = None
    if yoe_candidates:
        yoe_candidates.sort(key=lambda x: (
            get_priority_rank("years_experience", x["source_type"]),
            -get_field_confidence(x["source_type"], x["method"])
        ))
        winner = yoe_candidates[0]
        final_yoe = winner["value"]
        win_conf = get_field_confidence(winner["source_type"], winner["method"])
        field_confidences["years_experience"] = win_conf

        provenance.append(ProvenanceRecord(
            field="years_experience",
            source=winner["source"],
            method=winner["method"],
            value=winner["value"],
            won=True
        ))

        discarded = []
        for c in yoe_candidates[1:]:
            provenance.append(ProvenanceRecord(
                field="years_experience",
                source=c["source"],
                method=c["method"],
                value=c["value"],
                won=False
            ))
            if abs(c["value"] - winner["value"]) > 1.0:
                discarded.append(c["value"])
                conflicts_count += 1

        decision_logger.record_decision(
            field="years_experience",
            selected_value=final_yoe,
            confidence=win_conf,
            provenance=[winner["source"]],
            reason=f"Selected YOE {winner['value']} from source type '{winner['source_type']}'",
            all_candidates=yoe_candidates,
            discarded_values=discarded
        )

    # 4. Resolve Location (Composite Winner with enrichment fallback)
    loc_candidates = []
    for r in records:
        city = r.fields.get("location.city")
        region = r.fields.get("location.region")
        country = r.fields.get("location.country")

        loc = r.fields.get("location")
        if isinstance(loc, dict):
            city = city or loc.get("city")
            region = region or loc.get("region")
            country = country or loc.get("country")

        if city or region or country:
            loc_candidates.append({
                "value": {"city": city, "region": region, "country": country},
                "source": r.source_id,
                "source_type": r.source_type,
                "method": r.methods.get("location.city_region_country") or r.methods.get("location.city") or "direct"
            })

    final_loc = Location()
    if loc_candidates:
        loc_candidates.sort(key=lambda x: (
            get_priority_rank("location", x["source_type"]),
            -get_field_confidence(x["source_type"], x["method"])
        ))
        winner = loc_candidates[0]
        win_val = winner["value"]
        final_loc = Location(
            city=win_val.get("city") or None,
            region=win_val.get("region") or None,
            country=win_val.get("country") or None
        )
        win_conf = get_field_confidence(winner["source_type"], winner["method"])
        field_confidences["location"] = win_conf

        provenance.append(ProvenanceRecord(
            field="location",
            source=winner["source"],
            method=winner["method"],
            value=win_val,
            won=True
        ))

        # Enrich empty fields in winner from next best sources
        for c in loc_candidates[1:]:
            provenance.append(ProvenanceRecord(
                field="location",
                source=c["source"],
                method=c["method"],
                value=c["value"],
                won=False
            ))
            if not final_loc.city and c["value"].get("city"):
                final_loc.city = c["value"].get("city")
            if not final_loc.region and c["value"].get("region"):
                final_loc.region = c["value"].get("region")
            if not final_loc.country and c["value"].get("country"):
                final_loc.country = c["value"].get("country")

        decision_logger.record_decision(
            field="location",
            selected_value=final_loc.model_dump(),
            confidence=win_conf,
            provenance=[winner["source"]],
            reason="Selected best location source and enriched unfilled fields from fallbacks.",
            all_candidates=loc_candidates
        )

    # 5. Resolve Links (Union Slot Merging)
    links_winner = Links()
    link_sources = set()
    links_seen: dict[str, list[dict]] = {"linkedin": [], "github": [], "portfolio": [], "other": []}

    for r in records:
        for slot in ("linkedin", "github", "portfolio"):
            val = r.fields.get(f"links.{slot}")
            lnk = r.fields.get("links")
            if isinstance(lnk, dict) and not val:
                val = lnk.get(slot)
            if val and str(val).strip():
                links_seen[slot].append({
                    "value": str(val).strip(),
                    "source": r.source_id,
                    "source_type": r.source_type,
                    "method": r.methods.get(f"links.{slot}") or r.methods.get("links") or "direct"
                })

        other_vals = r.fields.get("links.other") or []
        lnk = r.fields.get("links")
        if isinstance(lnk, dict) and not other_vals:
            other_vals = lnk.get("other") or []

        if isinstance(other_vals, str):
            other_vals = [other_vals]

        for o in other_vals:
            if o and str(o).strip():
                links_seen["other"].append({
                    "value": str(o).strip(),
                    "source": r.source_id,
                    "source_type": r.source_type,
                    "method": "direct"
                })

    # Pick winner for each slot based on priority rank
    for slot in ("linkedin", "github", "portfolio"):
        cands = links_seen[slot]
        if cands:
            cands.sort(key=lambda x: (
                get_priority_rank("links", x["source_type"]),
                -get_field_confidence(x["source_type"], x["method"])
            ))
            winner = cands[0]
            setattr(links_winner, slot, winner["value"])
            link_sources.add(winner["source"])
            provenance.append(ProvenanceRecord(
                field=f"links.{slot}",
                source=winner["source"],
                method=winner["method"],
                value=winner["value"],
                won=True
            ))
            for c in cands[1:]:
                provenance.append(ProvenanceRecord(
                    field=f"links.{slot}",
                    source=c["source"],
                    method=c["method"],
                    value=c["value"],
                    won=False
                ))

    # Union the other links
    others = set()
    for item in links_seen["other"]:
        others.add(item["value"])
        link_sources.add(item["source"])
    links_winner.other = sorted(list(others))

    if link_sources:
        best_src_type = max(records, key=lambda r: get_field_confidence(r.source_type)).source_type
        field_confidences["links"] = get_field_confidence(best_src_type)
        decision_logger.record_decision(
            field="links",
            selected_value=links_winner.model_dump(),
            confidence=field_confidences["links"],
            provenance=sorted(list(link_sources)),
            reason="Merged links slots based on source priorities.",
            all_candidates=[{"slot": k, "candidates": v} for k, v in links_seen.items()]
        )

    # 6. Resolve Emails (Union and Sort)
    emails_seen: dict[str, list[dict]] = {}
    for r in records:
        for e in r.fields.get("emails", []) or []:
            e_clean = e.strip().lower()
            if e_clean:
                emails_seen.setdefault(e_clean, []).append({
                    "source": r.source_id,
                    "source_type": r.source_type,
                    "method": r.methods.get("emails", "direct")
                })

    final_emails = sorted(list(emails_seen.keys()))
    if final_emails:
        all_srcs = set()
        best_conf = 0.0
        for email, occurrences in emails_seen.items():
            for occ in occurrences:
                all_srcs.add(occ["source"])
                best_conf = max(best_conf, get_field_confidence(occ["source_type"], occ["method"]))

        field_confidences["emails"] = best_conf
        for email in final_emails:
            for occ in emails_seen[email]:
                provenance.append(ProvenanceRecord(
                    field="emails",
                    source=occ["source"],
                    method=occ["method"],
                    value=email,
                    won=True
                ))

        decision_logger.record_decision(
            field="emails",
            selected_value=final_emails,
            confidence=best_conf,
            provenance=sorted(list(all_srcs)),
            reason="Unioned all unique emails.",
            all_candidates=[{"email": k, "sources": [x["source"] for x in v]} for k, v in emails_seen.items()]
        )

    # 7. Resolve Phones (Union and Sort)
    phones_seen: dict[str, list[dict]] = {}
    for r in records:
        for p in r.fields.get("phones", []) or []:
            p_clean = p.strip()
            if p_clean:
                phones_seen.setdefault(p_clean, []).append({
                    "source": r.source_id,
                    "source_type": r.source_type,
                    "method": r.methods.get("phones", "direct")
                })

    final_phones = sorted(list(phones_seen.keys()))
    if final_phones:
        all_srcs = set()
        best_conf = 0.0
        for phone, occurrences in phones_seen.items():
            for occ in occurrences:
                all_srcs.add(occ["source"])
                best_conf = max(best_conf, get_field_confidence(occ["source_type"], occ["method"]))

        field_confidences["phones"] = best_conf
        for phone in final_phones:
            for occ in phones_seen[phone]:
                provenance.append(ProvenanceRecord(
                    field="phones",
                    source=occ["source"],
                    method=occ["method"],
                    value=phone,
                    won=True
                ))

        decision_logger.record_decision(
            field="phones",
            selected_value=final_phones,
            confidence=best_conf,
            provenance=sorted(list(all_srcs)),
            reason="Unioned all unique phone numbers.",
            all_candidates=[{"phone": k, "sources": [x["source"] for x in v]} for k, v in phones_seen.items()]
        )

    # 8. Resolve Skills (Union + Noisy-OR)
    skills_map: dict[str, list[dict]] = {}
    for r in records:
        for sk_val in r.fields.get("skills", []) or []:
            if isinstance(sk_val, str) and sk_val.strip():
                name = sk_val.strip()
                method = r.methods.get("skills", "direct")
                skills_map.setdefault(name, []).append({
                    "source": r.source_id,
                    "source_type": r.source_type,
                    "method": method
                })
            elif isinstance(sk_val, dict) and sk_val.get("name"):
                name = sk_val["name"]
                method = sk_val.get("method", "direct")
                skills_map.setdefault(name, []).append({
                    "source": r.source_id,
                    "source_type": r.source_type,
                    "method": method
                })

    final_skills: list[Skill] = []
    for name, occurrences in skills_map.items():
        # Noisy-OR calculation
        prob_fails = 1.0
        srcs = set()
        for occ in occurrences:
            c = get_field_confidence(occ["source_type"], occ["method"])
            prob_fails *= (1.0 - c)
            srcs.add(occ["source"])

        skill_conf = round(1.0 - prob_fails, 3)
        final_skills.append(Skill(
            name=name,
            confidence=skill_conf,
            sources=sorted(list(srcs))
        ))

        # Provenance records
        for occ in occurrences:
            provenance.append(ProvenanceRecord(
                field="skills",
                source=occ["source"],
                method=occ["method"],
                value=name,
                won=True
            ))

    # Sort skills by confidence (descending) then name alphabetically
    final_skills.sort(key=lambda s: (-s.confidence, s.name))

    if final_skills:
        avg_skill_conf = round(sum(s.confidence for s in final_skills) / len(final_skills), 3)
        field_confidences["skills"] = avg_skill_conf

        decision_logger.record_decision(
            field="skills",
            selected_value=[s.model_dump() for s in final_skills],
            confidence=avg_skill_conf,
            provenance=sorted(list(set(src for s in final_skills for src in s.sources))),
            reason="Unioned skills with Noisy-OR confidence aggregation.",
            all_candidates=[{"skill": k, "sources": v} for k, v in skills_map.items()]
        )

    # 9. Resolve Experience (Fuzzy Key Deduplication + Enrichment)
    exp_groups: dict[tuple, list[dict]] = {}
    for r in records:
        for e in r.fields.get("experience", []) or []:
            if isinstance(e, dict):
                comp = str(e.get("company") or "").strip()
                title = str(e.get("title") or "").strip()
                if not comp and not title:
                    continue
                key = (clean_company_name(comp), clean_job_title(title))
                exp_groups.setdefault(key, []).append({
                    "data": e,
                    "source": r.source_id,
                    "source_type": r.source_type
                })

    final_experiences: list[Experience] = []
    exp_sources = set()

    for key, cands in exp_groups.items():
        # Skip ghost/stub groups: company-only with no title, start date, or summary
        # from any contributing source.
        has_substance = any(
            c["data"].get("title") or c["data"].get("start") or c["data"].get("summary")
            for c in cands
        )
        if not has_substance:
            continue

        # Sort candidates in group by experience priority rank
        cands.sort(key=lambda x: get_priority_rank("experience", x["source_type"]))
        winner = cands[0]
        win_data = winner["data"]

        # Instantiate experience entry
        entry = Experience(
            company=win_data.get("company") or None,
            title=win_data.get("title") or None,
            start=win_data.get("start") or None,
            end=win_data.get("end") or None,
            summary=win_data.get("summary") or None
        )

        exp_sources.add(winner["source"])

        # Provenance
        provenance.append(ProvenanceRecord(
            field="experience",
            source=winner["source"],
            method="direct",
            value=win_data,
            won=True
        ))

        # Enrich missing fields from lower trust duplicates
        for c in cands[1:]:
            provenance.append(ProvenanceRecord(
                field="experience",
                source=c["source"],
                method="direct",
                value=c["data"],
                won=False
            ))
            c_data = c["data"]
            if not entry.start and c_data.get("start"):
                entry.start = c_data.get("start")
            if not entry.end and c_data.get("end"):
                entry.end = c_data.get("end")
            if not entry.summary and c_data.get("summary"):
                entry.summary = c_data.get("summary")

        final_experiences.append(entry)

    # Chronological sort (reverse)
    final_experiences.sort(key=lambda x: x.start or "", reverse=True)

    if final_experiences:
        best_exp_src_type = max(records, key=lambda r: get_field_confidence(r.source_type)).source_type
        field_confidences["experience"] = get_field_confidence(best_exp_src_type)

        decision_logger.record_decision(
            field="experience",
            selected_value=[e.model_dump() for e in final_experiences],
            confidence=field_confidences["experience"],
            provenance=sorted(list(exp_sources)),
            reason="Grouped by company/title, picked highest-priority source and enriched missing dates/summary.",
            all_candidates=[{"group_key": k, "candidates": v} for k, v in exp_groups.items()]
        )

    # 10. Resolve Education (Institution/Degree Key Deduplication)
    edu_groups: dict[tuple, list[dict]] = {}
    for r in records:
        for e in r.fields.get("education", []) or []:
            if isinstance(e, dict):
                inst = str(e.get("institution") or "").strip()
                deg = str(e.get("degree") or "").strip()
                if not inst and not deg:
                    continue
                # Normalize abbreviations so "MIT"/"Massachusetts Institute of Technology"
                # and "BS"/"Bachelor of Science" each collapse to the same dedup key.
                key = (_normalize_institution(inst), _normalize_degree(deg))
                edu_groups.setdefault(key, []).append({
                    "data": e,
                    "source": r.source_id,
                    "source_type": r.source_type
                })

    final_educations: list[Education] = []
    edu_sources = set()

    for key, cands in edu_groups.items():
        # Skip stub entries with no institution and no enrichment data.
        inst_key, deg_key = key
        if not inst_key:
            # Only worth keeping if at least one candidate has a field or end_year
            has_enrichment = any(
                c["data"].get("field") or c["data"].get("end_year")
                for c in cands
            )
            if not has_enrichment:
                continue

        cands.sort(key=lambda x: get_priority_rank("education", x["source_type"]))
        winner = cands[0]
        win_data = winner["data"]

        entry = Education(
            institution=win_data.get("institution") or None,
            degree=win_data.get("degree") or None,
            field=win_data.get("field") or None,
            end_year=win_data.get("end_year") or None
        )

        edu_sources.add(winner["source"])

        provenance.append(ProvenanceRecord(
            field="education",
            source=winner["source"],
            method="direct",
            value=win_data,
            won=True
        ))

        # Enrich missing fields
        for c in cands[1:]:
            provenance.append(ProvenanceRecord(
                field="education",
                source=c["source"],
                method="direct",
                value=c["data"],
                won=False
            ))
            c_data = c["data"]
            if not entry.field and c_data.get("field"):
                entry.field = c_data.get("field")
            if not entry.end_year and c_data.get("end_year"):
                entry.end_year = c_data.get("end_year")

        final_educations.append(entry)

    # Sort by end year descending
    final_educations.sort(
        key=lambda x: x.end_year if isinstance(x.end_year, int) else 0,
        reverse=True,
    )
    
    if final_educations:
        best_edu_src_type = max(records, key=lambda r: get_field_confidence(r.source_type)).source_type
        field_confidences["education"] = get_field_confidence(best_edu_src_type)

        decision_logger.record_decision(
            field="education",
            selected_value=[e.model_dump() for e in final_educations],
            confidence=field_confidences["education"],
            provenance=sorted(list(edu_sources)),
            reason="Grouped by inst/degree, picked highest-priority source and enriched field/year.",
            all_candidates=[{"group_key": k, "candidates": v} for k, v in edu_groups.items()]
        )

    # 11. Calculate overall candidate profile confidence
    overall_conf = calculate_overall_confidence(field_confidences, conflicts_count)

    # Sort and deduplicate final provenance
    seen_prov = set()
    clean_prov = []
    for p in provenance:
        k = (p.field, p.source, p.method, str(p.value), p.won)
        if k not in seen_prov:
            seen_prov.add(k)
            clean_prov.append(p)

    clean_prov.sort(key=lambda x: (x.field, x.source))

    # Assemble and return type-safe profile
    profile = CanonicalProfile(
        candidate_id=candidate_id,
        full_name=final_name,
        emails=final_emails,
        phones=final_phones,
        location=final_loc,
        links=links_winner,
        headline=final_headline,
        years_experience=final_yoe,
        skills=final_skills,
        experience=final_experiences,
        education=final_educations,
        provenance=clean_prov,
        overall_confidence=overall_conf,
        identity_method=identity_method,
        identity_plausibility=plausibility_info.get("action", "proceed"),
        plausibility_flags=plausibility_info.get("flags", []),
        decision_log=decision_logger.entries
    )

    return profile
