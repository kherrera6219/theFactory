-- V014: Add prompt-cache token and uncached-baseline cost telemetry to llm_usage_events.
-- Idempotent so both fresh and upgraded databases migrate cleanly.

ALTER TABLE llm_usage_events
    ADD COLUMN IF NOT EXISTS cached_input_tokens INTEGER NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS cache_write_tokens INTEGER NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS uncached_cost_usd DOUBLE PRECISION;
