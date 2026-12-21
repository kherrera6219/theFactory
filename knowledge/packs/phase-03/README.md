# Phase 3 · Knowledge retrieval and cost

Eight draft playbooks for the Knowledge Lake, Broker, Accountant and performance reviewers. The [manifest](manifest.json) lists the ingestion candidates. This index stays outside the search corpus. See the [publication design](../../INGESTION_DESIGN.md) for review and release.

## Search checks

Use each question against the isolated draft and again with the first two packs available. Expect the linked item in the first three results. Check authorization separately. A text ranking test cannot verify live provider billing, vector search or database isolation.

| Expected document | Agent | Query |
|---|---|---|
| [P3-01 Qdrant • Points](P3-01-qdrant-points.md) | 06 | Qdrant point UUID read back after upsert |
| [P3-02 W3C • PROV overview](P3-02-provenance.md) | 06 | Trace publisher and reviewer behind a playbook |
| [P3-03 Milvus • Multi-vector hybrid search](P3-03-milvus-ranking.md) | 06 | Milvus hybrid search ranking duplicate sections |
| [P3-04 Google • Gemini context caching](P3-04-gemini-cache.md) | 03 | Gemini implicit caching missing usage metadata |
| [P3-05 OpenTelemetry • Signals](P3-05-telemetry.md) | 55 | Mission latency overlapping workers reasoning duration |
| [P3-06 Neo4j • Cypher patterns](P3-06-neo4j-projects.md) | 06 | Neo4j dependency paths in two projects |
| [P3-07 OpenAI • Prompt caching](P3-07-openai-cache.md) | 03 | OpenAI Responses cached input double counting |
| [P3-08 Anthropic • Prompt caching](P3-08-claude-cache.md) | 03 | Claude cache creation and read accounting |

## Investigate a mission reporting zero reuse

1. Identify the actual provider, endpoint and model for each request. Keep prompt text and credentials out of the report. Compare a sanitized raw usage fixture with its ledger row before changing prompts.
2. Separate missing measurements from confirmed zero, positive and invalid values. A parser that defaults missing fields to zero loses this distinction. Retain the count of requests in each group.
3. Compare reusable prefix fingerprints within authorized groups. Check the request order, provider rules and timing before changing a cache policy. Never insert unrelated content to raise a cache hit rate.
4. Reconcile the input accounting below. Compare accepted builds on the same fixture, model, settings and test suite. Track embedding spend separately, include all retries and report failed attempts. Divide total spend by accepted missions only if at least one passed.

| Usage fixture | Expected interpretation |
|---|---|
| Gemini field absent | Unavailable unless omission is defined by the selected API |
| Gemini explicit zero | Zero reported reuse for this call |
| OpenAI total 12,000 and cached 9,000 | 3,000 ordinary plus 9,000 cached |
| Claude ordinary 400, writes 1,600 and reads 8,000 | 10,000 input across three charge categories |

## Investigate a missing playbook

Confirm the active revision and permitted audience using P3-02. Check the Qdrant write using P3-01. Compare retrieval modes using P3-03 without broadening access. If the request depends on a previous project decision, follow P3-06. Record elapsed time and retry costs using P3-05. Report an unavailable store separately from a genuine empty result.

All numbers are synthetic. These documents do not change application settings or authorize provider spending.
