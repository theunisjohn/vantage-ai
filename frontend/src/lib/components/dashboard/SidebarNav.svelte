<script lang="ts">
  import { isNavLink, type UiNavItem, type UiNavLink } from '$lib/types/uirole';

  type NavItem = UiNavLink;

  type Props = {
    navitems: UiNavItem[];
    activeId?: string;
  };

  let { navitems, activeId }: Props = $props();

  // Inline SVG icons keyed by the icon file's basename (extension ignored,
  // so `.png` paths in ui_roles.json keep working) with the navitem id as
  // fallback for entries that declare no icon at all.
  const KNOWN_ICONS = new Set([
    'dashboard',
    'providers',
    'knowledge',
    'builder',
    'pipelines',
    'experiments',
    'playground',
    'admin',
    'workspaces',
    'config'
  ]);

  function iconKey(item: NavItem): string | null {
    const basename = item.icon?.split('/').pop()?.replace(/\.[a-z0-9]+$/i, '');
    const key = basename || item.id;
    return KNOWN_ICONS.has(key) ? key : null;
  }

  type Group = {
    parent: NavItem;
    children: NavItem[];
  };

  type Entry =
    | { kind: 'divider'; key: string; label: string }
    | { kind: 'group'; key: string; group: Group };

  // Preserve the config's document order: dividers label the section of
  // groups that follows them.
  const entries = $derived.by<Entry[]>(() => {
    const links = navitems.filter(isNavLink);
    const out: Entry[] = [];
    navitems.forEach((item, index) => {
      if (!isNavLink(item)) {
        out.push({ kind: 'divider', key: `divider-${index}`, label: item.name });
      } else if (item.parent_id === null) {
        out.push({
          kind: 'group',
          key: item.id,
          group: {
            parent: item,
            children: links.filter((n) => n.parent_id === item.id)
          }
        });
      }
    });
    return out;
  });

  /** Per-group user override of the auto-expand rule. */
  const expandedOverrides = $state<Record<string, boolean>>({});

  function isAutoExpanded(group: Group): boolean {
    if (!activeId) return false;
    if (group.parent.id === activeId) return true;
    return group.children.some((child) => child.id === activeId);
  }

  function isExpanded(group: Group): boolean {
    const override = expandedOverrides[group.parent.id];
    return override ?? isAutoExpanded(group);
  }

  function toggle(group: Group) {
    expandedOverrides[group.parent.id] = !isExpanded(group);
  }
</script>

{#snippet navIcon(key: string)}
  <svg class="menu-icon" width="18" height="18" viewBox="0 0 24 24" fill="none" aria-hidden="true">
    {#if key === 'dashboard'}
      <rect x="3" y="3" width="8" height="8" rx="2" stroke="currentColor" stroke-width="1.7" />
      <rect x="13" y="3" width="8" height="5" rx="2" stroke="currentColor" stroke-width="1.7" />
      <rect x="13" y="11" width="8" height="10" rx="2" stroke="currentColor" stroke-width="1.7" />
      <rect x="3" y="14" width="8" height="7" rx="2" stroke="currentColor" stroke-width="1.7" />
    {:else if key === 'pipelines'}
      <circle cx="6" cy="6" r="2.4" stroke="currentColor" stroke-width="1.6" />
      <circle cx="18" cy="18" r="2.4" stroke="currentColor" stroke-width="1.6" />
      <path d="M8 6h6a4 4 0 0 1 4 4v6" stroke="currentColor" stroke-width="1.6" />
    {:else if key === 'providers'}
      <path d="M12 3 4 6v6c0 4 3 6 8 9 5-3 8-5 8-9V6l-8-3Z" stroke="currentColor" stroke-width="1.6" />
    {:else if key === 'knowledge'}
      <path d="M4 7h16M4 12h16M4 17h10" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" />
    {:else if key === 'builder'}
      <rect x="4" y="4" width="16" height="16" rx="3" stroke="currentColor" stroke-width="1.6" />
    {:else if key === 'experiments'}
      <path d="M4 19V5m5 14V9m5 10V7m5 12V11" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" />
    {:else if key === 'playground'}
      <path d="m8 6 6 6-6 6M14 18h4" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" />
    {:else if key === 'admin'}
      <circle cx="12" cy="8" r="3.2" stroke="currentColor" stroke-width="1.6" />
      <path d="M5 20a7 7 0 0 1 14 0" stroke="currentColor" stroke-width="1.6" />
    {:else if key === 'workspaces'}
      <path d="M12 3l9 5-9 5-9-5 9-5Z" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round" />
      <path d="M3 13l9 5 9-5" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round" />
    {:else if key === 'config'}
      <circle cx="12" cy="12" r="3.4" stroke="currentColor" stroke-width="1.6" />
      <path
        d="M12 2.6v2.7M12 18.7v2.7M21.4 12h-2.7M5.3 12H2.6M18.65 5.35l-1.9 1.9M7.25 16.75l-1.9 1.9M5.35 5.35l1.9 1.9M16.75 16.75l1.9 1.9"
        stroke="currentColor"
        stroke-width="1.6"
        stroke-linecap="round"
      />
    {/if}
  </svg>
{/snippet}

<nav class="sidebar-nav stack-4" aria-label="Primary">
  {#each entries as entry (entry.key)}
    {#if entry.kind === 'divider'}
      <div class="nav-divider" role="separator">{entry.label}</div>
    {:else}
    {@const group = entry.group}
    {@const { parent, children } = group}
    {@const parentIcon = iconKey(parent)}
    {@const hasChildren = children.length > 0}
    {@const expanded = hasChildren ? isExpanded(group) : false}
    <section class="nav-group stack-2">
      {#if hasChildren}
        <button
          class="nav-item parent"
          class:active={activeId === parent.id}
          type="button"
          aria-expanded={expanded}
          onclick={() => toggle(group)}
        >
          {#if parentIcon}
            {@render navIcon(parentIcon)}
          {:else}
            <span class="menu-icon-placeholder" aria-hidden="true"></span>
          {/if}
          {parent.name}
          <span class="chevron" class:expanded aria-hidden="true">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none">
              <path
                d="M7 10l5 5 5-5"
                stroke="currentColor"
                stroke-width="1.5"
                stroke-linecap="round"
                stroke-linejoin="round"
              />
            </svg>
          </span>
        </button>
      {:else}
        <a
          class="nav-item parent"
          class:active={activeId === parent.id}
          href={parent.path}
        >
          {#if parentIcon}
            {@render navIcon(parentIcon)}
          {:else}
            <span class="menu-icon-placeholder" aria-hidden="true"></span>
          {/if}
          {parent.name}
        </a>
      {/if}

      {#if hasChildren && expanded}
        <div class="nav-list children">
          {#each children as child (child.id)}
            <a
              class="nav-item child"
              class:active={activeId === child.id}
              href={child.path}
            >
              <span>{child.name}</span>
            </a>
          {/each}
        </div>
      {/if}
    </section>
    {/if}
  {/each}
</nav>

<style>
  .sidebar-nav {
    width: 100%;
    align-content: start;
    /* 10% tighter vertical rhythm than the stack-4/stack-2 defaults. */
    gap: calc(var(--space-4) * 0.9);
  }

  .nav-group {
    width: 100%;
    gap: calc(var(--space-2) * 0.9);
  }

  .nav-divider {
    padding: var(--space-3) 12px 2px;
    color: var(--color-accent);
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    margin-top: var(--space-2);
  }

  .nav-divider:first-child {
    margin-top: 0;
    padding-top: 0;
  }

  .nav-item {
    display: flex;
    align-items: center;
    gap: var(--space-3);
    min-height: 32px;
    padding: 7px 12px;
    border-radius: var(--radius-md);
    color: var(--color-text-primary);
    text-decoration: none;
    width: 100%;
    border: none;
    background: transparent;
    cursor: pointer;
    font: inherit;
    text-align: left;
  }

  .nav-item:hover {
    background: var(--color-surface-hover);
  }

  .nav-item.active {
    background: var(--color-surface-hover);
  }

  .chevron {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    color: var(--color-text-secondary);
    transition: transform 150ms ease;
  }

  .chevron.expanded {
    transform: rotate(180deg);
  }

  .nav-item.child {
    min-height: 27px;
    padding: 4px 12px;
    color: var(--color-text-secondary);
  }

  .nav-item.child.active,
  .nav-item.child:hover {
    color: var(--color-text-primary);
  }

  .nav-list.children {
    display: grid;
    gap: 2px;
    padding-left: 30px;
  }

  .menu-icon {
    flex: 0 0 18px;
    width: 18px;
    height: 18px;
    color: var(--color-text-secondary);
  }

  .nav-item.active .menu-icon,
  .nav-item:hover .menu-icon {
    color: var(--color-text-primary);
  }

  .menu-icon-placeholder {
    width: 18px;
    height: 18px;
    border-radius: var(--radius-sm);
    background: var(--color-surface-alt);
  }
</style>
