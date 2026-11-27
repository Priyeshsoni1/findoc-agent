"""FinDoc Intelligence API (FastAPI), deployed as a Vercel Python function.

All routes live under /api. vercel.json rewrites /api/* to this file.
Run locally:  uvicorn api.index:app --reload --port 8000
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from fastapi import APIRouter, FastAPI, Header, HTTPException  # noqa: E402
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402
from pydantic import BaseModel, Field  # noqa: E402

from _findoc import llm  # noqa: E402
from _findoc.answer import answer as generate_answer  # noqa: E402
from _findoc.config import DATA_DIR, settings  # noqa: E402
from _findoc.retrieval import CONFIGS, retrieve  # noqa: E402
from _findoc.stores import get_store  # noqa: E402
from _findoc.tenants import DEMO_TENANTS, sign, verify  # noqa: E402

app = FastAPI(
    title="FinDoc Intelligence API",
    version="1.0.0",
    description="Cited Q&A over financial reports: hybrid retrieval, reranking and row-level access control.",
    docs_url="/api/docs",
    redoc_url="/api/redoc",
    openapi_url="/api/openapi.json",
)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
router = APIRouter(prefix="/api")


def tenant_from(token: str | None) -> str:
    tenant = verify(token)
    if not tenant:
        raise HTTPException(status_code=401, detail="Missing or invalid tenant token")
    return tenant


class AskBody(BaseModel):
    question: str = Field(min_length=3, max_length=600)
    config: str = "full"


@router.get("/health")
async def health():
    return {"ok": True, "mode": settings.mode, "providers": llm.provider_status()}


@router.get("/tenants")
async def tenants():
    return [
        {"id": tid, "token": sign(tid), **meta}
        for tid, meta in DEMO_TENANTS.items()
    ]


@router.get("/stats")
async def stats():
    return await get_store().stats()


@router.get("/documents")
async def documents(x_tenant_token: str | None = Header(default=None)):
    tenant = tenant_from(x_tenant_token)
    return await get_store().list_documents(tenant)


@router.get("/documents/{doc_id}/pages/{page}")
async def page(doc_id: str, page: int, x_tenant_token: str | None = Header(default=None)):
    tenant = tenant_from(x_tenant_token)
    data = await get_store().get_page(tenant, doc_id, page)
    if not data:
        # Same response whether the page is missing or out of scope: no existence leak.
        raise HTTPException(status_code=404, detail="Not found")
    return data


@router.post("/ask")
async def ask(body: AskBody, x_tenant_token: str | None = Header(default=None)):
    tenant = tenant_from(x_tenant_token)
    cfg = CONFIGS.get(body.config)
    if not cfg:
        raise HTTPException(status_code=400, detail=f"Unknown config. Use one of {list(CONFIGS)}")
    t0 = time.perf_counter()
    ret = await retrieve(get_store(), tenant, body.question, cfg)
    ans = await generate_answer(body.question, ret["chunks"])
    total_ms = round((time.perf_counter() - t0) * 1000)
    return {
        "question": body.question,
        "tenant": tenant,
        **ans,
        "sources": ret["chunks"],
        "retrieval": {k: v for k, v in ret.items() if k != "chunks"},
        "timings": {**ret["timings"], "generation_ms": ans["generation_ms"], "total_ms": total_ms},
    }


@router.post("/search")
async def search(body: AskBody, x_tenant_token: str | None = Header(default=None)):
    tenant = tenant_from(x_tenant_token)
    cfg = CONFIGS.get(body.config, CONFIGS["full"])
    return await retrieve(get_store(), tenant, body.question, cfg, use_cache=False)


@router.get("/eval")
async def eval_results():
    path = DATA_DIR / "eval_results.json"
    if not path.exists():
        return {"available": False}
    return {"available": True, **json.loads(path.read_text())}


@router.get("/security/probe")
async def security_probe(x_tenant_token: str | None = Header(default=None)):
    """Live isolation check: what can this tenant retrieve, and can it reach
    a chunk from a document it was never granted?"""
    tenant = tenant_from(x_tenant_token)
    store = get_store()
    counts = await store.probe_isolation(tenant)
    granted = set(DEMO_TENANTS.get(tenant, {}).get("companies", []))
    others = [c for t in DEMO_TENANTS.values() for c in t["companies"] if c not in granted]
    probe = None
    if others:
        target = sorted(set(others))[0]
        q = f"{target} net income revenue risk factors"
        res = await retrieve(store, tenant, q, CONFIGS["bm25_ctx"], use_cache=False)
        leaked = [c["id"] for c in res["chunks"] if c["company"] == target]
        probe = {"target_company": target, "query": q, "returned": len(res["chunks"]),
                 "out_of_scope_returned": len(leaked), "passed": not leaked}
    return {"tenant": tenant, "mode": settings.mode, **counts, "granted_companies": sorted(granted), "probe": probe}


app.include_router(router)
