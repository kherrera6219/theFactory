# Compliance Evidence Mapping

Document version: 2026.12.25 (v2.8.0)  
Last updated: 2026-12-25
Status: Canonical  
Audience: Maintainers, auditors, and compliance reviewers

This mapping links production controls for **v2.8.0** to machine-checkable and document evidence for SOC 2, CMMC, and GDPR-aligned audits.

| Control Domain | Framework | Control Intent | Evidence Artifact(s) |
| --- | --- | --- | --- |
| Access Control | SOC2 CC6 / CMMC AC | Enforce authenticated service mutation access and admin-only compliance/prune operations | `services/orchestrator/orchestrator/auth.py`, `services/api-gateway/api_gateway/main.py`, `POST /v1/maintenance/prune-audit` (`ADMIN_AUTH_DEP` + `AUDIT_MIN_RETENTION_DAYS` floor), `docs/ADR_SECURITY_MODEL_API_KEY_VS_OIDC_2026-03-04.md` |
| Audit Immutability & Chain Integrity | SOC2 CC7 / CMMC AU | Prevent `UPDATE`/`DELETE`/`TRUNCATE` tampering on audit tables and verify SHA-256 event hash chain | `services/orchestrator/orchestrator/migrations/V009_immutable_audit.sql`, `V016_integrity_and_audit_immutability.sql` (`RAISE WARNING` on insufficient privilege, `SET search_path = public` in `prune_audit_tables()`), `GET /v1/audit/verify`, `scripts/verify_audit_chain.py`, `services/orchestrator/orchestrator/audit_events.py` |
| Privacy, DSAR & Erasure | GDPR Art. 15, 17, 20, 25 | Support subject data export, cross-store mission erasure with tamper-evident tombstone, and secret redaction | `GET /v1/compliance/dsar/export`, `DELETE /v1/compliance/missions/{mission_id}`, `services/orchestrator/orchestrator/compliance_dsar.py`, `docs/PRIVACY_POLICY.md`, `docs/engineering-drafts/DATA_FLOWS.md` |
| Data Sovereignty | GDPR Art. 25, 44 / CMMC SC | Hard-block external cloud LLM providers and fallback chains for regulated workloads | `TIER_3_REGULATED` & `LOCAL_ONLY_LLM_ENFORCED=true` local-only Ollama enforcement in `services/orchestrator/orchestrator/llm_delegation/providers.py` |
| Change Management | SOC2 CC8 / CMMC CM | Require validated release promotion gates and honest attestation status | `.github/workflows/ci.yml` (step-derived `ATTESTATION_VERIFIED`), `scripts/promotion_gate.py`, `deploy/promotion-policy.json`, `docs/RELEASE_TRUST_PROMOTION_GATE.md` |
| Vulnerability Mgmt | SOC2 CC7 / CMMC RA | Run automated dependency, SAST, CodeQL, DAST, container, and secret scans | `.github/workflows/security.yml`, GitHub CodeQL Default Setup (9 languages), `.github/workflows/dast.yml`, `.github/workflows/ci.yml` (Trivy + `electron-e2e`), `docs/TESTING_QUALITY_GATES.md` |
| Monitoring & Logging | SOC2 CC7 / CMMC AU | Preserve operational observability, structured PII-redacted JSON logs, and alerting | `deploy/monitoring/**`, `shared_runtime/structured_logging.py`, `docs/OBSERVABILITY_STACK.md`, `docs/OPERATIONS_RUNBOOK.md` |
| Data Integrity & Recovery | SOC2 CC3 / CMMC SI, CP | Block mission completion without execution evidence; support manifest-hashed full-stack backups and DR drills | `services/orchestrator/orchestrator/runtime.py`, `MISSION_COMPLETION_BLOCKED` events, `scripts/backup_full_stack.py`, `scripts/restore_postgres.ps1`, `docs/DEPLOYMENT_DR_PLAYBOOK.md` |
| Secure Configuration | SOC2 CC5 / CMMC SC | Harden runtime containers, seccomp allowlist, TLS channels, and centralized feature-flag visibility | `deploy/docker-compose.yaml`, `deploy/sandbox-seccomp.json`, `deploy/redis/redis.conf`, `deploy/redis/redis.prod.conf`, `GET /v1/operations/feature-flags` |
| Development Quality | SOC2 CC1 / CMMC RM | Maintain unit, coverage (`>=80%` module/package floors), OpenAPI sync, mypy, ruff, and WCAG 2.1 AA E2E gates | `Makefile`, `pyproject.toml`, `tests/**`, `scripts/check_coverage_thresholds.py`, `scripts/export_openapi.py --check`, `scripts/validate_documentation.py` |

Evidence artifact generation:
- Production control status: `python scripts/production_review_audit.py --json`
- Audit hash-chain verification: `python scripts/verify_audit_chain.py` (or `GET /v1/audit/verify`)
- Full-stack backup dry-run/manifest: `python scripts/backup_full_stack.py --dry-run`
- Reliability evidence: `docs/evidence/reliability_qualification_baseline_2026-06-26.json` and `docs/evidence/reliability_qualification_baseline_*.json`
- CI attestation & promotion artifacts: `reports/promotion-decision*.json`
