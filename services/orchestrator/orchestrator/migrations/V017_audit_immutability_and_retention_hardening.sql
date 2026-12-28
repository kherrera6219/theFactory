-- V017: Audit immutability triggers, retention-safe hash-chain anchoring,
-- least-privilege prune function, monetary precision alignment, and RESTRICT FKs.
-- Idempotent and safe on both fresh and upgraded PostgreSQL 15+ databases.

-- 1. Enforce row-level immutability on compliance audit tables via BEFORE
--    UPDATE OR DELETE triggers (cannot be bypassed by table owner or superuser
--    accidental writes). DELETE is allowed ONLY when the transaction-local GUC
--    `thefactory.allow_audit_prune` is explicitly set to 'on' by
--    `prune_audit_tables()`.
CREATE OR REPLACE FUNCTION public.enforce_audit_immutability()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
  IF TG_OP = 'DELETE'
     AND current_setting('thefactory.allow_audit_prune', true) = 'on' THEN
    RETURN OLD;
  END IF;
  RAISE EXCEPTION
    'audit table % is immutable (% forbidden without thefactory.allow_audit_prune=on)',
    TG_TABLE_NAME,
    TG_OP
    USING ERRCODE = 'insufficient_privilege';
END;
$$;

DO $$
DECLARE
  tbl TEXT;
  trig_name TEXT;
BEGIN
  FOREACH tbl IN ARRAY ARRAY[
    'agent_action_events',
    'mission_audit_reports',
    'llm_usage_events'
  ] LOOP
    IF to_regclass(format('public.%I', tbl)) IS NULL THEN
      CONTINUE;
    END IF;
    trig_name := format('trg_%s_immutable', tbl);
    EXECUTE format('DROP TRIGGER IF EXISTS %I ON public.%I', trig_name, tbl);
    EXECUTE format(
      'CREATE TRIGGER %I BEFORE UPDATE OR DELETE ON public.%I '
      'FOR EACH ROW EXECUTE FUNCTION public.enforce_audit_immutability()',
      trig_name,
      tbl
    );
  END LOOP;
END $$;

-- 2. Update prune_audit_tables() to set the transaction-local prune GUC and
--    insert a CHAIN_PRUNE_ANCHOR checkpoint row per project before deleting
--    aged agent_action_events so verify_audit_chain() remains valid post-prune.
CREATE OR REPLACE FUNCTION public.prune_audit_tables(retention_days INTEGER DEFAULT 90)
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
  anchor_rec RECORD;
  anchor_id TEXT;
BEGIN
  PERFORM set_config('thefactory.allow_audit_prune', 'on', true);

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

  -- Record a CHAIN_PRUNE_ANCHOR checkpoint row preserving the last pruned
  -- event_digest_sha256 for each project before deleting aged rows.
  FOR anchor_rec IN
    SELECT DISTINCT ON (project_id)
      project_id,
      mission_id,
      event_id,
      event_digest_sha256,
      created_at
    FROM public.agent_action_events
    WHERE created_at < cutoff
      AND event_type <> 'CHAIN_PRUNE_ANCHOR'
    ORDER BY project_id ASC, created_at DESC, event_id DESC
  LOOP
    anchor_id := '0000-anchor-' || md5(
      anchor_rec.project_id || ':' ||
      anchor_rec.event_digest_sha256 || ':' ||
      anchor_rec.created_at::text
    );
    DELETE FROM public.agent_action_events
    WHERE project_id = anchor_rec.project_id
      AND event_type = 'CHAIN_PRUNE_ANCHOR'
      AND created_at <= anchor_rec.created_at
      AND event_id <> anchor_id;

    INSERT INTO public.agent_action_events (
      event_id,
      project_id,
      mission_id,
      agent_id,
      service_name,
      event_type,
      status,
      object_type,
      object_id,
      started_at,
      ended_at,
      duration_ms,
      payload_summary_json,
      prev_event_digest_sha256,
      event_digest_sha256,
      created_at
    )
    VALUES (
      anchor_id,
      anchor_rec.project_id,
      anchor_rec.mission_id,
      'SYSTEM-RETENTION',
      'postgres-retention',
      'CHAIN_PRUNE_ANCHOR',
      'SUCCESS',
      'audit_chain_checkpoint',
      anchor_rec.event_id,
      anchor_rec.created_at,
      anchor_rec.created_at,
      0,
      jsonb_build_object(
        'anchor_type', 'retention_prune',
        'pruned_before', cutoff,
        'last_pruned_event_id', anchor_rec.event_id,
        'last_pruned_digest', anchor_rec.event_digest_sha256
      ),
      NULL,
      anchor_rec.event_digest_sha256,
      anchor_rec.created_at
    )
    ON CONFLICT (event_id) DO NOTHING;
  END LOOP;

  total_count := 0;
  LOOP
    DELETE FROM public.agent_action_events
    WHERE ctid IN (
      SELECT ctid FROM public.agent_action_events
      WHERE created_at < cutoff
        AND event_type <> 'CHAIN_PRUNE_ANCHOR'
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

-- 3. Revoke PUBLIC execute on the SECURITY DEFINER prune function.
REVOKE EXECUTE ON FUNCTION public.prune_audit_tables(INTEGER) FROM PUBLIC;

-- 4. Align llm_usage_events.uncached_cost_usd to NUMERIC(12, 8) matching
--    estimated_cost_usd (eliminates floating-point savings drift).
DO $$
DECLARE
  col_type TEXT;
BEGIN
  SELECT data_type
  INTO col_type
  FROM information_schema.columns
  WHERE table_schema = 'public'
    AND table_name = 'llm_usage_events'
    AND column_name = 'uncached_cost_usd';

  IF col_type IS NOT NULL AND col_type <> 'numeric' THEN
    ALTER TABLE public.llm_usage_events
      ALTER COLUMN uncached_cost_usd TYPE NUMERIC(12, 8)
      USING ROUND(uncached_cost_usd::numeric, 8);
  END IF;
END $$;

-- 5. Replace ON DELETE CASCADE with ON DELETE RESTRICT on immutable audit-table
--    foreign keys to missions(mission_id) so deleting a mission cannot silently
--    cascade-wipe immutable audit history.
DO $$
DECLARE
  fk_rec RECORD;
  new_conname TEXT;
BEGIN
  FOR fk_rec IN
    SELECT
      cls.relname AS tbl_name,
      con.conname AS con_name
    FROM pg_constraint con
    JOIN pg_class cls ON cls.oid = con.conrelid
    JOIN pg_namespace nsp ON nsp.oid = cls.relnamespace
    JOIN pg_class ref_cls ON ref_cls.oid = con.confrelid
    WHERE nsp.nspname = 'public'
      AND con.contype = 'f'
      AND cls.relname IN ('mission_audit_reports', 'agent_action_events', 'llm_usage_events')
      AND ref_cls.relname = 'missions'
      AND con.confdeltype = 'c'
  LOOP
    new_conname := format('%s_mission_id_fkey', fk_rec.tbl_name);
    EXECUTE format(
      'ALTER TABLE public.%I DROP CONSTRAINT %I',
      fk_rec.tbl_name,
      fk_rec.con_name
    );
    EXECUTE format(
      'ALTER TABLE public.%I ADD CONSTRAINT %I '
      'FOREIGN KEY (mission_id) REFERENCES public.missions(mission_id) ON DELETE RESTRICT',
      fk_rec.tbl_name,
      new_conname
    );
  END LOOP;
END $$;
