import { useEffect, useMemo, useRef, useState } from "react";
import {
  ArrowUp, CheckCircle2, ChevronDown, ChevronUp, Cpu, FileSearch, Gauge, Info, Library, Lock, Search, ShieldCheck, Sparkles, TriangleAlert,
} from "lucide-react";
import { api } from "../api.js";
import { CONFIG_OPTIONS, SAMPLE_QUESTIONS } from "../samples.js";
import Answer from "../components/Answer.jsx";
import Viewer from "../components/Viewer.jsx";

const STEPS = ["Embedding question", "Hybrid search · vector + BM25", "Reciprocal Rank Fusion", "Reranking top 20 → 5", "Generating cited answer"];

export default function Workspace({ tenant, pendingQuestion, clearPending }) {
  const [docs, setDocs] = useState([]);
  const [filter, setFilter] = useState("");
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState("");
  const [config, setConfig] = useState("full");
  const [busy, setBusy] = useState(false);
  const [step, setStep] = useState(0);
  const [target, setTarget] = useState(null);
  const [activeMsg, setActiveMsg] = useState(null);
  const scrollRef = useRef(null);

  useEffect(() => {
    api.documents(tenant.token).then(setDocs).catch(() => setDocs([]));
  }, [tenant.token]);

  useEffect(() => {
    if (pendingQuestion) {
      ask(pendingQuestion.q);
      clearPending();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pendingQuestion]);

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: "smooth" });
  }, [messages, busy]);

  useEffect(() => {
    if (!busy) return;
    setStep(0);
    const t = setInterval(() => setStep((s) => Math.min(s + 1, STEPS.length - 1)), 650);
    return () => clearInterval(t);
  }, [busy]);

  const grouped = useMemo(() => {
    const f = filter.toLowerCase();
    const g = {};
    for (const d of docs) {
      if (f && !`${d.company} ${d.title} ${d.fiscal_year} ${d.ticker}`.toLowerCase().includes(f)) continue;
      (g[d.company] ||= []).push(d);
    }
    return g;
  }, [docs, filter]);

  async function ask(q) {
    const question = (q ?? input).trim();
    if (!question || busy) return;
    setInput("");
    const id = Date.now();
    setMessages((m) => [...m, { id, role: "user", text: question }]);
    setBusy(true);
    try {
      const res = await api.ask(tenant.token, question, config);
      setMessages((m) => [...m, { id: id + 1, role: "bot", res }]);
      if (res.citations?.length) openCitation(res.citations[0], id + 1);
    } catch (e) {
      setMessages((m) => [...m, { id: id + 1, role: "error", text: e.message }]);
    } finally {
      setBusy(false);
    }
  }

  function openCitation(c, msgId) {
    setActiveMsg(msgId);
    setTarget({ ...c, nonce: Date.now() });
  }

  const activeCitations = messages.find((m) => m.id === activeMsg)?.res?.citations || [];

  function selectFromViewer(label, manual) {
    if (manual) {
      setTarget({ ...manual, nonce: Date.now() });
      return;
    }
    const c = activeCitations.find((x) => x.label === label);
    if (c) openCitation(c, activeMsg);
  }

  const companies = new Set(docs.map((d) => d.company));

  return (
    <div className="workspace">
      {/* ------------------------------------------------ library */}
      <section className="card pane library">
        <div className="pane-head">
          <Library size={16} color="var(--gold)" />
          <h3>Library</h3>
          <span className="chip" style={{ marginLeft: "auto" }}>
            {docs.length} docs
          </span>
        </div>
        <label className="search">
          <Search size={14} color="var(--muted)" />
          <input placeholder="Filter by company or year" value={filter} onChange={(e) => setFilter(e.target.value)} />
        </label>
        <div className="pane-body">
          {Object.entries(grouped).map(([company, list]) => (
            <div className="lib-group" key={company}>
              <div className="lib-company">{company}</div>
              {list.map((d) => (
                <button
                  key={d.doc_id}
                  className={`doc ${target?.doc_id === d.doc_id ? "active" : ""}`}
                  onClick={() => setTarget({ doc_id: d.doc_id, page: 1, nonce: Date.now() })}
                >
                  <span className="doc-ico">{d.ticker || "PDF"}</span>
                  <span>
                    <b>Annual Report {d.fiscal_year}</b>
                    <span>
                      {d.pages} pages · {d.chunks} chunks
                    </span>
                  </span>
                </button>
              ))}
            </div>
          ))}
          {docs.length === 0 && <p className="muted" style={{ padding: 16 }}>No documents in scope.</p>}
        </div>
        <div className="lib-foot">
          <ShieldCheck size={15} color="var(--green)" style={{ flex: "none", marginTop: 1 }} />
          <span>
            Showing only documents granted to <b>{tenant.name}</b>. Enforced by row-level security inside retrieval.
          </span>
        </div>
      </section>

      {/* ------------------------------------------------ conversation */}
      <section className="card pane chatpane">
        <div className="pane-head">
          <Sparkles size={16} color="var(--gold)" />
          <h3>Conversation</h3>
          <span className="chip navy" style={{ marginLeft: "auto" }}>
            {tenant.role}
          </span>
        </div>
        <div className="pane-body" ref={scrollRef}>
          <div className="chat">
            {messages.length === 0 && (
              <div className="empty fade-in">
                <span className="eyebrow">Research workspace</span>
                <h2>Ask anything across your filings.</h2>
                <p className="muted" style={{ margin: 0 }}>
                  Every figure is cited to a document, page and table row.
                </p>
                <div className="empty-grid">
                  {SAMPLE_QUESTIONS.slice(0, 4).map((s) => {
                    const blocked = s.companies.some((c) => !companies.has(c));
                    return (
                      <button key={s.q} className="sample" onClick={() => ask(s.q)}>
                        <span className="q" style={{ fontSize: 14.5 }}>{s.q}</span>
                        <span className="meta">
                          <span className="chip gold">{s.tag}</span>
                          {blocked && (
                            <span className="chip red">
                              <Lock size={11} /> out of scope
                            </span>
                          )}
                        </span>
                      </button>
                    );
                  })}
                </div>
              </div>
            )}

            {messages.map((m) =>
              m.role === "user" ? (
                <div key={m.id} className="msg-user fade-in">
                  {m.text}
                </div>
              ) : m.role === "error" ? (
                <div key={m.id} className="notes fade-in">
                  <TriangleAlert size={15} /> {m.text}
                </div>
              ) : (
                <BotMessage
                  key={m.id}
                  res={m.res}
                  activeLabel={activeMsg === m.id ? target?.label : null}
                  onCite={(label) => {
                    const c = m.res.citations.find((x) => x.label === label);
                    if (c) openCitation(c, m.id);
                  }}
                  onSource={(src) => openCitation({ ...src, label: null, row_bboxes: [] }, m.id)}
                />
              )
            )}

            {busy && (
              <div className="msg-bot fade-in">
                <div className="avatar">
                  <FileSearch size={16} />
                </div>
                <div className="bubble">
                  <div className="typing">
                    <i /> <i /> <i />
                  </div>
                  <div className="steps">
                    {STEPS.slice(0, step + 1).map((s, i) => (
                      <span key={s} style={{ color: i === step ? "var(--ink)" : undefined }}>
                        {i < step ? "✓" : "›"} {s}
                      </span>
                    ))}
                  </div>
                </div>
              </div>
            )}
          </div>
        </div>
        <div className="composer">
          <div className="composer-box">
            <textarea
              rows={1}
              placeholder="e.g. Compare net income across companies in FY2024"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey) {
                  e.preventDefault();
                  ask();
                }
              }}
            />
            <button className="btn gold" style={{ padding: 9, borderRadius: 10 }} disabled={busy || !input.trim()} onClick={() => ask()} title="Ask">
              <ArrowUp size={17} />
            </button>
          </div>
          <div className="composer-row">
            <select value={config} onChange={(e) => setConfig(e.target.value)} title="Retrieval configuration">
              {CONFIG_OPTIONS.map((o) => (
                <option key={o.value} value={o.value}>
                  {o.label}
                </option>
              ))}
            </select>
            <div className="quick">
              {SAMPLE_QUESTIONS.slice(3).map((s) => (
                <button key={s.q} onClick={() => ask(s.q)} disabled={busy}>
                  {s.q.length > 46 ? s.q.slice(0, 44) + "…" : s.q}
                </button>
              ))}
            </div>
          </div>
        </div>
      </section>

      {/* ------------------------------------------------ viewer */}
      <Viewer tenant={tenant} target={target} citations={activeCitations} activeLabel={target?.label} onSelectCitation={selectFromViewer} />
    </div>
  );
}

function BotMessage({ res, activeLabel, onCite, onSource }) {
  const [open, setOpen] = useState(false);
  const v = res.verification;
  const f = v?.faithfulness;
  const providerLabel =
    res.provider === "extractive" ? "Extractive fallback" : res.provider === "openrouter" ? "OpenRouter" : res.provider ? `Gemini · key ${res.provider.split("#")[1]}` : "—";
  return (
    <div className="msg-bot fade-in">
      <div className="avatar">
        <FileSearch size={16} />
      </div>
      <div className="bubble">
        <Answer answer={res.answer} citations={res.citations} verification={v} activeLabel={activeLabel} onCite={onCite} />
        <div className="answer-meta">
          {f != null && (
            <span className={`chip ${f >= 0.999 ? "green" : f >= 0.7 ? "gold" : "red"}`} title={`${v.supported}/${v.total} claims verified against cited sources`}>
              <CheckCircle2 size={12} /> Faithfulness {(f * 100).toFixed(0)}%
            </span>
          )}
          <span className="chip">
            <Cpu size={12} /> {providerLabel}
          </span>
          <span className="chip">
            <Gauge size={12} /> {(res.timings.total_ms / 1000).toFixed(2)} s
          </span>
          {res.retrieval?.cached && <span className="chip navy">cached</span>}
          <button className="link-btn" onClick={() => setOpen((o) => !o)}>
            {open ? <ChevronUp size={13} /> : <ChevronDown size={13} />} Retrieval trace
          </button>
        </div>
        {res.retrieval?.notes?.length > 0 && (
          <div className="notes">
            <Info size={14} style={{ flex: "none", marginTop: 2 }} />
            <span>{res.retrieval.notes.join(" ")}</span>
          </div>
        )}
        {open && (
          <div className="trace fade-in">
            <table>
              <thead>
                <tr>
                  <th>#</th>
                  <th>Source</th>
                  <th>Page</th>
                  <th>Vector</th>
                  <th>BM25</th>
                  <th>RRF</th>
                </tr>
              </thead>
              <tbody>
                {res.sources.map((s) => (
                  <tr key={s.id} className="clickable" onClick={() => onSource(s)}>
                    <td className="mono">{s.rank}</td>
                    <td>
                      <b>{s.company}</b> FY{s.fiscal_year} · <span className="muted">{s.section}</span>
                    </td>
                    <td className="mono">{s.page}</td>
                    <td className="mono">{s.vector_rank ?? "—"}</td>
                    <td className="mono">{s.lexical_rank ?? "—"}</td>
                    <td className="mono">{s.rrf_score.toFixed(4)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <div className="timing">
              <span>
                config <b>{res.retrieval.config.label}</b>
              </span>
              <span>
                candidates <b>{res.retrieval.candidates}</b>
              </span>
              {Object.entries(res.timings).map(([k, ms]) => (
                <span key={k}>
                  {k.replace("_ms", "").replace("_", " ")} <b>{ms} ms</b>
                </span>
              ))}
              {res.retrieval.reranker && (
                <span>
                  reranker <b>{res.retrieval.reranker}</b>
                </span>
              )}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
