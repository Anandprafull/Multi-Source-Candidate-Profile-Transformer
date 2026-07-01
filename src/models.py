from __future__ import annotations
from typing import Any, Optional, Dict, List
from pydantic import BaseModel, Field
from datetime import datetime

class Location(BaseModel):
    city: Optional[str] = None
    region: Optional[str] = None
    country: Optional[str] = None  # ISO-3166 alpha-2

class Links(BaseModel):
    linkedin: Optional[str] = None
    github: Optional[str] = None
    portfolio: Optional[str] = None
    other: List[str] = Field(default_factory=list)

class Skill(BaseModel):
    name: str
    confidence: float = 0.0
    sources: List[str] = Field(default_factory=list)

class Experience(BaseModel):
    company: Optional[str] = None
    title: Optional[str] = None
    start: Optional[str] = None  # YYYY-MM
    end: Optional[str] = None    # YYYY-MM or None
    summary: Optional[str] = None

class Education(BaseModel):
    institution: Optional[str] = None
    degree: Optional[str] = None
    field: Optional[str] = None
    end_year: Optional[int] = None

class ProvenanceRecord(BaseModel):
    field: str
    source: str
    method: str
    value: Any = None
    won: bool = True

class DecisionRecord(BaseModel):
    field: str
    selected_value: Any = None
    confidence: float = 0.0
    provenance: List[str] = Field(default_factory=list)
    reason: str
    all_candidates: List[Dict[str, Any]] = Field(default_factory=list)
    discarded_values: List[Any] = Field(default_factory=list)
    timestamp: str = Field(default_factory=lambda: datetime.now().isoformat())

class CanonicalProfile(BaseModel):
    candidate_id: str
    full_name: Optional[str] = None
    emails: List[str] = Field(default_factory=list)
    phones: List[str] = Field(default_factory=list)
    location: Location = Field(default_factory=Location)
    links: Links = Field(default_factory=Links)
    headline: Optional[str] = None
    years_experience: Optional[float] = None
    skills: List[Skill] = Field(default_factory=list)
    experience: List[Experience] = Field(default_factory=list)
    education: List[Education] = Field(default_factory=list)
    provenance: List[ProvenanceRecord] = Field(default_factory=list)
    overall_confidence: float = 0.0
    identity_method: str = "unresolved"  # "email" | "email+phone" | "composite" | "unresolved"
    identity_plausibility: str = "proceed"  # "proceed" | "review_required"
    plausibility_flags: List[str] = Field(default_factory=list)
    decision_log: List[DecisionRecord] = Field(default_factory=list)

class RawRecord(BaseModel):
    source_type: str
    source_id: str
    fields: Dict[str, Any] = Field(default_factory=dict)
    unmapped: Dict[str, Any] = Field(default_factory=dict)
    source_timestamp: Optional[str] = None
    methods: Dict[str, str] = Field(default_factory=dict)
    map_scores: Dict[str, float] = Field(default_factory=dict)
    warnings: List[str] = Field(default_factory=list)

    def set(self, canonical_field: str, value: Any, method: str = "direct", map_score: float = 1.0) -> None:
        if value is None:
            return
        if isinstance(value, str) and not value.strip():
            return
        if isinstance(value, (list, dict)) and len(value) == 0:
            return
        self.fields[canonical_field] = value
        self.methods[canonical_field] = method
        self.map_scores[canonical_field] = map_score

    def to_dict(self) -> Dict[str, Any]:
        return self.model_dump()
