<script lang="ts">
  export type EnhancerConfig = {
    retrieval_query_rewrite_enabled: boolean;
    retrieval_query_expansion_count: number;
    retrieval_hyde_enabled: boolean;
  };

  type Props = {
    open: boolean;
    config: EnhancerConfig;
    onClose: () => void;
    onChange: (next: EnhancerConfig) => void;
  };

  let { open, config, onClose, onChange }: Props = $props();

  let local = $state<EnhancerConfig>({
    retrieval_query_rewrite_enabled: false,
    retrieval_query_expansion_count: 0,
    retrieval_hyde_enabled: false
  });

  $effect(() => {
    local = { ...config };
  });

  function patch<K extends keyof EnhancerConfig>(key: K, value: EnhancerConfig[K]) {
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
      aria-label="Enhancer configuration"
    >
      <header class="modal-header">
        <h2>Enhancer configuration</h2>
        <button class="close" type="button" aria-label="Close" onclick={onClose}>×</button>
      </header>

      <div class="modal-body stack-4">
        <label class="checkbox-row">
          <input
            type="checkbox"
            checked={local.retrieval_query_rewrite_enabled}
            onchange={(e) =>
              patch(
                'retrieval_query_rewrite_enabled',
                (e.currentTarget as HTMLInputElement).checked
              )
            }
          />
          <span>
            <strong>Query rewrite</strong>
            <span class="muted">Rewrite the user query before retrieval for better matching.</span>
          </span>
        </label>

        <label class="field-block">
          <span class="field-label">Query expansion count</span>
          <input
            class="field"
            type="number"
            min="0"
            step="1"
            value={local.retrieval_query_expansion_count}
            oninput={(e) => {
              const v = Number((e.currentTarget as HTMLInputElement).value);
              patch(
                'retrieval_query_expansion_count',
                Number.isFinite(v) && v >= 0 ? Math.floor(v) : 0
              );
            }}
          />
          <span class="muted">
            How many extra paraphrases to retrieve with. Set to 0 to disable expansion.
          </span>
        </label>

        <label class="checkbox-row">
          <input
            type="checkbox"
            checked={local.retrieval_hyde_enabled}
            onchange={(e) =>
              patch(
                'retrieval_hyde_enabled',
                (e.currentTarget as HTMLInputElement).checked
              )
            }
          />
          <span>
            <strong>HyDE</strong>
            <span class="muted">
              Hypothetical Document Embeddings — embed a synthesised answer alongside the query.
            </span>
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

  .checkbox-row {
    display: grid;
    grid-template-columns: auto 1fr;
    align-items: start;
    gap: var(--space-2);
    padding: var(--space-3);
    border: 1px solid var(--color-border);
    border-radius: var(--radius-md);
    cursor: pointer;
  }

  .checkbox-row span {
    display: grid;
    gap: 2px;
  }

  .checkbox-row .muted {
    font-size: 12px;
  }
</style>
