<script lang="ts">
  import ConsoleShell from '$lib/components/console/ConsoleShell.svelte';
  import ConnectorForm from '$lib/components/dataconnectors/ConnectorForm.svelte';
  import type { PageData, ActionData } from './$types';

  let { data, form }: { data: PageData; form: ActionData } = $props();

  const role = $derived(data.role);
  const navitems = $derived(role?.navitems ?? []);
  const catalogue = $derived(data.catalogue ?? []);
  const connector = $derived(data.connector);
</script>

<svelte:head>
  <title>Edit {connector.name} · Vantage</title>
</svelte:head>

<ConsoleShell {navitems} activeId="dataconnectors">
  <header class="page-header">
    <p class="eyebrow">
      <a class="breadcrumb-link" href="/dataconnectors">Data Connectors</a>
      <span aria-hidden="true">→ Edit</span>
    </p>
    <h1 class="page-title">{connector.name}</h1>
    <p class="page-lead muted">
      Update the display name or rotate credentials. Password fields stay set unless you fill
      them in again. Vendor cannot be changed.
    </p>
  </header>

  <div class="canvas-divider"></div>

  <ConnectorForm
    mode="edit"
    {catalogue}
    {connector}
    action="?/update"
    formError={form ?? null}
  />

  <section class="danger-zone">
    <div class="stack-2">
      <h3 class="section-title">Danger zone</h3>
      <p class="muted">
        Deleting a connector is permanent. Any data sources using it must be removed first.
      </p>
    </div>
    <form
      method="POST"
      action="?/delete"
      onsubmit={(e) => {
        if (!confirm(`Delete connector "${connector.name}"? This cannot be undone.`)) {
          e.preventDefault();
        }
      }}
    >
      <button class="ghost-button danger-button" type="submit">Delete connector</button>
    </form>
  </section>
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
