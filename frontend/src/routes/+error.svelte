<script lang="ts">
  import { page } from '$app/state';

  const status = $derived(page.status);
  const message = $derived(page.error?.message ?? '');
  const user = $derived(page.data?.user ?? null);
  const role = $derived(page.data?.role ?? null);

  const title = $derived.by(() => {
    if (status === 403) return 'Not authorised';
    if (status === 404) return 'Page not found';
    return 'Something went wrong';
  });

  const body = $derived.by(() => {
    if (status === 403) {
      return message || 'Your role does not have access to this page.';
    }
    if (status === 404) {
      return message || 'The page you are looking for does not exist.';
    }
    return message || 'An unexpected error occurred.';
  });

  const backHref = $derived.by(() => {
    if (!user) return '/login/admin';
    const dashboard = role?.dashboard_route ?? 'admin/dashboard';
    return '/' + dashboard.replace(/^\/+/, '');
  });

  const backLabel = $derived(user ? 'Back to dashboard' : 'Sign in');
</script>

<svelte:head>
  <title>{title} · Vantage</title>
</svelte:head>

<main class="error-shell">
  <article class="error-card card stack-4">
    <p class="eyebrow">Error {status}</p>
    <h1 class="error-title">{title}</h1>
    <p class="error-body muted">{body}</p>
    <a class="primary-button accent" href={backHref}>{backLabel}</a>
  </article>
</main>

<style>
  .error-shell {
    display: flex;
    align-items: center;
    justify-content: center;
    min-height: 100vh;
    padding: var(--space-6);
    background: var(--color-surface);
  }

  .error-card {
    max-width: 480px;
    width: 100%;
    padding: var(--space-8);
    text-align: left;
  }

  .error-title {
    margin: 0;
    font-size: 22px;
    font-weight: 700;
  }

  .error-body {
    margin: 0;
    font-size: 14px;
    line-height: 1.5;
  }
</style>
