<script lang="ts">
  import ConsoleShell from '$lib/components/console/ConsoleShell.svelte';
  import ProviderForm from '$lib/components/llmproviders/ProviderForm.svelte';
  import type { PageData, ActionData } from './$types';

  let { data, form }: { data: PageData; form: ActionData } = $props();

  const role = $derived(data.role);
  const navitems = $derived(role?.navitems ?? []);
  const catalogue = $derived(data.catalogue ?? []);
  const provider = $derived(data.provider);
</script>

<svelte:head>
  <title>Edit {provider.name} · Vantage</title>
</svelte:head>

<ConsoleShell {navitems} activeId="embedding">
  <header class="page-header">
    <p class="eyebrow">
      <a class="breadcrumb-link" href="/embedding">Embedding Providers</a>
      <span aria-hidden="true">→ Edit</span>
    </p>
    <h1 class="page-title">{provider.name}</h1>
    <p class="page-lead muted">
      Update the display name, rotate credentials, or toggle activation. Password fields
      stay set unless you fill them in again. Provider type cannot be changed.
    </p>
  </header>

  <div class="canvas-divider"></div>

  <ProviderForm
    mode="edit"
    {catalogue}
    {provider}
    llmType="embedding"
    action="?/update"
    formError={form ?? null}
  />

  {#if provider.is_fixed}
    <section class="danger-zone">
      <div class="stack-2">
        <h3 class="section-title">Fixed provider</h3>
        <p class="muted">
          This embedding provider is part of the system setup and cannot be deleted.
        </p>
      </div>
    </section>
  {:else}
    <section class="danger-zone">
      <div class="stack-2">
        <h3 class="section-title">Danger zone</h3>
        <p class="muted">
          Deleting a provider is permanent. Any ingestion pipeline pointing at it will fail
          until it is replaced.
        </p>
      </div>
      <form
        method="POST"
        action="?/delete"
        onsubmit={(e) => {
          if (!confirm(`Delete provider "${provider.name}"? This cannot be undone.`)) {
            e.preventDefault();
          }
        }}
      >
        <button class="ghost-button danger-button" type="submit">Delete provider</button>
      </form>
    </section>
  {/if}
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

  .section-title {
    font-size: 14px;
    font-weight: 600;
    margin: 0;
  }

  .danger-button {
    color: var(--color-danger);
    border-color: color-mix(in srgb, var(--color-danger) 30%, var(--color-border));
  }

  .danger-button:hover {
    background: color-mix(in srgb, var(--color-danger) 8%, transparent);
  }
</style>
