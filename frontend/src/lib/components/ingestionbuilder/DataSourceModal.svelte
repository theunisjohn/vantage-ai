<script lang="ts">
  /** Per-data-source prepare-time flag. Stored on ``DataSource.config`` and
   *  shared across every Pipeline hanging off the canvas. ``clean_text``
   *  used to live here too but has moved to the per-pipeline Pipeline
   *  modal (it only makes sense for rag/graph kinds). */
  export type DataSourceConfig = {
    recursive: boolean;
  };

  type Props = {
    open: boolean;
    sourceName: string;
    value: DataSourceConfig;
    onClose: () => void;
    onChange: (next: DataSourceConfig) => void;
  };

  let { open, sourceName, value, onClose, onChange }: Props = $props();

  let local = $state<DataSourceConfig>({ recursive: false });
  $effect(() => {
    local = { ...value };
  });

  function patch<K extends keyof DataSourceConfig>(key: K, v: DataSourceConfig[K]) {
    local = { ...local, [key]: v };
    onChange(local);
  }
</script>

{#if open}
  <div
    class="modal-backdrop"
    role="presentation"
    onclick={onClose}
    onkeydown={(e) => {
      if (e.key === 'Escape') onClose();
    }}
  >
    <div
      class="modal"
      role="dialog"
      tabindex="-1"
      aria-modal="true"
      aria-label="Data source"
      onclick={(e) => e.stopPropagation()}
      onkeydown={(e) => e.stopPropagation()}
    >
      <header class="modal-header">
        <h2>Data source</h2>
        <button class="close" type="button" aria-label="Close" onclick={onClose}>×</button>
      </header>
      <div class="modal-body stack-3">
        <p class="muted">
          Prepare-time flag for <strong>{sourceName}</strong>. Applies to
          every pipeline hanging off this data source.
        </p>
        <label class="checkbox-row">
          <input
            type="checkbox"
            checked={local.recursive}
            onchange={(e) => patch('recursive', (e.currentTarget as HTMLInputElement).checked)}
          />
          <span>
            <strong>Recursive</strong>
            <span class="muted">
              Walk sub-directories when listing files. Off = only the top
              level is scanned.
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
    position: fixed; inset: 0;
    background: rgba(15, 23, 42, 0.45);
    display: flex; align-items: center; justify-content: center;
    z-index: 50;
    padding: var(--space-6);
  }
  .modal {
    background: var(--color-surface);
    border: 1px solid var(--color-border);
    border-radius: var(--radius-md);
    width: min(480px, 100%);
    display: flex; flex-direction: column;
  }
  .modal-header {
    display: flex; align-items: center; justify-content: space-between;
    padding: var(--space-3);
    border-bottom: 1px solid var(--color-border);
  }
  .modal-header h2 { margin: 0; font-size: 16px; font-weight: 700; }
  .close {
    border: none; background: transparent; font-size: 22px; line-height: 1;
    cursor: pointer; color: var(--color-text-secondary);
    padding: 4px 10px; border-radius: var(--radius-sm);
  }
  .close:hover { background: var(--color-surface-hover); color: var(--color-text-primary); }
  .modal-body { padding: var(--space-4) var(--space-6); }
  .modal-footer {
    display: flex; justify-content: flex-end;
    padding: var(--space-3) var(--space-6);
    border-top: 1px solid var(--color-border);
  }
  .checkbox-row {
    display: grid;
    grid-template-columns: auto 1fr;
    align-items: start;
    gap: var(--space-3);
    padding: var(--space-3);
    border: 1px solid var(--color-border);
    border-radius: var(--radius-md);
    cursor: pointer;
  }
  .checkbox-row span { display: grid; gap: 2px; }
  .checkbox-row .muted { font-size: 12px; }
</style>
