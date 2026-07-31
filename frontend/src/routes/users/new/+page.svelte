<script lang="ts">
  import ConsoleShell from '$lib/components/console/ConsoleShell.svelte';
  import UserForm from '$lib/components/users/UserForm.svelte';
  import type { ActionData, PageData } from './$types';

  let { data, form }: { data: PageData; form: ActionData } = $props();

  const role = $derived(data.role);
  const navitems = $derived(role?.navitems ?? []);
  const groups = $derived(data.groups ?? []);
</script>

<svelte:head>
  <title>Invite User · Vantage</title>
</svelte:head>

<ConsoleShell {navitems} activeId="users">
  <header class="page-header">
    <p class="eyebrow">
      <a class="breadcrumb-link" href="/users">Users</a>
      <span aria-hidden="true">→ Invite</span>
    </p>
    <h1 class="page-title">Invite user</h1>
    <p class="page-lead muted">
      Create an invite and assign the security groups that define the account's
      access. An invite email is sent to the address using the SMTP settings
      from Config &amp; Settings; the user sets their own password there, and
      you activate the account once they've accepted.
    </p>
  </header>

  <div class="canvas-divider"></div>

  <UserForm
    mode="invite"
    action="?/invite"
    {groups}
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
