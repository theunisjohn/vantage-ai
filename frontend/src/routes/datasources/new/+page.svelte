<script lang="ts">
  import ConsoleShell from '$lib/components/console/ConsoleShell.svelte';
  import DataSourceForm from '$lib/components/dataconnectors/DataSourceForm.svelte';
  import type { PageData, ActionData } from './$types';

  let { data, form }: { data: PageData; form: ActionData } = $props();

  const role = $derived(data.role);
  const navitems = $derived(role?.navitems ?? []);
  const catalogue = $derived(data.catalogue ?? []);
  const connectors = $derived(data.connectors ?? []);
</script>

<svelte:head>
  <title>New Data Source · Vantage</title>
</svelte:head>

<ConsoleShell {navitems} activeId="datasources">
  <header class="page-header">
    <p class="eyebrow">
      <a class="breadcrumb-link" href="/datasources">Data Sources</a>
      <span aria-hidden="true">→ New</span>
    </p>
    <h1 class="page-title">Create a data source</h1>
    <p class="page-lead muted">
      Pick the connector that owns the credentials, then narrow the scope (bucket prefix,
      Confluence space, etc.). Ingestion policy is set later when you wire an ingestion to
      this source.
    </p>
  </header>

  <DataSourceForm
    mode="create"
    {catalogue}
    {connectors}
    action="?/create"
    formError={form ?? null}
  />
</ConsoleShell>

<style>
  .page-header {
    display: grid;
    gap: var(--space-2);
    max-width: var(--content-max-width);
    margin-bottom: var(--space-6);
  }

  .breadcrumb-link {
    color: var(--color-text-secondary);
    text-decoration: none;
  }

  .breadcrumb-link:hover {
    color: var(--color-text-primary);
  }

  .page-lead {
    margin: 0;
    font-size: 15px;
  }
</style>
