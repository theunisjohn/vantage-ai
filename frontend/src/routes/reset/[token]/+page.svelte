<script lang="ts">
  import { enhance } from '$app/forms';
  import type { ActionData, PageData } from './$types';

  let { data, form }: { data: PageData; form: ActionData } = $props();

  let submitting = $state(false);
  const done = $derived(form?.done === true);
  const errorMessage = $derived(form?.message ?? '');
</script>

<svelte:head>
  <title>Reset password · Vantage</title>
</svelte:head>

<!-- Deliberately neutral: this page (like the login screen) never inherits a
     user's stored theme — it renders in the default Vantage look. -->
<main class="reset-shell">
  <div class="reset-card card">
    <header class="reset-head">
      <h1>Reset your password</h1>
      <!-- `done` wins over `invalid`: the successful reset consumes the
           token, so the load that re-runs after the action reports the
           link as gone — which is expected, not an error. -->
      {#if done}
        <p class="muted">You're all set.</p>
      {:else if data.invalid}
        <p class="muted">This reset link can't be used.</p>
      {:else}
        <p class="muted">
          Choose a new password for <strong>{data.email}</strong>.
        </p>
      {/if}
    </header>

    {#if done}
      <p class="banner success" role="status">
        Password updated. All other sessions have been signed out — you can
        sign in with your new password now.
      </p>
      <a class="primary-button accent" href="/login/admin">Go to sign in</a>
    {:else if data.invalid}
      <p class="banner error" role="alert">{data.reason}</p>
      <a class="primary-button accent" href="/login/forgot">Request a new link</a>
    {:else}
      {#if errorMessage}
        <p class="banner error" role="alert">{errorMessage}</p>
      {/if}
      <form
        method="POST"
        action="?/reset"
        class="reset-form"
        use:enhance={() => {
          submitting = true;
          return async ({ update }) => {
            await update({ reset: false });
            submitting = false;
          };
        }}
      >
        <label class="field-block">
          <span class="field-label">New password</span>
          <input
            class="field"
            type="password"
            name="password"
            required
            minlength="8"
            autocomplete="new-password"
            placeholder="At least 8 characters"
          />
        </label>

        <label class="field-block">
          <span class="field-label">Confirm password</span>
          <input
            class="field"
            type="password"
            name="confirm"
            required
            minlength="8"
            autocomplete="new-password"
            placeholder="Repeat the password"
          />
        </label>

        <button class="primary-button accent" type="submit" disabled={submitting}>
          {submitting ? 'Saving…' : 'Set new password'}
        </button>
      </form>
    {/if}
  </div>
</main>

<style>
  .reset-shell {
    min-height: 100vh;
    display: flex;
    align-items: center;
    justify-content: center;
    padding: var(--space-6);
    background: var(--color-surface-alt);
    color: var(--color-text-primary);
    font-family: var(--font-sans);
  }

  .reset-card {
    width: min(440px, 100%);
    display: grid;
    gap: var(--space-5);
    padding: var(--space-8);
  }

  .reset-head {
    display: grid;
    gap: var(--space-2);
  }

  .reset-head h1 {
    margin: 0;
    font-size: 24px;
  }

  .reset-head p {
    margin: 0;
    font-size: 14px;
  }

  .reset-form {
    display: grid;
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

  .banner {
    margin: 0;
    padding: var(--space-3) var(--space-4);
    border-radius: var(--radius-md);
    font-size: 14px;
    font-weight: 500;
  }

  .banner.error {
    background: color-mix(in srgb, var(--color-danger) 10%, transparent);
    color: var(--color-danger);
  }

  .banner.success {
    background: color-mix(in srgb, var(--color-success) 12%, transparent);
    color: var(--color-text-primary);
  }
</style>
