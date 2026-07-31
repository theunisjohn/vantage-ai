<script lang="ts">
  import { enhance } from '$app/forms';
  import heroImage from '$lib/assets/auth/admin-login-hero.png';
  import logoMark from '$lib/assets/auth/admin-login-mark.svg';
  import type { ActionData } from './$types';

  let { form }: { form: ActionData } = $props();

  let isSubmitting = $state(false);
  const errorMessage = $derived(form?.message ?? '');
  const initialEmail = $derived(form?.values?.email ?? '');
</script>

<svelte:head>
  <title>Admin Login</title>
</svelte:head>

<main class="admin-login-shell">
  <section class="hero-panel">
    <div class="hero-image-wrap" aria-hidden="true">
      <img class="hero-image" src={heroImage} alt="" />
      <div class="hero-image-overlay"></div>
    </div>

    <div class="hero-content">
      <div class="brand-row">
        <img class="brand-mark" src={logoMark} alt="" />
        <span class="brand-wordmark">Vantage.ai</span>
      </div>

      <div class="hero-copy">
     <h2>Turn ideas into AI agents</h2>
        <p>Build, connect, and deploy intelligent workflows in minutes</p>   
      </div>

      <p class="hero-footer">© 2026 Vantage.ai</p>
    </div>
  </section>

  <section class="form-panel">
    <div class="form-card">
      <header class="form-header">
        <h1>See what's possible</h1>
        <p>Please enter our details to sign in</p>
      </header>

      <form
        class="login-form"
        method="POST"
        use:enhance={() => {
          isSubmitting = true;
          return async ({ update }) => {
            await update();
            isSubmitting = false;
          };
        }}
      >
        <label class="field-group">
          <span>Email address</span>
          <input
            class="login-input"
            type="email"
            name="email"
            autocomplete="email"
            placeholder="my.name@test.com"
            value={initialEmail}
            required
          />
        </label>

        <label class="field-group">
          <span class="field-label-row">
            <span>Password</span>
            <a class="inline-link" href="/login/forgot">Forgot password?</a>
          </span>
          <input
            class="login-input"
            type="password"
            name="password"
            autocomplete="current-password"
            placeholder="••••••••"
            required
          />
        </label>

        {#if errorMessage}
          <p class="login-error" role="alert">{errorMessage}</p>
        {/if}

        <button class="sign-in-button" type="submit" disabled={isSubmitting}>
          {isSubmitting ? 'Signing in...' : 'Sign in'}
        </button>
      </form>


    </div>
  </section>
</main>

<style>
  .admin-login-shell {
    display: grid;
    grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
    min-height: 100vh;
    background: var(--color-surface);
  }

  .hero-panel {
    position: relative;
    min-height: 100vh;
    overflow: hidden;
    background: var(--color-button-dark);
  }

  .hero-image-wrap,
  .hero-image,
  .hero-image-overlay {
    position: absolute;
    inset: 0;
  }

  .hero-image {
    width: 160%;
    max-width: none;
    height: 100%;
    object-fit: cover;
    object-position: 36% center;
  }

  .hero-image-overlay {
    background:
      linear-gradient(58deg, rgba(15, 23, 42, 0.84) 0%, rgba(15, 23, 42, 0.24) 56%, rgba(15, 23, 42, 0.12) 100%),
      linear-gradient(180deg, rgba(15, 23, 42, 0.05) 0%, rgba(15, 23, 42, 0.72) 100%);
  }

  .hero-content {
    position: relative;
    z-index: 1;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
    min-height: 100vh;
    padding: 48px;
    color: var(--color-text-inverse);
  }

  .brand-row {
    display: inline-flex;
    align-items: center;
    gap: 8px;
  }

  .brand-mark {
    width: 32px;
    height: 32px;
    flex: 0 0 auto;
  }

  .brand-wordmark {
    font-size: 20px;
    line-height: 28px;
    font-weight: 700;
    letter-spacing: -0.025em;
  }

  .hero-copy {
    display: grid;
    gap: 16px;
    max-width: 400px;
    margin-top: auto;
    margin-bottom: auto;
  }

  .hero-copy h2 {
    margin: 0;
    font-family: var(--font-sans);
    font-size: clamp(2.25rem, 3vw, 2.75rem);
    line-height: 1.15;
    font-weight: 700;
    letter-spacing: -0.04em;
  }

  .hero-copy p,
  .hero-footer {
    margin: 0;
    color: color-mix(in srgb, var(--color-text-inverse) 80%, transparent);
    font-size: 18px;
    line-height: 28px;
  }

  .hero-footer {
    font-size: 14px;
    line-height: 20px;
    color: color-mix(in srgb, var(--color-text-inverse) 60%, transparent);
  }

  .form-panel {
    display: flex;
    align-items: center;
    justify-content: center;
    min-height: 100vh;
    padding: 96px;
    background: var(--color-surface);
  }

  .form-card {
    display: grid;
    gap: 32px;
    width: min(100%, 448px);
  }

  .form-header {
    display: grid;
    gap: 8px;
  }

  .form-header h1 {
    margin: 0;
    font-family: var(--font-display);
    font-size: clamp(3rem, 5vw, 4rem);
    line-height: 1.08;
    font-weight: 600;
    letter-spacing: -0.04em;
    color: var(--color-text-primary);
  }

  .form-header p {
    margin: 0;
    color: var(--color-text-secondary);
    font-size: 16px;
    line-height: 24px;
  }

  .login-form {
    display: grid;
    gap: 20px;
    padding-top: 16px;
  }

  .field-group {
    display: grid;
    gap: 6px;
    color: var(--color-text-primary);
    font-size: 14px;
    line-height: 20px;
  }

  .field-label-row {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
  }

  .login-input {
    width: 100%;
    height: 48px;
    padding: 0 16px;
    border: 1px solid var(--color-border);
    border-radius: var(--radius-md);
    background: var(--color-surface-alt);
    color: var(--color-text-primary);
    font-size: 16px;
    line-height: 24px;
  }

  .login-input::placeholder {
    color: var(--color-text-secondary);
  }

  .inline-link {
    padding: 0;
    border: 0;
    background: transparent;
    color: var(--color-accent);
    font-size: 14px;
    line-height: 20px;
    cursor: pointer;
    text-decoration: none;
  }

  .sign-in-button {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 12px;
    width: 100%;
    border-radius: var(--radius-md);
    font-size: 16px;
    line-height: 24px;
    cursor: pointer;
    transition:
      transform 120ms ease,
      box-shadow 120ms ease,
      border-color 120ms ease;
  }

  .sign-in-button:hover {
    transform: translateY(-1px);
  }

  .sign-in-button:disabled {
    cursor: wait;
    opacity: 0.72;
    transform: none;
  }

  .sign-in-button {
    min-height: 48px;
    border: 1px solid var(--color-accent);
    background: var(--color-accent);
    color: var(--color-text-inverse);
    font-weight: 700;
    box-shadow: 0 1px 2px var(--color-focus-ring);
  }

  .login-error {
    margin: -4px 0 0;
    color: var(--color-danger);
    font-size: 14px;
    line-height: 20px;
  }

  .request-access {
    margin: 0;
    text-align: center;
    color: var(--color-text-secondary);
    font-size: 14px;
    line-height: 20px;
  }

  .request-access a {
    margin-left: 4px;
    color: var(--color-accent);
    font-weight: 700;
  }

  @media (max-width: 1080px) {
    .admin-login-shell {
      grid-template-columns: 1fr;
    }

    .hero-panel,
    .hero-content,
    .form-panel {
      min-height: auto;
    }

    .hero-panel {
      min-height: 480px;
    }

    .hero-content {
      gap: 96px;
    }
  }

  @media (max-width: 720px) {
    .hero-content,
    .form-panel {
      padding: 32px 24px;
    }

    .hero-panel {
      min-height: 420px;
    }

    .hero-copy h2 {
      font-size: 2rem;
    }

    .hero-copy p {
      font-size: 16px;
      line-height: 24px;
    }

    .form-header h1 {
      font-size: 2.75rem;
    }
  }
</style>
