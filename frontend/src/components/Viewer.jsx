import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { ChevronLeft, ChevronRight, FileText, Minus, Plus } from "lucide-react";
import { api } from "../api.js";

// Reconstructs a parsed page from its layout blocks (bounding boxes in PDF
// points, top-left origin) and highlights the cited region.
export default function Viewer({ tenant, target, citations, activeLabel, onSelectCitation }) {
  const [page, setPage] = useState(null);
  const [error, setError] = useState(null);
  const [zoom, setZoom] = useState(1);
  const [width, setWidth] = useState(420);
  const stageRef = useRef(null);
  const hlRef = useRef(null);

  useLayoutEffect(() => {
    const el = stageRef.current;
    if (!el) return;
    const ro = new ResizeObserver(() => setWidth(Math.max(260, el.clientWidth - 36)));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  useEffect(() => {
    if (!target) return;
    setError(null);
    api
      .page(tenant.token, target.doc_id, target.page)
      .then(setPage)
      .catch((e) => setError(e.status === 404 ? "This page is outside your access scope or does not exist." : e.message));
  }, [tenant.token, target?.doc_id, target?.page, target?.nonce]);

  useEffect(() => {
    hlRef.current?.scrollIntoView({ behavior: "smooth", block: "center" });
  }, [page, target?.nonce]);

  const go = (delta) => {
    if (!page) return;
    const p = Math.min(page.pages, Math.max(1, page.page + delta));
    onSelectCitation(null, { doc_id: page.doc_id, page: p });
  };

  const [pw, ph] = page?.page_size || [612, 792];
  const scale = (width / pw) * zoom;
  const showHl = target && page && target.doc_id === page.doc_id && target.page === page.page;

  return (
    <section className="card pane viewer">
      <div className="pane-head viewer-bar">
        <FileText size={16} color="var(--gold)" />
        <div className="grow">
          <div className="title">{page ? page.title : "Document viewer"}</div>
          <div className="muted" style={{ fontSize: 11.5 }}>
            {page ? `Page ${page.page} of ${page.pages}${target?.label ? ` · source ${target.label}` : ""}` : "Click a citation to open its page"}
          </div>
        </div>
        <button className="icon-btn" onClick={() => setZoom((z) => Math.max(0.7, z - 0.15))} title="Zoom out">
          <Minus size={14} />
        </button>
        <button className="icon-btn" onClick={() => setZoom((z) => Math.min(2, z + 0.15))} title="Zoom in">
          <Plus size={14} />
        </button>
        <button className="icon-btn" disabled={!page || page.page <= 1} onClick={() => go(-1)} title="Previous page">
          <ChevronLeft size={15} />
        </button>
        <button className="icon-btn" disabled={!page || page.page >= page.pages} onClick={() => go(1)} title="Next page">
          <ChevronRight size={15} />
        </button>
      </div>
      <div className="pane-body" ref={stageRef}>
        {!target && (
          <div className="viewer-empty">
            <div>
              <FileText size={34} color="var(--line-2)" />
              <p style={{ marginTop: 10 }}>
                Ask a question, then click a <span className="cite">S1</span> citation.
                <br />
                The source page opens here with the cited region highlighted.
              </p>
            </div>
          </div>
        )}
        {error && <div className="viewer-empty">{error}</div>}
        {target && page && !error && (
          <div className="viewer-stage">
            <div className="paper fade-in" style={{ width: pw * scale, height: ph * scale }}>
              {page.blocks.map((b) => (
                <Block key={b.id} b={b} s={scale} />
              ))}
              {showHl && target.bbox && (
                <div ref={target.row_bboxes?.length ? null : hlRef} className="hl" style={box(target.bbox, scale, 3)} />
              )}
              {showHl &&
                (target.row_bboxes || []).map((rb, i) => (
                  <div key={i} ref={i === 0 ? hlRef : null} className="hl row" style={box(rb, scale, 1)} />
                ))}
              <div className="page-foot" style={{ fontSize: 8 * scale, bottom: 18 * scale }}>
                {page.company} · Annual Report {page.fiscal_year} · {page.page}
              </div>
            </div>
          </div>
        )}
      </div>
      {citations?.length > 0 && (
        <div className="cite-list">
          {citations.map((c) => (
            <button key={c.label} className={`cite-item ${activeLabel === c.label ? "on" : ""}`} onClick={() => onSelectCitation(c.label)}>
              <span className={`cite ${activeLabel === c.label ? "on" : ""}`}>{c.label}</span>
              <span style={{ flex: 1 }}>
                <b>{c.company}</b> FY{c.fiscal_year} · {c.section}
              </span>
              <span className="muted">p.{c.page}</span>
            </button>
          ))}
        </div>
      )}
    </section>
  );
}

function box([x0, y0, x1, y1], s, pad = 0) {
  return { left: (x0 - pad) * s, top: (y0 - pad) * s, width: (x1 - x0 + 2 * pad) * s, height: (y1 - y0 + 2 * pad) * s };
}

function Block({ b, s }) {
  if (b.kind === "table") {
    const [x0, y0, x1] = b.bbox;
    const cols = `1.8fr ${"1fr ".repeat(Math.max(1, (b.header?.length || 3) - 1))}`;
    const capH = 18;
    const rowH = b.rows?.[0] ? b.rows[0].bbox[3] - b.rows[0].bbox[1] : 18;
    return (
      <div className="blk" style={{ left: x0 * s, top: y0 * s, width: (x1 - x0) * s, height: (b.bbox[3] - y0) * s, fontSize: 9 * s }}>
        <div className="tcap" style={{ height: capH * s, lineHeight: `${capH * s}px` }}>
          {b.caption}
        </div>
        {b.header && (
          <div className="trow head" style={{ top: capH * s, height: rowH * s, gridTemplateColumns: cols }}>
            {b.header.map((h, i) => (
              <span key={i}>{h}</span>
            ))}
          </div>
        )}
        {(b.rows || []).map((r, i) => (
          <div key={i} className="trow" style={{ top: (r.bbox[1] - y0) * s, height: (r.bbox[3] - r.bbox[1]) * s, gridTemplateColumns: cols }}>
            {r.cells.map((c, j) => (
              <span key={j}>{c}</span>
            ))}
          </div>
        ))}
      </div>
    );
  }
  const size = (b.size || 10.5) * s * (b.kind === "heading" ? 1 : 0.92);
  return (
    <div className={`blk ${b.kind}`} style={{ ...box(b.bbox, s), fontSize: size }}>
      {b.text}
    </div>
  );
}
