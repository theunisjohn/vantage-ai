<script lang="ts">
  import { enhance } from '$app/forms';
  import logo from '$lib/assets/vantage_logo2.png';
  import type { ActionData } from './$types';

  let { form }: { form: ActionData } = $props();

  let submitting = $state(false);
</script>

<svelte:head>
  <title>Create Admin Login</title>
</svelte:head>

<main class="journey-shell">
  <section class="page-wrap stack-6">
    <div class="brand">
      <img class="brand-logo" src={logo} alt="Vantage logo" />
      <div class="brand-text">
        <span class="brand-name">Vantage.ai</span>
        <span class="brand-eyebrow">Enterprise Console</span>
      </div>
    </div>

    <div class="stack-3">
      <p class="eyebrow">System Setup</p>
      <h1 class="page-title">Create the first admin login.</h1>
      <p class="muted">
        This first-run step establishes the root administrator. It exists before the
        normal login path and unlocks the rest of the setup journey.
      </p>
    </div>

    <article class="card journey-card stack-6">
      <form
        class="stack-4"
        method="POST"
        use:enhance={() => {
          submitting = true;
          return async ({ update }) => {
            await update();
            submitting = false;
          };
        }}
      >
        {#if form?.message}
          <div class="banner error" role="alert">{form.message}</div>
        {/if}

        <label class="stack-2">
          <span>Full name</span>
          <input
            class="field"
            type="text"
            name="full_name"
            placeholder="Avery Administrator"
            value={form?.values?.full_name ?? ''}
          />
        </label>
        <label class="stack-2">
          <span>Email address</span>
          <input
            class="field"
            type="email"
            name="email"
            required
            placeholder="admin@company.com"
            value={form?.values?.email ?? ''}
          />
        </label>
        <label class="stack-2">
          <span>Password</span>
          <input
            class="field"
            type="password"
            name="password"
            required
            placeholder="Create a strong password"
          />
        </label>

        <div class="actions">
          <button class="primary-button accent" type="submit" disabled={submitting}>
            {submitting ? 'Creating account…' : 'Continue to completion provider'}
          </button>
        </div>
      </form>
    </article>
  </section>
</main>

<style>
  .brand {
    display: flex;
    align-items: center;
    justify-content: flex-end;
    gap: var(--space-3);
  }

  .brand-logo {
    width: 45px;
    height: 45px;
    object-fit: contain;
  }

  .brand-text {
    display: flex;
    flex-direction: column;
    line-height: 1.1;
  }

  .brand-name {
    font-weight: 700;
    font-size: 18px;
  }

  .brand-eyebrow {
    color: var(--color-text-secondary);
    font-size: var(--text-caption-size);
    line-height: var(--text-caption-lh);
  }

  .actions {
    display: flex;
    justify-content: flex-end;
    gap: var(--space-3);
    flex-wrap: wrap;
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
</style>
