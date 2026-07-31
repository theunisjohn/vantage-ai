<script lang="ts">
  import type { PageData } from './$types';
  import type { CurrentUser } from '$lib/types/user';
  import { ConsumerChat } from '$lib/components/consumer/chat.svelte';
  import {
    CONSUMER_STYLE_META,
    persistConsumerStyle,
    type ConsumerStyle
  } from '$lib/components/consumer/style';
  import StandardDashboard from '$lib/components/consumer/StandardDashboard.svelte';
  import AtelierDashboard from '$lib/components/consumer/AtelierDashboard.svelte';
  import TerminalDashboard from '$lib/components/consumer/TerminalDashboard.svelte';
  import PlayhouseDashboard from '$lib/components/consumer/PlayhouseDashboard.svelte';

  let { data }: { data: PageData } = $props();

  const currentUser = $derived<CurrentUser | null>(data.user ?? null);
  const loadError = $derived(data.loadError);

  // One chat controller shared by every style shell; the shells are pure
  // presentation over this state. Workspaces are fixed for the lifetime of
  // the page load, so capturing the initial value is intended.
  // svelte-ignore state_referenced_locally
  const chat = new ConsumerChat(data.workspaces);

  // Open the first workspace once workspaces are known.
  $effect(() => {
    if (!chat.activeWorkspaceId && chat.workspaces.length > 0) {
      void chat.selectWorkspace(chat.workspaces[0].id);
    }
  });

  // Server value only seeds the state; changes flow through changeStyle().
  // svelte-ignore state_referenced_locally
  let style = $state<ConsumerStyle>(data.dashboardStyle);

  function changeStyle(next: ConsumerStyle) {
    style = next;
    persistConsumerStyle(next);
  }

  const fontsHref = $derived(CONSUMER_STYLE_META[style].fontsHref);
</script>

<svelte:head>
  <title>Dashboard · Vantage</title>
  {#if fontsHref}
    <link rel="preconnect" href="https://fonts.googleapis.com" />
    <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin="anonymous" />
    <link rel="stylesheet" href={fontsHref} />
  {/if}
</svelte:head>

{#if style === 'atelier'}
  <AtelierDashboard {chat} user={currentUser} {loadError} {style} onStyleChange={changeStyle} />
{:else if style === 'terminal'}
  <TerminalDashboard {chat} user={currentUser} {loadError} {style} onStyleChange={changeStyle} />
{:else if style === 'playhouse'}
  <PlayhouseDashboard {chat} user={currentUser} {loadError} {style} onStyleChange={changeStyle} />
{:else}
  <StandardDashboard {chat} user={currentUser} {loadError} {style} onStyleChange={changeStyle} />
{/if}
