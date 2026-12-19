# Sovereigns of the Arcane — v2.1.0 Baseline Benchmark

- **Document version:** 1.0
- **Last updated:** 2026-12-19
- **Status:** Recorded Baseline (Pre-v2.2.0 Upgrade)
- **Audience:** Engineering, Operators, QA

## Overview

Full-stack stress test executed on **theFactory v2.1.0** prior to the `v2.2.0` remediation upgrade. The exact operator specification is archived at `docs/benchmarks/sovereigns_of_the_arcane_prompt.txt` (`12,588` bytes) for repeatable before-vs-after regression benchmarking.

## Baseline Metrics (`mission-dda61970-fdef-442b-8085-87164f2a657b`)

| Metric | v2.1.0 Baseline Result |
|---|---|
| Outcome | Blocked at `VERIFIED` (`runtime_qc` `FAIL`, exit `2`, `awaiting_user_decision`) |
| Delivery Path | Quarantined under `/app/output/.blocked/mission-dda61970-fdef-442b-8085-87164f2a657b` |
| Elapsed Wall-Clock Time | `3h 20m 17s` (`12,017s`) |
| Original SOW Duration Estimate | `18–44m` |
| LLM Calls Recorded | `47` (`33` by `AGENT-15-JAVASCRIPT`) |
| Total Tokens | `2,200,398` (`1,774,773` input = `80.7%`, `425,625` output) |
| Estimated Spend / Cap | `$2.9271` spent / `$0.8696` likely / `$3.4782` cap |
| Model Used | `gemini-4-argon` (global override disabled tiered fleet) |
| Planned / Present / Missing Files | `38` planned / `35` present / `3` missing (`CombatResolver.ts`, `TacticalAI.ts`, `ArcaneAudioEngine.ts`) |
| Omitted Entrypoints | `index.html`, `src/main.ts` |
| Silently Truncated Files | `2` (`GameSimulation.ts` at `200,004` bytes, `HudController.ts` at `200,002` bytes) |
| Parallel Coding Workers Used | `1/3` (linear 5-slice chain of 4–9 files each) |
| `[REDACTED-` Markers in Source | `0` (PII scrub fired on outbound prompts only) |
| Redis Protocol Bus Lanes Fired | `5/6` (`alpha:1`, `beta:2`, `delta:1`, `sigma:2`, `omega:1`, `rho:0`) |
| PostgreSQL Agent Actions | `21` digest-chained events |
| Milvus Lake Rows | `2` |
| SeaweedFS Objects | `1` (`generated-code-output.txt`) |
| Qdrant Points | `0` (`HTTP 400 Bad Request` — non-UUID string point ID) |
| Neo4j Mission Nodes | `0` (not synced when blocked before delivery) |

## Key Root Causes Confirmed

1. **Silent `200,000`-char code truncation** in `services/orchestrator/orchestrator/file_tree.py` (`_MAX_CONTENT_CHARS = 200_000`) cut `GameSimulation.ts` and `HudController.ts` mid-expression.
2. **Silent `12,000`-char prompt clamp** in `services/orchestrator/orchestrator/llm_delegation/prompts.py` cut the trailing `588` bytes of the operator specification.
3. **Linear 5-slice chain + oversized 8–9 file slices** prevented parallel DAG execution (`1/3` workers) and repeatedly hit Gemini output caps (`203 KB` unparseable JSON replies).
4. **No deterministic pre-commit slice quality gate** allowed missing (`CombatResolver.ts`, `TacticalAI.ts`, `ArcaneAudioEngine.ts`) and truncated files to pass into later slices.
5. **Qdrant `HTTP 400` point ID bug** in `services/orchestrator/orchestrator/qdrant_store.py` passed raw string `f"{mission_id}:{knowledge_id}"` instead of a deterministic UUID v5.
6. **Stale dashboard & missing live telemetry** caused up to ~50 min UI staleness between state transitions with no per-file progress, thinking-token ticker, Solo/Team badge, or manual Refresh button on Mission Detail.
7. **Global `gemini-4-argon` override** disabled Gemini 4 Tiered routing (`5 Carbon / 27 Neon / 11 Hydrogen`), and fixed `thinkingLevel` burned up to `31,825` thinking tokens on failing calls.
8. **Input token overhead (`80.7%`)** came from repeating up to `90,000` chars of earlier implementation source code on every slice call.
