<script lang="ts">
  type Props = {
    open: boolean;
    /** Comma-separated entity types text. */
    value: string;
    /** Comma-separated relation types text. Backend reads
     *  ``ingestion_config.relation_types`` for the graph extractor; default
     *  to ``''`` so the backend's ``settings.graph_relation_types`` fallback
     *  still applies when the operator hasn't set anything. */
    relationValue?: string;
    onClose: () => void;
    onChange: (next: string) => void;
    onRelationChange?: (next: string) => void;
  };

  let {
    open,
    value,
    relationValue = '',
    onClose,
    onChange,
    onRelationChange
  }: Props = $props();
  let local = $state<string>('');
  let localRelations = $state<string>('');
  $effect(() => {
    local = value;
  });
  $effect(() => {
    localRelations = relationValue;
  });
</script>

{#if open}
  <div class="modal-backdrop" role="presentation" onclick={onClose} onkeydown={(e) => {
    if (e.key === 'Escape') onClose();
  }}>
    <div class="modal" role="dialog" tabindex="-1" aria-modal="true" aria-label="Semantic" onclick={(e) => e.stopPropagation()} onkeydown={(e) => e.stopPropagation()}>
      <header class="modal-header">
        <h2>Semantics</h2>
        <button class="close" type="button" aria-label="Close" onclick={onClose}>×</button>
      </header>
      <div class="modal-body stack-3">
        <label class="field-block">
          <span class="field-label">Entity types</span>
          <textarea
            class="textarea"
            rows="4"
            placeholder='"Person", "Organization", "Policy", "Product"'
            value={local}
            oninput={(e) => {
              local = (e.currentTarget as HTMLTextAreaElement).value;
              onChange(local);
            }}
          ></textarea>
          <span class="muted">
            Comma-separated list of entity labels the graph extractor should look for.
          </span>
        </label>

        <label class="field-block">
          <span class="field-label">Relation types</span>
          <textarea
            class="textarea"
            rows="4"
            placeholder='"works_for", "located_in", "subsidiary_of", "produces"'
            value={localRelations}
            oninput={(e) => {
              localRelations = (e.currentTarget as HTMLTextAreaElement).value;
              onRelationChange?.(localRelations);
            }}
          ></textarea>
          <span class="muted">
            Comma-separated list of predicate labels the extractor may emit between
            entities. Leave blank to fall back to the server's
            <code>settings.graph_relation_types</code> default.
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
    width: min(560px, 100%);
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
  .textarea {
    border: 1px solid var(--color-border);
    border-radius: var(--radius-sm);
    padding: 8px 10px;
    font: inherit;
    background: var(--color-surface);
    color: var(--color-text-primary);
  }
</style>
