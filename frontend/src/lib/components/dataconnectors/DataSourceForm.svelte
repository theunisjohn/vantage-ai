<script lang="ts">
  import { enhance } from '$app/forms';
  import { resolveVendorIcon } from '$lib/dataconnectors/icons';
  import type {
    DataConnector,
    DataConnectorCatalogueEntry,
    DataConnectorConfigField,
    DataConnectorLocationConfigField,
    DataSource
  } from '$lib/types/dataconnector';

  type Mode = 'create' | 'edit';

  type Props = {
    mode: Mode;
    catalogue: DataConnectorCatalogueEntry[];
    connectors: DataConnector[];
    /** Existing source when mode === 'edit'. */
    source?: DataSource | null;
    action: string;
    formError?: { message?: string; values?: Record<string, string> } | null;
  };

  let {
    mode,
    catalogue,
    connectors,
    source = null,
    action,
    formError = null
  }: Props = $props();

  const isEdit = $derived(mode === 'edit');

  let selectedConnectorId = $state<string>('');
  let connectorMenuOpen = $state(false);
  let connectorMenuRoot: HTMLDivElement | undefined = $state();
  let submitting = $state(false);

  $effect(() => {
    if (isEdit && source) {
      selectedConnectorId = source.data_connector_id;
      return;
    }
    if (!connectors.some((c) => c.id === selectedConnectorId)) {
      selectedConnectorId = connectors[0]?.id ?? '';
    }
  });

  const selectedConnector = $derived(
    connectors.find((c) => c.id === selectedConnectorId)
  );

  const vendorSpec = $derived(
    selectedConnector
      ? catalogue.find((entry) => entry.key === selectedConnector.vendor)
      : undefined
  );

  const dataSourceSpec = $derived(vendorSpec?.data_source);

  const locationFields = $derived<DataConnectorLocationConfigField[]>(
    dataSourceSpec?.location_config?.fields ?? []
  );
  const requiredFields = $derived(dataSourceSpec?.required_config_fields ?? []);
  const optionalFields = $derived(dataSourceSpec?.optional_config_fields ?? []);

  // Partition the optional fields into behavior-style toggles, the include/
  // exclude pair (rendered side-by-side), the retrieval block (rendered as
  // an "advanced" expander), and the leftover "rest" that fills the optional
  // expander.
  const behaviorKeys = ['recursive'] as const;
  const fileTypeKeys = ['include_file_types', 'exclude_file_types'] as const;
  const advancedKeys = ['retrieval'] as const;

  // Retrieval override is hidden for now (kept for later). When hidden the
  // field never submits, so existing per-source retrieval config in the DB
  // is left untouched by edits.
  const SHOW_RETRIEVAL_OVERRIDE = false;

  const behaviorFields = $derived(
    behaviorKeys
      .map((k) => optionalFields.find((f) => f.key === k))
      .filter((f): f is DataConnectorConfigField => Boolean(f))
  );
  const includeField = $derived(optionalFields.find((f) => f.key === 'include_file_types'));
  const excludeField = $derived(optionalFields.find((f) => f.key === 'exclude_file_types'));
  const advancedFields = $derived(
    optionalFields.filter((f) => (advancedKeys as readonly string[]).includes(f.key))
  );
  const restOptionalFields = $derived(
    optionalFields.filter(
      (f) =>
        !(behaviorKeys as readonly string[]).includes(f.key) &&
        !(fileTypeKeys as readonly string[]).includes(f.key) &&
        !(advancedKeys as readonly string[]).includes(f.key)
    )
  );

  const hasOptionalSection = $derived(
    Boolean(includeField || excludeField) || restOptionalFields.length > 0
  );

  function existingConfigValue(key: string): string {
    if (!isEdit || !source?.config) return '';
    const value = source.config[key];
    if (value === null || value === undefined) return '';
    if (typeof value === 'string') return value;
    if (typeof value === 'number' || typeof value === 'boolean') return String(value);
    if (Array.isArray(value)) return value.join(', ');
    try {
      return JSON.stringify(value);
    } catch {
      return '';
    }
  }

  function existingBoolean(key: string): boolean {
    if (!isEdit || !source?.config) return false;
    return source.config[key] === true;
  }

  // Text/list inputs: a saved value wins; otherwise fall back to the registry's
  // default_value so create-mode fields land pre-filled.
  function defaultedValue(
    field: DataConnectorConfigField | DataConnectorLocationConfigField
  ): string {
    return existingConfigValue(field.key) || (field.default_value ?? '');
  }

  function isPasswordSet(key: string): boolean {
    if (!isEdit || !source?.config) return false;
    const value = source.config[key];
    return typeof value === 'string' && value.length > 0;
  }

  function selectConnector(id: string) {
    selectedConnectorId = id;
    connectorMenuOpen = false;
  }

  function handleDocumentClick(event: MouseEvent) {
    if (!connectorMenuRoot) return;
    if (event.target instanceof Node && !connectorMenuRoot.contains(event.target)) {
      connectorMenuOpen = false;
    }
  }

  function handleDocumentKey(event: KeyboardEvent) {
    if (event.key === 'Escape') connectorMenuOpen = false;
  }

  $effect(() => {
    if (!connectorMenuOpen) return;
    document.addEventListener('mousedown', handleDocumentClick);
    document.addEventListener('keydown', handleDocumentKey);
    return () => {
      document.removeEventListener('mousedown', handleDocumentClick);
      document.removeEventListener('keydown', handleDocumentKey);
    };
  });

  function vendorLabel(vendorKey: string): string {
    return catalogue.find((c) => c.key === vendorKey)?.display_label ?? vendorKey;
  }

  function isFieldRequired(field: DataConnectorConfigField | DataConnectorLocationConfigField): boolean {
    if ('required' in field && typeof field.required === 'boolean') return field.required;
    return requiredFields.some((f) => f.key === field.key);
  }

  // ---------- Structured JSON-config fields ----------
  // The registry declares `retrieval` as field_type=json with a known
  // shape. Render a purpose-built widget and serialize back to JSON on
  // submit so the server-side parser (parseDataSourceForm) is unchanged.

  function readObject(key: string): Record<string, unknown> {
    const raw = source?.config?.[key];
    return raw && typeof raw === 'object' && !Array.isArray(raw)
      ? (raw as Record<string, unknown>)
      : {};
  }

  // retrieval: { method: 'vector'|'bm25'|'hybrid', rrf_k: number, override_agent: boolean }
  // defaults: vector / 60 / false. When override_agent is false (the default)
  // the agent-builder's RAG retriever settings drive the loop and the values
  // below act as a fallback only. Tick the checkbox to force these per-source
  // values to win.
  type RetrievalMethod = 'vector' | 'bm25' | 'hybrid';
  let retrievalMethod = $state<RetrievalMethod>('vector');
  let retrievalRrfK = $state<number>(60);
  let retrievalOverrideAgent = $state<boolean>(false);

  $effect(() => {
    if (!isEdit || !source?.config) return;
    const rt = readObject('retrieval');
    if (rt.method === 'vector' || rt.method === 'bm25' || rt.method === 'hybrid') {
      retrievalMethod = rt.method;
    }
    if (typeof rt.rrf_k === 'number' && Number.isFinite(rt.rrf_k)) {
      retrievalRrfK = rt.rrf_k;
    }
    if (typeof rt.override_agent === 'boolean') {
      retrievalOverrideAgent = rt.override_agent;
    }
  });

  const retrievalJson = $derived(
    JSON.stringify(
      retrievalMethod === 'hybrid'
        ? {
            method: retrievalMethod,
            rrf_k: retrievalRrfK,
            override_agent: retrievalOverrideAgent
          }
        : {
            method: retrievalMethod,
            override_agent: retrievalOverrideAgent
          }
    )
  );

  function isStructuredJsonField(key: string): boolean {
    return key === 'retrieval';
  }
</script>

{#snippet renderField(field: DataConnectorConfigField | DataConnectorLocationConfigField)}
  {@const required = isFieldRequired(field)}
  {@const passwordSet = field.field_type === 'password' && isPasswordSet(field.key)}
  <label
    class="field-block"
    class:field-block--full={field.key === 'retrieval'}
  >
    <span class="field-label">
      {field.display_label ?? field.key}
      {#if required && !passwordSet && !isStructuredJsonField(field.key)}
        <span class="required-mark" aria-hidden="true">*</span>
      {/if}
    </span>
    {#if field.key === 'retrieval'}
      <div class="retrieval-grid">
        <label class="sub-field">
          <span class="sub-label">Method</span>
          <select class="field" bind:value={retrievalMethod}>
            <option value="vector">vector</option>
            <option value="bm25">bm25</option>
            <option value="hybrid">hybrid</option>
          </select>
        </label>
        {#if retrievalMethod === 'hybrid'}
          <label class="sub-field">
            <span class="sub-label">
              RRF k
              <span class="slider-value">{retrievalRrfK}</span>
            </span>
            <input
              class="slider"
              type="range"
              min="1"
              max="200"
              step="1"
              bind:value={retrievalRrfK}
            />
          </label>
        {/if}
      </div>
      <label class="checkbox-inline">
        <input type="checkbox" bind:checked={retrievalOverrideAgent} />
        <span>
          Override agent builder settings
          <span class="muted">
            — when on, these per-source retrieval values win over the
            workspace's agent-builder RAG retriever settings. Off by default:
            the agent builder is the source of truth and these values act as
            a fallback.
          </span>
        </span>
      </label>
      <input type="hidden" name={`config.${field.key}`} value={retrievalJson} />
    {:else if field.field_type === 'boolean'}
      <label class="checkbox-inline">
        <input
          type="checkbox"
          name={`config.${field.key}`}
          value="true"
          checked={existingBoolean(field.key)}
        />
        <span>Enable</span>
      </label>
    {:else if field.field_type === 'json'}
      <textarea
        class="textarea mono"
        name={`config.${field.key}`}
        placeholder={'{ }'}
        required={required && !isEdit}>{existingConfigValue(field.key)}</textarea>
    {:else if field.field_type === 'list'}
      <input
        class="field"
        type="text"
        name={`config.${field.key}`}
        placeholder="Comma-separated values"
        required={required && !isEdit}
        value={defaultedValue(field)}
      />
    {:else if field.field_type === 'password'}
      <input
        class="field"
        type="password"
        name={`config.${field.key}`}
        placeholder={passwordSet ? 'Leave blank to keep existing' : field.key}
        required={required && !passwordSet}
      />
    {:else}
      <input
        class="field"
        type="text"
        name={`config.${field.key}`}
        placeholder={field.key}
        required={required && !isEdit}
        value={defaultedValue(field)}
      />
    {/if}
    {#if field.description}
      <span class="muted">{field.description}</span>
    {/if}
  </label>
{/snippet}

<form
  method="POST"
  {action}
  class="card create-form"
  use:enhance={() => {
    submitting = true;
    return async ({ update }) => {
      await update();
      submitting = false;
    };
  }}
>
  {#if formError?.message}
    <div class="banner error" role="alert">{formError.message}</div>
  {/if}

  {#if connectors.length === 0}
    <div class="banner warning" role="alert">
      No data connectors exist yet. <a href="/dataconnectors/new">Create one first</a>.
    </div>
  {/if}

  <div class="form-grid">
    <label class="field-block field-block--half">
      <span class="field-label">Data connector</span>
      {#if isEdit}
        <input
          class="field"
          type="text"
          value={selectedConnector
            ? `${selectedConnector.name} (${vendorLabel(selectedConnector.vendor)})`
            : ''}
          disabled
        />
        <span class="muted">Connector cannot be changed. Create a new source instead.</span>
      {:else}
        <div class="dropdown" bind:this={connectorMenuRoot}>
          <button
            class="dropdown-trigger"
            type="button"
            aria-haspopup="listbox"
            aria-expanded={connectorMenuOpen}
            onclick={() => (connectorMenuOpen = !connectorMenuOpen)}
            disabled={connectors.length === 0}
          >
            {#if selectedConnector}
              {@const iconSrc = resolveVendorIcon(selectedConnector.vendor, catalogue)}
              {#if iconSrc}
                <img class="dropdown-icon" src={iconSrc} alt="" />
              {:else}
                <span class="dropdown-icon-placeholder" aria-hidden="true"></span>
              {/if}
              <span class="dropdown-label">
                <strong>{selectedConnector.name}</strong>
                <span class="muted">{vendorLabel(selectedConnector.vendor)}</span>
              </span>
            {:else}
              <span class="muted">Select a data connector…</span>
            {/if}
            <svg
              class="dropdown-chevron"
              class:open={connectorMenuOpen}
              width="16"
              height="16"
              viewBox="0 0 24 24"
              fill="none"
              aria-hidden="true"
            >
              <path
                d="M7 10l5 5 5-5"
                stroke="currentColor"
                stroke-width="1.5"
                stroke-linecap="round"
              />
            </svg>
          </button>

          {#if connectorMenuOpen}
            <ul class="dropdown-menu" role="listbox">
              {#each connectors as conn (conn.id)}
                {@const iconSrc = resolveVendorIcon(conn.vendor, catalogue)}
                <li>
                  <button
                    class="dropdown-option"
                    class:active={conn.id === selectedConnectorId}
                    type="button"
                    role="option"
                    aria-selected={conn.id === selectedConnectorId}
                    onclick={() => selectConnector(conn.id)}
                  >
                    {#if iconSrc}
                      <img class="dropdown-icon" src={iconSrc} alt="" />
                    {:else}
                      <span class="dropdown-icon-placeholder" aria-hidden="true"></span>
                    {/if}
                    <span class="dropdown-label">
                      <strong>{conn.name}</strong>
                      <span class="muted">{vendorLabel(conn.vendor)}</span>
                    </span>
                  </button>
                </li>
              {/each}
            </ul>
          {/if}
        </div>
      {/if}
      <input type="hidden" name="data_connector_id" value={selectedConnectorId} />
    </label>

    <label class="field-block field-block--half">
      <span class="field-label">Display name</span>
      <input
        class="field"
        type="text"
        name="name"
        required
        placeholder="e.g. Sales reports bucket"
        value={formError?.values?.name ?? source?.name ?? ''}
      />
    </label>
  </div>

  {#if dataSourceSpec}
    {#if locationFields.length > 0}
      <div class="stack-3">
        <h3 class="section-title">Location</h3>
        <div class="form-grid">
          {#each locationFields as field (field.key)}
            {@render renderField(field)}
          {/each}
        </div>
      </div>
    {/if}

    {#if requiredFields.length > 0}
      <div class="stack-3">
        <h3 class="section-title">Required configuration</h3>
        <div class="form-grid">
          {#each requiredFields as field (field.key)}
            {@render renderField(field)}
          {/each}
        </div>
      </div>
    {/if}

    {#if behaviorFields.length > 0}
      <div class="stack-3">
        <h3 class="section-title">Behavior</h3>
        <div class="form-grid">
          {#each behaviorFields as field (field.key)}
            {@render renderField(field)}
          {/each}
        </div>
      </div>
    {/if}

    {#if hasOptionalSection}
      <details class="expander">
        <summary class="expander-summary">
          <span class="expander-chevron" aria-hidden="true">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none">
              <path d="M9 6l6 6-6 6" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" />
            </svg>
          </span>
          <span class="expander-title">Optional</span>
        </summary>
        <div class="expander-body stack-4">
          {#if includeField || excludeField}
            <div class="form-grid">
              {#if includeField}
                {@render renderField(includeField)}
              {/if}
              {#if excludeField}
                {@render renderField(excludeField)}
              {/if}
            </div>
          {/if}
          {#if restOptionalFields.length > 0}
            <div class="form-grid">
              {#each restOptionalFields as field (field.key)}
                {@render renderField(field)}
              {/each}
            </div>
          {/if}
        </div>
      </details>
    {/if}

    {#if SHOW_RETRIEVAL_OVERRIDE && advancedFields.length > 0}
      <details class="expander">
        <summary class="expander-summary">
          <span class="expander-chevron" aria-hidden="true">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none">
              <path d="M9 6l6 6-6 6" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" />
            </svg>
          </span>
          <span class="expander-title">Advanced</span>
        </summary>
        <div class="expander-body">
          <div class="form-grid">
            {#each advancedFields as field (field.key)}
              {@render renderField(field)}
            {/each}
          </div>
        </div>
      </details>
    {/if}

    {#if dataSourceSpec.supported_file_types.length > 0}
      <aside class="meta-panel">
        <p class="eyebrow">Supported file types</p>
        <div class="chip-row">
          {#each dataSourceSpec.supported_file_types as ext (ext)}
            <span class="chip">{ext}</span>
          {/each}
        </div>
      </aside>
    {/if}
  {/if}

  <div class="actions">
    <a class="ghost-button" href="/datasources">Cancel</a>
    <button
      class="primary-button accent"
      type="submit"
      disabled={submitting || !selectedConnector || !dataSourceSpec}
    >
      {#if submitting}
        {isEdit ? 'Saving…' : 'Creating…'}
      {:else}
        {isEdit ? 'Save changes' : 'Create source'}
      {/if}
    </button>
  </div>
</form>

<style>
  .create-form {
    padding: var(--space-6);
    display: grid;
    gap: var(--space-6);
  }

  .form-grid {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: var(--space-4);
  }

  .field-block {
    display: grid;
    gap: var(--space-2);
    align-content: start;
  }

  .field-block--half {
    grid-column: 1;
  }

  .field-block--full {
    grid-column: 1 / -1;
  }

  .retrieval-grid {
    display: grid;
    grid-template-columns: minmax(160px, 200px) minmax(0, 1fr);
    gap: var(--space-4);
    align-items: start;
  }

  .sub-field {
    display: grid;
    gap: var(--space-2);
  }

  .sub-label {
    display: flex;
    align-items: baseline;
    justify-content: space-between;
    gap: var(--space-2);
    font-size: 12px;
    font-weight: 600;
    color: var(--color-text-secondary);
    text-transform: uppercase;
    letter-spacing: 0.04em;
  }

  .slider-value {
    font-family: var(--font-mono);
    font-size: 12px;
    color: var(--color-text-primary);
    background: var(--color-surface-alt);
    border-radius: var(--radius-pill);
    padding: 2px 10px;
    text-transform: none;
    letter-spacing: 0;
  }

  .slider {
    width: 100%;
    accent-color: var(--color-accent);
  }

  @media (max-width: 880px) {
    .field-block--half {
      grid-column: 1 / -1;
    }

    .form-grid {
      grid-template-columns: 1fr;
    }

    .retrieval-grid {
      grid-template-columns: 1fr;
    }
  }

  .field-label {
    font-size: 13px;
    font-weight: 600;
  }

  .required-mark {
    color: var(--color-accent);
    margin-left: 2px;
  }

  .checkbox-inline {
    display: inline-flex;
    align-items: center;
    gap: var(--space-2);
    padding: 6px 0;
    cursor: pointer;
    font-size: 13px;
    color: var(--color-text-primary);
  }

  .checkbox-inline input[type='checkbox'] {
    accent-color: var(--color-accent);
  }

  .expander {
    border: 1px solid var(--color-border);
    border-radius: var(--radius-md);
    background: var(--color-surface);
    overflow: hidden;
  }

  .expander-summary {
    display: flex;
    align-items: center;
    gap: var(--space-2);
    padding: var(--space-3) var(--space-4);
    cursor: pointer;
    list-style: none;
    user-select: none;
    font-weight: 600;
    font-size: 13px;
    color: var(--color-text-primary);
  }

  .expander-summary::-webkit-details-marker {
    display: none;
  }

  .expander-summary:hover {
    background: var(--color-surface-hover);
  }

  .expander-chevron {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    color: var(--color-text-secondary);
    transition: transform 0.15s ease;
  }

  .expander[open] > .expander-summary > .expander-chevron {
    transform: rotate(90deg);
  }

  .expander-title {
    flex: 1;
  }

  .expander-body {
    padding: var(--space-6);
    border-top: 1px solid var(--color-border);
  }

  .meta-panel {
    display: grid;
    gap: var(--space-2);
    padding: var(--space-4);
    background: var(--color-surface-alt);
    border-radius: var(--radius-md);
  }

  .chip-row {
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
  }

  .chip {
    display: inline-flex;
    align-items: center;
    padding: 4px 10px;
    border-radius: var(--radius-pill);
    background: var(--color-surface);
    border: 1px solid var(--color-border);
    color: var(--color-text-primary);
    font-size: 11px;
    font-weight: 600;
  }

  .actions {
    display: flex;
    justify-content: flex-end;
    gap: var(--space-3);
  }

  .banner {
    padding: var(--space-3) var(--space-4);
    border-radius: var(--radius-md);
    font-weight: 500;
  }

  .banner.error {
    background: color-mix(in srgb, var(--color-danger) 10%, white);
    color: var(--color-danger);
  }

  .banner.warning {
    background: color-mix(in srgb, var(--color-warning) 12%, white);
    color: var(--color-warning);
  }

  .banner.warning a {
    color: inherit;
    text-decoration: underline;
  }

  .mono {
    font-family: var(--font-mono);
    color: var(--color-text-secondary);
  }

  /* Connector dropdown — same anatomy as ConnectorDropdown.svelte */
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

  .dropdown-trigger:hover:not(:disabled) {
    background: var(--color-surface-alt);
  }

  .dropdown-trigger:disabled {
    cursor: not-allowed;
    opacity: 0.6;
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
