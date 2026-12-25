"use client";

import type { LlmUsageSummary, MissionRecord } from "../../../../lib/types";

type StageActivation = {
  agent_id?: string;
  stage?: string;
  status?: string;
  event_type?: string | null;
  provider?: string | null;
  model?: string | null;
  source?: string | null;
  recorded_at?: string | null;
};

export interface AgentActivationTimelineProps {
  mission: MissionRecord | null;
  tokenUsage: LlmUsageSummary | null;
}

export function AgentActivationTimeline({
  mission,
  tokenUsage,
}: AgentActivationTimelineProps) {
  const stageActivations: StageActivation[] = Array.isArray(
    (mission?.metadata as Record<string, unknown> | undefined)?.agent_activations,
  )
    ? ((mission?.metadata as Record<string, unknown>).agent_activations as StageActivation[])
    : [];
  const llmActivations = tokenUsage?.activations ?? [];

  return (
    <section className="card" aria-label="Agent Activation Timeline">
      <div className="card-header">
        <h2 className="card-title">Agent Activation Timeline</h2>
        <span className="badge">{llmActivations.length} LLM calls</span>
      </div>
      {stageActivations.length === 0 && llmActivations.length === 0 ? (
        <p className="muted">
          No agent activations recorded yet for this mission.
        </p>
      ) : (
        <div className="stack">
          {llmActivations.length > 0 && (
            <div>
              <h3 className="card-subtitle">LLM Invocations</h3>
              <div className="table-wrap">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Agent</th>
                      <th>Provider / Model</th>
                      <th>Tokens</th>
                      <th>Route</th>
                      <th>Status</th>
                      <th>Timestamp</th>
                    </tr>
                  </thead>
                  <tbody>
                    {llmActivations.map((act, idx) => (
                      <tr key={`${act.agent_id}-${act.created_at ?? idx}`}>
                        <td>
                          <code>{act.agent_id}</code>
                        </td>
                        <td>
                          {act.provider} / {act.model}
                        </td>
                        <td>
                          {act.input_tokens} in / {act.output_tokens} out
                        </td>
                        <td>{act.routing_source ?? act.source ?? "default"}</td>
                        <td>{act.call_succeeded === false ? "failed" : "ok"}</td>
                        <td>{act.created_at ?? "-"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
          {stageActivations.length > 0 && (
            <div>
              <h3 className="card-subtitle">Pipeline Stage Activations</h3>
              <div className="table-wrap">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Stage</th>
                      <th>Agent</th>
                      <th>Event</th>
                      <th>Source / Model</th>
                      <th>Status</th>
                      <th>Recorded At</th>
                    </tr>
                  </thead>
                  <tbody>
                    {stageActivations.map((item, idx) => (
                      <tr key={`${item.stage ?? "stage"}-${item.agent_id ?? idx}`}>
                        <td>
                          <code>{item.stage ?? "-"}</code>
                        </td>
                        <td>
                          <code>{item.agent_id ?? "-"}</code>
                        </td>
                        <td>{item.event_type ?? "-"}</td>
                        <td>
                          {[item.source, item.provider, item.model]
                            .filter(Boolean)
                            .join(" / ") || "-"}
                        </td>
                        <td>{item.status ?? "completed"}</td>
                        <td>{item.recorded_at ?? "-"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </div>
      )}
    </section>
  );
}
