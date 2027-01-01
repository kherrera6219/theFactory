
.PHONY: check-env force-stop topology sandbox-images sandbox-browser
check-env:
	@python scripts/check_env.py

force-stop:
	@python scripts/force_stop.py

# Vendored test-runner images runtime QC executes generated tests in
# (deploy/sandbox-images). Built from locally cached, digest-pinned bases.
sandbox-images:
	docker compose -f deploy/docker-compose.yaml --profile sandbox-images build \
		sandbox-test-python sandbox-test-java sandbox-test-kotlin sandbox-test-scala sandbox-test-php sandbox-test-r sandbox-test-node sandbox-csharp sandbox-zig sandbox-mathematica sandbox-test-go sandbox-browser

sandbox-browser:
	docker compose -f deploy/docker-compose.yaml --profile sandbox-browser build sandbox-browser

# Report the running topology and the correct paired commands for it.
topology:
	@python scripts/compose_topology.py

.PHONY: check-env up down down-wipe up-full-dedicated down-full-dedicated down-full-dedicated-wipe up-condensed down-condensed down-condensed-wipe up-company-lite down-company-lite down-company-lite-wipe validate lint test test-ui test-ui-e2e test-fast test-live-extended eval-ai demo audit phase13-smoke promotion-gate release-evidence-verify qualification-summary dora-metrics compose-validate sweep openapi predeploy backup backup-verify dr dr-ps1 perf reliability langgraph-recovery dedicated-canary dedicated-canary-trend oidc-matrix langgraph-v2-prototype monitor-up monitor-down monitor-down-wipe agent-keys tls-certs prune-audit
# validate: full pre-merge gate — lint + schema check + pytest + UI lint/test

up: check-env tls-certs sandbox-images
	docker compose --env-file .env -f deploy/docker-compose.yaml -f deploy/docker-compose.full-dedicated-agents.yaml --profile full-dedicated-agents up -d --build \
		redis postgres pgbouncer qdrant object-store milvus neo4j jaeger sandbox-runner dependency-provisioner orchestrator api-gateway protocol-bus-mcp audit-worker dashboard mission-control \
		pod-a-dedicated-mgr-worker pod-b-dedicated-mgr-worker pod-c-dedicated-mgr-worker pod-d-dedicated-mgr-worker \
		agent-01-pm agent-02-ceo agent-03-broker agent-04-accountant agent-05-security agent-06-is agent-07-vc agent-08-compliance agent-09-hw agent-10-tester agent-11-deploy \
		agent-13-poda-audit agent-19-podb-audit agent-25-podc-audit agent-31-podd-audit \
		agent-14-python agent-15-javascript agent-16-ruby agent-17-php \
		agent-20-c agent-21-cpp agent-22-rust agent-23-zig agent-36-go \
		agent-26-java agent-27-csharp agent-28-scala agent-29-kotlin \
		agent-32-matlab agent-33-r agent-34-julia agent-35-mathematica agent-37-haskell agent-38-ocaml \
		agent-39-depabs agent-40-testdata agent-41-rqca

# ---------------------------------------------------------------------------
# Teardown targets.
#
# `down*` targets STOP the stack and PRESERVE volumes. They used to pass `-v`,
# which removes every named volume — postgres-data, redis-data, qdrant-data,
# neo4j-data, object-store-data, milvus-data, and mission-control-vault. That destroyed
# the mission database, the knowledge stores, AND the operator's stored provider
# credentials on every ordinary stop, and it wiped the database at least once in
# practice (2026-06-30).
#
# Destroying data is now an explicit choice: use the `*-wipe` targets. This
# follows the same dry-run-by-default convention applied to every other
# destructive script in this repo.
# ---------------------------------------------------------------------------

down:
	docker compose --env-file .env -f deploy/docker-compose.yaml -f deploy/docker-compose.full-dedicated-agents.yaml --profile full-dedicated-agents down

down-wipe:
	@echo "WARNING: removing ALL named volumes — mission database, knowledge stores, and the operator vault."
	docker compose --env-file .env -f deploy/docker-compose.yaml -f deploy/docker-compose.full-dedicated-agents.yaml --profile full-dedicated-agents down -v

up-full-dedicated: up
down-full-dedicated: down
down-full-dedicated-wipe: down-wipe

up-condensed: check-env tls-certs sandbox-images
	docker compose --env-file .env -f deploy/docker-compose.yaml up -d --build

down-condensed:
	docker compose --env-file .env -f deploy/docker-compose.yaml down

down-condensed-wipe:
	@echo "WARNING: removing ALL named volumes — mission database, knowledge stores, and the operator vault."
	docker compose --env-file .env -f deploy/docker-compose.yaml down -v

up-company-lite: check-env tls-certs sandbox-images
	docker compose --env-file .env -f deploy/docker-compose.yaml -f deploy/docker-compose.company-lite.yaml up -d --build --remove-orphans
	docker compose --env-file .env -f deploy/docker-compose.yaml stop milvus neo4j object-store

down-company-lite:
	docker compose --env-file .env -f deploy/docker-compose.yaml -f deploy/docker-compose.company-lite.yaml down

down-company-lite-wipe:
	@echo "WARNING: removing ALL named volumes — mission database, knowledge stores, and the operator vault."
	docker compose --env-file .env -f deploy/docker-compose.yaml -f deploy/docker-compose.company-lite.yaml down -v

monitor-up:
	docker compose -f deploy/docker-compose.monitoring.yaml up -d

monitor-down:
	docker compose -f deploy/docker-compose.monitoring.yaml down

monitor-down-wipe:
	docker compose -f deploy/docker-compose.monitoring.yaml down -v

validate:
	ruff check services shared_runtime tests scripts
	python scripts/validate_documentation.py
	python scripts/export_openapi.py --check
	python scripts/validate_schemas.py
	python scripts/build_refined_ir_catalog.py
	pytest --tb=short -q
	cd apps/mission-control && npm run lint && npm run test

lint:
	ruff check services shared_runtime tests scripts

test:
	pytest --cov=services --cov=shared_runtime --cov-report=term-missing --cov-report=xml --cov-fail-under=80
	python scripts/check_coverage_thresholds.py \
		--coverage-file coverage.xml \
		--global-threshold 80 \
		--line-threshold 80 \
		--branch-threshold 70 \
		--module-threshold services/pod-worker/pod_worker/main.py=80 \
		--module-threshold services/pod-worker/pod_worker/toolchains.py=80 \
		--module-threshold services/audit-worker/audit_worker/main.py=90 \
		--module-threshold services/protocol-bus-mcp/protocol_bus/mcp_server.py=100 \
		--module-threshold services/orchestrator/orchestrator/protocol.py=100 \
		--module-threshold services/orchestrator/orchestrator/runtime.py=80 \
		--module-threshold services/orchestrator/orchestrator/agent_personas.py=100 \
		--module-threshold services/orchestrator/orchestrator/agent_integrations.py=100 \
		--module-threshold services/orchestrator/orchestrator/agent_registry.py=100 \
		--module-threshold services/orchestrator/orchestrator/sandbox_exec.py=90 \
		--module-threshold services/orchestrator/orchestrator/sandbox_runner.py=90 \
		--module-threshold services/orchestrator/orchestrator/sow_store.py=90 \
		--module-threshold services/orchestrator/orchestrator/sow_estimator.py=80 \
		--module-threshold services/orchestrator/orchestrator/file_tree.py=80 \
		--module-threshold services/orchestrator/orchestrator/port_coordinator.py=80 \
		--module-threshold services/orchestrator/orchestrator/rqca_agent.py=80 \
		--module-threshold services/orchestrator/orchestrator/contract_oracle.py=80 \
		--module-threshold services/orchestrator/orchestrator/equivalence_execution.py=80 \
		--module-threshold services/orchestrator/orchestrator/storage_projects.py=80 \
		--module-threshold services/orchestrator/orchestrator/workspace.py=80 \
		--module-threshold services/orchestrator/orchestrator/agent_harness.py=80 \
		--module-threshold services/orchestrator/orchestrator/agent_tools.py=80 \
		--module-threshold services/orchestrator/orchestrator/dependency_provisioner.py=80 \
		--module-threshold services/orchestrator/orchestrator/workspace_indexer.py=80 \
		--module-threshold services/orchestrator/orchestrator/context_pack.py=80 \
		--module-threshold services/orchestrator/orchestrator/language_maturity.py=80 \
		--module-threshold services/orchestrator/orchestrator/baseline_verification.py=80 \
		--module-threshold services/orchestrator/orchestrator/sliced_execution.py=80 \
		--module-threshold services/orchestrator/orchestrator/github_pr_exporter.py=80

test-ui:
	cd apps/mission-control && npm run lint && npm run test

test-ui-e2e:
	cd apps/mission-control && npm run test:e2e

test-fast:
	pytest

test-live-extended:
	pytest -q tests/services/test_live_extended_data_plane_integration.py

eval-ai:
	pytest -q tests/eval/test_llm_delegation_golden.py

eval:
	pytest tests/eval/ -v --tb=short -x \
		-m "not live_llm" \
		--no-header

demo:
	python scripts/demo_missions.py --dry-run \
		--output-file docs/evidence/phase18_demo_missions_latest.json

audit:
	python scripts/production_review_audit.py

phase13-smoke:
	python scripts/phase13_smoke.py

promotion-gate:
	PYTHONPATH=.:shared_runtime python scripts/export_agent_model_inventory.py \
		--output-file reports/agent-model-inventory.local.json
	python scripts/qualification_gate_summary.py \
		--policy-file deploy/promotion-policy.json \
		--output-file reports/qualification-gate-summary.local.json
	python scripts/promotion_gate.py \
		--policy-file deploy/promotion-policy.json \
		--ref refs/heads/main \
		--ci-status success \
		--attestation-verified true \
		--signed-tag-verified false \
		--model-inventory-file reports/agent-model-inventory.local.json \
		--qualification-summary-file reports/qualification-gate-summary.local.json \
		--output-file reports/promotion-decision.local.json

release-evidence-verify:
	python scripts/verify_release_evidence.py \
		--release-manifest-file reports/release-manifest.json \
		--attestation-verification-file reports/attestation-verification.txt \
		--promotion-decision-file reports/promotion-decision.json

qualification-summary:
	python scripts/qualification_gate_summary.py \
		--policy-file deploy/promotion-policy.json \
		--output-file docs/evidence/qualification_gate_summary_latest.json

dora-metrics:
	python scripts/dora_metrics_summary.py \
		--output-file docs/evidence/dora_metrics_latest.json

agent-keys:
	python scripts/generate_agent_service_keys.py

prune-audit:
	python scripts/prune_audit_tables.py $(if $(RETENTION_DAYS),--retention-days $(RETENTION_DAYS),)

tls-certs:
	powershell -ExecutionPolicy Bypass -File scripts/generate_dev_tls_certs.ps1

compose-validate:
	docker compose -f deploy/docker-compose.yaml -f deploy/docker-compose.dev.yaml config
	docker compose -f deploy/docker-compose.yaml -f deploy/docker-compose.staging.yaml config
	docker compose -f deploy/docker-compose.yaml -f deploy/docker-compose.prod.yaml config
	docker compose -f deploy/docker-compose.yaml -f deploy/docker-compose.full-dedicated-agents.yaml config

openapi:
	python scripts/export_openapi.py

predeploy:
	powershell -ExecutionPolicy Bypass -File scripts/pre_deploy_check.ps1

backup:
	powershell -ExecutionPolicy Bypass -File scripts/backup_postgres.ps1

backup-verify:
ifndef BACKUP_FILE
	$(error BACKUP_FILE is required, for example BACKUP_FILE=backups/ulr_20260329_000000.sql)
endif
ifndef MANIFEST_FILE
	$(error MANIFEST_FILE is required, for example MANIFEST_FILE=backups/ulr_20260329_000000.sql.json)
endif
	python scripts/verify_backup_artifacts.py \
		--backup-file "$(BACKUP_FILE)" \
		--manifest-file "$(MANIFEST_FILE)" \
		--output-file reports/backup-verification.local.json

dr:
	python scripts/run_automated_dr_drill.py $(if $(EXECUTE),--execute,)

dr-ps1:
	powershell -ExecutionPolicy Bypass -File scripts/dr_drill.ps1

perf:
	powershell -ExecutionPolicy Bypass -File scripts/perf_smoke.ps1

reliability:
	powershell -ExecutionPolicy Bypass -File scripts/reliability_qualification.ps1

langgraph-recovery:
	powershell -ExecutionPolicy Bypass -File scripts/langgraph_postgres_recovery_qualification.ps1

dedicated-canary:
	powershell -ExecutionPolicy Bypass -File scripts/dedicated_agent_canary_rollout.ps1

dedicated-canary-trend:
	powershell -ExecutionPolicy Bypass -File scripts/dedicated_agent_canary_trend.ps1

oidc-matrix:
	powershell -ExecutionPolicy Bypass -File scripts/operator_route_auth_matrix_qualification.ps1

langgraph-v2-prototype:
	powershell -ExecutionPolicy Bypass -File scripts/langgraph_v2_prototype_matrix.ps1

sweep:
	powershell -ExecutionPolicy Bypass -File scripts/debug_sweep.ps1

demo-live:
	python scripts/run_demo_mission.py

demo-js:
	python scripts/run_demo_mission.py --language javascript

demo-ts:
	python scripts/run_demo_mission.py --language typescript

demo-check:
	python scripts/run_demo_mission.py --dry-run
