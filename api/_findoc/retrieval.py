"""Hybrid retrieval: vector + lexical, fused with Reciprocal Rank Fusion,
then an optional listwise LLM rerank of the top candidates.

Tenant scope is applied *before* any scoring:
  * Postgres mode: row-level security policies filter rows inside the
    vector and full-text queries themselves (see stores.PgStore).
  * Demo mode: the in-memory store restricts the candidate set to the
    tenant's granted documents before BM25 / cosine scoring runs.
The reranker and the answer generator only ever see chunks that survived
that filter, and the result cache is keyed by tenant.
"""
from __future__ import annotations

import json
import re
import time
from collections import OrderedDict
from dataclasses import asdict, dataclass

from . import llm
from .config import settings


@dataclass(frozen=True)
class RetrievalConfig:
    name: str
    label: str
    vector: bool
    lexical: bool
    contextual: bool
    rerank: bool


CONFIGS: dict[str, RetrievalConfig] = {
    c.name: c
    for c in [
        RetrievalConfig("bm25", "BM25 only", False, True, False, False),
        RetrievalConfig("vector", "Vector only", True, False, False, False),
        RetrievalConfig("hybrid", "+ BM25 with RRF", True, True, False, False),
        RetrievalConfig("hybrid_ctx", "+ contextual headers", True, True, True, False),
        RetrievalConfig("full", "+ rerank (full system)", True, True, True, True),
        # Keyless variants: lexical only, so they run without any API key.
        RetrievalConfig("bm25_ctx", "BM25 + contextual headers", False, True, True, False),
        RetrievalConfig("bm25_ctx_rerank", "BM25 + headers + rerank", False, True, True, True),
    ]
}
ABLATION_ORDER = ["vector", "hybrid", "hybrid_ctx", "full"]


def rrf(rankings: list[list[str]], k: int = 60) -> list[tuple[str, float]]:
    """Reciprocal Rank Fusion.

    Each retriever contributes 1 / (k + rank) for every id it returned.
    Ranks, not raw scores, are fused because cosine similarity and BM25 /
    ts_rank live on incomparable scales; RRF needs no score calibration.
    """
    scores: dict[str, float] = {}
    for ranking in rankings:
        for rank, cid in enumerate(ranking, start=1):
            scores[cid] = scores.get(cid, 0.0) + 1.0 / (k + rank)
    return sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))


RERANK_SYSTEM = (
    "You rank passages from financial reports by how directly they answer a question. "
    "Prefer passages from the company and fiscal year the question names. Reply with JSON only."
)


async def llm_rerank(question: str, candidates: list[dict], top_n: int) -> tuple[list[str], str | None]:
    labels = {f"C{i + 1}": c["id"] for i, c in enumerate(candidates)}
    lines = []
    for i, c in enumerate(candidates):
        snippet = re.sub(r"\s+", " ", c["text"])[:450]
        lines.append(f"C{i + 1}: {c['header']} {snippet}")
    prompt = (
        f"Question: {question}\n\nPassages:\n" + "\n".join(lines) +
        f'\n\nReturn {{"ranking": [...]}} listing the {top_n} most useful passage labels, best first.'
    )
    res = await llm.generate(prompt, system=RERANK_SYSTEM, temperature=0.0, max_tokens=200, json_mode=True)
    try:
        raw = res.text.strip().strip("`")
        raw = raw[raw.find("{"): raw.rfind("}") + 1]
        order = [labels[x] for x in json.loads(raw).get("ranking", []) if x in labels]
    except (ValueError, AttributeError):
        order = []
    seen, out = set(), []
    for cid in order + [c["id"] for c in candidates]:
        if cid not in seen:
            seen.add(cid)
            out.append(cid)
    return out[:top_n], res.provider


class ResultCache:
    """Tiny in-process LRU. Keys always include the tenant id."""

    def __init__(self, size: int = 256):
        self.size, self.data = size, OrderedDict()

    def get(self, key):
        if key in self.data:
            self.data.move_to_end(key)
            return self.data[key]
        return None

    def put(self, key, value):
        self.data[key] = value
        self.data.move_to_end(key)
        while len(self.data) > self.size:
            self.data.popitem(last=False)


cache = ResultCache()


async def retrieve(store, tenant_id: str, question: str, cfg: RetrievalConfig, use_cache: bool = True) -> dict:
    key = (tenant_id, cfg.name, " ".join(question.lower().split()))
    if use_cache and (hit := cache.get(key)):
        return {**hit, "cached": True}

    timings: dict[str, int] = {}
    notes: list[str] = []
    t0 = time.perf_counter()

    qvec = None
    if cfg.vector:
        try:
            qvec = (await llm.embed([question]))[0]
        except llm.AllProvidersFailed:
            notes.append("Embedding unavailable on every Gemini key: fell back to lexical search only.")
        timings["embed_ms"] = round((time.perf_counter() - t0) * 1000)

    t1 = time.perf_counter()
    vec_ranked, lex_ranked = await store.search(
        tenant_id, question, qvec,
        lexical=cfg.lexical or qvec is None,
        contextual=cfg.contextual,
        limit=settings.candidates_per_retriever,
    )
    if cfg.vector and qvec is not None and not vec_ranked and store.mode == "demo":
        notes.append("Sample corpus has no stored embeddings yet: run ingestion/embed_corpus.py. Using lexical search.")
    timings["search_ms"] = round((time.perf_counter() - t1) * 1000)

    rankings = [r for r in ([c for c, _ in vec_ranked], [c for c, _ in lex_ranked]) if r]
    fused = rrf(rankings, settings.rrf_k)
    pool_ids = [cid for cid, _ in fused[: settings.rerank_pool]]
    pool = await store.get_chunks(tenant_id, pool_ids, contextual=True)
    by_id = {c["id"]: c for c in pool}
    pool = [by_id[i] for i in pool_ids if i in by_id]

    reranker = None
    final_ids = pool_ids[: settings.final_k]
    if cfg.rerank and pool:
        t2 = time.perf_counter()
        try:
            final_ids, reranker = await llm_rerank(question, pool, settings.final_k)
        except llm.AllProvidersFailed:
            notes.append("Reranker unavailable: kept the fused order.")
        timings["rerank_ms"] = round((time.perf_counter() - t2) * 1000)

    vec_rank = {c: i + 1 for i, (c, _) in enumerate(vec_ranked)}
    lex_rank = {c: i + 1 for i, (c, _) in enumerate(lex_ranked)}
    fused_rank = {c: i + 1 for i, (c, _) in enumerate(fused)}
    fused_score = dict(fused)
    final = []
    for pos, cid in enumerate(final_ids, start=1):
        c = by_id.get(cid)
        if not c:
            continue
        final.append({
            **c,
            "rank": pos,
            "vector_rank": vec_rank.get(cid),
            "lexical_rank": lex_rank.get(cid),
            "fused_rank": fused_rank.get(cid),
            "rrf_score": round(fused_score.get(cid, 0.0), 5),
        })

    timings["retrieval_total_ms"] = round((time.perf_counter() - t0) * 1000)
    result = {
        "config": asdict(cfg),
        "chunks": final,
        "candidates": len(fused),
        "vector_hits": len(vec_ranked),
        "lexical_hits": len(lex_ranked),
        "reranker": reranker,
        "notes": notes,
        "timings": timings,
        "cached": False,
    }
    if use_cache:
        cache.put(key, result)
    return result
