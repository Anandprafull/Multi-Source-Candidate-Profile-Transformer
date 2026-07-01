from __future__ import annotations
from typing import Any, List, Dict, Optional
from src.models import DecisionRecord

class DecisionLog:
    """
    Maintains audit trail of all field-level merging decisions.
    """
    def __init__(self) -> None:
        self.entries: list[DecisionRecord] = []

    def record_decision(
        self,
        field: str,
        selected_value: Any,
        confidence: float,
        provenance: list[str],
        reason: str,
        all_candidates: list[dict[str, Any]],
        discarded_values: list[Any] = None
    ) -> None:
        if discarded_values is None:
            discarded_values = []

        record = DecisionRecord(
            field=field,
            selected_value=selected_value,
            confidence=confidence,
            provenance=provenance,
            reason=reason,
            all_candidates=all_candidates,
            discarded_values=discarded_values
        )
        self.entries.append(record)

    def get_decision(self, field: str) -> DecisionRecord | None:
        for entry in self.entries:
            if entry.field == field:
                return entry
        return None

    def get_all_decisions(self) -> list[DecisionRecord]:
        return self.entries

    def to_dict_list(self) -> list[dict[str, Any]]:
        return [entry.model_dump() for entry in self.entries]
