"""Grounded answer generation and citation verification."""
from __future__ import annotations

import re
import time

from . import llm
from .text import numbers_in, tokenize

SYSTEM = """You are a financial research assistant. Answer ONLY from the numbered sources.
Rules:
- Every sentence, bullet and table row that states a fact must end with its citation(s), like [S1] or [S1][S3].
- Copy figures exactly as written in the sources, with units (e.g. "USD 612 million").
- When comparing companies or years, use a compact markdown table and cite each row.
- If the sources do not contain the answer, say so plainly. Never use outside knowledge.
- Be concise: at most about 120 words plus an optional table."""

CITE = re.compile(r"\[S(\d+)\]")


def _source_block(chunks: list[dict]) -> str:
    parts = []
    for i, c in enumerate(chunks, start=1):
        parts.append(f"[S{i}] {c['header']}\n{c['text']}")
    return "\n\n".join(parts)


def split_claims(answer: str) -> list[str]:
    claims = []
    for line in answer.splitlines():
        s = line.strip()
        if not s or set(s) <= set("|-: "):
            continue
        if s.startswith("|"):
            # Header rows have no figures; table rows are claims.
            claims.append(s)
            continue
        claims += [p.strip() for p in re.split(r"(?<=[.!?])\s+(?=[A-Z(])", s) if p.strip()]
    return claims


def verify(answer: str, chunks: list[dict]) -> dict:
    """Cheap, deterministic citation check run on every answer.

    A claim is *supported* when it carries at least one valid citation, every
    figure in it appears in the cited sources, and it shares enough content
    words with them. Faithfulness = supported / factual claims. (The offline
    eval additionally runs an LLM judge, RAGAS-style.)
    """
    results = []
    for claim in split_claims(answer):
        cited = [int(n) for n in CITE.findall(claim)]
        body = CITE.sub("", claim)
        nums = numbers_in(body)
        words = [t for t in tokenize(body) if not t.replace(".", "").isdigit()]
        is_factual = bool(cited or nums)
        if not is_factual:
            continue
        valid = [n for n in cited if 1 <= n <= len(chunks)]
        src_text = " ".join(chunks[n - 1]["header"] + " " + chunks[n - 1]["text"] for n in valid)
        src_nums = numbers_in(src_text)
        src_toks = set(tokenize(src_text))
        missing_nums = sorted(n for n in nums if n not in src_nums)
        overlap = (sum(1 for w in words if w in src_toks) / len(words)) if words else 1.0
        supported = bool(valid) and not missing_nums and overlap >= 0.5
        reason = None
        if not valid:
            reason = "no citation"
        elif missing_nums:
            reason = "figure not in cited source: " + ", ".join(missing_nums)
        elif overlap < 0.5:
            reason = "low overlap with cited source"
        results.append({"claim": claim, "citations": valid, "supported": supported, "reason": reason})
    total = len(results)
    ok = sum(r["supported"] for r in results)
    return {"faithfulness": round(ok / total, 3) if total else None, "claims": results,
            "supported": ok, "total": total}


def citations_for(answer: str, chunks: list[dict]) -> list[dict]:
    used = sorted({int(n) for n in CITE.findall(answer) if 1 <= int(n) <= len(chunks)})
    claims = split_claims(answer)
    out = []
    for n in used:
        c = chunks[n - 1]
        rows = []
        if c.get("rows"):
            text_for_n = " ".join(CITE.sub("", cl) for cl in claims if f"[S{n}]" in cl)
            nums = numbers_in(text_for_n)
            toks = set(tokenize(text_for_n))
            for ri, r in enumerate(c["rows"]):
                cell_nums = numbers_in(" ".join(r["cells"][1:]))
                label_hit = set(tokenize(r["cells"][0])) and set(tokenize(r["cells"][0])) <= toks
                if (cell_nums & nums) or (label_hit and not nums):
                    rows.append(ri)
        out.append({
            "label": f"S{n}", "chunk_id": c["id"], "doc_id": c["doc_id"], "company": c["company"],
            "fiscal_year": c["fiscal_year"], "section": c["section"], "page": c["page"],
            "kind": c["kind"], "bbox": c["bbox"],
            "highlight_rows": rows,
            "row_bboxes": [c["rows"][i]["bbox"] for i in rows] if rows else [],
        })
    return out


def extractive_answer(question: str, chunks: list[dict]) -> str:
    """Used when every LLM provider is unavailable: quote the best evidence."""
    if not chunks:
        return "I could not find this in the documents you have access to."
    q = set(tokenize(question))
    lines = [f"Generated answers are unavailable right now, so here is the most relevant evidence:"]
    for i, c in enumerate(chunks[:2], start=1):
        if c.get("rows"):
            best = sorted(c["rows"], key=lambda r: -len(q & set(tokenize(r["cells"][0]))))[:3]
            header = c["text"].splitlines()[1] if "\n" in c["text"] else ""
            cols = [h.strip() for h in header.split("|")]
            for r in best:
                vals = ", ".join(f"{cols[j]} {r['cells'][j]}" for j in range(1, min(len(cols), len(r["cells"]))))
                unit = "" if ("%" in r["cells"][0] or "USD" in r["cells"][0]) else " (USD millions)"
                lines.append(f"- {c['company']}: {r['cells'][0]} was {vals}{unit}. [S{i}]")
        else:
            sent = re.split(r"(?<=[.!?])\s+", c["text"])[0]
            lines.append(f"- {c['company']} (FY{c['fiscal_year']}): {sent} [S{i}]")
    return "\n".join(lines)


async def answer(question: str, chunks: list[dict]) -> dict:
    t0 = time.perf_counter()
    provider, model, attempts = None, None, []
    if not chunks:
        text = "I could not find this in the documents you have access to."
    else:
        prompt = f"Sources:\n\n{_source_block(chunks)}\n\nQuestion: {question}\n\nAnswer with citations:"
        try:
            res = await llm.generate(prompt, system=SYSTEM, temperature=0.1, max_tokens=900)
            text, provider, model, attempts = res.text, res.provider, res.model, res.attempts
        except llm.AllProvidersFailed as exc:
            text = extractive_answer(question, chunks)
            provider, attempts = "extractive", [{"provider": "all", "ok": False, "error": str(exc)[:300]}]
    gen_ms = round((time.perf_counter() - t0) * 1000)
    return {
        "answer": text,
        "citations": citations_for(text, chunks),
        "verification": verify(text, chunks),
        "provider": provider,
        "model": model,
        "attempts": attempts,
        "generation_ms": gen_ms,
    }
