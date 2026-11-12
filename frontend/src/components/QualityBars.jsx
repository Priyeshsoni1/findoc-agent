// Horizontal bars: Recall@5 (or another metric) per retrieval configuration.
const LABELS = {
  bm25: "BM25 only",
  bm25_ctx: "BM25 + contextual headers",
  bm25_ctx_rerank: "BM25 + headers + rerank",
  vector: "Vector only",
  hybrid: "+ BM25 with RRF",
  hybrid_ctx: "+ contextual headers",
  full: "+ rerank (full system)",
};

export default function QualityBars({ evaluation, metric = "recall_at_5" }) {
  if (!evaluation?.available) {
    return <p className="muted">Run <code>python eval/run_eval.py</code> to populate results.</p>;
  }
  const rows = evaluation.rows || [];
  const best = Math.max(...rows.map((r) => r[metric] ?? 0));
  return (
    <div className="bars">
      {rows.map((r) => (
        <div className="bar-row" key={r.config}>
          <span>{LABELS[r.config] || r.label}</span>
          <div className="bar-track">
            <div className={`bar-fill ${r[metric] === best ? "best" : ""}`} style={{ width: `${(r[metric] || 0) * 100}%` }} />
          </div>
          <span className="v">{r[metric] != null ? r[metric].toFixed(3) : "—"}</span>
        </div>
      ))}
      {(evaluation.pending || []).map((c) => (
        <div className="bar-row pending" key={c} title="Needs a Gemini key and stored embeddings">
          <span className="muted">{LABELS[c] || c}</span>
          <div className="bar-track" />
          <span className="v muted" style={{ fontSize: 11 }}>pending</span>
        </div>
      ))}
    </div>
  );
}

export { LABELS };
