<script lang="ts">
  import type { IngestionPolicy } from '$lib/types/dataconnector';

  type Props = {
    open: boolean;
    value: IngestionPolicy;
    onClose: () => void;
    onChange: (next: IngestionPolicy) => void;
  };

  let { open, value, onClose, onChange }: Props = $props();
  let local = $state<IngestionPolicy>('skip');
  $effect(() => {
    local = value;
  });
  function patch(next: IngestionPolicy) {
    local = next;
    onChange(next);
  }
</script>

{#if open}
  <div class="modal-backdrop" role="presentation" onclick={onClose} onkeydown={(e) => {
    if (e.key === 'Escape') onClose();
  }}>
    <div class="modal" role="dialog" tabindex="-1" aria-modal="true" aria-label="Ingestion policy" onclick={(e) => e.stopPropagation()} onkeydown={(e) => e.stopPropagation()}>
      <header class="modal-header">
        <h2>Ingestion policy</h2>
        <button class="close" type="button" aria-label="Close" onclick={onClose}>×</button>
      </header>
      <div class="modal-body stack-3">
        <label class="radio-row">
          <input
            type="radio"
            name="ingestion_policy"
            value="skip"
            checked={local === 'skip'}
            onchange={() => patch('skip')}
          />
          <span>
            <strong>skip</strong>
            <span class="muted">Leave matched-hash documents alone (default).</span>
          </span>
        </label>
        <label class="radio-row">
          <input
            type="radio"
            name="ingestion_policy"
            value="reingest"
            checked={local === 'reingest'}
            onchange={() => patch('reingest')}
          />
          <span>
            <strong>reingest</strong>
            <span class="muted">Re-process every document on the next run.</span>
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
    width: min(440px, 100%);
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
  .radio-row {
    display: grid;
    grid-template-columns: auto 1fr;
    gap: var(--space-3);
    align-items: start;
    padding: var(--space-3);
    border: 1px solid var(--color-border);
    border-radius: var(--radius-md);
    cursor: pointer;
  }
  .radio-row span { display: grid; gap: 2px; }
  .radio-row .muted { font-size: 12px; }
</style>
