"""Retrieval ablation over the golden set.

Metrics per configuration
  Recall@5   share of a question's relevant chunks found in the top 5
  Hit@5      share of questions with at least one relevant chunk in the top 5
  MRR        mean reciprocal rank of the first relevant chunk
  p50 / p95  end-to-end retrieval latency
  Faithfulness (optional, --answers) share of answer claims supported by
             their cited sources, for the full configuration

Usage
  python eval/run_eval.py                    # every config the available keys allow
  python eval/run_eval.py --configs bm25,bm25_ctx
  python eval/run_eval.py --answers          # also generate + verify answers (uses LLM quota)
  python eval/run_eval.py --tenant atlas-fund

Without any API key only the lexical configs can run; vector and rerank
configs need GEMINI_API_KEY(S) and, for the sample corpus, stored chunk
embeddings (python ingestion/embed_corpus.py).
"""
from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "api"))

from _findoc.answer import answer as gen_answer  # noqa: E402
from _findoc.config import settings  # noqa: E402
from _findoc.retrieval import ABLATION_ORDER, CONFIGS, retrieve  # noqa: E402
from _findoc.stores import get_store  # noqa: E402


def p(values, q):
    if not values:
        return None
    s = sorted(values)
    idx = min(len(s) - 1, max(0, round(q * (len(s) - 1))))
    return s[idx]


async def run_config(store, tenant, golden, cfg_name, with_answers, failures):
    cfg = CONFIGS[cfg_name]
    recalls, hits, rr, lat, faith = [], [], [], [], []
    for g in golden:
        t0 = time.perf_counter()
        res = await retrieve(store, tenant, g["question"], cfg, use_cache=False)
        lat.append((time.perf_counter() - t0) * 1000)
        ids = [c["id"] for c in res["chunks"]][:5]
        rel = set(g["relevant"])
        found = rel & set(ids)
        recalls.append(len(found) / len(rel))
        hits.append(1.0 if found else 0.0)
        first = next((i for i, cid in enumerate(ids, start=1) if cid in rel), None)
        rr.append(1.0 / first if first else 0.0)
        if not found:
            failures.setdefault(cfg_name, []).append({"id": g["id"], "question": g["question"], "got": ids[:3]})
        if with_answers and cfg_name == "full":
            a = await gen_answer(g["question"], res["chunks"])
            if a["verification"]["faithfulness"] is not None:
                faith.append(a["verification"]["faithfulness"])
    return {
        "config": cfg_name,
        "label": cfg.label,
        "recall_at_5": round(statistics.mean(recalls), 3),
        "hit_at_5": round(statistics.mean(hits), 3),
        "mrr": round(statistics.mean(rr), 3),
        "p50_ms": round(p(lat, 0.5), 1),
        "p95_ms": round(p(lat, 0.95), 1),
        "faithfulness": round(statistics.mean(faith), 3) if faith else None,
    }


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--configs", default="")
    ap.add_argument("--tenant", default="atlas-fund")
    ap.add_argument("--golden", default=str(ROOT / "eval" / "golden_set.jsonl"))
    ap.add_argument("--answers", action="store_true")
    args = ap.parse_args()

    golden = [json.loads(l) for l in Path(args.golden).read_text().splitlines() if l.strip()]
    store = get_store()
    has_vectors = settings.gemini_keys and (store.mode == "postgres" or getattr(store, "embeddings", None))
    if args.configs:
        names = [c.strip() for c in args.configs.split(",") if c.strip()]
    elif has_vectors:
        names = ["bm25", "bm25_ctx"] + ABLATION_ORDER
    else:
        names = ["bm25", "bm25_ctx"]
        print("No Gemini key / stored embeddings: running lexical configs only.")

    failures: dict = {}
    rows = []
    for n in names:
        r = await run_config(store, args.tenant, golden, n, args.answers, failures)
        rows.append(r)
        print(f"{r['label']:<28} Recall@5 {r['recall_at_5']:.3f}  Hit@5 {r['hit_at_5']:.3f}  "
              f"MRR {r['mrr']:.3f}  p95 {r['p95_ms']} ms" +
              (f"  faithfulness {r['faithfulness']:.3f}" if r["faithfulness"] is not None else ""))

    out = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "corpus": "sample" if store.mode == "demo" else "postgres",
        "questions": len(golden),
        "tenant": args.tenant,
        "question_types": {t: sum(1 for g in golden if g["type"] == t) for t in sorted({g["type"] for g in golden})},
        "rows": rows,
        "pending": [c for c in ABLATION_ORDER if c not in names],
        "failures": failures,
    }
    res_dir = ROOT / "eval" / "results"
    res_dir.mkdir(exist_ok=True)
    (res_dir / "ablation.json").write_text(json.dumps(out, indent=2))
    (ROOT / "api" / "_data" / "eval_results.json").write_text(json.dumps(out, indent=2))
    print(f"\nWrote eval/results/ablation.json ({len(rows)} configs, {len(golden)} questions)")


if __name__ == "__main__":
    asyncio.run(main())
