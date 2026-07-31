<script lang="ts">
  import { enhance } from '$app/forms';
  import ConnectorDropdown from '$lib/components/dataconnectors/ConnectorDropdown.svelte';
  import type {
    DataConnector,
    DataConnectorCatalogueEntry,
    DataConnectorConfigField
  } from '$lib/types/dataconnector';

  type Mode = 'create' | 'edit';

  type Props = {
    mode: Mode;
    catalogue: DataConnectorCatalogueEntry[];
    /** Existing connector when mode === 'edit'; ignored when 'create'. */
    connector?: DataConnector | null;
    /** SvelteKit form action target, e.g. "?/create" or "?/update". */
    action: string;
    /** Server-side validation/error feedback; null when no submission yet. */
    formError?: { message?: string; values?: Record<string, string> } | null;
    /** Pre-select this vendor on create (e.g. from a ?vendor= deep link). */
    initialVendor?: string | null;
  };

  let {
    mode,
    catalogue,
    connector = null,
    action,
    formError = null,
    initialVendor = null
  }: Props = $props();

  const isEdit = $derived(mode === 'edit');

  let selectedVendor = $state<string>('');
  let seeded = $state(false);
  let submitting = $state(false);

  $effect(() => {
    if (isEdit && connector) {
      selectedVendor = connector.vendor;
      return;
    }
    // Seed once from the deep-link vendor (if valid), then leave the user's
    // subsequent picks alone.
    if (!seeded && initialVendor && catalogue.some((e) => e.key === initialVendor)) {
      selectedVendor = initialVendor;
      seeded = true;
      return;
    }
    if (!catalogue.some((entry) => entry.key === selectedVendor)) {
      selectedVendor = catalogue[0]?.key ?? '';
    }
  });

  const selectedSpec = $derived(
    catalogue.find((entry) => entry.key === selectedVendor)
  );

  const requiredFields = $derived(selectedSpec?.required_credentials_fields ?? []);
  const optionalFields = $derived(selectedSpec?.optional_credentials_fields ?? []);

  function existingConfigValue(key: string): string {
    if (!isEdit || !connector?.config) return '';
    const value = connector.config[key];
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
    if (!isEdit || !connector?.config) return false;
    return connector.config[key] === true;
  }

  // Text/list inputs: a saved value wins; otherwise fall back to the registry's
  // default_value so create-mode fields land pre-filled.
  function defaultedValue(field: DataConnectorConfigField): string {
    return existingConfigValue(field.key) || (field.default_value ?? '');
  }

  function isPasswordSet(key: string): boolean {
    if (!isEdit || !connector?.config) return false;
    const value = connector.config[key];
    return typeof value === 'string' && value.length > 0;
  }
</script>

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

  <div class="form-grid">
    <label class="field-block field-block--half">
      <span class="field-label">Connector type</span>
      {#if isEdit}
        <input
          class="field"
          type="text"
          value={selectedSpec?.display_label ?? selectedVendor}
          disabled
        />
        <span class="muted">
          Vendor cannot be changed. Create a new connector if you need a different vendor.
        </span>
      {:else}
        <ConnectorDropdown
          {catalogue}
          value={selectedVendor}
          onSelect={(key) => (selectedVendor = key)}
        />
      {/if}
      <input type="hidden" name="vendor" value={selectedVendor} />
      <input type="hidden" name="identifier" value={selectedVendor} />
    </label>

    <label class="field-block field-block--half">
      <span class="field-label">Display name</span>
      <input
        class="field"
        type="text"
        name="name"
        required
        placeholder="e.g. Production S3 ingestion"
        value={formError?.values?.name ?? connector?.name ?? ''}
      />
    </label>
  </div>

  {#if selectedSpec}
    {#if requiredFields.length > 0}
      <div class="stack-3">
        <h3 class="section-title">Required credentials</h3>
        <div class="form-grid">
          {#each requiredFields as field (field.key)}
            {@const passwordSet = field.field_type === 'password' && isPasswordSet(field.key)}
            <label class="field-block">
              <span class="field-label">
                {field.display_label ?? field.key}
                {#if !passwordSet}
                  <span class="required-mark" aria-hidden="true">*</span>
                {/if}
              </span>
              {#if field.field_type === 'boolean'}
                <label class="checkbox-row">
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
                  placeholder={field.placeholder ?? '{ }'}
                  rows={field.placeholder ? field.placeholder.split('\n').length + 1 : undefined}
                  required={!isEdit}>{existingConfigValue(field.key)}</textarea>
              {:else if field.field_type === 'list'}
                <input
                  class="field"
                  type="text"
                  name={`config.${field.key}`}
                  placeholder={field.placeholder ?? 'Comma-separated values'}
                  required={!isEdit}
                  value={defaultedValue(field)}
                />
              {:else if field.field_type === 'password'}
                <input
                  class="field"
                  type="password"
                  name={`config.${field.key}`}
                  placeholder={passwordSet ? 'Leave blank to keep existing' : (field.placeholder ?? field.key)}
                  required={!passwordSet}
                />
              {:else}
                <input
                  class="field"
                  type="text"
                  name={`config.${field.key}`}
                  placeholder={field.placeholder ?? field.key}
                  required={!isEdit}
                  value={defaultedValue(field)}
                />
              {/if}
              {#if field.description}
                <span class="muted">{field.description}</span>
              {/if}
            </label>
          {/each}
        </div>
      </div>
    {/if}

    {#if optionalFields.length > 0}
      <div class="stack-3">
        <h3 class="section-title">Optional credentials</h3>
        <div class="form-grid">
          {#each optionalFields as field (field.key)}
            {@const passwordSet = field.field_type === 'password' && isPasswordSet(field.key)}
            <label class="field-block">
              <span class="field-label">{field.display_label ?? field.key}</span>
              {#if field.field_type === 'boolean'}
                <label class="checkbox-row">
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
                  placeholder={field.placeholder ?? '{ }'}
                  rows={field.placeholder ? field.placeholder.split('\n').length + 1 : undefined}
                  >{existingConfigValue(field.key)}</textarea>
              {:else if field.field_type === 'list'}
                <input
                  class="field"
                  type="text"
                  name={`config.${field.key}`}
                  placeholder={field.placeholder ?? 'Comma-separated values'}
                  value={defaultedValue(field)}
                />
              {:else if field.field_type === 'password'}
                <input
                  class="field"
                  type="password"
                  name={`config.${field.key}`}
                  placeholder={passwordSet ? 'Leave blank to keep existing' : (field.placeholder ?? field.key)}
                />
              {:else}
                <input
                  class="field"
                  type="text"
                  name={`config.${field.key}`}
                  placeholder={field.placeholder ?? field.key}
                  value={defaultedValue(field)}
                />
              {/if}
              {#if field.description}
                <span class="muted">{field.description}</span>
              {/if}
            </label>
          {/each}
        </div>
      </div>
    {/if}

    {#if (selectedSpec.data_source.location_config?.fields?.length ?? 0) > 0 || selectedSpec.data_source.supported_file_types.length > 0}
      <aside class="meta-panel">
        {#if (selectedSpec.data_source.location_config?.fields?.length ?? 0) > 0}
          <p class="eyebrow">Location keys (set per data source)</p>
          <div class="chip-row">
            {#each selectedSpec.data_source.location_config.fields as field (field.key)}
              <span class="chip">{field.display_label ?? field.key}</span>
            {/each}
          </div>
        {/if}
        {#if selectedSpec.data_source.supported_file_types.length > 0}
          <p class="eyebrow">Supported file types</p>
          <div class="chip-row">
            {#each selectedSpec.data_source.supported_file_types as ext (ext)}
              <span class="chip">{ext}</span>
            {/each}
          </div>
        {/if}
      </aside>
    {/if}
  {/if}

  <div class="actions">
    <a class="ghost-button" href="/dataconnectors">Cancel</a>
    <button class="primary-button accent" type="submit" disabled={submitting || !selectedSpec}>
      {#if submitting}
        {isEdit ? 'Saving…' : 'Creating…'}
      {:else}
        {isEdit ? 'Save changes' : 'Create connector'}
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
  }

  .field-block--half {
    grid-column: 1;
  }

  @media (max-width: 880px) {
    .field-block--half {
      grid-column: 1 / -1;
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

  .checkbox-row {
    display: inline-flex;
    align-items: center;
    gap: var(--space-2);
    height: 44px;
    padding: 0 14px;
    border: 1px solid var(--color-border);
    border-radius: var(--radius-md);
    cursor: pointer;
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

  .mono {
    font-family: var(--font-mono);
    color: var(--color-text-secondary);
  }

  @media (max-width: 880px) {
    .form-grid {
      grid-template-columns: 1fr;
    }
  }
</style>
