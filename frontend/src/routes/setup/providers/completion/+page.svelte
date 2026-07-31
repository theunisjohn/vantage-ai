<script lang="ts">
  import ProviderFormInitial from '$lib/components/llmproviders/ProviderFormInitial.svelte';
  import type { PageData, ActionData } from './$types';
  import logo from '$lib/assets/vantage_logo2.png';

  let { data, form }: { data: PageData; form: ActionData } = $props();

  const catalogue = $derived(data.catalogue ?? []);
</script>

<svelte:head>
  <title>Completion Provider Setup</title>
</svelte:head>

  <main class="journey-shell">
    <section class="page-wrap stack-6">
      <div class="brand">
        <img class="brand-logo" src={logo} alt="Vantage logo" />
        <div class="brand-text">
          <span class="brand-name">Vantage.ai</span>
          <span class="brand-eyebrow">Enterprise Console</span>
        </div>
      </div>
    <div class="stack-3">
      <p class="eyebrow">AI Provider Setup</p>
      <h1 class="page-title">Configure the primary completion provider.</h1>
      <p class="muted">
        Pick a provider and supply its credentials. The form fields come from the backend
        registry, so each provider exposes only the keys it actually needs.
      </p>
    </div>

    <ProviderFormInitial
      mode="create"
      {catalogue}
      llmType="completion"
      action="?/create"
      formError={form ?? null}
      cancelHref="/setup/admin"
    />
  </section>
</main>
<style>

  .brand {
    display: flex;
    align-items: center;
    justify-content: flex-end;
    gap: var(--space-3);
  }

  /* Anchor variant used for non-consumer roles. Inherits text color so the
     brand-name doesn't switch to the default link blue; a subtle padding +
     hover-bg signals it's interactive without competing with the user menu. */
  .brand-link {
    color: inherit;
    text-decoration: none;
    padding: 4px 8px;
    margin: -4px -8px;
    border-radius: var(--radius-md);
  }

  .brand-link:hover {
    background: var(--color-surface-hover);
  }

  .brand-link:focus-visible {
    outline: 2px solid var(--color-accent);
    outline-offset: 2px;
  }

  .brand-logo {
    width: 45px;
    height: 45px;
    object-fit: contain;
  }

  .brand-text {
    display: flex;
    flex-direction: column;
    line-height: 1.1;
  }

  .brand-name {
    font-weight: 700;
    font-size: 18px;
  }

  .brand-eyebrow {
    color: var(--color-text-secondary);
    font-size: var(--text-caption-size);
    line-height: var(--text-caption-lh);
  }


</style>