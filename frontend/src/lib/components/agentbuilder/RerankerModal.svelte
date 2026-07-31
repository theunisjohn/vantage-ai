<script lang="ts">
  export type RerankerKind = 'llm' | 'cross_encoder';

  export type RerankerConfig = {
    retrieval_rerank_top_n: number;
    retrieval_rerank_kind: RerankerKind;
  };

  type Props = {
    open: boolean;
    config: RerankerConfig;
    onClose: () => void;
    onChange: (next: RerankerConfig) => void;
  };

  let { open, config, onClose, onChange }: Props = $props();

  let local = $state<RerankerConfig>({
    retrieval_rerank_top_n: 0,
    retrieval_rerank_kind: 'llm'
  });

  $effect(() => {
    local = { ...config };
  });

  function patch<K extends keyof RerankerConfig>(key: K, value: RerankerConfig[K]) {
    local = { ...local, [key]: value };
    onChange(local);
  }
</script>

{#if open}
  <div class="modal-backdrop">
    <div
      class="modal"
      role="dialog"
      aria-modal="true"
      aria-label="Reranker configuration"
    >
      <header class="modal-header">
        <h2>Reranker configuration</h2>
        <button class="close" type="button" aria-label="Close" onclick={onClose}>×</button>
      </header>

      <div class="modal-body stack-4">
        <label class="field-block">
          <span class="field-label">Rerank top N</span>
          <input
            class="field"
            type="number"
            min="0"
            step="1"
            value={local.retrieval_rerank_top_n}
            oninput={(e) => {
              const v = Number((e.currentTarget as HTMLInputElement).value);
              patch(
                'retrieval_rerank_top_n',
                Number.isFinite(v) && v >= 0 ? Math.floor(v) : 0
              );
            }}
          />
          <span class="muted">
            How many top retrieved chunks to rerank before passing to the model.
            Set to 0 to disable reranking.
          </span>
        </label>

        <label class="field-block">
          <span class="field-label">Reranker type</span>
          <select
            class="field"
            value={local.retrieval_rerank_kind}
            onchange={(e) =>
              patch(
                'retrieval_rerank_kind',
                (e.currentTarget as HTMLSelectElement).value as RerankerKind
              )
            }
          >
            <option value="llm">LLM judge (uses the agent's chat model)</option>
            <option value="cross_encoder">Cross-encoder (local sentence-transformers)</option>
          </select>
          <span class="muted">
            LLM judge scores each chunk via the workspace's completion model. Cross-encoder runs a
            local sentence-transformers model — no LLM calls, no network.
          </span>
        </label>
      </div>

      <footer class="modal-footer">
        <button class="primary-button accent" type="button" onclick={onClose}>Done</button>
      </footer>
    </div>
  </div>
{/if}

<style>
  .modal-backdrop {
    position: fixed;
    inset: 0;
    background: rgba(15, 23, 42, 0.45);
    display: flex;
    align-items: center;
    justify-content: center;
    z-index: 50;
    padding: var(--space-6);
  }

  .modal {
    background: var(--color-surface);
    border: 1px solid var(--color-border);
    border-radius: var(--radius-md);
    box-shadow: 0 24px 64px rgba(15, 23, 42, 0.25);
    width: min(520px, 100%);
    max-height: 92vh;
    display: flex;
    flex-direction: column;
    overflow: hidden;
  }

  .modal-header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: var(--space-3);
    border-bottom: 1px solid var(--color-border);
  }

  .modal-header h2 {
    font-size: 18px;
    font-weight: 700;
    margin: 0;
  }

  .close {
    border: none;
    background: transparent;
    font-size: 22px;
    line-height: 1;
    cursor: pointer;
    color: var(--color-text-secondary);
    padding: 4px 10px;
    border-radius: var(--radius-sm);
  }

  .close:hover {
    background: var(--color-surface-hover);
    color: var(--color-text-primary);
  }

  .modal-body {
    padding: var(--space-6);
    overflow-y: auto;
    flex: 1;
  }

  .modal-footer {
    display: flex;
    justify-content: flex-end;
    gap: var(--space-3);
    padding: var(--space-4) var(--space-6);
    border-top: 1px solid var(--color-border);
  }

  .field-block {
    display: grid;
    gap: 6px;
  }

  .field-label {
    font-size: 13px;
    font-weight: 600;
  }
</style>
