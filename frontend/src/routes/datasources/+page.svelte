<script lang="ts">
  import ConsoleShell from '$lib/components/console/ConsoleShell.svelte';
  import { resolveVendorIcon } from '$lib/dataconnectors/icons';
  import { supportedFileTypes } from '$lib/dataconnectors/filetypes';
  import type {
    DataConnector,
    DataConnectorCatalogueEntry,
    Ingestion,
    IngestionPolicy
  } from '$lib/types/dataconnector';
  import type { PageData } from './$types';

  let { data }: { data: PageData } = $props();

  const role = $derived(data.role);
  const navitems = $derived(role?.navitems ?? []);
  const catalogue = $derived(data.catalogue ?? []);
  const connectors = $derived(data.connectors ?? []);
  const sources = $derived(data.sources ?? []);
  const ingestions = $derived(data.ingestions ?? []);
  // Supported data types (file types), derived from the catalogue's
  // data_source.supported_file_types — auto-updates with the registry.
  const fileTypes = $derived(supportedFileTypes(catalogue));

  function connectorById(id: string): DataConnector | undefined {
    return connectors.find((c) => c.id === id);
  }

  function vendorEntry(key: string): DataConnectorCatalogueEntry | undefined {
    return catalogue.find((entry) => entry.key === key);
  }

  function vendorLabel(key: string) {
    return vendorEntry(key)?.display_label ?? key;
  }

  function isSecretField(vendor: string, fieldKey: string): boolean {
    const spec = vendorEntry(vendor)?.data_source;
    if (!spec) return false;
    const allFields = [
      ...spec.required_config_fields,
      ...spec.optional_config_fields
    ];
    return allFields.some(
      (field) => field.key === fieldKey && field.field_type === 'password'
    );
  }

  function fieldLabel(vendor: string, fieldKey: string): string {
    const spec = vendorEntry(vendor)?.data_source;
    const match = spec
      ? [
          ...spec.required_config_fields,
          ...spec.optional_config_fields
        ].find((field) => field.key === fieldKey)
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
    vendor: string,
    config: Record<string, unknown> | null | undefined
  ) {
    if (!config) return [];
    return Object.entries(config).map(([key, value]) => ({
      key,
      label: fieldLabel(vendor, key),
      display: isSecretField(vendor, key) ? '••••••••' : formatValue(value),
      secret: isSecretField(vendor, key)
    }));
  }

  function policiesForSource(sourceId: string): IngestionPolicy[] {
    const matched = ingestions.filter((i: Ingestion) => i.data_source_id === sourceId);
    const policies = new Set<IngestionPolicy>(matched.map((i) => i.ingestion_policy));
    return Array.from(policies);
  }
</script>

<svelte:head>
  <title>Data Sources · Vantage</title>
</svelte:head>

<ConsoleShell {navitems} activeId="datasources">
  <header class="page-header">
    <div class="page-header-text stack-2">
      <p class="eyebrow">Knowledge → Data Sources</p>
      <h1 class="page-title">Data Sources</h1>
      <p class="page-lead muted">
        A data source scopes what gets ingested from a connector — a bucket prefix, a
        Confluence space, a folder path. Ingestion policy is set per ingestion, not per
        source.
      </p>
    </div>
    <a class="primary-button accent page-header-action" href="/datasources/new">
      <span class="button-plus" aria-hidden="true">+</span>
      <span>Create new</span>
    </a>
  </header>

  {#if fileTypes.length > 0}
    <section class="supported">
      <p class="eyebrow">Supported Data Types</p>
      <ul class="supported-list">
        {#each fileTypes as ft (ft.key)}
          <li class="supported-item" title={ft.label}>
            <!-- eslint-disable-next-line svelte/no-at-html-tags -->
            <span class="supported-icon">{@html ft.icon}</span>
            <span class="supported-label">{ft.label}</span>
          </li>
        {/each}
      </ul>
    </section>
  {/if}

  <div class="canvas-divider"></div>

  <section class="stack-4">
    <div class="section-header">
      <p class="eyebrow">Configured Sources</p>
      <span class="muted">{sources.length} total</span>
    </div>

    {#if sources.length === 0}
      <article class="empty-card">
        <p class="muted">No data sources configured yet.</p>
        <a class="primary-button accent" href="/datasources/new">
          <span class="button-plus" aria-hidden="true">+</span>
          <span>Create your first data source</span>
        </a>
      </article>
    {:else}
      <div class="table-wrap card">
        <table class="source-table">
          <thead>
            <tr>
              <th class="icon-col" aria-label="Icon"></th>
              <th>Name</th>
              <th>Connector</th>
              <th>Ingestion policy</th>
              <th>Configuration</th>
              <th class="actions-col" aria-label="Actions"></th>
            </tr>
          </thead>
          <tbody>
            {#each sources as source (source.id)}
              {@const connector = connectorById(source.data_connector_id)}
              {@const vendor = connector?.vendor ?? ''}
              {@const iconSrc = resolveVendorIcon(vendor, catalogue)}
              {@const entries = configEntries(vendor, source.config)}
              {@const policies = policiesForSource(source.id)}
              <tr>
                <td class="icon-cell">
                  {#if iconSrc}
                    <img class="vendor-icon" src={iconSrc} alt={vendorLabel(vendor)} />
                  {:else}
                    <span class="vendor-icon-placeholder" aria-hidden="true"></span>
                  {/if}
                </td>
                <td>
                  <strong>{source.name}</strong>
                </td>
                <td>
                  {#if connector}
                    <div class="stack-mini">
                      <strong>{connector.name}</strong>
                      <span class="muted">{vendorLabel(connector.vendor)}</span>
                    </div>
                  {:else}
                    <span class="muted">— missing —</span>
                  {/if}
                </td>
                <td>
                  {#if policies.length === 0}
                    <span class="muted">No ingestions</span>
                  {:else}
                    <div class="chip-row">
                      {#each policies as policy (policy)}
                        <span class="chip policy-{policy}">{policy}</span>
                      {/each}
                    </div>
                  {/if}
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
                    href={`/datasources/${source.id}/edit`}
                    aria-label={`Edit ${source.name}`}
                  >
                    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" aria-hidden="true">
                      <path
                        d="M4 20h4l10-10-4-4L4 16v4Z"
                        stroke="currentColor"
                        stroke-width="1.5"
                        stroke-linejoin="round"
                      />
                      <path d="m13 6 4 4" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" />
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

  /* Horizontal, wrapping strip of every supported data-source type. */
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
  }

  .supported-icon {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 24px;
    height: 24px;
    flex-shrink: 0;
  }

  .supported-icon :global(svg) {
    display: block;
    width: 24px;
    height: 24px;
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
    overflow-x: auto;
  }

  .source-table {
    width: 100%;
    border-collapse: collapse;
    font-size: 13px;
  }

  .source-table thead th {
    padding: 12px 16px;
    background: var(--color-surface-alt);
    color: var(--color-text-secondary);
    font-size: var(--text-caption-size);
    font-weight: 600;
    letter-spacing: 0.06em;
    text-transform: uppercase;
    text-align: left;
    white-space: nowrap;
  }

  .source-table thead th.icon-col {
    width: 64px;
  }

  .source-table thead th.actions-col {
    width: 100px;
  }

  .actions-cell {
    text-align: right;
    white-space: nowrap;
  }

  .source-table tbody td {
    padding: 14px 16px;
    border-bottom: 1px solid var(--color-border);
    vertical-align: top;
  }

  .source-table tbody tr:last-child td {
    border-bottom: none;
  }

  .icon-cell {
    width: 64px;
  }

  .vendor-icon {
    display: block;
    width: 36px;
    height: 36px;
    border-radius: var(--radius-sm);
    object-fit: contain;
    background: transparent;
    padding: 4px;
  }

  .vendor-icon-placeholder {
    display: block;
    width: 36px;
    height: 36px;
    border-radius: var(--radius-sm);
    background: var(--color-surface-alt);
  }

  .stack-mini {
    display: grid;
    gap: 2px;
  }

  .stack-mini .muted {
    font-size: 12px;
  }

  .mono {
    font-family: var(--font-mono);
    color: var(--color-text-secondary);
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

  .chip-row {
    display: flex;
    flex-wrap: wrap;
    gap: 4px;
  }

  .chip.policy-reingest {
    background: color-mix(in srgb, var(--color-warning) 16%, transparent);
    color: var(--color-warning);
  }

  .chip.policy-skip {
    background: color-mix(in srgb, var(--color-success) 14%, transparent);
    color: var(--color-success);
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
</style>
