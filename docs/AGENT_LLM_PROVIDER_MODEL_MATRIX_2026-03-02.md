# Agent LLM Provider Model Matrix

Document version: 2026.12.20  
Last updated: 2026-12-20  
Status: Canonical runtime matrix  
Audience: Architects, developers, AI operators, and release reviewers

This document is the current model-routing source of truth for the **70-agent runtime** (`services/orchestrator/orchestrator/agent_integrations.py`, `llm_cost_ledger.py`, `sow_estimator.py`, `capabilities.py`). Older phase plans and archived evidence mentioning 35/38/41/43 agents or superseded `gemini-4-argon` / `gemini-3.x` defaults are historical.

---

## Current Default — Gemini 4 4-Tier Role-Tiered Routing (`gemini-4-tiered`, 100% Gemini)

All **70 agents** default to **Gemini 4** (`PROVIDERS: {'gemini': 70}`) across four calibrated tiers, with **Unified Prompt Caching (`V014`)** (Gemini `0.05×` cached input read rate):

| Tier / Model ID | Count | Thinking Level | Max Output Tokens | Pricing (USD per 1M in / out) | Assigned Jobs |
|---|---:|---|---:|---|---|
| **T1 — `gemini-4-carbon`** | **13** | `high` | `32,768` | `$4.00 / $20.00` | `CEO`, `SECURITY`, `COMPLIANCE`, `RQCA`, `DESIGNER`, `ARCHITECT`, `MIGRATION`, `REVIEWER`, `PRIVACY`, `VALIDATOR`, `PODE-MGR`, `PODE-AUDIT`, `ASSEMBLY` |
| **T2 — `gemini-4-neon`** | **38** | `high` *(codegen: `medium`)* | `65,536` | `$3.00 / $15.00` | `PM`, `TESTER`, `DEPABS`, `AUDIO`, Pods A–D Managers, 19 Language Specialists, `DATABASE`, `DATA-MIGRATION`, `PERFORMANCE`, `NETWORK`, `SRE`, `GAME`, `COBOL`, `FORTRAN`, `RPG`, `ADA`, `MAINFRAME` |
| **T3 — `gemini-4-helium`** | **7** | `medium` | `65,536` | `$2.00 / $10.00` | `PLATFORM`, `ACCESSIBILITY`, `LOCALIZATION`, `MOBILE`, `INTEGRATION`, `VB`, `PASCAL` |
| **T4 — `gemini-4-hydrogen`** | **12** | `low` | `65,536` | `$1.50 / $7.50` | Pods A–D QC/Auditors *(auto-escalate to Carbon on `FAIL`/`WARN`)*, `BROKER`, `ACCOUNTANT`, `IS`, `VC`, `HW`, `DEPLOY`, `TESTDATA`, `DOCUMENTATION` |

---

## Operator-Selectable Model Catalog (Mission Control Settings)

Mission Control **Settings → Primary LLM Provider** (`apps/mission-control/app/(shell)/settings/model-options.ts`) exposes 3 Tiered presets plus 12 individual models across Gemini, OpenAI, and Anthropic (OpenAI/Claude remain dormant unless selected by the operator):

| Tier | Google Gemini (Default) | OpenAI GPT-6 (Opt-In) | Anthropic Claude 5 (Opt-In) |
|---|---|---|---|
| **Preset** | `gemini-4-tiered` *(13 / 38 / 7 / 12)* | `openai-tiered` *(13 / 38 / 7 / 12)* | `claude-tiered` *(13 / 38 / 7 / 12)* |
| **T1 — Flagship (13)** | `gemini-4-carbon` | `gpt-6.3-astra` | `claude-fable-5-2` |
| **T2 — Advanced (38)** | `gemini-4-neon` | `gpt-6.2-sol` | `claude-opus-5-5` |
| **T3 — Production (7)** | `gemini-4-helium` | `gpt-6.1-terra` | `claude-sonnet-5-5` |
| **T4 — Economy (12)** | `gemini-4-hydrogen` | `gpt-6-luna` | `claude-haiku-5-5` |

> Superseded Gemini pins (`gemini-3.5-flash`–`3.8-flash`, `gemini-4-argon`) migrate forward to `gemini-4-tiered` on Vault read (`apps/mission-control/app/lib/server/vault.ts`). Knowledge Lake embeddings default to `gemini-embedding-2` (independent slot).

---

## Per-Agent Defaults (`GEMINI_MODEL=gemini-4-tiered`, All 70 Agents)

| Agent ID | Role | Tier | Gemini 4 Model | Primary Protocol |
|---|---|---|---|---|
| `AGENT-01-PM` | PM Agent | T2 | `gemini-4-neon` | OMEGA |
| `AGENT-02-CEO` | CEO Agent | T1 | `gemini-4-carbon` | ALPHA |
| `AGENT-03-BROKER` | API Broker | T4 | `gemini-4-hydrogen` | RHO |
| `AGENT-04-ACCOUNTANT` | Accountant | T4 | `gemini-4-hydrogen` | RHO |
| `AGENT-05-SECURITY` | Security Agent | T1 | `gemini-4-carbon` | DELTA |
| `AGENT-06-IS` | IS Agent | T4 | `gemini-4-hydrogen` | SIGMA |
| `AGENT-07-VC` | Version Control Agent | T4 | `gemini-4-hydrogen` | RHO |
| `AGENT-08-COMPLIANCE` | Compliance Agent | T1 | `gemini-4-carbon` | DELTA |
| `AGENT-09-HW` | Hardware-Mapping Injector | T4 | `gemini-4-hydrogen` | RHO |
| `AGENT-10-TESTER` | System Integration Tester | T2 | `gemini-4-neon` | DELTA |
| `AGENT-11-DEPLOY` | Deployment Agent | T4 | `gemini-4-hydrogen` | OMEGA |
| `AGENT-12-PODA-MGR` | Pod A Sub-Manager | T2 | `gemini-4-neon` | ALPHA |
| `AGENT-13-PODA-AUDIT` | Pod A QC/Audit | T4 | `gemini-4-hydrogen` | DELTA |
| `AGENT-14-PYTHON`..`AGENT-17-PHP` | Pod A Specialists (4) | T2 | `gemini-4-neon` | BETA |
| `AGENT-18-PODB-MGR` | Pod B Sub-Manager | T2 | `gemini-4-neon` | ALPHA |
| `AGENT-19-PODB-AUDIT` | Pod B QC/Audit | T4 | `gemini-4-hydrogen` | DELTA |
| `AGENT-20-C`..`AGENT-23-ZIG`, `AGENT-36-GO` | Pod B Specialists (5) | T2 | `gemini-4-neon` | BETA |
| `AGENT-24-PODC-MGR` | Pod C Sub-Manager | T2 | `gemini-4-neon` | ALPHA |
| `AGENT-25-PODC-AUDIT` | Pod C QC/Audit | T4 | `gemini-4-hydrogen` | DELTA |
| `AGENT-26-JAVA`..`AGENT-29-KOTLIN` | Pod C Specialists (4) | T2 | `gemini-4-neon` | BETA |
| `AGENT-30-PODD-MGR` | Pod D Sub-Manager | T2 | `gemini-4-neon` | ALPHA |
| `AGENT-31-PODD-AUDIT` | Pod D QC/Audit | T4 | `gemini-4-hydrogen` | DELTA |
| `AGENT-32-MATLAB`..`AGENT-35-MATHEMATICA`, `AGENT-37-HASKELL`, `AGENT-38-OCAML` | Pod D Specialists (6) | T2 | `gemini-4-neon` | BETA |
| `AGENT-39-DEPABS` | Dependency Absorption Agent | T2 | `gemini-4-neon` | DELTA |
| `AGENT-40-TESTDATA` | Database and Test Data Agent | T4 | `gemini-4-hydrogen` | RHO |
| `AGENT-41-RQCA` | Runtime QC Agent | T1 | `gemini-4-carbon` | DELTA |
| `AGENT-42-DESIGNER` | Frontend UI/UX & Graphics Agent | T1 | `gemini-4-carbon` | OMEGA |
| `AGENT-43-AUDIO` | Sound, SFX & Music Agent | T2 | `gemini-4-neon` | BETA |
| `AGENT-44-ARCHITECT` | Principal Systems Architect | T1 | `gemini-4-carbon` | ALPHA |
| `AGENT-45-DATABASE` | Database Architect Agent | T2 | `gemini-4-neon` | BETA |
| `AGENT-46-MIGRATION` | Application Migration Agent | T1 | `gemini-4-carbon` | BETA |
| `AGENT-47-DATA-MIGRATION` | Data Migration & Reconciliation Agent | T2 | `gemini-4-neon` | DELTA |
| `AGENT-48-PLATFORM` | Cross-Platform Portability Agent | T3 | `gemini-4-helium` | BETA |
| `AGENT-49-PERFORMANCE` | Performance Engineering Agent | T2 | `gemini-4-neon` | DELTA |
| `AGENT-50-REVIEWER` | Independent Code Reviewer Agent | T1 | `gemini-4-carbon` | DELTA |
| `AGENT-51-DOCUMENTATION` | Technical Documentation & Runbook Agent | T4 | `gemini-4-hydrogen` | SIGMA |
| `AGENT-52-ACCESSIBILITY` | Accessibility (WCAG) Specialist Agent | T3 | `gemini-4-helium` | OMEGA |
| `AGENT-53-LOCALIZATION` | Localization (i18n/RTL) Agent | T3 | `gemini-4-helium` | OMEGA |
| `AGENT-54-NETWORK` | Network & Disconnected Systems Agent | T2 | `gemini-4-neon` | BETA |
| `AGENT-55-SRE` | Site Reliability Engineering (SRE) Agent | T2 | `gemini-4-neon` | RHO |
| `AGENT-56-PRIVACY` | Data Privacy & Governance Agent | T1 | `gemini-4-carbon` | DELTA |
| `AGENT-57-GAME` | Game Simulation & Systems Design Agent | T2 | `gemini-4-neon` | BETA |
| `AGENT-58-MOBILE` | Mobile Experience & Lifecycle Agent | T3 | `gemini-4-helium` | OMEGA |
| `AGENT-59-INTEGRATION` | External Systems Integration Agent | T3 | `gemini-4-helium` | BETA |
| `AGENT-60-VALIDATOR` | Independent Acceptance Validator | T1 | `gemini-4-carbon` | DELTA |
| `AGENT-61-PODE-MGR` | Pod E Legacy Discovery Manager | T1 | `gemini-4-carbon` | ALPHA |
| `AGENT-62-PODE-AUDIT` | Pod E Legacy Traceability Auditor | T1 | `gemini-4-carbon` | DELTA |
| `AGENT-63-COBOL` | COBOL Legacy Analyst | T2 | `gemini-4-neon` | BETA |
| `AGENT-64-FORTRAN` | Fortran Legacy Analyst | T2 | `gemini-4-neon` | BETA |
| `AGENT-65-VB` | VB6 / VBA Legacy Analyst | T3 | `gemini-4-helium` | BETA |
| `AGENT-66-PASCAL` | Pascal / Delphi Legacy Analyst | T3 | `gemini-4-helium` | BETA |
| `AGENT-67-RPG` | IBM RPG / RPGLE Legacy Analyst | T2 | `gemini-4-neon` | BETA |
| `AGENT-68-ASSEMBLY` | Assembly Legacy Analyst | T1 | `gemini-4-carbon` | BETA |
| `AGENT-69-ADA` | Ada Legacy Analyst | T2 | `gemini-4-neon` | BETA |
| `AGENT-70-MAINFRAME` | Mainframe JCL / CICS Analyst | T2 | `gemini-4-neon` | BETA |

---

## Runtime Defaults

```env
LLM_PROVIDER=gemini
GEMINI_MODEL=gemini-4-tiered
GEMINI_THINKING_LEVEL=high
LLM_CODEGEN_MAX_OUTPUT_TOKENS=65536
LLM_CODEGEN_THINKING_LEVEL=medium
KNOWLEDGE_EMBEDDING_PROVIDER=gemini
EXPANDED_ROSTER_ENABLED=true
POD_E_LEGACY_ANALYSIS_ENABLED=true
```
