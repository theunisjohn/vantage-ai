<script lang="ts">
  import { enhance } from '$app/forms';
  import ConsoleShell from '$lib/components/console/ConsoleShell.svelte';
  import { themePreferences } from '$lib/stores/preferences.svelte';
  import { MODE_NAMES, type ModeName } from '$lib/theme/themes';
  import type { PageData, ActionData } from './$types';

  let { data, form }: { data: PageData; form: ActionData } = $props();

  const navitems = $derived(data.role?.navitems ?? []);

  function selectMode(mode: ModeName) {
    themePreferences.setMode(mode);
  }

  const currentTheme = $derived(themePreferences.theme);
  const currentMode = $derived(themePreferences.mode);
</script>

<svelte:head>
  <title>Preferences · Vantage</title>
</svelte:head>

<ConsoleShell {navitems}>
  <header class="page-header">
    <p class="eyebrow">User → Preferences</p>
    <h1 class="page-title">Appearance</h1>
    <p class="page-lead muted">
      Choose between light and dark mode. Changes apply instantly and persist across
      sessions.
    </p>
  </header>

  <div class="canvas-divider"></div>

  <form
    method="POST"
    action="?/save"
    class="preferences-form"
    use:enhance={() => {
      return async ({ update }) => {
        await update({ reset: false });
      };
    }}
  >
    <input type="hidden" name="theme" value={currentTheme} />
    <input type="hidden" name="mode" value={currentMode} />

    {#if form?.message}
      <div class="banner error" role="alert">{form.message}</div>
    {/if}

    <section class="stack-4">
      <div>
        <h2 class="section-title">Mode</h2>
        <p class="muted">Light and dark variants share the same role-based tokens.</p>
      </div>

      <div class="mode-toggle" role="radiogroup" aria-label="Color mode">
        {#each MODE_NAMES as mode (mode)}
          <button
            class="mode-option"
            class:active={currentMode === mode}
            type="button"
            role="radio"
            aria-checked={currentMode === mode}
            onclick={() => selectMode(mode)}
          >
            <span class="mode-icon" aria-hidden="true">
              {#if mode === 'light'}
                <svg width="18" height="18" viewBox="0 0 24 24" fill="none">
                  <circle cx="12" cy="12" r="4" stroke="currentColor" stroke-width="1.5" />
                  <path
                    d="M12 3v2M12 19v2M3 12h2M19 12h2M5.6 5.6l1.4 1.4M17 17l1.4 1.4M5.6 18.4 7 17M17 7l1.4-1.4"
                    stroke="currentColor"
                    stroke-width="1.5"
                    stroke-linecap="round"
                  />
                </svg>
              {:else}
                <svg width="18" height="18" viewBox="0 0 24 24" fill="none">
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
    </section>

    <div class="actions">
      <noscript>
        <button class="primary-button accent" type="submit">Save preferences</button>
      </noscript>
    </div>

    {#if form?.success}
      <p class="muted save-hint">Preferences saved.</p>
    {/if}
  </form>
</ConsoleShell>

<style>
  .page-header {
    display: grid;
    gap: var(--space-2);
    max-width: var(--content-max-width);
  }

  .page-lead {
    margin: 0;
    font-size: 15px;
  }

  .canvas-divider {
    height: 1px;
    margin: var(--space-6) 0 var(--space-8);
    background: var(--color-border);
  }

  .preferences-form {
    display: grid;
    gap: var(--space-8);
    max-width: 720px;
  }

  .mode-toggle {
    display: inline-flex;
    padding: 4px;
    border: 1px solid var(--color-border);
    border-radius: var(--radius-pill);
    background: var(--color-surface-alt);
    width: fit-content;
  }

  .mode-option {
    display: inline-flex;
    align-items: center;
    gap: var(--space-2);
    padding: 8px 16px;
    border: none;
    border-radius: var(--radius-pill);
    background: transparent;
    color: var(--color-text-secondary);
    cursor: pointer;
    font-weight: 500;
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

  .actions {
    display: flex;
    justify-content: flex-end;
    gap: var(--space-3);
  }

  .save-hint {
    margin: 0;
    font-size: 13px;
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
