# Model Promotion Governance

Document version: 2026.12.12  
Last updated: 2026-12-12  
Status: Canonical  
Audience: Maintainers, AI operators, and release reviewers

## Purpose

Prevent release promotion when runtime-default LLM routes use preview, experimental, or rolling model versions without an explicit waiver.

## Production Rules

- Release promotion requires a machine-readable agent model inventory.
- `deploy/promotion-policy.json` blocks lifecycle stages `preview`, `experimental`, and `rolling`.
- All 41 agents default to **Gemini 4 Role-Tiered Routing (`gemini-4-tiered`)**: `gemini-4-carbon` (`4` deep-reasoning agents), `gemini-4-neon` (`26` coding, testing, PM, and pod-manager agents), and `gemini-4-hydrogen` (`11` fast operational, audit, knowledge, and packaging agents).
- Deprecated `gemini-4-argon` is no longer assigned as a default and migrates forward to `gemini-4-tiered` on Vault reads (`apps/mission-control/app/lib/server/vault.ts`).
- Mission Control exposes six operator-selectable model routes: `gemini-4-tiered`, `gemini-4-carbon`, `gemini-4-neon`, `gemini-4-hydrogen`, `gpt-6.1-terrea`, and `claude-opus-5-5` (`claude-ops-5.5` / `claude-opus.5.5` compatibility aliases). Single-model routes may be selected for operator testing or comparison.
- `allowlist_models` in `deploy/promotion-policy.json` is empty; no preview waivers are active.
- Preview routes may only be promoted if added to the policy allowlist.

## Gate Inputs

- Model inventory: `scripts/export_agent_model_inventory.py`
- Qualification summary: `scripts/qualification_gate_summary.py`
- Policy evaluator: `scripts/promotion_gate.py`

## Local Commands

- Export inventory: `python scripts/export_agent_model_inventory.py`
- Summarize qualification evidence: `make qualification-summary`
- Evaluate release gate: `make promotion-gate`

## Promotion Checklist

1. Confirm every default primary and fallback model is production-approved or explicitly allowlisted with a current provider-doc reference.
2. Confirm weekly qualification evidence is current and passing.
3. Confirm release attestation verification is passing in CI.
4. Confirm the Mission Control model catalog still contains only the approved six routes (`gemini-4-tiered`, `gemini-4-carbon`, `gemini-4-neon`, `gemini-4-hydrogen`, `gpt-6.1-terrea`, `claude-opus-5-5`).
5. Only then allow `main` or release-tag promotion.
