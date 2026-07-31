<script lang="ts">
  type Props = {
    name: string;
    value?: string;
    placeholder?: string;
    required?: boolean;
    /** When set (edit mode), browse models via the saved provider's stored
     *  credentials instead of the raw form values — so the secret API key
     *  doesn't need to be re-entered to list models. */
    providerId?: string | null;
    llmType?: string;
  };

  let {
    name,
    value = '',
    placeholder = '',
    required = false,
    providerId = null,
    llmType = 'completion'
  }: Props = $props();

  let inputEl: HTMLInputElement | undefined = $state();
  let rootEl: HTMLDivElement | undefined = $state();
  let open = $state(false);
  let loading = $state(false);
  let error = $state<string | null>(null);
  let models = $state<string[]>([]);
  let current = $state('');

  $effect(() => {
    current = value;
  });

  function gatherLookupBody(): {
    provider: string;
    type: string;
    api_key?: string;
    base_url?: string;
    organization?: string;
    project?: string;
  } | null {
    if (!inputEl) return null;
    const form = inputEl.form;
    if (!form) return null;

    const provider = (form.elements.namedItem('provider') as HTMLInputElement | null)?.value;
    const type =
      (form.elements.namedItem('llm_type') as HTMLInputElement | null)?.value ?? 'completion';
    if (!provider) return null;

    const get = (configKey: string): string | undefined => {
      const el = form.elements.namedItem(`config.${configKey}`) as
        | HTMLInputElement
        | HTMLTextAreaElement
        | null;
      const v = el?.value?.trim();
      return v ? v : undefined;
    };

    return {
      provider,
      type,
      api_key: get('api_key'),
      base_url: get('base_url'),
      organization: get('organization'),
      project: get('project')
    };
  }

  async function fetchModels() {
    // Edit mode: list via the saved provider's stored credentials (no raw
    // API key needed). Create mode: use the live form values.
    const useStored = !!providerId;
    const body = useStored ? null : gatherLookupBody();
    if (!useStored && !body) {
      error = 'Cannot determine provider from the form.';
      return;
    }
    loading = true;
    error = null;
    // Hard client-side timeout so the dropdown never spins forever if the
    // request stalls (proxy/network); 70s > the backend's 60s upstream cap.
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 70_000);
    try {
      const resp = useStored
        ? await fetch(
            `/api/llm/providers/${providerId}/models?type=${encodeURIComponent(llmType)}`,
            { signal: controller.signal }
          )
        : await fetch('/api/llm/models/lookup', {
            method: 'POST',
            headers: { 'content-type': 'application/json' },
            body: JSON.stringify(body),
            signal: controller.signal
          });
      if (!resp.ok) {
        let detail = `Request failed (${resp.status})`;
        try {
          const data = (await resp.json()) as { detail?: string };
          if (data.detail) detail = data.detail;
        } catch {
          // ignore
        }
        throw new Error(detail);
      }
      // De-duplicate: some providers (e.g. Mistral) return the same model id
      // more than once. The keyed {#each (model)} below would otherwise throw
      // an each_key_duplicate error and the list would never render.
      const raw = (await resp.json()) as string[];
      models = [...new Set(raw)];
      if (models.length === 0) {
        error = 'No models returned for this provider.';
      }
    } catch (err) {
      if (err instanceof DOMException && err.name === 'AbortError') {
        error = 'Listing models timed out. Check the base URL and API key, then retry.';
      } else {
        error = err instanceof Error ? err.message : 'Unable to list models.';
      }
      models = [];
    } finally {
      clearTimeout(timer);
      loading = false;
    }
  }

  function toggle() {
    if (!open) {
      open = true;
      if (models.length === 0 && !loading) {
        void fetchModels();
      }
    } else {
      open = false;
    }
  }

  function pick(model: string) {
    current = model;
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

<div class="lookup" bind:this={rootEl}>
  <div class="lookup-row">
    <input
      bind:this={inputEl}
      class="field"
      type="text"
      {name}
      {placeholder}
      {required}
      bind:value={current}
      autocomplete="off"
    />
    <button
      class="lookup-button"
      type="button"
      onclick={toggle}
      aria-haspopup="listbox"
      aria-expanded={open}
      title="Browse available models"
    >
      {#if loading}
        <span class="spinner" aria-hidden="true"></span>
      {:else}
        <svg width="14" height="14" viewBox="0 0 24 24" fill="none" aria-hidden="true">
          <path
            d="M7 10l5 5 5-5"
            stroke="currentColor"
            stroke-width="1.5"
            stroke-linecap="round"
            stroke-linejoin="round"
          />
        </svg>
      {/if}
      <span>Browse</span>
    </button>
  </div>

  {#if open}
    <div class="lookup-menu" role="listbox">
      {#if loading}
        <div class="lookup-status">Loading models…</div>
      {:else if error}
        <div class="lookup-status error"><p>An error occurred while fetching models. Did you enter an API key? <br>{error}</p></div>
        <button class="lookup-retry" type="button" onclick={() => void fetchModels()}>
          Retry
        </button>
      {:else if models.length === 0}
        <div class="lookup-status">No models found.</div>
      {:else}
        <ul class="lookup-list">
          {#each models as model (model)}
            <li>
              <button
                class="lookup-option"
                class:active={model === current}
                type="button"
                role="option"
                aria-selected={model === current}
                onclick={() => pick(model)}
              >
                <span>{model}</span>
                {#if model === current}
                  <svg width="14" height="14" viewBox="0 0 24 24" fill="none" aria-hidden="true">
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
  {/if}
</div>

<style>
  .lookup {
    position: relative;
    width: 100%;
  }

  .lookup-row {
    display: flex;
    gap: var(--space-2);
    align-items: stretch;
  }

  .lookup-row .field {
    flex: 1;
    min-width: 0;
  }

  .lookup-button {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    padding: 0 12px;
    border: 1px solid var(--color-border);
    border-radius: var(--radius-md);
    background: var(--color-surface);
    color: var(--color-text-primary);
    cursor: pointer;
    font-size: 12px;
    font-weight: 600;
    white-space: nowrap;
  }

  .lookup-button:hover {
    background: var(--color-surface-hover);
    border-color: var(--color-text-secondary);
  }

  .lookup-menu {
    position: absolute;
    z-index: 20;
    top: calc(100% + 4px);
    left: 0;
    right: 0;
    background: var(--color-surface);
    border: 1px solid var(--color-border);
    border-radius: var(--radius-md);
    box-shadow: var(--shadow-card);
    max-height: 280px;
    overflow-y: auto;
    padding: var(--space-1);
  }

  .lookup-status {
    padding: var(--space-3) var(--space-3);
    font-size: 12px;
    color: var(--color-text-secondary);
  }

  .lookup-status.error {
    color: var(--color-danger);
  }

  .lookup-retry {
    display: inline-block;
    margin: 0 var(--space-2) var(--space-2);
    padding: 4px 10px;
    border: 1px solid var(--color-border);
    border-radius: var(--radius-md);
    background: var(--color-surface);
    color: var(--color-text-primary);
    cursor: pointer;
    font-size: 12px;
  }

  .lookup-list {
    list-style: none;
    margin: 0;
    padding: 0;
  }

  .lookup-list li {
    list-style: none;
  }

  .lookup-option {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: var(--space-2);
    width: 100%;
    padding: 8px 10px;
    border: none;
    border-radius: var(--radius-sm);
    background: transparent;
    color: var(--color-text-primary);
    cursor: pointer;
    text-align: left;
    font: inherit;
    font-size: 13px;
    font-family: var(--font-mono);
  }

  .lookup-option:hover,
  .lookup-option:focus-visible {
    background: var(--color-surface-hover);
  }

  .lookup-option.active {
    background: var(--color-accent-soft);
    color: var(--color-accent);
  }

  .spinner {
    width: 12px;
    height: 12px;
    border: 2px solid var(--color-border);
    border-top-color: var(--color-text-primary);
    border-radius: 50%;
    animation: spin 0.8s linear infinite;
  }

  @keyframes spin {
    to {
      transform: rotate(360deg);
    }
  }
</style>
