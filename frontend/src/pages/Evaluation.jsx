import { useEffect, useState } from "react";
import { FlaskConical, Terminal } from "lucide-react";
import { api } from "../api.js";
import QualityBars, { LABELS } from "../components/QualityBars.jsx";

const fmt = (v, d = 3) => (v == null ? "—" : v.toFixed(d));

export default function Evaluation() {
  const [ev, setEv] = useState(null);
  useEffect(() => {
    api.evaluation().then(setEv).catch(() => setEv({ available: false }));
  }, []);

  const rows = ev?.rows || [];
  const bestRecall = Math.max(0, ...rows.map((r) => r.recall_at_5));
  const failures = Object.entries(ev?.failures || {}).sort((a, b) => a[1].length - b[1].length)[0];

  return (
    <div className="page fade-in">
      <span className="eyebrow">Evaluation</span>
      <h1 style={{ fontSize: 40, marginTop: 10 }}>
        Ablation on one <em>golden set</em>
      </h1>
      <p className="lede" style={{ marginTop: 12 }}>
        Each configuration adds one technique and runs the same questions, so every gain is attributable. Results below come from
        the last <code>eval/run_eval.py</code> run{ev?.generated_at ? ` (${new Date(ev.generated_at).toLocaleString()})` : ""}.
      </p>

      <div className="grid-2" style={{ marginTop: 26 }}>
        <div className="card card-pad">
          <div className="card-head">
            <div>
              <h3>Results by configuration</h3>
              <p>
                {ev?.questions ?? "—"} questions · tenant {ev?.tenant ?? "—"} · {ev?.corpus === "sample" ? "sample corpus" : "Postgres corpus"}
              </p>
            </div>
            <FlaskConical size={18} color="var(--gold)" />
          </div>
          <table className="table">
            <thead>
              <tr>
                <th>Configuration</th>
                <th>Recall@5</th>
                <th>Hit@5</th>
                <th>MRR</th>
                <th>p95</th>
                <th>Faithful.</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.config} className={r.recall_at_5 === bestRecall ? "best" : ""}>
                  <td>
                    <b>{LABELS[r.config] || r.label}</b>
                  </td>
                  <td className="num">{fmt(r.recall_at_5)}</td>
                  <td className="num">{fmt(r.hit_at_5)}</td>
                  <td className="num">{fmt(r.mrr)}</td>
                  <td className="num">{r.p95_ms != null ? `${r.p95_ms} ms` : "—"}</td>
                  <td className="num">{fmt(r.faithfulness, 2)}</td>
                </tr>
              ))}
              {(ev?.pending || []).map((c) => (
                <tr key={c}>
                  <td className="muted">{LABELS[c] || c}</td>
                  <td colSpan={5} className="muted" style={{ fontSize: 12.5 }}>
                    Pending: needs a Gemini key and stored embeddings
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <div style={{ display: "flex", flexDirection: "column", gap: 18 }}>
          <div className="card card-pad">
            <div className="card-head">
              <div>
                <h3>Recall@5</h3>
                <p>Share of relevant chunks in the top five</p>
              </div>
            </div>
            <QualityBars evaluation={ev} />
          </div>
          <div className="card card-pad">
            <div className="card-head">
              <div>
                <h3>MRR</h3>
                <p>How high the first relevant chunk ranks</p>
              </div>
            </div>
            <QualityBars evaluation={ev} metric="mrr" />
          </div>
        </div>
      </div>

      <div className="grid-3" style={{ marginTop: 18 }}>
        <div className="card card-pad">
          <h3>Golden set</h3>
          <p className="muted" style={{ fontSize: 13 }}>
            Questions are generated from the source facts with their answering chunk ids recorded first, so no question is written
            after seeing what the system retrieves.
          </p>
          <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
            {Object.entries(ev?.question_types || {}).map(([t, n]) => (
              <span key={t} className="chip">
                {t} · {n}
              </span>
            ))}
          </div>
        </div>
        <div className="card card-pad">
          <h3>Still missed</h3>
          <p className="muted" style={{ fontSize: 13 }}>
            Questions the best run did not answer in the top five{failures ? ` (${failures[1].length})` : ""}:
          </p>
          <ul style={{ paddingLeft: 18, margin: 0, fontSize: 13 }}>
            {(failures?.[1] || []).slice(0, 4).map((f) => (
              <li key={f.id}>{f.question}</li>
            ))}
            {!failures && <li className="muted">None</li>}
          </ul>
        </div>
        <div className="card card-pad">
          <h3>
            <Terminal size={16} style={{ verticalAlign: -2 }} /> Reproduce
          </h3>
          <pre className="codeblock" style={{ marginTop: 10 }}>
            <span className="c"># lexical configs, no key needed</span>
            {"\n"}python eval/run_eval.py{"\n\n"}
            <span className="c"># full ablation + faithfulness</span>
            {"\n"}python ingestion/embed_corpus.py{"\n"}python eval/run_eval.py --answers
          </pre>
        </div>
      </div>
    </div>
  );
}
