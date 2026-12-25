import { fetchJson, missionApiUrl } from "./http";

export type KnowledgePackSummary = {
  pack_id: string;
  version: string;
  release_status: string;
  eligible_count: number;
  total_raw_bytes: number;
  candidate_digest: string;
  valid: boolean;
  error_count: number;
};

export type KnowledgePackRevision = {
  revision_id: string;
  pack_key: string;
  release_label: string;
  candidate_digest: string;
  parent_revision_id: string | null;
  state: string;
  approval_actor: string | null;
  approved_at: string | null;
  published_by: string | null;
  published_at: string | null;
  revoked_by: string | null;
  revoked_at: string | null;
  created_at: string;
};

export type KnowledgePackRevisionsResponse = {
  pack_key: string;
  pack: {
    pack_key: string;
    active_revision_id: string | null;
    generation: number;
    auth_epoch: number;
  } | null;
  revisions: KnowledgePackRevision[];
  store_status: Record<string, string>;
  jobs: Array<{
    job_id: string;
    target_store: string;
    state: string;
    retry_count: number;
  }>;
};

export async function listKnowledgePacks(): Promise<{
  catalog_dir: string;
  count: number;
  packs: KnowledgePackSummary[];
}> {
  return fetchJson(missionApiUrl("/v1/knowledge-packs"));
}

export async function getKnowledgePackRevisions(
  packName: string,
  scope = "organization",
  owner = "default",
): Promise<KnowledgePackRevisionsResponse> {
  return fetchJson(
    missionApiUrl(
      `/v1/knowledge-packs/${encodeURIComponent(packName)}/revisions?scope=${encodeURIComponent(scope)}&owner=${encodeURIComponent(owner)}`,
    ),
  );
}

export async function previewKnowledgePack(body: {
  pack_name: string;
  scope?: string;
  owner?: string;
}): Promise<Record<string, unknown>> {
  return fetchJson(missionApiUrl("/v1/knowledge-packs/preview"), {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export async function stageKnowledgePack(body: {
  pack_name: string;
  scope?: string;
  owner?: string;
  idempotency_key: string;
  expected_digest?: string;
  expected_generation?: number;
}): Promise<Record<string, unknown>> {
  return fetchJson(missionApiUrl("/v1/knowledge-packs/stage"), {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export async function approveKnowledgePack(body: {
  import_id: string;
  expected_digest: string;
}): Promise<Record<string, unknown>> {
  return fetchJson(missionApiUrl("/v1/knowledge-packs/approve"), {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export async function publishKnowledgePack(body: {
  import_id: string;
  expected_generation: number;
  expected_digest: string;
  policy?: string;
}): Promise<Record<string, unknown>> {
  return fetchJson(missionApiUrl("/v1/knowledge-packs/publish"), {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export async function queryKnowledgePacks(body: {
  query: string;
  scope?: string;
  owner?: string;
  language?: string;
  agent_id?: string;
  top_k?: number;
  review_import_id?: string;
}): Promise<{
  eligible_doc_count: number;
  backend_used?: string;
  cache_hit?: boolean;
  results: Array<{
    id: string;
    title: string;
    summary: string;
    deliverable: string;
    score: number;
    source: string;
    url: string;
  }>;
}> {
  return fetchJson(missionApiUrl("/v1/knowledge-packs/query"), {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export async function rollbackKnowledgePack(body: {
  pack_key: string;
  target_revision_id: string;
  expected_generation: number;
  reason: string;
}): Promise<Record<string, unknown>> {
  return fetchJson(missionApiUrl("/v1/knowledge-packs/rollback"), {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export async function revokeKnowledgePack(body: {
  pack_key: string;
  revision_id?: string;
  doc_version_id?: string;
  reason: string;
}): Promise<Record<string, unknown>> {
  return fetchJson(missionApiUrl("/v1/knowledge-packs/revoke"), {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export async function processKnowledgePackJobs(body: {
  revision_id?: string;
  limit?: number;
} = {}): Promise<Record<string, number | string | null>> {
  return fetchJson(missionApiUrl("/v1/knowledge-packs/jobs/process"), {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export async function uploadKnowledgePack(body: {
  archive_b64: string;
  pack_name?: string;
}): Promise<Record<string, unknown>> {
  return fetchJson(missionApiUrl("/v1/knowledge-packs/upload"), {
    method: "POST",
    body: JSON.stringify(body),
  });
}
