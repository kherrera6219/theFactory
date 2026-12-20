# Model Promotion Governance

Document version: 2026.12.20  
Last updated: 2026-12-20  
Status: Canonical  
Audience: Maintainers, AI operators, and release reviewers

## Purpose

Prevent release promotion when runtime-default LLM routes use preview, experimental, or rolling model versions without an explicit waiver.

## Production Rules

- Release promotion requires a machine-readable agent model inventory.
- `deploy/promotion-policy.json` blocks lifecycle stages `preview`, `experimental`, and `rolling`.
- All **70 agents** default to **Gemini 4 4-Tier Role-Tiered Routing (`gemini-4-tiered`)**: `gemini-4-carbon` (`13` T1 flagship agents), `gemini-4-neon` (`38` T2 advanced agents), `gemini-4-helium` (`7` T3 production agents), and `gemini-4-hydrogen` (`12` T4 economy agents).
- Deprecated `gemini-4-argon` is no longer assigned as a default and migrates forward to `gemini-4-tiered` on Vault reads (`apps/mission-control/app/lib/server/vault.ts`).
- Mission Control exposes 3 Tiered presets (`gemini-4-tiered`, `openai-tiered`, `claude-tiered`) plus 12 approved individual models (`gemini-4-{carbon,neon,helium,hydrogen}`, `gpt-6.{3-astra,2-sol,1-terra}`, `gpt-6-luna`, `claude-{fable-5-2,opus-5-5,sonnet-5-5,haiku-5-5}`). Default fleet stays 100% Gemini 4.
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
4. Confirm the Mission Control model catalog still contains only the approved 3 Tiered presets + 12 models.
5. Only then allow `main` or release-tag promotion.
