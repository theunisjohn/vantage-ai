<script lang="ts">
  type Collection = {
    id: string;
    name: string;
    document_count: number;
  };

  type Props = {
    open: boolean;
    onClose: () => void;
    /** Fires whenever the modal mutates the collection set so parents can
     *  refresh their cached lists (e.g. via `invalidateAll()`). */
    onChanged?: () => void;
  };

  let { open, onClose, onChanged }: Props = $props();

  let collections = $state<Collection[]>([]);
  let loading = $state(false);
  let error = $state<string | null>(null);
  let newName = $state('');
  let creating = $state(false);
  let editingId = $state<string | null>(null);
  let editingName = $state('');
  let busyId = $state<string | null>(null);

  async function readError(response: Response, fallback: string): Promise<string> {
    try {
      const body = (await response.json()) as { detail?: string };
      return body.detail ?? fallback;
    } catch {
      return fallback;
    }
  }

  async function load() {
    loading = true;
    error = null;
    try {
      const response = await fetch('/api/data/collections');
      if (!response.ok) {
        error = await readError(response, 'Failed to load collections.');
        return;
      }
      collections = (await response.json()) as Collection[];
    } catch {
      error = 'Unable to reach the collections API.';
    } finally {
      loading = false;
    }
  }

  $effect(() => {
    if (open) {
      newName = '';
      editingId = null;
      editingName = '';
      void load();
    }
  });

  async function createCollection() {
    const name = newName.trim();
    if (!name) return;
    creating = true;
    error = null;
    try {
      const response = await fetch('/api/data/collections', {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({ name })
      });
      if (!response.ok) {
        error = await readError(response, 'Failed to create collection.');
        return;
      }
      newName = '';
      await load();
      onChanged?.();
    } catch {
      error = 'Unable to reach the collections API.';
    } finally {
      creating = false;
    }
  }

  function startRename(c: Collection) {
    editingId = c.id;
    editingName = c.name;
    error = null;
  }

  function cancelRename() {
    editingId = null;
    editingName = '';
  }

  async function saveRename(id: string) {
    const name = editingName.trim();
    if (!name) return;
    busyId = id;
    error = null;
    try {
      const response = await fetch(`/api/data/collections/${id}`, {
        method: 'PATCH',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({ name })
      });
      if (!response.ok) {
        error = await readError(response, 'Failed to rename collection.');
        return;
      }
      editingId = null;
      editingName = '';
      await load();
      onChanged?.();
    } catch {
      error = 'Unable to reach the collections API.';
    } finally {
      busyId = null;
    }
  }

  async function deleteCollection(c: Collection) {
    if (c.document_count > 0) {
      error = `Cannot delete "${c.name}" — it still contains ${c.document_count} document(s).`;
      return;
    }
    const confirmed =
      typeof window === 'undefined'
        ? true
        : window.confirm(`Delete collection "${c.name}"? This cannot be undone.`);
    if (!confirmed) return;
    busyId = c.id;
    error = null;
    try {
      const response = await fetch(`/api/data/collections/${c.id}`, {
        method: 'DELETE'
      });
      if (response.status !== 204 && !response.ok) {
        error = await readError(response, 'Failed to delete collection.');
        return;
      }
      await load();
      onChanged?.();
    } catch {
      error = 'Unable to reach the collections API.';
    } finally {
      busyId = null;
    }
  }
</script>

{#if open}
  <div
    class="modal-backdrop"
    role="presentation"
    onclick={onClose}
    onkeydown={(e) => {
      if (e.key === 'Escape') onClose();
    }}
  >
    <div
      class="modal"
      role="dialog"
      tabindex="-1"
      aria-modal="true"
      aria-label="Manage document collections"
      onclick={(e) => e.stopPropagation()}
      onkeydown={(e) => e.stopPropagation()}
    >
      <header class="modal-header">
        <h2>Document collections</h2>
        <button class="close" type="button" aria-label="Close" onclick={onClose}>×</button>
      </header>

      <div class="modal-body stack-3">
        {#if error}
          <div class="banner error" role="alert">{error}</div>
        {/if}

        <form
          class="create-row"
          onsubmit={(e) => {
            e.preventDefault();
            void createCollection();
          }}
        >
          <input
            class="field"
            type="text"
            placeholder="New collection name"
            bind:value={newName}
            disabled={creating}
          />
          <button
            class="primary-button accent"
            type="submit"
            disabled={creating || newName.trim().length === 0}
          >
            {creating ? 'Adding…' : 'Add'}
          </button>
        </form>

        {#if loading}
          <p class="muted">Loading…</p>
        {:else if collections.length === 0}
          <p class="muted empty">No collections yet. Add one above to get started.</p>
        {:else}
          <ul class="collection-list">
            {#each collections as c (c.id)}
              <li class="collection-row">
                {#if editingId === c.id}
                  <input
                    class="field rename-input"
                    type="text"
                    bind:value={editingName}
                    onkeydown={(e) => {
                      if (e.key === 'Enter') void saveRename(c.id);
                      if (e.key === 'Escape') cancelRename();
                    }}
                  />
                  <div class="row-actions">
                    <button
                      class="ghost-button"
                      type="button"
                      onclick={cancelRename}
                      disabled={busyId === c.id}
                    >
                      Cancel
                    </button>
                    <button
                      class="primary-button accent small"
                      type="button"
                      onclick={() => saveRename(c.id)}
                      disabled={busyId === c.id || editingName.trim().length === 0}
                    >
                      {busyId === c.id ? 'Saving…' : 'Save'}
                    </button>
                  </div>
                {:else}
                  <div class="name-cell">
                    <strong>{c.name}</strong>
                    <span class="muted count">
                      {c.document_count} {c.document_count === 1 ? 'document' : 'documents'}
                    </span>
                  </div>
                  <div class="row-actions">
                    <button
                      class="ghost-button small"
                      type="button"
                      onclick={() => startRename(c)}
                      disabled={busyId !== null}
                    >
                      Rename
                    </button>
                    <button
                      class="ghost-button small danger"
                      type="button"
                      onclick={() => deleteCollection(c)}
                      disabled={busyId !== null || c.document_count > 0}
                      title={c.document_count > 0
                        ? 'Reassign or remove its documents before deleting.'
                        : 'Delete collection'}
                    >
                      {busyId === c.id ? 'Deleting…' : 'Delete'}
                    </button>
                  </div>
                {/if}
              </li>
            {/each}
          </ul>
        {/if}
      </div>

      <footer class="modal-footer">
        <button class="primary-button accent" type="button" onclick={onClose}>Done</button>
      </footer>
    </div>
  </div>
{/if}

<style>
  .modal-backdrop {
    position: fixed; inset: 0;
    background: rgba(15, 23, 42, 0.45);
    display: flex; align-items: center; justify-content: center;
    z-index: 60;
    padding: var(--space-6);
  }
  .modal {
    background: var(--color-surface);
    border: 1px solid var(--color-border);
    border-radius: var(--radius-md);
    width: min(560px, 100%);
    max-height: 86vh;
    overflow: hidden;
    display: flex; flex-direction: column;
  }
  .modal-header {
    display: flex; align-items: center; justify-content: space-between;
    padding: var(--space-3);
    border-bottom: 1px solid var(--color-border);
  }
  .modal-header h2 { margin: 0; font-size: 16px; font-weight: 700; }
  .close {
    border: none; background: transparent; font-size: 22px; line-height: 1;
    cursor: pointer; color: var(--color-text-secondary);
    padding: 4px 10px; border-radius: var(--radius-sm);
  }
  .close:hover { background: var(--color-surface-hover); color: var(--color-text-primary); }
  .modal-body { padding: var(--space-4) var(--space-6); overflow-y: auto; }
  .modal-footer {
    display: flex; justify-content: flex-end;
    padding: var(--space-3) var(--space-6);
    border-top: 1px solid var(--color-border);
  }

  .create-row {
    display: grid;
    grid-template-columns: 1fr auto;
    gap: var(--space-2);
  }

  .collection-list {
    list-style: none;
    margin: 0;
    padding: 0;
    display: grid;
    gap: var(--space-2);
  }

  .collection-row {
    display: grid;
    grid-template-columns: 1fr auto;
    align-items: center;
    gap: var(--space-3);
    padding: 10px 12px;
    border: 1px solid var(--color-border);
    border-radius: var(--radius-md);
  }

  .name-cell {
    display: grid;
    gap: 2px;
    min-width: 0;
  }

  .name-cell strong { overflow-wrap: anywhere; }

  .count {
    font-size: 12px;
  }

  .rename-input {
    min-width: 0;
  }

  .row-actions {
    display: inline-flex;
    gap: var(--space-2);
    justify-content: flex-end;
  }

  .ghost-button.small,
  .primary-button.small {
    padding: 6px 12px;
    font-size: 12px;
  }

  .ghost-button.danger {
    color: var(--color-danger);
    border-color: color-mix(in srgb, var(--color-danger) 40%, var(--color-border));
  }

  .ghost-button.danger:hover:not(:disabled) {
    background: color-mix(in srgb, var(--color-danger) 8%, transparent);
  }

  .ghost-button:disabled,
  .primary-button:disabled {
    opacity: 0.55;
    cursor: not-allowed;
  }

  .empty {
    margin: 0;
  }

  .banner {
    padding: var(--space-3) var(--space-4);
    border-radius: var(--radius-md);
    font-weight: 500;
  }

  .banner.error {
    background: color-mix(in srgb, var(--color-danger) 10%, transparent);
    color: var(--color-danger);
  }
</style>
