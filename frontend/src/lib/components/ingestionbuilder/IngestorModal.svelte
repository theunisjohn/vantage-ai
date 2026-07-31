<script lang="ts">
  import CollectionsModal from '$lib/components/collections/CollectionsModal.svelte';
  import type {
    DocumentCollection,
    IngestionKind
  } from '$lib/types/dataconnector';

  /** All per-pipeline props the Pipeline cog edits. Type is folded in here
   *  alongside the four "generic" props (display name, shared docs,
   *  classification, collection). The Pipeline node owns them entirely;
   *  no shared Ingestion-anchor drawer.
   *
   *  ``cleanText`` toggles the prepare-time text cleaner (boilerplate
   *  stripping, whitespace normalisation, control-char removal). Only
   *  meaningful for ``kind in {rag, graph}`` — tabular has its own
   *  non-text path and ignores it. */
  export type PipelineProps = {
    kind: IngestionKind;
    name: string;
    sharedDocs: boolean;
    classification: string;
    collectionId: string;
    cleanText: boolean;
  };

  type Props = {
    open: boolean;
    value: PipelineProps;
    collections: DocumentCollection[];
    /** True for an existing ingestion: kind is immutable on the backend,
     *  so the dropdown is disabled. */
    locked: boolean;
    /** When false (tabular), the clean-text toggle is hidden — tabular has a
     *  non-text path. Collection + classification are always shown now (they
     *  apply to every kind). */
    showRuntimeFields: boolean;
    onClose: () => void;
    onChange: (next: PipelineProps) => void;
    /** Invoked after the user creates/renames/deletes a collection from the
     *  embedded manager. Parent should re-fetch `collections` so the
     *  dropdown reflects the change. */
    onCollectionsChanged?: () => void;
  };

  let {
    open,
    value,
    collections,
    locked,
    showRuntimeFields,
    onClose,
    onChange,
    onCollectionsChanged
  }: Props = $props();

  let collectionsModalOpen = $state(false);

  let local = $state<PipelineProps>({
    kind: 'rag',
    name: '',
    sharedDocs: false,
    classification: 'UNCLASSIFIED',
    collectionId: '',
    cleanText: true
  });
  $effect(() => {
    local = { ...value };
  });

  const classifications = [
    'UNCLASSIFIED',
    'INTERNAL',
    'CONFIDENTIAL',
    'SECRET',
    'TOP_SECRET'
  ];

  function patch<K extends keyof PipelineProps>(key: K, v: PipelineProps[K]) {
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
      aria-label="Pipeline"
      onclick={(e) => e.stopPropagation()}
      onkeydown={(e) => e.stopPropagation()}
    >
      <header class="modal-header">
        <h2>Pipeline</h2>
        <button class="close" type="button" aria-label="Close" onclick={onClose}>×</button>
      </header>
      <div class="modal-body stack-3">
        <label class="field-block">
          <span class="field-label">Type</span>
          <select
            class="field"
            disabled={locked}
            value={local.kind}
            onchange={(e) =>
              patch('kind', (e.currentTarget as HTMLSelectElement).value as IngestionKind)}
          >
            <option value="rag">rag</option>
            <option value="graph">graph</option>
            <option value="tabular">tabular</option>
          </select>
          {#if locked}
            <span class="muted">
              Kind is fixed for an existing pipeline. Delete and recreate to change it.
            </span>
          {:else}
            <span class="muted">
              Determines which sub-component (chunker / semantic / table mapper)
              can wire into this pipeline.
            </span>
          {/if}
        </label>

        <label class="field-block">
          <span class="field-label">Display name</span>
          <input
            class="field"
            type="text"
            placeholder="e.g. Finance reports — RAG"
            value={local.name}
            oninput={(e) => patch('name', (e.currentTarget as HTMLInputElement).value)}
          />
        </label>

        <label class="checkbox-row">
          <input
            type="checkbox"
            checked={local.sharedDocs}
            onchange={(e) => patch('sharedDocs', (e.currentTarget as HTMLInputElement).checked)}
          />
          <span>
            <strong>Share prepared docs</strong>
            <span class="muted">
              When two pipelines exist on this data source (e.g. rag + graph),
              they reuse each other's prepared documents instead of fetching
              twice. Peer pipelines must agree on this value.
            </span>
          </span>
        </label>

        {#if showRuntimeFields}
          <label class="checkbox-row">
            <input
              type="checkbox"
              checked={local.cleanText}
              onchange={(e) => patch('cleanText', (e.currentTarget as HTMLInputElement).checked)}
            />
            <span>
              <strong>Clean text</strong>
              <span class="muted">
                Strip boilerplate, normalise whitespace, drop control chars
                during prepare. Recommended for most text sources. Ignored
                for tabular pipelines.
              </span>
            </span>
          </label>
        {/if}

        <!-- Governance: collection + classification apply to every kind,
             including tabular (its typed nodes/edges carry collection_id). -->
        <label class="field-block">
          <span class="field-label">Document classification</span>
          <select
            class="field"
            value={local.classification}
            onchange={(e) =>
              patch('classification', (e.currentTarget as HTMLSelectElement).value)}
          >
            {#each classifications as c (c)}
              <option value={c}>{c.replaceAll('_', ' ')}</option>
            {/each}
          </select>
        </label>

        <div class="field-block">
          <div class="field-row">
            <span class="field-label">Collection</span>
            <button
              class="link-button"
              type="button"
              onclick={() => (collectionsModalOpen = true)}
            >
              Manage…
            </button>
          </div>
          <select
            class="field"
            value={local.collectionId}
            onchange={(e) =>
              patch('collectionId', (e.currentTarget as HTMLSelectElement).value)}
          >
            <option value="">— select —</option>
            {#each collections as c (c.id)}
              <option value={c.id}>{c.name}</option>
            {/each}
          </select>
        </div>
      </div>
      <footer class="modal-footer">
        <button class="primary-button accent" type="button" onclick={onClose}>Done</button>
      </footer>
    </div>
  </div>

  <CollectionsModal
    open={collectionsModalOpen}
    onClose={() => (collectionsModalOpen = false)}
    onChanged={() => onCollectionsChanged?.()}
  />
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
    width: min(520px, 100%);
    max-height: 86vh;
    overflow: hidden;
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
  .modal-body { padding: var(--space-4) var(--space-6); overflow-y: auto; }
  .modal-footer {
    display: flex; justify-content: flex-end;
    padding: var(--space-3) var(--space-6);
    border-top: 1px solid var(--color-border);
  }
  .field-block { display: grid; gap: 6px; }
  .field-label { font-size: 13px; font-weight: 600; }
  .field-row {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: var(--space-2);
  }
  .link-button {
    border: none;
    background: transparent;
    color: var(--color-accent);
    font-size: 12px;
    font-weight: 600;
    padding: 2px 4px;
    cursor: pointer;
  }
  .link-button:hover { text-decoration: underline; }
  .checkbox-row {
    display: grid;
    grid-template-columns: auto 1fr;
    align-items: start;
    gap: var(--space-2);
    padding: var(--space-3);
    border: 1px solid var(--color-border);
    border-radius: var(--radius-md);
  }
  .checkbox-row span { display: grid; gap: 2px; }
  .checkbox-row .muted { font-size: 12px; }
</style>
