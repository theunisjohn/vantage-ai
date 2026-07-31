<script lang="ts">
  import { enhance } from '$app/forms';
  import { invalidateAll } from '$app/navigation';
  import CollectionsModal from '$lib/components/collections/CollectionsModal.svelte';
  import type {
    SecurityGroup,
    SecurityGroupDetail,
    SecurityRole
  } from '$lib/types/group';
  import type { WorkspaceListItem } from '$lib/types/workspace';

  type Mode = 'create' | 'edit';

  type DocumentCollectionOption = {
    id: string;
    name: string;
  };

  type FormError = {
    message?: string;
    values?: {
      name?: string;
      description?: string;
      classification_level?: string;
      parent_group_id?: string;
      is_fixed?: boolean;
      workspaces?: string[];
      roles?: string[];
      document_collections?: string[];
    };
  } | null;

  type Props = {
    mode: Mode;
    action: string;
    groups: SecurityGroup[];
    workspaces: WorkspaceListItem[];
    roles: SecurityRole[];
    documentCollections?: DocumentCollectionOption[];
    group?: SecurityGroupDetail | null;
    formError?: FormError;
  };

  let {
    mode,
    action,
    groups,
    workspaces,
    roles,
    documentCollections = [],
    group = null,
    formError = null
  }: Props = $props();

  const isEdit = $derived(mode === 'edit');
  const classifications = [
    'UNCLASSIFIED',
    'INTERNAL',
    'CONFIDENTIAL',
    'SECRET',
    'TOP_SECRET'
  ];

  const selectedWorkspaceIds = $derived(
    new Set(formError?.values?.workspaces ?? group?.workspaces ?? [])
  );

  const selectedRoleIds = $derived(
    new Set(formError?.values?.roles ?? group?.roles ?? [])
  );

  const selectedCollectionIds = $derived(
    new Set(formError?.values?.document_collections ?? group?.document_collections ?? [])
  );

  const parentGroupId = $derived(
    formError?.values?.parent_group_id ?? group?.parent_group_id ?? ''
  );

  const fixedValue = $derived(
    formError?.values?.is_fixed ?? group?.is_fixed ?? false
  );

  const parentGroups = $derived(
    groups.filter((candidate) => candidate.id !== group?.id)
  );

  let submitting = $state(false);
  let collectionsModalOpen = $state(false);
</script>

<form
  method="POST"
  {action}
  class="card group-form"
  use:enhance={() => {
    submitting = true;
    return async ({ update }) => {
      await update();
      submitting = false;
    };
  }}
>
  {#if formError?.message}
    <div class="banner error" role="alert">{formError.message}</div>
  {/if}

  <div class="form-grid">
    <label class="field-block">
      <span class="field-label">Name</span>
      <input
        class="field"
        type="text"
        name="name"
        required
        placeholder="e.g. Finance Analysts"
        value={formError?.values?.name ?? group?.name ?? ''}
      />
    </label>

    <label class="field-block">
      <span class="field-label">Classification level</span>
      <select
        class="field"
        name="classification_level"
        value={formError?.values?.classification_level ?? group?.classification_level ?? 'UNCLASSIFIED'}
      >
        {#each classifications as classification}
          <option value={classification}>{classification.replaceAll('_', ' ')}</option>
        {/each}
      </select>
    </label>

    <label class="field-block field-block--full">
      <span class="field-label">Description</span>
      <textarea
        class="textarea"
        name="description"
        rows="4"
        required
        placeholder="Describe who belongs in this group and what it can access."
      >{formError?.values?.description ?? group?.description ?? ''}</textarea>
    </label>

    <label class="field-block">
      <span class="field-label">Is subgroup of</span>
      <select class="field" name="parent_group_id" value={parentGroupId}>
        <option value="">— no parent group —</option>
        {#each parentGroups as candidate (candidate.id)}
          <option value={candidate.id}>{candidate.name}</option>
        {/each}
      </select>
    </label>

    <label class="checkbox-row fixed-row">
      <input
        type="checkbox"
        name="is_fixed"
        value="true"
        checked={fixedValue}
      />
      <span>Fixed system group</span>
    </label>
  </div>

  <div class="stack-3">
    <div class="section-heading">
      <h3 class="section-title">Linked workspaces</h3>
      <span class="muted">{workspaces.length} available</span>
    </div>

    {#if workspaces.length === 0}
      <p class="muted empty-note">No workspaces are available to link.</p>
    {:else}
      <div class="workspace-grid">
        {#each workspaces as workspace (workspace.id)}
          <label class="checkbox-row workspace-option">
            <input
              type="checkbox"
              name="workspaces"
              value={workspace.id}
              checked={selectedWorkspaceIds.has(workspace.id)}
            />
            <span>
              <strong>{workspace.name}</strong>
              <span class="muted">{workspace.slug}</span>
            </span>
          </label>
        {/each}
      </div>
    {/if}
  </div>

  <div class="stack-3">
    <div class="section-heading">
      <h3 class="section-title">Linked roles</h3>
      <span class="muted">{roles.length} available</span>
    </div>

    {#if roles.length === 0}
      <p class="muted empty-note">No roles are available to link.</p>
    {:else}
      <div class="workspace-grid">
        {#each roles as r (r.id)}
          <label class="checkbox-row workspace-option">
            <input
              type="checkbox"
              name="roles"
              value={r.id}
              checked={selectedRoleIds.has(r.id)}
            />
            <span>
              <strong>{r.name}</strong>
              <span class="muted">
                clearance {r.clearance_level}{r.description ? ` · ${r.description}` : ''}
              </span>
            </span>
          </label>
        {/each}
      </div>
    {/if}
  </div>

  <div class="stack-3">
    <div class="section-heading">
      <h3 class="section-title">Linked document collections</h3>
      <div class="section-actions">
        <span class="muted">{documentCollections.length} available</span>
        <button
          class="ghost-button small"
          type="button"
          onclick={() => (collectionsModalOpen = true)}
        >
          Manage…
        </button>
      </div>
    </div>

    <p class="muted empty-note">
      Restrict the group's RAG retrieval to the selected collections. Leave empty
      to allow access to every collection within the group's workspaces.
    </p>

    {#if documentCollections.length === 0}
      <p class="muted empty-note">No document collections exist yet.</p>
    {:else}
      <div class="workspace-grid">
        {#each documentCollections as collection (collection.id)}
          <label class="checkbox-row workspace-option">
            <input
              type="checkbox"
              name="document_collections"
              value={collection.id}
              checked={selectedCollectionIds.has(collection.id)}
            />
            <span>
              <strong>{collection.name}</strong>
            </span>
          </label>
        {/each}
      </div>
    {/if}
  </div>

  <div class="actions">
    <a class="ghost-button" href="/groups">Cancel</a>
    <button class="primary-button accent" type="submit" disabled={submitting}>
      {#if submitting}
        {isEdit ? 'Saving…' : 'Creating…'}
      {:else}
        {isEdit ? 'Save changes' : 'Create group'}
      {/if}
    </button>
  </div>
</form>

<CollectionsModal
  open={collectionsModalOpen}
  onClose={() => (collectionsModalOpen = false)}
  onChanged={() => void invalidateAll()}
/>

<style>
  .group-form {
    display: grid;
    gap: var(--space-6);
    padding: var(--space-6);
  }

  .form-grid {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: var(--space-4);
  }

  .field-block {
    display: grid;
    gap: var(--space-2);
  }

  .field-block--full {
    grid-column: 1 / -1;
  }

  .field-label {
    font-size: 13px;
    font-weight: 600;
  }

  .section-heading {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: var(--space-3);
  }

  .section-actions {
    display: inline-flex;
    align-items: center;
    gap: var(--space-3);
  }

  .ghost-button.small {
    padding: 6px 12px;
    font-size: 12px;
  }

  .section-title {
    margin: 0;
    font-size: 14px;
    font-weight: 600;
  }

  .checkbox-row {
    display: inline-flex;
    align-items: center;
    gap: var(--space-2);
    min-height: 44px;
    padding: 0 14px;
    border: 1px solid var(--color-border);
    border-radius: var(--radius-md);
    cursor: pointer;
  }

  .fixed-row {
    align-self: end;
  }

  .workspace-grid {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: var(--space-3);
  }

  .workspace-option {
    align-items: flex-start;
    padding: 12px 14px;
  }

  .workspace-option span {
    display: grid;
    gap: 2px;
  }

  .workspace-option .muted {
    font-size: 12px;
  }

  .empty-note {
    margin: 0;
  }

  .actions {
    display: flex;
    justify-content: flex-end;
    gap: var(--space-3);
  }

  .banner {
    padding: var(--space-3) var(--space-4);
    border-radius: var(--radius-md);
    font-weight: 500;
  }

  .banner.error {
    background: color-mix(in srgb, var(--color-danger) 10%, white);
    color: var(--color-danger);
  }

  @media (max-width: 880px) {
    .form-grid,
    .workspace-grid {
      grid-template-columns: 1fr;
    }
  }
</style>
