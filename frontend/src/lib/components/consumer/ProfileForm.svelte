<script lang="ts">
  import type { CurrentUser } from '$lib/types/user';
  import { isValidPassword, PASSWORD_RULE_MESSAGE } from '$lib/password';

  let { user }: { user: CurrentUser | null } = $props();

  // Seed the editable name from the prop once — the field is the user's
  // draft after that, not a mirror of the (JWT-derived) prop.
  // svelte-ignore state_referenced_locally
  let fullName = $state(user?.full_name ?? '');
  let currentPassword = $state('');
  let newPassword = $state('');
  let confirmPassword = $state('');

  let saving = $state(false);
  let error = $state<string | null>(null);
  let saved = $state(false);

  async function save(event: SubmitEvent) {
    event.preventDefault();
    error = null;
    saved = false;

    const wantsPassword = newPassword.length > 0 || confirmPassword.length > 0;
    if (wantsPassword) {
      if (!isValidPassword(newPassword)) {
        error = PASSWORD_RULE_MESSAGE;
        return;
      }
      if (newPassword !== confirmPassword) {
        error = 'New passwords do not match.';
        return;
      }
      if (!currentPassword) {
        error = 'Enter your current password to set a new one.';
        return;
      }
    }

    saving = true;
    try {
      const resp = await fetch('/api/auth/profile', {
        method: 'PATCH',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({
          full_name: fullName.trim() || null,
          current_password: wantsPassword ? currentPassword : null,
          new_password: wantsPassword ? newPassword : null
        })
      });
      if (!resp.ok) {
        try {
          const body = (await resp.json()) as { detail?: string };
          error = typeof body.detail === 'string' ? body.detail : `Update failed (status ${resp.status}).`;
        } catch {
          error = `Update failed (status ${resp.status}).`;
        }
        return;
      }
      currentPassword = '';
      newPassword = '';
      confirmPassword = '';
      saved = true;
      // The name shown in headers comes from the JWT, so it catches up on
      // the next token refresh/sign-in — worth saying out loud.
      if (user) user.full_name = fullName.trim() || user.full_name;
    } catch (err) {
      error = `Update failed: ${err instanceof Error ? err.message : String(err)}`;
    } finally {
      saving = false;
    }
  }
</script>

<form class="pf" onsubmit={save}>
  <p class="pf-hint">Signed in as <strong>{user?.email ?? 'unknown'}</strong></p>

  {#if error}
    <p class="pf-banner pf-error" role="alert">{error}</p>
  {/if}
  {#if saved}
    <p class="pf-banner pf-saved" role="status">
      Profile updated. A new name shows up everywhere after your next sign-in.
    </p>
  {/if}

  <label class="pf-field">
    <span class="pf-label">Full name</span>
    <input class="pf-input" type="text" bind:value={fullName} disabled={saving} />
  </label>

  <div class="pf-rule" aria-hidden="true"></div>

  <label class="pf-field">
    <span class="pf-label">Current password</span>
    <input
      class="pf-input"
      type="password"
      autocomplete="current-password"
      placeholder="Required to change password"
      bind:value={currentPassword}
      disabled={saving}
    />
  </label>

  <label class="pf-field">
    <span class="pf-label">New password</span>
    <input
      class="pf-input"
      type="password"
      autocomplete="new-password"
      placeholder="At least 8 characters"
      bind:value={newPassword}
      disabled={saving}
    />
  </label>

  <label class="pf-field">
    <span class="pf-label">Confirm new password</span>
    <input
      class="pf-input"
      type="password"
      autocomplete="new-password"
      placeholder="Repeat the new password"
      bind:value={confirmPassword}
      disabled={saving}
    />
  </label>

  <button class="pf-save" type="submit" disabled={saving}>
    {saving ? 'Saving…' : 'Save profile'}
  </button>
</form>

<style>
  /* Themed through the shells' --tb-* custom properties (same contract as
     the toy-box panel), so the form fits whichever dashboard hosts it. */
  .pf {
    display: grid;
    gap: 10px;
  }

  .pf-hint {
    margin: 0;
    font-size: 12px;
    color: var(--tb-muted, #77777f);
  }

  .pf-banner {
    margin: 0;
    padding: 8px 12px;
    border-radius: var(--tb-radius-sm, 8px);
    font-size: 12.5px;
  }

  .pf-error {
    border: 1px solid var(--tb-danger, #dc2626);
    background: color-mix(in srgb, var(--tb-danger, #dc2626) 8%, transparent);
    color: var(--tb-danger, #dc2626);
  }

  .pf-saved {
    border: 1px solid var(--tb-accent, #6366f1);
    background: color-mix(in srgb, var(--tb-accent, #6366f1) 10%, transparent);
    color: var(--tb-ink, #1c1c1c);
  }

  .pf-field {
    display: grid;
    gap: 4px;
  }

  .pf-label {
    font-size: 11px;
    font-weight: 600;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    color: var(--tb-muted, #77777f);
  }

  .pf-input {
    padding: 8px 10px;
    border: var(--tb-border-width, 1px) solid var(--tb-border, #d9d9de);
    border-radius: var(--tb-radius-sm, 8px);
    background: transparent;
    color: var(--tb-ink, #1c1c1c);
    font: inherit;
    font-size: 13px;
  }

  .pf-input::placeholder {
    color: var(--tb-muted, #77777f);
  }

  .pf-input:focus {
    outline: none;
    border-color: var(--tb-accent, #6366f1);
  }

  .pf-input:disabled {
    opacity: 0.55;
  }

  .pf-rule {
    height: 1px;
    background: var(--tb-border, #d9d9de);
    margin: 2px 0;
  }

  .pf-save {
    justify-self: end;
    padding: 8px 18px;
    border: none;
    border-radius: var(--tb-radius-sm, 8px);
    background: var(--tb-accent, #6366f1);
    color: var(--tb-on-accent, #fff);
    font: inherit;
    font-size: 13px;
    font-weight: 600;
    cursor: pointer;
  }

  .pf-save:hover:not(:disabled) {
    filter: brightness(0.94);
  }

  .pf-save:disabled {
    opacity: 0.55;
    cursor: default;
  }
</style>
