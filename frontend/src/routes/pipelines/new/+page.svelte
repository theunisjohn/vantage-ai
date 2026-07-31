<script lang="ts">
  import ConsoleShell from '$lib/components/console/ConsoleShell.svelte';
  import type { DataSource } from '$lib/types/dataconnector';
  import type { PageData, ActionData } from './$types';

  let { data, form }: { data: PageData; form: ActionData } = $props();

  const role = $derived(data.role);
  const navitems = $derived(role?.navitems ?? []);
  const sources = $derived<DataSource[]>(data.sources ?? []);

  // Restore form values on a validation-error re-render.
  // svelte-ignore state_referenced_locally
  const initialValues =
    (form as { values?: { data_source_id?: string; recursive?: boolean } } | null)
      ?.values ?? null;
  let dataSourceId = $state(initialValues?.data_source_id ?? '');
  let recursive = $state(initialValues?.recursive ?? false);

  $effect(() => {
    if (!dataSourceId && sources.length > 0) {
      dataSourceId = sources[0].id;
    }
  });
</script>

<svelte:head>
  <title>New pipeline · Vantage</title>
</svelte:head>

<ConsoleShell {navitems} activeId="pipelines">
  <header class="page-header">
    <p class="eyebrow">
      <a class="breadcrumb-link" href="/pipelines">Pipelines</a>
      <span aria-hidden="true">→ New</span>
    </p>
    <h1 class="page-title">New pipeline</h1>
    <p class="page-lead muted">
      Pick a data source and set how its contents are prepared. You'll wire up
      the actual pipelines (rag / graph / tabular) on the canvas after saving.
    </p>
  </header>

  <div class="canvas-divider"></div>

  <form class="form card" method="POST" action="?/create">
    {#if form?.message}
      <p class="form-error">{form.message}</p>
    {/if}

    <label class="field-block">
      <span class="field-label">Data source</span>
      <select
        class="field"
        name="data_source_id"
        bind:value={dataSourceId}
        required
        disabled={sources.length === 0}
      >
        {#if sources.length === 0}
          <option value="">— no data sources configured —</option>
        {:else}
          {#each sources as src (src.id)}
            <option value={src.id}>{src.name}</option>
          {/each}
        {/if}
      </select>
      {#if sources.length === 0}
        <span class="muted">
          Create a <a href="/datasources/new">data source</a> first; you'll come back here to set up its pipelines.
        </span>
      {/if}
    </label>

    <label class="checkbox-row">
      <input
        type="checkbox"
        name="recursive"
        checked={recursive}
        onchange={(e) => (recursive = (e.currentTarget as HTMLInputElement).checked)}
      />
      <span>
        <strong>Recursive</strong>
        <span class="muted">
          Walk sub-directories of the data source when listing files. Off by
          default — only the top level is scanned.
        </span>
      </span>
    </label>

    <div class="actions">
      <a class="ghost-button" href="/pipelines">Cancel</a>
      <button
        class="primary-button accent"
        type="submit"
        disabled={sources.length === 0 || !dataSourceId}
      >Create &amp; open canvas</button>
    </div>
  </form>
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
  .breadcrumb-link:hover { color: var(--color-text-primary); }
  .page-lead { margin: 0; font-size: 15px; }
  .canvas-divider {
    height: 1px;
    margin: var(--space-6) 0 var(--space-8);
    background: var(--color-border);
  }
  .form {
    display: grid;
    gap: var(--space-5);
    padding: var(--space-6);
    max-width: 640px;
  }
  .form-error {
    margin: 0;
    padding: var(--space-3) var(--space-4);
    border-radius: var(--radius-md);
    background: color-mix(in srgb, var(--color-danger) 10%, white);
    color: var(--color-danger);
  }
  .field-block { display: grid; gap: 6px; }
  .field-label { font-size: 13px; font-weight: 600; }
  .checkbox-row {
    display: grid;
    grid-template-columns: auto 1fr;
    align-items: start;
    gap: var(--space-3);
    padding: var(--space-3);
    border: 1px solid var(--color-border);
    border-radius: var(--radius-md);
  }
  .checkbox-row span { display: grid; gap: 2px; }
  .checkbox-row .muted { font-size: 12px; }
  .actions {
    display: flex;
    justify-content: flex-end;
    gap: var(--space-3);
  }
</style>
