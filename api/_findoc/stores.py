"""Chunk stores.

PgStore    PostgreSQL with pgvector + full-text search + row-level security.
DemoStore  In-memory store over the bundled sample corpus (BM25 + optional
           precomputed vectors). Mirrors the RLS contract: the tenant's
           granted documents are resolved first and scoring only ever sees
           those chunks.
"""
from __future__ import annotations

import json
import math
import re
from collections import Counter
from functools import lru_cache

from .config import DATA_DIR, settings
from .tenants import DEMO_TENANTS
from .text import STOPWORDS, contextual_header, tokenize


def _header(c: dict) -> str:
    return contextual_header(c["company"], c["fiscal_year"], c["section"], c["page"])


def _public_chunk(c: dict) -> dict:
    return {
        "id": c["id"], "doc_id": c["doc_id"], "company": c["company"],
        "fiscal_year": c["fiscal_year"], "section": c["section"], "page": c["page"],
        "kind": c["kind"], "text": c["text"], "bbox": c["bbox"], "rows": c.get("rows"),
        "header": _header(c),
    }


# --------------------------------------------------------------------------- demo
class DemoStore:
    mode = "demo"

    def __init__(self, corpus: dict, embeddings: dict | None = None):
        self.docs = {d["doc_id"]: d for d in corpus["documents"]}
        self.chunks = {c["id"]: c for c in corpus["chunks"]}
        self.embeddings = embeddings or {}
        self.tok = {
            False: {cid: tokenize(c["text"]) for cid, c in self.chunks.items()},
            True: {cid: tokenize(_header(c) + " " + c["text"]) for cid, c in self.chunks.items()},
        }
        self.tf = {mode: {cid: Counter(t) for cid, t in d.items()} for mode, d in self.tok.items()}

    # Tenant scope ----------------------------------------------------------
    def _granted_docs(self, tenant_id: str) -> set[str]:
        t = DEMO_TENANTS.get(tenant_id)
        if not t:
            return set()
        return {d for d, doc in self.docs.items() if doc["company"] in t["companies"]}

    def _scoped_ids(self, tenant_id: str) -> list[str]:
        allowed = self._granted_docs(tenant_id)
        return [cid for cid, c in self.chunks.items() if c["doc_id"] in allowed]

    # Retrieval -------------------------------------------------------------
    def _bm25(self, ids: list[str], query: str, contextual: bool, limit: int, k1=1.4, b=0.75):
        q = tokenize(query)
        if not q or not ids:
            return []
        tf = self.tf[contextual]
        lens = {cid: len(self.tok[contextual][cid]) for cid in ids}
        avg = sum(lens.values()) / len(ids)
        n = len(ids)
        df = Counter()
        for cid in ids:
            df.update(set(tf[cid]) & set(q))
        scores = []
        for cid in ids:
            s = 0.0
            for term in q:
                f = tf[cid].get(term)
                if not f:
                    continue
                idf = math.log(1 + (n - df[term] + 0.5) / (df[term] + 0.5))
                s += idf * f * (k1 + 1) / (f + k1 * (1 - b + b * lens[cid] / avg))
            if s > 0:
                scores.append((cid, s))
        scores.sort(key=lambda x: (-x[1], x[0]))
        return scores[:limit]

    def _cosine(self, ids, qvec, contextual, limit):
        key = "ctx" if contextual else "raw"
        out = []
        for cid in ids:
            v = self.embeddings.get(cid, {}).get(key)
            if v:
                out.append((cid, sum(a * b for a, b in zip(qvec, v))))
        out.sort(key=lambda x: (-x[1], x[0]))
        return out[:limit]

    async def search(self, tenant_id, query, qvec, lexical, contextual, limit):
        ids = self._scoped_ids(tenant_id)  # scope first, then score
        vec = self._cosine(ids, qvec, contextual, limit) if qvec is not None else []
        lex = self._bm25(ids, query, contextual, limit) if lexical else []
        return vec, lex

    async def get_chunks(self, tenant_id, ids, contextual=True):
        allowed = self._granted_docs(tenant_id)
        return [_public_chunk(self.chunks[i]) for i in ids if i in self.chunks and self.chunks[i]["doc_id"] in allowed]

    # Library / viewer --------------------------------------------------------
    async def list_documents(self, tenant_id):
        allowed = self._granted_docs(tenant_id)
        out = []
        for d in self.docs.values():
            if d["doc_id"] in allowed:
                n = sum(1 for c in self.chunks.values() if c["doc_id"] == d["doc_id"])
                out.append({k: v for k, v in d.items() if k != "layout"} | {"chunks": n})
        return sorted(out, key=lambda d: (d["company"], -d["fiscal_year"]))

    async def get_page(self, tenant_id, doc_id, page):
        if doc_id not in self._granted_docs(tenant_id):
            return None
        d = self.docs[doc_id]
        blocks = d["layout"].get(str(page))
        if blocks is None:
            return None
        return {"doc_id": doc_id, "page": page, "pages": d["pages"], "page_size": d["page_size"],
                "title": d["title"], "company": d["company"], "fiscal_year": d["fiscal_year"], "blocks": blocks}

    async def stats(self, tenant_id=None):
        return {"documents": len(self.docs), "chunks": len(self.chunks),
                "companies": len({d["company"] for d in self.docs.values()}),
                "vectors": sum(1 for c in self.chunks if c in self.embeddings)}

    async def probe_isolation(self, tenant_id):
        """Count chunks retrievable for this tenant vs. the corpus total."""
        visible = len(self._scoped_ids(tenant_id))
        return {"visible_chunks": visible, "total_chunks": len(self.chunks)}


@lru_cache(maxsize=1)
def demo_store() -> DemoStore:
    corpus = json.loads((DATA_DIR / "sample_corpus.json").read_text())
    emb_path = DATA_DIR / "sample_embeddings.json"
    embeddings = json.loads(emb_path.read_text()) if emb_path.exists() else {}
    return DemoStore(corpus, embeddings)


# ----------------------------------------------------------------------- postgres
_IDENT = re.compile(r"^[a-z_][a-z0-9_]*$")


def _or_tsquery(question: str) -> str:
    words = [w for w in re.findall(r"[a-z0-9]+", question.lower()) if w not in STOPWORDS and len(w) > 1]
    words = [w[2:] if w.startswith("fy") and w[2:].isdigit() else w for w in words]
    return " | ".join(dict.fromkeys(words))


def _vec_literal(v: list[float]) -> str:
    return "[" + ",".join(f"{x:.6f}" for x in v) + "]"


class PgStore:
    """Every query runs inside a transaction that

    1. switches to the unprivileged APP_DB_ROLE (no BYPASSRLS), and
    2. sets `app.tenant_id` with set_config(..., is_local => true),

    so the RLS policies on documents / chunks filter rows inside the vector
    and full-text queries themselves. Nothing outside the tenant's grants can
    come back from the database, so nothing outside them can reach the
    reranker, the LLM, or the cache.
    """

    mode = "postgres"

    def __init__(self, url: str, role: str):
        if not _IDENT.match(role):
            raise ValueError("APP_DB_ROLE must be a plain identifier")
        self.url, self.role = url, role

    async def _run(self, tenant_id: str, fn):
        import psycopg  # imported lazily so demo mode needs no driver
        from psycopg.rows import dict_row

        async with await psycopg.AsyncConnection.connect(
            self.url, row_factory=dict_row, prepare_threshold=None
        ) as conn:
            async with conn.transaction():
                await conn.execute(f"SET LOCAL ROLE {self.role}")
                await conn.execute("SELECT set_config('app.tenant_id', %s, true)", (tenant_id,))
                return await fn(conn)

    async def search(self, tenant_id, query, qvec, lexical, contextual, limit):
        async def fn(conn):
            vec, lex = [], []
            if qvec is not None:
                # pgvector >= 0.8: keep scanning the HNSW graph when RLS filters
                # out neighbours, so filtered queries still return `limit` rows.
                try:
                    async with conn.transaction():
                        await conn.execute("SET LOCAL hnsw.iterative_scan = relaxed_order")
                except Exception:
                    pass
                lit = _vec_literal(qvec)
                cur = await conn.execute(
                    "SELECT id, 1 - (embedding <=> %s::vector) AS score FROM chunks "
                    "WHERE embedding IS NOT NULL ORDER BY embedding <=> %s::vector LIMIT %s",
                    (lit, lit, limit),
                )
                vec = [(r["id"], float(r["score"])) for r in await cur.fetchall()]
            if lexical:
                tsq = _or_tsquery(query)
                if tsq:
                    cur = await conn.execute(
                        "SELECT id, ts_rank_cd(tsv, q, 32) AS score "
                        "FROM chunks, to_tsquery('english', %s) q WHERE tsv @@ q "
                        "ORDER BY score DESC, id LIMIT %s",
                        (tsq, limit),
                    )
                    lex = [(r["id"], float(r["score"])) for r in await cur.fetchall()]
            return vec, lex

        return await self._run(tenant_id, fn)

    async def get_chunks(self, tenant_id, ids, contextual=True):
        if not ids:
            return []

        async def fn(conn):
            cur = await conn.execute(
                "SELECT id, doc_id, company, fiscal_year, section, page, kind, content AS text, bbox, rows "
                "FROM chunks WHERE id = ANY(%s)", (ids,))
            return [_public_chunk(r) for r in await cur.fetchall()]

        return await self._run(tenant_id, fn)

    async def list_documents(self, tenant_id):
        async def fn(conn):
            cur = await conn.execute(
                "SELECT d.doc_id, d.company, d.ticker, d.sector, d.fiscal_year, d.title, d.pages, "
                "d.page_size, d.source, (SELECT count(*) FROM chunks c WHERE c.doc_id = d.doc_id) AS chunks "
                "FROM documents d ORDER BY d.company, d.fiscal_year DESC")
            return await cur.fetchall()

        return await self._run(tenant_id, fn)

    async def get_page(self, tenant_id, doc_id, page):
        async def fn(conn):
            cur = await conn.execute(
                "SELECT d.doc_id, d.title, d.company, d.fiscal_year, d.pages, d.page_size, p.blocks "
                "FROM documents d JOIN pages p ON p.doc_id = d.doc_id "
                "WHERE d.doc_id = %s AND p.page = %s", (doc_id, page))
            row = await cur.fetchone()
            return dict(row) | {"page": page} if row else None

        return await self._run(tenant_id, fn)

    async def stats(self, tenant_id=None):
        import psycopg
        from psycopg.rows import dict_row

        # Corpus totals come from a SECURITY DEFINER function that returns counts only.
        async with await psycopg.AsyncConnection.connect(self.url, row_factory=dict_row) as conn:
            cur = await conn.execute("SELECT * FROM corpus_stats()")
            return dict(await cur.fetchone())

    async def probe_isolation(self, tenant_id):
        async def fn(conn):
            cur = await conn.execute("SELECT count(*) AS n FROM chunks")
            return (await cur.fetchone())["n"]

        visible = await self._run(tenant_id, fn)
        total = (await self.stats())["chunks"]
        return {"visible_chunks": visible, "total_chunks": total}


def get_store():
    if settings.mode == "postgres":
        return PgStore(settings.database_url, settings.app_db_role)
    return demo_store()
