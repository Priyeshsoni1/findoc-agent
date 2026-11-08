"""Precompute embeddings for the bundled sample corpus (demo mode).

    GEMINI_API_KEYS=key1,key2 python ingestion/embed_corpus.py

Writes api/_data/sample_embeddings.json with two vectors per chunk:
  raw  embedding of the chunk text alone
  ctx  embedding of "<contextual header>\n<chunk text>"
Both are needed so the ablation can measure what contextual headers add.
Commit the file and redeploy: the demo then runs true hybrid retrieval.
"""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "api"))

from _findoc import llm  # noqa: E402
from _findoc.text import contextual_header  # noqa: E402


async def main():
    corpus = json.loads((ROOT / "api" / "_data" / "sample_corpus.json").read_text())
    chunks = corpus["chunks"]
    out: dict[str, dict] = {}
    for mode in ("raw", "ctx"):
        texts = [
            (contextual_header(c["company"], c["fiscal_year"], c["section"], c["page"]) + "\n" if mode == "ctx" else "") + c["text"]
            for c in chunks
        ]
        for i in range(0, len(texts), 50):
            vecs = await llm.embed(texts[i: i + 50], task="RETRIEVAL_DOCUMENT")
            for c, v in zip(chunks[i: i + 50], vecs):
                out.setdefault(c["id"], {})[mode] = [round(x, 5) for x in v]
            print(f"{mode}: {min(i + 50, len(texts))}/{len(texts)}")
            await asyncio.sleep(1)
    (ROOT / "api" / "_data" / "sample_embeddings.json").write_text(json.dumps(out))
    print("wrote api/_data/sample_embeddings.json")


if __name__ == "__main__":
    asyncio.run(main())
