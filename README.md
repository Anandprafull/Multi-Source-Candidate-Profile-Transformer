# Multi-Source Candidate Profile Transformer

A production-grade data pipeline that ingests highly heterogeneous candidate profiles from various sources (ATS exports, raw CSV/TSV data, official LinkedIn ZIP/JSON data, live scraped LinkedIn URLs, GitHub profiles, free-text recruiter notes, and multi-page PDF/DOCX resumes).

The system resolves duplicate identities via an advanced graph-based Union-Find approach, normalizes values deterministically, merges them using priority-weighted confidence layers with full provenance tracking, and projects the unified canonical profile into any custom JSON schema layout.

---

## 1. Architecture Overview

```
Files / GitHub / LinkedIn URL / Notes
        │
        ▼
   [Extractors]  ──────────────────────────────────────────────────────
   csv_extractor │ ats_json_extractor │ linkedin_extractor              │
   resume_extractor (LLM) │ github_extractor │ notes_extractor          │
        │                                                               │
        ▼                                                               │
   [Normalize]  phone → E.164 │ dates → YYYY-MM │ country → ISO-3166    │
        │                                                               │
        ▼                                                               │
   [Resolve]    3-pass DSU entity resolution                            │
                Pass 1: email index matching                            │
                Pass 2: phone fallback (email absent)                   │
                Pass 3: fuzzy name + corroboration (GitHub/LinkedIn     │
                        handle match OR company name overlap)           │
        │                                                               │
        ▼                                                               │
   [Merge]      Priority-weighted field merging                         │
                Skills union with per-source confidence                 │
                Provenance tracking for every field decision            │
        │                                                               │
        ▼                                                               │
   [Identity]   SHA-256 anchoring: email > email+phone > composite      │
   [Plausibility] Cross-source conflict detection                       │
        │                                                               │
        ▼                                                               │
   [Project]    Config-driven field projection & renaming               │
   [Validate]   Schema validation against output config                 │
        │                                                               │
        ▼                                                               │
   [API / CLI]  FastAPI /run  │  python cli.py                          │
        │                                                               │
        ▼                                                               │
   [Next.js UI] Cards + Provenance table + Raw JSON tabs              ──┘

```

### Core Pipeline Design Principles

* **Deterministic Normalization:** If a value fails normalization format verification, the system preserves the raw original payload rather than dropping it (*"Wrong-but-confident is worse than honestly empty"*).
* **Decoupled Configuration & Engine:** The Canonical Profiles are formed fully in memory before any consumer schemas are evaluated. Altering a client's JSON layout template never mandates re-running data extraction or resolution steps.
* **Lossless Storage Architecture:** Defeated validation values from conflicting lower-priority sources are permanently retained in the structural provenance configuration metadata for complete auditing histories.

## Source Types Supported

| Source | Input Type | Notes |
|--------|-----------|-------|
| CSV/TSV | `.csv`, `.tsv` | Fuzzy header mapping via RapidFuzz |
| ATS JSON | `.json` | Schema-agnostic key normalization |
| LinkedIn Export | `.json`, `.zip` | Official export files (ZIP or JSON) |
| LinkedIn URL | Live URL | Scraped via Apify or Proxycurl |
| Resume | `.pdf`, `.docx` | LLM parsing (includes embedded page hyperlink extraction) |
| Recruiter Notes | `.txt`, `.md` | LLM extraction (requires `GEMINI_API_KEY`) |
| GitHub Profile | Username | GitHub profile API + language statistics to skills mapping |


## 2. Project Structure

```
candidate_transformer_final/
├── .env                        # API keys (never commit)
├── cli.py                      # CLI entry point
├── requirements.txt            # Python dependencies
├── configs/
│   ├── default.json            # Default projection config
│   ├── shortlist.json          # Specialized summary layout profile
│   ├── priority_overrides.json # Custom per-field source priority
│   └── field_aliases_override.json # Fuzzy mapping aliases for CSV headers
├── api/
│   └── main.py                 # FastAPI backend
├── src/
│   ├── pipeline.py             # Orchestration (run_pipeline)
│   ├── models.py               # Canonical Pydantic schemas
│   ├── detect.py               # File-type detection
│   ├── normalize.py            # Phone/date/country/skill normalization
│   ├── resolve.py              # 3-pass DSU entity resolution
│   ├── merge.py                # Priority-weighted field merging
│   ├── identity.py             # SHA-256 identity anchoring
│   ├── identity_check.py       # Cross-source plausibility checks
│   ├── decision_log.py         # Detailed validation logging
│   ├── confidence.py           # Integrity health metric evaluation
│   ├── project.py              # Field projection & renaming
│   ├── validate.py             # Output schema validation
│   ├── llm.py                  # Gemini wrapper (resume/notes only)
│   ├── field_mapper.py         # Fuzzy header-to-canonical mapping
│   └── extractors/
│       ├── ats_json_extractor.py
│       ├── csv_extractor.py
│       ├── github_extractor.py
│       ├── linkedin_extractor.py   # JSON export + ZIP + URL resolver
│       ├── notes_extractor.py
│       └── resume_extractor.py     # PDF/DOCX + hyperlink extraction
├── tests/                      # 101 offline pytest tests
├── test_fixtures/              # CSV, JSON, PDF test data
├── data/                       # Real data (gitignored)
└── ui/                         # Next.js frontend
    ├── app/page.jsx
    ├── components/
    │   ├── ProfileCard.jsx
    │   ├── Dropzone.jsx
    │   └── ui.jsx
    └── lib/api.js              # API client (fetch wrapper)

```

---

## 3. Environment Setup

### 3.1 Create and Activate Virtual Environment

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt

```

### 3.2 Backend Configuration (`.env`)

Create an absolute `.env` file in the root project folder directory:

```env
# Required for resume/notes extraction (free-text → structured fields)
GEMINI_API_KEY=AIzaSyYourKeyHere...
GEMINI_MODEL=gemini-2.5-flash

# Required for LinkedIn URL resolution (choose one interface strategy)
APIFY_TOKEN=apify_api_...
APIFY_LINKEDIN_ACTOR=harvestapi~linkedin-profile-scraper
APIFY_URL_FIELD=queries
# OR
PROXYCURL_API_KEY=...

# Optional — raises GitHub API rate limit from 60 to 5000 req/hr
GITHUB_TOKEN=ghp_...

```

### 3.3 Frontend UI Configuration (`ui/.env.local`)

Create an environment file variable inside the `ui/` subdirectory:

```env
NEXT_PUBLIC_API_BASE=http://localhost:8000

```

---

## 4. Component Testing Guide

### 4.1 Unit & Integration Tests (Offline)

Run the offline validation testing infrastructure suite (101 individual validation states completely mocked, requiring no active network connections or functional API keys):

```powershell
$env:PYTHONPATH="."
.venv\Scripts\pytest tests\ -v

```

| Test Verification Module | Core Coverage Target Logic |
| --- | --- |
| `test_edge_cases.py` | Truncated PDFs, null handling, missing fields, CSV shape generalization |
| `test_field_mapper.py` | Alias matching, fuzzy header normalization, dot-notation |
| `test_identity.py` | SHA-256 anchoring, email/phone methods, plausibility flags |
| `test_merge.py` | Conflict resolution, skill union matrices, provenance tracking |
| `test_normalize.py` | Phone E.164 conversion, date templates, ISO-3166-alpha2 country tags |
| `test_pipeline.py` | Source data routing, role security access rules, and validation runs |
| `test_project.py` | Structural array flattening mapping rules and on_missing triggers |
| `test_resolve.py` | 3-Pass Union-Find graphs, multiplex identity email protections |

### 4.2 GitHub Extractor Live Test

```powershell
$env:PYTHONPATH="."
.venv\Scripts:python -c "
from dotenv import load_dotenv; load_dotenv()
from src.extractors.github_extractor import extract
import json
recs = extract('Anandprafull')
print(json.dumps(recs[0].fields, indent=2, default=str))
"

```

* **Execution Path Details:** Pulls public data variants, compiles individual language repository allocation weight values into canonical skill elements, and provisions a caching repository directory structure under `.github_cache/`.

### 4.3 LinkedIn URL Extractor Live Test

```powershell
$env:PYTHONPATH="."
.venv\Scripts:python -c "
from dotenv import load_dotenv; load_dotenv()
from src.extractors.linkedin_extractor import extract_from_url
import json
recs = extract_from_url('https://www.linkedin.com/in/prafull-anand/')
print(json.dumps(recs[0].fields, indent=2, default=str))
"

```

* **Execution Path Details:** Routes requests directly to Proxycurl API endpoints if token parameters exist, otherwise provisions automated tasks targeting Apify actors. If no valid credentials match, it logs warnings gracefully without breaking execution pipelines.

For executing a standard static file ingestion mapping verification without cloud tokens:

```powershell
.venv\Scripts\python -c "
from src.extractors.linkedin_extractor import extract
print(extract('test_fixtures/linkedin_grace.json')[0].fields)
"

```

### 4.4 Resume Extractor (LLM) Test

```powershell
$env:PYTHONPATH="."
.venv\Scripts:python -c "
from dotenv import load_dotenv; load_dotenv()
from src.extractors.resume_extractor import extract
import json
recs = extract('data/Prafull_Resume.pdf')
print(json.dumps(recs[0].fields, indent=2, default=str) if recs else 'Check API Key')
"

```

* **Execution Path Details:** Invokes structural scanning using `pdfplumber` to explicitly catch coordinate arrays containing hyperlink annotations (e.g., matching underlying profile URIs hidden behind display text strings like *"My Portfolio"*). Text vectors are then piped directly to zero-temperature Gemini API models.

### 4.5 Full Pipeline End-to-End Test

```powershell
# Ingest entire directory contents using structural defaults
.venv\Scripts\python cli.py --inputs test_fixtures/ --config configs/default.json

# Process real local structural documents through external live connections
.venv\Scripts\python cli.py `
  --inputs data/Prafull_Resume.pdf `
  --github Anandprafull `
  --linkedin-url "https://www.linkedin.com/in/prafull-anand/" `
  --access-level admin `
  --config configs/default.json

```

---

## 5. Backend API Server

### 5.1 Running the Server

```powershell
.venv\Scripts\uvicorn api.main:app --reload --port 8000

```

* **Status Health Check:** `curl http://localhost:8000/health`
* **Interactive OpenAPI Document Map:** `http://localhost:8000/docs`

### 5.2 API Endpoints

#### `POST /run` (multipart/form-data)

Main processing orchestrator ingestion router.

| Parameter Key Field | Primitive Structural Target | Functional Operations Description |
| --- | --- | --- |
| `files` | Multiple Binary Array Streams | Document array matching `.csv`, `.json`, `.pdf`, `.zip` formats. |
| `github_username` | String Attribute | A specific account username search lookup value. |
| `linkedin_url` | String Attribute | Active cloud profile web search reference link. |
| `linkedin_json` | String Block Text | Text block containing clipboard-copied LinkedIn export code contents. |
| `notes_text` | String Block Text | Custom recruiter documentation and observational summaries. |
| `config` | String JSON Serialization | Runtime object payload format transformation rules template override. |
| `access_level` | String Attribute Enum | Access authorization parameters: `recruiter`, `recruiter_lead`, `admin`. |

```bash
# Fast sanity verification test matching local connections
curl -X POST http://localhost:8000/run -F "github_username=Anandprafull" -F "access_level=admin"

```

### 5.3 CORS & Access Control Role Configuration

* Cross-Origin Resource Sharing is set wide-open (`*`) by default, and configurable using `CORS_ALLOW_ORIGINS`.
* `access_level` maps runtime payload rendering data limitations to consumer views:
* `recruiter`: Completely strips metadata tracking variables (`_meta`, `provenance`, `decision_log`).
* `recruiter_lead`: Retains metadata metrics block configurations.
* `admin`: Permits open, granular review of debugging histories and validation path records.



---

## 6. Frontend (Next.js UI)

### 6.1 Running the UI

```powershell
cd ui
npm install
npm run dev

```

Open up browser connection frames pointing to `http://localhost:3000`.

### 6.2 Data Flow Mechanics

1. Dashboard modules collect local files, input variables, and role attributes.
2. Form elements compile attributes and pipe a multi-part boundary stream payload down to `POST /run`.
3. The platform constructs and normalizes arrays, rendering unique `ProfileCard` UI layout elements dynamically.
4. Toggling structural audit options requests the UI component engine to present contextual processing details if administrative roles permit viewing.

### 6.3 Known UI Quirks & Resolution Log

* **`c._sources` Field Access Fault:** *Fixed* — Handled fallback validation values safely using `identity_method` interface element badges.
* **`plausibility_flags` Parsing Failure:** *Fixed* — Converted iteration engine models to properly parse and loop over simple list arrays instead of attempting dictionary mapping.
* **Missing Role Context Data Routing:** *Fixed* — Adjusted `runPipeline` code blocks within `ui/lib/api.js` to ensure they append role types securely inside payload objects.

---

## 7. CLI Usage

```powershell
# Review documentation specifications and parameters flags
.venv\Scripts\python cli.py --help

# Process folder contents using specialized template configurations
.venv\Scripts\python cli.py --inputs test_fixtures/ --config configs/shortlist.json --output results.json

# Process candidate files and mask internal data for recruiter profiles
.venv\Scripts\python cli.py --inputs data/ --access-level recruiter

```

---

## 8. Configuration Reference

Dynamic configuration arrays within `configs/default.json` assign fields, target validation formats, and dictate mapping behavior:

```json
{
  "include_confidence": true,
  "include_provenance": false,
  "on_missing": "null",
  "fields": [
    {
      "path": "candidate_id",
      "from": "candidate_id",
      "type": "string",
      "required": true
    },
    {
      "path": "email",
      "from": "emails[0]",
      "type": "string"
    },
    {
      "path": "top_skills",
      "from": "skills[].name",
      "type": "array"
    },
    {
      "path": "current_company",
      "from": "experience[0].company",
      "type": "string"
    }
  ]
}

```

* **`on_missing` Options:**
* `"null"`: Declares matching field layout variables as null if missing.
* `"omit"`: Drops elements from final JSON objects dynamically.
* `"error"`: Rejects structural builds and raises pipeline errors.


* **`from` Expressions:** Dot-path strings matching internal components (`experience[0].company`), extraction fields (`emails[0]`), or array-unrolling queries (`skills[].name`).

### Field-Specific Data Authority Priority

When scalar data parameters disagree across files, the framework processes mapping resolutions according to rules defined in `priority_overrides.json`.

$$skill\_conf = 1 - \prod_{i=1}^{n} (1 - c_i)$$

The baseline priority ranking structure decreases in order of source authority as follows:

> **ATS Exports** $\rightarrow$ **Official LinkedIn Data** $\rightarrow$ **Parsed PDF Resumes** $\rightarrow$ **Live GitHub Profile Details** $\rightarrow$ **Raw Ingested CSV Files** $\rightarrow$ **Recruiter Observation Notes**

