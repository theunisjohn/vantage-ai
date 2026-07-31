<script lang="ts">
  import { onMount } from 'svelte';
  import { formatBytes, relativeTime } from '$lib/components/consumer/chat.svelte';
  import {
    ARTIFACT_SOURCE_LABELS,
    type ArtifactDto,
    type Artifacts
  } from '$lib/components/consumer/artifacts.svelte';

  let { artifacts }: { artifacts: Artifacts } = $props();

  onMount(() => {
    void artifacts.refresh();
  });

  function extOf(a: ArtifactDto): string {
    const ext = a.filename.includes('.') ? (a.filename.split('.').pop() ?? '') : '';
    return (ext && ext.length <= 5 ? ext : 'file').toUpperCase();
  }
</script>

<div class="af">
  {#if artifacts.error}
    <p class="af-error" role="alert">{artifacts.error}</p>
  {/if}
  {#if artifacts.items.length === 0}
    {#if artifacts.loading}
      <p class="af-hint">Loading artifacts…</p>
    {:else if !artifacts.error}
      <p class="af-hint">Tool results and extracted attachments land here as files.</p>
    {/if}
  {:else}
    <div class="af-grid">
      {#each artifacts.items as a (a.id)}
        <div
          class="af-tile"
          class:busy={artifacts.downloadingId === a.id || artifacts.deletingId === a.id}
          role="button"
          tabindex="0"
          title="Double-click to download {a.filename}"
          ondblclick={() => artifacts.download(a)}
          onkeydown={(e) => {
            if (e.key === 'Enter') void artifacts.download(a);
          }}
        >
          <span class="af-top">
            <span class="af-ext">{extOf(a)}</span>
            <button
              type="button"
              class="af-delete"
              aria-label="Delete {a.filename}"
              title="Delete {a.filename}"
              disabled={artifacts.deletingId !== null}
              onclick={(e) => {
                e.stopPropagation();
                if (confirm(`Delete '${a.filename}'? This cannot be undone.`)) {
                  void artifacts.remove(a);
                }
              }}
              ondblclick={(e) => e.stopPropagation()}
              onkeydown={(e) => e.stopPropagation()}
            >
              <svg width="10" height="10" viewBox="0 0 24 24" fill="none" aria-hidden="true">
                <path d="M6 6l12 12M18 6 6 18" stroke="currentColor" stroke-width="3" stroke-linecap="round" />
              </svg>
            </button>
          </span>
          <span class="af-name">{a.filename}</span>
          <span class="af-meta">{ARTIFACT_SOURCE_LABELS[a.source] ?? a.source}</span>
          <span class="af-meta">{formatBytes(a.size_bytes)} · {relativeTime(a.created_at)}</span>
        </div>
      {/each}
    </div>
  {/if}
</div>

<style>
  /* Themed through the same --tb-* custom properties the toy-box panel
     inherits from each hosting shell; fallbacks keep it presentable. */
  .af {
    display: grid;
    gap: 8px;
    /* The hosting lanes are scrollable flex columns; never shrink-to-fit,
       or the tiles overflow the box and slide under the lane's footer. */
    flex-shrink: 0;
  }
  .af-hint {
    margin: 0;
    font-size: 12px;
    color: var(--tb-muted, #77777f);
  }
  .af-error {
    margin: 0;
    font-size: 12px;
    color: var(--tb-danger, #dc2626);
  }
  .af-grid {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 8px;
    align-content: start;
  }
  .af-tile {
    display: grid;
    gap: 3px;
    min-width: 0;
    padding: 9px 10px;
    background: transparent;
    border: var(--tb-border-width, 1px) solid var(--tb-border, #d9d9de);
    border-radius: var(--tb-radius-sm, 8px);
    color: var(--tb-ink, #1c1c1c);
    font-family: var(--tb-font, inherit);
    text-align: left;
    cursor: pointer;
    user-select: none;
  }
  .af-tile:hover {
    border-color: var(--tb-accent, #6366f1);
  }
  .af-tile.busy {
    opacity: 0.55;
    cursor: progress;
  }
  .af-top {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 6px;
  }
  .af-delete {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 18px;
    height: 18px;
    padding: 0;
    border: none;
    border-radius: 999px;
    background: transparent;
    color: var(--tb-muted, #77777f);
    cursor: pointer;
    flex: 0 0 auto;
  }
  .af-delete:hover:not(:disabled) {
    color: var(--tb-danger, #dc2626);
    background: color-mix(in srgb, var(--tb-danger, #dc2626) 12%, transparent);
  }
  .af-delete:disabled {
    opacity: 0.4;
    cursor: default;
  }
  .af-ext {
    justify-self: start;
    padding: 1px 7px;
    border-radius: 999px;
    background: color-mix(in srgb, var(--tb-accent, #6366f1) 14%, transparent);
    color: var(--tb-accent, #6366f1);
    font-size: 9.5px;
    font-weight: 700;
    letter-spacing: 0.08em;
  }
  .af-name {
    font-size: 12px;
    font-weight: 600;
    line-height: 1.3;
    word-break: break-all;
    display: -webkit-box;
    -webkit-line-clamp: 2;
    line-clamp: 2;
    -webkit-box-orient: vertical;
    overflow: hidden;
  }
  .af-meta {
    font-size: 10.5px;
    color: var(--tb-muted, #77777f);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
</style>
