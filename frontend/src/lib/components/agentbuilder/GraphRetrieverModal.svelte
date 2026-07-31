<script lang="ts">
  export type GraphRetrieverConfig = {
    lookup_limit: number;
    docs_limit: number;
    max_names: number;
    /** Stored as a list on the backend (retrieval.graph.query_ner_entity_types).
     *  Edited in the UI as a comma-separated string. */
    query_ner_entity_types: string[];
  };

  type Props = {
    open: boolean;
    config: GraphRetrieverConfig;
    onClose: () => void;
    onChange: (next: GraphRetrieverConfig) => void;
  };

  let { open, config, onClose, onChange }: Props = $props();

  let local = $state<GraphRetrieverConfig>({
    lookup_limit: 3,
    docs_limit: 5,
    max_names: 5,
    query_ner_entity_types: []
  });

  let entityTypesText = $state('');

  // Sync local state from the incoming config only when the modal opens.
  // Re-syncing on every config change would clobber in-progress typing —
  // the parent feeds our own onChange output straight back in as `config`,
  // so a naive $effect on `config` overwrites entityTypesText mid-keystroke
  // (e.g. typing "PERSON," would round-trip through split/join and wipe the
  // trailing comma before the user can type the next type).
  let wasOpen = $state(false);
  $effect(() => {
    if (open && !wasOpen) {
      local = { ...config };
      entityTypesText = (config.query_ner_entity_types ?? []).join(', ');
    }
    wasOpen = open;
  });

  function patchNumber(key: 'lookup_limit' | 'docs_limit' | 'max_names', raw: string) {
    const v = Number(raw);
    const next = Number.isFinite(v) && v >= 1 ? Math.floor(v) : 1;
    local = { ...local, [key]: next };
    onChange(local);
  }

  function patchEntityTypes(raw: string) {
    entityTypesText = raw;
    const types = raw
      .split(',')
      .map((s) => s.trim())
      .filter((s) => s.length > 0);
    local = { ...local, query_ner_entity_types: types };
    onChange(local);
  }
</script>

{#if open}
  <div class="modal-backdrop">
    <div
      class="modal"
      role="dialog"
      aria-modal="true"
      aria-label="Graph retriever configuration"
    >
      <header class="modal-header">
        <h2>Graph retriever configuration</h2>
        <button class="close" type="button" aria-label="Close" onclick={onClose}>×</button>
      </header>

      <div class="modal-body stack-4">
        <label class="field-block">
          <span class="field-label">Lookup limit</span>
          <input
            class="field"
            type="number"
            min="1"
            step="1"
            value={local.lookup_limit}
            oninput={(e) =>
              patchNumber('lookup_limit', (e.currentTarget as HTMLInputElement).value)}
          />
          <span class="muted">
            Maximum entities returned by the entity-lookup tool / direct-query expansion.
          </span>
        </label>

        <label class="field-block">
          <span class="field-label">Docs limit</span>
          <input
            class="field"
            type="number"
            min="1"
            step="1"
            value={local.docs_limit}
            oninput={(e) =>
              patchNumber('docs_limit', (e.currentTarget as HTMLInputElement).value)}
          />
          <span class="muted">
            Maximum documents returned per entity when fetching related documents.
          </span>
        </label>

        <label class="field-block">
          <span class="field-label">Max names</span>
          <input
            class="field"
            type="number"
            min="1"
            step="1"
            value={local.max_names}
            oninput={(e) =>
              patchNumber('max_names', (e.currentTarget as HTMLInputElement).value)}
          />
          <span class="muted">
            On the workflow path, how many extracted entity names to expand into graph lookups.
          </span>
        </label>

        <label class="field-block">
          <span class="field-label">Query NER entity types</span>
          <input
            class="field"
            type="text"
            placeholder="PERSON, ORGANIZATION, PRODUCT, LOCATION"
            value={entityTypesText}
            oninput={(e) =>
              patchEntityTypes((e.currentTarget as HTMLInputElement).value)}
          />
          <span class="muted">
            Comma-separated list of entity types the query NER pass should extract. Leave blank to
            use the default set.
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
