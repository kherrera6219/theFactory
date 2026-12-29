-- V018: Direct local Git repo bindings, CEO/PM Sprint Boards, and AGENT-07-VC Merge Queue.
-- 100% additive schema; preserves all V001..V017 tables and V017 audit immutability triggers.

CREATE TABLE IF NOT EXISTS project_repo_bindings (
    binding_id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL UNIQUE REFERENCES projects(project_id) ON DELETE CASCADE,
    tenant_id TEXT,
    binding_mode TEXT NOT NULL DEFAULT 'local_git_bound',
    mirror_rel_path TEXT NOT NULL,
    display_path TEXT NOT NULL DEFAULT '',
    default_branch TEXT NOT NULL DEFAULT 'main',
    last_synced_commit TEXT,
    last_indexed_commit TEXT,
    dirty_tree_detected BOOLEAN NOT NULL DEFAULT FALSE,
    push_branch_prefix TEXT NOT NULL DEFAULT 'factory/',
    metadata_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT project_repo_bindings_mode_chk
        CHECK (binding_mode IN ('local_git_bound', 'remote_mirror'))
);

CREATE INDEX IF NOT EXISTS idx_project_repo_bindings_tenant
ON project_repo_bindings (tenant_id, updated_at DESC)
WHERE tenant_id IS NOT NULL;

CREATE TABLE IF NOT EXISTS project_sprints (
    sprint_id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects(project_id) ON DELETE CASCADE,
    tenant_id TEXT,
    title TEXT NOT NULL,
    epic_prompt TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'draft',
    base_branch TEXT NOT NULL DEFAULT 'main',
    integration_branch TEXT NOT NULL,
    base_commit TEXT,
    head_commit TEXT,
    budget_cap_usd NUMERIC(12, 6),
    quoted_likely_usd NUMERIC(12, 6),
    quoted_reserved_usd NUMERIC(12, 6),
    auto_enqueue_merge BOOLEAN NOT NULL DEFAULT FALSE,
    plan_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    metadata_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT project_sprints_status_chk
        CHECK (status IN ('draft', 'sow_quoted', 'active', 'completed', 'paused', 'cancelled'))
);

CREATE INDEX IF NOT EXISTS idx_project_sprints_project_status
ON project_sprints (project_id, status, updated_at DESC);

CREATE TABLE IF NOT EXISTS project_sprint_items (
    sprint_item_id TEXT PRIMARY KEY,
    sprint_id TEXT NOT NULL REFERENCES project_sprints(sprint_id) ON DELETE CASCADE,
    project_id TEXT NOT NULL REFERENCES projects(project_id) ON DELETE CASCADE,
    work_item_id TEXT REFERENCES project_work_items(work_item_id) ON DELETE SET NULL,
    title TEXT NOT NULL,
    objective TEXT NOT NULL,
    requested_target_language TEXT NOT NULL DEFAULT 'python',
    mission_type TEXT NOT NULL DEFAULT 'BUILD_NEW',
    column_state TEXT NOT NULL DEFAULT 'backlog',
    wave_index INTEGER NOT NULL DEFAULT 1,
    sort_order INTEGER NOT NULL DEFAULT 0,
    depends_on_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    predicted_files_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    acceptance_criteria_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    sow_id TEXT,
    sow_digest TEXT,
    quoted_likely_usd NUMERIC(12, 6),
    mission_id TEXT REFERENCES missions(mission_id) ON DELETE SET NULL,
    approval_receipt_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    blocker_reason TEXT,
    metadata_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT project_sprint_items_column_chk
        CHECK (column_state IN (
            'backlog',
            'sow_quoted',
            'in_engineering',
            'cto_review',
            'merge_queue',
            'shipped'
        ))
);

CREATE INDEX IF NOT EXISTS idx_project_sprint_items_board
ON project_sprint_items (sprint_id, column_state, wave_index ASC, sort_order ASC);

CREATE INDEX IF NOT EXISTS idx_project_sprint_items_mission
ON project_sprint_items (mission_id)
WHERE mission_id IS NOT NULL;

CREATE TABLE IF NOT EXISTS project_merge_queue (
    queue_id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects(project_id) ON DELETE CASCADE,
    tenant_id TEXT,
    sprint_id TEXT REFERENCES project_sprints(sprint_id) ON DELETE SET NULL,
    sprint_item_id TEXT REFERENCES project_sprint_items(sprint_item_id) ON DELETE SET NULL,
    mission_id TEXT NOT NULL REFERENCES missions(mission_id) ON DELETE RESTRICT,
    source_branch TEXT NOT NULL,
    source_commit TEXT NOT NULL,
    target_branch TEXT NOT NULL,
    base_commit_before TEXT,
    rebased_commit TEXT,
    status TEXT NOT NULL DEFAULT 'queued',
    position INTEGER NOT NULL DEFAULT 1,
    conflict_files_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    gate_report_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    enqueued_by TEXT NOT NULL DEFAULT 'operator',
    enqueued_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    completed_at TIMESTAMPTZ,
    CONSTRAINT project_merge_queue_status_chk
        CHECK (status IN (
            'queued',
            'rebasing',
            'verifying',
            'merged',
            'conflict_escalated',
            'gate_failed',
            'cancelled'
        ))
);

CREATE INDEX IF NOT EXISTS idx_project_merge_queue_project_pos
ON project_merge_queue (project_id, status, position ASC, enqueued_at ASC);
