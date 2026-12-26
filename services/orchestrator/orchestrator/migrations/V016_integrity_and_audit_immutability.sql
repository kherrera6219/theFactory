-- V016: Integrity, least-privilege audit immutability, hardened prune function,
-- and NULLS NOT DISTINCT uniqueness on knowledge_jobs.
-- Idempotent and safe on both fresh and upgraded PostgreSQL 15+ databases.

-- 1. Revoke UPDATE, DELETE, and TRUNCATE on compliance-relevant audit tables.
-- Emit WARNING (not silent NOTICE) on insufficient_privilege so operators and
-- log scrapers immediately see when a DBA must apply these REVOKEs out of band.
DO $$
DECLARE
  tbl TEXT;
BEGIN
  FOREACH tbl IN ARRAY ARRAY[
    'mission_audit_reports',
    'agent_action_events',
    'llm_usage_events'
  ] LOOP
    EXECUTE format('REVOKE UPDATE, DELETE, TRUNCATE ON %I FROM %I', tbl, current_user);
  END LOOP;
EXCEPTION
  WHEN insufficient_privilege THEN
    RAISE WARNING 'audit REVOKE skipped: role % lacks privilege to revoke UPDATE/DELETE/TRUNCATE on audit tables; apply as superuser/owner (see OPERATIONS_RUNBOOK).', current_user;
END $$;

-- 2. Harden prune_audit_tables() with fixed search_path = public, safe interval
-- construction, and batched deletion to avoid long-held row locks / WAL spikes.
CREATE OR REPLACE FUNCTION prune_audit_tables(retention_days INTEGER DEFAULT 90)
RETURNS TABLE(table_name TEXT, rows_deleted BIGINT)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
DECLARE
  effective_days INTEGER := GREATEST(1, COALESCE(retention_days, 90));
  cutoff TIMESTAMPTZ := NOW() - make_interval(days => effective_days);
  batch_size CONSTANT INTEGER := 5000;
  batch_count BIGINT;
  total_count BIGINT;
BEGIN
  -- mission_state_events timestamps rows with `ts` (V001).
  total_count := 0;
  LOOP
    DELETE FROM public.mission_state_events
    WHERE ctid IN (
      SELECT ctid FROM public.mission_state_events
      WHERE ts < cutoff
      LIMIT batch_size
    );
    GET DIAGNOSTICS batch_count = ROW_COUNT;
    total_count := total_count + batch_count;
    EXIT WHEN batch_count < batch_size;
  END LOOP;
  table_name := 'mission_state_events';
  rows_deleted := total_count;
  RETURN NEXT;

  total_count := 0;
  LOOP
    DELETE FROM public.agent_runtime_events
    WHERE ctid IN (
      SELECT ctid FROM public.agent_runtime_events
      WHERE created_at < cutoff
      LIMIT batch_size
    );
    GET DIAGNOSTICS batch_count = ROW_COUNT;
    total_count := total_count + batch_count;
    EXIT WHEN batch_count < batch_size;
  END LOOP;
  table_name := 'agent_runtime_events';
  rows_deleted := total_count;
  RETURN NEXT;

  total_count := 0;
  LOOP
    DELETE FROM public.agent_action_events
    WHERE ctid IN (
      SELECT ctid FROM public.agent_action_events
      WHERE created_at < cutoff
      LIMIT batch_size
    );
    GET DIAGNOSTICS batch_count = ROW_COUNT;
    total_count := total_count + batch_count;
    EXIT WHEN batch_count < batch_size;
  END LOOP;
  table_name := 'agent_action_events';
  rows_deleted := total_count;
  RETURN NEXT;

  total_count := 0;
  LOOP
    DELETE FROM public.llm_usage_events
    WHERE ctid IN (
      SELECT ctid FROM public.llm_usage_events
      WHERE created_at < cutoff
      LIMIT batch_size
    );
    GET DIAGNOSTICS batch_count = ROW_COUNT;
    total_count := total_count + batch_count;
    EXIT WHEN batch_count < batch_size;
  END LOOP;
  table_name := 'llm_usage_events';
  rows_deleted := total_count;
  RETURN NEXT;
END;
$$;

-- 3. Enforce NULLS NOT DISTINCT uniqueness on knowledge_jobs (PostgreSQL 15+)
-- so jobs with NULL doc_version_id (e.g., sigma notifications) cannot duplicate.
DO $$
DECLARE
  has_nulls_not_distinct BOOLEAN := FALSE;
BEGIN
  IF current_setting('server_version_num')::INT < 150000 THEN
    RAISE WARNING 'skipping knowledge_jobs NULLS NOT DISTINCT guard: PostgreSQL < 15 detected';
    RETURN;
  END IF;

  IF to_regclass('public.knowledge_jobs') IS NULL THEN
    RETURN;
  END IF;

  SELECT COALESCE(i.indnullsnotdistinct, FALSE)
  INTO has_nulls_not_distinct
  FROM pg_constraint c
  JOIN pg_index i ON i.indexrelid = c.conindid
  WHERE c.conrelid = 'public.knowledge_jobs'::regclass
    AND c.conname = 'knowledge_jobs_unique_target_uq';

  IF COALESCE(has_nulls_not_distinct, FALSE) THEN
    RETURN;
  END IF;

  -- Remove any existing duplicate NULL-key rows, keeping the newest row.
  DELETE FROM public.knowledge_jobs a
  USING public.knowledge_jobs b
  WHERE a.ctid < b.ctid
    AND a.revision_id = b.revision_id
    AND a.doc_version_id IS NOT DISTINCT FROM b.doc_version_id
    AND a.target_store = b.target_store
    AND a.operation = b.operation
    AND a.index_profile = b.index_profile;

  ALTER TABLE public.knowledge_jobs
    DROP CONSTRAINT IF EXISTS knowledge_jobs_unique_target_uq;

  ALTER TABLE public.knowledge_jobs
    ADD CONSTRAINT knowledge_jobs_unique_target_uq
    UNIQUE NULLS NOT DISTINCT (
      revision_id,
      doc_version_id,
      target_store,
      operation,
      index_profile
    );
END $$;
