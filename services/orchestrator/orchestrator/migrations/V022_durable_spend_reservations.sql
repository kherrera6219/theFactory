-- V022: Durable write-ahead LLM spend reservations (Phase 03.3 / AUD-23, AUD-38, AUD-40).
-- Additive, transactional, and idempotent on PostgreSQL 15+.
-- Do NOT use CONCURRENTLY or -- notx.

CREATE TABLE IF NOT EXISTS llm_spend_reservations (
    mission_id TEXT NOT NULL REFERENCES missions(mission_id) ON DELETE CASCADE,
    request_id TEXT NOT NULL,
    tenant_id TEXT NOT NULL DEFAULT 'default',
    state TEXT NOT NULL CHECK (state IN ('reserved', 'settled', 'released', 'ambiguous')),
    reserved_usd NUMERIC(12, 8) NOT NULL CHECK (reserved_usd >= 0),
    settled_usd NUMERIC(12, 8) CHECK (settled_usd IS NULL OR settled_usd >= 0),
    provider_idempotency_key TEXT,
    fencing_epoch BIGINT NOT NULL DEFAULT 0 CHECK (fencing_epoch >= 0),
    lease_expires_at TIMESTAMPTZ NOT NULL,
    ambiguity_reason TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (mission_id, request_id)
);

CREATE INDEX IF NOT EXISTS idx_llm_spend_reservations_mission_state
ON llm_spend_reservations (mission_id, state);

CREATE INDEX IF NOT EXISTS idx_llm_spend_reservations_state_lease
ON llm_spend_reservations (state, lease_expires_at);
