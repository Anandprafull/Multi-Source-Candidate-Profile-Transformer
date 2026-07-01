"use client";

import { useMemo, useState } from "react";
import { ConfidenceBar } from "./ui";

function Field({ label, children }) {
  if (children === null || children === undefined || children === "") return null;
  return (
    <div>
      <div className="label mb-0.5">{label}</div>
      <div className="text-sm text-slate-200">{children}</div>
    </div>
  );
}

function ProvenanceTable({ provenance }) {
  const grouped = useMemo(() => {
    const g = {};
    for (const p of provenance || []) {
      (g[p.field] ||= []).push(p);
    }
    return g;
  }, [provenance]);

  const fields = Object.keys(grouped);
  if (!fields.length) return <p className="text-xs text-slate-500">No provenance recorded.</p>;

  return (
    <div className="space-y-3">
      {fields.map((field) => (
        <div key={field}>
          <div className="mb-1 font-mono text-xs text-brand-400">{field}</div>
          <div className="overflow-hidden rounded-lg border border-white/5">
            <table className="w-full text-xs">
              <tbody>
                {grouped[field].map((p, i) => (
                  <tr
                    key={i}
                    className={`border-b border-white/5 last:border-0 ${
                      p.won ? "bg-accent-500/5" : "opacity-70"
                    }`}
                  >
                    <td className="px-2 py-1 align-top">
                      {p.won ? (
                        <span className="chip border-accent-500/40 text-accent-400">winner</span>
                      ) : (
                        <span className="chip">other</span>
                      )}
                    </td>
                    <td className="px-2 py-1 align-top text-slate-300">
                      {String(p.value ?? "—")}
                    </td>
                    <td className="px-2 py-1 align-top text-slate-500">{p.source}</td>
                    <td className="px-2 py-1 align-top">
                      <span className="font-mono text-[10px] text-slate-400">{p.method}</span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      ))}
    </div>
  );
}

export default function ProfileCard({ canonical, profile }) {
  const [showProvenance, setShowProvenance] = useState(false);
  const [showJson, setShowJson] = useState(false);

  const c = canonical || {};
  const loc = c.location || {};
  const links = c.links || {};
  const locStr = [loc.city, loc.region, loc.country].filter(Boolean).join(", ");
  const skills = c.skills || [];
  const raw = c._raw;

  return (
    <div className="card overflow-hidden">
      <div className="border-b border-white/5 bg-gradient-to-r from-brand-500/10 to-transparent px-5 py-4">
        <div className="flex items-start justify-between gap-4">
          <div>
            <h2 className="text-lg font-semibold text-white">
              {c.full_name || "Unnamed candidate"}
            </h2>
            {c.headline && <p className="text-sm text-slate-400">{c.headline}</p>}
          </div>
          <div className="w-40 shrink-0">
            <div className="label mb-1 text-right">confidence</div>
            <ConfidenceBar value={c.overall_confidence} />
          </div>
        </div>
        <div className="mt-2 flex flex-wrap gap-1.5">
          {c.identity_method && (
            <span className="chip text-[10px] border-brand-500/40 text-brand-400">
              id: {c.identity_method}
            </span>
          )}
          {c.identity_plausibility === "review_required" && (
            <span className="chip text-[10px] border-rose-500/40 text-rose-400">
              ⚠ review required
            </span>
          )}
        </div>
      </div>

      <div className="grid grid-cols-1 gap-4 px-5 py-4 sm:grid-cols-2">
        <Field label="Emails">
          {c.emails?.length ? c.emails.join(", ") : <span className="text-slate-500">—</span>}
        </Field>
        <Field label="Phones">
          {c.phones?.length ? c.phones.join(", ") : <span className="text-slate-500">—</span>}
        </Field>
        <Field label="Location">{locStr || <span className="text-slate-500">—</span>}</Field>
        <Field label="Years experience">{c.years_experience ?? <span className="text-slate-500">—</span>}</Field>
        <div className="sm:col-span-2 flex flex-wrap gap-3 text-sm">
          {links.linkedin && <a className="text-brand-400 hover:underline" href={links.linkedin} target="_blank" rel="noreferrer">LinkedIn ↗</a>}
          {links.github && <a className="text-brand-400 hover:underline" href={links.github} target="_blank" rel="noreferrer">GitHub ↗</a>}
          {links.portfolio && <a className="text-brand-400 hover:underline" href={links.portfolio} target="_blank" rel="noreferrer">Portfolio ↗</a>}
        </div>
      </div>

      {skills.length > 0 && (
        <div className="px-5 pb-4">
          <div className="label mb-1.5">Skills (Taxonomy Normalised)</div>
          <div className="flex flex-wrap gap-1.5">
            {skills.map((s) => (
              <span
                key={s.name}
                className="chip"
                title={`confidence ${(s.confidence * 100).toFixed(0)}% · sources: ${(s.sources || []).join(", ")}`}
              >
                {s.name}
                <span className="ml-1 text-[10px] text-slate-500">
                  {Math.round((s.confidence ?? 0) * 100)}%
                </span>
              </span>
            ))}
          </div>
        </div>
      )}

      {c.experience?.length > 0 && (
        <div className="px-5 pb-4">
          <div className="label mb-1.5">Experience</div>
          <ol className="space-y-2 border-l border-white/10 pl-4">
            {c.experience.map((e, i) => (
              <li key={i} className="relative">
                <span className="absolute -left-[21px] top-1.5 h-2 w-2 rounded-full bg-brand-500" />
                <div className="text-sm font-medium text-slate-200">
                  {e.title || "—"} {e.company ? <span className="text-slate-400">· {e.company}</span> : null}
                </div>
                <div className="text-xs text-slate-500">
                  {[e.start, e.end].filter(Boolean).join(" → ") || ""}
                </div>
                {e.summary && <p className="mt-0.5 text-xs text-slate-400">{e.summary}</p>}
              </li>
            ))}
          </ol>
        </div>
      )}

      {c.education?.length > 0 && (
        <div className="px-5 pb-4">
          <div className="label mb-1.5">Education</div>
          <ul className="space-y-1">
            {c.education.map((e, i) => (
              <li key={i} className="text-sm text-slate-300">
                {e.degree ? `${e.degree}, ` : ""}{e.field ? `${e.field} — ` : ""}
                <span className="text-slate-400">{e.institution || ""}</span>
                {e.end_year ? <span className="text-slate-500"> ({e.end_year})</span> : null}
              </li>
            ))}
          </ul>
        </div>
      )}

      {c.plausibility_flags?.length > 0 && (
        <div className="mx-5 mb-4 rounded-lg border border-rose-500/30 bg-rose-500/5 px-3 py-2 text-xs text-rose-300/90">
          <span className="font-semibold">Plausibility Warnings: </span>
          <ul className="list-disc pl-4 mt-1">
            {c.plausibility_flags.map((flag, i) => (
              <li key={i}>{flag}</li>
            ))}
          </ul>
        </div>
      )}

      {raw && (
        <div className="mx-5 mb-4 rounded-lg border border-amber-500/30 bg-amber-500/5 px-3 py-2 text-xs text-amber-300/90">
          <span className="font-semibold">Unparsed (kept raw): </span>
          {JSON.stringify(raw)}
        </div>
      )}

      <div className="flex flex-wrap gap-2 border-t border-white/5 px-5 py-3">
        <button className="btn-ghost text-xs" onClick={() => setShowProvenance((v) => !v)}>
          {showProvenance ? "Hide" : "Show"} provenance & confidence
        </button>
        <button className="btn-ghost text-xs" onClick={() => setShowJson((v) => !v)}>
          {showJson ? "Hide" : "Show"} projected JSON
        </button>
      </div>

      {showProvenance && (
        <div className="border-t border-white/5 bg-ink-900/40 px-5 py-4">
          <div className="mb-3 max-w-xs">
            <div className="label mb-1">Overall confidence</div>
            <ConfidenceBar value={c.overall_confidence} />
          </div>
          <div className="mb-3 max-w-xs text-xs text-slate-400">
            <div>Identity Anchor Method: <span className="font-mono text-brand-400">{c.identity_method}</span></div>
          </div>
          <ProvenanceTable provenance={c.provenance} />
        </div>
      )}

      {showJson && (
        <pre className="scroll-thin max-h-96 overflow-auto border-t border-white/5 bg-ink-950 px-5 py-4 text-xs text-slate-300">
          {JSON.stringify(profile, null, 2)}
        </pre>
      )}
    </div>
  );
}
