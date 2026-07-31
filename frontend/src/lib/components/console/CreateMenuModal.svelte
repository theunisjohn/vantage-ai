<script lang="ts">
  type Props = {
    open: boolean;
    onClose: () => void;
  };

  let { open, onClose }: Props = $props();

  let dialogEl: HTMLDivElement | undefined = $state();

  type CreateOption = {
    key: string;
    label: string;
    description: string;
    href: string;
  };

  /* Skills and experiments have no dedicated /new route — creation lives
     inline on their pages, so those options land there. */
  const options: CreateOption[] = [
    {
      key: 'connector',
      label: 'Data connector',
      description: 'Connect a storage or SaaS system',
      href: '/dataconnectors/new'
    },
    {
      key: 'source',
      label: 'Data source',
      description: 'Register content from a connector',
      href: '/datasources/new'
    },
    {
      key: 'pipeline',
      label: 'Pipeline',
      description: 'Schedule ingestion for a data source',
      href: '/pipelines/new'
    },
    {
      key: 'skill',
      label: 'Skill',
      description: 'Add a callable skill for agents',
      href: '/agentskills'
    },
    {
      key: 'agent',
      label: 'Agent',
      description: 'Build a new agent workspace',
      href: '/agentbuilder/new'
    },
    {
      key: 'experiment',
      label: 'Experiment',
      description: 'Compare config variants on an eval set',
      href: '/experiments/sweeps'
    }
  ];

  function handleBackdropClick(event: MouseEvent) {
    if (event.target === event.currentTarget) onClose();
  }

  function handleKeydown(event: KeyboardEvent) {
    if (event.key === 'Escape') onClose();
  }

  $effect(() => {
    if (!open) return;
    document.addEventListener('keydown', handleKeydown);
    dialogEl?.focus();
    return () => document.removeEventListener('keydown', handleKeydown);
  });
</script>

{#snippet optionIcon(key: string)}
  <svg width="20" height="20" viewBox="0 0 24 24" fill="none" aria-hidden="true">
    {#if key === 'connector'}
      <path d="M9 7V3M15 7V3" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" />
      <path d="M6 7h12v4a6 6 0 0 1-6 6v0a6 6 0 0 1-6-6V7Z" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round" />
      <path d="M12 17v4" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" />
    {:else if key === 'source'}
      <ellipse cx="12" cy="5.5" rx="7" ry="2.5" stroke="currentColor" stroke-width="1.6" />
      <path d="M5 5.5v13c0 1.4 3.1 2.5 7 2.5s7-1.1 7-2.5v-13" stroke="currentColor" stroke-width="1.6" />
      <path d="M5 12c0 1.4 3.1 2.5 7 2.5s7-1.1 7-2.5" stroke="currentColor" stroke-width="1.6" />
    {:else if key === 'pipeline'}
      <circle cx="6" cy="6" r="2.4" stroke="currentColor" stroke-width="1.6" />
      <circle cx="18" cy="18" r="2.4" stroke="currentColor" stroke-width="1.6" />
      <path d="M8 6h6a4 4 0 0 1 4 4v6" stroke="currentColor" stroke-width="1.6" />
    {:else if key === 'skill'}
      <path d="M13 2 5 13h5l-1 9 8-11h-5l1-9Z" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round" />
    {:else if key === 'agent'}
      <rect x="5" y="8" width="14" height="11" rx="3" stroke="currentColor" stroke-width="1.6" />
      <path d="M12 8V4M9 4h6" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" />
      <circle cx="9.5" cy="13.5" r="1" fill="currentColor" />
      <circle cx="14.5" cy="13.5" r="1" fill="currentColor" />
    {:else if key === 'experiment'}
      <path d="M4 19V5m5 14V9m5 10V7m5 12V11" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" />
    {/if}
  </svg>
{/snippet}

{#if open}
  <div
    class="backdrop"
    role="presentation"
    onclick={handleBackdropClick}
    onkeydown={(e) => {
      if (e.key === 'Escape') onClose();
    }}
  >
    <div
      class="modal"
      role="dialog"
      aria-modal="true"
      aria-labelledby="create-modal-title"
      tabindex="-1"
      bind:this={dialogEl}
    >
      <header class="modal-header">
        <h2 id="create-modal-title">Create</h2>
        <button class="close-button" type="button" aria-label="Close" onclick={onClose}>
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" aria-hidden="true">
            <path
              d="M6 6l12 12M18 6 6 18"
              stroke="currentColor"
              stroke-width="1.5"
              stroke-linecap="round"
            />
          </svg>
        </button>
      </header>

      <nav class="option-grid" aria-label="Create options">
        {#each options as option (option.key)}
          <a class="option" href={option.href} onclick={onClose}>
            <span class="option-icon" aria-hidden="true">
              {@render optionIcon(option.key)}
            </span>
            <span class="option-text">
              <strong>{option.label}</strong>
              <span class="option-desc">{option.description}</span>
            </span>
          </a>
        {/each}
      </nav>
    </div>
  </div>
{/if}

<style>
  .backdrop {
    position: fixed;
    inset: 0;
    background: rgba(8, 10, 14, 0.55);
    display: grid;
    place-items: center;
    padding: var(--space-4);
    z-index: 70;
  }

  .modal {
    width: min(560px, 100%);
    background: var(--color-surface);
    border: 1px solid var(--color-border);
    border-radius: var(--radius-lg);
    box-shadow: 0 24px 64px rgba(0, 0, 0, 0.35);
    outline: none;
  }

  .modal-header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: var(--space-4) var(--space-6);
    border-bottom: 1px solid var(--color-border);
  }

  .modal-header h2 {
    margin: 0;
    font-size: 16px;
    font-weight: 700;
  }

  .close-button {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 32px;
    height: 32px;
    border: none;
    border-radius: var(--radius-pill);
    background: transparent;
    color: var(--color-text-secondary);
    cursor: pointer;
  }

  .close-button:hover {
    background: var(--color-surface-hover);
    color: var(--color-text-primary);
  }

  .option-grid {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: var(--space-3);
    padding: var(--space-6);
  }

  .option {
    display: flex;
    align-items: flex-start;
    gap: var(--space-3);
    padding: var(--space-3);
    border: 1px solid var(--color-border);
    border-radius: var(--radius-md);
    background: var(--color-surface);
    color: var(--color-text-primary);
    text-decoration: none;
    transition: border-color 120ms ease, background 120ms ease;
  }

  .option:hover {
    border-color: color-mix(in srgb, var(--color-accent) 55%, var(--color-border));
    background: var(--color-surface-hover);
  }

  .option:focus-visible {
    outline: 2px solid var(--color-accent);
    outline-offset: 1px;
  }

  .option-icon {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 36px;
    height: 36px;
    flex: none;
    border-radius: var(--radius-md);
    background: var(--color-accent-soft);
    color: var(--color-accent);
  }

  .option-text {
    display: grid;
    gap: 2px;
    min-width: 0;
  }

  .option-text strong {
    font-size: 14px;
    font-weight: 600;
  }

  .option-desc {
    font-size: 12px;
    color: var(--color-text-secondary);
  }

  @media (max-width: 560px) {
    .option-grid {
      grid-template-columns: 1fr;
    }
  }
</style>
