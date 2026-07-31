<script lang="ts">
  export type RagRetrieverConfig = {
    top_k: number;
    method: 'vector' | 'bm25' | 'hybrid';
    rrf_k: number;
    /** Cosine-similarity floor for vector hits; 0 = off. */
    min_similarity: number;
  };

  type Props = {
    open: boolean;
    config: RagRetrieverConfig;
    onClose: () => void;
    onChange: (next: RagRetrieverConfig) => void;
  };

  let { open, config, onClose, onChange }: Props = $props();

  let local = $state<RagRetrieverConfig>({
    top_k: 5,
    method: 'vector',
    rrf_k: 60,
    min_similarity: 0
  });

  $effect(() => {
    local = { ...config };
  });

  function patch<K extends keyof RagRetrieverConfig>(key: K, value: RagRetrieverConfig[K]) {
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
      aria-label="RAG retriever configuration"
    >
      <header class="modal-header">
        <h2>RAG retriever configuration</h2>
        <button class="close" type="button" aria-label="Close" onclick={onClose}>×</button>
      </header>

      <div class="modal-body stack-4">
        <label class="field-block">
          <span class="field-label">Top K</span>
          <input
            class="field"
            type="number"
            min="1"
            step="1"
            value={local.top_k}
            oninput={(e) => {
              const v = Number((e.currentTarget as HTMLInputElement).value);
              patch('top_k', Number.isFinite(v) && v >= 1 ? Math.floor(v) : 1);
            }}
          />
          <span class="muted">
            How many top chunks to surface to the agent after retrieval.
          </span>
        </label>

        <label class="field-block">
          <span class="field-label">Retrieval method</span>
          <select
            class="field"
            value={local.method}
            onchange={(e) =>
              patch(
                'method',
                (e.currentTarget as HTMLSelectElement).value as RagRetrieverConfig['method']
              )
            }
          >
            <option value="vector">vector (pgvector only)</option>
            <option value="bm25">bm25 (keyword only)</option>
            <option value="hybrid">hybrid (RRF-fused)</option>
          </select>
          <span class="muted">
            How candidate chunks are scored. Hybrid fuses vector + bm25 via reciprocal rank fusion.
          </span>
        </label>

        {#if local.method !== 'bm25'}
          <label class="field-block">
            <span class="field-label">Minimum similarity</span>
            <input
              class="field"
              type="number"
              min="0"
              max="1"
              step="0.01"
              value={local.min_similarity}
              oninput={(e) => {
                const v = Number((e.currentTarget as HTMLInputElement).value);
                patch('min_similarity', Number.isFinite(v) ? Math.min(Math.max(v, 0), 1) : 0);
              }}
            />
            <span class="muted">
              Cosine-similarity floor for vector hits (0 = off). Chunks scoring below it are
              dropped instead of padding the context — useful ranges depend on the embedding
              model, so tune empirically. Applies to the vector leg only.
            </span>
          </label>
        {/if}

        {#if local.method === 'hybrid'}
          <label class="field-block">
            <span class="field-label">RRF k</span>
            <input
              class="field"
              type="number"
              min="1"
              step="1"
              value={local.rrf_k}
              oninput={(e) => {
                const v = Number((e.currentTarget as HTMLInputElement).value);
                patch('rrf_k', Number.isFinite(v) && v >= 1 ? Math.floor(v) : 60);
              }}
            />
            <span class="muted">
              Smoothing constant for reciprocal rank fusion. Higher values flatten the contribution of top
              ranks; the canonical default is 60.
            </span>
          </label>
        {/if}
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
    align-content: start;
  }

  .field-label {
    font-size: 13px;
    font-weight: 600;
  }
</style>
