<script lang="ts">
  import ConsoleShell from '$lib/components/console/ConsoleShell.svelte';
  import type { PageData } from './$types';

  let { data }: { data: PageData } = $props();

  const role = $derived(data.role);
  const navitems = $derived(role?.navitems ?? []);
  const workspaces = $derived(data.workspaces ?? []);

  function formatDate(iso: string): string {
    if (!iso) return '—';
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return iso;
    return d.toLocaleString(undefined, {
      year: 'numeric',
      month: 'short',
      day: 'numeric',
      hour: '2-digit',
      minute: '2-digit'
    });
  }
</script>

<svelte:head>
  <title>Workspaces · Vantage</title>
</svelte:head>

<ConsoleShell {navitems} activeId="workspaces">
  <header class="page-header">
    <div class="page-header-text stack-2">
      <p class="eyebrow">Agent Builder → Workspaces</p>
      <h1 class="page-title">Workspaces</h1>
      <p class="page-lead muted">
        Each workspace ties together its providers, skills, data sources, and prompt
        stores. Open one to edit it in the builder canvas.
      </p>
    </div>
  </header>

  <div class="canvas-divider"></div>

  <section class="stack-4">
    <div class="section-header">
      <p class="eyebrow">Configured Workspaces</p>
      <span class="muted">{workspaces.length} total</span>
    </div>

    {#if workspaces.length === 0}
      <article class="empty-card">
        <p class="muted">No workspaces yet.</p>
      </article>
    {:else}
      <div class="table-wrap card">
        <table class="workspace-table">
          <thead>
            <tr>
              <th>Name</th>
              <th>Slug</th>
              <th>Description</th>
              <th>Created</th>
              <th>Updated</th>
              <th class="actions-col" aria-label="Actions"></th>
            </tr>
          </thead>
          <tbody>
            {#each workspaces as workspace (workspace.id)}
              <tr>
                <td>
                  <strong>{workspace.name}</strong>
                </td>
                <td>
                  <span class="slug">{workspace.slug}</span>
                </td>
                <td>
                  {#if workspace.description}
                    <span class="description">{workspace.description}</span>
                  {:else}
                    <span class="muted">—</span>
                  {/if}
                </td>
                <td>
                  <span class="timestamp">{formatDate(workspace.created_at)}</span>
                </td>
                <td>
                  <span class="timestamp">{formatDate(workspace.updated_at)}</span>
                </td>
                <td class="actions-cell">
                  <a
                    class="row-action"
                    href={`/agentbuilder/${workspace.id}`}
                    aria-label={`Edit ${workspace.name}`}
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

  .workspace-table {
    width: 100%;
    border-collapse: collapse;
    font-size: 13px;
    table-layout: fixed;
  }

  .workspace-table thead th {
    padding: 12px 16px;
    background: var(--color-surface-alt);
    color: var(--color-text-secondary);
    font-size: var(--text-caption-size);
    font-weight: 600;
    letter-spacing: 0.06em;
    text-transform: uppercase;
    text-align: left;
  }

  .workspace-table thead th:nth-child(1) {
    width: 200px;
  }

  .workspace-table thead th:nth-child(2) {
    width: 160px;
  }

  .workspace-table thead th:nth-child(4),
  .workspace-table thead th:nth-child(5) {
    width: 160px;
  }

  .workspace-table thead th.actions-col {
    width: 80px;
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

  .workspace-table tbody td {
    padding: 14px 16px;
    border-bottom: 1px solid var(--color-border);
    vertical-align: top;
  }

  .workspace-table tbody tr:last-child td {
    border-bottom: none;
  }

  .slug {
    font-family: var(--font-mono);
    font-size: 12px;
    color: var(--color-text-secondary);
  }

  .description {
    color: var(--color-text-primary);
    display: -webkit-box;
    -webkit-line-clamp: 2;
    line-clamp: 2;
    -webkit-box-orient: vertical;
    overflow: hidden;
  }

  .timestamp {
    color: var(--color-text-secondary);
    font-size: 12px;
    white-space: nowrap;
  }
</style>
