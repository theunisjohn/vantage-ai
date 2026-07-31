<script lang="ts">
  import { enhance } from '$app/forms';
  import ConsoleShell from '$lib/components/console/ConsoleShell.svelte';
  import type { ActionData, PageData } from './$types';

  let { data, form }: { data: PageData; form: ActionData } = $props();

  const role = $derived(data.role);
  const navitems = $derived(role?.navitems ?? []);
  const source = $derived(data.source);
  const isEdit = $derived(Boolean(data.currentDeployment));
  const hasSchedule = $derived(Boolean(data.currentDeployment || data.currentFlow));
  const modeLabel = $derived(isEdit ? 'Edit schedule' : 'Create schedule');
  const formValues = $derived(form?.values ?? data.initialValues);

  // Deep-link the "View in Prefect" button to this source's most recent flow
  // run (falls back to the general Runs view). Prefect's Runs view filters by
  // flow-run name via the `flowRuns.name` query param.
  const PREFECT_UI_BASE = 'http://localhost:4200';
  const lastRunName = $derived(data.lastRunName);
  const prefectRunUrl = $derived(
    lastRunName
      ? `${PREFECT_UI_BASE}/runs?flowRuns.name=${encodeURIComponent(lastRunName)}`
      : `${PREFECT_UI_BASE}/runs`
  );

  let submitting = $state(false);
  let name = $state('');
  let workPoolName = $state('default-agent-pool');
  let minute = $state('0');
  let hour = $state('2');
  let dayOfMonth = $state('*');
  let month = $state('*');
  let dayOfWeek = $state('*');
  let timezone = $state('Europe/Brussels');
  let active = $state(true);

  const minuteOptions = Array.from({ length: 60 }, (_, value) => String(value));
  const hourOptions = Array.from({ length: 24 }, (_, value) => String(value));
  const dayOfMonthOptions = [
    { value: '*', label: '* (every day)' },
    ...Array.from({ length: 31 }, (_, index) => {
      const value = String(index + 1);
      return { value, label: value };
    })
  ];
  const monthOptions = [
    { value: '*', label: '* (every month)' },
    { value: '1', label: '1 · January' },
    { value: '2', label: '2 · February' },
    { value: '3', label: '3 · March' },
    { value: '4', label: '4 · April' },
    { value: '5', label: '5 · May' },
    { value: '6', label: '6 · June' },
    { value: '7', label: '7 · July' },
    { value: '8', label: '8 · August' },
    { value: '9', label: '9 · September' },
    { value: '10', label: '10 · October' },
    { value: '11', label: '11 · November' },
    { value: '12', label: '12 · December' }
  ];
  const dayOfWeekOptions = [
    { value: '*', label: '* (every weekday)' },
    { value: '0', label: '0 · Sunday' },
    { value: '1', label: '1 · Monday' },
    { value: '2', label: '2 · Tuesday' },
    { value: '3', label: '3 · Wednesday' },
    { value: '4', label: '4 · Thursday' },
    { value: '5', label: '5 · Friday' },
    { value: '6', label: '6 · Saturday' }
  ];

  function timezones(): string[] {
    const intlWithZones = Intl as typeof Intl & {
      supportedValuesOf?: (key: 'timeZone') => string[];
    };
    const supported = intlWithZones.supportedValuesOf?.('timeZone') ?? [
      'Europe/Brussels',
      'UTC',
      'Europe/Amsterdam',
      'Europe/London',
      'America/New_York'
    ];
    return ['Europe/Brussels', ...supported.filter((value) => value !== 'Europe/Brussels')];
  }

  const timezoneOptions = timezones();
  const cronPreview = $derived(`${minute} ${hour} ${dayOfMonth} ${month} ${dayOfWeek}`);
  const slugPreview = $derived(
    name
      .trim()
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, '-')
      .replace(/^-+|-+$/g, '') || 'generated-flow-name'
  );

  $effect(() => {
    name = formValues.name ?? '';
    workPoolName = formValues.work_pool_name ?? 'default-agent-pool';
    minute = formValues.minute ?? '0';
    hour = formValues.hour ?? '2';
    dayOfMonth = formValues.dayOfMonth ?? '*';
    month = formValues.month ?? '*';
    dayOfWeek = formValues.dayOfWeek ?? '*';
    timezone = formValues.timezone ?? 'Europe/Brussels';
    active = formValues.active ?? true;
  });
</script>

<svelte:head>
  <title>{modeLabel} · {source.name} · Vantage</title>
</svelte:head>

<ConsoleShell {navitems} activeId="pipelines">
  <header class="page-header">
    <div class="page-header-text">
      <p class="eyebrow">
        <a class="breadcrumb-link" href="/pipelines">Pipelines</a>
        <span aria-hidden="true">→ Schedule</span>
      </p>
      <h1 class="page-title">{modeLabel}</h1>
      <p class="page-lead muted">
        Configure the Prefect flow and deployment for <strong>{source.name}</strong>.
        Pipeline collection and classification now live on the pipeline itself; this screen only manages the Prefect schedule.
      </p>
    </div>
    
  </header>

  <form
    method="POST"
    action="?/save"
    class="card schedule-form"
    use:enhance={() => {
      submitting = true;
      return async ({ update }) => {
        await update();
        submitting = false;
      };
    }}
  >
    {#if form?.message && form?.values}
      <div class="banner error" role="alert">{form.message}</div>
    {/if}

    <section class="form-section">
      <div class="section-heading">
        <span class="step-badge">1</span>
        <div>
          <h2>Flow</h2>
          <p class="muted">Choose the managed Prefect flow name for this data source.</p>
        </div>
      </div>

      <div class="form-grid">
        <label class="field-block field-block--half">
          <span class="field-label">
            Name
            <span class="required-mark" aria-hidden="true">*</span>
          </span>
          <input
            class="field"
            type="text"
            name="name"
            placeholder="e.g. Finance reports ingest"
            bind:value={name}
            required
          />
          <span class="muted">Prefect name: <code>{slugPreview}</code></span>
        </label>
      </div>
    </section>

    <section class="form-section">
      <div class="section-heading">
        <span class="step-badge">2</span>
        <div>
          <h2>Deployment</h2>
          <p class="muted">Choose the agent pool and translate the cron expression with dropdowns.</p>
        </div>
      </div>

      <div class="form-grid">
        <label class="field-block field-block--half">
          <span class="field-label">Work pool name</span>
          <input
            class="field"
            type="text"
            name="work_pool_name"
            bind:value={workPoolName}
            placeholder="default-agent-pool"
          />
        </label>

        <label class="field-block field-block--half">
          <span class="field-label">Timezone</span>
          <select class="field" name="timezone" bind:value={timezone}>
            {#each timezoneOptions as option}
              <option value={option}>{option}</option>
            {/each}
          </select>
        </label>
      </div>

      <div class="cron-panel">
        <div class="cron-header">
          <span class="field-label">Cron schedule</span>
          <code>{cronPreview}</code>
        </div>

        <div class="cron-grid">
          <label class="field-block">
            <span class="field-label">Minute</span>
            <select class="field" name="minute" bind:value={minute}>
              {#each minuteOptions as option}
                <option value={option}>{option}</option>
              {/each}
            </select>
          </label>

          <label class="field-block">
            <span class="field-label">Hour</span>
            <select class="field" name="hour" bind:value={hour}>
              {#each hourOptions as option}
                <option value={option}>{option}</option>
              {/each}
            </select>
          </label>

          <label class="field-block">
            <span class="field-label">Day of month</span>
            <select class="field" name="day_of_month" bind:value={dayOfMonth}>
              {#each dayOfMonthOptions as option}
                <option value={option.value}>{option.label}</option>
              {/each}
            </select>
          </label>

          <label class="field-block">
            <span class="field-label">Month</span>
            <select class="field" name="month" bind:value={month}>
              {#each monthOptions as option}
                <option value={option.value}>{option.label}</option>
              {/each}
            </select>
          </label>

          <label class="field-block">
            <span class="field-label">Day of week</span>
            <select class="field" name="day_of_week" bind:value={dayOfWeek}>
              {#each dayOfWeekOptions as option}
                <option value={option.value}>{option.label}</option>
              {/each}
            </select>
          </label>
        </div>
      </div>

      <label class="checkbox-inline">
        <input type="checkbox" name="active" value="true" bind:checked={active} />
        <span>Active schedule</span>
      </label>
    </section>

    <div class="actions">
      <a class="ghost-button" href="/pipelines">Cancel</a>
      <a
      class="ghost-button prefect-link"
      href={prefectRunUrl}
      target="_blank"
      rel="noopener noreferrer"
      aria-disabled={!lastRunName}
      title={lastRunName
        ? `Open last run '${lastRunName}' in the Prefect UI`
        : 'No runs yet for this data source'}
      onclick={(event) => {
        if (!lastRunName) event.preventDefault();
      }}
    >
      <svg width="16" height="16" viewBox="0 0 24 24" fill="none" aria-hidden="true">
        <path
          d="M5 4.5 12 9v10.5L5 15V4.5Z"
          stroke="currentColor"
          stroke-width="1.6"
          stroke-linejoin="round"
        />
        <path
          d="m12 9 7-4.5"
          stroke="currentColor"
          stroke-width="1.6"
          stroke-linecap="round"
          stroke-linejoin="round"
        />
      </svg>
      <span>View in Prefect</span>
    </a>
      <button
        class="primary-button accent"
        type="submit"
        disabled={submitting}
      >
        {#if submitting}
          Saving schedule…
        {:else}
          {isEdit ? 'Save schedule' : 'Create schedule'}
        {/if}
      </button>
    </div>
  </form>

  {#if hasSchedule}
    <section class="danger-zone">
      <div class="stack-2">
        <h3 class="section-title">Danger zone</h3>
        <p class="muted">
          Deleting this schedule removes the managed Prefect deployment and flow for
          <strong>{source.name}</strong>. The pipeline itself remains available in Vantage.
        </p>
      </div>
      <form
        method="POST"
        action="?/delete"
        onsubmit={(event) => {
          if (!confirm(`Delete the Prefect schedule for "${source.name}"? This cannot be undone.`)) {
            event.preventDefault();
          }
        }}
      >
        {#if form?.message && !form?.values}
          <div class="banner error danger-banner" role="alert">{form.message}</div>
        {/if}
        <button class="ghost-button danger-button" type="submit">Delete schedule</button>
      </form>
    </section>
  {/if}
</ConsoleShell>

<style>
  .page-header {
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto;
    align-items: start;
    gap: var(--space-4);
    max-width: var(--content-max-width);
    margin-bottom: var(--space-6);
  }

  .page-header-text {
    display: grid;
    gap: var(--space-2);
    min-width: 0;
  }

  /* Deep-link to the Prefect UI (localhost:4200). Prefect brand blue so it
     reads as "leave the app" rather than an in-page action. */
  .prefect-link {
    flex-shrink: 0;
    color: #1860df;
    border-color: color-mix(in srgb, #1860df 30%, var(--color-border));
    text-decoration: none;
    white-space: nowrap;
  }

  .prefect-link:hover {
    background: color-mix(in srgb, #1860df 8%, transparent);
  }

  .prefect-link[aria-disabled='true'] {
    opacity: 0.45;
    cursor: not-allowed;
    pointer-events: none;
  }

  .breadcrumb-link {
    color: var(--color-text-secondary);
    text-decoration: none;
  }

  .breadcrumb-link:hover {
    color: var(--color-text-primary);
  }

  .page-lead {
    margin: 0;
    font-size: 15px;
  }

  .schedule-form {
    display: grid;
    gap: var(--space-6);
    padding: var(--space-6);
  }

  .form-section {
    display: grid;
    gap: var(--space-4);
  }

  .section-heading {
    display: flex;
    align-items: flex-start;
    gap: var(--space-3);
  }

  .section-heading h2 {
    margin: 0 0 4px;
    font-size: 18px;
  }

  .section-heading p {
    margin: 0;
  }

  .step-badge {
    display: inline-grid;
    place-items: center;
    width: 28px;
    height: 28px;
    border-radius: var(--radius-pill);
    background: color-mix(in srgb, var(--color-accent) 14%, var(--color-surface));
    color: var(--color-accent);
    font-size: 12px;
    font-weight: 800;
  }

  .form-grid {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: var(--space-4);
  }

  .field-block {
    display: grid;
    gap: var(--space-2);
  }

  .field-block--half {
    grid-column: span 1;
  }

  .field-label {
    font-size: 13px;
    font-weight: 600;
  }

  .required-mark {
    margin-left: 2px;
    color: var(--color-accent);
  }

  .cron-panel {
    display: grid;
    gap: var(--space-4);
    padding: var(--space-4);
    border: 1px solid var(--color-border);
    border-radius: var(--radius-md);
    background: var(--color-surface-alt);
  }

  .cron-header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: var(--space-3);
  }

  .cron-grid {
    display: grid;
    grid-template-columns: repeat(5, minmax(120px, 1fr));
    gap: var(--space-3);
  }

  .checkbox-inline {
    display: inline-flex;
    align-items: center;
    gap: var(--space-2);
    cursor: pointer;
    font-size: 13px;
    color: var(--color-text-primary);
  }

  .checkbox-inline input[type='checkbox'] {
    accent-color: var(--color-accent);
  }

  .actions {
    display: flex;
    justify-content: flex-end;
    gap: var(--space-3);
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

  .danger-zone {
    margin-top: var(--space-8);
    padding: var(--space-6);
    border: 1px solid var(--color-border);
    border-radius: var(--radius-md);
    display: grid;
    gap: var(--space-4);
  }

  .danger-banner {
    margin-bottom: var(--space-3);
  }

  .danger-button {
    color: var(--color-danger);
    border-color: color-mix(in srgb, var(--color-danger) 30%, var(--color-border));
  }

  .danger-button:hover {
    background: color-mix(in srgb, var(--color-danger) 8%, transparent);
  }

  code {
    padding: 1px 6px;
    border-radius: var(--radius-sm);
    background: var(--color-surface);
    color: var(--color-text-secondary);
    font-family: var(--font-mono);
    font-size: 12px;
  }

  @media (max-width: 980px) {
    .cron-grid {
      grid-template-columns: repeat(2, minmax(0, 1fr));
    }
  }

  @media (max-width: 760px) {
    .form-grid,
    .cron-grid {
      grid-template-columns: 1fr;
    }

    .field-block--half {
      grid-column: 1 / -1;
    }

    .actions {
      flex-direction: column-reverse;
      align-items: stretch;
    }
  }
</style>
