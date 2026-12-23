# Protocol Envelopes

Document version: 2026.12.23
Last updated: 2026-12-23
Status: Canonical
Audience: Maintainers, AI coding agents, auditors and bus consumer developers

[Document ID TF-07-001](MASTER_INDEX.md#section-07)

This reference defines the mission event transport and the six Protocol Bus lanes. Use [Mission Flow v2](MISSION_FLOW_V2.md) for state transitions. See [Architecture](ARCHITECTURE.md#event-bus-architecture) for the service boundaries.

## 1. The two transports at a glance

| Property | Mission event envelope | Protocol Bus message |
|---|---|---|
| Contract | [JSON Schema](../schemas/event.envelope.schema.json) and [shared validator](../shared_runtime/protocol.py) | [MCP server](../services/protocol-bus-mcp/protocol_bus/mcp_server.py) models `SendMessageRequest`, `MessageEnvelope` and lane-specific payloads |
| Writer | Gateway and orchestrator mission paths, including [EnvelopeValidator](../services/orchestrator/orchestrator/protocol.py) | [Producer helpers](../services/orchestrator/orchestrator/protocol_bus_producer.py) call `POST /send` |
| Storage | Redis intake and state streams with topics from [the topic catalog](../protocol/topics.yaml) | Redis stream `protocol:{protocol}:{recipient}` or `protocol:{protocol}:broadcast` |
| Content | Envelope references a registry object. Transport records can carry additional fields separately. | Typed inline payload, sender and one or more recipients |
| Correlation | Mission ID for intake and state events | Scoped message identifier used for replay protection and deduplication |
| Result | Check mission state, event history and any validation errors | A successful producer return confirms an HTTP success response. Check consumption separately. |

The bus also declares an `EventEnvelope` counterpart for the shared event schema. The six-lane endpoint takes `SendMessageRequest`. Using the former as the body of a lane request fails validation.

## 2. Event envelope

All eight fields are required. The schema disallows additional properties.

| Field | Meaning and checks |
|---|---|
| `event_id` | Nonempty event identifier. The orchestrator generates a distinct ID for each event. |
| `topic` | Topic catalog entry. The validator checks membership. |
| `timestamp` | Date-time with a timezone. The explicit parser checks timezone information. |
| `producer` | Producer name configured by the service. |
| `correlation_id` | Mission ID for intake and state events. |
| `payload_ref` | Reference starting with `registry://`. |
| `schema` | Referenced payload schema, such as `missions.state.v1`. |
| `priority` | See section 3. |

[Settings.topic_for_state](../services/orchestrator/orchestrator/settings.py) maps multiple states to the same configured topic. Read the mission state and event type to distinguish them. Do not count topics as lifecycle stages.

## 3. Priority

[Shared priority helpers](../shared_runtime/protocol.py) normalize producer inputs. The event schema accepts all six strings for compatibility. The bus uses four lowercase values. The conversion to the two canonical event priorities loses detail.

| Bus priority | `to_event_priority` | Return via `to_bus_priority` |
|---|---|---|
| `low` | `NORMAL` | `normal` |
| `normal` | `NORMAL` | `normal` |
| `high` | `HIGH` | `high` |
| `critical` | `HIGH` | `high` |

An unknown value raises `ProtocolValidationError` in the normalization helpers. Priority is metadata. Channel selection uses protocol and recipient.

## 4. Correlation, replay and delivery

### Sending

The producer supplies `schema_version`, `protocol`, `sender`, `recipient`, `correlation_id`, `priority` and `payload`. It creates a protocol-prefixed UUID when no correlation ID is passed. The server validates the lane payload separately and adds message identity and time. The request limits the correlation ID to 120 characters.

The server requires `X-API-Key` and a matching `X-Agent-Id`. Enabling `AGENT_HMAC_SIGNING_ENABLED` also requires a valid `X-Agent-Signature`. `protocol_bus_producer.py` signs the JSON `payload` and sends `X-Agent-Signature` via `shared_runtime.agent_auth.sign_agent_message` whenever the sender's per-agent HMAC secret (`AGENT_HMAC_SECRET_<NORM>`) is configured in the environment (matching `mcp_server.py`'s `verify_agent_message`), while remaining backward-compatible when `AGENT_HMAC_SIGNING_ENABLED` is disabled.

### Reading a result

| Outcome | Meaning |
|---|---|
| HTTP 409 | The replay guard rejected a repeated correlation ID within its window. |
| HTTP 200 with `deduplicated: true` | The replay window has elapsed but the longer deduplication key still exists. No second enqueue occurred. |
| HTTP 503 | A required Redis guard failed, a channel exceeded its queue limit or service availability failed. Check the response and lane evidence. |
| Producer returns `False` | No configured URL, request exception or non-success response. Check service logs for the cause. |

The replay window uses `MCP_REPLAY_TTL_SECONDS` and is capped by the deduplication lifetime. The latter uses `MCP_DEDUP_TTL_SECONDS` with legacy fallback `MESSAGE_DEDUP_TTL_SECONDS`. Both guards run before channel backpressure checks. A retained key by itself cannot prove enqueue or consumption. Verify the actual effect before resubmitting work.

### Joining records

Use the structured mission reference when available. For Delta, [the resolver](../services/orchestrator/orchestrator/main.py) checks `payload.findings.mission_id` first. Its fallback removes the `delta-` prefix and the last hyphen-delimited suffix. A multiword suffix such as `-security-qc` makes that fallback ambiguous. Always supply the explicit mission ID for a new Delta producer. Substring matching can associate unrelated missions.

Use a separate scoped ID for each distinct logical message. Repeating a static scope for the same mission, such as `delta-{mission_id}-visual-qc`, can encounter the replay or deduplication window. The default UUID does not encode a mission. A Sigma reference beginning with `pack-rev:` identifies a pack revision.

## 5. Six protocol lanes

The table distinguishes a send site from an orchestrator subscription. The first column uses the names in the MCP protocol model. Payload columns list required lane fields in addition to `schema_version`. Optional dictionaries carry application-specific detail.

| Lane | Required lane fields | Emission examples | Orchestrator handler or effect |
|---|---|---|---|
| **Alpha** | `priority`, `target_pod`, `directive_type` | CEO assignment to a pod manager and architect directives. Scopes include `alpha-{mission_id}-{pod_manager_agent_id}` and `alpha-{mission_id}-architect`. | Directed message. No Alpha handler in the orchestrator subscription map. |
| **Beta** | `logicnode_id`, `confidence_score`, `source_language` | Specialist LogicNode results, slice waves and the audio brief. Examples include `beta-{mission_id}-wave-{idx}` and `beta-{mission_id}-audio-design`. | Production information. No Beta handler in that map. |
| **Delta** | `audit_result`, `verification_method`, `tolerance_score` | Pod auditors publish `delta-{mission_id}-{pod_name}`. Security, visual, requirements, code review and Pod E findings use separate scopes. | `_handle_delta_audit_verdict` records pod verdicts under `delta_audit_gate` and support verdicts under `support_delta_verdicts`. |
| **Sigma** | `knowledge_type`, `embedding_ref`, `relevance_scope` | Knowledge readiness, pack revision events, standards dossiers and specialty briefs. | `_handle_sigma_knowledge_ready` checks PostgreSQL for mission knowledge or a pack revision when the reference is present. This check does not verify each vector mirror. |
| **Omega** | `user_intent` | PM delivery handoff `omega-{mission_id}` and the designer's `omega-{mission_id}-visual-design`. | Intent and design information. No Omega handler in that map. |
| **Rho** | `token_budget`, `rate_limit_action`, `agent_target` | Broker traffic instructions following provider throttling. The producer can use `rho-{uuid}`. | `_handle_rho_traffic_control` passes the action to [broker throttling](../services/orchestrator/orchestrator/broker_throttle.py) for worker limits. |

The [orchestrator subscription map](../services/orchestrator/orchestrator/main.py) registers Sigma, Delta and Rho through [ProtocolBusConsumer](../services/orchestrator/orchestrator/protocol_bus_consumer.py) using `XREAD`. Base [Compose](../deploy/docker-compose.yaml) enables `PROTOCOL_BUS_CONSUMER_ENABLED` and defaults `EVENT_DRIVEN_CONTROL_PLANE_ENABLED` to false.

With event-driven control enabled, [the completion gate](../services/orchestrator/orchestrator/mission_flow_v2/lifecycle.py) requires a consumed passing pod verdict. A missing or nonpassing verdict blocks progression. Receiving a support verdict cannot satisfy the pod gate. If the consumer is disabled, verify how a passing verdict will reach the mission before enabling enforcement.

## 6. Operational checks

1. Inspect `GET /lane-stats` and `GET /dlq?protocol=delta` with authorized access. Compare the intended channels and the response. Zero dead letters alone cannot establish success.
2. For a stalled mission, inspect the latest persisted state, chain trace, pod verdict and separate support findings.
3. Match the producer scope and explicit mission ID before investigating missing or repeated messages. Check both TTLs and the consumer configuration.
4. Keep strict field checking, sender validation, timestamp checks, replay protection and the registry reference requirement intact when extending contracts.

## 7. Related

- [Design reconciliation](ADR_DESIGN_RECONCILIATION_2026-08-01.md), especially row 5 on superseded envelopes
- [Event-driven control plan](EDCP_PHASE_PLAN.md)
- [Protocol Bus roadmap](PROTOCOL_BUS_PROGRAM_ROADMAP.md)
- [Event schema tests](../tests/services/test_envelope_schema_contract.py) and [priority tests](../tests/services/test_envelope_priority_normalisation_unit.py)
- Producer sites in [build](../services/orchestrator/orchestrator/mission_flow_v2/phases_build.py), [runtime](../services/orchestrator/orchestrator/mission_flow_v2/phases_runtime.py), [delivery](../services/orchestrator/orchestrator/mission_flow_v2/phases_delivery.py) and [slice execution](../services/orchestrator/orchestrator/sliced_execution.py)
