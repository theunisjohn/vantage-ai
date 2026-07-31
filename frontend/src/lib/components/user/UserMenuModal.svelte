<script lang="ts">
  import { themePreferences } from '$lib/stores/preferences.svelte';
  import { MODE_NAMES, type ModeName } from '$lib/theme/themes';

  type UserSummary = {
    name: string;
    email: string;
    role?: string | null;
    initial?: string;
    groups?: string[];
    roles?: string[];
  };

  type Props = {
    open: boolean;
    user: UserSummary;
    onClose: () => void;
  };

  let { open, user, onClose }: Props = $props();

  let dialogEl: HTMLDivElement | undefined = $state();

  const currentMode = $derived(themePreferences.mode);

  function selectMode(mode: ModeName) {
    themePreferences.setMode(mode);
  }

  function handleBackdropClick(event: MouseEvent) {
    if (event.target === event.currentTarget) onClose();
  }

  function handleKeydown(event: KeyboardEvent) {
    if (event.key === 'Escape') onClose();
  }

  let signingOut = $state(false);

  async function signOut() {
    signingOut = true;
    try {
      await fetch('/api/auth/logout', { method: 'POST' });
    } catch {
      // ignore — endpoint always clears local cookies; navigation handles the rest
    }
    window.location.href = '/login/admin';
  }

  $effect(() => {
    if (!open) return;
    document.addEventListener('keydown', handleKeydown);
    dialogEl?.focus();
    return () => document.removeEventListener('keydown', handleKeydown);
  });
</script>

{#if open}
  <div
    class="backdrop"
    role="presentation"
    onclick={handleBackdropClick}
    onkeydown={(e) => {
      if (e.key === 'Escape') onClose();
    }}
  >
    <div
      class="modal"
      role="dialog"
      aria-modal="true"
      aria-labelledby="user-modal-title"
      tabindex="-1"
      bind:this={dialogEl}
    >
      <header class="modal-header">
        <div class="user-block">
          <span class="avatar" aria-hidden="true">{user.initial ?? user.name[0] ?? '?'}</span>
          <div class="user-text">
            <strong id="user-modal-title">{user.name}</strong>
            <span class="muted">{user.email}</span>
          </div>
        </div>
        <button class="close-button" type="button" aria-label="Close" onclick={onClose}>
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" aria-hidden="true">
            <path
              d="M6 6l12 12M18 6 6 18"
              stroke="currentColor"
              stroke-width="1.5"
              stroke-linecap="round"
            />
          </svg>
        </button>
      </header>

      <section class="section">
        <h3 class="section-title">Profile</h3>
        <dl class="profile-list">
          <div class="profile-row">
            <dt>Name</dt>
            <dd>{user.name}</dd>
          </div>
          <div class="profile-row">
            <dt>Email</dt>
            <dd>{user.email}</dd>
          </div>
          {#if user.role}
            <div class="profile-row">
              <dt>Role</dt>
              <dd>{user.role}</dd>
            </div>
          {/if}
          {#if user.roles && user.roles.length > 0}
            <div class="profile-row">
              <dt>Roles</dt>
              <dd>
                <div class="chip-row">
                  {#each user.roles as role (role)}
                    <span class="chip">{role}</span>
                  {/each}
                </div>
              </dd>
            </div>
          {/if}
          {#if user.groups && user.groups.length > 0}
            <div class="profile-row">
              <dt>Groups</dt>
              <dd>
                <div class="chip-row">
                  {#each user.groups as group (group)}
                    <span class="chip">{group}</span>
                  {/each}
                </div>
              </dd>
            </div>
          {/if}
        </dl>
      </section>

      <section class="section">
        <h3 class="section-title">Preferences</h3>

        <div class="pref-row">
          <span class="pref-label">Mode</span>
          <div class="mode-toggle" role="radiogroup" aria-label="Color mode">
            {#each MODE_NAMES as mode (mode)}
              <button
                class="mode-option"
                class:active={currentMode === mode}
                type="button"
                role="radio"
                aria-checked={currentMode === mode}
                aria-label={mode === 'light' ? 'Light mode' : 'Dark mode'}
                onclick={() => selectMode(mode)}
              >
                <span class="mode-icon" aria-hidden="true">
                  {#if mode === 'light'}
                    <svg width="14" height="14" viewBox="0 0 24 24" fill="none">
                      <circle cx="12" cy="12" r="4" stroke="currentColor" stroke-width="1.5" />
                      <path
                        d="M12 3v2M12 19v2M3 12h2M19 12h2M5.6 5.6l1.4 1.4M17 17l1.4 1.4M5.6 18.4 7 17M17 7l1.4-1.4"
                        stroke="currentColor"
                        stroke-width="1.5"
                        stroke-linecap="round"
                      />
                    </svg>
                  {:else}
                    <svg width="14" height="14" viewBox="0 0 24 24" fill="none">
                      <path
                        d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5Z"
                        stroke="currentColor"
                        stroke-width="1.5"
                        stroke-linejoin="round"
                      />
                    </svg>
                  {/if}
                </span>
                <span>{mode === 'light' ? 'Light' : 'Dark'}</span>
              </button>
            {/each}
          </div>
        </div>
      </section>

      <footer class="modal-footer">
        <button
          class="ghost-button"
          type="button"
          disabled={signingOut}
          onclick={signOut}
        >
          {signingOut ? 'Signing out…' : 'Sign out'}
        </button>
        <button class="primary-button" type="button" onclick={onClose}>Done</button>
      </footer>
    </div>
  </div>
{/if}

<style>
  .backdrop {
    position: fixed;
    inset: 0;
    z-index: 50;
    display: flex;
    align-items: center;
    justify-content: center;
    background: color-mix(in srgb, var(--color-text-primary) 35%, transparent);
    backdrop-filter: blur(2px);
    padding: var(--space-4);
  }

  .modal {
    width: min(100%, 520px);
    max-height: calc(100vh - var(--space-12));
    overflow-y: auto;
    background: var(--color-surface);
    border: 1px solid var(--color-border);
    border-radius: var(--radius-lg);
    box-shadow: var(--shadow-card);
    padding: var(--space-6);
    display: grid;
    gap: var(--space-6);
    outline: none;
  }

  .modal-header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: var(--space-4);
  }

  .user-block {
    display: flex;
    align-items: center;
    gap: var(--space-3);
  }

  .avatar {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 44px;
    height: 44px;
    border-radius: var(--radius-pill);
    background: var(--color-accent);
    color: var(--color-text-inverse);
    font-weight: 600;
    font-size: 16px;
  }

  .user-text {
    display: flex;
    flex-direction: column;
    line-height: 1.2;
  }

  .user-text strong {
    font-size: 16px;
  }

  .user-text .muted {
    font-size: 13px;
  }

  .close-button {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 32px;
    height: 32px;
    border: none;
    border-radius: var(--radius-pill);
    background: transparent;
    color: var(--color-text-secondary);
    cursor: pointer;
  }

  .close-button:hover {
    background: var(--color-surface-hover);
    color: var(--color-text-primary);
  }

  .section {
    display: grid;
    gap: var(--space-3);
  }

  .section-title {
    margin: 0;
    color: var(--color-text-secondary);
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 0.08em;
    text-transform: uppercase;
  }

  .profile-list {
    display: grid;
    gap: var(--space-2);
    margin: 0;
  }

  .profile-row {
    display: grid;
    grid-template-columns: 80px minmax(0, 1fr);
    gap: var(--space-3);
    align-items: center;
    padding: var(--space-2) 0;
    border-bottom: 1px solid var(--color-border);
  }

  .profile-row:last-child {
    border-bottom: none;
  }

  .profile-row dt {
    margin: 0;
    color: var(--color-text-secondary);
    font-size: 12px;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.04em;
  }

  .profile-row dd {
    margin: 0;
    font-size: 14px;
    color: var(--color-text-primary);
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .profile-row dd:has(.chip-row) {
    white-space: normal;
    overflow: visible;
    text-overflow: clip;
  }

  .chip-row {
    display: flex;
    flex-wrap: wrap;
    gap: 4px;
  }

  .chip {
    display: inline-flex;
    align-items: center;
    padding: 2px 10px;
    border-radius: var(--radius-pill);
    background: var(--color-surface-alt);
    color: var(--color-text-primary);
    font-size: 12px;
    font-weight: 600;
  }

  .pref-row {
    display: grid;
    gap: var(--space-2);
  }

  .pref-label {
    color: var(--color-text-secondary);
    font-size: 12px;
    font-weight: 600;
    letter-spacing: 0.04em;
    text-transform: uppercase;
  }

  .mode-toggle {
    display: inline-flex;
    padding: 3px;
    border: 1px solid var(--color-border);
    border-radius: var(--radius-pill);
    background: var(--color-surface-alt);
    width: fit-content;
  }

  .mode-option {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    padding: 6px 14px;
    border: none;
    border-radius: var(--radius-pill);
    background: transparent;
    color: var(--color-text-secondary);
    cursor: pointer;
    font-weight: 500;
    font-size: 13px;
  }

  .mode-option.active {
    background: var(--color-surface);
    color: var(--color-text-primary);
    box-shadow: var(--shadow-card);
  }

  .mode-icon {
    display: inline-flex;
    align-items: center;
    justify-content: center;
  }

  .modal-footer {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: var(--space-3);
    padding-top: var(--space-3);
    border-top: 1px solid var(--color-border);
  }

</style>
