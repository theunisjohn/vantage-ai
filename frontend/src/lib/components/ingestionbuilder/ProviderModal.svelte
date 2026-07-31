<script lang="ts">
  import type { LlmProvider } from '$lib/types/dataconnector';

  type Props = {
    open: boolean;
    /** Current provider kind. The dropdown can be changed by the user
     *  (one Provider node carries one kind; another Provider node can be
     *  dropped for the second kind). */
    variant: 'llm' | 'embedding';
    value: string;
    providers: LlmProvider[];
    onClose: () => void;
    onVariantChange: (next: 'llm' | 'embedding') => void;
    onChange: (next: string) => void;
  };

  let {
    open,
    variant,
    value,
    providers,
    onClose,
    onVariantChange,
    onChange
  }: Props = $props();

  let localVariant = $state<'llm' | 'embedding'>('llm');
  let local = $state<string>('');
  $effect(() => {
    localVariant = variant;
    local = value;
  });

  const candidates = $derived(
    providers.filter((p) =>
      localVariant === 'embedding' ? p.llm_type === 'embedding' : p.llm_type === 'completion'
    )
  );
</script>

{#if open}
  <div class="modal-backdrop" role="presentation" onclick={onClose} onkeydown={(e) => {
    if (e.key === 'Escape') onClose();
  }}>
    <div class="modal" role="dialog" tabindex="-1" aria-modal="true" aria-label="Provider" onclick={(e) => e.stopPropagation()} onkeydown={(e) => e.stopPropagation()}>
      <header class="modal-header">
        <h2>Provider</h2>
        <button class="close" type="button" aria-label="Close" onclick={onClose}>×</button>
      </header>
      <div class="modal-body stack-3">
        <label class="field-block">
          <span class="field-label">Type</span>
          <select
            class="field"
            value={localVariant}
            onchange={(e) => {
              const next = (e.currentTarget as HTMLSelectElement).value as 'llm' | 'embedding';
              localVariant = next;
              // Clear the provider selection when switching kinds — the
              // previous id is invalid for the new candidate list.
              local = '';
              onVariantChange(next);
              onChange('');
            }}
          >
            <option value="llm">llm — completion model</option>
            <option value="embedding">embedding — vector embedder</option>
          </select>
        </label>
        <label class="field-block">
          <span class="field-label">Provider</span>
          <select
            class="field"
            value={local}
            onchange={(e) => {
              const next = (e.currentTarget as HTMLSelectElement).value;
              local = next;
              onChange(next);
            }}
          >
            <option value="">— none —</option>
            {#each candidates as p (p.id)}
              <option value={p.id}>{p.name}</option>
            {/each}
          </select>
          <span class="muted">
            {#if localVariant === 'embedding'}
              Required for RAG; optional for Graph (used during normalization).
            {:else}
              Required for Graph (used to extract entities + assertions).
            {/if}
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
  .field-block { display: grid; gap: 6px; }
  .field-label { font-size: 13px; font-weight: 600; }
</style>
