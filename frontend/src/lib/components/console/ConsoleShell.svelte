<script lang="ts">
  import { onMount } from 'svelte';
  import type { Snippet } from 'svelte';
  import { page } from '$app/state';
  import SidebarNav from '$lib/components/dashboard/SidebarNav.svelte';
  import UserMenuModal from '$lib/components/user/UserMenuModal.svelte';
  import CreateMenuModal from '$lib/components/console/CreateMenuModal.svelte';
  import DocsModal from '$lib/components/console/DocsModal.svelte';
  import logo from '$lib/assets/vantage_logo2.png';
  import type { UiNavItem, UiRole } from '$lib/types/uirole';
  import type { CurrentUser } from '$lib/types/user';

  type Props = {
    navitems: UiNavItem[];
    activeId?: string;
    children: Snippet;
  };

  let { navitems, activeId, children }: Props = $props();

  const currentUser = $derived(
    (page.data as { user?: CurrentUser | null }).user ?? null
  );
  const currentRole = $derived(
    (page.data as { role?: UiRole | null }).role ?? null
  );

  /** Where the Vantage logo links to. Empty string = render as non-link.
   *  - Consumers don't have an admin landing; we deliberately skip the link
   *    rather than send them somewhere they can't actually visit.
   *  - Falls back to the role's own ``dashboard_route`` so each non-consumer
   *    role (Admin / ML Engineer / Data Engineer …) lands on the dashboard
   *    that role is wired to in ``ui_roles.json``. */
  const brandHref = $derived.by<string>(() => {
    if (!currentRole || currentRole.name === 'Consumer') return '';
    const route = currentRole.dashboard_route?.trim();
    if (!route) return '';
    return route.startsWith('/') ? route : `/${route}`;
  });
  const displayName = $derived(
    currentUser?.full_name?.trim() || currentUser?.email || ''
  );
  const displayEmail = $derived(currentUser?.email ?? '');
  const displayInitial = $derived(
    (currentUser?.full_name?.trim() || currentUser?.email || '?')
      .charAt(0)
      .toUpperCase()
  );
  const displayRole = $derived(
    currentUser?.is_root
      ? 'root'
      : currentUser?.roles?.[0] ?? null
  );
  const displayGroups = $derived(currentUser?.groups ?? []);
  const displayRoles = $derived(currentUser?.roles ?? []);

  let userMenuOpen = $state(false);
  let createOpen = $state(false);
  let docsOpen = $state(false);

  // --- System messages drawer ----------------------------------------------
  // Fed by the persisted app.system_message table via /api/system/messages.
  // The backend only returns rows to admins and users whose email is a
  // configured notification receiver — everyone else gets an empty drawer.
  // Messages stay listed until the user dismisses them (per-user).
  type SystemMessage = {
    id: string;
    event_type: string;
    metric: string | null;
    workspace_id: string | null;
    level: string;
    title: string;
    body: string;
    created_at: string | null;
  };
  let messages = $state<SystemMessage[]>([]);
  let alertsOpen = $state(false);
  const errorCount = $derived(
    messages.filter((m) => (m.level ?? '').toLowerCase() === 'error').length
  );
  const badgeCount = $derived(messages.length);

  async function loadMessages() {
    if (!currentUser) return;
    try {
      const resp = await fetch('/api/system/messages');
      if (!resp.ok) return; // silent — the drawer is a best-effort surface
      const payload = (await resp.json()) as SystemMessage[] | { detail?: string };
      if (Array.isArray(payload)) messages = payload;
    } catch {
      // network hiccup — keep whatever we had
    }
  }

  async function dismissMessage(id: string) {
    // Optimistic: remove locally, restore on failure.
    const prev = messages;
    messages = messages.filter((m) => m.id !== id);
    try {
      const resp = await fetch(`/api/system/messages/${id}/dismiss`, { method: 'POST' });
      if (!resp.ok && resp.status !== 404) messages = prev;
    } catch {
      messages = prev;
    }
  }

  function openDrawer() {
    alertsOpen = true;
    void loadMessages(); // refresh on open so the list is current
  }

  // Keep the bell badge in sync with what the backend alert monitor writes:
  // poll well inside its 5-minute cycle, and refresh immediately when the
  // tab regains focus (skip polls while hidden — they'd be wasted).
  const MESSAGE_POLL_MS = 60_000;

  function onVisibilityChange() {
    if (!document.hidden) void loadMessages();
  }

  onMount(() => {
    void loadMessages();
    const poll = setInterval(() => {
      if (!document.hidden) void loadMessages();
    }, MESSAGE_POLL_MS);
    document.addEventListener('visibilitychange', onVisibilityChange);
    return () => {
      clearInterval(poll);
      document.removeEventListener('visibilitychange', onVisibilityChange);
    };
  });

  function fmtAlertTime(iso: string | null | undefined): string {
    if (!iso) return '';
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return iso ?? '';
    return d.toLocaleString(undefined, {
      month: 'short',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
      hour12: false
    });
  }
</script>

<div class="console">
  <header class="topbar">
    {#if brandHref}
      <a class="brand brand-link" href={brandHref} aria-label="Go to dashboard">
        <img class="brand-logo" src={logo} alt="Vantage logo" />
        <div class="brand-text">
          <span class="brand-name">Vantage.ai</span>
          <span class="brand-eyebrow">Enterprise Console</span>
        </div>
      </a>
    {:else}
      <div class="brand">
        <img class="brand-logo" src={logo} alt="Vantage logo" />
        <div class="brand-text">
          <span class="brand-name">Vantage.ai</span>
          <span class="brand-eyebrow">Enterprise Console</span>
        </div>
      </div>
    {/if}

    <div class="topbar-right">
      <button
        class="icon-button bell-button"
        aria-label={badgeCount > 0
          ? `System messages (${badgeCount} message${badgeCount === 1 ? '' : 's'})`
          : 'System messages'}
        type="button"
        onclick={openDrawer}
      >
        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" aria-hidden="true">
          <path
            d="M6 8a6 6 0 1 1 12 0c0 3.5 1 5 2 6H4c1-1 2-2.5 2-6Z"
            stroke="currentColor"
            stroke-width="1.5"
            stroke-linejoin="round"
          />
          <path d="M10 18a2 2 0 0 0 4 0" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" />
        </svg>
        {#if badgeCount > 0}
          <span
            class="bell-badge"
            class:bell-badge-warning={errorCount === 0}
            aria-hidden="true"
          >{badgeCount > 99 ? '99+' : badgeCount}</span>
        {/if}
      </button>

      {#if currentUser}
        <button
          class="user-cluster"
          type="button"
          aria-haspopup="dialog"
          aria-expanded={userMenuOpen}
          onclick={() => (userMenuOpen = true)}
        >
          <span class="avatar" aria-hidden="true">{displayInitial}</span>
          <span class="user-name">{displayName}</span>
        </button>
      {/if}
    </div>
  </header>

  {#if currentUser}
    <UserMenuModal
      open={userMenuOpen}
      user={{
        name: displayName,
        email: displayEmail,
        role: displayRole,
        initial: displayInitial,
        groups: displayGroups,
        roles: displayRoles
      }}
      onClose={() => (userMenuOpen = false)}
    />
  {/if}

  <CreateMenuModal open={createOpen} onClose={() => (createOpen = false)} />

  <DocsModal open={docsOpen} {activeId} onClose={() => (docsOpen = false)} />

  {#if alertsOpen}
    <div
      class="alerts-scrim"
      role="button"
      tabindex="0"
      aria-label="Close system messages"
      onclick={() => (alertsOpen = false)}
      onkeydown={(e) => {
        if (e.key === 'Enter' || e.key === ' ' || e.key === 'Escape') alertsOpen = false;
      }}
    ></div>
    <aside class="alerts-drawer" aria-label="System messages">
      <header class="alerts-drawer-header">
        <h2>System Messages</h2>
        <button class="icon-button" type="button" aria-label="Close" onclick={() => (alertsOpen = false)}>×</button>
      </header>
      <div class="alerts-drawer-body">
        {#if messages.length === 0}
          <p class="alerts-empty">All systems normal.</p>
        {:else}
          <ul class="alerts-list">
            {#each messages as message (message.id)}
              <li class={`alert-row alert-${message.level}`}>
                <div class="alert-meta">
                  <strong>{message.title}</strong>
                  <span class="muted">{fmtAlertTime(message.created_at)}</span>
                </div>
                <button
                  class="alert-dismiss"
                  type="button"
                  aria-label="Dismiss message"
                  title="Dismiss"
                  onclick={() => dismissMessage(message.id)}
                >×</button>
                {#if message.body}
                  <span class="alert-message">{message.body}</span>
                {/if}
              </li>
            {/each}
          </ul>
        {/if}
      </div>
    </aside>
  {/if}

  <div class="shell">
    <aside class="rail">
      <button
        class="create-button"
        type="button"
        aria-haspopup="dialog"
        aria-expanded={createOpen}
        onclick={() => (createOpen = true)}
      >
        <span class="button-plus" aria-hidden="true">+</span>
        <span>Create</span>
      </button>

      <SidebarNav {navitems} {activeId} />

      <div class="rail-footer">
        <button
          class="footer-link"
          type="button"
          aria-haspopup="dialog"
          aria-expanded={docsOpen}
          onclick={() => (docsOpen = true)}
        >
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" aria-hidden="true">
            <path
              d="M6 3h9l4 4v14H6V3Z"
              stroke="currentColor"
              stroke-width="1.5"
              stroke-linejoin="round"
            />
            <path d="M14 3v5h5" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round" />
          </svg>
          <span>Documentation</span>
        </button>
      </div>
    </aside>

    <main class="canvas">
      <svg
        class="hex-bg"
        viewBox="0 0 520 480"
        xmlns="http://www.w3.org/2000/svg"
        aria-hidden="true"
        preserveAspectRatio="xMaxYMax meet"
      >
        <!-- Stroke uses currentColor → CSS sets `color: var(--color-accent)`
             on .hex-bg so every theme's accent flows through. Per-polygon
             opacity preserves the front-to-back depth from the original
             #D5–#E8 gray ramp. -->
        <polygon points="340,60  400,94  400,162 340,196 280,162 280,94"  fill="none" stroke="currentColor" stroke-width="1.5" opacity="0.55"/>
        <polygon points="400,20  460,54  460,122 400,156 340,122 340,54"  fill="none" stroke="currentColor" stroke-width="1.5" opacity="0.55"/>
        <polygon points="460,60  520,94  520,162 460,196 400,162 400,94"  fill="none" stroke="currentColor" stroke-width="1.5" opacity="0.55"/>
        <polygon points="280,130 340,164 340,232 280,266 220,232 220,164" fill="none" stroke="currentColor" stroke-width="1.5" opacity="0.65"/>
        <polygon points="400,130 460,164 460,232 400,266 340,232 340,164" fill="none" stroke="currentColor" stroke-width="1.5" opacity="0.65"/>
        <polygon points="460,200 520,234 520,302 460,336 400,302 400,234" fill="none" stroke="currentColor" stroke-width="1.5" opacity="0.65"/>
        <polygon points="340,200 400,234 400,302 340,336 280,302 280,234" fill="none" stroke="currentColor" stroke-width="1.5" opacity="0.72"/>
        <polygon points="220,260 280,294 280,362 220,396 160,362 160,294" fill="none" stroke="currentColor" stroke-width="1.5" opacity="0.72"/>
        <polygon points="310,300 370,334 370,402 310,436 250,402 250,334" fill="none" stroke="currentColor" stroke-width="1.5" opacity="0.78"/>
        <polygon points="400,320 460,354 460,422 400,456 340,422 340,354" fill="none" stroke="currentColor" stroke-width="1.5" opacity="0.78"/>
        <polygon points="460,380 520,414 520,480 460,480 400,480 400,414" fill="none" stroke="currentColor" stroke-width="1.5" opacity="0.85"/>
        <polygon points="170,360 210,383 210,430 170,453 130,430 130,383" fill="none" stroke="currentColor" stroke-width="1.2" opacity="0.85"/>
        <polygon points="480,10  510,28  510,63  480,81  450,63  450,28"  fill="none" stroke="currentColor" stroke-width="1.2" opacity="0.55"/>
      </svg>
      <div class="canvas-content">
        {@render children()}
      </div>
    </main>
  </div>
</div>

<style>
  .console {
    min-height: 100vh;
    background: var(--color-surface);
    color: var(--color-text-primary);
  }

  .topbar {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: var(--space-4);
    padding: var(--space-4) var(--space-8);
    border-bottom: 1px solid var(--color-border);
    background: var(--color-surface);
  }

  .brand {
    display: flex;
    align-items: center;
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

  .topbar-right {
    display: flex;
    align-items: center;
    gap: var(--space-4);
  }

  .icon-button {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 36px;
    height: 36px;
    border: none;
    border-radius: var(--radius-pill);
    background: transparent;
    color: var(--color-text-secondary);
    cursor: pointer;
  }

  .icon-button:hover {
    background: var(--color-surface-hover);
    color: var(--color-text-primary);
  }

  /* Notification bell + error-count badge */
  .bell-button {
    position: relative;
  }
  .bell-badge {
    position: absolute;
    top: -2px;
    right: -2px;
    min-width: 16px;
    height: 16px;
    padding: 0 4px;
    border-radius: 999px;
    background: var(--color-danger);
    color: #fff;
    font-size: 10px;
    font-weight: 700;
    line-height: 16px;
    text-align: center;
    box-shadow: 0 0 0 2px var(--color-surface);
  }
  /* Only warnings pending — tone the badge down from danger red. */
  .bell-badge-warning {
    background: var(--color-warning);
  }

  /* System-messages drawer */
  .alerts-scrim {
    position: fixed;
    inset: 0;
    background: rgba(15, 23, 42, 0.35);
    z-index: 60;
    border: none;
  }
  .alerts-drawer {
    padding: 15px;
    position: fixed;
    top: 0;
    right: 0;
    bottom: 0;
    width: min(420px, 92vw);
    background: var(--color-surface);
    border-left: 1px solid var(--color-border);
    box-shadow: -16px 0 40px rgba(15, 23, 42, 0.18);
    z-index: 61;
    display: flex;
    flex-direction: column;
  }
  .alerts-drawer-header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: var(--space-5) var(--space-6);
    border-bottom: 1px solid var(--color-border);
  }
  .alerts-drawer-header h2 {
    margin: 0;
    font-size: 16px;
    font-weight: 700;
  }
  .alerts-drawer-body {
    padding: var(--space-5) var(--space-6);
    overflow-y: auto;
    display: grid;
    gap: var(--space-3);
    align-content: start;
  }
  .alerts-empty {
    margin: 0;
    color: var(--color-success);
    font-size: 13px;
    font-weight: 600;
  }
  .alerts-group-title {
    margin: var(--space-2) 0 0;
    font-size: 11px;
    font-weight: 700;
    color: var(--color-text-secondary);
    text-transform: uppercase;
    letter-spacing: 0.06em;
  }
  .alerts-list {
    list-style: none;
    margin: 0;
    padding: 0;
    display: grid;
    gap: var(--space-2);
  }
  .alert-row {
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto;
    align-items: center;
    gap: var(--space-3);
    padding: var(--space-2) var(--space-3);
    border-left: 3px solid var(--color-text-secondary);
    background: var(--color-surface-alt);
    border-radius: var(--radius-sm);
    font-size: 12px;
  }
  .alert-row.alert-error {
    border-left-color: var(--color-danger);
  }
  .alert-row.alert-warning {
    border-left-color: var(--color-warning);
  }
  .alert-meta {
    display: grid;
    gap: 2px;
    min-width: 0;
  }
  .alert-meta strong {
    font-size: 12px;
  }
  .alert-meta .muted {
    font-size: 10px;
    color: var(--color-text-secondary);
  }
  .alert-dismiss {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    align-self: start;
    width: 20px;
    height: 20px;
    border: none;
    border-radius: 999px;
    background: transparent;
    color: var(--color-text-secondary);
    font-size: 14px;
    line-height: 1;
    cursor: pointer;
  }
  .alert-dismiss:hover {
    background: color-mix(in srgb, var(--color-danger) 15%, transparent);
    color: var(--color-danger);
  }
  .alert-message {
    grid-column: 1 / -1;
    color: var(--color-text-secondary);
    font-size: 11px;
    overflow-wrap: anywhere;
    white-space: pre-line;
  }

  .user-cluster {
    display: inline-flex;
    align-items: center;
    gap: var(--space-3);
    padding: 4px 12px 4px 6px;
    border: 1px solid transparent;
    border-radius: var(--radius-pill);
    background: transparent;
    color: var(--color-text-primary);
    cursor: pointer;
    font: inherit;
  }

  .user-cluster:hover {
    background: var(--color-surface-hover);
  }

  .user-cluster:focus-visible {
    border-color: var(--color-accent);
  }

  .avatar {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 36px;
    height: 36px;
    border-radius: var(--radius-pill);
    background: var(--color-accent);
    color: var(--color-text-inverse);
    font-weight: 600;
  }

  .user-name {
    font-weight: 500;
  }

  .shell {
    display: grid;
    grid-template-columns: var(--rail-width) minmax(0, 1fr);
    align-items: stretch;
  }

  .rail {
    display: grid;
    gap: var(--space-6);
    padding: var(--space-6);
    border-right: 1px solid var(--color-border);
    min-height: calc(100vh - var(--topbar-height));
    background: var(--color-surface);
    grid-template-rows: auto 1fr auto;
  }

  .create-button {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: var(--space-2);
    width: 100%;
    min-height: 40px;
    padding: 0 16px;
    border: none;
    border-radius: var(--radius-md);
    background: var(--color-accent);
    color: var(--color-text-inverse);
    font-weight: 600;
    cursor: pointer;
  }

  .create-button:hover {
    filter: brightness(0.95);
  }


  .rail-footer {
    display: grid;
    gap: var(--space-2);
    padding-top: var(--space-4);
    border-top: 1px solid var(--color-border);
  }

  .footer-link {
    display: flex;
    align-items: center;
    gap: var(--space-3);
    width: 100%;
    padding: 8px 12px;
    border: none;
    border-radius: var(--radius-md);
    background: transparent;
    color: var(--color-text-secondary);
    text-decoration: none;
    font: inherit;
    text-align: left;
    cursor: pointer;
  }

  .footer-link:hover {
    color: var(--color-text-primary);
    background: var(--color-surface-hover);
  }

  .canvas {
    position: relative;
    padding: var(--space-8);
    isolation: isolate;
  }

  .hex-bg {
    position: fixed;
    right: 0;
    bottom: 0;
    width: clamp(360px, 38vw, 640px);
    height: auto;
    color: var(--color-accent);
    opacity: 0.18;
    pointer-events: none;
    z-index: 0;
  }

  .canvas-content {
    position: relative;
    z-index: 1;
  }

  @media (max-width: 880px) {
    .shell {
      grid-template-columns: 1fr;
    }

    .rail {
      min-height: 0;
      border-right: none;
      border-bottom: 1px solid var(--color-border);
    }

    .topbar {
      padding-left: var(--space-4);
      padding-right: var(--space-4);
    }

    .canvas {
      padding: var(--space-6) var(--space-4);
    }

    .hex-bg {
      width: clamp(220px, 60vw, 360px);
      opacity: 0.14;
    }
  }
</style>
