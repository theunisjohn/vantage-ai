<script lang="ts">
  import { page } from '$app/state';
  import ConsoleShell from '$lib/components/console/ConsoleShell.svelte';
  import ConnectorForm from '$lib/components/dataconnectors/ConnectorForm.svelte';
  import type { PageData, ActionData } from './$types';

  let { data, form }: { data: PageData; form: ActionData } = $props();

  const role = $derived(data.role);
  const navitems = $derived(role?.navitems ?? []);
  const catalogue = $derived(data.catalogue ?? []);
  // Deep-link support: /dataconnectors/new?vendor=s3 pre-selects that vendor.
  const initialVendor = $derived(page.url.searchParams.get('vendor'));
</script>

<svelte:head>
  <title>New Data Connector · Vantage</title>
</svelte:head>

<ConsoleShell {navitems} activeId="dataconnectors">
  <header class="page-header">
    <p class="eyebrow">
      <a class="breadcrumb-link" href="/dataconnectors">Data Connectors</a>
      <span aria-hidden="true">→ New</span>
    </p>
    <h1 class="page-title">Create a connector</h1>
    <p class="page-lead muted">
      Pick a connector type and provide its credentials. The form fields are pulled from the
      backend catalogue, so each vendor shows only the keys it actually needs.
    </p>
  </header>

  <div class="canvas-divider"></div>

  <ConnectorForm
    mode="create"
    {catalogue}
    action="?/create"
    formError={form ?? null}
    {initialVendor}
  />
</ConsoleShell>

<style>
  .page-header {
    display: grid;
    gap: var(--space-2);
    max-width: var(--content-max-width);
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

  .canvas-divider {
    height: 1px;
    margin: var(--space-6) 0 var(--space-8);
    background: var(--color-border);
  }
</style>
