<script lang="ts">
  import { enhance } from '$app/forms';
  import type { ActionData, PageData } from './$types';

  let { data, form }: { data: PageData; form: ActionData } = $props();

  let submitting = $state(false);
  const accepted = $derived(form?.accepted === true);
  const errorMessage = $derived(form?.message ?? '');
</script>

<svelte:head>
  <title>Accept invite · Vantage</title>
</svelte:head>

<!-- Deliberately neutral: this page (like the login screen) never inherits a
     user's stored theme — it renders in the default Vantage look. -->
<main class="invite-shell">
  <div class="invite-card card">
    <header class="invite-head">
      <h1>Welcome to Vantage</h1>
      <!-- `accepted` wins over `invalid`: the successful accept consumes the
           token, so the load that re-runs after the action reports the
           invite as gone — which is expected, not an error. -->
      {#if accepted}
        <p class="muted">You're all set.</p>
      {:else if data.invalid}
        <p class="muted">This invite can't be used.</p>
      {:else}
        <p class="muted">
          You've been invited as <strong>{data.email}</strong>. Choose a password
          to accept the invite.
        </p>
      {/if}
    </header>

    {#if accepted}
      <p class="banner success" role="status">
        Invite accepted. An administrator will activate your account — once
        that's done you can sign in.
      </p>
      <a class="primary-button accent" href="/login/admin">Go to sign in</a>
    {:else if data.invalid}
      <p class="banner error" role="alert">{data.reason}</p>
    {:else}
      {#if errorMessage}
        <p class="banner error" role="alert">{errorMessage}</p>
      {/if}
      <form
        method="POST"
        action="?/accept"
        class="invite-form"
        use:enhance={() => {
          submitting = true;
          return async ({ update }) => {
            await update({ reset: false });
            submitting = false;
          };
        }}
      >
        <label class="field-block">
          <span class="field-label">Full name</span>
          <input
            class="field"
            type="text"
            name="full_name"
            placeholder="e.g. Ada Lovelace"
            value={form?.fullName ?? data.fullName ?? ''}
          />
        </label>

        <label class="field-block">
          <span class="field-label">Password</span>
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
          {submitting ? 'Accepting…' : 'Accept invite'}
        </button>
      </form>
    {/if}
  </div>
</main>

<style>
  .invite-shell {
    min-height: 100vh;
    display: flex;
    align-items: center;
    justify-content: center;
    padding: var(--space-6);
    background: var(--color-surface-alt);
    color: var(--color-text-primary);
    font-family: var(--font-sans);
  }

  .invite-card {
    width: min(440px, 100%);
    display: grid;
    gap: var(--space-5);
    padding: var(--space-8);
  }

  .invite-head {
    display: grid;
    gap: var(--space-2);
  }

  .invite-head h1 {
    margin: 0;
    font-size: 24px;
  }

  .invite-head p {
    margin: 0;
    font-size: 14px;
  }

  .invite-form {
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
