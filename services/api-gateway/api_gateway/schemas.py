"""Pydantic request and response schemas for api-gateway."""

from __future__ import annotations

import json
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

_METADATA_MAX_BYTES = 4096
_VAULT_MAX_BYTES = 24576


class MissionAttachment(BaseModel):
    file_id: str
    filename: str
    content_type: str
    size_bytes: int = 0
    purpose: str | None = "reference"


class MissionCreate(BaseModel):
    prompt: str = Field(min_length=3)
    requested_target_language: str | None = None
    source_code: str | None = Field(default=None, max_length=512_000)
    mission_type: str | None = None
    depth_mode: str | None = None
    output_mode: str | None = None
    data_classification: str | None = None
    attachments: list[MissionAttachment] = Field(default_factory=list)
    global_style_directives: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)

    def model_post_init(self, __context: Any) -> None:
        # `metadata["vault"]` is stripped into Redis by `split_vault()` before
        # persistence, so it must not consume the persisted metadata budget
        # (a 43-agent `agent_routes_json` payload alone can approach ~3.5 KB).
        non_vault = {k: v for k, v in self.metadata.items() if k != "vault"}
        serialized = json.dumps(non_vault, separators=(",", ":"))
        if len(serialized.encode("utf-8")) > _METADATA_MAX_BYTES:
            raise ValueError(
                f"metadata exceeds maximum allowed size of {_METADATA_MAX_BYTES} bytes"
            )
        if "vault" in self.metadata:
            vault_serialized = json.dumps(self.metadata["vault"], separators=(",", ":"))
            if len(vault_serialized.encode("utf-8")) > _VAULT_MAX_BYTES:
                raise ValueError(
                    f"metadata.vault exceeds maximum allowed size of {_VAULT_MAX_BYTES} bytes"
                )


class MissionRecord(BaseModel):
    mission_id: str
    prompt: str
    requested_target_language: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    project_id: str | None = None
    lifecycle_engine: str | None = None
    state: str
    created_at: str


class MissionStateUpdate(BaseModel):
    new_state: str
    expected_state: str | None = None


class AlertStateUpdate(BaseModel):
    state: str = Field(pattern="^(acknowledged|resolved)$")


class BuilderPreviewRequest(BaseModel):
    request: str = Field(min_length=3, max_length=4000)
    constraints: list[str] = Field(default_factory=list)
    view_mode: str | None = Field(default=None, pattern="^(desktop|tablet|mobile)$")
    provider: str | None = Field(default=None, pattern="^(openai|anthropic|gemini|offline)$")
    model: str | None = Field(default=None, min_length=2, max_length=120)
    reasoning_effort: str | None = Field(
        default=None,
        pattern="^(none|minimal|low|medium|high|xhigh)$",
    )
    thinking_budget: int | None = Field(default=None, ge=-1, le=65536)


class MissionMetadataPatchRequest(BaseModel):
    model_config = ConfigDict(extra="allow")
    metadata: dict[str, Any] | None = None


class ResolveQcBlockRequest(BaseModel):
    model_config = ConfigDict(extra="allow")
    instruction: str | None = Field(default=None, max_length=20_000)
    message: str | None = Field(default=None, max_length=20_000)
    notes: str | None = Field(default=None, max_length=20_000)
    operator_note: str | None = Field(default=None, max_length=20_000)
    auto_retry: bool | None = None


class SowCreateRequest(BaseModel):
    model_config = ConfigDict(extra="allow")
    prompt: str | None = Field(default=None, max_length=200_000)
    project_id: str | None = Field(default=None, max_length=128)
    mission_id: str | None = Field(default=None, max_length=128)
    title: str | None = Field(default=None, max_length=300)
    summary: str | None = Field(default=None, max_length=4000)
    scope: dict[str, Any] | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class PmFeatureContractRequest(BaseModel):
    model_config = ConfigDict(extra="allow")
    prompt: str | None = Field(default=None, max_length=200_000)
    request: str | None = Field(default=None, max_length=200_000)
    project_id: str | None = Field(default=None, max_length=128)
    mission_type: str | None = Field(default=None, max_length=64)
    requested_target_language: str | None = Field(default=None, max_length=64)
    build_tier: str | None = Field(default=None, max_length=64)
    metadata: dict[str, Any] = Field(default_factory=dict)


class KnowledgePackPreviewRequest(BaseModel):
    model_config = ConfigDict(extra="allow")
    pack_name: str | None = Field(default=None, max_length=128)
    scope: str | None = Field(default=None, max_length=64)
    owner: str | None = Field(default=None, max_length=128)


class KnowledgePackStageRequest(BaseModel):
    model_config = ConfigDict(extra="allow")
    pack_name: str | None = Field(default=None, max_length=128)
    scope: str | None = Field(default=None, max_length=64)
    owner: str | None = Field(default=None, max_length=128)
    idempotency_key: str | None = Field(default=None, max_length=256)
    expected_digest: str | None = Field(default=None, max_length=128)
    expected_generation: int | None = Field(default=None, ge=0)


class KnowledgePackApproveRequest(BaseModel):
    model_config = ConfigDict(extra="allow")
    import_id: str | None = Field(default=None, max_length=128)
    expected_digest: str | None = Field(default=None, max_length=128)


class KnowledgePackPublishRequest(BaseModel):
    model_config = ConfigDict(extra="allow")
    import_id: str | None = Field(default=None, max_length=128)
    expected_generation: int | None = Field(default=None, ge=0)
    expected_digest: str | None = Field(default=None, max_length=128)
    policy: str | None = Field(default=None, max_length=64)


class KnowledgePackQueryRequest(BaseModel):
    model_config = ConfigDict(extra="allow")
    query: str | None = Field(default=None, max_length=1000)
    scope: str | None = Field(default=None, max_length=64)
    owner: str | None = Field(default=None, max_length=128)
    language: str | None = Field(default=None, max_length=32)
    agent_id: str | None = Field(default=None, max_length=64)
    top_k: int | None = Field(default=None, ge=1, le=25)
    snapshot_id: str | None = Field(default=None, max_length=128)
    review_import_id: str | None = Field(default=None, max_length=128)


class KnowledgePackRollbackRequest(BaseModel):
    model_config = ConfigDict(extra="allow")
    pack_key: str | None = Field(default=None, max_length=256)
    target_revision_id: str | None = Field(default=None, max_length=128)
    expected_generation: int | None = Field(default=None, ge=0)
    reason: str | None = Field(default=None, max_length=500)


class KnowledgePackRevokeRequest(BaseModel):
    model_config = ConfigDict(extra="allow")
    pack_key: str | None = Field(default=None, max_length=256)
    doc_version_id: str | None = Field(default=None, max_length=128)
    revision_id: str | None = Field(default=None, max_length=128)
    reason: str | None = Field(default=None, max_length=500)


class KnowledgePackUploadRequest(BaseModel):
    model_config = ConfigDict(extra="allow")
    archive_b64: str | None = Field(default=None, max_length=15_000_000)
    pack_name: str | None = Field(default=None, max_length=128)


class KnowledgePackProcessJobsRequest(BaseModel):
    model_config = ConfigDict(extra="allow")
    revision_id: str | None = Field(default=None, max_length=128)
    limit: int | None = Field(default=None, ge=1, le=500)


class TokenRevokeRequest(BaseModel):
    jti: str = Field(min_length=1, max_length=256)
    expires_in_seconds: int = Field(default=3600, ge=1, le=604800)
