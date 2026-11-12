// Sample questions for the bundled demo corpus (fictional companies).
export const SAMPLE_QUESTIONS = [
  { q: "Compare the FY2024 net income of Helios Power and Kestrel Motors.", tag: "Cross-document", companies: ["Helios Power", "Kestrel Motors"] },
  { q: "What drove Aurelia Bank's results in fiscal 2024?", tag: "Narrative", companies: ["Aurelia Bank"] },
  { q: "Which segment generated the most revenue for Helios Power in 2024?", tag: "Table lookup", companies: ["Helios Power"] },
  { q: "What capital expenditure guidance did Kestrel Motors give in its 2024 outlook?", tag: "Guidance", companies: ["Kestrel Motors"] },
  { q: "What was Aurelia Bank's CET1 ratio at the end of 2024?", tag: "Table lookup", companies: ["Aurelia Bank"] },
  { q: "Which company faced curtailment risk from transmission congestion?", tag: "Risk factors", companies: ["Helios Power"] },
];

export const CONFIG_OPTIONS = [
  { value: "full", label: "Full system (hybrid + headers + rerank)" },
  { value: "hybrid_ctx", label: "Hybrid + contextual headers" },
  { value: "hybrid", label: "Hybrid (vector + BM25, RRF)" },
  { value: "vector", label: "Vector only" },
  { value: "bm25_ctx", label: "BM25 + contextual headers" },
  { value: "bm25", label: "BM25 only" },
];
