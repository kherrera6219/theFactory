-- Versioned project decisions and accepted-version timeline (Phase 4 · F05, F10).

CREATE TABLE IF NOT EXISTS project_decisions (
    decision_id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects(project_id) ON DELETE CASCADE,
    decision_key TEXT NOT NULL,
    title TEXT NOT NULL,
    value TEXT NOT NULL,
    rationale TEXT,
    source TEXT NOT NULL DEFAULT 'owner',
    owner TEXT NOT NULL DEFAULT 'operator',
    effective_revision TEXT,
    status TEXT NOT NULL DEFAULT 'approved',
    supersedes_decision_id TEXT REFERENCES project_decisions(decision_id) ON DELETE SET NULL,
    metadata_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT project_decisions_source_chk
        CHECK (source IN ('owner', 'pm_suggestion', 'mission', 'import')),
    CONSTRAINT project_decisions_status_chk
        CHECK (status IN ('suggested', 'approved', 'pinned', 'superseded', 'forgotten'))
);

CREATE INDEX IF NOT EXISTS idx_project_decisions_project_status
ON project_decisions (project_id, status, updated_at DESC);

CREATE INDEX IF NOT EXISTS idx_project_decisions_project_key
ON project_decisions (project_id, decision_key);

CREATE TABLE IF NOT EXISTS project_accepted_versions (
    version_id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects(project_id) ON DELETE CASCADE,
    mission_id TEXT NOT NULL,
    workspace_id TEXT,
    git_commit TEXT,
    bundle_digest TEXT,
    sow_digest TEXT,
    is_current BOOLEAN NOT NULL DEFAULT FALSE,
    code_plan_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    data_plan_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    external_effects_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    metadata_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    accepted_by TEXT NOT NULL DEFAULT 'operator',
    accepted_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_project_accepted_versions_project
ON project_accepted_versions (project_id, accepted_at DESC);

CREATE UNIQUE INDEX IF NOT EXISTS idx_project_accepted_versions_current
ON project_accepted_versions (project_id)
WHERE is_current = TRUE;
