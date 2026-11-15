import { useState } from "react";
import { CheckCircle2, Lock, Play, ShieldCheck, XCircle } from "lucide-react";
import { api } from "../api.js";

const POLICY = [
  ["c", "-- every request runs inside one transaction"],
  ["k", "SET LOCAL ROLE findoc_app;   -- no BYPASSRLS"],
  ["k", "SELECT set_config('app.tenant_id', $1, true);"],
  ["", ""],
  ["k", "CREATE POLICY tenant_chunks ON chunks FOR SELECT TO findoc_app"],
  ["", "  USING (EXISTS (SELECT 1 FROM document_grants g"],
  ["", "                 WHERE g.doc_id = chunks.doc_id"],
  ["", "                   AND g.tenant_id = current_setting('app.tenant_id', true)));"],
  ["", ""],
  ["c", "-- tenant not set → NULL → zero rows (fails closed)"],
];

export default function Security({ tenants, tenant, onTenant, health }) {
  const [result, setResult] = useState(null);
  const [busy, setBusy] = useState(false);

  const run = async () => {
    if (!tenant) return;
    setBusy(true);
    try {
      setResult(await api.probe(tenant.token));
    } catch (e) {
      setResult({ error: e.message });
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="page fade-in">
      <span className="eyebrow">Access control</span>
      <h1 style={{ fontSize: 40, marginTop: 10 }}>
        Out-of-scope chunks <em>can never be retrieved.</em>
      </h1>
      <p className="lede" style={{ marginTop: 12 }}>
        Tenant scope is not a filter applied after search. PostgreSQL row-level security removes rows inside the vector and full-text
        queries themselves, so the reranker, the LLM and the cache only ever see permitted chunks.
      </p>

      <div className="grid-3" style={{ marginTop: 26 }}>
        {tenants.map((t) => (
          <button key={t.id} className={`tenant-card ${tenant?.id === t.id ? "active" : ""}`} style={{ textAlign: "left" }} onClick={() => { onTenant(t.id); setResult(null); }}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
              <h3>{t.name}</h3>
              {tenant?.id === t.id && <span className="chip gold">current</span>}
            </div>
            <p className="muted" style={{ margin: "4px 0 12px", fontSize: 13 }}>
              {t.role}
            </p>
            <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
              {t.companies.map((c) => (
                <span key={c} className="chip">
                  {c}
                </span>
              ))}
            </div>
          </button>
        ))}
      </div>

      <div className="grid-2" style={{ marginTop: 18 }}>
        <div className="card card-pad">
          <div className="card-head">
            <div>
              <h3>Live isolation probe</h3>
              <p>
                Searches for a company this tenant was never granted and counts what comes back · {health?.mode === "postgres" ? "PostgreSQL RLS" : "sample store"}
              </p>
            </div>
            <button className="btn" onClick={run} disabled={busy || !tenant}>
              <Play size={14} /> {busy ? "Running…" : `Run as ${tenant?.name ?? "…"}`}
            </button>
          </div>
          {!result && <p className="muted">Pick a tenant above and run the probe.</p>}
          {result?.error && <p style={{ color: "var(--red)" }}>{result.error}</p>}
          {result && !result.error && (
            <div className="fade-in">
              <Check ok text={<>Visible chunks: <b>{result.visible_chunks}</b> of {result.total_chunks} in the corpus</>} />
              <Check ok text={<>Granted: {result.granted_companies.join(", ")}</>} />
              {result.probe ? (
                <>
                  <Check ok text={<>Probe query: <code>{result.probe.query}</code></>} />
                  <Check
                    ok={result.probe.passed}
                    text={
                      <>
                        Chunks from <b>{result.probe.target_company}</b> returned: <b>{result.probe.out_of_scope_returned}</b>
                        {result.probe.passed ? " — isolation holds" : " — LEAK"}
                      </>
                    }
                  />
                </>
              ) : (
                <Check ok text="This tenant is granted every company, so there is nothing out of scope to probe." />
              )}
            </div>
          )}
        </div>
        <div className="card card-pad">
          <div className="card-head">
            <div>
              <h3>Policy</h3>
              <p>ingestion/sql/schema.sql</p>
            </div>
            <Lock size={18} color="var(--gold)" />
          </div>
          <pre className="codeblock">
            {POLICY.map(([cls, line], i) => (
              <span key={i}>
                <span className={cls}>{line}</span>
                {"\n"}
              </span>
            ))}
          </pre>
        </div>
      </div>

      <div className="card card-pad" style={{ marginTop: 18 }}>
        <h3 style={{ marginBottom: 6 }}>
          <ShieldCheck size={17} style={{ verticalAlign: -3, color: "var(--green)" }} /> Guarantees
        </h3>
        <Check ok text="Tenant tokens are HMAC-signed; a tenant id sent in plain text is rejected with 401." />
        <Check ok text="Retrieval, page viewer and library queries all run as an unprivileged role inside the same RLS policies." />
        <Check ok text="A request that forgets to set its tenant sees zero rows, because current_setting returns NULL." />
        <Check ok text="The result cache is keyed by tenant, and the reranker only receives chunks that RLS already returned." />
        <Check ok text="Out-of-scope pages return the same 404 as missing pages, so document existence does not leak." />
      </div>
    </div>
  );
}

function Check({ ok = true, text }) {
  return (
    <div className="check">
      {ok ? <CheckCircle2 size={16} className="ok" /> : <XCircle size={16} className="bad" />}
      <span>{text}</span>
    </div>
  );
}
