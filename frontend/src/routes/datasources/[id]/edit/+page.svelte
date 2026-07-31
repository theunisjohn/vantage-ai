<script lang="ts">
  import ConsoleShell from '$lib/components/console/ConsoleShell.svelte';
  import DataSourceForm from '$lib/components/dataconnectors/DataSourceForm.svelte';
  import type { PageData, ActionData } from './$types';

  let { data, form }: { data: PageData; form: ActionData } = $props();

  const role = $derived(data.role);
  const navitems = $derived(role?.navitems ?? []);
  const catalogue = $derived(data.catalogue ?? []);
  const connectors = $derived(data.connectors ?? []);
  const source = $derived(data.source);
</script>

<svelte:head>
  <title>Edit {source.name} · Vantage</title>
</svelte:head>

<ConsoleShell {navitems} activeId="datasources">
  <header class="page-header">
    <p class="eyebrow">
      <a class="breadcrumb-link" href="/datasources">Data Sources</a>
      <span aria-hidden="true">→ Edit</span>
    </p>
    <h1 class="page-title">{source.name}</h1>
    <p class="page-lead muted">
      Update the display name, scope, or config. Connector cannot be changed; password
      fields stay set unless you fill them in again.
    </p>
  </header>

  <DataSourceForm
    mode="edit"
    {catalogue}
    {connectors}
    {source}
    action="?/update"
    formError={form ?? null}
  />

  <section class="danger-zone">
    <div class="stack-2">
      <h3 class="section-title">Danger zone</h3>
      <p class="muted">
        Deleting a data source removes its ingestions and workspace links. This cannot be undone.
      </p>
    </div>
    <form
      method="POST"
      action="?/delete"
      onsubmit={(e) => {
        if (!confirm(`Delete data source "${source.name}"? This cannot be undone.`)) {
          e.preventDefault();
        }
      }}
    >
      <button class="ghost-button danger-button" type="submit">Delete data source</button>
    </form>
  </section>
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

  .danger-zone {
    margin-top: var(--space-8);
    padding: var(--space-6);
    border: 1px solid var(--color-border);
    border-radius: var(--radius-md);
    display: grid;
    gap: var(--space-4);
  }

  .danger-button {
    color: var(--color-danger);
    border-color: color-mix(in srgb, var(--color-danger) 30%, var(--color-border));
  }

  .danger-button:hover {
    background: color-mix(in srgb, var(--color-danger) 8%, transparent);
  }
</style>
