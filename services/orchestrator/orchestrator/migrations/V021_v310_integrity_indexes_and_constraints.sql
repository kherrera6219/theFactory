-- V021: v3.1.0 integrity constraints, monetary precision alignment, audit TRUNCATE
-- immutability trigger, and missions JSONB expression indexes.
-- Additive, transactional, and fully idempotent on fresh and upgraded PostgreSQL 15+.

-- 1. Convert V019 monetary columns from DOUBLE PRECISION to NUMERIC(12, 6)
--    matching V018 precision.
DO $$
DECLARE
  rec RECORD;
  col_type TEXT;
BEGIN
  FOR rec IN
    SELECT * FROM (
      VALUES
        ('project_epics', 'budget_cap_usd'),
        ('project_epic_components', 'estimated_usd'),
        ('project_epic_components', 'reserved_usd')
    ) AS cols(tbl_name, col_name)
  LOOP
    SELECT data_type
    INTO col_type
    FROM information_schema.columns
    WHERE table_schema = 'public'
      AND table_name = rec.tbl_name
      AND column_name = rec.col_name;

    IF col_type IS NOT NULL AND col_type <> 'numeric' THEN
      EXECUTE format(
        'ALTER TABLE public.%I ALTER COLUMN %I TYPE NUMERIC(12, 6) USING ROUND(%I::numeric, 6)',
        rec.tbl_name,
        rec.col_name,
        rec.col_name
      );
    END IF;
  END LOOP;
END $$;

-- 2. Add nullable foreign keys (ON DELETE SET NULL) to missions(mission_id) on
--    V019/V020 child tables where safe. If legacy orphan rows exist, install
--    as NOT VALID and emit a warning so upgrades remain non-destructive.
DO $$
DECLARE
  rec RECORD;
  has_orphans BOOLEAN;
BEGIN
  FOR rec IN
    SELECT * FROM (
      VALUES
        ('project_epic_components', 'child_mission_id', 'project_epic_components_child_mission_fkey'),
        ('project_workflow_recordings', 'mission_id', 'project_workflow_recordings_mission_fkey'),
        ('nightshift_proposals', 'spawned_mission_id', 'nightshift_proposals_spawned_mission_fkey')
    ) AS fks(tbl_name, col_name, con_name)
  LOOP
    IF to_regclass(format('public.%I', rec.tbl_name)) IS NULL THEN
      CONTINUE;
    END IF;
    IF EXISTS (
      SELECT 1
      FROM pg_constraint con
      JOIN pg_class cls ON cls.oid = con.conrelid
      JOIN pg_namespace nsp ON nsp.oid = cls.relnamespace
      WHERE nsp.nspname = 'public'
        AND cls.relname = rec.tbl_name
        AND con.conname = rec.con_name
    ) THEN
      CONTINUE;
    END IF;

    EXECUTE format(
      'SELECT EXISTS ('
      '  SELECT 1 FROM public.%I t '
      '  WHERE t.%I IS NOT NULL '
      '    AND NOT EXISTS (SELECT 1 FROM public.missions m WHERE m.mission_id = t.%I)'
      ')',
      rec.tbl_name,
      rec.col_name,
      rec.col_name
    ) INTO has_orphans;

    IF has_orphans THEN
      RAISE WARNING 'Adding % on %.% as NOT VALID due to legacy orphan rows',
        rec.con_name, rec.tbl_name, rec.col_name;
      EXECUTE format(
        'ALTER TABLE public.%I ADD CONSTRAINT %I '
        'FOREIGN KEY (%I) REFERENCES public.missions(mission_id) ON DELETE SET NULL NOT VALID',
        rec.tbl_name,
        rec.con_name,
        rec.col_name
      );
    ELSE
      EXECUTE format(
        'ALTER TABLE public.%I ADD CONSTRAINT %I '
        'FOREIGN KEY (%I) REFERENCES public.missions(mission_id) ON DELETE SET NULL',
        rec.tbl_name,
        rec.con_name,
        rec.col_name
      );
    END IF;
  END LOOP;
END $$;

-- 3. Add non-negative monetary CHECK constraints and weekly >= nightly cap guard.
DO $$
DECLARE
  rec RECORD;
BEGIN
  FOR rec IN
    SELECT * FROM (
      VALUES
        ('project_sprints', 'project_sprints_budget_cap_nonneg_chk',
         'budget_cap_usd IS NULL OR budget_cap_usd >= 0'),
        ('project_epics', 'project_epics_budget_cap_nonneg_chk',
         'budget_cap_usd IS NULL OR budget_cap_usd >= 0'),
        ('project_epic_components', 'project_epic_components_amounts_nonneg_chk',
         'estimated_usd >= 0 AND reserved_usd >= 0'),
        ('nightshift_runs', 'nightshift_runs_caps_nonneg_chk',
         'allocated_cap_usd >= 0 AND spent_usd >= 0'),
        ('nightshift_project_policies', 'nightshift_policies_weekly_ge_nightly_chk',
         'weekly_cap_usd >= nightly_cap_usd'),
        ('nightshift_proposals', 'nightshift_proposals_amounts_nonneg_chk',
         'estimated_fix_cost_usd >= 0 AND run_spent_usd >= 0')
    ) AS chks(tbl_name, con_name, expr_sql)
  LOOP
    IF to_regclass(format('public.%I', rec.tbl_name)) IS NULL THEN
      CONTINUE;
    END IF;
    IF EXISTS (
      SELECT 1
      FROM pg_constraint con
      JOIN pg_class cls ON cls.oid = con.conrelid
      JOIN pg_namespace nsp ON nsp.oid = cls.relnamespace
      WHERE nsp.nspname = 'public'
        AND cls.relname = rec.tbl_name
        AND con.conname = rec.con_name
    ) THEN
      CONTINUE;
    END IF;
    EXECUTE format(
      'ALTER TABLE public.%I ADD CONSTRAINT %I CHECK (%s)',
      rec.tbl_name,
      rec.con_name,
      rec.expr_sql
    );
  END LOOP;
END $$;

-- 4. Statement-level BEFORE TRUNCATE trigger on V017 immutable audit tables.
CREATE OR REPLACE FUNCTION public.enforce_audit_no_truncate()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
  RAISE EXCEPTION
    'audit table % is immutable (TRUNCATE forbidden)',
    TG_TABLE_NAME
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
    trig_name := format('trg_%s_no_truncate', tbl);
    EXECUTE format('DROP TRIGGER IF EXISTS %I ON public.%I', trig_name, tbl);
    EXECUTE format(
      'CREATE TRIGGER %I BEFORE TRUNCATE ON public.%I '
      'FOR EACH STATEMENT EXECUTE FUNCTION public.enforce_audit_no_truncate()',
      trig_name,
      tbl
    );
  END LOOP;
END $$;

-- 5. Expression indexes for common JSONB filters on missions.
CREATE INDEX IF NOT EXISTS idx_missions_tenant_created
ON public.missions ((metadata_json ->> 'tenant_id'), created_at DESC)
WHERE metadata_json ->> 'tenant_id' IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_missions_last_chain_event_active
ON public.missions ((metadata_json ->> 'last_chain_event_type'))
WHERE state NOT IN ('COMPLETE', 'FAILED')
  AND metadata_json ->> 'last_chain_event_type' IS NOT NULL;
