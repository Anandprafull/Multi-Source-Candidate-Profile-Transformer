"use client";

import { useEffect, useMemo, useState } from "react";
import Dropzone from "@/components/Dropzone";
import ProfileCard from "@/components/ProfileCard";
import { SourceChip, Section } from "@/components/ui";
import { getDefaultConfig, getHealth, runPipeline } from "@/lib/api";

const SHORTLIST_CONFIG = {
  name: "recruiter_shortlist",
  description: "Trimmed view: renamed fields, no confidence, omit missing.",
  include_confidence: false,
  on_missing: "omit",
  fields: [
    { path: "name", from: "full_name", type: "string", required: true },
    { path: "title", from: "headline", type: "string" },
    { path: "contact_email", from: "emails[0]", type: "string" },
    { path: "contact_phone", from: "phones[0]", type: "string", normalize: "phone" },
    { path: "country", from: "location.country", type: "string", normalize: "country" },
    { path: "github", from: "links.github", type: "string" },
    { path: "top_skills", from: "skills[].name", type: "array" },
    { path: "current_company", from: "experience[0].company", type: "string" },
  ],
};

export default function Home() {
  const [files, setFiles] = useState([]);
  const [githubUsername, setGithubUsername] = useState("");
  const [linkedinJson, setLinkedinJson] = useState("");
  const [notesText, setNotesText] = useState("");
  const [configText, setConfigText] = useState("");
  const [linkedinUrl, setLinkedinUrl] = useState("");
  const [accessLevel, setAccessLevel] = useState("recruiter");
  const [showLinkedin, setShowLinkedin] = useState(false);
  const [showNotes, setShowNotes] = useState(false);

  const [health, setHealth] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState(null);
  const [tab, setTab] = useState("cards");

  useEffect(() => {
    getDefaultConfig()
      .then((cfg) => setConfigText(JSON.stringify(cfg, null, 2)))
      .catch(() => setConfigText(""));
    getHealth().then(setHealth).catch(() => setHealth({ status: "down" }));
  }, []);

  const configError = useMemo(() => {
    if (!configText.trim()) return "";
    try {
      const parsed = JSON.parse(configText);
      if (!parsed.fields || !Array.isArray(parsed.fields))
        return "Config must have a 'fields' array.";
      return "";
    } catch (e) {
      return `Invalid JSON: ${e.message}`;
    }
  }, [configText]);

  const hasInput =
    files.length > 0 ||
    githubUsername.trim() ||
    linkedinJson.trim() ||
    linkedinUrl.trim() ||
    notesText.trim();

  async function onRun() {
    setError("");
    setLoading(true);
    setResult(null);
    try {
      const data = await runPipeline({
        files,
        githubUsername: githubUsername.trim(),
        linkedinJson: linkedinJson.trim(),
        linkedinUrl: linkedinUrl.trim(),
        notesText: notesText.trim(),
        config: configText.trim(),
        accessLevel,
      });
      setResult(data);
      setTab("cards");
    } catch (e) {
      setError(e.message || "Run failed");
    } finally {
      setLoading(false);
    }
  }

  return (
    <main className="mx-auto max-w-7xl px-4 py-8 lg:px-8">
      <header className="mb-8 flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <div className="mb-1 flex items-center gap-2">
            <span className="inline-block h-2.5 w-2.5 rounded-sm bg-brand-500" />
            <span className="text-xs font-semibold uppercase tracking-[0.2em] text-brand-400">
              Eightfold Consolidated
            </span>
          </div>
          <h1 className="text-2xl font-bold text-white sm:text-3xl">
            Candidate Profile Unifier & Merger
          </h1>
          <p className="mt-1 max-w-2xl text-sm text-slate-400">
            Ingest structured & unstructured files (CSVs, ATS JSON, GitHub, LinkedIn ZIP/JSON, PDF/DOCX resumes, notes).
            Aggregates identity, runs cross-source validations, and generates a unified canonical candidate profile.
          </p>
        </div>
        <div className="flex items-center gap-2 text-xs">
          <span
            className={`chip ${
              health?.status === "ok"
                ? "border-accent-500/40 text-accent-400"
                : "border-rose-500/40 text-rose-400"
            }`}
          >
            API {health ? (health.status === "ok" ? "online" : "down") : "…"}
          </span>
          <span
            className={`chip ${
              health?.llm_enabled ? "border-accent-500/40 text-accent-400" : ""
            }`}
            title="Gemini is used for resume/notes free-text extraction"
          >
            LLM {health?.llm_enabled ? "on" : "off"}
          </span>
        </div>
      </header>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-[400px_1fr]">
        <div className="space-y-5">
          <div className="card p-5">
            <Section title="Sources">
              <Dropzone files={files} onChange={setFiles} />
            </Section>

            <div className="mt-4">
              <label className="label">GitHub username</label>
              <input
                className="input mt-1"
                placeholder="e.g. octocat"
                value={githubUsername}
                onChange={(e) => setGithubUsername(e.target.value)}
              />
            </div>

            <div className="mt-4 grid grid-cols-2 gap-3">
              <div>
                <label className="label">LinkedIn profile URL</label>
                <input
                  className="input mt-1"
                  placeholder="https://www.linkedin.com/in/…"
                  value={linkedinUrl}
                  onChange={(e) => setLinkedinUrl(e.target.value)}
                />
              </div>
              <div>
                <label className="label">Access level</label>
                <select
                  className="input mt-1"
                  value={accessLevel}
                  onChange={(e) => setAccessLevel(e.target.value)}
                >
                  <option value="recruiter">recruiter</option>
                  <option value="recruiter_lead">recruiter_lead</option>
                  <option value="admin">admin (provenance)</option>
                </select>
              </div>
            </div>

            <div className="mt-4 space-y-2">
              <button
                className="text-xs font-medium text-brand-400 hover:underline"
                onClick={() => setShowLinkedin((v) => !v)}
              >
                {showLinkedin ? "−" : "+"} Paste LinkedIn JSON export
              </button>
              {showLinkedin && (
                <textarea
                  className="input scroll-thin h-28 font-mono text-xs"
                  placeholder='{"firstName": "...", "experiences": [...]}'
                  value={linkedinJson}
                  onChange={(e) => setLinkedinJson(e.target.value)}
                />
              )}
              <button
                className="block text-xs font-medium text-brand-400 hover:underline"
                onClick={() => setShowNotes((v) => !v)}
              >
                {showNotes ? "−" : "+"} Paste recruiter notes (LLM)
              </button>
              {showNotes && (
                <textarea
                  className="input scroll-thin h-28 text-xs"
                  placeholder="Free-text notes about the candidate…"
                  value={notesText}
                  onChange={(e) => setNotesText(e.target.value)}
                />
              )}
            </div>
          </div>

          <div className="card p-5">
            <Section
              title="Output config"
              right={
                <div className="flex gap-2">
                  <button
                    className="text-[11px] text-slate-400 hover:text-brand-400"
                    onClick={() =>
                      getDefaultConfig().then((c) =>
                        setConfigText(JSON.stringify(c, null, 2))
                      )
                    }
                  >
                    default
                  </button>
                  <button
                    className="text-[11px] text-slate-400 hover:text-brand-400"
                    onClick={() =>
                      setConfigText(JSON.stringify(SHORTLIST_CONFIG, null, 2))
                    }
                  >
                    shortlist
                  </button>
                </div>
              }
            >
              <textarea
                className="input scroll-thin h-64 font-mono text-xs"
                spellCheck={false}
                value={configText}
                onChange={(e) => setConfigText(e.target.value)}
              />
              {configError ? (
                <p className="mt-1.5 text-xs text-rose-400">{configError}</p>
              ) : (
                <p className="mt-1.5 text-xs text-slate-500">
                  Edit field subset, renames (<code>from</code>), normalize, and <code>on_missing</code> policy.
                </p>
              )}
            </Section>
          </div>

          <button
            className="btn-primary w-full py-3 text-base"
            disabled={!hasInput || !!configError || loading}
            onClick={onRun}
          >
            {loading ? (
              <>
                <span className="h-4 w-4 animate-spin rounded-full border-2 border-white/40 border-t-white" />
                Merging…
              </>
            ) : (
              "Run merge"
            )}
          </button>
        </div>

        <div className="min-w-0 space-y-5">
          {error && (
            <div className="card border-rose-500/40 bg-rose-500/5 p-4 text-sm text-rose-300">
              <span className="font-semibold">Error:</span> {error}
            </div>
          )}

          {!result && !error && (
            <div className="card flex h-full min-h-[400px] flex-col items-center justify-center p-10 text-center">
              <div className="text-5xl opacity-40">🧬</div>
              <p className="mt-4 max-w-sm text-sm text-slate-400">
                Results appear here. Each candidate becomes one merged profile with per-field provenance, confidence, and a config-projected JSON view.
              </p>
            </div>
          )}

          {result && (
            <>
              <div className="card p-4">
                <div className="flex flex-wrap items-center gap-x-6 gap-y-2">
                  <Stat label="Candidates" value={result.candidate_count} />
                  <Stat label="Sources" value={result.sources?.length ?? 0} />
                  <Stat
                    label="Validated"
                    value={`${(result.validations || []).filter((v) => v.ok).length}/${
                      result.validations?.length ?? 0
                    }`}
                  />
                  <Stat label="LLM" value={result.llm_enabled ? "on" : "off"} />
                  <div className="ml-auto flex gap-2">
                    <TabButton active={tab === "cards"} onClick={() => setTab("cards")}>
                      Cards
                    </TabButton>
                    <TabButton active={tab === "raw"} onClick={() => setTab("raw")}>
                      Raw JSON
                    </TabButton>
                  </div>
                </div>

                {result.warnings?.length > 0 && (
                  <ul className="mt-3 space-y-1 text-xs text-amber-400/90">
                    {result.warnings.map((w, i) => (
                      <li key={i}>⚠ {w}</li>
                    ))}
                  </ul>
                )}
              </div>

              {result.sources?.length > 0 && (
                <Section title="Source status">
                  <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                    {result.sources.map((s, i) => (
                      <SourceChip key={i} source={s} />
                    ))}
                  </div>
                </Section>
              )}

              {tab === "cards" ? (
                result.candidate_count === 0 ? (
                  <div className="card p-6 text-sm text-slate-400">
                    No candidates were built. Check the source statuses above.
                  </div>
                ) : (
                  <div className="space-y-5">
                    {result.canonical.map((c, i) => (
                      <ProfileCard
                        key={c.candidate_id || i}
                        canonical={c}
                        profile={result.profiles[i]}
                      />
                    ))}
                  </div>
                )
              ) : (
                <pre className="scroll-thin card max-h-[70vh] overflow-auto p-4 text-xs text-slate-300">
                  {JSON.stringify(result.profiles, null, 2)}
                </pre>
              )}
            </>
          )}
        </div>
      </div>

      <footer className="mt-12 border-t border-white/5 pt-4 text-center text-xs text-slate-600">
        Deterministic merge engine · LLM confined to free-text extraction
      </footer>
    </main>
  );
}

function Stat({ label, value }) {
  return (
    <div>
      <div className="label">{label}</div>
      <div className="text-lg font-semibold text-white">{value}</div>
    </div>
  );
}

function TabButton({ active, onClick, children }) {
  return (
    <button
      onClick={onClick}
      className={`rounded-lg px-3 py-1.5 text-xs font-semibold transition ${
        active ? "bg-brand-500 text-white" : "bg-ink-800 text-slate-400 hover:text-slate-200"
      }`}
    >
      {children}
    </button>
  );
}
