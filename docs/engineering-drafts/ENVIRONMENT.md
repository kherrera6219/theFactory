# Environment variable index

Document version: 2026.12.31
Last updated: 2026-12-31
Status: Reference
Audience: Operators and maintainers

[Document ID TF-23-003](../MASTER_INDEX.md#section-23)

[Reader guide](README.md) · [Configuration decisions](CONFIGURATION.md) | Applies to 3.1.1 at `0fe81d3`

## Scope and notation

This inventory lists 408 distinct names. It compares 372 active assignments in the example file with 276 substitution names in the base Compose text and 209 distinct literal lookups in four settings readers. Sets overlap. Comments, dynamic names, other services and overlays may use additional names. Presence in a file is not proof that a running service receives a value.

| Marker | Definition |
|---|---|
| E | Active assignment in [the example environment](../../.env.example) |
| C | Interpolation reference in [base Compose](../../deploy/docker-compose.yaml), including host and build settings |
| O | Literal environment lookup in [orchestrator settings](../../services/orchestrator/orchestrator/settings.py) |
| P | Literal environment lookup in [provider configuration](../../services/orchestrator/orchestrator/llm_delegation/config.py) |
| S | Direct environment reference in [operator sessions](../../apps/mission-control/app/lib/server/operator-session.ts) |
| V | Direct environment reference in [vault selection](../../apps/mission-control/app/lib/server/vault.ts) |

The sample column uses the checked-in example and selected Compose defaults. A dash means no sample is shown. Blank means assigned an empty value. Withheld covers credentials and endpoint-like fields. See source denotes a value outside the short list of simple literals shown here. Never use this reference as an environment file.

Compose passes `QDRANT_API_KEY` to Qdrant as `QDRANT__SERVICE__API_KEY`. The container unsets the latter when empty. Set `DEPENDENCY_PROVISIONER_OTEL_TRACING_ENABLED` to enable tracing for the provisioner. It defaults to `false`.

- [Operator access and identity](#operator-access-and-identity) (53)
- [Model providers and research](#model-providers-and-research) (40)
- [Data, caches and recovery](#data-caches-and-recovery) (88)
- [Testing, isolation and delivery](#testing-isolation-and-delivery) (43)
- [Agent routing and capacity](#agent-routing-and-capacity) (72)
- [Events and workflow](#events-and-workflow) (65)
- [Services, monitoring and tooling](#services-monitoring-and-tooling) (47)

## Operator access and identity

| Variable | Sources | Example |
|---|---|---|
| `AGENT_MCP_SERVERS_JSON` | C O | Blank |
| `DATA_CLASSIFICATION` | C O | `INTERNAL` |
| `LOCAL_ONLY_LLM_ENFORCED` | C O P | `false` |
| `MISSION_VAULT_ENCRYPTION_KEY` | E C | Withheld |
| `DEPENDENCY_PROVISIONER_API_KEY` | E C O P | Withheld |
| `DOCKER_PROXY_ALLOW_NETWORKS` | C | `0` |
| `SANDBOX_RUNNER_API_KEY` | E C O | Withheld |
| `APPROVAL_HMAC_SECRET` | E C | Withheld |
| `APPROVAL_TTL_SECONDS` | E C | `86400` |
| `ARTIFACT_SIGNING_KEY_FILE` | E | Withheld |
| `ARTIFACT_SIGNING_KEY_PATH` | E | Withheld |
| `ARTIFACT_SIGNING_KEY_SOURCE` | E | Withheld |
| `AUTH_MODE` | E C | `api_key` |
| `CORS_ALLOW_ORIGINS` | E C | See source |
| `DEMO_API_KEY` | E | Withheld |
| `GATEWAY_ADMIN_BYPASS` | E | `false` |
| `INTERNAL_SERVICE_API_KEY` | E C O V | Withheld |
| `MISSION_CONTROL_ADMIN_KEY` | E C S V | Withheld |
| `MISSION_CONTROL_ALLOWED_HOSTS` | E C | Blank |
| `MISSION_CONTROL_BYPASS_AUTH` | S | — |
| `MISSION_CONTROL_DESKTOP_TOKEN` | S | — |
| `MISSION_CONTROL_HOST_BIND` | E C | `127.0.0.1` |
| `MISSION_CONTROL_HOST_PORT` | E C | `3100` |
| `MISSION_CONTROL_SESSION_SECRET` | E C S | Withheld |
| `MISSION_CONTROL_SESSION_SECURE` | E C S | `false` |
| `MISSION_CONTROL_SESSION_TTL_SECONDS` | E C S | `28800` |
| `OIDC_ALLOWED_ALGORITHMS` | E C | See source |
| `OIDC_AUDIENCE` | E C | Blank |
| `OIDC_ENFORCE_OPERATOR_ROUTES` | E | `true` |
| `OIDC_ISSUER_URL` | E C | Withheld |
| `OIDC_JWKS_URL` | E C | Withheld |
| `OIDC_LEEWAY_SECONDS` | E C | `60` |
| `OIDC_OPERATOR_ROLE` | E | See source |
| `OIDC_REQUIRED_ROLE` | E C | See source |
| `OIDC_ROLE_CLAIMS` | E C | See source |
| `OIDC_SCOPE_CLAIMS` | E C | See source |
| `OIDC_SHARED_SECRET` | E C | Withheld |
| `OPERATOR_SESSION_BYPASS` | C S | — |
| `SERVICE_API_KEY` | E | Withheld |
| `VAULT_ADDR` | E V | Blank |
| `VAULT_ADMIN_KEY` | E C S | Withheld |
| `VAULT_DATA_PATH` | V | — |
| `VAULT_ENFORCE_SLOT_TTL` | E V | `true` |
| `VAULT_KV_MOUNT` | E V | See source |
| `VAULT_KV_PREFIX` | E V | See source |
| `VAULT_NAMESPACE` | E V | Blank |
| `VAULT_ROLE_ID` | E V | Blank |
| `VAULT_SECRET_ID` | E V | Withheld |
| `VAULT_SLOT_ROTATION_WARNING_DAYS` | E V | `14` |
| `VAULT_SLOT_ROTATION_WARNING_SECONDS` | V | — |
| `VAULT_SLOT_TTL_DAYS` | E V | `90` |
| `VAULT_SLOT_TTL_SECONDS` | V | — |
| `VAULT_TOKEN` | E V | Withheld |

## Model providers and research

| Variable | Sources | Example |
|---|---|---|
| `ANTHROPIC_API_KEY` | E C P | Withheld |
| `ANTHROPIC_BASE_URL` | E C P V | Withheld |
| `ANTHROPIC_MODEL` | E C | See source |
| `ANTHROPIC_THINKING_BUDGET_TOKENS` | E C | `8192` |
| `ANTHROPIC_THINKING_MODE` | E C | `enabled` |
| `ANTHROPIC_TIMEOUT_SECONDS` | E C P | `180` |
| `ANTHROPIC_VERSION` | E C P V | `2023-06-01` |
| `CIRCUIT_FAILURE_THRESHOLD` | E | `3` |
| `CIRCUIT_RECOVERY_SECONDS` | E | `60` |
| `GEMINI_API_KEY` | E C P | Withheld |
| `GEMINI_BASE_URL` | E C P V | Withheld |
| `GEMINI_EXPLICIT_CACHE_ENABLED` | C P | `true` |
| `GEMINI_GROUNDING_ENABLED` | E C P | `true` |
| `GEMINI_MODEL` | E C | `gemini-4-tiered` |
| `GEMINI_THINKING_BUDGET` | E C | Blank |
| `GEMINI_THINKING_LEVEL` | E C P | `high` |
| `GEMINI_TIMEOUT_SECONDS` | E C P | `180` |
| `LLM_CODEGEN_MAX_OUTPUT_TOKENS` | E C P | `65536` |
| `LLM_CODEGEN_THINKING_LEVEL` | E C P | `medium` |
| `LLM_CODEGEN_TIMEOUT_SECONDS` | E C P | `600` |
| `LLM_MAX_RETRIES` | E P | `2` |
| `LLM_PROVIDER` | E C | `gemini` |
| `LLM_RETRY_BASE_SECONDS` | E P | `1.0` |
| `LLM_SAFETY_BLOCK_ENABLED` | E C O P | `false` |
| `OLLAMA_BASE_URL` | P | — |
| `OLLAMA_TIMEOUT_SECONDS` | P | — |
| `OPENAI_API_KEY` | E C P | Withheld |
| `OPENAI_BASE_URL` | E C P V | Withheld |
| `OPENAI_MODEL` | E C | See source |
| `OPENAI_REASONING_EFFORT` | E C | `high` |
| `OPENAI_TIMEOUT_SECONDS` | E C P | `180` |
| `PII_GUARD_MODE` | E | See source |
| `PROMPT_GUARD_BLOCK_ENABLED` | E C P | `false` |
| `PROMPT_GUARD_BLOCK_LEVEL` | E C P | `high` |
| `PROMPT_GUARD_MODE` | E | See source |
| `PROMPT_INTEGRITY_ENFORCED` | E C | `false` |
| `PROVIDER_PREFLIGHT_REQUIRED` | C O | — |
| `RESEARCH_MODE` | E C O P | `offline` |
| `STANDARDS_RESEARCH_ENABLED` | E C O | `true` |
| `STANDARDS_WEB_RESEARCH_ENABLED` | E C O | `false` |

## Data, caches and recovery

| Variable | Sources | Example |
|---|---|---|
| `AUDIT_RETENTION_DAYS` | E C O | `90` |
| `DB_NAME_KNOWLEDGE_LAKE` | E | See source |
| `DB_NAME_LOGICNODE_REGISTRY` | E | See source |
| `DB_NAME_MODEL_STORE` | E | See source |
| `DB_NAME_STATE_GRAPH` | E | See source |
| `DB_NAME_TRACEABILITY_LEDGER` | E | See source |
| `DB_POOL_MAX_SIZE` | E O | `10` |
| `DB_POOL_MIN_SIZE` | E O | `1` |
| `DEEPWIKI_LLM_SUMMARIES_ENABLED` | E C O | `false` |
| `DELIVERY_DIR` | E O | See source |
| `FACTORY_DATA_ROOT` | E | See source |
| `FACTORY_POSTGRES_CERTS` | C | - |
| `FACTORY_REDIS_CERTS` | C | - |
| `KNOWLEDGE_EMBEDDING_API_KEY` | E C O | Withheld |
| `KNOWLEDGE_EMBEDDING_MODEL` | E C O | See source |
| `KNOWLEDGE_EMBEDDING_PROVIDER` | E C O | `gemini` |
| `KNOWLEDGE_EMBEDDING_TIMEOUT_SECONDS` | E C O | `10.0` |
| `KNOWLEDGE_PACKS_DIR` | O | - |
| `KNOWLEDGE_PACKS_ENABLED` | O | - |
| `KNOWLEDGE_PACKS_EXTRA_DIR` | C O | - |
| `KNOWLEDGE_REFRESH_ENABLED` | E C O | `true` |
| `KNOWLEDGE_REFRESH_INTERVAL_SECONDS` | E O | `3600` |
| `LOCAL_GIT_BINDING_ENABLED` | E C O | `true` |
| `MIGRATION_POSTGRES_URL` | E O | Withheld |
| `MILVUS_AUTH_ENABLED` | E C | `false` |
| `MILVUS_COLLECTION` | E C O | See source |
| `MILVUS_ENABLED` | E C O | `true` |
| `MILVUS_HOST_BIND` | E C | `127.0.0.1` |
| `MILVUS_HOST_PORT` | E C | `19530` |
| `MILVUS_METRICS_HOST_BIND` | E C | `127.0.0.1` |
| `MILVUS_METRICS_HOST_PORT` | E C | `9091` |
| `MILVUS_TIMEOUT_SECONDS` | E C O | `3.0` |
| `MILVUS_TOKEN` | E C O | Withheld |
| `MILVUS_URI` | E C O | Withheld |
| `MILVUS_VECTOR_SIZE` | E C O | `64` |
| `NEO4J_BOLT_HOST_BIND` | E C | `127.0.0.1` |
| `NEO4J_BOLT_HOST_PORT` | E C | `7687` |
| `NEO4J_DATABASE` | E C O | See source |
| `NEO4J_ENABLED` | E C O | `true` |
| `NEO4J_HTTP_HOST_BIND` | E C | `127.0.0.1` |
| `NEO4J_HTTP_HOST_PORT` | E C | `7474` |
| `NEO4J_PASSWORD` | E C O | Withheld |
| `NEO4J_TIMEOUT_SECONDS` | E C O | `3.0` |
| `NEO4J_URL` | E C O | Withheld |
| `NEO4J_USERNAME` | E C O | See source |
| `OBJECT_STORAGE_ACCESS_KEY` | E C O | Withheld |
| `OBJECT_STORAGE_BUCKET` | E C O | See source |
| `OBJECT_STORAGE_ENABLED` | E C O | `true` |
| `OBJECT_STORAGE_ENDPOINT` | E C O | Withheld |
| `OBJECT_STORAGE_FORCE_PATH_STYLE` | E C O | `true` |
| `OBJECT_STORAGE_LEGAL_HOLD_ON_FAIL` | E C O | `true` |
| `OBJECT_STORAGE_LOCAL_FALLBACK_ENABLED` | E C O | `false` |
| `OBJECT_STORAGE_PREFIX` | E C O | See source |
| `OBJECT_STORAGE_REGION` | E C O | See source |
| `OBJECT_STORAGE_REQUIRE_TLS` | E C O | `false` |
| `OBJECT_STORAGE_RETENTION_DAYS` | E C O | `90` |
| `OBJECT_STORAGE_SECRET_KEY` | E C O | Withheld |
| `OBJECT_STORAGE_SIZE_THRESHOLD_BYTES` | E O | `524288` |
| `OBJECT_STORAGE_TIMEOUT_SECONDS` | E C O | `5.0` |
| `OBJECT_STORE_HOST_BIND` | E C | `127.0.0.1` |
| `OBJECT_STORE_HOST_PORT` | E C | `9000` |
| `PGBOUNCER_HOST_PORT` | E C | `5432` |
| `PGBOUNCER_PORT` | E C | `5432` |
| `POSTGRES_DB` | E C | See source |
| `POSTGRES_HOST_BIND` | E C | `127.0.0.1` |
| `POSTGRES_HOST_PORT` | E C | `5433` |
| `POSTGRES_PASSWORD` | E C | Withheld |
| `POSTGRES_URL` | E O | Withheld |
| `POSTGRES_USER` | E C | See source |
| `POSTMORTEM_PLAYBOOK_DRAFTS_ENABLED` | E C O | `true` |
| `PROJECT_DEEPWIKI_ENABLED` | E C O | `true` |
| `QDRANT_API_KEY` | E C O | Withheld |
| `QDRANT__SERVICE__API_KEY` | C | — |
| `QDRANT_COLLECTION` | E C O | See source |
| `QDRANT_ENABLED` | E C O | `true` |
| `QDRANT_HOST_BIND` | E C | `127.0.0.1` |
| `QDRANT_HOST_PORT` | E C | `6334` |
| `QDRANT_TIMEOUT_SECONDS` | E C O | `3.0` |
| `QDRANT_URL` | E O | Withheld |
| `QDRANT_VECTOR_SIZE` | E C O | `256` |
| `REDIS_HOST_BIND` | E C | `127.0.0.1` |
| `REDIS_HOST_PORT` | E C | `6380` |
| `REDIS_PASSWORD` | E C | Withheld |
| `REDIS_URL` | E O | Withheld |
| `REFINED_IR_STORE_PATH` | E | See source |
| `REPO_AGENT_RULES_INGESTION_ENABLED` | E C O | `true` |
| `WORKSPACE_INDEXER_TREESITTER_ENABLED` | E C O | `true` |
| `WORKSPACE_ROOT` | E C O | See source |

## Testing, isolation and delivery

| Variable | Sources | Example |
|---|---|---|
| `AGENT_TOOLS_SANDBOX_DIAGNOSTICS_ENABLED` | E C O | `true` |
| `AUDIO_DESIGN_ENABLED` | E C O | `true` |
| `DEPABS_EXECUTION_ENABLED` | E C O | `false` |
| `DEPENDENCY_PROVISIONER_INTERNAL_MIRROR_URL` | E C O | Withheld |
| `DEPENDENCY_PROVISIONER_URL` | E C O | Withheld |
| `DEPENDENCY_PROVISIONER_OTEL_TRACING_ENABLED` | C | — |
| `DEP_CACHE_ROOT` | E C O | Blank |
| `DEP_CACHE_SHARED_BY_MANIFEST_ENABLED` | E C O | `false` |
| `DOCKER_BIN` | E C O | See source |
| `DOCUMENTATION_PACK_ENABLED` | E C O | `true` |
| `EPIC_COMPOSE_E2E_ENABLED` | E C O | `false` |
| `HW_TARGET_PROFILE` | E | Blank |
| `LIVE_COMPOSE_FILE` | E | See source |
| `LIVE_ENABLE_DISRUPTION_TESTS` | E | `false` |
| `LIVE_GATEWAY_URL` | E | Withheld |
| `LIVE_HTTP_TIMEOUT_SECONDS` | E | `30` |
| `LIVE_INTERNAL_SERVICE_API_KEY` | E | Withheld |
| `LIVE_ORCHESTRATOR_URL` | E | Withheld |
| `LIVE_STACK_ENABLED` | E | `false` |
| `MISSION_BEHAVIOURAL_ENFORCEMENT_ENABLED` | E C O | `false` |
| `MISSION_EQUIVALENCE_CONTRACT_ORACLE_ENABLED` | E C O | `true` |
| `MISSION_EQUIVALENCE_ENFORCEMENT_ENABLED` | E C O | `false` |
| `MISSION_EQUIVALENCE_PYTHON_EXECUTION_ENABLED` | E C O | `false` |
| `MISSION_SECURITY_COMPLIANCE_ENFORCEMENT_ENABLED` | E C O | Withheld |
| `PORT_TWO_PHASE_ENABLED` | E C O | `true` |
| `PREVIEW_INSPECTOR_RECORDER_ENABLED` | E C O | `true` |
| `REQUIREMENT_VALIDATION_ENFORCEMENT_ENABLED` | C O | — |
| `RQCA_AGENT_ENABLED` | E C O | `true` |
| `RQCA_ENFORCEMENT_ENABLED` | E C O | `true` |
| `RQCA_TEST_COMMAND_TEMPLATE` | E O | Blank |
| `SANDBOX_ALLOW_IMAGE_PULL` | C | `false` |
| `SANDBOX_BROWSER_IMAGE` | E C O | See source |
| `SANDBOX_DEPS_HOST_ROOT` | C | — |
| `SANDBOX_DEPS_ROOT` | O | — |
| `SANDBOX_EXECUTOR_URL` | C | — |
| `SANDBOX_SECCOMP_ENABLED` | C | `true` |
| `SANDBOX_VENDORED_TEST_IMAGES_ENABLED` | E C O | `true` |
| `SANDBOX_WORKSPACE_HOST_ROOT` | C | — |
| `SECURITY_ENGINEERING_ENABLED` | E C O | Withheld |
| `SECURITY_QC_ENFORCEMENT_ENABLED` | E C O | Withheld |
| `TESTDATA_AGENT_ENABLED` | E C O | `false` |
| `VISUAL_QC_ENABLED` | E C O | `true` |
| `VISUAL_QC_ENFORCEMENT_ENABLED` | E C O | `false` |

## Agent routing and capacity

| Variable | Sources | Example |
|---|---|---|
| `AGENT_01_PM_SERVICE_API_KEY` | E C | Withheld |
| `AGENT_02_CEO_SERVICE_API_KEY` | E C | Withheld |
| `AGENT_03_BROKER_SERVICE_API_KEY` | E C | Withheld |
| `AGENT_04_ACCOUNTANT_SERVICE_API_KEY` | E C | Withheld |
| `AGENT_05_SECURITY_SERVICE_API_KEY` | E C | Withheld |
| `AGENT_06_IS_SERVICE_API_KEY` | E C | Withheld |
| `AGENT_07_VC_SERVICE_API_KEY` | E C | Withheld |
| `AGENT_08_COMPLIANCE_SERVICE_API_KEY` | E C | Withheld |
| `AGENT_09_HW_SERVICE_API_KEY` | E C | Withheld |
| `AGENT_10_TESTER_SERVICE_API_KEY` | E C | Withheld |
| `AGENT_11_DEPLOY_SERVICE_API_KEY` | E C | Withheld |
| `AGENT_12_PODA_MGR_SERVICE_API_KEY` | E C | Withheld |
| `AGENT_13_PODA_AUDIT_SERVICE_API_KEY` | E C | Withheld |
| `AGENT_14_PYTHON_SERVICE_API_KEY` | E C | Withheld |
| `AGENT_15_JAVASCRIPT_SERVICE_API_KEY` | E C | Withheld |
| `AGENT_16_RUBY_SERVICE_API_KEY` | E C | Withheld |
| `AGENT_17_PHP_SERVICE_API_KEY` | E C | Withheld |
| `AGENT_18_PODB_MGR_SERVICE_API_KEY` | E C | Withheld |
| `AGENT_19_PODB_AUDIT_SERVICE_API_KEY` | E C | Withheld |
| `AGENT_20_C_SERVICE_API_KEY` | E C | Withheld |
| `AGENT_21_CPP_SERVICE_API_KEY` | E C | Withheld |
| `AGENT_22_RUST_SERVICE_API_KEY` | E C | Withheld |
| `AGENT_23_ZIG_SERVICE_API_KEY` | E C | Withheld |
| `AGENT_24_PODC_MGR_SERVICE_API_KEY` | E C | Withheld |
| `AGENT_25_PODC_AUDIT_SERVICE_API_KEY` | E C | Withheld |
| `AGENT_26_JAVA_SERVICE_API_KEY` | E C | Withheld |
| `AGENT_27_CSHARP_SERVICE_API_KEY` | E C | Withheld |
| `AGENT_28_SCALA_SERVICE_API_KEY` | E C | Withheld |
| `AGENT_29_KOTLIN_SERVICE_API_KEY` | E C | Withheld |
| `AGENT_30_PODD_MGR_SERVICE_API_KEY` | E C | Withheld |
| `AGENT_31_PODD_AUDIT_SERVICE_API_KEY` | E C | Withheld |
| `AGENT_32_MATLAB_SERVICE_API_KEY` | E C | Withheld |
| `AGENT_33_R_SERVICE_API_KEY` | E C | Withheld |
| `AGENT_34_JULIA_SERVICE_API_KEY` | E C | Withheld |
| `AGENT_35_MATHEMATICA_SERVICE_API_KEY` | E C | Withheld |
| `AGENT_36_GO_SERVICE_API_KEY` | E C | Withheld |
| `AGENT_37_HASKELL_SERVICE_API_KEY` | E C | Withheld |
| `AGENT_38_OCAML_SERVICE_API_KEY` | E C | Withheld |
| `AGENT_AUTOFILL_NON_POD_HEARTBEATS` | E | `true` |
| `AGENT_BINDING` | E | Blank |
| `AGENT_HARNESS_ENABLED_ROLES` | E C O | Blank |
| `AGENT_HEARTBEAT_INTERVAL_SECONDS` | E | `5` |
| `AGENT_HEARTBEAT_STALE_SECONDS` | E | `30` |
| `AGENT_HMAC_MAX_AGE_SECONDS` | E | `60` |
| `AGENT_HMAC_SIGNING_ENABLED` | E | Withheld |
| `AGENT_RUNTIME_GROUP` | E | See source |
| `AGENT_RUNTIME_NAME` | E | See source |
| `AGENT_SCALING_ENABLED` | E C O | `false` |
| `AGENT_SCALING_ITEMS_PER_INSTANCE` | E O | `25` |
| `AGENT_SCALING_MAX_INSTANCES` | E O | `8` |
| `AGENT_SERVICE_API_KEYS` | E O | Withheld |
| `AGENT_SERVICE_KEY_FILE` | E | Withheld |
| `AGENT_SERVICE_KEY_MODE` | E C O | Withheld |
| `AGENT_TOOLS_EDIT_HUNKS_ENABLED` | E C O | `true` |
| `AUDIT_SERVICE_API_KEY` | E C O | Withheld |
| `AUDIT_WORKER_GROUP` | E | See source |
| `AUDIT_WORKER_NAME` | E | See source |
| `EXPANDED_ROLES_LLM_ENABLED` | C O | — |
| `EXPANDED_ROSTER_ENABLED` | C O | — |
| `MAX_PARALLEL_SLICE_WORKERS` | E C O | `3` |
| `POD_A_SERVICE_API_KEY` | E C O | Withheld |
| `POD_B_SERVICE_API_KEY` | E C O | Withheld |
| `POD_C_SERVICE_API_KEY` | E C O | Withheld |
| `POD_DLQ_STREAM` | E | See source |
| `POD_D_SERVICE_API_KEY` | E C O | Withheld |
| `POD_E_LEGACY_ANALYSIS_ENABLED` | C O | — |
| `POD_NAME` | E | Blank |
| `POD_WORKER_GROUP` | E | See source |
| `POD_WORKER_NAME` | E | See source |
| `SUPPORTED_LANGUAGES` | E | See source |
| `TOPOLOGY_MODE` | E O | `condensed` |
| `WORKER_AGENT_ID` | E | Blank |

## Events and workflow

| Variable | Sources | Example |
|---|---|---|
| `AUDIT_DLQ_STREAM` | E | See source |
| `AUTO_TRANSITION_ENABLED` | E C O | `true` |
| `DEFAULT_EVENT_PRIORITY` | E O | See source |
| `EVENT_DRIVEN_CONTROL_PLANE_ENABLED` | E C O | `false` |
| `EVENT_SCHEMA_PATH` | E O | See source |
| `GIT_WORKTREE_SQUADS_ENABLED` | E C O | `false` |
| `IDEMPOTENCY_TTL_SECONDS` | E | `86400` |
| `INTAKE_DLQ_MAX_LEN` | E O | `1000` |
| `INTAKE_DLQ_STREAM` | E O | See source |
| `INTAKE_STREAM` | E O | See source |
| `INTAKE_TOPIC` | E O | See source |
| `LANGGRAPH_CHECKPOINTER` | E C O | `none` |
| `LANGGRAPH_CHECKPOINTER_POSTGRES_URL` | E C O | Withheld |
| `LANGGRAPH_CHECKPOINTER_SETUP` | E C O | `false` |
| `LANGGRAPH_CHECKPOINT_NAMESPACE` | E C O | Blank |
| `LANGGRAPH_ENABLED` | E C O | `false` |
| `LANGGRAPH_FAIL_OPEN` | E C O | `true` |
| `LANGGRAPH_THREAD_PREFIX` | E C O | See source |
| `LIFECYCLE_RECOVERY_MAX_MISSIONS` | E | `25` |
| `LIFECYCLE_RECOVERY_RETRY_SECONDS` | E | `60` |
| `LIVE_STREAM_BLOCK_MS` | E | `5000` |
| `LIVE_STREAM_COUNT` | E | `100` |
| `LIVE_STREAM_KEEPALIVE_SECONDS` | E | `30` |
| `MAX_FUSION_NODES` | E | `25` |
| `MAX_MESSAGE_BYTES` | E | `1048576` |
| `MAX_RECIPIENTS` | E | `25` |
| `MAX_STREAM_LEN` | E O | `20000` |
| `MCP_API_KEY` | E C O | Withheld |
| `MCP_BACKPRESSURE_LIMIT` | E | `1000` |
| `MCP_DEDUP_TTL_SECONDS` | E | `86400` |
| `MCP_HOST_BIND` | E C | `127.0.0.1` |
| `MCP_HOST_PORT` | E C | `8102` |
| `MCP_MESSAGE_TTL_SECONDS` | E | `300` |
| `MCP_PORT` | E | `8090` |
| `MERGE_QUEUE_AUTO_ENQUEUE_ENABLED` | E C O | `false` |
| `MERGE_QUEUE_ENABLED` | E C O | `false` |
| `MISSION_CONSUMER_GROUP` | E O | See source |
| `MISSION_CONSUMER_NAME` | E O | See source |
| `MISSION_CREATE_UPSTREAM_MAX_ATTEMPTS` | E | `4` |
| `MISSION_CREATE_UPSTREAM_RETRY_DELAY_SECONDS` | E | `0.5` |
| `MISSION_FALLBACK_POLICY` | C O | — |
| `MISSION_FLOW_V2_ENABLED` | E C O | `true` |
| `MISSION_INLINE_DIFF_REVIEW_ENABLED` | E C O | `true` |
| `MISSION_OUTPUT_HOST_ROOT` | C | — |
| `MULTI_DEPARTMENT_EPICS_ENABLED` | E C O | `false` |
| `NIGHTSHIFT_DEFAULT_ROUTING_MODE` | E C O | `tier4_economy` |
| `NIGHTSHIFT_SCHEDULER_ENABLED` | E C O | `false` |
| `NIGHTSHIFT_TICK_INTERVAL_SECONDS` | E C O | `60` |
| `NIGHTSHIFT_YIELD_TO_ACTIVE_MISSIONS` | E C O | `true` |
| `PM_AUTO_ACCEPT_DEFAULTS_ENABLED` | E C O | `true` |
| `PROTOCOL_BUS_API_KEY` | E C O | Withheld |
| `PROTOCOL_BUS_CONSUMER_ENABLED` | E C O | `true` |
| `PROTOCOL_BUS_URL` | E C O | Withheld |
| `SPRINT_BOARD_ENABLED` | E C O | `false` |
| `SPRINT_MAX_PARALLEL_MISSIONS` | E C O | `2` |
| `STALE_CONSUMER_IDLE_MS` | E O | `60000` |
| `STALE_CONSUMER_REAP_INTERVAL_SECONDS` | E O | `60` |
| `STATE_STREAM` | E O | See source |
| `STATE_TOPIC_COMPLETE` | E O | See source |
| `STATE_TOPIC_FAILED` | E O | See source |
| `STATE_TOPIC_QUEUED` | E O | See source |
| `STATE_TOPIC_RUNNING` | E O | See source |
| `STATE_TOPIC_VERIFIED` | E O | See source |
| `TOPICS_PATH` | E O | See source |
| `TRANSITION_STEP_SECONDS` | E C O | `1.0` |

## Services, monitoring and tooling

| Variable | Sources | Example |
|---|---|---|
| `API_GATEWAY_HOST_BIND` | E C | `127.0.0.1` |
| `API_GATEWAY_HOST_PORT` | E C | `8100` |
| `API_GATEWAY_PORT` | E | `8000` |
| `API_GATEWAY_URL` | E | Withheld |
| `API_RATE_LIMIT_PER_MINUTE` | E C | `120` |
| `API_READ_RATE_LIMIT_PER_MINUTE` | E C | `600` |
| `APP_OOM_SCORE_ADJ` | E C | `-500` |
| `COMPOSE_PROJECT_DIR` | C | — |
| `DASHBOARD_HOST_BIND` | E C | `127.0.0.1` |
| `DASHBOARD_HOST_PORT` | E C | `8180` |
| `DASHBOARD_PORT` | E | `8080` |
| `DATA_SERVICE_OOM_SCORE_ADJ` | E C | `-850` |
| `ENVIRONMENT` | E C O S | `development` |
| `GRAFANA_ADMIN_PASSWORD` | E | Withheld |
| `GRAFANA_ADMIN_USER` | E | See source |
| `JAEGER_UI_HOST_BIND` | E C | `127.0.0.1` |
| `JAEGER_UI_HOST_PORT` | E C | `16686` |
| `JAVA_AST_EXTRACTOR_ENABLED` | E C | `true` |
| `JS_AST_EXTRACTOR_ENABLED` | E C | `true` |
| `LOGICNODE_SCHEMA_PATH` | E O | See source |
| `LOG_FORMAT` | E | See source |
| `LOG_LEVEL` | E | See source |
| `NEXT_PUBLIC_API_BASE_URL` | E | Withheld |
| `NODE_ENV` | S V | — |
| `ORCHESTRATOR_ADMIN_API_KEY` | E C O | Withheld |
| `ORCHESTRATOR_API_KEYS` | E C O | Withheld |
| `ORCHESTRATOR_HOST_BIND` | E C | `127.0.0.1` |
| `ORCHESTRATOR_HOST_PORT` | E C | `8101` |
| `ORCHESTRATOR_INTERNAL_BASE_URL` | E C | Withheld |
| `ORCHESTRATOR_MAX_RETRIES` | E | `3` |
| `ORCHESTRATOR_PORT` | E | `8001` |
| `ORCHESTRATOR_PRODUCER` | E O | See source |
| `ORCHESTRATOR_READONLY_API_KEY` | E C O | Withheld |
| `ORCHESTRATOR_TIMEOUT_SECONDS` | E | `30` |
| `ORCHESTRATOR_URL` | E | Withheld |
| `OTEL_EXPORTER_OTLP_TRACES_ENDPOINT` | E C | Withheld |
| `OTEL_SAMPLING_RATIO` | E C | `1.0` |
| `OTEL_TRACING_ENABLED` | E C | `true` |
| `OTLP_GRPC_HOST_BIND` | E C | `127.0.0.1` |
| `OTLP_GRPC_HOST_PORT` | E C | `4317` |
| `OTLP_HTTP_HOST_BIND` | E C | `127.0.0.1` |
| `OTLP_HTTP_HOST_PORT` | E C | `4318` |
| `PAGER_WEBHOOK_URL` | E | Withheld |
| `PYTHON_AST_EXTRACTOR_ENABLED` | E C | `true` |
| `RATE_LIMIT_HMAC_KEY` | E C | Withheld |
| `RATE_LIMIT_WINDOW_SECONDS` | E | `60` |
| `VITEST` | V | — |
