"""Tenant tokens.

A tenant token is `<tenant_id>.<hmac>` signed with TENANT_SIGNING_SECRET.
The API never trusts a tenant id sent in plain text: it verifies the
signature and only then hands the tenant id to the database session, where
row-level security does the actual filtering.

In production you would swap this for your identity provider's JWT and read
the tenant claim from it; the retrieval layer does not change.
"""
from __future__ import annotations

import hashlib
import hmac

from .config import settings

# Demo tenants and the documents each one is granted. In Postgres mode the
# same grants live in the `document_grants` table (see ingestion/sql/schema.sql).
DEMO_TENANTS = {
    "northwind-capital": {
        "name": "Northwind Capital",
        "role": "Energy & banking desk",
        "companies": ["Helios Power", "Aurelia Bank"],
    },
    "harbor-research": {
        "name": "Harbor Research",
        "role": "Autos analyst",
        "companies": ["Kestrel Motors"],
    },
    "atlas-fund": {
        "name": "Atlas Fund",
        "role": "Generalist PM (all coverage)",
        "companies": ["Helios Power", "Aurelia Bank", "Kestrel Motors"],
    },
}


def sign(tenant_id: str) -> str:
    mac = hmac.new(settings.tenant_secret.encode(), tenant_id.encode(), hashlib.sha256)
    return f"{tenant_id}.{mac.hexdigest()[:32]}"


def verify(token: str | None) -> str | None:
    if not token or "." not in token:
        return None
    tenant_id, _, sig = token.rpartition(".")
    expected = sign(tenant_id).rpartition(".")[2]
    if hmac.compare_digest(sig, expected):
        return tenant_id
    return None
