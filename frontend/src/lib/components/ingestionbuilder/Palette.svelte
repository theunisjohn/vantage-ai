<script lang="ts">
  import type { PipelineNodeType } from '$lib/types/ingestionbuilder';

  /** Item shape: the canvas dispatches `onAdd(type, variant)` so the same
   *  base type can produce different node variants (e.g. ingestor:rag vs
   *  ingestor:graph) without duplicating the click handler. */
  type Props = {
    onAdd: (type: PipelineNodeType) => void;
    /** When set, the palette greys out entries that don't apply for the
     *  current ingestor kind so the user doesn't drop an irrelevant
     *  component. Drives Chunker/Semantic/TableMapper visibility. */
    activeKind: 'rag' | 'graph' | 'tabular' | null;
  };

  let { onAdd, activeKind }: Props = $props();

  type PaletteItem = {
    type: PipelineNodeType;
    label: string;
    description: string;
    /** When kind-scoped, the palette dims/disables the entry when the
     *  active ingestor kind doesn't include this string. */
    kinds: ('rag' | 'graph' | 'tabular')[] | null;
  };

  const items: PaletteItem[] = [
    /* { type: 'datasource',  label: 'Data source',  description: 'The data the pipeline ingests',     kinds: null }, */
    { type: 'pipeline',    label: 'Pipeline',     description: 'Type: rag · graph · tabular',       kinds: null },
    { type: 'policy',      label: 'Policy',       description: 'Skip vs reingest behaviour',        kinds: null },
    { type: 'provider',    label: 'Provider',     description: 'Type: llm · embedding',             kinds: null },
    { type: 'chunker',     label: 'Chunker',      description: 'How RAG splits text',               kinds: ['rag'] },
    { type: 'semantic',    label: 'Semantic',     description: 'Graph entity types',                kinds: ['graph'] },
    { type: 'table_mapper',label: 'Table Mapper', description: 'Map tabular to nodes',                 kinds: ['tabular'] }
  ];

  function isApplicable(item: PaletteItem): boolean {
    if (!item.kinds) return true;
    if (activeKind === null) return true;
    return item.kinds.includes(activeKind);
  }

  function handleDragStart(event: DragEvent, item: PaletteItem) {
    if (!event.dataTransfer) return;
    event.dataTransfer.effectAllowed = 'copy';
    event.dataTransfer.setData(
      'application/x-pipeline-node',
      JSON.stringify({ type: item.type })
    );
  }
</script>

<aside class="palette">
  <p class="palette-title">Components</p>
  <ul class="palette-list">
    {#each items as item (item.type)}
      {@const applicable = isApplicable(item)}
      <li>
        <button
          class="palette-item"
          type="button"
          draggable={applicable ? 'true' : 'false'}
          disabled={!applicable}
          ondragstart={(e) => handleDragStart(e, item)}
          onclick={() => onAdd(item.type)}
          data-type={item.type}
          title={applicable ? '' : `Only available for ${(item.kinds ?? []).join(', ')} ingestors.`}
        >
          <span class="palette-dot" data-type={item.type} aria-hidden="true"></span>
          <span class="palette-text">
            <strong>{item.label}</strong>
            <span class="muted">{item.description}</span>
          </span>
        </button>
      </li>
    {/each}
  </ul>
  <p class="palette-hint muted">Drag or click to add a component to the canvas.</p>
</aside>

<style>
  .palette {
    display: grid;
    gap: var(--space-3);
    padding: var(--space-3);
    border: 1px solid var(--color-border);
    border-radius: var(--radius-md);
    background: var(--color-surface);
    align-content: start;
    min-height: 0;
    overflow-y: auto;
  }

  .palette-title {
    margin: 0;
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 0.06em;
    text-transform: uppercase;
    color: var(--color-text-secondary);
  }

  .palette-list {
    list-style: none;
    margin: 0;
    padding: 0;
    display: grid;
    gap: 6px;
  }

  .palette-item {
    display: grid;
    grid-template-columns: auto 1fr;
    align-items: center;
    gap: var(--space-2);
    width: 100%;
    /* Compact padding so labels fit the 30%-narrower column. */
    padding: 8px 10px;
    border: 1px solid var(--color-border);
    border-radius: var(--radius-md);
    background: var(--color-surface);
    color: var(--color-text-primary);
    cursor: grab;
    font: inherit;
    text-align: left;
  }

  .palette-item:hover:not(:disabled) {
    background: var(--color-surface-hover);
  }

  .palette-item:active:not(:disabled) {
    cursor: grabbing;
  }

  .palette-item:disabled {
    cursor: not-allowed;
    opacity: 0.45;
  }

  .palette-dot {
    width: 10px;
    height: 10px;
    border-radius: var(--radius-pill);
    background: var(--color-text-secondary);
  }

  .palette-dot[data-type='datasource']  { background: #3b82f6; }
  .palette-dot[data-type='pipeline']    { background: #ec4899; }
  .palette-dot[data-type='policy']      { background: #f59e0b; }
  .palette-dot[data-type='provider']    { background: #10b981; }
  /* Sub-component variants (chunker / semantic / table mapper) share a
     single colour — only one is valid per pipeline kind. */
  .palette-dot[data-type='chunker']     { background: #06b6d4; }
  .palette-dot[data-type='semantic']    { background: #06b6d4; }
  .palette-dot[data-type='table_mapper']{ background: #06b6d4; }

  .palette-text {
    display: grid;
    gap: 2px;
    min-width: 0;
  }

  .palette-text strong {
    font-size: 12px;
  }

  .palette-text .muted {
    font-size: 10px;
    line-height: 1.3;
  }

  .palette-hint {
    margin: 0;
    font-size: 11px;
  }
</style>
