import { ArrowRight } from "lucide-react";

const STACK = [
  ["Parsing", "Docling (PyMuPDF fallback), vision LLM for complex tables", "Structure-aware extraction, run offline"],
  ["Embeddings", "Gemini embedding model for both indexing and queries", "One consistent vector space"],
  ["Retrieval", "PostgreSQL: pgvector, full-text search, row-level security", "Vectors, keywords and permissions in one database"],
  ["Reranking", "Listwise LLM rerank of the top 20 candidates", "Precision at the top of the result list"],
  ["LLM access", "Gemini keys in order → OpenRouter free model", "Failover when a key hits its quota"],
  ["API / UI", "FastAPI on serverless functions; React + Vite", "Chat, citations and source highlighting"],
  ["Evaluation", "Recall@5 / Hit@5 / MRR harness, citation-based faithfulness", "Ablation-driven quality evidence"],
];

function Flow({ nodes }) {
  return (
    <div className="flow">
      {nodes.map(([title, sub, kind], i) => (
        <div key={title} style={{ display: "contents" }}>
          <div className={`node ${kind || ""}`}>
            <b>{title}</b>
            <span className="muted" style={{ color: kind === "dark" ? "#aeb8cf" : undefined }}>
              {sub}
            </span>
          </div>
          {i < nodes.length - 1 && (
            <span className="arrow">
              <ArrowRight size={16} />
            </span>
          )}
        </div>
      ))}
    </div>
  );
}

export default function Architecture({ health }) {
  const p = health?.providers;
  return (
    <div className="page fade-in">
      <span className="eyebrow">Architecture</span>
      <h1 style={{ fontSize: 40, marginTop: 10 }}>
        Two paths, <em>one database.</em>
      </h1>
      <p className="lede" style={{ marginTop: 12 }}>
        Heavy parsing runs offline. The online path is a thin serverless API over PostgreSQL, so it starts fast and costs nothing at
        rest.
      </p>

      <div className="card card-pad" style={{ marginTop: 26 }}>
        <div className="card-head">
          <div>
            <h3>Offline ingestion</h3>
            <p>ingestion/ · runs on your machine or a CI runner</p>
          </div>
        </div>
        <Flow
          nodes={[
            ["Public PDFs", "SEC annual reports, NSE filings"],
            ["Docling + vision", "Layout, tables, reading order"],
            ["Contextual chunks", "Header + bounding boxes"],
            ["Embed", "Gemini, batched, key rotation"],
            ["PostgreSQL", "pgvector · FTS · RLS", "dark"],
          ]}
        />
      </div>

      <div className="card card-pad" style={{ marginTop: 18 }}>
        <div className="card-head">
          <div>
            <h3>Online question answering</h3>
            <p>api/index.py · one serverless function</p>
          </div>
        </div>
        <Flow
          nodes={[
            ["Question", "Signed tenant token"],
            ["Hybrid search", "Vector + BM25 under RLS", "dark"],
            ["RRF", "Fuse ranks, k = 60"],
            ["Rerank", "Top 20 → 5"],
            ["Answer", "Citations [S#]", "gold"],
            ["Verify", "Figures and overlap check"],
          ]}
        />
      </div>

      <div className="grid-2" style={{ marginTop: 18 }}>
        <div className="card card-pad">
          <h3 style={{ marginBottom: 8 }}>Technology stack</h3>
          {STACK.map(([layer, tech, why]) => (
            <div className="stack-row" key={layer}>
              <b>{layer}</b>
              <span>{tech}</span>
              <span className="muted">{why}</span>
            </div>
          ))}
        </div>
        <div className="card card-pad">
          <h3 style={{ marginBottom: 8 }}>LLM failover</h3>
          <p className="muted" style={{ fontSize: 13 }}>
            Generation tries each Gemini key in order and moves on after a quota, auth or server error; a failed key cools down for 60
            seconds. OpenRouter is the last resort. Embeddings only rotate Gemini keys and never switch provider, because a query
            vector from another model would not match the index.
          </p>
          <div className="flow" style={{ marginTop: 14 }}>
            {Array.from({ length: Math.max(1, p?.gemini_keys || 2) }).map((_, i) => (
              <div key={i} style={{ display: "contents" }}>
                <div className="node">
                  <b>Gemini #{i + 1}</b>
                  <span className="muted">{p?.gemini_model || "gemini-2.5-flash"}</span>
                </div>
                <span className="arrow">
                  <ArrowRight size={16} />
                </span>
              </div>
            ))}
            <div className="node gold">
              <b>OpenRouter</b>
              <span className="muted">{p?.openrouter ? "configured" : "optional"}</span>
            </div>
            <span className="arrow">
              <ArrowRight size={16} />
            </span>
            <div className="node">
              <b>Extractive</b>
              <span className="muted">cited evidence</span>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
