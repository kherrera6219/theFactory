-- Multi-Department Contract-Locked Epics, CTO Inline Diff Review Batches,
-- and Consented Workflow-to-Playwright Recordings (Pillars 3, 4A, 4B).

CREATE TABLE IF NOT EXISTS project_epics (
    epic_id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects(project_id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    state TEXT NOT NULL DEFAULT 'DRAFT_RFC',
    require_human_rfc_approval BOOLEAN NOT NULL DEFAULT TRUE,
    enable_designer_prototype BOOLEAN NOT NULL DEFAULT FALSE,
    budget_cap_usd DOUBLE PRECISION,
    contract_digest TEXT,
    contract_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    prototype_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    component_plan_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    integration_report_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    metadata_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT project_epics_state_chk CHECK (
        state IN (
            'DRAFT_RFC',
            'AWAITING_RFC_APPROVAL',
            'AWAITING_PROTOTYPE_SIGNOFF',
            'IN_PROGRESS',
            'INTEGRATION_VERIFYING',
            'COMPLETE',
            'BLOCKED',
            'FAILED'
        )
    )
);

CREATE INDEX IF NOT EXISTS idx_project_epics_project_updated
ON project_epics (project_id, updated_at DESC);

CREATE TABLE IF NOT EXISTS project_epic_components (
    epic_id TEXT NOT NULL REFERENCES project_epics(epic_id) ON DELETE CASCADE,
    component_id TEXT NOT NULL,
    title TEXT NOT NULL,
    target_language TEXT NOT NULL,
    subpath TEXT NOT NULL,
    depends_on_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    estimated_usd DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    reserved_usd DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    expected_contract_digest TEXT,
    output_revision TEXT,
    child_mission_id TEXT,
    sow_id TEXT,
    status TEXT NOT NULL DEFAULT 'pending',
    unit_passed BOOLEAN NOT NULL DEFAULT FALSE,
    metadata_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (epic_id, component_id),
    CONSTRAINT project_epic_components_status_chk CHECK (
        status IN ('pending', 'queued', 'running', 'verified', 'invalidated', 'blocked', 'failed')
    )
);

CREATE INDEX IF NOT EXISTS idx_project_epic_components_mission
ON project_epic_components (child_mission_id)
WHERE child_mission_id IS NOT NULL;

CREATE TABLE IF NOT EXISTS mission_review_batches (
    review_batch_id TEXT PRIMARY KEY,
    mission_id TEXT NOT NULL REFERENCES missions(mission_id) ON DELETE CASCADE,
    base_revision_fingerprint TEXT NOT NULL,
    new_revision_fingerprint TEXT,
    old_artifact_digest TEXT,
    new_artifact_digest TEXT,
    status TEXT NOT NULL DEFAULT 'applied',
    hunk_reverts_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    comments_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    result_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_by TEXT NOT NULL DEFAULT 'operator',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT mission_review_batches_status_chk CHECK (
        status IN ('applied', 'blocked', 'rolled_back', 'failed')
    )
);

CREATE INDEX IF NOT EXISTS idx_mission_review_batches_mission
ON mission_review_batches (mission_id, created_at DESC);

CREATE TABLE IF NOT EXISTS project_workflow_recordings (
    recording_id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects(project_id) ON DELETE CASCADE,
    mission_id TEXT,
    workflow_name TEXT NOT NULL,
    backend_mode TEXT NOT NULL DEFAULT 'fixture',
    recording_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    compiled_spec_text TEXT NOT NULL DEFAULT '',
    last_replay_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    retention_days INTEGER NOT NULL DEFAULT 30,
    deleted BOOLEAN NOT NULL DEFAULT FALSE,
    captured_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_project_workflow_recordings_project
ON project_workflow_recordings (project_id, updated_at DESC);

CREATE INDEX IF NOT EXISTS idx_project_workflow_recordings_mission
ON project_workflow_recordings (mission_id, updated_at DESC)
WHERE mission_id IS NOT NULL;
