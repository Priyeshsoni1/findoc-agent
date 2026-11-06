"""Offline, layout-aware ingestion: PDF -> page layout + contextual chunks.

Runs on your machine (or a GitHub Actions runner), never on Vercel.

    pip install -r ingestion/requirements-ingest.txt
    python ingestion/ingest.py --manifest data/raw/manifest.jsonl          # Docling (default)
    python ingestion/ingest.py --manifest data/raw/manifest.jsonl --parser pymupdf   # lighter
    python ingestion/ingest.py ... --vision-tables                          # Gemini reads hard tables

For every document it writes data/processed/<doc_id>.json with
  * layout: per-page blocks (heading / text / table) with bounding boxes in
    PDF points, top-left origin, used by the viewer to highlight citations
  * chunks: retrieval units. Text chunks never cross a page or section
    boundary; each table is its own chunk with per-row bounding boxes, and
    long tables are split with the header row repeated.

Contextual headers ([company | FY | section | page]) are added at load time
(see load_postgres.py) from these fields.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "api"))

MAX_WORDS = 220
MAX_TABLE_ROWS = 30


def union(boxes):
    boxes = [b for b in boxes if b]
    if not boxes:
        return None
    return [round(min(b[0] for b in boxes), 1), round(min(b[1] for b in boxes), 1),
            round(max(b[2] for b in boxes), 1), round(max(b[3] for b in boxes), 1)]


def clean(t: str) -> str:
    return re.sub(r"\s+", " ", t or "").strip()


# ----------------------------------------------------------------------------- parsers
def parse_docling(path: Path):
    """Yield (page_no, page_w, page_h, block) in reading order."""
    from docling.datamodel.base_models import InputFormat
    from docling.datamodel.pipeline_options import PdfPipelineOptions
    from docling.document_converter import DocumentConverter, PdfFormatOption
    from docling_core.types.doc import SectionHeaderItem, TableItem, TextItem

    opts = PdfPipelineOptions()
    opts.do_table_structure = True
    opts.do_ocr = False  # public filings have a text layer; enable for scans
    conv = DocumentConverter(format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=opts)})
    doc = conv.convert(str(path)).document

    for item, _level in doc.iterate_items():
        if not getattr(item, "prov", None):
            continue
        prov = item.prov[0]
        pg = doc.pages[prov.page_no]
        w, h = pg.size.width, pg.size.height
        bb = prov.bbox.to_top_left_origin(page_height=h)
        bbox = [bb.l, bb.t, bb.r, bb.b]

        if isinstance(item, TableItem):
            grid: dict[int, dict[int, str]] = {}
            row_boxes: dict[int, list] = {}
            for cell in item.data.table_cells:
                r = cell.start_row_offset_idx
                grid.setdefault(r, {})[cell.start_col_offset_idx] = clean(cell.text)
                if cell.bbox is not None:
                    cb = cell.bbox.to_top_left_origin(page_height=h)
                    row_boxes.setdefault(r, []).append([cb.l, cb.t, cb.r, cb.b])
            ncols = item.data.num_cols
            rows = [[grid.get(r, {}).get(c, "") for c in range(ncols)] for r in sorted(grid)]
            rbox = [union(row_boxes.get(r, [])) for r in sorted(grid)]
            caption = clean(item.caption_text(doc)) if hasattr(item, "caption_text") else ""
            yield prov.page_no, w, h, {"kind": "table", "bbox": bbox, "caption": caption,
                                       "grid": rows, "row_bboxes": rbox}
        elif isinstance(item, SectionHeaderItem):
            yield prov.page_no, w, h, {"kind": "heading", "bbox": bbox, "text": clean(item.text)}
        elif isinstance(item, TextItem):
            label = str(getattr(item, "label", "")).lower()
            if "page_header" in label or "page_footer" in label:
                continue
            if clean(item.text):
                yield prov.page_no, w, h, {"kind": "heading" if label.endswith("title") else "text",
                                           "bbox": bbox, "text": clean(item.text)}


def parse_pymupdf(path: Path):
    """Lighter fallback: PyMuPDF text blocks + built-in table finder."""
    import pymupdf as fitz

    doc = fitz.open(path)
    for pno, page in enumerate(doc, start=1):
        w, h = page.rect.width, page.rect.height
        tables = []
        try:
            tables = list(page.find_tables())
        except Exception:
            pass
        tboxes = [list(t.bbox) for t in tables]

        def inside(b):
            return any(b[0] >= t[0] - 2 and b[1] >= t[1] - 2 and b[2] <= t[2] + 2 and b[3] <= t[3] + 2 for t in tboxes)

        items = []
        for b in page.get_text("dict")["blocks"]:
            if b.get("type") != 0 or inside(b["bbox"]):
                continue
            spans = [s for line in b["lines"] for s in line["spans"]]
            text = clean(" ".join(s["text"] for s in spans))
            if not text:
                continue
            size = max(s["size"] for s in spans)
            bold = any(s["flags"] & 16 for s in spans)
            kind = "heading" if (size >= 12.5 or (bold and len(text) < 90)) and len(text) < 140 else "text"
            items.append((b["bbox"][1], {"kind": kind, "bbox": list(b["bbox"]), "text": text}))
        for t in tables:
            grid = [[clean(c) if c else "" for c in row] for row in t.extract()]
            rbox = [list(r.bbox) if r and r.bbox else None for r in getattr(t, "rows", [])]
            if len(rbox) != len(grid):
                rbox = [None] * len(grid)
            items.append((t.bbox[1], {"kind": "table", "bbox": list(t.bbox), "caption": "",
                                       "grid": grid, "row_bboxes": rbox}))
        for _, blk in sorted(items, key=lambda x: x[0]):
            yield pno, w, h, blk


# ---------------------------------------------------------------------- vision tables
def table_needs_vision(blk) -> bool:
    grid = blk["grid"]
    cells = [c for r in grid for c in r]
    if len(grid) < 2 or not cells:
        return True
    empty = sum(1 for c in cells if not c) / len(cells)
    return empty > 0.4


async def read_table_with_vision(pdf_path: Path, page_no: int, bbox) -> list[list[str]] | None:
    import pymupdf as fitz

    from _findoc import llm

    doc = fitz.open(pdf_path)
    page = doc[page_no - 1]
    clip = fitz.Rect(*bbox) & page.rect
    png = page.get_pixmap(clip=clip, dpi=170).tobytes("png")
    prompt = ("Transcribe this financial table exactly. Return JSON "
              '{"rows": [["label", "value", ...], ...]} with the header row first. '
              "Keep numbers exactly as printed, including parentheses for negatives.")
    try:
        res = await llm.generate(prompt, temperature=0.0, max_tokens=2500, json_mode=True, images=[png])
        raw = res.text[res.text.find("{"): res.text.rfind("}") + 1]
        rows = json.loads(raw).get("rows")
        return [[clean(str(c)) for c in r] for r in rows] if rows else None
    except Exception as exc:  # keep the parsed version if vision fails
        print(f"   vision read failed on page {page_no}: {exc}")
        return None


# ----------------------------------------------------------------------------- chunking
async def build(meta: dict, pdf_path: Path, parser: str, vision: bool) -> dict:
    parse = parse_docling if parser == "docling" else parse_pymupdf
    layout: dict[str, list] = {}
    chunks: list[dict] = []
    page_size = None
    section = "Front matter"
    buf: list[dict] = []
    buf_page = None
    n_pages = 0
    vision_used = 0

    def flush():
        nonlocal buf
        if not buf:
            return
        text = " ".join(b["text"] for b in buf)
        cid = f"{meta['doc_id']}-p{buf_page}-c{len(chunks)}"
        chunks.append(dict(id=cid, doc_id=meta["doc_id"], company=meta["company"], fiscal_year=meta["fiscal_year"],
                           section=section, page=buf_page, kind="text", text=text,
                           bbox=union([b["bbox"] for b in buf]), rows=None))
        buf = []

    for page_no, w, h, blk in parse(pdf_path):
        n_pages = max(n_pages, page_no)
        page_size = page_size or [round(w), round(h)]
        bid = f"{meta['doc_id']}-p{page_no}-b{len(layout.get(str(page_no), []))}"
        lay = layout.setdefault(str(page_no), [])
        if page_no != buf_page:
            flush()
            buf_page = page_no

        if blk["kind"] == "heading":
            flush()
            section = blk["text"][:120]
            lay.append(dict(id=bid, kind="heading", bbox=blk["bbox"], section=section, text=blk["text"], size=14))
        elif blk["kind"] == "text":
            if sum(len(b["text"].split()) for b in buf) + len(blk["text"].split()) > MAX_WORDS:
                flush()
            buf.append(blk)
            lay.append(dict(id=bid, kind="text", bbox=blk["bbox"], section=section, text=blk["text"], size=10.5))
        else:
            flush()
            grid, row_bboxes = blk["grid"], blk["row_bboxes"]
            if vision and table_needs_vision(blk):
                vgrid = await read_table_with_vision(pdf_path, page_no, blk["bbox"])
                if vgrid:
                    vision_used += 1
                    grid = vgrid
                    x0, y0, x1, y1 = blk["bbox"]
                    step = (y1 - y0) / max(1, len(grid))
                    row_bboxes = [[x0, y0 + i * step, x1, y0 + (i + 1) * step] for i in range(len(grid))]
            if not grid:
                continue
            header, body = grid[0], grid[1:]
            body_boxes = row_bboxes[1:] if len(row_bboxes) == len(grid) else [None] * len(body)
            caption = blk.get("caption") or section
            rows = [dict(cells=r, bbox=bb or blk["bbox"]) for r, bb in zip(body, body_boxes)]
            lay.append(dict(id=bid, kind="table", bbox=blk["bbox"], section=section, caption=caption,
                            header=header, rows=rows))
            for part in range(0, max(1, len(rows)), MAX_TABLE_ROWS):
                seg = rows[part: part + MAX_TABLE_ROWS]
                text = "\n".join([caption, " | ".join(header)] + [" | ".join(r["cells"]) for r in seg])
                chunks.append(dict(id=f"{bid}-t{part // MAX_TABLE_ROWS}", doc_id=meta["doc_id"], company=meta["company"],
                                   fiscal_year=meta["fiscal_year"], section=section, page=page_no, kind="table",
                                   text=text, bbox=union([r["bbox"] for r in seg]) or blk["bbox"], rows=seg))
    flush()
    doc = dict(doc_id=meta["doc_id"], company=meta["company"], ticker=meta.get("ticker"),
               sector=meta.get("sector", ""), fiscal_year=meta["fiscal_year"],
               title=meta.get("title") or f"{meta['company']} Annual Report {meta['fiscal_year']}",
               pages=n_pages, page_size=page_size or [612, 792], source=meta.get("source", "filing"),
               source_url=meta.get("url"), layout=layout)
    print(f"   {n_pages} pages, {len(chunks)} chunks "
          f"({sum(c['kind'] == 'table' for c in chunks)} table), vision tables: {vision_used}")
    return dict(documents=[doc], chunks=chunks)


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", default=str(ROOT / "data" / "raw" / "manifest.jsonl"))
    ap.add_argument("--out", default=str(ROOT / "data" / "processed"))
    ap.add_argument("--parser", choices=["docling", "pymupdf"], default="docling")
    ap.add_argument("--vision-tables", action="store_true")
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()

    parser = args.parser
    if parser == "docling":
        try:
            import docling  # noqa: F401
        except ImportError:
            print("Docling not installed; falling back to PyMuPDF parser.")
            parser = "pymupdf"

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    entries = [json.loads(l) for l in Path(args.manifest).read_text().splitlines() if l.strip()]
    stats = {"documents": 0, "chunks": 0, "tables": 0, "pages": 0}
    for meta in entries:
        target = out / f"{meta['doc_id']}.json"
        if target.exists() and not args.force:
            print(f"skip {meta['doc_id']} (already processed)")
            continue
        print(f"parse {meta['doc_id']} with {parser}")
        res = await build(meta, ROOT / meta["path"], parser, args.vision_tables)
        target.write_text(json.dumps(res))
        stats["documents"] += 1
        stats["chunks"] += len(res["chunks"])
        stats["tables"] += sum(c["kind"] == "table" for c in res["chunks"])
        stats["pages"] += res["documents"][0]["pages"]
    print("corpus statistics:", json.dumps(stats))


if __name__ == "__main__":
    asyncio.run(main())
