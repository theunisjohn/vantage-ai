<script lang="ts">
  import ConsoleShell from '$lib/components/console/ConsoleShell.svelte';
  import type { PageData } from './$types';

  let { data }: { data: PageData } = $props();
  const role = $derived(data.role);
  const navitems = $derived(role?.navitems ?? []);
</script>

<svelte:head>
  <title>Autopilot · Vantage Optimizer</title>
</svelte:head>

<ConsoleShell {navitems} activeId="experiments-autopilot">
  <header class="page-header">
    <div class="page-header-text stack-2">
      <p class="eyebrow">Optimizer → Autopilot</p>
      <h1 class="page-title">Autopilot</h1>
      <p class="page-lead muted">
        Generate synthetic ground truth, run a curated sweep, get param + prompt
        suggestions. Coming in Phase 3 of the MLflow integration plan.
      </p>
    </div>
  </header>

  <article class="empty-card">
    <div class="empty-mark">A</div>
    <div>
      <h2>Autopilot UI is under construction.</h2>
      <p class="muted">The planner, synthetic evals, and recommendation loop will land here.</p>
    </div>
  </article>
</ConsoleShell>

<style>
  .page-header {
    margin-bottom: var(--space-6);
  }
  .page-header-text {
    min-width: 0;
  }
  .page-lead {
    margin: 0;
    font-size: 15px;
  }
  .empty-card {
    display: flex;
    align-items: center;
    gap: var(--space-4);
    padding: var(--space-8);
    border: 1px dashed var(--color-border);
    border-radius: var(--radius-md);
    background: var(--color-surface);
  }
  .empty-card h2 {
    margin: 0 0 var(--space-1);
    font-size: 18px;
  }
  .empty-card p {
    margin: 0;
  }
  .empty-mark {
    display: grid;
    place-items: center;
    width: 52px;
    height: 52px;
    flex: 0 0 auto;
    border-radius: var(--radius-md);
    background: var(--color-accent-soft);
    color: color-mix(in srgb, var(--color-accent) 80%, var(--color-text-primary));
    font-size: 22px;
    font-weight: 700;
  }
</style>
