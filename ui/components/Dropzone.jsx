"use client";

import { useRef, useState } from "react";

const ACCEPT = ".csv,.tsv,.json,.pdf,.docx,.doc,.txt,.md,.zip";

export default function Dropzone({ files, onChange }) {
  const inputRef = useRef(null);
  const [dragging, setDragging] = useState(false);

  function addFiles(list) {
    const incoming = Array.from(list || []);
    if (!incoming.length) return;
    const key = (f) => `${f.name}:${f.size}`;
    const seen = new Set(files.map(key));
    const merged = [...files];
    for (const f of incoming) if (!seen.has(key(f))) merged.push(f);
    onChange(merged);
  }

  function removeAt(i) {
    onChange(files.filter((_, idx) => idx !== i));
  }

  return (
    <div>
      <div
        role="button"
        tabIndex={0}
        onClick={() => inputRef.current?.click()}
        onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && inputRef.current?.click()}
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDragging(false);
          addFiles(e.dataTransfer.files);
        }}
        className={`flex cursor-pointer flex-col items-center justify-center rounded-2xl border-2 border-dashed px-4 py-8 text-center transition ${
          dragging
            ? "border-brand-400 bg-brand-500/10"
            : "border-white/15 bg-ink-900/50 hover:border-brand-400/60 hover:bg-ink-800/60"
        }`}
      >
        <div className="text-3xl">📂</div>
        <p className="mt-2 text-sm font-medium text-slate-200">
          Drop files or <span className="text-brand-400">browse</span>
        </p>
        <p className="mt-1 text-xs text-slate-500">
          CSV · ATS JSON · LinkedIn ZIP/JSON · PDF/DOCX Resumes · TXT/MD Notes
        </p>
        <input
          ref={inputRef}
          type="file"
          multiple
          accept={ACCEPT}
          className="hidden"
          onChange={(e) => {
            addFiles(e.target.files);
            e.target.value = "";
          }}
        />
      </div>

      {files.length > 0 && (
        <ul className="mt-3 space-y-1.5">
          {files.map((f, i) => (
            <li
              key={`${f.name}-${i}`}
              className="flex items-center justify-between rounded-lg border border-white/5 bg-ink-800/60 px-3 py-1.5 text-xs"
            >
              <span className="truncate text-slate-300">{f.name}</span>
              <span className="ml-2 flex items-center gap-2 shrink-0 text-slate-500">
                {(f.size / 1024).toFixed(1)} KB
                <button
                  onClick={(e) => {
                    e.stopPropagation();
                    removeAt(i);
                  }}
                  className="rounded px-1 text-slate-400 hover:bg-rose-500/20 hover:text-rose-300"
                  aria-label={`Remove ${f.name}`}
                >
                  ✕
                </button>
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
