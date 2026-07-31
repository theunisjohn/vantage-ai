<script lang="ts">
  import { enhance } from '$app/forms';
  import ModelLookupField from './ModelLookupField.svelte';
  import ProviderDropdown from './ProviderDropdown.svelte';
  import type { LlmProvider } from '$lib/types/dataconnector';
  import type {
    LlmProviderCatalogueEntry,
    LlmProviderConfigField
  } from '$lib/types/llmprovider';

  type Mode = 'create' | 'edit';
  type LlmType = 'completion' | 'embedding';

  type FormError = {
    message?: string;
    values?: Record<string, string>;
    /** Non-blocking warning after a successful save (e.g. the embedding
     * dimension could not be verified). Rendered as a warn banner. */
    warning?: string;
    /** True when the save succeeded (possibly with a warning). */
    success?: boolean;
  } | null;

  type Props = {
    mode: Mode;
    catalogue: LlmProviderCatalogueEntry[];
    /** Existing provider when mode === 'edit'. */
    provider?: LlmProvider | null;
    /** Which kind of provider this form manages. Filters the catalogue. */
    llmType?: LlmType;
    action: string;
    formError?: FormError;
    /** Pre-select this provider on create (e.g. from a ?vendor= deep link). */
    initialKey?: string | null;
    /** Overrides the Cancel link target (defaults to the provider list).
     *  Used by the setup journey, which navigates within /setup. */
    cancelHref?: string | null;
  };

  let {
    mode,
    catalogue,
    provider = null,
    llmType = 'completion',
    action,
    formError = null,
    initialKey = null,
    cancelHref = null
  }: Props = $props();

  const isEdit = $derived(mode === 'edit');

  // Only show providers whose registry entry supports this llm_type.
  const filteredCatalogue = $derived(
    catalogue.filter((entry) => entry.supported_model_types.includes(llmType))
  );

  const typeLabel = $derived(llmType === 'embedding' ? 'embedding' : 'completion');

  let selectedKey = $state<string>('');
  let seeded = $state(false);
  let submitting = $state(false);

  $effect(() => {
    if (isEdit && provider) {
      selectedKey = provider.provider;
      return;
    }
    // Seed once from the deep-link vendor (if it supports this type), then
    // leave the user's subsequent picks alone.
    if (!seeded && initialKey && filteredCatalogue.some((e) => e.key === initialKey)) {
      selectedKey = initialKey;
      seeded = true;
      return;
    }
    if (!filteredCatalogue.some((entry) => entry.key === selectedKey)) {
      selectedKey = filteredCatalogue[0]?.key ?? '';
    }
  });

  const selectedSpec = $derived(catalogue.find((entry) => entry.key === selectedKey));

  const requiredFields = $derived<LlmProviderConfigField[]>(
    selectedSpec?.required_config_fields ?? []
  );
  const optionalFields = $derived<LlmProviderConfigField[]>(
    selectedSpec?.optional_config_fields ?? []
  );

  const typeSupported = $derived(
    (selectedSpec?.supported_model_types ?? []).includes(llmType)
  );

  function existingValue(key: string): string {
    if (!isEdit || !provider?.config) return '';
    const value = provider.config[key];
    if (value === null || value === undefined) return '';
    if (typeof value === 'string') return value;
    if (typeof value === 'number' || typeof value === 'boolean') return String(value);
    try {
      return JSON.stringify(value);
    } catch {
      return '';
    }
  }

  function isPasswordSet(key: string): boolean {
    if (!isEdit || !provider?.config) return false;
    const value = provider.config[key];
    return typeof value === 'string' && value.length > 0;
  }

  /** Initial value for a config input: the persisted value (edit), else the
   *  field's registry default_value (create) so e.g. base_url is prefilled. */
  function fieldValue(field: LlmProviderConfigField): string {
    const existing = existingValue(field.key);
    if (existing) return existing;
    if (!isEdit && field.default_value) return field.default_value;
    return '';
  }
</script>

<form
  method="POST"
  {action}
  class="card create-form"
  use:enhance={() => {
    submitting = true;
    return async ({ result, update }) => {
      // Keep the form populated on a successful save that carried a warning
      // (reset:false), so the warn banner stays visible instead of the form
      // clearing and navigating. Default handling for everything else.
      const hasWarning =
        result.type === 'success' && Boolean((result.data as { warning?: string })?.warning);
      await update({ reset: !hasWarning });
      submitting = false;
    };
  }}
>
  {#if formError?.message}
    <div class="banner error" role="alert">{formError.message}</div>
  {/if}

  {#if formError?.warning}
    <div class="banner warn" role="status">
      {formError.warning}
      <a class="banner-link" href="/embedding">Continue to providers →</a>
    </div>
  {/if}

  <div class="form-grid">
    <label class="field-block field-block--half">
      <span class="field-label">Provider</span>
      {#if isEdit}
        <input
          class="field"
          type="text"
          value={selectedSpec?.label ?? selectedKey}
          disabled
        />
        <span class="muted">
          Provider cannot be changed. Create a new entry if you need a different provider.
        </span>
      {:else}
        <ProviderDropdown
          catalogue={filteredCatalogue}
          value={selectedKey}
          onSelect={(key) => (selectedKey = key)}
        />
      {/if}
      <input type="hidden" name="provider" value={selectedKey} />
      <input type="hidden" name="llm_type" value={llmType} />
    </label>

    <label class="field-block field-block--half">
      <span class="field-label">Display name</span>
      <input
        class="field"
        type="text"
        name="name"
        required
        placeholder={llmType === 'embedding' ? 'e.g. Production embeddings' : 'e.g. Production OpenAI'}
        value={formError?.values?.name ?? provider?.name ?? ''}
      />
    </label>
  </div>

  {#if selectedSpec}
    {#if !isEdit && !typeSupported}
      <div class="banner warn" role="alert">
        {selectedSpec.label} does not support {typeLabel} models.
        Pick a different provider.
      </div>
    {/if}

    {#if requiredFields.length > 0}
      <div class="stack-3">
        <h3 class="section-title">Required configuration</h3>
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
              {#if field.field_type === 'password'}
                <input
                  class="field"
                  type="password"
                  name={`config.${field.key}`}
                  placeholder={passwordSet ? '••••••••••••  (leave blank to keep existing)' : field.key}
                  required={!passwordSet}
                />
                {#if passwordSet}
                  <span class="muted">A key is already saved. Leave blank to keep it.</span>
                {/if}
              {:else if field.field_type === 'url'}
                <input
                  class="field"
                  type="url"
                  name={`config.${field.key}`}
                  placeholder={field.key}
                  required={!isEdit}
                  value={existingValue(field.key)}
                />
              {:else if field.field_type === 'lookup'}
                <ModelLookupField
                  name={`config.${field.key}`}
                  placeholder={field.key}
                  required={!isEdit}
                  value={existingValue(field.key)}
                  providerId={isEdit ? (provider?.id ?? null) : null}
                  {llmType}
                />
              {:else}
                <input
                  class="field"
                  type="text"
                  name={`config.${field.key}`}
                  placeholder={field.key}
                  required={!isEdit}
                  value={existingValue(field.key)}
                />
              {/if}
              {#if field.description}
                <span class="muted">{field.description}</span>
              {/if}
              {#if field.field_type === 'lookup'}
                <span class="muted">
                  <span style="color: orange;">Note:</span>
                  {#if isEdit}
                    model browsing uses this provider's saved API key.
                  {:else}
                    a valid API key must be entered before model browsing is enabled.
                  {/if}
                </span>
              {/if}
            </label>
          {/each}
        </div>
      </div>
    {/if}

    {#if optionalFields.length > 0}
      <details class="expander">
        <summary class="expander-summary">
          <span class="expander-chevron" aria-hidden="true">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none">
              <path d="M9 6l6 6-6 6" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" />
            </svg>
          </span>
          <span class="expander-title">Optional configuration</span>
        </summary>
        <div class="expander-body">
        <!-- Re-key on the selected provider so switching providers re-renders
             the inputs with the new provider's default_value prefills, rather
             than keeping stale values from the previous selection. -->
        {#key selectedKey}
        <div class="form-grid">
          {#each optionalFields as field (field.key)}
            {@const passwordSet = field.field_type === 'password' && isPasswordSet(field.key)}
            <label class="field-block">
              <span class="field-label">{field.display_label ?? field.key}</span>
              {#if field.field_type === 'password'}
                <input
                  class="field"
                  type="password"
                  name={`config.${field.key}`}
                  placeholder={passwordSet ? 'Leave blank to keep existing' : field.key}
                />
              {:else if field.field_type === 'url'}
                <input
                  class="field"
                  type="url"
                  name={`config.${field.key}`}
                  placeholder={field.default_value ?? field.key}
                  value={fieldValue(field)}
                />
              {:else if field.field_type === 'lookup'}
                <ModelLookupField
                  name={`config.${field.key}`}
                  placeholder={field.key}
                  value={fieldValue(field)}
                  providerId={isEdit ? (provider?.id ?? null) : null}
                  {llmType}
                />
                <span class="muted">
                  <strong>Note:</strong>
                  {#if isEdit}
                    model browsing uses this provider's saved API key.
                  {:else}
                    enter an API key above before browsing — the lookup uses the
                    credentials currently in the form.
                  {/if}
                </span>
              {:else}
                <input
                  class="field"
                  type="text"
                  name={`config.${field.key}`}
                  placeholder={field.default_value ?? field.key}
                  value={fieldValue(field)}
                />
              {/if}
              {#if field.description}
                <span class="muted">{field.description}</span>
              {/if}
            </label>
          {/each}
        </div>
        {/key}
        </div>
      </details>
    {/if}
  {/if}
  <div class="actions">
    <button
      class="primary-button accent"
      type="submit"
      disabled={submitting || !selectedSpec || (!isEdit && !typeSupported)}
    >
      {#if submitting}
        {isEdit ? 'Saving…' : 'Creating…'}
      {:else}
        {isEdit ? 'Save changes' : 'Create provider'}
      {/if}
    </button>
  </div>
    <input type="hidden" name="is_activated" value='true' />
    <input type="hidden" name="is_default" value='true' />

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

  .section-title {
    font-size: 14px;
    font-weight: 600;
    margin: 0;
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

  .status-grid {
    display: grid;
    gap: var(--space-3);
  }

  .checkbox-row {
    display: inline-flex;
    align-items: center;
    gap: var(--space-2);
    min-height: 44px;
    padding: 0 14px;
    border: 1px solid var(--color-border);
    border-radius: var(--radius-md);
    cursor: pointer;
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

  .banner.warn {
    background: color-mix(in srgb, var(--color-warning) 14%, white);
    color: var(--color-warning);
  }

  .banner-link {
    margin-left: var(--space-2);
    color: inherit;
    font-weight: 600;
    text-decoration: underline;
  }

  @media (max-width: 880px) {
    .form-grid {
      grid-template-columns: 1fr;
    }
  }
</style>
