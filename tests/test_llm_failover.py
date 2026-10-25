"""Gemini key 1 -> key 2 -> OpenRouter, using a mocked transport."""
import asyncio

import httpx

from _findoc import config, llm


class Recorder:
    def __init__(self, plan):
        self.plan, self.calls = plan, []

    def __call__(self, request: httpx.Request):
        who = "openrouter" if "openrouter" in str(request.url) else request.headers.get("x-goog-api-key")
        self.calls.append(who)
        status = self.plan[who]
        if status != 200:
            return httpx.Response(status, json={"error": "nope"})
        if who == "openrouter":
            return httpx.Response(200, json={"choices": [{"message": {"content": "from openrouter"}}]})
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": f"from {who}"}]}}]})


def patch(monkeypatch, keys, openrouter, plan):
    settings = config.Settings(gemini_keys=keys, openrouter_key=openrouter)
    monkeypatch.setattr(llm, "settings", settings)
    llm._cooldown_until.clear()
    rec = Recorder(plan)
    real = httpx.AsyncClient

    def fake_client(*a, **kw):
        kw["transport"] = httpx.MockTransport(rec)
        return real(*a, **kw)

    monkeypatch.setattr(llm.httpx, "AsyncClient", fake_client)
    return rec


def test_second_key_used_when_first_is_rate_limited(monkeypatch):
    rec = patch(monkeypatch, ["k1", "k2"], "", {"k1": 429, "k2": 200})
    res = asyncio.run(llm.generate("hi"))
    assert res.text == "from k2" and res.provider == "gemini#2"
    assert rec.calls == ["k1", "k2"]


def test_openrouter_is_last_resort(monkeypatch):
    rec = patch(monkeypatch, ["k1", "k2"], "or-key", {"k1": 429, "k2": 503, "openrouter": 200})
    res = asyncio.run(llm.generate("hi"))
    assert res.provider == "openrouter"
    assert rec.calls == ["k1", "k2", "openrouter"]


def test_single_key_then_openrouter(monkeypatch):
    rec = patch(monkeypatch, ["only"], "or-key", {"only": 403, "openrouter": 200})
    assert asyncio.run(llm.generate("hi")).provider == "openrouter"


def test_cooled_key_is_tried_last(monkeypatch):
    rec = patch(monkeypatch, ["k1", "k2"], "", {"k1": 429, "k2": 200})
    asyncio.run(llm.generate("a"))
    rec.calls.clear()
    asyncio.run(llm.generate("b"))
    assert rec.calls == ["k2"]
