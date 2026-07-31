<script lang="ts">
  import { enhance } from '$app/forms';
  import { page } from '$app/state';
  import type { SecurityGroup } from '$lib/types/group';
  import { USER_STATUSES, USER_STATUS_LABELS, type AdminUserDetail } from '$lib/types/user';

  type Mode = 'invite' | 'edit';

  type FormError = {
    message?: string;
    /** Set by the ?/generateKey action — the raw key, shown exactly once. */
    apiKey?: string;
    /** Set by the invite/reinvite actions — the raw token, kept as a
     *  manual-share fallback when the invite email couldn't be sent. */
    inviteToken?: string;
    invitedEmail?: string;
    emailSent?: boolean;
    emailError?: string | null;
    values?: {
      email?: string;
      full_name?: string;
      password?: string;
      status?: string;
      allow_api?: boolean;
      groups?: string[];
    };
  } | null;

  type Props = {
    mode: Mode;
    action: string;
    groups: SecurityGroup[];
    user?: AdminUserDetail | null;
    formError?: FormError;
  };

  let {
    mode,
    action,
    groups,
    user = null,
    formError = null
  }: Props = $props();

  const isEdit = $derived(mode === 'edit');
  const selectedGroupIds = $derived(
    new Set(formError?.values?.groups ?? user?.groups ?? [])
  );
  const statusValue = $derived(formError?.values?.status ?? user?.status ?? 'active');
  const allowApiValue = $derived(
    formError?.values?.allow_api ?? user?.allow_api ?? false
  );
  /** Raw key returned once by the generate action this request. */
  const freshApiKey = $derived(formError?.apiKey ?? null);
  /** Raw invite token returned once by the invite/reinvite actions. */
  const inviteLink = $derived(
    formError?.inviteToken ? `${page.url.origin}/invite/${formError.inviteToken}` : null
  );
  const inviteEmailSent = $derived(formError?.emailSent === true);
  const inviteRecipient = $derived(formError?.invitedEmail ?? user?.email ?? 'the user');

  let submitting = $state(false);
  let linkCopied = $state(false);

  async function copyInviteLink() {
    if (!inviteLink) return;
    try {
      await navigator.clipboard.writeText(inviteLink);
      linkCopied = true;
      setTimeout(() => (linkCopied = false), 1600);
    } catch {
      // Clipboard may be unavailable; the link is selectable as fallback.
    }
  }
</script>

<form
  method="POST"
  {action}
  class="card user-form"
  use:enhance={() => {
    submitting = true;
    return async ({ update }) => {
      // Don't reset the form: the API-key actions (generate/revoke) return
      // without redirecting, and a native reset would wipe the other fields
      // (they're uncontrolled), making the subsequent Save invalid. On a real
      // save the action redirects away, so reset is moot there anyway.
      await update({ reset: false });
      submitting = false;
    };
  }}
>
  {#if formError?.message}
    <div class="banner error" role="alert">{formError.message}</div>
  {/if}

  {#if inviteLink && inviteEmailSent}
    <div class="banner success" role="status">
      <strong>Invite email sent to {inviteRecipient}.</strong>
      <span>They can accept it and set a password; activate the account here once they have.</span>
    </div>
  {:else if inviteLink}
    <div class="banner warning" role="status">
      <strong>
        The invite was created, but the email to {inviteRecipient} couldn't be sent
        {#if formError?.emailError}— {formError.emailError}{/if}
      </strong>
      <span>Share this one-time link manually; it won't be shown again.</span>
      <code class="api-key-value">{inviteLink}</code>
      <div class="key-actions">
        <button class="ghost-button" type="button" onclick={copyInviteLink}>
          {linkCopied ? 'Copied!' : 'Copy link'}
        </button>
      </div>
    </div>
  {/if}

  <div class="form-grid">
    <label class="field-block">
      <span class="field-label">Full name</span>
      <input
        class="field"
        type="text"
        name="full_name"
        placeholder="e.g. Ada Lovelace"
        value={formError?.values?.full_name ?? user?.full_name ?? ''}
      />
    </label>

    <label class="field-block">
      <span class="field-label">Email</span>
      <input
        class="field"
        type="email"
        name="email"
        required
        placeholder="user@example.com"
        value={formError?.values?.email ?? user?.email ?? ''}
      />
    </label>

    {#if isEdit}
      <label class="field-block">
        <span class="field-label">Password</span>
        <input
          class="field"
          type="password"
          name="password"
          placeholder="Leave blank to keep existing"
        />
      </label>

      <label class="field-block">
        <span class="field-label">Status</span>
        <select class="field" name="status" value={statusValue}>
          {#each USER_STATUSES as s (s)}
            <option value={s}>{USER_STATUS_LABELS[s]}</option>
          {/each}
        </select>
      </label>
    {/if}

    <label class="checkbox-row active-row">
      <input
        type="checkbox"
        name="allow_api"
        value="true"
        checked={allowApiValue}
      />
      <span>API access</span>
    </label>
  </div>

  <div class="stack-3">
    <div class="section-heading">
      <h3 class="section-title">Member of groups</h3>
      <span class="muted">{groups.length} available</span>
    </div>

    {#if groups.length === 0}
      <p class="muted empty-note">No groups are available to assign.</p>
    {:else}
      <div class="group-grid">
        {#each groups as group (group.id)}
          <label class="checkbox-row group-option">
            <input
              type="checkbox"
              name="groups"
              value={group.id}
              checked={selectedGroupIds.has(group.id)}
            />
            <span>
              <strong>{group.name}</strong>
              <span class="muted">{group.classification_level.replaceAll('_', ' ')}</span>
            </span>
          </label>
        {/each}
      </div>
    {/if}
  </div>

  {#if isEdit && user?.status === 'invited'}
    <div class="stack-3">
      <div class="section-heading">
        <h3 class="section-title">Invite link</h3>
        <span class="muted">Awaiting acceptance</span>
      </div>
      <p class="muted key-hint">
        This account hasn't accepted its invite yet. Resending emails a fresh
        invite link — the previous link stops working immediately.
      </p>
      <div class="key-actions">
        <button
          class="ghost-button"
          type="submit"
          formaction="?/reinvite"
          formnovalidate
          disabled={submitting}
        >
          Resend invite email
        </button>
      </div>
    </div>
  {/if}

  {#if isEdit}
    <div class="stack-3">
      <div class="section-heading">
        <h3 class="section-title">API key</h3>
        {#if user?.api_key_prefix}
          <span class="muted">Active key</span>
        {:else}
          <span class="muted">No key</span>
        {/if}
      </div>

      {#if freshApiKey}
        <div class="banner success" role="status">
          <strong>Copy this key now — it won't be shown again.</strong>
          <code class="api-key-value">{freshApiKey}</code>
        </div>
      {/if}

      <p class="muted key-hint">
        {#if user?.api_key_prefix}
          Current key: <code>{user.api_key_prefix}…</code>. Regenerating
          immediately invalidates the previous key.
        {:else}
          No API key yet. The user also needs <strong>API access</strong> enabled
          (above) to call the API.
        {/if}
      </p>

      <div class="key-actions">
        <button
          class="ghost-button"
          type="submit"
          formaction="?/generateKey"
          formnovalidate
          disabled={submitting}
        >
          {user?.api_key_prefix ? 'Regenerate key' : 'Generate key'}
        </button>
        {#if user?.api_key_prefix}
          <button
            class="ghost-button danger"
            type="submit"
            formaction="?/revokeKey"
            formnovalidate
            disabled={submitting}
            onclick={(e) => {
              if (!confirm('Revoke this API key? Existing clients will stop working.')) {
                e.preventDefault();
              }
            }}
          >
            Revoke key
          </button>
        {/if}
      </div>
    </div>
  {/if}

  <div class="actions">
    <a class="ghost-button" href="/users">Close</a>
    <button class="primary-button accent" type="submit" disabled={submitting}>
      {#if submitting}
        {isEdit ? 'Saving…' : 'Inviting…'}
      {:else}
        {isEdit ? 'Save changes' : 'Create invite'}
      {/if}
    </button>
  </div>
</form>

<style>
  .user-form {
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

  .active-row {
    align-self: end;
  }

  .group-grid {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: var(--space-3);
  }

  .group-option {
    align-items: flex-start;
    padding: 12px 14px;
  }

  .group-option span {
    display: grid;
    gap: 2px;
  }

  .group-option .muted {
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

  .banner.success {
    display: grid;
    gap: var(--space-2);
    background: color-mix(in srgb, var(--color-success) 12%, white);
    color: var(--color-text-primary);
  }

  .banner.warning {
    display: grid;
    gap: var(--space-2);
    background: color-mix(in srgb, var(--color-warning) 14%, white);
    color: var(--color-text-primary);
  }

  .api-key-value {
    font-family: var(--font-mono);
    font-size: 13px;
    word-break: break-all;
    user-select: all;
    padding: var(--space-2) var(--space-3);
    background: var(--color-surface);
    border: 1px solid var(--color-border);
    border-radius: var(--radius-sm);
  }

  .key-hint {
    margin: 0;
    font-size: 13px;
  }

  .key-actions {
    display: flex;
    gap: var(--space-3);
  }

  .ghost-button.danger {
    color: var(--color-danger);
    border-color: color-mix(in srgb, var(--color-danger) 40%, transparent);
  }

  .ghost-button.danger:hover {
    background: color-mix(in srgb, var(--color-danger) 10%, transparent);
  }

  @media (max-width: 880px) {
    .form-grid,
    .group-grid {
      grid-template-columns: 1fr;
    }
  }
</style>
