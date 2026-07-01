"""Gemini wrapper — the ONLY place an LLM is used.

LLM use is confined to free-text extraction (resumes, recruiter notes).
"""
from __future__ import annotations

import json
import logging
import os
import re
from typing import Any

logger = logging.getLogger("eightfold.llm")

_EXTRACTION_KEYS = (
    "full_name", "emails", "phones", "headline", "current_company",
    "current_title", "location", "skills", "experience", "education",
    "years_experience", "links",
)

_SYSTEM_INSTRUCTION = (
    "You are a strict resume/notes information extractor. You return ONLY a "
    "single JSON object and nothing else. You extract ONLY information that is "
    "explicitly present in the provided text. You NEVER invent, infer, guess, "
    "or fill in plausible values. If a field is not clearly stated in the text, "
    "omit it entirely or set it to null. Do not add commentary."
)


def _build_prompt(text: str, kind: str) -> str:
    schema_hint = {
        "full_name": "string",
        "emails": ["string"],
        "phones": ["string"],
        "headline": "string (current professional title/headline)",
        "current_company": "string",
        "current_title": "string",
        "location": {"city": "string", "region": "string", "country": "string"},
        "years_experience": "number",
        "skills": ["string"],
        "experience": [
            {"company": "string", "title": "string",
             "start": "string", "end": "string", "summary": "string"}
        ],
        "education": [
            {"institution": "string", "degree": "string",
             "field": "string", "end_year": "number or string"}
        ],
        "links": {"linkedin": "string", "github": "string", "portfolio": "string"},
    }
    return (
        f"Extract structured candidate information from the following {kind} text.\n"
        "Return a JSON object with ONLY these keys (omit any you cannot fill from "
        "the text — do NOT guess):\n"
        f"{json.dumps(schema_hint, indent=2)}\n\n"
        "Rules:\n"
        "- Only include a field if it is explicitly supported by the text.\n"
        "- Never fabricate emails, phones, companies, dates, or skills.\n"
        "- Dates may be left as written; they will be normalized downstream.\n"
        "- Output must be valid JSON with no markdown fences or prose.\n\n"
        "TEXT:\n"
        '"""\n'
        f"{text}\n"
        '"""'
    )


def is_configured() -> bool:
    """True if a Gemini API key is present in the environment."""
    return bool(os.getenv("GEMINI_API_KEY"))


def _coerce_json(raw: str) -> dict[str, Any]:
    """Pull the first JSON object out of the model's response, defensively."""
    if not raw:
        return {}
    cleaned = raw.strip()
    cleaned = re.sub(r"^```(?:json)?", "", cleaned).strip()
    cleaned = re.sub(r"```$", "", cleaned).strip()
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", cleaned, re.DOTALL)
        if match:
            try:
                return json.loads(match.group(0))
            except json.JSONDecodeError:
                return {}
    return {}


def _filter_to_schema(data: Any) -> dict[str, Any]:
    """Keep only known keys; drop anything the model hallucinated outside schema."""
    if not isinstance(data, dict):
        return {}
    return {k: v for k, v in data.items() if k in _EXTRACTION_KEYS and v not in (None, "", [], {})}


def extract_from_text(text: str, kind: str = "resume") -> tuple[dict[str, Any], list[str]]:
    """Run Gemini extraction over free text."""
    warnings: list[str] = []
    text = (text or "").strip()
    if not text:
        return {}, ["empty text, nothing to extract"]

    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        from src.heuristics import parse_notes_heuristically, parse_resume_heuristically
        warnings = ["GEMINI_API_KEY not set — using local heuristic parser fallback"]
        if "notes" in kind.lower():
            data = parse_notes_heuristically(text)
        else:
            data = parse_resume_heuristically(text)
        return data, warnings

    model_name = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
    prompt = _build_prompt(text[:24000], kind)

    try:
        raw = _call_gemini(api_key, model_name, prompt)
    except Exception as exc:
        logger.warning("Gemini extraction failed: %s", exc)
        return {}, [f"LLM extraction failed: {type(exc).__name__}"]

    data = _filter_to_schema(_coerce_json(raw))
    if not data:
        warnings.append("LLM returned no usable structured fields")
    return data, warnings


def _call_gemini(api_key: str, model_name: str, prompt: str) -> str:
    """Call Gemini, preferring the supported google-genai SDK with legacy fallback."""
    try:
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=api_key)
        response = client.models.generate_content(
            model=model_name,
            contents=prompt,
            config=types.GenerateContentConfig(
                system_instruction=_SYSTEM_INSTRUCTION,
                temperature=0.0,
                response_mime_type="application/json",
            ),
        )
        return getattr(response, "text", "") or ""
    except ImportError:
        pass

    import google.generativeai as genai

    genai.configure(api_key=api_key)
    model = genai.GenerativeModel(model_name, system_instruction=_SYSTEM_INSTRUCTION)
    response = model.generate_content(
        prompt,
        generation_config={"temperature": 0.0, "response_mime_type": "application/json"},
    )
    return getattr(response, "text", "") or ""
