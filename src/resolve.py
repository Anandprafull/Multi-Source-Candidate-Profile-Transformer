from __future__ import annotations
import re
from typing import Any, List, Dict, Set, Tuple
from rapidfuzz import fuzz
from src.models import RawRecord
from src.normalize import clean_company_name

NAME_SPLIT_THRESHOLD = 55       # rapidfuzz score below this -> treat as different people sharing an email
JACCARD_NAME_THRESHOLD = 80     # Jaccard name similarity threshold (0..100)


def _handle(url: Any) -> str | None:
    if not url:
        return None
    return str(url).rstrip("/").split("/")[-1].lower() or None


def _companies(rec: RawRecord) -> set[str]:
    out = set()
    curr = rec.fields.get("current_company")
    if curr:
        c = re.sub(r"[^a-z0-9 ]+", "", str(curr).lower()).strip()
        if c:
            out.add(c)
    for entry in rec.fields.get("experience", []) or []:
        if isinstance(entry, dict) and entry.get("company"):
            c = re.sub(r"[^a-z0-9 ]+", "", str(entry["company"]).lower()).strip()
            if c:
                out.add(c)
    return out


class UnionFind:
    """Path-compressed, union-by-rank DSU."""
    def __init__(self, size: int) -> None:
        self.parent = list(range(size))
        self.rank = [0] * size

    def find(self, i: int) -> int:
        if self.parent[i] == i:
            return i
        self.parent[i] = self.find(self.parent[i])
        return self.parent[i]

    def union(self, i: int, j: int) -> bool:
        root_i = self.find(i)
        root_j = self.find(j)
        if root_i == root_j:
            return False
        if self.rank[root_i] < self.rank[root_j]:
            self.parent[root_i] = root_j
        elif self.rank[root_i] > self.rank[root_j]:
            self.parent[root_j] = root_i
        else:
            self.parent[root_j] = root_i
            self.rank[root_i] += 1
        return True


def _split_on_name_divergence(recs: list[RawRecord]) -> list[list[RawRecord]]:
    """Split records sharing an email if their names diverge sharply."""
    names = [r.fields.get("full_name") for r in recs if r.fields.get("full_name")]
    if len(names) < 2:
        return [recs]

    # Use first record's name as base
    base = names[0]
    diverges = any(fuzz.token_sort_ratio(base, n) < NAME_SPLIT_THRESHOLD for n in names[1:])
    if not diverges:
        return [recs]

    # Group into sub-clusters based on pairwise similarity
    groups: list[list[RawRecord]] = []
    for rec in recs:
        name = rec.fields.get("full_name")
        placed = False
        for g in groups:
            g_name = next((r.fields.get("full_name") for r in g if r.fields.get("full_name")), None)
            if name and g_name and fuzz.token_sort_ratio(name, g_name) >= NAME_SPLIT_THRESHOLD:
                g.append(rec)
                placed = True
                break
        if not placed:
            groups.append([rec])

    return groups


def resolve_entities(records: list[RawRecord]) -> dict[str, list[RawRecord]]:
    """Three-pass entity resolution with a multiplex-email guard."""
    if not records:
        return {}

    n = len(records)
    uf = UnionFind(n)

    # 1. Pre-process emails for multiplex splitting
    email_to_recs: dict[str, list[int]] = {}
    for idx, rec in enumerate(records):
        emails = rec.fields.get("emails") or []
        for email in emails:
            email_clean = email.strip().lower()
            if email_clean:
                email_to_recs.setdefault(email_clean, []).append(idx)

    # For each email, check name divergence. If diverged, apply synthetic emails.
    rec_emails: list[set[str]] = [set() for _ in range(n)]
    for email_val, idxs in email_to_recs.items():
        if len(idxs) < 2:
            for idx in idxs:
                rec_emails[idx].add(email_val)
            continue

        email_recs = [records[idx] for idx in idxs]
        sub_clusters = _split_on_name_divergence(email_recs)

        if len(sub_clusters) > 1:
            # We have a multiplex split
            for i, sub_cluster in enumerate(sub_clusters):
                synthetic_email = f"synth_{email_val}_{i}"
                for r in sub_cluster:
                    r_idx = records.index(r)
                    rec_emails[r_idx].add(synthetic_email)
                    # Mark warning
                    if "shared_email_with_others" not in r.unmapped:
                        r.unmapped["shared_email_with_others"] = []
                    if email_val not in r.unmapped["shared_email_with_others"]:
                        r.unmapped["shared_email_with_others"].append(email_val)
        else:
            for idx in idxs:
                rec_emails[idx].add(email_val)

    # Pass 1: Email Index matching
    email_index: dict[str, int] = {}
    for idx in range(n):
        for email_key in rec_emails[idx]:
            if email_key in email_index:
                uf.union(idx, email_index[email_key])
            else:
                email_index[email_key] = idx

    # Pass 2: Phone Index matching (only when email is absent on either side)
    phone_index: dict[str, int] = {}
    for idx, rec in enumerate(records):
        phones = rec.fields.get("phones") or []
        for p in phones:
            p_clean = p.strip()
            if p_clean:
                if p_clean in phone_index:
                    other_idx = phone_index[p_clean]
                    # Guard: Phone fallback only when email is absent on either side
                    if not rec_emails[idx] or not rec_emails[other_idx]:
                        uf.union(idx, other_idx)
                else:
                    phone_index[p_clean] = idx

    # Pass 3: Fuzzy name match + corroborating signals
    for idx_a in range(n):
        rec_a = records[idx_a]
        name_a = rec_a.fields.get("full_name")
        phones_a = rec_a.fields.get("phones") or []

        for idx_b in range(idx_a + 1, n):
            if uf.find(idx_a) == uf.find(idx_b):
                continue

            rec_b = records[idx_b]
            name_b = rec_b.fields.get("full_name")
            phones_b = rec_b.fields.get("phones") or []

            if not name_a or not name_b:
                continue

            score = fuzz.token_sort_ratio(name_a, name_b)
            if score >= JACCARD_NAME_THRESHOLD:
                # Check for conflicts
                emails_a = rec_emails[idx_a]
                emails_b = rec_emails[idx_b]
                has_conflicting_email = bool(emails_a and emails_b and not (emails_a & emails_b))
                has_conflicting_phone = bool(phones_a and phones_b and not (set(phones_a) & set(phones_b)))

                if not has_conflicting_email and not has_conflicting_phone:
                    gh_a = _handle(rec_a.fields.get("links.github"))
                    gh_b = _handle(rec_b.fields.get("links.github"))
                    li_a = _handle(rec_a.fields.get("links.linkedin"))
                    li_b = _handle(rec_b.fields.get("links.linkedin"))

                    corroborated = False
                    if (gh_a and gh_a == gh_b) or (li_a and li_a == li_b):
                        corroborated = True
                    elif _companies(rec_a) & _companies(rec_b):
                        corroborated = True

                    if corroborated:
                        uf.union(idx_a, idx_b)

    # Group records by root parent
    groups: dict[int, list[RawRecord]] = {}
    for idx in range(n):
        root = uf.find(idx)
        groups.setdefault(root, []).append(records[idx])

    # Convert keys to string ID based on first record's ID
    result_groups: dict[str, list[RawRecord]] = {}
    for root_idx, members in groups.items():
        root_id = records[root_idx].source_id
        # sanitize root_id for file names if used later
        root_id_clean = re.sub(r"[^a-zA-Z0-9_.-]", "_", root_id)
        result_groups[root_id_clean] = members

    return result_groups
