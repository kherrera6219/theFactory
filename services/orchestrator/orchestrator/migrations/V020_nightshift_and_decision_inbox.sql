-- V020: CFO-capped Night Shift maintenance policies, runs, and Executive Decision Inbox proposals.
-- Additive, idempotent schema compatible with V017 audit immutability and PostgreSQL 15+.

CREATE TABLE IF NOT EXISTS nightshift_project_policies (
    project_id TEXT PRIMARY KEY REFERENCES projects(project_id) ON DELETE CASCADE,
    enabled BOOLEAN NOT NULL DEFAULT FALSE,
    manual_path_verified BOOLEAN NOT NULL DEFAULT FALSE,
    cron_expr TEXT NOT NULL DEFAULT '0 2 * * *',
    timezone TEXT NOT NULL DEFAULT 'UTC',
    nightly_cap_usd NUMERIC(10, 4) NOT NULL DEFAULT 0.5000,
    weekly_cap_usd NUMERIC(10, 4) NOT NULL DEFAULT 2.5000,
    routing_mode TEXT NOT NULL DEFAULT 'tier4_economy',
    ollama_model TEXT,
    enabled_jobs_json JSONB NOT NULL DEFAULT '["cve_dep_hygiene", "dep_absorption_trial", "security_license_scan", "workflow_replay", "issue_reproduction"]'::jsonb,
    pause_when_active_missions BOOLEAN NOT NULL DEFAULT TRUE,
    emergency_stopped BOOLEAN NOT NULL DEFAULT FALSE,
    dismissed_fingerprints_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    last_run_at TIMESTAMPTZ,
    next_run_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT nightshift_policies_routing_mode_chk
        CHECK (routing_mode IN ('local_ollama', 'tier4_economy', 'tiered_standard')),
    CONSTRAINT nightshift_policies_caps_nonneg_chk
        CHECK (nightly_cap_usd >= 0 AND weekly_cap_usd >= 0)
);

CREATE INDEX IF NOT EXISTS idx_nightshift_policies_enabled_next_run
ON nightshift_project_policies (enabled, emergency_stopped, next_run_at);

CREATE TABLE IF NOT EXISTS nightshift_runs (
    run_id TEXT PRIMARY KEY,
    system_mission_id TEXT NOT NULL UNIQUE REFERENCES missions(mission_id) ON DELETE RESTRICT,
    project_id TEXT NOT NULL REFERENCES projects(project_id) ON DELETE CASCADE,
    base_version_id TEXT,
    base_git_commit TEXT,
    routing_mode TEXT NOT NULL DEFAULT 'tier4_economy',
    allocated_cap_usd NUMERIC(10, 4) NOT NULL DEFAULT 0.0000,
    spent_usd NUMERIC(12, 6) NOT NULL DEFAULT 0.000000,
    status TEXT NOT NULL DEFAULT 'running',
    jobs_summary_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    started_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    completed_at TIMESTAMPTZ,
    CONSTRAINT nightshift_runs_status_chk
        CHECK (status IN ('running', 'completed', 'budget_capped', 'yielded', 'failed'))
);

CREATE INDEX IF NOT EXISTS idx_nightshift_runs_project_started
ON nightshift_runs (project_id, started_at DESC);

CREATE TABLE IF NOT EXISTS nightshift_proposals (
    proposal_id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES nightshift_runs(run_id) ON DELETE CASCADE,
    project_id TEXT NOT NULL REFERENCES projects(project_id) ON DELETE CASCADE,
    base_version_id TEXT,
    base_git_commit TEXT,
    finding_fingerprint TEXT NOT NULL,
    proposal_kind TEXT NOT NULL,
    severity TEXT NOT NULL DEFAULT 'medium',
    title TEXT NOT NULL,
    summary TEXT NOT NULL,
    agent_id TEXT NOT NULL DEFAULT 'AGENT-04-ACCOUNTANT',
    evidence_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    proposed_patch_text TEXT,
    estimated_fix_cost_usd NUMERIC(10, 4) NOT NULL DEFAULT 0.0000,
    run_spent_usd NUMERIC(12, 6) NOT NULL DEFAULT 0.000000,
    state TEXT NOT NULL DEFAULT 'pending_cto',
    spawned_mission_id TEXT,
    decided_by TEXT,
    decided_at TIMESTAMPTZ,
    approval_hmac TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT nightshift_proposals_kind_chk
        CHECK (proposal_kind IN (
            'cve_dep_hygiene',
            'dep_absorption_patch',
            'security_license_finding',
            'workflow_regression',
            'bug_fix_change_order'
        )),
    CONSTRAINT nightshift_proposals_severity_chk
        CHECK (severity IN ('critical', 'high', 'medium', 'low')),
    CONSTRAINT nightshift_proposals_state_chk
        CHECK (state IN ('pending_cto', 'approved_mission_launched', 'snoozed', 'dismissed'))
);

CREATE INDEX IF NOT EXISTS idx_nightshift_proposals_state_created
ON nightshift_proposals (state, severity, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_nightshift_proposals_project_fingerprint
ON nightshift_proposals (project_id, finding_fingerprint);
