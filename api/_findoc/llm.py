"""LLM access with ordered failover.

Generation:  Gemini key 1 -> Gemini key 2 -> ... -> OpenRouter (free model)
Embeddings:  Gemini key 1 -> Gemini key 2 -> ...   (never another provider)

Embeddings deliberately do NOT fall back to a different provider: the corpus
was indexed with one embedding model, and a query vector from any other model
lives in a different vector space. If every Gemini key fails, retrieval
degrades to full-text search only, which is still correct, just less recall.

A key that fails with a quota / auth / server error is put on a short
cooldown so the next request in the same warm instance skips it immediately.
"""
from __future__ import annotations

import base64
import time
from dataclasses import dataclass

import httpx

from .config import settings

GEMINI_BASE = "https://generativelanguage.googleapis.com/v1beta"
OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"

RETRYABLE = {401, 403, 408, 409, 429, 500, 502, 503, 504}
COOLDOWN_SECONDS = 60.0

_cooldown_until: dict[str, float] = {}


class AllProvidersFailed(RuntimeError):
    pass


@dataclass
class LLMResult:
    text: str
    provider: str  # e.g. "gemini#1", "gemini#2", "openrouter"
    model: str
    attempts: list[dict]


def _mask(i: int) -> str:
    return f"gemini#{i + 1}"


def _available_keys() -> list[tuple[int, str]]:
    now = time.time()
    keys = list(enumerate(settings.gemini_keys))
    ready = [(i, k) for i, k in keys if _cooldown_until.get(k, 0) <= now]
    cooling = [(i, k) for i, k in keys if _cooldown_until.get(k, 0) > now]
    # Cooling keys are still tried last rather than skipped entirely.
    return ready + cooling


def _cool(key: str) -> None:
    _cooldown_until[key] = time.time() + COOLDOWN_SECONDS


async def generate(
    prompt: str,
    system: str = "",
    temperature: float = 0.1,
    max_tokens: int = 1200,
    json_mode: bool = False,
    images: list[bytes] | None = None,
) -> LLMResult:
    """Generate text. `images` (PNG bytes) are sent alongside the prompt,
    which the ingestion pipeline uses to read complex tables visually."""
    b64 = [base64.b64encode(i).decode() for i in (images or [])]
    attempts: list[dict] = []
    if not settings.gemini_keys and not settings.openrouter_key:
        raise AllProvidersFailed("no LLM provider configured")
    timeout = httpx.Timeout(settings.request_timeout)

    async with httpx.AsyncClient(timeout=timeout) as client:
        for idx, key in _available_keys():
            body: dict = {
                "contents": [{"role": "user", "parts": [{"text": prompt}] + [
                    {"inline_data": {"mime_type": "image/png", "data": d}} for d in b64
                ]}],
                "generationConfig": {
                    "temperature": temperature,
                    "maxOutputTokens": max_tokens,
                },
            }
            if system:
                body["systemInstruction"] = {"parts": [{"text": system}]}
            if json_mode:
                body["generationConfig"]["responseMimeType"] = "application/json"
            url = f"{GEMINI_BASE}/models/{settings.gemini_model}:generateContent"
            t0 = time.perf_counter()
            try:
                r = await client.post(url, json=body, headers={"x-goog-api-key": key})
                ms = round((time.perf_counter() - t0) * 1000)
                if r.status_code == 200:
                    data = r.json()
                    parts = (
                        data.get("candidates", [{}])[0]
                        .get("content", {})
                        .get("parts", [])
                    )
                    text = "".join(p.get("text", "") for p in parts).strip()
                    if text:
                        attempts.append({"provider": _mask(idx), "ok": True, "ms": ms})
                        return LLMResult(text, _mask(idx), settings.gemini_model, attempts)
                    attempts.append({"provider": _mask(idx), "ok": False, "ms": ms, "error": "empty response"})
                    continue
                attempts.append({"provider": _mask(idx), "ok": False, "ms": ms, "error": f"HTTP {r.status_code}"})
                if r.status_code in RETRYABLE:
                    _cool(key)
            except httpx.HTTPError as exc:
                attempts.append({"provider": _mask(idx), "ok": False, "error": type(exc).__name__})
                _cool(key)

        if settings.openrouter_key:
            messages = []
            if system:
                messages.append({"role": "system", "content": system})
            if b64:
                messages.append({"role": "user", "content": [{"type": "text", "text": prompt}] + [
                    {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{d}"}} for d in b64
                ]})
            else:
                messages.append({"role": "user", "content": prompt})
            body = {
                "model": settings.openrouter_model,
                "messages": messages,
                "temperature": temperature,
                "max_tokens": max_tokens,
            }
            if json_mode:
                body["response_format"] = {"type": "json_object"}
            t0 = time.perf_counter()
            try:
                r = await client.post(
                    OPENROUTER_URL,
                    json=body,
                    headers={
                        "Authorization": f"Bearer {settings.openrouter_key}",
                        "HTTP-Referer": "https://github.com/findoc-intelligence",
                        "X-Title": "FinDoc Intelligence",
                    },
                )
                ms = round((time.perf_counter() - t0) * 1000)
                if r.status_code == 200:
                    text = r.json()["choices"][0]["message"]["content"].strip()
                    attempts.append({"provider": "openrouter", "ok": True, "ms": ms})
                    return LLMResult(text, "openrouter", settings.openrouter_model, attempts)
                attempts.append({"provider": "openrouter", "ok": False, "ms": ms, "error": f"HTTP {r.status_code}"})
            except (httpx.HTTPError, KeyError, IndexError) as exc:
                attempts.append({"provider": "openrouter", "ok": False, "error": type(exc).__name__})

    raise AllProvidersFailed(str(attempts))


async def embed(texts: list[str], task: str = "RETRIEVAL_QUERY") -> list[list[float]]:
    """Embed texts with the single configured Gemini embedding model.

    task: RETRIEVAL_QUERY for questions, RETRIEVAL_DOCUMENT for chunks.
    """
    if not settings.gemini_keys:
        raise AllProvidersFailed("no Gemini keys configured")
    model = settings.gemini_embed_model
    url = f"{GEMINI_BASE}/models/{model}:batchEmbedContents"
    body = {
        "requests": [
            {
                "model": f"models/{model}",
                "content": {"parts": [{"text": t}]},
                "taskType": task,
                "outputDimensionality": settings.embed_dim,
            }
            for t in texts
        ]
    }
    errors = []
    async with httpx.AsyncClient(timeout=httpx.Timeout(settings.request_timeout)) as client:
        for idx, key in _available_keys():
            try:
                r = await client.post(url, json=body, headers={"x-goog-api-key": key})
                if r.status_code == 200:
                    return [_normalize(e["values"]) for e in r.json()["embeddings"]]
                errors.append(f"{_mask(idx)}: HTTP {r.status_code}")
                if r.status_code in RETRYABLE:
                    _cool(key)
            except httpx.HTTPError as exc:
                errors.append(f"{_mask(idx)}: {type(exc).__name__}")
                _cool(key)
    raise AllProvidersFailed("; ".join(errors))


def _normalize(v: list[float]) -> list[float]:
    # Truncated-dimension Gemini embeddings are not unit length; normalise so
    # cosine distance and dot product agree.
    n = sum(x * x for x in v) ** 0.5 or 1.0
    return [x / n for x in v]


def provider_status() -> dict:
    now = time.time()
    return {
        "gemini_keys": len(settings.gemini_keys),
        "gemini_cooling": sum(1 for k in settings.gemini_keys if _cooldown_until.get(k, 0) > now),
        "openrouter": bool(settings.openrouter_key),
        "gemini_model": settings.gemini_model,
        "openrouter_model": settings.openrouter_model if settings.openrouter_key else None,
        "embed_model": settings.gemini_embed_model,
    }
