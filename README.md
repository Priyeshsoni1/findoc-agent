# FinDoc Intelligence — Cited Q&A over financial reports

Ask questions across annual reports and filings. Every answer cites the document, page and table row, and the viewer highlights the exact region on the page. Retrieval combines vector and keyword search with rank fusion and reranking, proven with a measured ablation. Tenant isolation is enforced by PostgreSQL row-level security inside the retrieval query.

**Live demo:** [findoc-agent.vercel.app](https://findoc-agent.vercel.app) · [API docs](https://findoc-agent.vercel.app/api/docs) · **Stack:** Python, FastAPI, PostgreSQL (pgvector, full-text search, RLS), Docling, Gemini, React

![Overview](docs/screenshots/overview.png)

## What it does

| | |
|---|---|
| **Layout-aware ingestion** | Docling parses reading order, headings and table structure (PyMuPDF fallback). Hard tables can be re-read by a vision model. Every block keeps its bounding box. |
| **Contextual chunks** | Each chunk is indexed with a header `[company · FY · section · page]`, because report text says "the Company" and rarely restates the year. |
| **Hybrid retrieval** | pgvector cosine search and PostgreSQL full-text search, fused with Reciprocal Rank Fusion, then a listwise LLM rerank of the top 20 down to 5. |
| **Cited answers** | The model must cite `[S#]` on every claim. Each claim is checked: the citation exists, every figure appears in the cited source, and wording overlaps. The result is a per-answer faithfulness score. |
| **Source highlighting** | Clicking a citation opens the page and highlights the cited paragraph or the exact table rows. |
| **Tenant isolation** | RLS policies filter rows inside the vector and keyword queries, so out-of-scope chunks never reach the reranker, the LLM or the cache. |
| **Evaluation** | Golden question set measuring Recall@5, Hit@5, MRR, latency and faithfulness for each configuration. |
| **Free-tier LLM failover** | Any number of Gemini keys tried in order, then OpenRouter, then an extractive cited answer. |

![Workspace](docs/screenshots/workspace.png)

## Results

Sample corpus (6 annual reports of fictional companies, 80 chunks), 45-question golden set, `python eval/run_eval.py`:

| Configuration | Recall@5 | Hit@5 | MRR |
|---|---|---|---|
| BM25 only | 0.467 | 0.467 | 0.203 |
| BM25 + contextual headers | **0.800** | **0.800** | **0.648** |
| Vector only | run with a key | | |
| + BM25 with RRF | run with a key | | |
| + contextual headers | run with a key | | |
| + rerank (full system) | run with a key | | |

The vector and rerank rows need a Gemini key: run `python ingestion/embed_corpus.py` then `python eval/run_eval.py --answers`. Results are written to `eval/results/ablation.json` and shown on the Evaluation page.

## Architecture

```
OFFLINE  Public PDFs ─► Docling + vision ─► contextual chunks + bboxes ─► embed (Gemini) ─► PostgreSQL
                                                                                       pgvector · FTS · RLS
ONLINE   Question + tenant token ─► hybrid search (vector + BM25, under RLS) ─► RRF ─► rerank 20→5
                                 ─► answer with [S#] citations ─► citation / faithfulness check ─► viewer
```

```
api/
  index.py              FastAPI app (one serverless function)
  _findoc/
    llm.py              Gemini key rotation → OpenRouter, embeddings
    retrieval.py        RRF, rerank, retrieval pipeline, tenant-keyed cache
    stores.py           PgStore (RLS) and DemoStore (in-memory, same contract)
    answer.py           grounded generation, citation checks, row highlighting
    tenants.py          HMAC-signed tenant tokens
  _data/                bundled sample corpus and eval results
ingestion/
  download_filings.py   SEC annual reports (ARS PDFs) or any CSV of PDF URLs
  ingest.py             Docling / PyMuPDF parsing, table extraction, vision tables
  load_postgres.py      embed + load documents, pages, chunks, grants
  sql/schema.sql        tables, indexes, app role, RLS policies
eval/                   golden set and ablation harness
frontend/               React (JSX) + Vite client
tests/                  RRF, failover, citations, isolation (demo + Postgres)
```

## Run locally

```bash
# API
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt uvicorn pytest
cp .env.example .env            # add at least one Gemini key (optional for the demo)
set -a && source .env && set +a
uvicorn api.index:app --reload --port 8000

# Web client (second terminal)
cd frontend && npm install && npm run dev   # http://localhost:5173, proxies /api to :8000

# Tests
pytest -q
```

With no keys and no database the app still runs: retrieval falls back to keyword search and answers are extractive, with citations.

## Deploy on Vercel (free)

1. Push this repository to GitHub.
2. In Vercel, **Add New → Project**, import the repository. Leave the framework as *Other*; `vercel.json` sets the build (`frontend/dist`) and the Python function (`api/index.py`).
3. Under **Settings → Environment Variables** add:
   - `GEMINI_API_KEYS` — comma-separated, e.g. `keyA,keyB,keyC` (one is enough)
   - `OPENROUTER_API_KEY` — optional last-resort fallback
   - `TENANT_SIGNING_SECRET` — any long random string
   - `VITE_GITHUB_URL` — your repository URL (shown in the header)
4. Deploy. The app serves the bundled sample corpus.

### Optional: PostgreSQL mode

1. Create a free Postgres database with pgvector (Neon via Vercel's Storage tab, or Supabase).
2. Load the schema and data from your machine:
   ```bash
   export DATABASE_URL="postgresql://..."      # direct connection string
   python ingestion/load_postgres.py --sample --schema    # sample corpus, embedded with your keys
   ```
3. Add `DATABASE_URL` to Vercel and redeploy. `pytest tests/test_rls_postgres.py` verifies isolation against the live database.

### Real filings

```bash
pip install -r ingestion/requirements-ingest.txt
python ingestion/download_filings.py sec --tickers AAPL,MSFT,JPM --years 2023,2024 --user-agent "Your Name you@example.com"
# or: python ingestion/download_filings.py csv --file my_sources.csv   (NSE/BSE annual-report PDF URLs)
python ingestion/ingest.py --vision-tables
python ingestion/load_postgres.py --schema
```

Edit `ingestion/tenants.json` to decide which tenant sees which companies.

## LLM failover

| Step | Provider | When it moves on |
|---|---|---|
| 1…n | Gemini key 1, 2, 3 … (in the order given) | HTTP 401/403/429/5xx, timeout or empty reply; the key then cools down for 60 s |
| n+1 | OpenRouter free model | any error |
| last | Extractive answer from the top sources | always available, still cited |

Embeddings rotate across Gemini keys only. A query vector from a different model would not match the index, so when every key is exhausted retrieval switches to keyword search instead.

## Design notes

See [docs/DESIGN_NOTES.md](docs/DESIGN_NOTES.md): why contextual headers help (with a failing-then-working query), why fuse ranks rather than scores, how isolation covers caches and the reranker, how the golden set avoids bias, and how this scales to a million documents.

## License

MIT. The bundled sample corpus describes fictional companies and is for demonstration only.
