<script lang="ts">
  import { resolveLlmProviderIcon } from '$lib/llmproviders/icons';
  import type { LlmProviderCatalogueEntry } from '$lib/types/llmprovider';

  type Props = {
    catalogue: LlmProviderCatalogueEntry[];
    value: string;
    onSelect: (key: string) => void;
  };

  let { catalogue, value, onSelect }: Props = $props();

  let open = $state(false);
  let rootEl: HTMLDivElement | undefined = $state();

  const selected = $derived(catalogue.find((entry) => entry.key === value));

  function handleSelect(key: string) {
    onSelect(key);
    open = false;
  }

  function handleDocumentClick(event: MouseEvent) {
    if (!rootEl) return;
    if (event.target instanceof Node && !rootEl.contains(event.target)) {
      open = false;
    }
  }

  function handleDocumentKey(event: KeyboardEvent) {
    if (event.key === 'Escape') open = false;
  }

  $effect(() => {
    if (!open) return;
    document.addEventListener('mousedown', handleDocumentClick);
    document.addEventListener('keydown', handleDocumentKey);
    return () => {
      document.removeEventListener('mousedown', handleDocumentClick);
      document.removeEventListener('keydown', handleDocumentKey);
    };
  });
</script>

<div class="dropdown" bind:this={rootEl}>
  <button
    class="dropdown-trigger"
    type="button"
    aria-haspopup="listbox"
    aria-expanded={open}
    onclick={() => (open = !open)}
  >
    {#if selected}
      {@const iconSrc = resolveLlmProviderIcon(selected)}
      {#if iconSrc}
        <img class="dropdown-icon" src={iconSrc} alt="" />
      {:else}
        <span class="dropdown-icon-placeholder" aria-hidden="true"></span>
      {/if}
      <span class="dropdown-label">
        <strong>{selected.label}</strong>
        {#if selected.description}
          <span class="muted">{selected.description}</span>
        {/if}
      </span>
    {:else}
      <span class="muted">Select a provider…</span>
    {/if}
    <svg
      class="dropdown-chevron"
      class:open
      width="16"
      height="16"
      viewBox="0 0 24 24"
      fill="none"
      aria-hidden="true"
    >
      <path d="M7 10l5 5 5-5" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" />
    </svg>
  </button>

  {#if open}
    <ul class="dropdown-menu" role="listbox">
      {#each catalogue as entry (entry.key)}
        {@const iconSrc = resolveLlmProviderIcon(entry)}
        <li>
          <button
            class="dropdown-option"
            class:active={entry.key === value}
            type="button"
            role="option"
            aria-selected={entry.key === value}
            onclick={() => handleSelect(entry.key)}
          >
            {#if iconSrc}
              <img class="dropdown-icon" src={iconSrc} alt="" />
            {:else}
              <span class="dropdown-icon-placeholder" aria-hidden="true"></span>
            {/if}
            <span class="dropdown-label">
              <strong>{entry.label}</strong>
              {#if entry.description}
                <span class="muted">{entry.description}</span>
              {/if}
            </span>
            {#if entry.key === value}
              <svg width="16" height="16" viewBox="0 0 24 24" fill="none" aria-hidden="true">
                <path
                  d="M5 12l4 4 10-10"
                  stroke="currentColor"
                  stroke-width="2"
                  stroke-linecap="round"
                  stroke-linejoin="round"
                />
              </svg>
            {/if}
          </button>
        </li>
      {/each}
    </ul>
  {/if}
</div>

<style>
  .dropdown {
    position: relative;
    width: 100%;
  }

  .dropdown-trigger,
  .dropdown-option {
    display: flex;
    align-items: center;
    gap: var(--space-3);
    width: 100%;
    padding: var(--space-3) var(--space-4);
    background: var(--color-surface);
    border: 1px solid var(--color-border);
    border-radius: var(--radius-md);
    cursor: pointer;
    text-align: left;
    color: var(--color-text-primary);
  }

  .dropdown-trigger {
    min-height: 56px;
  }

  .dropdown-trigger:hover {
    background: var(--color-surface-alt);
  }

  .dropdown-icon {
    width: 28px;
    height: 28px;
    border-radius: var(--radius-sm);
    object-fit: contain;
    flex-shrink: 0;
  }

  .dropdown-icon-placeholder {
    width: 28px;
    height: 28px;
    border-radius: var(--radius-sm);
    background: var(--color-surface-alt);
    flex-shrink: 0;
  }

  /* Dark mode: dark/monochrome provider logos wash out on the dark surface —
     sit them on a white "logo chip". box-sizing keeps the 28px box. */
  :global(:root[data-mode='dark']) .dropdown-icon {
    background: #ffffff;
    padding: 3px;
    box-sizing: border-box;
    box-shadow: 0 0 0 1px var(--color-border);
  }

  .dropdown-label {
    display: flex;
    flex-direction: column;
    gap: 2px;
    line-height: 1.2;
    flex: 1;
    min-width: 0;
  }

  .dropdown-label strong {
    font-size: 14px;
    font-weight: 600;
  }

  .dropdown-label .muted {
    font-size: 12px;
    color: var(--color-text-secondary);
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .dropdown-chevron {
    color: var(--color-text-secondary);
    transition: transform 0.15s ease;
    flex-shrink: 0;
  }

  .dropdown-chevron.open {
    transform: rotate(180deg);
  }

  .dropdown-menu {
    position: absolute;
    top: calc(100% + 4px);
    left: 0;
    right: 0;
    z-index: 20;
    list-style: none;
    margin: 0;
    padding: var(--space-1);
    background: var(--color-surface);
    border: 1px solid var(--color-border);
    border-radius: var(--radius-md);
    box-shadow: var(--shadow-card);
    max-height: 320px;
    overflow-y: auto;
  }

  .dropdown-menu li {
    list-style: none;
  }

  .dropdown-option {
    border: none;
    border-radius: var(--radius-sm);
    background: transparent;
    padding: var(--space-2) var(--space-3);
  }

  .dropdown-option:hover,
  .dropdown-option:focus-visible {
    background: var(--color-surface-hover);
  }

  .dropdown-option.active {
    background: var(--color-accent-soft);
    color: var(--color-accent);
  }

  .dropdown-option.active strong,
  .dropdown-option.active .muted {
    color: inherit;
  }
</style>
