<script lang="ts">
  import type { adminJourneySteps } from '$lib/mock/admin-journey';

  let {
    steps
  }: {
    steps: typeof adminJourneySteps;
  } = $props();
</script>

<div class="journey-steps">
  {#each steps as step}
    <article class="journey-step">
      <div class="journey-step-index">{step.index}</div>
      <div class="stack-2">
        <strong>{step.title}</strong>
        <span class="muted">{step.description}</span>
      </div>
    </article>
  {/each}
</div>
