<script lang="ts">
  import { enhance } from '$app/forms';
  import ConsoleShell from '$lib/components/console/ConsoleShell.svelte';
  import type { SecurityGroup } from '$lib/types/group';
  import type { ActionData, PageData } from './$types';

  let { data, form }: { data: PageData; form: ActionData } = $props();

  const role = $derived(data.role);
  const navitems = $derived(role?.navitems ?? []);
  const groups = $derived(data.groups ?? []);
  const errorMessage = $derived(form?.message ?? '');

  const classificationClass: Record<string, string> = {
    UNCLASSIFIED: 'chip-inactive',
    INTERNAL: 'chip-active',
    CONFIDENTIAL: 'chip-default',
    SECRET: 'chip-warning',
    TOP_SECRET: 'chip-danger'
  };

  function classificationLabel(value: string): string {
    return value.replaceAll('_', ' ');
  }

  function subgroupLabel(group: SecurityGroup): string {
    if (!group.parent_group_id) return '—';
    return group.parent_group_name ?? group.parent_group_id;
  }
</script>

<svelte:head>
  <title>Groups · Vantage</title>
</svelte:head>

<ConsoleShell {navitems} activeId="groups">
  <header class="page-header">
    <div class="page-header-text stack-2">
      <p class="eyebrow">Admin → Groups</p>
      <h1 class="page-title">Security Groups</h1>
      <p class="page-lead muted">
        Security groups define workspace access boundaries and classification
        membership for users across the enterprise console.
      </p>
    </div>
    <a class="primary-button accent page-header-action" href="/groups/new">
      <span class="button-plus" aria-hidden="true">+</span>
      <span>Create new</span>
    </a>
  </header>

  <div class="canvas-divider"></div>

  <section class="stack-4">
    <div class="section-header">
      <p class="eyebrow">Configured Groups</p>
      <span class="muted">{groups.length} total</span>
    </div>

    {#if errorMessage}
      <p class="banner error" role="alert">{errorMessage}</p>
    {/if}

    {#if groups.length === 0}
      <article class="empty-card">
        <p class="muted">No groups configured yet.</p>
      </article>
    {:else}
      <div class="table-wrap card">
        <table class="groups-table">
          <thead>
            <tr>
              <th>Name</th>
              <th>Description</th>
              <th>Classification</th>
              <th>Is subgroup of</th>
              <th>Users</th>
              <th>Roles</th>
              <th>Workspaces</th>
              <th>Collections</th>
              <th class="actions-col" aria-label="Actions"></th>
            </tr>
          </thead>
          <tbody>
            {#each groups as group (group.id)}
              {@const visibleRoles = group.roles.slice(0, 5)}
              {@const overflowRoles = group.roles.slice(5)}
              {@const visibleCollections = (group.document_collections ?? []).slice(0, 5)}
              {@const overflowCollections = (group.document_collections ?? []).slice(5)}
              <tr>
                <td>
                  <strong>{group.name}</strong>
                </td>
                <td>
                  {#if group.description}
                    <span class="description">{group.description}</span>
                  {:else}
                    <span class="muted">—</span>
                  {/if}
                </td>
                <td>
                  <span class={`chip ${classificationClass[group.classification_level] ?? 'chip-inactive'}`}>
                    {classificationLabel(group.classification_level)}
                  </span>
                </td>
                <td>
                  <span class:muted={!group.parent_group_id}>{subgroupLabel(group)}</span>
                </td>
                <td>
                  <span class="user-count">{group.user_count}</span>
                </td>
                <td>
                  {#if group.roles.length > 0}
                    <div class="chip-row">
                      {#each visibleRoles as r (r.id)}
                        <span class="chip chip-role" title={`clearance ${r.clearance_level}`}>
                          {r.name}
                        </span>
                      {/each}
                      {#if overflowRoles.length > 0}
                        <span
                          class="chip chip-overflow"
                          title={overflowRoles.map((r) => r.name).join(', ')}
                          aria-label={`${overflowRoles.length} more roles: ${overflowRoles.map((r) => r.name).join(', ')}`}
                        >…</span>
                      {/if}
                    </div>
                  {:else}
                    <span class="muted">—</span>
                  {/if}
                </td>
                <td>
                  {#if group.workspaces.length > 0}
                    <div class="chip-row">
                      {#each group.workspaces as workspace (workspace.id)}
                        <span class="chip chip-default">
                          {workspace.name}
                        </span>
                      {/each}
                    </div>
                  {:else}
                    <span class="muted">—</span>
                  {/if}
                </td>
                <td>
                  {#if visibleCollections.length > 0}
                    <div class="chip-row">
                      {#each visibleCollections as collection (collection.id)}
                        <span class="chip chip-collection">
                          {collection.name}
                        </span>
                      {/each}
                      {#if overflowCollections.length > 0}
                        <span
                          class="chip chip-overflow"
                          title={overflowCollections.map((c) => c.name).join(', ')}
                          aria-label={`${overflowCollections.length} more collections: ${overflowCollections.map((c) => c.name).join(', ')}`}
                        >…</span>
                      {/if}
                    </div>
                  {:else}
                    <span class="muted" title="No collection restriction — group inherits workspace-level access">all</span>
                  {/if}
                </td>
                <td class="actions-cell">
                  <a
                    class="row-action"
                    href={`/groups/${group.id}/edit`}
                    aria-label={`Edit ${group.name}`}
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
                  {#if !group.is_fixed}
                    <form
                      class="row-action-form"
                      method="POST"
                      action="?/delete"
                      use:enhance={({ cancel }) => {
                        if (
                          !confirm(
                            `Delete group "${group.name}"? Members lose its access; this cannot be undone.`
                          )
                        ) {
                          cancel();
                        }
                      }}
                    >
                      <input type="hidden" name="group_id" value={group.id} />
                      <button
                        class="row-action row-action-danger"
                        type="submit"
                        aria-label={`Delete ${group.name}`}
                      >
                        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" aria-hidden="true">
                          <path
                            d="M4 7h16M9 7V5a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v2m3 0-1 13a1 1 0 0 1-1 1H8a1 1 0 0 1-1-1L6 7"
                            stroke="currentColor"
                            stroke-width="1.5"
                            stroke-linecap="round"
                            stroke-linejoin="round"
                          />
                          <path
                            d="M10 11v6m4-6v6"
                            stroke="currentColor"
                            stroke-width="1.5"
                            stroke-linecap="round"
                          />
                        </svg>
                      </button>
                    </form>
                  {/if}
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
    overflow: auto;
  }

  .groups-table {
    width: 100%;
    min-width: 1120px;
    border-collapse: collapse;
    table-layout: fixed;
    font-size: 13px;
  }

  .groups-table thead th {
    padding: 10px 12px;
    background: var(--color-surface-alt);
    color: var(--color-text-secondary);
    font-size: var(--text-caption-size);
    font-weight: 600;
    letter-spacing: 0.06em;
    text-align: left;
    text-transform: uppercase;
  }

  .groups-table thead th:nth-child(1) {
    width: 140px;
  }

  .groups-table thead th:nth-child(3) {
    width: 120px;
  }

  .groups-table thead th:nth-child(4) {
    width: 130px;
  }

  .groups-table thead th:nth-child(5) {
    width: 70px;
  }

  .groups-table thead th:nth-child(6) {
    /* Roles column */
    width: 170px;
  }

  .groups-table thead th:nth-child(7) {
    /* Workspaces column */
    width: 190px;
  }

  .groups-table thead th:nth-child(8) {
    /* Collections column */
    width: 170px;
  }

  .groups-table thead th.actions-col {
    width: 104px;
  }

  .actions-cell {
    text-align: right;
    white-space: nowrap;
  }

  .row-action-form {
    display: inline-block;
    margin-left: 6px;
  }

  .row-action-danger {
    color: var(--color-danger);
    cursor: pointer;
  }

  .row-action-danger:hover {
    background: color-mix(in srgb, var(--color-danger) 8%, transparent);
    border-color: color-mix(in srgb, var(--color-danger) 40%, var(--color-border));
  }

  .banner {
    margin: 0;
    padding: var(--space-3) var(--space-4);
    border-radius: var(--radius-md);
    font-size: 14px;
    font-weight: 500;
  }

  .banner.error {
    background: color-mix(in srgb, var(--color-danger) 10%, transparent);
    color: var(--color-danger);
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

  .groups-table tbody td {
    padding: 12px;
    border-bottom: 1px solid var(--color-border);
    vertical-align: top;
  }

  .groups-table tbody tr:last-child td {
    border-bottom: none;
  }

  .description {
    display: -webkit-box;
    overflow: hidden;
    color: var(--color-text-primary);
    -webkit-box-orient: vertical;
    -webkit-line-clamp: 2;
    line-clamp: 2;
  }

  .chip-row {
    display: flex;
    flex-wrap: wrap;
    gap: 4px;
  }

  .chip {
    display: inline-flex;
    align-items: center;
    max-width: 100%;
    padding: 4px 10px;
    border-radius: var(--radius-pill);
    background: var(--color-surface-alt);
    color: var(--color-text-primary);
    font-size: 11px;
    font-weight: 600;
    line-height: 1.25;
    overflow-wrap: anywhere;
  }

  .chip-default {
    background: color-mix(in srgb, var(--color-accent) 16%, transparent);
    color: var(--color-accent);
  }

  .chip-active {
    background: color-mix(in srgb, var(--color-success) 16%, transparent);
    color: var(--color-success);
  }

  .chip-inactive {
    background: var(--color-surface-alt);
    color: var(--color-text-secondary);
  }

  .chip-warning {
    background: color-mix(in srgb, var(--color-warning) 16%, transparent);
    color: var(--color-warning);
  }

  .chip-danger {
    background: color-mix(in srgb, var(--color-danger) 14%, transparent);
    color: var(--color-danger);
  }

  .chip-role {
    background: color-mix(in srgb, var(--color-accent-secondary, var(--color-accent)) 14%, transparent);
    color: var(--color-accent-secondary, var(--color-accent));
  }

  .chip-collection {
    background: color-mix(in srgb, var(--color-warning) 14%, transparent);
    color: var(--color-warning);
  }

  .chip-overflow {
    background: var(--color-surface-alt);
    color: var(--color-text-secondary);
    font-weight: 700;
    letter-spacing: 2px;
    cursor: help;
  }

  .user-count {
    display: inline-grid;
    min-width: 32px;
    height: 28px;
    place-items: center;
    border: 1px solid var(--color-border);
    border-radius: var(--radius-sm);
    background: var(--color-surface);
    font-weight: 700;
  }

</style>
