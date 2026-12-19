-- V013: Add per-call reasoning & timing telemetry to llm_usage_events.
-- Idempotent so both fresh and upgraded databases migrate cleanly.

ALTER TABLE llm_usage_events
    ADD COLUMN IF NOT EXISTS thinking_tokens INTEGER NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS duration_ms INTEGER NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS phase_category TEXT NOT NULL DEFAULT 'general',
    ADD COLUMN IF NOT EXISTS reasoning_effort TEXT;
