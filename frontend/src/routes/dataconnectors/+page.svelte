<script lang="ts">
  import ConsoleShell from '$lib/components/console/ConsoleShell.svelte';
  import { resolveCatalogueIcon, resolveVendorIcon } from '$lib/dataconnectors/icons';
  import type { DataConnectorCatalogueEntry } from '$lib/types/dataconnector';
  import type { PageData } from './$types';

  let { data }: { data: PageData } = $props();

  const role = $derived(data.role);
  const navitems = $derived(role?.navitems ?? []);
  const catalogue = $derived(data.catalogue ?? []);
  const connectors = $derived(data.connectors ?? []);

  function vendorEntry(key: string): DataConnectorCatalogueEntry | undefined {
    return catalogue.find((entry) => entry.key === key);
  }

  function vendorLabel(key: string) {
    return vendorEntry(key)?.display_label ?? key;
  }

  function isSecretField(vendor: string, fieldKey: string): boolean {
    const spec = vendorEntry(vendor);
    if (!spec) return false;
    const allFields = [
      ...spec.required_credentials_fields,
      ...spec.optional_credentials_fields
    ];
    return allFields.some(
      (field) => field.key === fieldKey && field.field_type === 'password'
    );
  }

  function fieldLabel(vendor: string, fieldKey: string): string {
    const spec = vendorEntry(vendor);
    const match = spec
      ? [
          ...spec.required_credentials_fields,
          ...spec.optional_credentials_fields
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
</script>

<svelte:head>
  <title>Data Connectors · Vantage</title>
</svelte:head>

<ConsoleShell {navitems} activeId="dataconnectors">
  <header class="page-header">
    <div class="page-header-text stack-2">
      <p class="eyebrow">Knowledge → Data Connectors</p>
      <h1 class="page-title">Data Connectors</h1>
      <p class="page-lead muted">
        Wire Vantage to upstream stores. Connectors hold credentials; data sources scope what
        gets ingested from a given connector.
      </p>
    </div>
    <a class="primary-button accent page-header-action" href="/dataconnectors/new">
      <span class="button-plus" aria-hidden="true">+</span>
      <span>Create new</span>
    </a>
  </header>

  {#if catalogue.length > 0}
    <section class="supported">
      <p class="eyebrow">Supported Connectors</p>
      <ul class="supported-list">
        {#each catalogue as entry (entry.key)}
          {@const iconSrc = resolveCatalogueIcon(entry)}
          <li>
            <a
              class="supported-item"
              href={`/dataconnectors/new?vendor=${encodeURIComponent(entry.key)}`}
              title={`Create a ${entry.display_label ?? entry.key} connector`}
            >
              {#if iconSrc}
                <img class="supported-icon" src={iconSrc} alt="" />
              {:else}
                <span class="supported-icon-placeholder" aria-hidden="true">
                  {(entry.display_label ?? entry.key).charAt(0).toUpperCase()}
                </span>
              {/if}
              <span class="supported-label">{entry.display_label ?? entry.key}</span>
            </a>
          </li>
        {/each}
      </ul>
    </section>
  {/if}

  <div class="canvas-divider"></div>

  <section class="stack-4">
    <div class="section-header">
      <p class="eyebrow">Configured Connectors</p>
      <span class="muted">{connectors.length} total</span>
    </div>

    {#if connectors.length === 0}
      <article class="empty-card">
        <p class="muted">No connectors configured yet.</p>
        <a class="primary-button accent" href="/dataconnectors/new">
          <span class="button-plus" aria-hidden="true">+</span>
          <span>Create your first connector</span>
        </a>
      </article>
    {:else}
      <div class="table-wrap card">
        <table class="connector-table">
          <thead>
            <tr>
              <th class="icon-col" aria-label="Icon"></th>
              <th>Name</th>
              <th>Vendor</th>
              <th>Configuration</th>
              <th class="actions-col" aria-label="Actions"></th>
            </tr>
          </thead>
          <tbody>
            {#each connectors as connector (connector.id)}
              {@const iconSrc = resolveVendorIcon(connector.vendor, catalogue)}
              {@const entries = configEntries(connector.vendor, connector.config)}
              <tr>
                <td class="icon-cell">
                  {#if iconSrc}
                    <img class="vendor-icon" src={iconSrc} alt={vendorLabel(connector.vendor)} />
                  {:else}
                    <span class="vendor-icon-placeholder" aria-hidden="true"></span>
                  {/if}
                </td>
                <td>
                  <strong>{connector.name}</strong>
                </td>
                <td>{vendorLabel(connector.vendor)}</td>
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
                    href={`/dataconnectors/${connector.id}/edit`}
                    aria-label={`Edit ${connector.name}`}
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

  /* Horizontal, scrollable strip of every supported connector type. */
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

  .connector-table {
    width: 100%;
    border-collapse: collapse;
    font-size: 13px;
    table-layout: fixed;
  }

  .connector-table thead th {
    padding: 12px 16px;
    background: var(--color-surface-alt);
    color: var(--color-text-secondary);
    font-size: var(--text-caption-size);
    font-weight: 600;
    letter-spacing: 0.06em;
    text-transform: uppercase;
    text-align: left;
  }

  .connector-table thead th.icon-col {
    width: 64px;
  }

  .connector-table thead th.actions-col {
    width: 100px;
  }

  .connector-table thead th:nth-child(2),
  .connector-table thead th:nth-child(3) {
    width: 200px;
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

  .connector-table tbody td {
    padding: 14px 16px;
    border-bottom: 1px solid var(--color-border);
    vertical-align: top;
  }

  .connector-table tbody tr:last-child td {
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

  .identifier {
    font-family: var(--font-mono);
    font-size: 12px;
    margin-top: 2px;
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
