"use client";

import { Panel } from "../../../components/panel";
import { SystemMessage } from "../../../components/status";
import type { OperationsSummary } from "../../../lib/types";
import type { VaultSlotRecord } from "./types";

interface KnowledgeEmbeddingsPanelProps {
  title: string;
  runtimeSummary: OperationsSummary | null;
  vaultSlots: VaultSlotRecord[];
  onConfigureKey: () => void;
}

export function KnowledgeEmbeddingsPanel({
  title,
  runtimeSummary,
  vaultSlots,
  onConfigureKey,
}: KnowledgeEmbeddingsPanelProps) {
  const embeddingSlot = vaultSlots.find(
    (s) => s.slot_id.toUpperCase() === "KNOWLEDGE-EMBEDDING-API-KEY",
  );
  const embeddingSet = embeddingSlot && embeddingSlot.status !== "missing";

  return (
    <Panel title={title}>
      <p className="help-text">
        The orchestrator embeds knowledge-lake documents so agents can perform semantic similarity
        search over library documentation. Store the embedding key in the vault slot below for
        operator setup tracking, and mirror it to the orchestrator environment when containers are
        started.
      </p>
      <ul className="summary-list">
        <li>
          <strong>Vault slot</strong>
          <span className="mono-id">KNOWLEDGE-EMBEDDING-API-KEY</span>
        </li>
        <li>
          <strong>Provider env var</strong>
          <span className="mono-id">KNOWLEDGE_EMBEDDING_PROVIDER</span>
        </li>
        <li>
          <strong>Running provider</strong>
          <span>
            {runtimeSummary?.knowledge_embedding_provider ? (
              <code>{runtimeSummary.knowledge_embedding_provider}</code>
            ) : (
              "Unavailable"
            )}
            {runtimeSummary?.knowledge_embedding_provider &&
            !["gemini", "openai"].includes(runtimeSummary.knowledge_embedding_provider)
              ? " — hash vectors only, no semantic search"
              : ""}
          </span>
        </li>
        <li>
          <strong>Dedicated key env var</strong>
          <span className="mono-id">KNOWLEDGE_EMBEDDING_API_KEY</span>
        </li>
        <li>
          <strong>Key fallback</strong>
          <span>
            <code>GEMINI_API_KEY</code> or <code>OPENAI_API_KEY</code> (matched to provider)
          </span>
        </li>
        <li>
          <strong>Vector dimensions</strong>
          <span>
            <code>QDRANT_VECTOR_SIZE</code> — default 256 (minimum recommended for semantic separation)
          </span>
        </li>
      </ul>
      <div className="inline-actions inline-actions--spaced">
        <button type="button" className="secondary-button" onClick={onConfigureKey}>
          Configure embedding key
        </button>
      </div>
      {embeddingSet ? (
        <SystemMessage tone="success" title="Embedding key configured">
          The <code>KNOWLEDGE-EMBEDDING-API-KEY</code> vault slot is{" "}
          <strong>{embeddingSlot.status}</strong>. Semantic search is{" "}
          {runtimeSummary?.knowledge_embedding_provider &&
          ["gemini", "openai"].includes(runtimeSummary.knowledge_embedding_provider)
            ? "on in the running orchestrator."
            : "on once the orchestrator runs with a real provider and this key in its environment."}
        </SystemMessage>
      ) : (
        <SystemMessage tone="warning" title="Real embeddings are off by default">
          To enable semantic search: set <code>KNOWLEDGE_EMBEDDING_PROVIDER=gemini</code> (or{" "}
          <code>openai</code>) and supply an API key via{" "}
          <code>KNOWLEDGE_EMBEDDING_API_KEY</code> (or the matching{" "}
          <code>GEMINI_API_KEY</code> / <code>OPENAI_API_KEY</code>) in your{" "}
          <code>.env</code> file, or use the <strong>Configure embedding key</strong> button
          above to store it in the vault.
        </SystemMessage>
      )}
    </Panel>
  );
}
