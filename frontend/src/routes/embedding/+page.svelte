<script lang="ts">
  import ConsoleShell from '$lib/components/console/ConsoleShell.svelte';
  import { resolveLlmProviderIcon, resolveLlmProviderIconByKey } from '$lib/llmproviders/icons';
  import type { LlmProviderCatalogueEntry } from '$lib/types/llmprovider';
  import type { PageData } from './$types';

  let { data }: { data: PageData } = $props();

  const role = $derived(data.role);
  const navitems = $derived(role?.navitems ?? []);
  const catalogue = $derived(data.catalogue ?? []);
  const providers = $derived(data.providers ?? []);
  // Vendors whose registry entry supports embedding models.
  const supportedVendors = $derived(
    catalogue.filter((entry) => entry.supported_model_types.includes('embedding'))
  );

  function catalogueEntry(key: string): LlmProviderCatalogueEntry | undefined {
    return catalogue.find((entry) => entry.key === key);
  }

  function providerLabel(key: string) {
    return catalogueEntry(key)?.label ?? key;
  }

  function isSecretField(providerKey: string, fieldKey: string): boolean {
    const spec = catalogueEntry(providerKey);
    if (!spec) return false;
    const allFields = [...spec.required_config_fields, ...spec.optional_config_fields];
    return allFields.some(
      (field) => field.key === fieldKey && field.field_type === 'password'
    );
  }

  function fieldLabel(providerKey: string, fieldKey: string): string {
    const spec = catalogueEntry(providerKey);
    const match = spec
      ? [...spec.required_config_fields, ...spec.optional_config_fields].find(
          (field) => field.key === fieldKey
        )
      : undefined;
    return match?.display_label ?? fieldKey;
  }

  function formatValue(value: unknown): string {
    if (value === null || value === undefined) return '—';
    if (typeof value === 'string') return value;
    if (typeof value === 'number' || typeof value === 'boolean') return String(value);
    try {
      return JSON.stringify(value);
    } catch {
      return String(value);
    }
  }

  function configEntries(
    providerKey: string,
    config: Record<string, unknown> | null | undefined
  ) {
    if (!config) return [];
    return Object.entries(config).map(([key, value]) => ({
      key,
      label: fieldLabel(providerKey, key),
      display: isSecretField(providerKey, key) ? '••••••••' : formatValue(value),
      secret: isSecretField(providerKey, key)
    }));
  }
</script>

<svelte:head>
  <title>Embedding Providers · Vantage</title>
</svelte:head>

<ConsoleShell {navitems} activeId="embedding">
  <header class="page-header">
    <div class="page-header-text stack-2">
      <p class="eyebrow">AI Providers → Embedding</p>
      <h1 class="page-title">Embedding Providers</h1>
      <p class="page-lead muted">
        Models used to embed documents and queries for retrieval. Each provider holds its
        own credentials; the default is used by ingestion pipelines unless a workspace
        overrides it.
      </p>
    </div>
    <a class="primary-button accent page-header-action" href="/embedding/new">
      <span class="button-plus" aria-hidden="true">+</span>
      <span>Create new</span>
    </a>
  </header>

  {#if supportedVendors.length > 0}
    <section class="supported">
      <p class="eyebrow">Supported Vendors</p>
      <ul class="supported-list">
        {#each supportedVendors as entry (entry.key)}
          {@const iconSrc = resolveLlmProviderIcon(entry)}
          <li>
            <a
              class="supported-item"
              href={`/embedding/new?vendor=${encodeURIComponent(entry.key)}`}
              title={`Add a ${entry.label ?? entry.key} provider`}
            >
              {#if iconSrc}
                <img class="supported-icon" src={iconSrc} alt="" />
              {:else}
                <span class="supported-icon-placeholder" aria-hidden="true">
                  {(entry.label ?? entry.key).charAt(0).toUpperCase()}
                </span>
              {/if}
              <span class="supported-label">{entry.label ?? entry.key}</span>
            </a>
          </li>
        {/each}
      </ul>
    </section>
  {/if}

  <div class="canvas-divider"></div>

  <section class="stack-4">
    <div class="section-header">
      <p class="eyebrow">Configured Providers</p>
      <span class="muted">{providers.length} total</span>
    </div>

    {#if providers.length === 0}
      <article class="empty-card">
        <p class="muted">No embedding providers configured yet.</p>
        <a class="primary-button accent" href="/embedding/new">
          <span class="button-plus" aria-hidden="true">+</span>
          <span>Create your first provider</span>
        </a>
      </article>
    {:else}
      <div class="table-wrap card">
        <table class="provider-table">
          <thead>
            <tr>
              <th class="icon-col" aria-label="Icon"></th>
              <th>Name</th>
              <th>Provider</th>
              <th>Status</th>
              <th>Configuration</th>
              <th class="actions-col" aria-label="Actions"></th>
            </tr>
          </thead>
          <tbody>
            {#each providers as provider (provider.id)}
              {@const iconSrc = resolveLlmProviderIconByKey(provider.provider, catalogue)}
              {@const entries = configEntries(provider.provider, provider.config)}
              <tr>
                <td class="icon-cell">
                  {#if iconSrc}
                    <img class="provider-icon" src={iconSrc} alt={providerLabel(provider.provider)} />
                  {:else}
                    <span class="provider-icon-placeholder" aria-hidden="true"></span>
                  {/if}
                </td>
                <td>
                  <strong>{provider.name}</strong>
                </td>
                <td>{providerLabel(provider.provider)}</td>
                <td>
                  <div class="chip-row">
                    {#if provider.is_default}
                      <span class="chip chip-default">Default</span>
                    {/if}
                    {#if provider.is_activated}
                      <span class="chip chip-active">Active</span>
                    {:else}
                      <span class="chip chip-inactive">Inactive</span>
                    {/if}
                  </div>
                </td>
                <td>
                  {#if entries.length === 0}
                    <span class="muted">No configuration values</span>
                  {:else}
                    <ul class="config-list">
                      {#each entries as entry (entry.key)}
                        <li class="config-item">
                          <span class="config-key">{entry.label}</span>
                          <span class="config-value" class:secret={entry.secret}>
                            {entry.display}
                          </span>
                        </li>
                      {/each}
                    </ul>
                  {/if}
                </td>
                <td class="actions-cell">
                  <a
                    class="row-action"
                    href={`/embedding/${provider.id}/edit`}
                    aria-label={`Edit ${provider.name}`}
                  >
                    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" aria-hidden="true">
                      <path
                        d="M4 20h4l10-10-4-4L4 16v4Z"
                        stroke="currentColor"
                        stroke-width="1.5"
                        stroke-linejoin="round"
                      />
                      <path
                        d="m13 6 4 4"
                        stroke="currentColor"
                        stroke-width="1.5"
                        stroke-linecap="round"
                      />
                    </svg>
                  </a>
                </td>
              </tr>
            {/each}
          </tbody>
        </table>
      </div>
    {/if}
  </section>
</ConsoleShell>

<style>
  .page-header {
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto;
    align-items: end;
    gap: var(--space-4);
  }

  .page-header-text {
    min-width: 0;
  }

  .page-header-action {
    flex-shrink: 0;
  }

  .page-lead {
    margin: 0;
    font-size: 15px;
  }

  @media (max-width: 720px) {
    .page-header {
      grid-template-columns: 1fr;
    }
  }

  .canvas-divider {
    height: 1px;
    margin: var(--space-6) 0 var(--space-8);
    background: var(--color-border);
  }

  .supported {
    margin-top: var(--space-6);
    display: grid;
    gap: var(--space-3);
  }

  /* Horizontal, wrapping strip of supported vendors; each links to create. */
  .supported-list {
    list-style: none;
    margin: 0;
    padding: 0;
    display: flex;
    flex-wrap: wrap;
    gap: var(--space-3);
  }

  .supported-item {
    display: inline-flex;
    align-items: center;
    gap: var(--space-2);
    padding: 8px 14px 8px 10px;
    border: 1px solid var(--color-border);
    border-radius: var(--radius-pill);
    background: var(--color-surface);
    font-size: 13px;
    font-weight: 600;
    color: var(--color-text-primary);
    white-space: nowrap;
    text-decoration: none;
    cursor: pointer;
    transition: background 0.12s ease, border-color 0.12s ease;
  }

  .supported-item:hover {
    background: var(--color-surface-hover);
    border-color: var(--color-text-secondary);
  }

  .supported-icon {
    width: 24px;
    height: 24px;
    object-fit: contain;
    flex-shrink: 0;
  }

  .supported-icon-placeholder {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 24px;
    height: 24px;
    border-radius: var(--radius-sm);
    background: var(--color-surface-alt);
    color: var(--color-text-secondary);
    font-size: 12px;
    font-weight: 700;
    flex-shrink: 0;
  }

  .supported-label {
    line-height: 1;
  }

  .section-header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: var(--space-3);
  }

  .empty-card {
    display: grid;
    gap: var(--space-4);
    justify-items: center;
    padding: var(--space-12);
    border: 1px dashed var(--color-border);
    border-radius: var(--radius-md);
    text-align: center;
  }

  .table-wrap {
    overflow: hidden;
  }

  .provider-table {
    width: 100%;
    border-collapse: collapse;
    font-size: 13px;
    table-layout: fixed;
  }

  .provider-table thead th {
    padding: 12px 16px;
    background: var(--color-surface-alt);
    color: var(--color-text-secondary);
    font-size: var(--text-caption-size);
    font-weight: 600;
    letter-spacing: 0.06em;
    text-transform: uppercase;
    text-align: left;
  }

  .provider-table thead th.icon-col {
    width: 64px;
  }

  .provider-table thead th.actions-col {
    width: 100px;
  }

  .provider-table thead th:nth-child(2),
  .provider-table thead th:nth-child(3) {
    width: 180px;
  }

  .provider-table thead th:nth-child(4) {
    width: 140px;
  }

  .actions-cell {
    text-align: right;
    white-space: nowrap;
  }

  .row-action {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    padding: 6px 12px;
    border: 1px solid var(--color-border);
    border-radius: var(--radius-md);
    color: var(--color-text-primary);
    background: var(--color-surface);
    font-size: 12px;
    font-weight: 600;
    text-decoration: none;
  }

  .row-action:hover {
    background: var(--color-surface-hover);
    border-color: var(--color-text-secondary);
  }

  .provider-table tbody td {
    padding: 14px 16px;
    border-bottom: 1px solid var(--color-border);
    vertical-align: top;
  }

  .provider-table tbody tr:last-child td {
    border-bottom: none;
  }

  .icon-cell {
    width: 64px;
  }

  .provider-icon {
    display: block;
    width: 36px;
    height: 36px;
    border-radius: var(--radius-sm);
    object-fit: contain;
    background: transparent;
    padding: 4px;
  }

  .provider-icon-placeholder {
    display: block;
    width: 36px;
    height: 36px;
    border-radius: var(--radius-sm);
    background: var(--color-surface-alt);
  }

  /* Dark mode: provider logos are mostly dark/monochrome and wash out on the
     dark surface — sit them on a white "logo chip" so they stay legible.
     box-sizing keeps the icon box the same size as in light mode. */
  :global(:root[data-mode='dark']) .supported-icon {
    background: #ffffff;
    border-radius: var(--radius-sm);
    padding: 3px;
    box-sizing: border-box;
    box-shadow: 0 0 0 1px var(--color-border);
  }

  :global(:root[data-mode='dark']) .provider-icon {
    background: #ffffff;
    box-shadow: 0 0 0 1px var(--color-border);
  }

  .chip-row {
    display: flex;
    flex-wrap: wrap;
    gap: 4px;
  }

  .chip {
    display: inline-flex;
    align-items: center;
    padding: 4px 10px;
    border-radius: var(--radius-pill);
    background: var(--color-surface-alt);
    color: var(--color-text-primary);
    font-size: 11px;
    font-weight: 600;
  }

  .chip-default {
    background: color-mix(in srgb, var(--color-accent) 16%, transparent);
    color: var(--color-accent);
  }

  .chip-active {
    background: color-mix(in srgb, var(--color-success) 16%, transparent);
    color: var(--color-success);
  }

  .chip-inactive {
    background: var(--color-surface-alt);
    color: var(--color-text-secondary);
  }

  .config-list {
    list-style: none;
    margin: 0;
    padding: 0;
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
  }

  .config-item {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    padding: 4px 10px;
    border: 1px solid var(--color-border);
    border-radius: var(--radius-pill);
    background: var(--color-surface);
    font-size: 12px;
    max-width: 100%;
  }

  .config-key {
    color: var(--color-text-secondary);
    font-weight: 600;
  }

  .config-value {
    font-family: var(--font-mono);
    color: var(--color-text-primary);
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    max-width: 320px;
  }

  .config-value.secret {
    letter-spacing: 0.15em;
    color: var(--color-text-secondary);
  }
</style>
