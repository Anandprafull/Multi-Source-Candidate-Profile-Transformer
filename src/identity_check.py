import re

def check_plausibility(normalized_records: list[dict]) -> dict:
    """
    Lightweight, conservative cross-source plausibility check.
    Goal: catch obvious mismatches, not silently fix or guess.
    Never halts the pipeline — stamps the output instead.

    Returns:
      { "plausible": bool, "flags": [...], "action": "proceed" | "review_required" }
    """
    flags = []

    if _emails_conflict(normalized_records):
        flags.append("EMAIL_MISMATCH_ACROSS_SOURCES")
    if _names_clearly_different(normalized_records):
        flags.append("NAME_MISMATCH_ACROSS_SOURCES")
    if _locations_implausible(normalized_records):
        flags.append("LOCATION_MISMATCH_ACROSS_SOURCES")

    hard_flags = {"EMAIL_MISMATCH_ACROSS_SOURCES", "NAME_MISMATCH_ACROSS_SOURCES"}
    action = "review_required" if any(f in hard_flags for f in flags) else "proceed"

    return {
        "plausible": len(flags) == 0,
        "flags": flags,
        "action": action,
    }


def _emails_conflict(records: list[dict]) -> bool:
    """
    True if 2+ sources have emails and NONE of them share any common email.
    Missing email in a source = not a conflict (just absent data).
    """
    email_sets = []
    for r in records:
        emails = r.get("emails") or []
        if emails:
            email_sets.append(set(e.lower() for e in emails if e))

    if len(email_sets) < 2:
        return False

    # Check if any two email-bearing sources share at least one common email
    for i in range(len(email_sets)):
        for j in range(i + 1, len(email_sets)):
            if email_sets[i] & email_sets[j]:
                return False

    return True  # No overlap found across all email-bearing sources


def _normalize_name_for_compare(name: str) -> str:
    """Lowercase, strip titles, strip punctuation, sort tokens for order-independence."""
    name = name.lower().strip()
    prefixes = {"mr", "mrs", "ms", "dr", "prof", "sir", "jr", "sr", "ii", "iii"}
    tokens = [t for t in re.split(r"[\s\.\-]+", name) if t and t not in prefixes]
    return " ".join(sorted(tokens))


def _names_clearly_different(records: list[dict]) -> bool:
    """
    True if 2+ sources have names and the edit-distance between ALL pairs is
    above a 'clearly different person' threshold.
    """
    names = [r.get("full_name") for r in records if r.get("full_name")]
    if len(names) < 2:
        return False

    normalized = [_normalize_name_for_compare(n) for n in names]

    for i in range(len(normalized)):
        for j in range(i + 1, len(normalized)):
            tokens_i = set(normalized[i].split())
            tokens_j = set(normalized[j].split())
            if tokens_i & tokens_j:
                continue
            if _edit_distance_ratio(normalized[i], normalized[j]) < 0.35:
                return True

    return False


def _edit_distance_ratio(a: str, b: str) -> float:
    """Simple similarity ratio via Levenshtein."""
    dist = _levenshtein(a, b)
    max_len = max(len(a), len(b), 1)
    return 1.0 - (dist / max_len)


def _levenshtein(s1: str, s2: str) -> int:
    if s1 == s2:
        return 0
    if len(s1) == 0:
        return len(s2)
    if len(s2) == 0:
        return len(s1)
    prev = list(range(len(s2) + 1))
    for i, c1 in enumerate(s1):
        curr = [i + 1]
        for j, c2 in enumerate(s2):
            curr.append(min(
                prev[j + 1] + 1,
                curr[j] + 1,
                prev[j] + (0 if c1 == c2 else 1),
            ))
        prev = curr
    return prev[-1]


def _locations_implausible(records: list[dict]) -> bool:
    """
    Soft flag: True if 2+ sources have explicit, non-None country codes
    that are all different (no overlap at all).
    Reads both flat dot-notation fields (location.country) and nested dicts.
    """
    countries = []
    for r in records:
        # Flat dot-notation key (how RawRecord.fields stores it after extraction)
        country = r.get("location.country")
        if not country:
            # Nested dict fallback (canonical profile after merge uses nested Location)
            loc = r.get("location") or {}
            country = loc.get("country") if isinstance(loc, dict) else None
        if country:
            countries.append(str(country).upper())

    if len(countries) < 2:
        return False

    return len(set(countries)) == len(countries) and len(countries) >= 2
