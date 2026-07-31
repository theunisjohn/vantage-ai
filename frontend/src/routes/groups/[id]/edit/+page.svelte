<script lang="ts">
  import ConsoleShell from '$lib/components/console/ConsoleShell.svelte';
  import GroupForm from '$lib/components/groups/GroupForm.svelte';
  import type { ActionData, PageData } from './$types';

  let { data, form }: { data: PageData; form: ActionData } = $props();

  const role = $derived(data.role);
  const navitems = $derived(role?.navitems ?? []);
  const groups = $derived(data.groups ?? []);
  const group = $derived(data.group);
  const workspaces = $derived(data.workspaces ?? []);
  const roles = $derived(data.roles ?? []);
  const documentCollections = $derived(data.documentCollections ?? []);
</script>

<svelte:head>
  <title>Edit {group.name} · Vantage</title>
</svelte:head>

<ConsoleShell {navitems} activeId="groups">
  <header class="page-header">
    <p class="eyebrow">
      <a class="breadcrumb-link" href="/groups">Groups</a>
      <span aria-hidden="true">→ Edit</span>
    </p>
    <h1 class="page-title">{group.name}</h1>
    <p class="page-lead muted">
      Update the security group fields and workspace links. Changes affect the
      access boundary for all users assigned to this group.
    </p>
  </header>

  <div class="canvas-divider"></div>

  <GroupForm
    mode="edit"
    action="?/update"
    {groups}
    {group}
    {workspaces}
    {roles}
    {documentCollections}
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
