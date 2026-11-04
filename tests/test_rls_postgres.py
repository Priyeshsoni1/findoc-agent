"""Row-level security against a real database. Skipped unless DATABASE_URL is set
and the sample corpus has been loaded (python ingestion/load_postgres.py --sample --schema)."""
import asyncio
import os

import pytest

from _findoc.config import settings
from _findoc.retrieval import CONFIGS, retrieve
from _findoc.stores import PgStore
from _findoc.tenants import DEMO_TENANTS

pytestmark = pytest.mark.skipif(not os.getenv("DATABASE_URL"), reason="DATABASE_URL not set")


def run(coro):
    return asyncio.run(coro)


def store():
    return PgStore(os.environ["DATABASE_URL"], settings.app_db_role)


def test_rls_filters_inside_retrieval():
    s = store()
    for tenant, meta in DEMO_TENANTS.items():
        res = run(retrieve(s, tenant, "net income revenue risk", CONFIGS["bm25_ctx"], use_cache=False))
        assert res["chunks"], tenant
        assert all(c["company"] in meta["companies"] for c in res["chunks"])


def test_direct_lookup_of_foreign_chunk_returns_nothing():
    s = store()
    assert run(s.get_chunks("harbor-research", ["hlpw-fy2024-p4-b1"])) == []
    assert run(s.get_page("harbor-research", "hlpw-fy2024", 4)) is None


def test_missing_tenant_setting_fails_closed():
    import psycopg

    async def go():
        async with await psycopg.AsyncConnection.connect(os.environ["DATABASE_URL"]) as conn:
            async with conn.transaction():
                await conn.execute(f"SET LOCAL ROLE {settings.app_db_role}")
                cur = await conn.execute("SELECT count(*) FROM chunks")
                return (await cur.fetchone())[0]

    assert run(go()) == 0
