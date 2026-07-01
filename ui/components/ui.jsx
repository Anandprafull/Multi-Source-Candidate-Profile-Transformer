"use client";

export function ConfidenceBar({ value, className = "" }) {
  const pct = Math.round((value ?? 0) * 100);
  const tone =
    pct >= 80 ? "bg-accent-500" : pct >= 55 ? "bg-brand-500" : "bg-amber-500";
  return (
    <div className={`flex items-center gap-2 ${className}`}>
      <div className="h-1.5 w-full overflow-hidden rounded-full bg-ink-700">
        <div className={`h-full rounded-full ${tone}`} style={{ width: `${pct}%` }} />
      </div>
      <span className="w-9 shrink-0 text-right text-xs tabular-nums text-slate-400">
        {pct}%
      </span>
    </div>
  );
}

const STATUS_TONE = {
  ok: "border-accent-500/40 bg-accent-500/10 text-accent-400",
  empty: "border-amber-500/40 bg-amber-500/10 text-amber-400",
  skipped: "border-amber-500/40 bg-amber-500/10 text-amber-400",
  failed: "border-rose-500/40 bg-rose-500/10 text-rose-400",
  rejected: "border-rose-500/40 bg-rose-500/10 text-rose-400",
};

export function SourceChip({ source }) {
  const tone = STATUS_TONE[source.status] || "border-white/10 bg-ink-800 text-slate-300";
  return (
    <div className={`rounded-xl border px-3 py-2 text-xs ${tone}`}>
      <div className="flex items-center justify-between gap-3">
        <span className="font-semibold truncate">{source.source}</span>
        <span className="uppercase tracking-wide opacity-80">{source.status}</span>
      </div>
      <div className="mt-0.5 opacity-70">
        {source.type}
        {typeof source.records === "number" ? ` · ${source.records} record(s)` : ""}
      </div>
      {source.warnings?.length > 0 && (
        <ul className="mt-1 list-disc space-y-0.5 pl-4 opacity-80">
          {source.warnings.slice(0, 4).map((w, i) => (
            <li key={i}>{w}</li>
          ))}
        </ul>
      )}
    </div>
  );
}

export function Section({ title, children, right }) {
  return (
    <div>
      <div className="mb-2 flex items-center justify-between">
        <h3 className="label">{title}</h3>
        {right}
      </div>
      {children}
    </div>
  );
}
