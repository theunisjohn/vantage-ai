<script lang="ts">
  import { page } from '$app/state';
  import ConsoleShell from '$lib/components/console/ConsoleShell.svelte';
  import ProviderForm from '$lib/components/llmproviders/ProviderForm.svelte';
  import type { PageData, ActionData } from './$types';

  let { data, form }: { data: PageData; form: ActionData } = $props();

  const role = $derived(data.role);
  const navitems = $derived(role?.navitems ?? []);
  const catalogue = $derived(data.catalogue ?? []);
  // Deep-link support: /embedding/new?vendor=openai pre-selects that provider.
  const initialVendor = $derived(page.url.searchParams.get('vendor'));
</script>

<svelte:head>
  <title>New Embedding Provider · Vantage</title>
</svelte:head>

<ConsoleShell {navitems} activeId="embedding">
  <header class="page-header">
    <p class="eyebrow">
      <a class="breadcrumb-link" href="/embedding">Embedding Providers</a>
      <span aria-hidden="true">→ New</span>
    </p>
    <h1 class="page-title">Add a provider</h1>
    <p class="page-lead muted">
      Pick a provider that supports embeddings and supply its credentials. Only providers
      with embedding support are listed.
    </p>
  </header>

  <div class="canvas-divider"></div>

  <ProviderForm
    mode="create"
    {catalogue}
    llmType="embedding"
    action="?/create"
    formError={form ?? null}
    initialKey={initialVendor}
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
