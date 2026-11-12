import { useEffect, useState } from "react";
import { ArrowRight, Database, FileStack, KeyRound, Lock, Target } from "lucide-react";
import { api } from "../api.js";
import { SAMPLE_QUESTIONS } from "../samples.js";
import QualityBars from "../components/QualityBars.jsx";

const PIPELINE = [
  ["01", "Layout parsing", "Docling + vision model for complex tables"],
  ["02", "Contextual chunks", "Company · year · section · page headers"],
  ["03", "PostgreSQL", "pgvector + full-text + row-level security"],
  ["04", "Hybrid search", "Vector and BM25 fused with RRF"],
  ["05", "Rerank", "Top 20 candidates → best 5"],
  ["06", "Cited answer", "Citation check and faithfulness score"],
];

export default function Overview({ tenant, health, onAsk, navigate }) {
  const [stats, setStats] = useState(null);
  const [evaluation, setEvaluation] = useState(null);

  useEffect(() => {
    api.stats().then(setStats).catch(() => {});
    api.evaluation().then(setEvaluation).catch(() => {});
  }, []);

  const rows = evaluation?.rows || [];
  const best = rows.reduce((a, r) => (!a || r.recall_at_5 > a.recall_at_5 ? r : a), null);
  const base = rows.find((r) => r.config === "bm25") || rows.find((r) => r.config === "vector");
  const lift = best && base ? ((best.recall_at_5 - base.recall_at_5) * 100).toFixed(1) : null;
  const p = health?.providers;
  const granted = new Set(tenant?.companies || []);

  return (
    <div className="page fade-in">
      <section className="hero">
        <div>
          <span className="eyebrow">Document intelligence · financial reports</span>
          <h1 style={{ marginTop: 14 }}>
            Every answer,
            <br />
            <em>traced to the page.</em>
          </h1>
          <p className="lede" style={{ marginTop: 18 }}>
            Ask questions across annual reports and filings. Answers cite the document, page and table row, and the viewer
            highlights the exact region. Retrieval quality is proven with a measured ablation, and tenant isolation is enforced by
            the database itself.
          </p>
          <div className="tags">
            <span className="chip">Layout-aware parsing</span>
            <span className="chip">Hybrid search · RRF</span>
            <span className="chip">Reranking</span>
            <span className="chip">Row-level security</span>
            <span className="chip">{evaluation?.questions ?? "—"}-question golden set</span>
          </div>
          <div className="hero-actions">
            <button className="btn" onClick={() => navigate("workspace")}>
              Open workspace <ArrowRight size={15} />
            </button>
            <button className="btn light" onClick={() => navigate("evaluation")}>
              See the ablation
            </button>
          </div>
        </div>
        <div className="card card-pad">
          <div className="card-head">
            <div>
              <h3>Retrieval quality</h3>
              <p>
                Recall@5 per configuration · {evaluation?.questions ?? "—"} questions · {evaluation?.corpus === "sample" ? "sample corpus" : "full corpus"}
              </p>
            </div>
            <Target size={18} color="var(--gold)" />
          </div>
          <QualityBars evaluation={evaluation} />
        </div>
      </section>

      <section className="kpis">
        <div className="card kpi">
          <div className="label">
            <FileStack size={14} /> Documents indexed
          </div>
          <div className="value">{stats?.documents ?? "—"}</div>
          <div className="sub muted">{stats ? `${stats.companies} companies` : "loading"}</div>
        </div>
        <div className="card kpi">
          <div className="label">
            <Database size={14} /> Contextual chunks
          </div>
          <div className="value">{stats?.chunks ?? "—"}</div>
          <div className="sub muted">{stats ? `${stats.vectors} with vectors` : "loading"}</div>
        </div>
        <div className="card kpi">
          <div className="label">
            <Target size={14} /> Best Recall@5
          </div>
          <div className="value">{best ? `${(best.recall_at_5 * 100).toFixed(1)}%` : "—"}</div>
          <div className="sub">{lift ? `+${lift} pts vs ${base.config === "bm25" ? "BM25 baseline" : "vector baseline"}` : "run eval"}</div>
        </div>
        <div className="card kpi">
          <div className="label">
            <KeyRound size={14} /> LLM providers
          </div>
          <div className="value">{p ? p.gemini_keys + (p.openrouter ? 1 : 0) : "—"}</div>
          <div className="sub muted">{p ? `${p.gemini_keys} Gemini key${p.gemini_keys === 1 ? "" : "s"}${p.openrouter ? " → OpenRouter" : ""}` : "loading"}</div>
        </div>
      </section>

      <div className="section-title">
        <div>
          <span className="eyebrow">Try it</span>
          <h2 style={{ marginTop: 6 }}>Sample questions</h2>
        </div>
        <span className="muted" style={{ fontSize: 12.5 }}>
          Sample corpus of fictional companies · viewing as <b>{tenant?.name ?? "…"}</b>
        </span>
      </div>
      <div className="samples">
        {SAMPLE_QUESTIONS.map((s) => {
          const blocked = tenant && s.companies.some((c) => !granted.has(c));
          return (
            <button key={s.q} className="sample" onClick={() => onAsk(s.q)}>
              <span className="q">{s.q}</span>
              <span className="meta">
                <span className="chip gold">{s.tag}</span>
                {s.companies.map((c) => (
                  <span key={c} className="chip">
                    {c}
                  </span>
                ))}
                {blocked && (
                  <span className="chip red" title="This tenant has no access to every company in the question">
                    <Lock size={11} /> partly out of scope
                  </span>
                )}
              </span>
            </button>
          );
        })}
      </div>

      <div className="section-title">
        <div>
          <span className="eyebrow">How it works</span>
          <h2 style={{ marginTop: 6 }}>From PDF to cited answer</h2>
        </div>
        <button className="link-btn" onClick={() => navigate("architecture")}>
          Architecture <ArrowRight size={13} />
        </button>
      </div>
      <div className="pipeline">
        {PIPELINE.map(([n, b, s]) => (
          <div className="stage" key={n}>
            <span className="n">{n}</span>
            <b>{b}</b>
            <span>{s}</span>
          </div>
        ))}
      </div>
      <p className="footer">FinDoc Intelligence · demo data is fictional and for illustration only.</p>
    </div>
  );
}
