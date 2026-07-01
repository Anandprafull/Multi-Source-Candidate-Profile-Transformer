"""FastAPI backend for candidate profile unifier & merger."""
from __future__ import annotations

import json
import logging
import os
import tempfile

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

from src.pipeline import load_default_config, run_pipeline

logging.basicConfig(level=logging.INFO,
                    format="%(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("eightfold.api")

ALLOWED_EXTENSIONS = {".csv", ".tsv", ".json", ".pdf", ".docx", ".doc", ".txt", ".md", ".zip"}
MAX_FILE_BYTES = 15 * 1024 * 1024        # 15 MB per file
MAX_TOTAL_BYTES = 60 * 1024 * 1024       # 60 MB per request
MAX_FILES = 40

app = FastAPI(title="Candidate Profile Merger API", version="1.0.0")

_origins = os.getenv("CORS_ALLOW_ORIGINS", "*")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"] if _origins.strip() == "*" else
    [o.strip() for o in _origins.split(",") if o.strip()],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _safe_name(name: str) -> str:
    """Strip any path components; keep a clean basename."""
    base = os.path.basename(name or "upload")
    base = base.replace("\\", "_").replace("/", "_")
    return base or "upload"


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "llm_enabled": bool(os.getenv("GEMINI_API_KEY"))}


@app.get("/config/default")
def default_config() -> dict:
    return load_default_config()


@app.post("/run")
async def run(
    files: list[UploadFile] = File(default=[]),
    github_username: str | None = Form(default=None),
    linkedin_json: str | None = Form(default=None),
    linkedin_url: str | None = Form(default=None),
    notes_text: str | None = Form(default=None),
    config: str | None = Form(default=None),
    access_level: str = Form(default="recruiter"),
) -> JSONResponse:
    if config and config.strip():
        try:
            cfg = json.loads(config)
        except json.JSONDecodeError as exc:
            raise HTTPException(status_code=400, detail=f"Invalid config JSON: {exc}")
        if not isinstance(cfg, dict) or "fields" not in cfg:
            raise HTTPException(status_code=400,
                                detail="Config must be an object with a 'fields' array.")
    else:
        cfg = load_default_config()

    if len(files) > MAX_FILES:
        raise HTTPException(status_code=400, detail=f"Too many files (max {MAX_FILES}).")

    has_any_input = bool(files) or (github_username and github_username.strip()) \
        or (linkedin_json and linkedin_json.strip()) \
        or (linkedin_url and linkedin_url.strip()) \
        or (notes_text and notes_text.strip())
    if not has_any_input:
        raise HTTPException(status_code=400,
                             detail="Provide at least one file, a GitHub username, "
                                    "a LinkedIn JSON, or recruiter notes.")

    saved_paths: list[str] = []
    rejected: list[dict] = []
    total = 0

    with tempfile.TemporaryDirectory(prefix="eightfold_run_") as tmpdir:
        for upload in files:
            name = _safe_name(upload.filename)
            ext = os.path.splitext(name)[1].lower()
            if ext not in ALLOWED_EXTENSIONS:
                rejected.append({"source": name, "type": "rejected",
                                 "status": "rejected",
                                 "warnings": [f"unsupported file type: {ext or '(none)'}"]})
                continue

            data = await upload.read()
            if len(data) > MAX_FILE_BYTES:
                rejected.append({"source": name, "type": "rejected",
                                 "status": "rejected",
                                 "warnings": [f"file too large (> {MAX_FILE_BYTES // (1024*1024)} MB)"]})
                continue
            total += len(data)
            if total > MAX_TOTAL_BYTES:
                raise HTTPException(status_code=413, detail="Total upload size too large.")

            dest = os.path.join(tmpdir, name)
            i = 1
            while os.path.exists(dest):
                stem, e = os.path.splitext(name)
                dest = os.path.join(tmpdir, f"{stem}_{i}{e}")
                i += 1
            with open(dest, "wb") as fh:
                fh.write(data)
            saved_paths.append(dest)

        try:
            result = run_pipeline(
                files=saved_paths,
                config=cfg,
                github_username=github_username,
                linkedin_json_text=linkedin_json,
                linkedin_url=linkedin_url,
                notes_text=notes_text,
                access_level=access_level,
            )
        except Exception as exc:
            logger.exception("Pipeline failed")
            raise HTTPException(status_code=500,
                                detail=f"Pipeline error: {type(exc).__name__}: {exc}")

    result["sources"] = rejected + result["sources"]
    return JSONResponse(result)
