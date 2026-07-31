<script lang="ts">
  import ConsoleShell from '$lib/components/console/ConsoleShell.svelte';
  import { USER_STATUS_LABELS } from '$lib/types/user';
  import type { PageData } from './$types';

  let { data }: { data: PageData } = $props();

  const role = $derived(data.role);
  const navitems = $derived(role?.navitems ?? []);
  const users = $derived(data.users ?? []);
</script>

<svelte:head>
  <title>Users · Vantage</title>
</svelte:head>

<ConsoleShell {navitems} activeId="users">
  <header class="page-header">
    <div class="page-header-text stack-2">
      <p class="eyebrow">Admin → Users</p>
      <h1 class="page-title">Users</h1>
      <p class="page-lead muted">
        User accounts and their security group memberships for the enterprise console.
      </p>
    </div>
    <a class="primary-button accent page-header-action" href="/users/new">
      <span class="button-plus" aria-hidden="true">+</span>
      <span>Invite user</span>
    </a>
  </header>

  <div class="canvas-divider"></div>

  <section class="stack-4">
    <div class="section-header">
      <p class="eyebrow">Configured Users</p>
      <span class="muted">{users.length} total</span>
    </div>

    {#if users.length === 0}
      <article class="empty-card">
        <p class="muted">No users configured yet.</p>
      </article>
    {:else}
      <div class="table-wrap card">
        <table class="users-table">
          <thead>
            <tr>
              <th>Full name</th>
              <th>Email</th>
              <th>Status</th>
              <th>Member of groups</th>
              <th class="actions-col" aria-label="Actions"></th>
            </tr>
          </thead>
          <tbody>
            {#each users as user (user.id)}
              <tr>
                <td>
                  {#if user.full_name}
                    <strong>{user.full_name}</strong>
                  {:else}
                    <span class="muted">—</span>
                  {/if}
                </td>
                <td>
                  <span class="email">{user.email}</span>
                </td>
                <td>
                  <span class={`chip status-${user.status}`}>
                    {USER_STATUS_LABELS[user.status] ?? user.status}
                  </span>
                </td>
                <td>
                  {#if user.groups.length > 0}
                    <div class="chip-row">
                      {#each user.groups as group (group.id)}
                        <span class="chip chip-default">{group.name}</span>
                      {/each}
                    </div>
                  {:else}
                    <span class="muted">—</span>
                  {/if}
                </td>
                <td class="actions-cell">
                  <a
                    class="row-action"
                    href={`/users/${user.id}/edit`}
                    aria-label={`Edit ${user.full_name ?? user.email}`}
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

  .users-table {
    width: 100%;
    min-width: 820px;
    border-collapse: collapse;
    table-layout: fixed;
    font-size: 13px;
  }

  .users-table thead th {
    padding: 12px 16px;
    background: var(--color-surface-alt);
    color: var(--color-text-secondary);
    font-size: var(--text-caption-size);
    font-weight: 600;
    letter-spacing: 0.06em;
    text-align: left;
    text-transform: uppercase;
  }

  .users-table thead th:nth-child(1),
  .users-table thead th:nth-child(2) {
    width: 220px;
  }

  .users-table thead th:nth-child(3) {
    width: 120px;
  }

  .users-table thead th.actions-col {
    width: 80px;
  }

  .users-table tbody td {
    padding: 14px 16px;
    border-bottom: 1px solid var(--color-border);
    vertical-align: top;
  }

  .users-table tbody tr:last-child td {
    border-bottom: none;
  }

  .email {
    color: var(--color-text-primary);
    overflow-wrap: anywhere;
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

  .status-active {
    background: color-mix(in srgb, var(--color-success) 16%, transparent);
    color: var(--color-success);
  }

  .status-invited {
    background: color-mix(in srgb, var(--color-warning) 18%, transparent);
    color: var(--color-warning);
  }

  .status-accepted {
    background: color-mix(in srgb, var(--color-accent) 16%, transparent);
    color: var(--color-accent);
  }

  .status-blocked {
    background: color-mix(in srgb, var(--color-danger) 14%, transparent);
    color: var(--color-danger);
  }
</style>
