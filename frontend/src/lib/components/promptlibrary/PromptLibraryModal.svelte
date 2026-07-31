<script lang="ts">
  import type { PromptLibraryEntry } from '$lib/types/promptlibrary';

  type Props = {
    open: boolean;
    workspaceId: string;
    onClose: () => void;
    /** Called after a prompt has been linked to the workspace via one of the
     *  role buttons (System / Preamble / Classifier). Prompts themselves are
     *  typeless — the chosen role rides along so the caller can stamp it on
     *  the triggering canvas node. */
    onPromptCreated?: (result: { id: string; name: string; promptType: PromptRole }) => void;
  };

  let { open, workspaceId, onClose, onPromptCreated }: Props = $props();

  /** The three roles a prompt can play; colors match the canvas badges. */
  type PromptRole = 'system' | 'preamble' | 'classifier';
  const PROMPT_ROLES: { key: PromptRole; label: string; color: string }[] = [
    { key: 'system', label: 'System', color: '#6366f1' },
    { key: 'preamble', label: 'Preamble', color: '#10b981' },
    { key: 'classifier', label: 'Classifier', color: '#ec4899' }
  ];

  // --- Data ---------------------------------------------------------------

  let entries = $state<PromptLibraryEntry[]>([]);
  let loading = $state(false);
  let loadError = $state<string | null>(null);

  let search = $state('');
  /** 'custom' is the create-new view; all other values are domain names. */
  let activeDomain = $state<string>('');

  let selectedId = $state<string | null>(null);

  // Custom-creation form
  let customTitle = $state('');
  let customText = $state('');
  let creating = $state(false);
  let createError = $state<string | null>(null);

  // Use-prompt action; holds the role button currently in flight.
  let using = $state<PromptRole | null>(null);
  let useError = $state<string | null>(null);
  let useSuccess = $state<string | null>(null);

  // Edit mode for the selected prompt (title + text) in the preview pane.
  let editing = $state(false);
  let editTitle = $state('');
  let editText = $state('');
  let editSaving = $state(false);
  let editError = $state<string | null>(null);

  function startEdit() {
    if (!selectedEntry) return;
    editTitle = selectedEntry.title;
    editText = selectedEntry.prompt_text;
    editError = null;
    editing = true;
  }

  function cancelEdit() {
    editing = false;
    editError = null;
  }

  async function saveEdit() {
    if (!selectedEntry) return;
    const title = editTitle.trim().slice(0, 64);
    if (!title || !editText.trim()) {
      editError = 'Title and prompt text are required.';
      return;
    }
    if (title === selectedEntry.title && editText === selectedEntry.prompt_text) {
      cancelEdit();
      return;
    }
    editSaving = true;
    editError = null;
    try {
      const resp = await fetch(`/api/prompts/${selectedEntry.id}`, {
        method: 'PATCH',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({ title, prompt_text: editText })
      });
      if (!resp.ok) {
        const body = (await resp.json().catch(() => null)) as { detail?: string } | null;
        throw new Error(body?.detail ?? `Failed (${resp.status})`);
      }
      const updated = (await resp.json()) as PromptLibraryEntry;
      entries = entries.map((e) => (e.id === updated.id ? updated : e));
      editing = false;
    } catch (err) {
      editError = err instanceof Error ? err.message : 'Unable to save prompt.';
    } finally {
      editSaving = false;
    }
  }

  // Inline rename of a library entry's title.
  let renamingId = $state<string | null>(null);
  let renameValue = $state('');
  let renameSaving = $state(false);

  function startRename(entry: PromptLibraryEntry, event?: Event) {
    event?.stopPropagation();
    renamingId = entry.id;
    renameValue = entry.title;
  }

  function cancelRename() {
    renamingId = null;
    renameValue = '';
  }

  async function commitRename(entry: PromptLibraryEntry) {
    const next = renameValue.trim().slice(0, 64);
    if (!next || next === entry.title) {
      cancelRename();
      return;
    }
    renameSaving = true;
    try {
      const resp = await fetch(`/api/prompts/${entry.id}`, {
        method: 'PATCH',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({ title: next })
      });
      if (!resp.ok) {
        const body = (await resp.json().catch(() => null)) as { detail?: string } | null;
        throw new Error(body?.detail ?? `Failed (${resp.status})`);
      }
      const updated = (await resp.json()) as PromptLibraryEntry;
      entries = entries.map((e) => (e.id === updated.id ? updated : e));
      cancelRename();
    } catch (err) {
      loadError = err instanceof Error ? err.message : 'Unable to rename prompt.';
    } finally {
      renameSaving = false;
    }
  }

  async function fetchEntries() {
    loading = true;
    loadError = null;
    try {
      const params = new URLSearchParams();
      if (search.trim()) params.set('search', search.trim());
      const qs = params.toString();
      const resp = await fetch(qs ? `/api/prompts?${qs}` : '/api/prompts');
      if (!resp.ok) {
        const body = (await resp.json().catch(() => null)) as { detail?: string } | null;
        throw new Error(body?.detail ?? `Failed to load (${resp.status})`);
      }
      entries = (await resp.json()) as PromptLibraryEntry[];
    } catch (err) {
      loadError = err instanceof Error ? err.message : 'Unable to load prompts.';
      entries = [];
    } finally {
      loading = false;
    }
  }

  $effect(() => {
    if (open) {
      void fetchEntries();
    } else {
      // Reset transient state when the modal is closed.
      selectedId = null;
      useError = null;
      useSuccess = null;
      createError = null;
      customTitle = '';
      customText = '';
      editing = false;
      editError = null;
    }
  });

  // Switching prompt or category discards an in-progress edit.
  $effect(() => {
    void selectedId;
    void activeDomain;
    editing = false;
    editError = null;
  });

  // Debounced re-fetch on search change.
  let searchTimer: ReturnType<typeof setTimeout> | null = null;
  function onSearchInput(value: string) {
    search = value;
    if (searchTimer) clearTimeout(searchTimer);
    searchTimer = setTimeout(() => {
      if (open) void fetchEntries();
    }, 200);
  }

  // --- Derived state -------------------------------------------------------

  const domains = $derived.by(() => {
    const set = new Set<string>();
    for (const e of entries) set.add(e.domain);
    return Array.from(set).sort((a, b) => a.localeCompare(b));
  });

  /** First time the entry list lands, pick a domain so something is shown. */
  $effect(() => {
    if (!open) return;
    if (activeDomain && (activeDomain === 'custom' || domains.includes(activeDomain))) return;
    activeDomain = domains[0] ?? 'custom';
  });

  const filteredEntries = $derived(
    activeDomain && activeDomain !== 'custom'
      ? entries.filter((e) => e.domain === activeDomain)
      : []
  );

  $effect(() => {
    if (!filteredEntries.length) {
      selectedId = null;
      return;
    }
    if (!selectedId || !filteredEntries.some((e) => e.id === selectedId)) {
      selectedId = filteredEntries[0].id;
    }
  });

  const selectedEntry = $derived(
    filteredEntries.find((e) => e.id === selectedId) ?? null
  );

  // Highlight bracketed placeholders like [data type] inside the preview.
  const previewParts = $derived.by<{ text: string; placeholder: boolean }[]>(() => {
    if (!selectedEntry) return [];
    const text = selectedEntry.prompt_text;
    const parts: { text: string; placeholder: boolean }[] = [];
    const re = /\[[^\]\n]+\]/g;
    let last = 0;
    let m: RegExpExecArray | null;
    while ((m = re.exec(text)) !== null) {
      if (m.index > last) parts.push({ text: text.slice(last, m.index), placeholder: false });
      parts.push({ text: m[0], placeholder: true });
      last = re.lastIndex;
    }
    if (last < text.length) parts.push({ text: text.slice(last), placeholder: false });
    return parts;
  });

  // --- Actions -------------------------------------------------------------

  async function createCustom() {
    if (!customTitle.trim() || !customText.trim()) {
      createError = 'Title and prompt text are required.';
      return;
    }
    creating = true;
    createError = null;
    try {
      const resp = await fetch('/api/prompts', {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({
          domain: 'Custom',
          title: customTitle.trim(),
          prompt_text: customText
        })
      });
      if (!resp.ok) {
        const body = (await resp.json().catch(() => null)) as { detail?: string } | null;
        throw new Error(body?.detail ?? `Failed (${resp.status})`);
      }
      customTitle = '';
      customText = '';
      await fetchEntries();
      activeDomain = 'Custom';
    } catch (err) {
      createError = err instanceof Error ? err.message : 'Unable to create prompt.';
    } finally {
      creating = false;
    }
  }

  async function usePrompt(role: PromptRole) {
    if (!selectedEntry || using) return;
    using = role;
    useError = null;
    useSuccess = null;
    const entry = selectedEntry;
    try {
      // Library and prompt store are one table now, so "use" links the
      // existing prompt to the workspace rather than cloning it. We merge the
      // workspace into the prompt's existing links (PATCH replaces the full
      // set) so other links aren't clobbered.
      const nextWorkspaces = Array.from(
        new Set([...(entry.workspaces ?? []), workspaceId])
      );
      const resp = await fetch(`/api/prompts/${entry.id}`, {
        method: 'PATCH',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({ workspaces: nextWorkspaces })
      });
      if (!resp.ok) {
        const body = (await resp.json().catch(() => null)) as { detail?: string } | null;
        throw new Error(body?.detail ?? `Failed (${resp.status})`);
      }
      const updated = (await resp.json()) as PromptLibraryEntry;
      // Keep the local copy's links current so a second "use" is a no-op.
      entries = entries.map((e) =>
        e.id === updated.id ? { ...e, workspaces: updated.workspaces } : e
      );
      useSuccess = `Added to the workspace as ${role} prompt.`;
      onPromptCreated?.({ id: entry.id, name: entry.title, promptType: role });
    } catch (err) {
      useError = err instanceof Error ? err.message : 'Unable to add prompt.';
    } finally {
      using = null;
    }
  }

  /** Focus + select the rename input the moment it mounts. */
  function autofocus(node: HTMLInputElement) {
    node.focus();
    node.select();
  }

  function handleKey(event: KeyboardEvent) {
    if (event.key === 'Escape' && open) {
      // An in-progress edit swallows the first Escape; a second closes.
      if (editing) {
        cancelEdit();
        return;
      }
      onClose();
    }
  }
</script>

<svelte:window onkeydown={handleKey} />

{#if open}
  <div class="modal-backdrop">
    <div
      class="modal"
      role="dialog"
      aria-modal="true"
      aria-label="Prompt Library"
    >
      <header class="modal-header">
        <h2>Prompt Library</h2>
        <div class="header-search">
          <input
            class="search-input"
            type="search"
            placeholder="Search"
            value={search}
            oninput={(e) => onSearchInput((e.currentTarget as HTMLInputElement).value)}
          />
          <svg class="search-icon" width="16" height="16" viewBox="0 0 24 24" fill="none" aria-hidden="true">
            <circle cx="11" cy="11" r="6" stroke="currentColor" stroke-width="1.5" />
            <path d="m20 20-3.5-3.5" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" />
          </svg>
        </div>
        <button class="close-button" type="button" aria-label="Close" onclick={onClose}>×</button>
      </header>

      <div class="modal-body">
        <aside class="domain-rail">
          <button
            class="primary-button accent"
            class:active={activeDomain === 'custom'}
            type="button"
            style="margin: var(--space-3);"
            onclick={() => (activeDomain = 'custom')}
          >
            + &nbsp; Custom
          </button>
          <div class="domain-list">
            {#if loading}
              <p class="muted small">Loading…</p>
            {:else if loadError}
              <p class="error small">{loadError}</p>
            {:else if domains.length === 0}
              <p class="muted small">No prompts yet.</p>
            {:else}
              {#each domains as domain (domain)}
                <button
                  class="domain-item"
                  class:active={activeDomain === domain}
                  type="button"
                  onclick={() => (activeDomain = domain)}
                >
                  {domain}
                </button>
              {/each}
            {/if}
          </div>
        </aside>

        <section class="entries-rail">
          {#if activeDomain === 'custom'}
            <h3 class="rail-title">Create custom prompt</h3>
            <label class="field-block">
              <span class="field-label">Title</span>
              <input
                class="field"
                type="text"
                maxlength="64"
                placeholder="e.g. Weekly retro questions"
                bind:value={customTitle}
              />
            </label>
            <label class="field-block">
              <span class="field-label">Prompt text</span>
              <textarea
                class="textarea"
                rows="10"
                placeholder="Write the prompt. Use [bracketed] placeholders for variables."
                bind:value={customText}
              ></textarea>
            </label>
            {#if createError}
              <p class="error small">{createError}</p>
            {/if}
            <div class="actions">
              <button
                class="primary-button accent"
                type="button"
                disabled={creating}
                onclick={createCustom}
              >
                {creating ? 'Saving…' : 'Save to library'}
              </button>
            </div>
          {:else}
            <ul class="entry-list">
              {#each filteredEntries as entry (entry.id)}
                <li class="entry-row" class:active={selectedId === entry.id}>
                  {#if renamingId === entry.id}
                    <input
                      class="entry-rename-input"
                      type="text"
                      maxlength="64"
                      value={renameValue}
                      disabled={renameSaving}
                      oninput={(e) => (renameValue = (e.currentTarget as HTMLInputElement).value)}
                      onkeydown={(e) => {
                        if (e.key === 'Enter') void commitRename(entry);
                        else if (e.key === 'Escape') cancelRename();
                      }}
                      onblur={() => void commitRename(entry)}
                      use:autofocus
                    />
                  {:else}
                    <button
                      class="entry-item"
                      type="button"
                      onclick={() => (selectedId = entry.id)}
                    >
                      {entry.title}
                    </button>
                    <button
                      class="entry-rename"
                      type="button"
                      aria-label="Rename prompt"
                      title="Rename"
                      onclick={(e) => startRename(entry, e)}
                    >
                      <svg width="14" height="14" viewBox="0 0 24 24" fill="none" aria-hidden="true">
                        <path
                          d="M4 20h4l10.5-10.5a2 2 0 0 0 0-2.83l-1.17-1.17a2 2 0 0 0-2.83 0L4 16v4Z"
                          stroke="currentColor"
                          stroke-width="1.5"
                          stroke-linejoin="round"
                        />
                      </svg>
                    </button>
                  {/if}
                </li>
              {/each}
              {#if filteredEntries.length === 0 && !loading}
                <p class="muted small">No prompts in this category.</p>
              {/if}
            </ul>
          {/if}
        </section>

        <section class="preview">
          {#if activeDomain === 'custom'}
            <div class="preview-empty muted">
              Use the form on the left to add a prompt to the library.
            </div>
          {:else if selectedEntry}
            <header class="preview-header">
              <span class="preview-eyebrow">{editing ? 'EDIT' : 'PREVIEW'}</span>
              {#if !editing}
                <button
                  class="preview-edit"
                  type="button"
                  aria-label="Edit prompt"
                  title="Edit prompt"
                  onclick={startEdit}
                >
                  <svg width="15" height="15" viewBox="0 0 24 24" fill="none" aria-hidden="true">
                    <path
                      d="M4 20h4l10.5-10.5a2 2 0 0 0 0-2.83l-1.17-1.17a2 2 0 0 0-2.83 0L4 16v4Z"
                      stroke="currentColor"
                      stroke-width="1.5"
                      stroke-linejoin="round"
                    />
                  </svg>
                </button>
              {/if}
            </header>
            {#if editing}
              <div class="edit-body">
                <label class="field-block">
                  <span class="field-label">Title</span>
                  <input
                    class="field"
                    type="text"
                    maxlength="64"
                    disabled={editSaving}
                    bind:value={editTitle}
                  />
                </label>
                <label class="field-block edit-text-block">
                  <span class="field-label">Prompt text</span>
                  <textarea
                    class="textarea edit-textarea"
                    disabled={editSaving}
                    bind:value={editText}
                  ></textarea>
                </label>
              </div>
              {#if editError}
                <p class="error small">{editError}</p>
              {/if}
              <div class="preview-actions">
                <button
                  class="ghost-button"
                  type="button"
                  disabled={editSaving}
                  onclick={cancelEdit}
                >
                  Cancel
                </button>
                <button
                  class="primary-button accent"
                  type="button"
                  disabled={editSaving}
                  onclick={() => void saveEdit()}
                >
                  {editSaving ? 'Saving…' : 'Save'}
                </button>
              </div>
            {:else}
              <article class="preview-body">
                {#each previewParts as part, i (i)}
                  {#if part.placeholder}
                    <span class="placeholder">{part.text}</span>
                  {:else}
                    <span>{part.text}</span>
                  {/if}
                {/each}
              </article>
              {#if useError}
                <p class="error small">{useError}</p>
              {/if}
              {#if useSuccess}
                <p class="success small">{useSuccess}</p>
              {/if}
              <div class="preview-actions">
                <span class="use-as muted">Use as</span>
                {#each PROMPT_ROLES as role (role.key)}
                  <button
                    class="role-button"
                    type="button"
                    style:--role-color={role.color}
                    disabled={using !== null}
                    onclick={() => void usePrompt(role.key)}
                  >
                    {using === role.key ? 'Adding…' : role.label}
                  </button>
                {/each}
              </div>
            {/if}
          {:else}
            <div class="preview-empty muted">Select a prompt to preview it here.</div>
          {/if}
        </section>
      </div>
    </div>
  </div>
{/if}

<style>
  .modal-backdrop {
    position: fixed;
    inset: 0;
    background: rgba(15, 23, 42, 0.45);
    display: flex;
    align-items: center;
    justify-content: center;
    z-index: 50;
    padding: var(--space-6);
  }

  .modal {
    background: var(--color-surface);
    border: 1px solid var(--color-border);
    border-radius: var(--radius-md);
    box-shadow: 0 24px 64px rgba(15, 23, 42, 0.25);
    width: min(1100px, 100%);
    height: min(720px, 92vh);
    display: flex;
    flex-direction: column;
    overflow: hidden;
  }

  .modal-header {
    display: grid;
    grid-template-columns: auto minmax(0, 1fr) auto;
    align-items: center;
    gap: var(--space-4);
    padding: var(--space-6) var(--space-8);
    border-bottom: 1px solid var(--color-border);
  }

  .modal-header h2 {
    margin: 0;
    font-size: 20px;
    font-weight: 700;
  }

  .header-search {
    position: relative;
    max-width: 640px;
    width: 100%;
    justify-self: center;
  }

  .search-input {
    width: 100%;
    height: 40px;
    padding: 0 36px 0 14px;
    border: 1px solid var(--color-border);
    border-radius: var(--radius-md);
    background: var(--color-surface);
    font-size: 14px;
    color: var(--color-text-primary);
  }

  .search-input::placeholder {
    color: var(--color-text-secondary);
  }

  .search-icon {
    position: absolute;
    right: 12px;
    top: 50%;
    transform: translateY(-50%);
    color: var(--color-text-secondary);
    pointer-events: none;
  }

  .close-button {
    border: none;
    background: transparent;
    font-size: 26px;
    line-height: 1;
    padding: 4px 10px;
    cursor: pointer;
    color: var(--color-text-secondary);
    border-radius: var(--radius-sm);
  }

  .close-button:hover {
    background: var(--color-surface-hover);
    color: var(--color-text-primary);
  }

  .modal-body {
    flex: 1;
    display: grid;
    grid-template-columns: 220px 280px minmax(0, 1fr);
    min-height: 0;
    padding: var(--space-5) var(--space-6);
    /* gap: var(--space-4);*/
  }

  .domain-rail {
    border-right: 1px solid var(--color-border);
    padding: 0 0 0 0;
    display: flex;
    flex-direction: column;
    gap: var(--space-6);
    overflow-y: auto;
  }

  .domain-list {
    display: grid;
    gap: 2px;
    margin-top: var(--space-3);
    padding: var(--space-3);
    border-top: 1px solid var(--color-border);
  }

  .domain-item {
    display: flex;
    align-items: center;
    text-align: left;
    border: none;
    background: transparent;
    padding: 10px 12px;
    border-radius: var(--radius-md);
    color: var(--color-text-primary);
    font-size: 14px;
    cursor: pointer;
    width: 100%;
  }

  .domain-item:hover {
    background: var(--color-surface-hover);
  }

  .domain-item.active {
    background: var(--color-surface-hover);
    font-weight: 600;
  }

  .entries-rail {
    border-right: 1px solid var(--color-border);
    display: grid;
    gap: var(--space-6);
    align-content: start;
    overflow-y: auto;
    min-height: 0;
    padding: var(--space-4);
  }

  .rail-title {
    margin: 0;
    font-size: 12px;
    font-weight: 700;
    letter-spacing: 0.06em;
    text-transform: uppercase;
    color: var(--color-text-secondary);
  }

  .entry-list {
    list-style: none;
    margin: 0;
    padding: 0;
    display: grid;
    gap: 4px;
  }

  .entry-row {
    display: flex;
    align-items: center;
    gap: 2px;
    border-radius: var(--radius-md);
  }

  .entry-row:hover {
    background: var(--color-surface-hover);
  }

  .entry-row.active {
    background: var(--color-surface-hover);
  }

  .entry-row.active .entry-item {
    font-weight: 600;
  }

  .entry-item {
    display: block;
    flex: 1;
    min-width: 0;
    text-align: left;
    border: none;
    background: transparent;
    padding: 10px 12px;
    border-radius: var(--radius-md);
    color: var(--color-text-primary);
    font-size: 13px;
    cursor: pointer;
  }

  .entry-rename {
    flex: none;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 28px;
    height: 28px;
    margin-right: 6px;
    border: none;
    background: transparent;
    color: var(--color-text-secondary);
    border-radius: var(--radius-sm);
    cursor: pointer;
    opacity: 0;
  }

  .entry-row:hover .entry-rename,
  .entry-row.active .entry-rename {
    opacity: 1;
  }

  .entry-rename:hover {
    background: var(--color-surface);
    color: var(--color-text-primary);
  }

  .entry-rename-input {
    flex: 1;
    width: 100%;
    padding: 8px 10px;
    border: 1px solid var(--color-accent, var(--color-border));
    border-radius: var(--radius-md);
    background: var(--color-surface);
    color: var(--color-text-primary);
    font-size: 13px;
  }

  .field-block {
    display: grid;
    gap: 6px;
  }

  .field-label {
    font-size: 12px;
    font-weight: 600;
    color: var(--color-text-secondary);
  }

  .preview {
    display: grid;
    grid-template-rows: auto 1fr auto auto;
    min-height: 0;
    background: color-mix(in srgb, var(--color-text-primary) 3%, var(--color-surface));
    border-radius: var(--radius-md);
  }

  .preview-header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: var(--space-3);
  }

  .preview-eyebrow {
    font-size: 11px;
    letter-spacing: 0.1em;
    color: var(--color-text-secondary);
    font-weight: 700;
    padding: 5;
  }

  .preview-edit {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 28px;
    height: 28px;
    border: none;
    background: transparent;
    color: var(--color-text-secondary);
    border-radius: var(--radius-sm);
    cursor: pointer;
  }

  .preview-edit:hover {
    background: var(--color-surface-hover);
    color: var(--color-text-primary);
  }

  .edit-body {
    display: grid;
    grid-template-rows: auto minmax(0, 1fr);
    gap: var(--space-3);
    min-height: 0;
    padding: 0 var(--space-3);
  }

  .edit-text-block {
    display: grid;
    grid-template-rows: auto minmax(0, 1fr);
    min-height: 0;
  }

  .edit-textarea {
    height: 100%;
    min-height: 0;
    resize: none;
  }

  .preview-body {
    font-size: 14px;
    line-height: 1.55;
    color: var(--color-text-primary);
    white-space: pre-wrap;
    overflow-y: auto;
    min-height: 0;
    padding: var(--space-3);
  }

  .placeholder {
    color: #c2410c;
    background: color-mix(in srgb, #c2410c 12%, transparent);
    padding: 4px 4px;
    border-radius: 3px;
  }

  .preview-empty {
    display: flex;
    align-items: center;
    justify-content: center;
    font-size: 14px;
    grid-row: 1 / -1;
  }

  .preview-actions {
    margin: var(--space-4);
    display: flex;
    align-items: center;
    justify-content: flex-end;
    gap: var(--space-2);
  }

  .use-as {
    font-size: 12px;
    margin-right: var(--space-1);
  }

  /* One button per prompt role, tinted to match the canvas badge colors. */
  .role-button {
    padding: 8px 14px;
    border: none;
    border-radius: var(--radius-md);
    background: var(--role-color);
    color: #fff;
    font: inherit;
    font-size: 13px;
    font-weight: 600;
    cursor: pointer;
  }

  .role-button:hover:not(:disabled) {
    filter: brightness(0.92);
  }

  .role-button:disabled {
    opacity: 0.55;
    cursor: default;
  }

  .actions {
    display: flex;
    justify-content: flex-end;
    padding: 5;
  }

  .small {
    font-size: 12px;
    margin: 0;
  }

  .error {
    color: var(--color-danger);
  }

  .success {
    color: var(--color-success);
  }
</style>
