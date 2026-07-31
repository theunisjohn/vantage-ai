<script lang="ts">
  import ConsoleShell from '$lib/components/console/ConsoleShell.svelte';
  import UserForm from '$lib/components/users/UserForm.svelte';
  import type { ActionData, PageData } from './$types';

  let { data, form }: { data: PageData; form: ActionData } = $props();

  const role = $derived(data.role);
  const navitems = $derived(role?.navitems ?? []);
  const groups = $derived(data.groups ?? []);
  const user = $derived(data.user);
</script>

<svelte:head>
  <title>Edit {user.full_name ?? user.email} · Vantage</title>
</svelte:head>

<ConsoleShell {navitems} activeId="users">
  <header class="page-header">
    <p class="eyebrow">
      <a class="breadcrumb-link" href="/users">Users</a>
      <span aria-hidden="true">→ Edit</span>
    </p>
    <h1 class="page-title">{user.full_name ?? user.email}</h1>
    <p class="page-lead muted">
      Update account status, identity details, password, and security group memberships.
    </p>
  </header>

  <div class="canvas-divider"></div>

  <UserForm
    mode="edit"
    action="?/update"
    {groups}
    {user}
    formError={form ?? null}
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
