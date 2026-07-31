<script lang="ts">
  import { enhance } from '$app/forms';
  import type { ActionData } from './$types';

  let { form }: { form: ActionData } = $props();

  let submitting = $state(false);
  const sent = $derived(form?.sent === true);
  const errorMessage = $derived(form?.message ?? '');
  const initialEmail = $derived(form?.values?.email ?? '');
</script>

<svelte:head>
  <title>Forgot password · Vantage</title>
</svelte:head>

<main class="forgot-shell">
  <div class="forgot-card card">
    <header class="forgot-head">
      <h1>Forgot your password?</h1>
      {#if sent}
        <p class="muted">Check your inbox.</p>
      {:else}
        <p class="muted">
          Enter your account email and we'll send you a link to reset your
          password.
        </p>
      {/if}
    </header>

    {#if sent}
      <p class="banner success" role="status">
        If that email has an account, a reset link is on its way. The link
        expires after an hour.
      </p>
      <a class="primary-button accent" href="/login/admin">Back to sign in</a>
    {:else}
      {#if errorMessage}
        <p class="banner error" role="alert">{errorMessage}</p>
      {/if}
      <form
        method="POST"
        class="forgot-form"
        use:enhance={() => {
          submitting = true;
          return async ({ update }) => {
            await update({ reset: false });
            submitting = false;
          };
        }}
      >
        <label class="field-block">
          <span class="field-label">Email address</span>
          <input
            class="field"
            type="email"
            name="email"
            autocomplete="email"
            placeholder="my.name@test.com"
            value={initialEmail}
            required
          />
        </label>

        <button class="primary-button accent" type="submit" disabled={submitting}>
          {submitting ? 'Sending…' : 'Send reset link'}
        </button>
      </form>
      <p class="back-link">
        <a href="/login/admin">Back to sign in</a>
      </p>
    {/if}
  </div>
</main>

<style>
  .forgot-shell {
    min-height: 100vh;
    display: flex;
    align-items: center;
    justify-content: center;
    padding: var(--space-6);
    background: var(--color-surface-alt);
    color: var(--color-text-primary);
    font-family: var(--font-sans);
  }

  .forgot-card {
    width: min(440px, 100%);
    display: grid;
    gap: var(--space-5);
    padding: var(--space-8);
  }

  .forgot-head {
    display: grid;
    gap: var(--space-2);
  }

  .forgot-head h1 {
    margin: 0;
    font-size: 24px;
  }

  .forgot-head p {
    margin: 0;
    font-size: 14px;
  }

  .forgot-form {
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

  .back-link {
    margin: 0;
    text-align: center;
    font-size: 14px;
  }

  .back-link a {
    color: var(--color-accent);
    font-weight: 600;
    text-decoration: none;
  }
</style>
