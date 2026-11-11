// Thin client for the FastAPI backend (same origin on Vercel, proxied in dev).
const BASE = import.meta.env.VITE_API_BASE || "/api";

async function request(path, { token, method = "GET", body } = {}) {
  const res = await fetch(`${BASE}${path}`, {
    method,
    headers: {
      "Content-Type": "application/json",
      ...(token ? { "X-Tenant-Token": token } : {}),
    },
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      detail = (await res.json()).detail || detail;
    } catch {
      /* not JSON */
    }
    const err = new Error(detail);
    err.status = res.status;
    throw err;
  }
  return res.json();
}

export const api = {
  health: () => request("/health"),
  stats: () => request("/stats"),
  tenants: () => request("/tenants"),
  documents: (token) => request("/documents", { token }),
  page: (token, docId, page) => request(`/documents/${encodeURIComponent(docId)}/pages/${page}`, { token }),
  ask: (token, question, config) => request("/ask", { token, method: "POST", body: { question, config } }),
  evaluation: () => request("/eval"),
  probe: (token) => request("/security/probe", { token }),
};
