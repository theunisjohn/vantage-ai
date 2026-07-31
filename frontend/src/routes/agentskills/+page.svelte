<script lang="ts">
  import { page } from '$app/state';
  import ConsoleShell from '$lib/components/console/ConsoleShell.svelte';
  import SkillForm from '$lib/components/skills/SkillForm.svelte';
  import { resolveSkillIconByIdentifier } from '$lib/skills/icons';
  import type { Skill } from '$lib/types/skill';
  import type { ActionData, PageData } from './$types';

  let { data, form }: { data: PageData; form: ActionData } = $props();

  const role = $derived(data.role);
  const navitems = $derived(role?.navitems ?? []);
  const registry = $derived(data.registry ?? []);
  const skills = $derived(data.skills ?? []);

  /** Registry types that already have a fixed (singleton) skill instance —
   *  e.g. memory. A registry entry's `key` matches a skill's `identifier`. */
  const fixedIdentifiers = $derived(
    new Set(skills.filter((s) => s.is_fixed).map((s) => s.identifier))
  );

  /** Registry shown in the "New Skill" form: singleton types that already
   *  exist are removed so a second one can't be created. */
  const createRegistry = $derived(
    registry.filter((entry) => !fixedIdentifiers.has(entry.key))
  );

  type ViewMode = 'new' | 'edit';

  /** Track the user's selection (id or 'new'). Updated by clicks; falls back
   *  to ?selected= from the URL on first render. */
  let selectedKey = $state<string>('');

  const queryKey = $derived(page.url.searchParams.get('selected') ?? '');

  const resolvedKey = $derived.by<string>(() => {
    if (selectedKey) return selectedKey;
    if (queryKey === 'new') return 'new';
    if (queryKey && skills.some((s) => s.id === queryKey)) return queryKey;
    return skills[0]?.id ?? 'new';
  });

  const mode = $derived<ViewMode>(resolvedKey === 'new' ? 'new' : 'edit');

  const selectedSkill = $derived<Skill | null>(
    mode === 'edit' ? skills.find((s) => s.id === resolvedKey) ?? null : null
  );

  function selectSkill(id: string) {
    selectedKey = id;
  }

  function selectNew() {
    selectedKey = 'new';
  }

  // Surface form errors for the right pane. The action returns
  // `skillId` for update/delete; for create the form is for the new draft.
  const formError = $derived.by(() => {
    if (!form) return null;
    if (mode === 'new' && form.action === 'create') return form;
    if (
      mode === 'edit' &&
      selectedSkill &&
      (form.action === 'update' || form.action === 'delete') &&
      form.skillId === selectedSkill.id
    ) {
      return form;
    }
    return null;
  });
</script>

<svelte:head>
  <title>Skills · Vantage</title>
</svelte:head>

<ConsoleShell {navitems} activeId="agentskills">
  <header class="page-header">
    <div class="page-header-text stack-2">
      <p class="eyebrow">Agent Builder → Skills</p>
      <h1 class="page-title">Skills</h1>
      <p class="page-lead muted">
        Skills are reusable capabilities — databases, MCP clients, memory, web search — that
        agents can call. Pick a skill on the left to edit its configuration, or create a new
        one from a registry template.
      </p>
    </div>
  </header>



  <section class="skills-layout">
    <aside class="skills-rail">
      <button
        class="new-skill-button"
        class:active={mode === 'new'}
        type="button"
        onclick={selectNew}
      >
        <span class="button-plus" aria-hidden="true">+</span>
        <span>New Skill</span>
      </button>

      <div class="skills-list">
        {#if skills.length === 0}
          <p class="muted empty-list">No skills configured yet.</p>
        {:else}
          {#each skills as skill (skill.id)}
            {@const iconSrc = resolveSkillIconByIdentifier(skill.identifier, registry)}
            <button
              class="skill-item"
              class:active={mode === 'edit' && selectedSkill?.id === skill.id}
              type="button"
              onclick={() => selectSkill(skill.id)}
            >
              {#if iconSrc}
                <img class="skill-icon" src={iconSrc} alt="" />
              {:else}
                <span class="skill-icon-placeholder" aria-hidden="true">
                  {skill.identifier.charAt(0).toUpperCase()}
                </span>
              {/if}
              <span class="skill-meta">
                <strong class="skill-name">{skill.name}</strong>
                <span class="skill-type">{skill.identifier}</span>
              </span>
            </button>
          {/each}
        {/if}
      </div>
    </aside>

    <div class="skills-body">
      {#if mode === 'new'}
        {#key 'new'}
          {#if createRegistry.length === 0}
            <div class="card empty-create">
              <p class="muted">
                All available skill types are already configured. Fixed skills
                (like memory) can't be created more than once.
              </p>
            </div>
          {:else}
            <SkillForm mode="create" registry={createRegistry} {formError} />
          {/if}
        {/key}
      {:else if selectedSkill}
        {#key selectedSkill.id}
          <SkillForm
            mode="edit"
            {registry}
            skill={selectedSkill}
            {formError}
          />
        {/key}
      {:else}
        <p class="muted">Select a skill on the left, or create a new one.</p>
      {/if}
    </div>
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
    padding-bottom: var(--space-8);
  }

  .canvas-divider {
    height: 1px;
    margin: var(--space-6) 0 var(--space-8);
    background: var(--color-border);
  }

  .skills-layout {
    display: grid;
    grid-template-columns: 280px minmax(0, 1fr);
    gap: var(--space-6);
    align-items: start;
  }

  @media (max-width: 880px) {
    .skills-layout {
      grid-template-columns: 1fr;
    }
  }

  .skills-rail {
    display: grid;
    gap: var(--space-3);
    align-content: start;
    position: sticky;
    top: var(--space-4);
  }

  .new-skill-button {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: var(--space-2);
    width: 100%;
    min-height: 40px;
    padding: 0 16px;
    border: 1px solid transparent;
    border-radius: var(--radius-md);
    background: var(--color-accent);
    color: var(--color-text-inverse);
    font-weight: 600;
    cursor: pointer;
  }

  .new-skill-button:hover {
    filter: brightness(0.95);
  }

  .new-skill-button.active {
    outline: 2px solid color-mix(in srgb, var(--color-accent) 40%, transparent);
    outline-offset: 2px;
  }

  .skills-list {
    display: grid;
    gap: 4px;
    padding: var(--space-2);
    border: 1px solid var(--color-border);
    border-radius: var(--radius-md);
    background: var(--color-surface);
  }

  .empty-list {
    padding: var(--space-4);
    margin: 0;
    text-align: center;
    font-size: 13px;
  }

  .skill-item {
    display: flex;
    align-items: center;
    gap: var(--space-3);
    padding: 10px 12px;
    border: 1px solid transparent;
    border-radius: var(--radius-md);
    background: transparent;
    color: var(--color-text-primary);
    text-align: left;
    cursor: pointer;
    font: inherit;
    width: 100%;
  }

  .skill-item:hover {
    background: var(--color-surface-hover);
  }

  .skill-item.active {
    background: var(--color-surface-hover);
    border-color: var(--color-border);
  }

  .skill-icon {
    width: 28px;
    height: 28px;
    object-fit: contain;
    border-radius: var(--radius-sm);
    flex-shrink: 0;
  }

  .skill-icon-placeholder {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 28px;
    height: 28px;
    border-radius: var(--radius-sm);
    background: var(--color-surface-alt);
    color: var(--color-text-secondary);
    font-size: 12px;
    font-weight: 700;
    flex-shrink: 0;
  }

  .skill-meta {
    display: grid;
    min-width: 0;
    gap: 2px;
  }

  .skill-name {
    font-size: 13px;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .skill-type {
    font-size: 11px;
    color: var(--color-text-secondary);
    font-family: var(--font-mono);
  }

  .skills-body {
    display: grid;
    gap: var(--space-4);
    min-width: 0;
  }

  .empty-create {
    padding: var(--space-6);
  }

  .empty-create p {
    margin: 0;
    font-size: 14px;
  }
</style>
