"""Runtime configuration, read once from environment variables.

Every setting has a safe default so the app boots in demo mode with no
configuration at all (bundled sample corpus, extractive answers).
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent.parent / "_data"


def _collect_gemini_keys() -> list[str]:
    """Collect Gemini keys in priority order.

    Supported forms (all optional, combined and de-duplicated):
      GEMINI_API_KEYS=key1,key2,key3
      GEMINI_API_KEY=key1
      GEMINI_API_KEY_1=..., GEMINI_API_KEY_2=..., ... GEMINI_API_KEY_9=...
    """
    keys: list[str] = []
    raw = os.getenv("GEMINI_API_KEYS", "")
    keys += [k.strip() for k in raw.replace(";", ",").split(",") if k.strip()]
    if os.getenv("GEMINI_API_KEY"):
        keys.append(os.environ["GEMINI_API_KEY"].strip())
    for i in range(1, 10):
        v = os.getenv(f"GEMINI_API_KEY_{i}")
        if v:
            keys.append(v.strip())
    seen: set[str] = set()
    ordered = []
    for k in keys:
        if k not in seen:
            seen.add(k)
            ordered.append(k)
    return ordered


@dataclass(frozen=True)
class Settings:
    gemini_keys: list[str] = field(default_factory=_collect_gemini_keys)
    gemini_model: str = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
    gemini_embed_model: str = os.getenv("GEMINI_EMBED_MODEL", "gemini-embedding-001")
    embed_dim: int = int(os.getenv("EMBED_DIM", "768"))

    openrouter_key: str = os.getenv("OPENROUTER_API_KEY", "").strip()
    openrouter_model: str = os.getenv(
        "OPENROUTER_MODEL", "meta-llama/llama-3.3-70b-instruct:free"
    )

    database_url: str = os.getenv("DATABASE_URL", "").strip()
    app_db_role: str = os.getenv("APP_DB_ROLE", "findoc_app")

    tenant_secret: str = os.getenv("TENANT_SIGNING_SECRET", "dev-only-change-me")
    request_timeout: float = float(os.getenv("LLM_TIMEOUT_SECONDS", "25"))

    rrf_k: int = 60
    candidates_per_retriever: int = 50
    rerank_pool: int = 20
    final_k: int = 5

    @property
    def mode(self) -> str:
        return "postgres" if self.database_url else "demo"


settings = Settings()
