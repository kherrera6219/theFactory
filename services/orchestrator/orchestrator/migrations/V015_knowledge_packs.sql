-- V015: Additive immutable Knowledge Lake pack ingestion & publication schema.
-- Preserves legacy mission_knowledge rows and readers untouched.
-- Idempotent so both fresh and upgraded databases migrate cleanly.

CREATE TABLE IF NOT EXISTS knowledge_packs (
    pack_key TEXT PRIMARY KEY,
    scope TEXT NOT NULL,
    owner TEXT NOT NULL,
    pack_id TEXT NOT NULL,
    active_revision_id TEXT,
    generation BIGINT NOT NULL DEFAULT 0,
    auth_epoch BIGINT NOT NULL DEFAULT 1,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT knowledge_packs_scope_chk CHECK (scope IN ('organization', 'project')),
    CONSTRAINT knowledge_packs_scope_owner_pack_uq UNIQUE (scope, owner, pack_id)
);

CREATE TABLE IF NOT EXISTS knowledge_revisions (
    revision_id TEXT PRIMARY KEY,
    pack_key TEXT NOT NULL REFERENCES knowledge_packs(pack_key) ON DELETE CASCADE,
    release_label TEXT NOT NULL,
    candidate_digest TEXT NOT NULL,
    parent_revision_id TEXT REFERENCES knowledge_revisions(revision_id) ON DELETE SET NULL,
    policy_version TEXT NOT NULL DEFAULT 'v1',
    state TEXT NOT NULL,
    editorial_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    approval_actor TEXT,
    approved_at TIMESTAMPTZ,
    published_by TEXT,
    published_at TIMESTAMPTZ,
    revoked_by TEXT,
    revoked_at TIMESTAMPTZ,
    revoke_reason TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT knowledge_revisions_state_chk
        CHECK (state IN ('staged', 'approved', 'published', 'superseded', 'rejected', 'revoked'))
);

CREATE INDEX IF NOT EXISTS idx_knowledge_revisions_pack_state
    ON knowledge_revisions (pack_key, state, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_knowledge_revisions_pack_label
    ON knowledge_revisions (pack_key, release_label);

CREATE TABLE IF NOT EXISTS knowledge_documents (
    doc_version_id TEXT PRIMARY KEY,
    pack_key TEXT NOT NULL REFERENCES knowledge_packs(pack_key) ON DELETE CASCADE,
    scope TEXT NOT NULL,
    owner TEXT NOT NULL,
    logical_doc_id TEXT NOT NULL,
    file_path TEXT NOT NULL,
    library TEXT NOT NULL,
    language TEXT NOT NULL DEFAULT 'general',
    title TEXT NOT NULL,
    summary TEXT NOT NULL,
    deliverable TEXT NOT NULL,
    source TEXT NOT NULL,
    url TEXT NOT NULL,
    agents_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    raw_bytes INTEGER NOT NULL DEFAULT 0,
    raw_sha256 TEXT NOT NULL,
    normalized_sha256 TEXT NOT NULL,
    full_text TEXT NOT NULL,
    archive_ref TEXT,
    reuse_class TEXT NOT NULL DEFAULT 'reference',
    revoked BOOLEAN NOT NULL DEFAULT FALSE,
    revoked_at TIMESTAMPTZ,
    revoke_reason TEXT,
    metadata_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT knowledge_documents_scope_chk CHECK (scope IN ('organization', 'project')),
    CONSTRAINT knowledge_documents_pack_logical_hash_uq
        UNIQUE (pack_key, logical_doc_id, normalized_sha256)
);

CREATE INDEX IF NOT EXISTS idx_knowledge_documents_scope_lang
    ON knowledge_documents (scope, owner, language, revoked);

CREATE TABLE IF NOT EXISTS knowledge_memberships (
    revision_id TEXT NOT NULL REFERENCES knowledge_revisions(revision_id) ON DELETE CASCADE,
    logical_doc_id TEXT NOT NULL,
    doc_version_id TEXT NOT NULL REFERENCES knowledge_documents(doc_version_id) ON DELETE CASCADE,
    agents_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    ordinal INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (revision_id, logical_doc_id)
);

CREATE INDEX IF NOT EXISTS idx_knowledge_memberships_doc_version
    ON knowledge_memberships (doc_version_id);

CREATE TABLE IF NOT EXISTS knowledge_chunks (
    chunk_id TEXT PRIMARY KEY,
    doc_version_id TEXT NOT NULL REFERENCES knowledge_documents(doc_version_id) ON DELETE CASCADE,
    section_path TEXT NOT NULL,
    seq INTEGER NOT NULL,
    char_start INTEGER NOT NULL,
    char_end INTEGER NOT NULL,
    text_digest TEXT NOT NULL,
    parser_version TEXT NOT NULL DEFAULT 'v1',
    tokenizer_version TEXT NOT NULL DEFAULT 'v1',
    chunk_text TEXT NOT NULL,
    search_tsv TSVECTOR,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT knowledge_chunks_doc_seq_uq UNIQUE (doc_version_id, seq)
);

CREATE INDEX IF NOT EXISTS idx_knowledge_chunks_search_tsv
    ON knowledge_chunks USING GIN (search_tsv);

CREATE TABLE IF NOT EXISTS knowledge_imports (
    import_id TEXT PRIMARY KEY,
    pack_key TEXT NOT NULL REFERENCES knowledge_packs(pack_key) ON DELETE CASCADE,
    scope TEXT NOT NULL,
    owner TEXT NOT NULL,
    pack_id TEXT NOT NULL,
    idempotency_key TEXT NOT NULL UNIQUE,
    candidate_digest TEXT NOT NULL,
    expected_generation BIGINT NOT NULL DEFAULT 0,
    operation TEXT NOT NULL DEFAULT 'stage',
    state TEXT NOT NULL,
    operator_id TEXT NOT NULL,
    revision_id TEXT REFERENCES knowledge_revisions(revision_id) ON DELETE SET NULL,
    counts_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    diff_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    errors_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    budget_usd DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT knowledge_imports_scope_chk CHECK (scope IN ('organization', 'project')),
    CONSTRAINT knowledge_imports_state_chk
        CHECK (state IN ('staged', 'validated', 'approved', 'published', 'failed', 'rejected'))
);

CREATE INDEX IF NOT EXISTS idx_knowledge_imports_pack_created
    ON knowledge_imports (pack_key, created_at DESC);

CREATE TABLE IF NOT EXISTS knowledge_jobs (
    job_id TEXT PRIMARY KEY,
    pack_key TEXT NOT NULL REFERENCES knowledge_packs(pack_key) ON DELETE CASCADE,
    revision_id TEXT NOT NULL REFERENCES knowledge_revisions(revision_id) ON DELETE CASCADE,
    doc_version_id TEXT REFERENCES knowledge_documents(doc_version_id) ON DELETE CASCADE,
    target_store TEXT NOT NULL,
    operation TEXT NOT NULL,
    index_profile TEXT NOT NULL DEFAULT 'default',
    state TEXT NOT NULL,
    lease_owner TEXT,
    lease_expires_at TIMESTAMPTZ,
    retry_count INTEGER NOT NULL DEFAULT 0,
    next_attempt_at TIMESTAMPTZ,
    verified_digest TEXT,
    embedding_cache_key TEXT,
    error_class TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT knowledge_jobs_store_chk
        CHECK (target_store IN ('qdrant', 'milvus', 'neo4j', 'seaweedfs', 'sigma')),
    CONSTRAINT knowledge_jobs_state_chk
        CHECK (state IN ('queued', 'leased', 'verified', 'failed', 'dead_letter', 'disabled')),
    CONSTRAINT knowledge_jobs_unique_target_uq
        UNIQUE (revision_id, doc_version_id, target_store, operation, index_profile)
);

CREATE INDEX IF NOT EXISTS idx_knowledge_jobs_claim
    ON knowledge_jobs (state, next_attempt_at, lease_expires_at);

CREATE TABLE IF NOT EXISTS knowledge_snapshots (
    snapshot_id TEXT PRIMARY KEY,
    mission_id TEXT NOT NULL,
    project_id TEXT,
    scope TEXT NOT NULL,
    owner TEXT NOT NULL,
    pack_revisions_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    selected_docs_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    usage_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    flagged_for_review BOOLEAN NOT NULL DEFAULT FALSE,
    flag_reason TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT knowledge_snapshots_scope_chk CHECK (scope IN ('organization', 'project'))
);

CREATE INDEX IF NOT EXISTS idx_knowledge_snapshots_mission
    ON knowledge_snapshots (mission_id, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_knowledge_snapshots_flagged
    ON knowledge_snapshots (flagged_for_review)
    WHERE flagged_for_review = TRUE;
