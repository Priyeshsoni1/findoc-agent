"""Tenant isolation in demo mode: scope is applied before scoring."""
import asyncio

from _findoc.retrieval import CONFIGS, retrieve
from _findoc.stores import demo_store
from _findoc.tenants import DEMO_TENANTS, sign, verify


def run(coro):
    return asyncio.run(coro)


def test_every_tenant_only_retrieves_granted_companies():
    store = demo_store()
    questions = ["net income revenue", "Kestrel Motors recall braking", "Aurelia Bank CET1 ratio", "Helios Power curtailment"]
    for tenant, meta in DEMO_TENANTS.items():
        for q in questions:
            res = run(retrieve(store, tenant, q, CONFIGS["bm25_ctx"], use_cache=False))
            assert all(c["company"] in meta["companies"] for c in res["chunks"]), (tenant, q)


def test_unknown_tenant_sees_nothing():
    store = demo_store()
    res = run(retrieve(store, "nobody", "net income", CONFIGS["bm25_ctx"], use_cache=False))
    assert res["chunks"] == []
    assert run(store.list_documents("nobody")) == []


def test_out_of_scope_page_is_not_served():
    store = demo_store()
    assert run(store.get_page("harbor-research", "hlpw-fy2024", 1)) is None
    assert run(store.get_page("harbor-research", "kstm-fy2024", 1)) is not None


def test_cache_is_keyed_by_tenant():
    store = demo_store()
    q = "What was net income in FY2024?"
    a = run(retrieve(store, "harbor-research", q, CONFIGS["bm25_ctx"]))
    b = run(retrieve(store, "northwind-capital", q, CONFIGS["bm25_ctx"]))
    assert {c["company"] for c in a["chunks"]} <= {"Kestrel Motors"}
    assert "Kestrel Motors" not in {c["company"] for c in b["chunks"]}


def test_tenant_tokens_are_signed():
    tok = sign("atlas-fund")
    assert verify(tok) == "atlas-fund"
    assert verify("atlas-fund.deadbeef") is None
    assert verify("atlas-fund") is None
    assert verify(None) is None
