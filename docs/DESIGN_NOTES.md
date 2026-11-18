# Design notes

Short answers to the questions this project is built to answer, with pointers into the code.

## 1. Why does contextual chunking improve recall?

Annual reports write "the Company" and almost never restate the fiscal year inside a section. A risk-factor paragraph from Helios Power's 2024 report and one from Kestrel Motors' 2023 report look alike to both BM25 and an embedding model. Prepending `[Helios Power | FY2024 | Risk factors | page 6]` to every chunk before indexing (`api/_findoc/text.py → contextual_header`) gives each chunk the entity and period it belongs to.

Failing before, working after (sample corpus, BM25):

- Question: *What are the main risk factors disclosed by Helios Power in the 2024 annual report?*
- Without headers the top results are the shareholder letters, the only chunks that contain "Helios Power" and "2024". The risk paragraphs never mention either.
- With headers the three `Risk factors` chunks of `hlpw-fy2024` rank first.

Measured on the 45-question sample golden set: Recall@5 0.467 → 0.800, MRR 0.203 → 0.648 (`eval/results/ablation.json`).

## 2. How does Reciprocal Rank Fusion work, and why fuse ranks?

Each retriever returns a ranked list; every chunk scores `Σ 1 / (k + rank)` across the lists, with `k = 60` (`retrieval.py → rrf`). Cosine similarity (roughly 0.6–0.9) and BM25 / `ts_rank_cd` (unbounded, query-dependent) are on incomparable scales, so a weighted sum of raw scores needs per-query calibration and drifts as the corpus changes. Ranks need none. Chunks both retrievers agree on rise; a chunk that only one retriever finds still survives. `k` damps the advantage of rank 1 over rank 2, so one retriever's top hit cannot dominate.

## 3. How is cross-tenant leakage prevented, including caches and the reranker?

- The API never trusts a tenant id in plain text. Tokens are HMAC-signed (`tenants.py`).
- Every Postgres request runs in one transaction: `SET LOCAL ROLE findoc_app` (not the table owner, `NOBYPASSRLS`) and `set_config('app.tenant_id', …, true)`. RLS policies on `documents`, `pages` and `chunks` join against `document_grants` (`ingestion/sql/schema.sql`).
- Filtering happens inside the vector and full-text queries, not after them. The reranker and LLM receive only rows the database returned.
- The result cache key is `(tenant, config, question)`.
- If the tenant setting is missing, `current_setting(..., true)` is NULL and every policy evaluates false: zero rows. `tests/test_rls_postgres.py` checks this.
- Out-of-scope pages return the same 404 as missing pages.
- With HNSW, RLS filters after the index walk, so a tenant with few documents could get fewer than `k` neighbours. pgvector 0.8 `hnsw.iterative_scan` keeps scanning; for very skewed tenants, partition the index per tenant.

## 4. How was the golden set built without favouring the system?

Questions are generated from the source facts by `scripts/build_sample_corpus.py`, and the ids of the chunks that answer them are recorded at generation time, before any retrieval runs. Question wording follows how an analyst would ask ("What drove … results"), not the document's own wording ("Revenue growth was driven by"), so lexical overlap is not built in. For a real corpus, the same rule applies: write questions from the PDF, record the page and table, then map them to chunk ids, and never edit a question after seeing results.

## 5. How would this scale to a million documents?

- Ingestion is offline and embarrassingly parallel per document; run it as a queue of jobs.
- Roughly 300–500 chunks per annual report means hundreds of millions of vectors at a million documents. Move from one HNSW index to partitioning by tenant or by year, use `halfvec` or binary quantisation with re-scoring, or move vectors to a dedicated ANN service while keeping Postgres as the source of truth for permissions.
- Keep the permission check in the retrieval query: pre-filter by the tenant's grant list (as a partition key or an array filter) rather than post-filtering.
- Full-text: `tsvector` GIN scales well; for true BM25 at scale use ParadeDB `pg_search`.
- Cache embeddings of frequent questions per tenant, and batch reranking.
