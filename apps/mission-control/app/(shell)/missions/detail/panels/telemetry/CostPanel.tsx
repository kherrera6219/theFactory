'use client';

import React from 'react';
import { compareQuotedActual, type QuotedFactoryCost } from '../../../../../lib/cost-quote';
import { Panel } from '../../../../../components/panel';
import type { LlmUsageSummary } from '../../../../../lib/types';

interface CostPanelProps {
  tokenUsage: LlmUsageSummary | null;
  quoted?: QuotedFactoryCost | null;
  onContinueSpend?: () => Promise<void>;
  continuingSpend?: boolean;
}

export function CostPanel({ tokenUsage, quoted, onContinueSpend, continuingSpend }: CostPanelProps) {
  const comparison = compareQuotedActual(quoted, tokenUsage?.estimated_cost_usd ?? null);
  if (!onContinueSpend && (!tokenUsage || tokenUsage.call_count === 0) && !comparison.pricingKnown) return null;

  const hasCacheSavings = (tokenUsage?.estimated_cache_savings_usd ?? 0) > 0;

  return (
    <Panel title="Token Usage & Cost Analysis" className="cost-analysis-panel">
      {onContinueSpend && (
        <p>
          <button
            type="button"
            className="secondary-button"
            disabled={continuingSpend}
            onClick={() => void onContinueSpend()}
          >
            {continuingSpend ? 'Continuing…' : 'Continue mission'}
          </button>
        </p>
      )}
      {comparison.pricingKnown && (
        <div className="cost-kpi-grid">
          <div className="card cost-kpi-card">
            <p className="help-text cost-kpi-label">Quoted (SOW)</p>
            <h3 className="cost-kpi-value">
              {comparison.quotedLikely != null ? `$${comparison.quotedLikely.toFixed(4)}` : 'n/a'}
            </h3>
            <p className="help-text cost-kpi-sub">
              High {comparison.quotedHigh != null ? `$${comparison.quotedHigh.toFixed(4)}` : 'n/a'} · Cap{' '}
              {comparison.quotedCap != null ? `$${comparison.quotedCap.toFixed(4)}` : 'n/a'}
            </p>
          </div>
          <div className={comparison.overCap ? 'card cost-kpi-card cost-kpi-card--danger' : 'card cost-kpi-card'}>
            <p className={comparison.overCap ? 'help-text cost-kpi-label cost-kpi-label--danger' : 'help-text cost-kpi-label'}>
              vs Cap
            </p>
            <h3 className={comparison.overCap ? 'cost-kpi-value cost-kpi-value--danger' : 'cost-kpi-value cost-kpi-value--success'}>
              {comparison.remainingToCap == null
                ? 'n/a'
                : comparison.overCap
                  ? `Over by $${Math.abs(comparison.remainingToCap).toFixed(4)}`
                  : `$${comparison.remainingToCap.toFixed(4)} left`}
            </h3>
            <p className="help-text cost-kpi-sub">
              This is model spend for this run, not a human project quote.
            </p>
          </div>
        </div>
      )}
      {(!tokenUsage || tokenUsage.call_count === 0) ? null : (
        <>
          <div className="cost-kpi-grid">
            <div className="card cost-kpi-card cost-kpi-card--accent">
              <p className="help-text cost-kpi-label cost-kpi-label--accent">Estimated Cost</p>
              <h3 className="cost-kpi-value cost-kpi-value--success">
                {tokenUsage.estimated_cost_usd !== null
                  ? `$${tokenUsage.estimated_cost_usd.toFixed(4)}`
                  : 'n/a'}
              </h3>
              <p className="help-text cost-kpi-sub">
                {tokenUsage.unknown_pricing_count > 0
                  ? `(${tokenUsage.unknown_pricing_count} calls unpriced)`
                  : comparison.varianceVsLikely != null
                    ? `Actual vs likely ${comparison.varianceVsLikely >= 0 ? '+' : ''}$${comparison.varianceVsLikely.toFixed(4)}`
                    : 'All calls priced'}
              </p>
            </div>

            <div className="card cost-kpi-card">
              <p className="help-text cost-kpi-label">Total Token Volume</p>
              <h3 className="cost-kpi-value">{tokenUsage.total_tokens.toLocaleString()}</h3>
              <p className="help-text cost-kpi-sub">
                {tokenUsage.total_input_tokens.toLocaleString()} in /{' '}
                {tokenUsage.total_output_tokens.toLocaleString()} out
                {(tokenUsage.total_thinking_tokens ?? 0) > 0
                  ? ` · ${(tokenUsage.total_thinking_tokens ?? 0).toLocaleString()} thinking`
                  : ''}
              </p>
            </div>

            <div className="card cost-kpi-card">
              <p className="help-text cost-kpi-label">LLM Delegations</p>
              <h3 className="cost-kpi-value">{tokenUsage.call_count}</h3>
              <p className="help-text cost-kpi-sub">Active agent calls</p>
            </div>

            <div className={hasCacheSavings ? 'card cost-kpi-card cost-kpi-card--success' : 'card cost-kpi-card'}>
              <p className={hasCacheSavings ? 'help-text cost-kpi-label cost-kpi-label--success' : 'help-text cost-kpi-label'}>
                Prompt Cache Savings
              </p>
              <h3 className={hasCacheSavings ? 'cost-kpi-value cost-kpi-value--success' : 'cost-kpi-value'}>
                {`$${(tokenUsage.estimated_cache_savings_usd ?? 0).toFixed(4)}`}
              </h3>
              <p className="help-text cost-kpi-sub">
                {(tokenUsage.total_cached_input_tokens ?? 0) > 0
                  ? `${(tokenUsage.cache_hit_pct ?? 0).toFixed(1)}% hit · ${(tokenUsage.total_cached_input_tokens ?? 0).toLocaleString()} cached`
                  : '0% hit · auto-prefix active'}
              </p>
            </div>
          </div>

          <div className="cost-tables-grid">
            <div>
              <h4 className="cost-table-title">Usage by Provider &amp; Model</h4>
              <div className="table-wrap table-wrap--flush">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th scope="col">Provider/Model</th>
                      <th scope="col" className="cost-cell-right">
                        Tokens (In / Out / Think)
                      </th>
                      <th scope="col" className="cost-cell-right">
                        Calls / Time
                      </th>
                      <th scope="col" className="cost-cell-right">
                        Cost (USD)
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {tokenUsage.by_provider.map((prov, i) => (
                      <tr key={i}>
                        <td>
                          <span className="cost-cell-cap">{prov.provider}</span>
                          <span className="muted cost-cell-sub">{prov.model}</span>
                        </td>
                        <td className="cost-cell-right">
                          <span>{(prov.input_tokens + prov.output_tokens).toLocaleString()}</span>
                          <span className="muted cost-cell-sub">
                            {prov.input_tokens.toLocaleString()} / {prov.output_tokens.toLocaleString()}
                            {(prov.thinking_tokens ?? 0) > 0
                              ? ` / ${(prov.thinking_tokens ?? 0).toLocaleString()} think`
                              : ''}
                          </span>
                        </td>
                        <td className="cost-cell-right">
                          <span>{prov.call_count ?? '—'}</span>
                          <span className="muted cost-cell-sub">
                            {(prov.duration_ms ?? 0) > 0
                              ? `${((prov.duration_ms ?? 0) / 1000).toFixed(1)}s`
                              : 'n/a'}
                          </span>
                        </td>
                        <td className={prov.estimated_cost_usd !== null ? 'cost-cell-amount' : 'cost-cell-amount--unknown'}>
                          {prov.estimated_cost_usd !== null ? `$${prov.estimated_cost_usd.toFixed(4)}` : 'n/a'}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>

            <div>
              <h4 className="cost-table-title">Usage by Assigned Agent</h4>
              <div className="table-wrap table-wrap--flush">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th scope="col">Agent ID</th>
                      <th scope="col" className="cost-cell-right">
                        Tokens (In / Out / Think)
                      </th>
                      <th scope="col" className="cost-cell-right">
                        Calls / Time
                      </th>
                      <th scope="col" className="cost-cell-right">
                        Cost (USD)
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {tokenUsage.by_agent.map((agent, i) => (
                      <tr key={i}>
                        <td>
                          <span className="cost-cell-strong">
                            {agent.agent_id?.trim() || 'Orchestrator / Unassigned'}
                          </span>
                          <span className="muted cost-cell-sub--cap">
                            {agent.provider} ({agent.model})
                          </span>
                        </td>
                        <td className="cost-cell-right">
                          <span>{(agent.input_tokens + agent.output_tokens).toLocaleString()}</span>
                          <span className="muted cost-cell-sub">
                            {agent.input_tokens.toLocaleString()} / {agent.output_tokens.toLocaleString()}
                            {(agent.thinking_tokens ?? 0) > 0
                              ? ` / ${(agent.thinking_tokens ?? 0).toLocaleString()} think`
                              : ''}
                          </span>
                        </td>
                        <td className="cost-cell-right">
                          <span>{agent.call_count ?? '—'}</span>
                          <span className="muted cost-cell-sub">
                            {(agent.duration_ms ?? 0) > 0
                              ? `${((agent.duration_ms ?? 0) / 1000).toFixed(1)}s`
                              : 'n/a'}
                          </span>
                        </td>
                        <td className={agent.cost_usd !== null ? 'cost-cell-amount' : 'cost-cell-amount--unknown'}>
                          {agent.cost_usd !== null ? `$${agent.cost_usd.toFixed(4)}` : 'n/a'}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        </>
      )}
    </Panel>
  );
}
