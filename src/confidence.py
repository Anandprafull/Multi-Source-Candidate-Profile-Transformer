"""Confidence scoring module.

Defines source reliability weights and extraction method weights to compute
granular confidence scores for resolved fields, skills, and overall profiles.
"""
from __future__ import annotations
from typing import Dict, Any, List

# Source type -> reliability score
SOURCE_WEIGHTS = {
    "ats_json": 0.95,
    "github": 0.85,
    "linkedin_export": 0.90,
    "linkedin_pdf": 0.75,
    "resume": 0.85,
    "csv": 0.70,
    "notes": 0.50,
}

# Extraction/Normalization method -> multiplier
METHOD_WEIGHTS = {
    "direct": 1.0,
    "normalized": 0.95,
    "llm_extracted": 0.90,
    "fuzzy_matched": 0.80,
}


def get_field_confidence(source_type: str, method: str = "direct") -> float:
    """Calculate baseline confidence for a source and method combination."""
    src_w = SOURCE_WEIGHTS.get(source_type.lower(), 0.60)
    mth_w = METHOD_WEIGHTS.get(method.lower(), 0.90)
    return round(src_w * mth_w, 2)


def calculate_overall_confidence(
    field_confidences: dict[str, float],
    conflicts_count: int = 0
) -> float:
    """Compute overall profile confidence as weighted average, penalized by conflicts."""
    core_weights = {
        "full_name": 0.20,
        "emails": 0.20,
        "phones": 0.10,
        "location": 0.10,
        "skills": 0.20,
        "experience": 0.20,
    }

    weighted_sum = 0.0
    weight_total = 0.0

    for field, conf in field_confidences.items():
        weight = core_weights.get(field)
        if weight is not None:
            weighted_sum += conf * weight
            weight_total += weight

    if weight_total == 0.0:
        return 0.50

    base_avg = weighted_sum / weight_total
    penalty = conflicts_count * 0.05
    final_score = base_avg - penalty
    return round(max(0.0, min(0.99, final_score)), 3)
