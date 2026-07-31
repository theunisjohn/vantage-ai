<script lang="ts">
  import type { BuilderNodeType } from '$lib/types/builder';

  type Props = {
    onAdd: (type: BuilderNodeType) => void;
  };

  let { onAdd }: Props = $props();

  const items: { type: BuilderNodeType; label: string; description: string }[] = [
    { type: 'data_source', label: 'Data source', description: 'A source of bytes — bucket, drive, web' },
    { type: 'skill', label: 'Skill', description: 'A capability the agent can call' },
    { type: 'ai_provider', label: 'AI provider', description: 'Completion-capable LLM' },
    { type: 'prompt', label: 'Prompt', description: 'System, preamble or classifier text' },
    { type: 'enhancer', label: 'Enhancer', description: 'Rewrite, expand, HyDE' },
    { type: 'retriever', label: 'Retriever', description: 'rag · graph · tabular' },
    { type: 'reranker', label: 'Reranker', description: 'Reorder retrieved chunks' },
    { type: 'guardrail', label: 'Guardrail', description: 'Policy & safety check' }
  ];

  function handleDragStart(event: DragEvent, type: BuilderNodeType) {
    if (!event.dataTransfer) return;
    event.dataTransfer.effectAllowed = 'copy';
    event.dataTransfer.setData('application/x-builder-node-type', type);
  }
</script>

<aside class="palette">
  <p class="palette-title">Components</p>
  <ul class="palette-list">
    {#each items as item (item.type)}
      <li>
        <button
          class="palette-item"
          type="button"
          draggable="true"
          ondragstart={(e) => handleDragStart(e, item.type)}
          onclick={() => onAdd(item.type)}
          data-type={item.type}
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
    gap: 4px;
  }

  .palette-item {
    display: flex;
    align-items: center;
    gap: var(--space-3);
    width: 100%;
    padding: 8px 10px;
    border: 1px solid var(--color-border);
    border-radius: var(--radius-md);
    background: var(--color-surface);
    color: var(--color-text-primary);
    text-align: left;
    cursor: grab;
    font: inherit;
  }

  .palette-item:hover {
    background: var(--color-surface-hover);
  }

  .palette-item:active {
    cursor: grabbing;
  }

  .palette-dot {
    width: 10px;
    height: 10px;
    border-radius: 50%;
    background: var(--color-text-secondary);
    flex-shrink: 0;
  }

  .palette-dot[data-type='data_source'] { background: #3b82f6; }
  .palette-dot[data-type='skill'] { background: #8b5cf6; }
  .palette-dot[data-type='ai_provider'] { background: #10b981; }
  .palette-dot[data-type='prompt'] { background: #f59e0b; }
  .palette-dot[data-type='retriever'] { background: #ec4899; }
  .palette-dot[data-type='reranker'] { background: #f43f5e; }
  .palette-dot[data-type='enhancer'] { background: #06b6d4; }
  .palette-dot[data-type='guardrail'] { background: #eab308; }

  .palette-text {
    display: grid;
    gap: 1px;
    min-width: 0;
  }

  .palette-text strong {
    font-size: 12px;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .palette-text .muted {
    font-size: 10px;
    color: var(--color-text-secondary);
  }

  .palette-hint {
    margin: 0;
    font-size: 11px;
    line-height: 1.4;
  }
</style>
