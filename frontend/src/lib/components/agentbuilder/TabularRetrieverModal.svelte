<script lang="ts">
  export type TabularRetrieverConfig = {
    max_attempts: number;
  };

  type Props = {
    open: boolean;
    config: TabularRetrieverConfig;
    onClose: () => void;
    onChange: (next: TabularRetrieverConfig) => void;
  };

  let { open, config, onClose, onChange }: Props = $props();

  let local = $state<TabularRetrieverConfig>({
    max_attempts: 8
  });

  $effect(() => {
    local = { ...config };
  });

  function patch<K extends keyof TabularRetrieverConfig>(key: K, value: TabularRetrieverConfig[K]) {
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
      aria-label="Tabular retriever configuration"
    >
      <header class="modal-header">
        <h2>Tabular retriever configuration</h2>
        <button class="close" type="button" aria-label="Close" onclick={onClose}>×</button>
      </header>

      <div class="modal-body stack-4">
        <label class="field-block">
          <span class="field-label">Max attempts</span>
          <input
            class="field"
            type="number"
            min="1"
            step="1"
            value={local.max_attempts}
            oninput={(e) => {
              const v = Number((e.currentTarget as HTMLInputElement).value);
              patch('max_attempts', Number.isFinite(v) && v >= 1 ? Math.floor(v) : 1);
            }}
          />
          <span class="muted">
            Maximum number of (label, primary-key) candidate pairs the workflow path will probe per
            query before giving up.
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
    align-content: start;
  }

  .field-label {
    font-size: 13px;
    font-weight: 600;
  }
</style>
