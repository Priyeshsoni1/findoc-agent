"""Embed chunks and load documents, pages, chunks and tenant grants into Postgres.

    python ingestion/load_postgres.py --sample            # bundled sample corpus
    python ingestion/load_postgres.py                     # everything in data/processed/
    python ingestion/load_postgres.py --skip-embeddings   # full-text only (no API key needed)

Each chunk is embedded as  "<contextual header>\n<chunk text>"  with the same
Gemini embedding model the API uses for queries. Free-tier friendly: batches
of 64 with a pause between batches, rotating across all configured keys.
Tenant grants come from ingestion/tenants.json.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "api"))

from _findoc import llm  # noqa: E402
from _findoc.text import contextual_header  # noqa: E402

BATCH = 64


def load_inputs(sample: bool) -> tuple[list[dict], list[dict]]:
    files = [ROOT / "api" / "_data" / "sample_corpus.json"] if sample else sorted((ROOT / "data" / "processed").glob("*.json"))
    docs, chunks = [], []
    for f in files:
        d = json.loads(f.read_text())
        docs += d["documents"]
        chunks += d["chunks"]
    return docs, chunks


def grants_for(docs: list[dict]) -> list[tuple[str, str]]:
    cfg = json.loads((ROOT / "ingestion" / "tenants.json").read_text())
    out = []
    for tenant, rule in cfg.items():
        for d in docs:
            if rule == "*" or d["company"] in rule or (d.get("ticker") or "") in rule:
                out.append((tenant, d["doc_id"]))
    return out


async def embed_all(chunks: list[dict]) -> dict[str, list[float]]:
    out = {}
    for i in range(0, len(chunks), BATCH):
        batch = chunks[i: i + BATCH]
        texts = [contextual_header(c["company"], c["fiscal_year"], c["section"], c["page"]) + "\n" + c["text"] for c in batch]
        for attempt in range(5):
            try:
                vecs = await llm.embed(texts, task="RETRIEVAL_DOCUMENT")
                break
            except llm.AllProvidersFailed as exc:
                wait = 20 * (attempt + 1)
                print(f"   all keys busy ({exc}); waiting {wait}s")
                await asyncio.sleep(wait)
        else:
            raise SystemExit("Embedding failed repeatedly; rerun later, loading resumes where it stopped.")
        out.update({c["id"]: v for c, v in zip(batch, vecs)})
        print(f"   embedded {min(i + BATCH, len(chunks))}/{len(chunks)}")
        await asyncio.sleep(1.5)
    return out


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sample", action="store_true")
    ap.add_argument("--skip-embeddings", action="store_true")
    ap.add_argument("--schema", action="store_true", help="apply ingestion/sql/schema.sql first")
    args = ap.parse_args()

    import psycopg

    url = os.environ.get("DATABASE_URL")
    if not url:
        sys.exit("Set DATABASE_URL (use the direct, non-pooled connection string for loading).")

    docs, chunks = load_inputs(args.sample)
    print(f"{len(docs)} documents, {len(chunks)} chunks")

    async with await psycopg.AsyncConnection.connect(url) as conn:
        if args.schema:
            await conn.execute((ROOT / "ingestion" / "sql" / "schema.sql").read_text())
            await conn.commit()
            print("schema applied")

        cur = await conn.execute("SELECT id FROM chunks WHERE embedding IS NOT NULL")
        have = {r[0] for r in await cur.fetchall()}
        todo = [c for c in chunks if c["id"] not in have]
        vectors = {} if args.skip_embeddings else await embed_all(todo)

        async with conn.transaction():
            for d in docs:
                await conn.execute(
                    """INSERT INTO documents (doc_id, company, ticker, sector, fiscal_year, title, pages, page_size, source, source_url)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                       ON CONFLICT (doc_id) DO UPDATE SET company=EXCLUDED.company, title=EXCLUDED.title,
                         pages=EXCLUDED.pages, page_size=EXCLUDED.page_size""",
                    (d["doc_id"], d["company"], d.get("ticker"), d.get("sector"), d["fiscal_year"], d["title"],
                     d["pages"], json.dumps(d["page_size"]), d.get("source"), d.get("source_url")))
                for page, blocks in d["layout"].items():
                    await conn.execute(
                        "INSERT INTO pages (doc_id, page, blocks) VALUES (%s,%s,%s) "
                        "ON CONFLICT (doc_id, page) DO UPDATE SET blocks = EXCLUDED.blocks",
                        (d["doc_id"], int(page), json.dumps(blocks)))
            for c in chunks:
                header = contextual_header(c["company"], c["fiscal_year"], c["section"], c["page"])
                vec = vectors.get(c["id"])
                lit = "[" + ",".join(f"{x:.6f}" for x in vec) + "]" if vec else None
                await conn.execute(
                    """INSERT INTO chunks (id, doc_id, company, fiscal_year, section, page, kind, content, header, rows, bbox, embedding)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::vector)
                       ON CONFLICT (id) DO UPDATE SET content=EXCLUDED.content, header=EXCLUDED.header,
                         rows=EXCLUDED.rows, bbox=EXCLUDED.bbox,
                         embedding=COALESCE(EXCLUDED.embedding, chunks.embedding)""",
                    (c["id"], c["doc_id"], c["company"], c["fiscal_year"], c["section"], c["page"], c["kind"],
                     c["text"], header, json.dumps(c.get("rows")) if c.get("rows") else None,
                     json.dumps(c["bbox"]), lit))
            for tenant, doc_id in grants_for(docs):
                await conn.execute("INSERT INTO document_grants VALUES (%s,%s) ON CONFLICT DO NOTHING", (tenant, doc_id))
        cur = await conn.execute("SELECT * FROM corpus_stats()")
        print("loaded:", await cur.fetchone())


if __name__ == "__main__":
    asyncio.run(main())
