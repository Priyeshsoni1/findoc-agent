-- FinDoc Intelligence schema: vectors, full-text search and permissions in one database.
-- Works on any PostgreSQL 15+ with pgvector (Neon and Supabase free tiers both qualify).
-- Run as the database owner:  psql "$DATABASE_URL" -f ingestion/sql/schema.sql

CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS documents (
    doc_id       text PRIMARY KEY,
    company      text NOT NULL,
    ticker       text,
    sector       text,
    fiscal_year  int,
    title        text,
    pages        int,
    page_size    jsonb,
    source       text,
    source_url   text,
    created_at   timestamptz NOT NULL DEFAULT now()
);

-- Parsed page layout (blocks with bounding boxes) for the document viewer.
CREATE TABLE IF NOT EXISTS pages (
    doc_id  text NOT NULL REFERENCES documents ON DELETE CASCADE,
    page    int  NOT NULL,
    blocks  jsonb NOT NULL,
    PRIMARY KEY (doc_id, page)
);

CREATE TABLE IF NOT EXISTS chunks (
    id           text PRIMARY KEY,
    doc_id       text NOT NULL REFERENCES documents ON DELETE CASCADE,
    company      text NOT NULL,
    fiscal_year  int,
    section      text,
    page         int,
    kind         text NOT NULL DEFAULT 'text',      -- text | table
    content      text NOT NULL,
    header       text NOT NULL,                     -- contextual chunk header
    rows         jsonb,                             -- table rows with per-row bboxes
    bbox         jsonb,                             -- [x0, y0, x1, y1], top-left origin, PDF points
    embedding    vector(768),
    tsv          tsvector GENERATED ALWAYS AS (to_tsvector('english', header || ' ' || content)) STORED
);

CREATE INDEX IF NOT EXISTS chunks_embedding_hnsw ON chunks USING hnsw (embedding vector_cosine_ops);
CREATE INDEX IF NOT EXISTS chunks_tsv_gin       ON chunks USING gin (tsv);
CREATE INDEX IF NOT EXISTS chunks_doc_idx       ON chunks (doc_id);

-- Which tenant may read which document.
CREATE TABLE IF NOT EXISTS document_grants (
    tenant_id  text NOT NULL,
    doc_id     text NOT NULL REFERENCES documents ON DELETE CASCADE,
    PRIMARY KEY (tenant_id, doc_id)
);
CREATE INDEX IF NOT EXISTS grants_doc_tenant ON document_grants (doc_id, tenant_id);

-- ---------------------------------------------------------------------------
-- Application role. The API connects as the owner but runs every request as
--   SET LOCAL ROLE findoc_app;  SELECT set_config('app.tenant_id', <tenant>, true);
-- findoc_app is not the table owner and has no BYPASSRLS, so RLS always applies.
-- ---------------------------------------------------------------------------
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'findoc_app') THEN
        CREATE ROLE findoc_app NOLOGIN NOBYPASSRLS;
    END IF;
END $$;

GRANT findoc_app TO CURRENT_USER;
GRANT USAGE ON SCHEMA public TO findoc_app;
GRANT SELECT ON documents, pages, chunks, document_grants TO findoc_app;

ALTER TABLE documents       ENABLE ROW LEVEL SECURITY;
ALTER TABLE pages           ENABLE ROW LEVEL SECURITY;
ALTER TABLE chunks          ENABLE ROW LEVEL SECURITY;
ALTER TABLE document_grants ENABLE ROW LEVEL SECURITY;

-- current_setting(..., true) returns NULL when unset, and NULL never equals a
-- tenant id: a request that forgot to set its tenant sees zero rows (fail closed).
DROP POLICY IF EXISTS tenant_grants ON document_grants;
CREATE POLICY tenant_grants ON document_grants FOR SELECT TO findoc_app
    USING (tenant_id = current_setting('app.tenant_id', true));

DROP POLICY IF EXISTS tenant_documents ON documents;
CREATE POLICY tenant_documents ON documents FOR SELECT TO findoc_app
    USING (EXISTS (SELECT 1 FROM document_grants g
                   WHERE g.doc_id = documents.doc_id
                     AND g.tenant_id = current_setting('app.tenant_id', true)));

DROP POLICY IF EXISTS tenant_pages ON pages;
CREATE POLICY tenant_pages ON pages FOR SELECT TO findoc_app
    USING (EXISTS (SELECT 1 FROM document_grants g
                   WHERE g.doc_id = pages.doc_id
                     AND g.tenant_id = current_setting('app.tenant_id', true)));

DROP POLICY IF EXISTS tenant_chunks ON chunks;
CREATE POLICY tenant_chunks ON chunks FOR SELECT TO findoc_app
    USING (EXISTS (SELECT 1 FROM document_grants g
                   WHERE g.doc_id = chunks.doc_id
                     AND g.tenant_id = current_setting('app.tenant_id', true)));

-- Corpus-wide counts for the landing page. Returns numbers only, never rows.
CREATE OR REPLACE FUNCTION corpus_stats()
RETURNS TABLE (documents bigint, chunks bigint, companies bigint, vectors bigint)
LANGUAGE sql SECURITY DEFINER SET search_path = public AS $$
    SELECT (SELECT count(*) FROM documents),
           (SELECT count(*) FROM chunks),
           (SELECT count(DISTINCT company) FROM documents),
           (SELECT count(*) FROM chunks WHERE embedding IS NOT NULL);
$$;
