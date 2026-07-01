export const API_BASE =
  process.env.NEXT_PUBLIC_API_BASE || "http://localhost:8000";

export async function getHealth() {
  const res = await fetch(`${API_BASE}/health`, { cache: "no-store" }).catch(() => ({ ok: false }));
  if (!res.ok) throw new Error("health check failed");
  return res.json();
}

export async function getDefaultConfig() {
  const res = await fetch(`${API_BASE}/config/default`, { cache: "no-store" });
  if (!res.ok) throw new Error("could not load default config");
  return res.json();
}

export async function runPipeline({
  files,
  githubUsername,
  linkedinJson,
  linkedinUrl,
  notesText,
  config,
  accessLevel = "recruiter",
}) {
  const form = new FormData();
  (files || []).forEach((f) => form.append("files", f, f.name));
  if (githubUsername) form.append("github_username", githubUsername);
  if (linkedinJson) form.append("linkedin_json", linkedinJson);
  if (linkedinUrl) form.append("linkedin_url", linkedinUrl);
  if (notesText) form.append("notes_text", notesText);
  if (config) form.append("config", config);
  form.append("access_level", accessLevel);

  const res = await fetch(`${API_BASE}/run`, { method: "POST", body: form });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(body.detail || `Request failed (${res.status})`);
  }
  return body;
}

