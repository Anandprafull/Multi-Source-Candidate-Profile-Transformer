"""GitHub extractor — real public REST API calls with offline caching.

Calls https://api.github.com/users/{login} and /users/{login}/repos for profile info,
caching responses locally under .github_cache/ to allow offline/snapshot runs.
"""
from __future__ import annotations

import json
import logging
import os
import requests

from src.models import RawRecord
from src.extractors.common import parse_location_blob

logger = logging.getLogger("eightfold.extract.github")

_API = "https://api.github.com"
_TIMEOUT = 10
CACHE_DIR = os.path.normpath(".github_cache")


def _headers() -> dict[str, str]:
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "eightfold-profile-merger",
    }
    token = os.getenv("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def extract(login: str, cache_only: bool = False) -> list[RawRecord]:
    login = (login or "").strip().lstrip("@")
    if not login:
        return []
    if "github.com/" in login:
        login = login.rstrip("/").split("/")[-1]

    login_clean = "".join(c for c in login if c.isalnum() or c in ("-", "_")).lower()
    if not login_clean:
        return []

    # Prepare cache paths
    os.makedirs(CACHE_DIR, exist_ok=True)
    profile_cache_path = os.path.join(CACHE_DIR, f"{login_clean}_profile.json")
    repos_cache_path = os.path.join(CACHE_DIR, f"{login_clean}_repos.json")

    rec = RawRecord(source_type="github", source_id=f"github:{login}")
    user = None
    repos = None

    # Try loading from cache
    if os.path.exists(profile_cache_path):
        try:
            with open(profile_cache_path, "r", encoding="utf-8") as f:
                user = json.load(f)
            logger.info("Loaded GitHub profile for %s from cache", login)
        except Exception as e:
            logger.warning("Failed to load GitHub profile cache for %s: %s", login, e)

    if os.path.exists(repos_cache_path):
        try:
            with open(repos_cache_path, "r", encoding="utf-8") as f:
                repos = json.load(f)
            logger.info("Loaded GitHub repos for %s from cache", login)
        except Exception as e:
            logger.warning("Failed to load GitHub repos cache for %s: %s", login, e)

    # Fetch from live API if cache missing and cache_only is False
    headers = _headers()
    if not user and not cache_only:
        try:
            resp = requests.get(f"{_API}/users/{login}", headers=headers, timeout=_TIMEOUT)
            if resp.status_code == 200:
                user = resp.json()
                try:
                    with open(profile_cache_path, "w", encoding="utf-8") as f:
                        json.dump(user, f, indent=2)
                except Exception as e:
                    logger.warning("Failed to write GitHub profile cache: %s", e)
            elif resp.status_code == 404:
                rec.warnings.append(f"GitHub user '{login}' not found (404)")
            elif resp.status_code == 403:
                rec.warnings.append("GitHub rate limit hit (403) — set GITHUB_TOKEN to raise it")
            else:
                rec.warnings.append(f"GitHub returned HTTP {resp.status_code}")
        except requests.RequestException as exc:
            rec.warnings.append(f"GitHub network error: {type(exc).__name__}")
            logger.warning("GitHub request failed for %s: %s", login, exc)

    if user:
        _apply_user(rec, user, login)

    if not repos and not cache_only and user:
        try:
            resp = requests.get(
                f"{_API}/users/{login}/repos",
                headers=headers,
                params={"per_page": 100, "sort": "pushed"},
                timeout=_TIMEOUT,
            )
            if resp.status_code == 200:
                repos = resp.json()
                try:
                    with open(repos_cache_path, "w", encoding="utf-8") as f:
                        json.dump(repos, f, indent=2)
                except Exception as e:
                    logger.warning("Failed to write GitHub repos cache: %s", e)
        except requests.RequestException as exc:
            rec.warnings.append(f"GitHub repos fetch failed: {type(exc).__name__}")

    if repos:
        _apply_languages(rec, repos)

    return [rec] if rec.fields else []


def _apply_user(rec: RawRecord, user: dict, login: str) -> None:
    rec.source_timestamp = user.get("updated_at")
    if user.get("name"):
        rec.set("full_name", str(user["name"]).strip(), method="direct")
    if user.get("bio"):
        rec.set("headline", str(user["bio"]).strip(), method="direct")
    if user.get("email"):
        rec.set("emails", [str(user["email"]).strip()], method="direct")
    if user.get("location"):
        for k, v in parse_location_blob(user["location"]).items():
            rec.set(k, v, method="direct")
    if user.get("company"):
        rec.set("experience", [{
            "company": str(user["company"]).lstrip("@").strip(),
            "title": None, "start": None, "end": "present", "summary": None,
        }], method="direct")
    rec.set("links.github", user.get("html_url") or f"https://github.com/{login}",
            method="direct")
    blog = user.get("blog")
    if blog:
        url = blog if blog.startswith("http") else f"https://{blog}"
        rec.set("links.portfolio", url, method="direct")


def _apply_languages(rec: RawRecord, repos: list) -> None:
    """Derive skills from the languages of the user's public repos."""
    if not isinstance(repos, list):
        return
    langs: list[str] = []
    seen = set()
    for repo in repos:
        lang = repo.get("language") if isinstance(repo, dict) else None
        if lang and lang.lower() not in seen:
            seen.add(lang.lower())
            langs.append(lang)
    if langs:
        rec.set("skills", langs, method="direct")
