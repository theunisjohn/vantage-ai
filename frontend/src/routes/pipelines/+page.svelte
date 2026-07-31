<script lang="ts">
  import { untrack } from 'svelte';
  import { enhance } from '$app/forms';
  import ConsoleShell from '$lib/components/console/ConsoleShell.svelte';
  import type {
    DataSource,
    Ingestion,
    LlmProvider,
    PrefectDeployment,
    PrefectFlow,
    PrefectLog,
    PrefectFlowRun,
    PrefectFlowRunTrace,
    IngestionLogTraceRow,
    AppLogTraceRow
  } from '$lib/types/dataconnector';
  import type { ActionData, PageData } from './$types';

  let { data, form }: { data: PageData; form: ActionData } = $props();

  const role = $derived(data.role);
  const navitems = $derived(role?.navitems ?? []);
  const sources = $derived<DataSource[]>(data.sources ?? []);
  const ingestions = $derived<Ingestion[]>(data.ingestions ?? []);
  const providers = $derived<LlmProvider[]>(data.providers ?? []);
  const flows = $derived<PrefectFlow[]>(data.flows ?? []);
  const deployments = $derived<PrefectDeployment[]>(data.deployments ?? []);

  // Flow runs and the reference "now" start from the server load, but can be
  // refreshed in-place (button / auto-poll) so the last-run status stays live
  // without a full page navigation. Seeded from `data`; re-seeded whenever a
  // fresh server load arrives (e.g. after a quick-run form submit).
  // svelte-ignore state_referenced_locally — intentional initial seed; the
  // $effect below keeps these in sync when a fresh server load arrives.
  let flowRuns = $state<PrefectFlowRun[]>(data.flowRuns ?? []);
  // svelte-ignore state_referenced_locally
  let currentTimestamp = $state<number>(data.currentTimestamp ?? Date.now());
  $effect(() => {
    flowRuns = data.flowRuns ?? [];
    currentTimestamp = data.currentTimestamp ?? Date.now();
  });

  let refreshing = $state(false);
  let refreshError = $state<string | null>(null);
  let lastRefreshedAt = $state<number | null>(null);

  async function refreshRuns(signal?: AbortSignal) {
    refreshing = true;
    refreshError = null;
    try {
      const response = await fetch('/api/prefect/flow-runs', { signal });
      const payload = await response.json();
      if (!response.ok) {
        const message = payload?.detail ?? payload?.message ?? 'Unable to refresh runs.';
        throw new Error(typeof message === 'string' ? message : 'Unable to refresh runs.');
      }
      flowRuns = (payload ?? []) as PrefectFlowRun[];
      currentTimestamp = Date.now();
      lastRefreshedAt = Date.now();
    } catch (error) {
      if (error instanceof DOMException && error.name === 'AbortError') return;
      refreshError = error instanceof Error ? error.message : 'Unable to refresh runs.';
    } finally {
      refreshing = false;
    }
  }

  // True when any run is mid-flight (Pending/Submitting/Running/…). Read
  // untracked inside the poll loop so it influences cadence without causing
  // the polling $effect to tear down and restart on every state flip.
  function anyRunActive(): boolean {
    return untrack(() =>
      flowRuns.some((run) => isActiveState(run.state_type, run.state_name))
    );
  }

  // Auto-refresh while the page is open and visible. Self-reschedules after
  // each refresh: polls every 3s while something is in-flight (to catch
  // transient states like Submitting), otherwise every 10s. Pauses when the
  // tab is hidden so we don't hammer Prefect in the background. The effect
  // has no reactive deps, so it runs once and lives for the page's lifetime.
  const ACTIVE_REFRESH_MS = 3_000;
  const IDLE_REFRESH_MS = 10_000;
  $effect(() => {
    let controller: AbortController | null = null;
    let timer: number | null = null;
    let stopped = false;

    const schedule = () => {
      if (stopped) return;
      timer = window.setTimeout(tick, anyRunActive() ? ACTIVE_REFRESH_MS : IDLE_REFRESH_MS);
    };

    const tick = async () => {
      if (document.visibilityState === 'visible') {
        controller?.abort();
        controller = new AbortController();
        await refreshRuns(controller.signal);
      }
      schedule();
    };

    schedule();
    return () => {
      stopped = true;
      if (timer !== null) window.clearTimeout(timer);
      controller?.abort();
    };
  });

  const dateFormatter = new Intl.DateTimeFormat('en-US', {
    month: 'short',
    day: 'numeric',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    timeZone: 'UTC',
    timeZoneName: 'short'
  });

  function sourceName(id: string): string {
    return sources.find((s) => s.id === id)?.name ?? '— missing —';
  }

  function providerName(id: string | null): string {
    if (!id) return '—';
    return providers.find((p) => p.id === id)?.name ?? '— missing —';
  }

  function formatConfigValue(value: unknown): string {
    if (value === null || value === undefined) return '—';
    if (Array.isArray(value)) return value.map((entry) => String(entry)).join(', ');
    if (typeof value === 'string') return value;
    if (typeof value === 'number' || typeof value === 'boolean') return String(value);

    try {
      return JSON.stringify(value);
    } catch {
      return String(value);
    }
  }

  function configEntries(
    config: Record<string, unknown> | null | undefined,
    prefix = ''
  ): Array<{ key: string; value: string }> {
    if (!config) return [];

    const entries: Array<{ key: string; value: string }> = [];
    for (const [key, value] of Object.entries(config)) {
      const path = prefix ? `${prefix}.${key}` : key;
      if (value && typeof value === 'object' && !Array.isArray(value)) {
        entries.push(...configEntries(value as Record<string, unknown>, path));
        continue;
      }
      entries.push({ key: path, value: formatConfigValue(value) });
    }
    return entries;
  }

  type Group = {
    sourceId: string;
    sourceName: string;
    pipelines: Ingestion[];
    sharedDocs: boolean;
    deploymentId: string | null;
    hasSchedule: boolean;
    runSummary: RunSummary;
  };

  type RunSummary = {
    lastRunId: string | null;
    lastRunAt: string | null;
    lastRunStatus: string | null;
    nextRunAt: string | null;
  };

  let traceOpen = $state(false);
  let traceLoading = $state(false);
  let traceError = $state<string | null>(null);
  let trace = $state<PrefectFlowRunTrace | null>(null);
  let traceTitle = $state('');
  let traceRuns = $state<PrefectFlowRun[]>([]);
  let traceRunIndex = $state(0);
  let quickRunSourceId = $state<string | null>(null);
  let activeTraceController: AbortController | null = null;

  function timestamp(value: string | null | undefined): number | null {
    if (!value) return null;
    const parsed = Date.parse(value);
    return Number.isNaN(parsed) ? null : parsed;
  }

  function nextRunTime(run: PrefectFlowRun): string | null {
    return run.next_scheduled_start_time ?? run.expected_start_time;
  }

  function formatDateTime(value: string | null | undefined): string | null {
    const parsed = timestamp(value);
    return parsed === null ? null : dateFormatter.format(new Date(parsed));
  }

  function formatRunStatus(run: PrefectFlowRun | undefined): string | null {
    if (!run) return null;
    return run.state_name ?? run.state_type ?? null;
  }

  function statusTone(status: string | null): string {
    switch (status?.toUpperCase()) {
      case 'COMPLETED':
      case 'COMPLETED()':
        return 'status-completed';
      case 'RUNNING':
      case 'PENDING':
      case 'SUBMITTING':
      case 'SCHEDULED':
      case 'PAUSED':
      case 'CANCELLING':
        return 'status-running';
      case 'FAILED':
      case 'CRASHED':
      case 'CANCELLED':
      case 'CANCELED':
        return 'status-failed';
      default:
        return 'status-neutral';
    }
  }

  // In-flight Prefect states — a run sitting in any of these is actively
  // executing (or about to) and should win over an older completed run when
  // picking what to show in the "last run" badge. Deliberately excludes
  // SCHEDULED: those are *future* runs (no start_time, expected time ahead
  // of now) and belong in the "Next runtime" column, not "last run".
  // Checks both the coarse state_type and the finer state_name — Prefect
  // surfaces "Submitting" as a name under the PENDING type.
  const ACTIVE_STATES = new Set([
    'PENDING',
    'SUBMITTING',
    'RUNNING',
    'PAUSED',
    'CANCELLING'
  ]);
  function isActiveState(stateType: string | null, stateName: string | null): boolean {
    return (
      ACTIVE_STATES.has((stateType ?? '').toUpperCase()) ||
      ACTIVE_STATES.has((stateName ?? '').toUpperCase())
    );
  }

  function logLevelLabel(level: number): string {
    if (level >= 50) return 'CRITICAL';
    if (level >= 40) return 'ERROR';
    if (level >= 30) return 'WARN';
    if (level >= 20) return 'INFO';
    if (level >= 10) return 'DEBUG';
    return 'TRACE';
  }

  function logLevelTone(level: number): string {
    if (level >= 40) return 'level-error';
    if (level >= 30) return 'level-warn';
    if (level >= 20) return 'level-info';
    return 'level-debug';
  }

  // app_log stores string levels (info/warning/error) rather than Prefect's
  // numeric levels — map them onto the same tone classes as the log console.
  function appLogLevelTone(level: string): string {
    const normalized = level.toLowerCase();
    if (normalized === 'error') return 'level-error';
    if (normalized === 'warning') return 'level-warn';
    return 'level-info';
  }

  function formatLogDate(value: string): string {
    return new Intl.DateTimeFormat('en-US', {
      month: 'short',
      day: 'numeric',
      year: 'numeric',
      timeZone: 'UTC'
    }).format(new Date(value));
  }

  function formatLogTime(value: string): string {
    return new Intl.DateTimeFormat('en-US', {
      hour: '2-digit',
      minute: '2-digit',
      second: '2-digit',
      timeZone: 'UTC'
    }).format(new Date(value));
  }

  function shouldShowLogDate(logs: PrefectLog[], index: number): boolean {
    if (index === 0) return true;
    return formatLogDate(logs[index - 1].timestamp) !== formatLogDate(logs[index].timestamp);
  }

  function shortId(value: string | null): string | null {
    return value ? value.slice(0, 8) : null;
  }

  // Reuse statusTone's vocabulary for ingestion step rows: success → green,
  // error/failed → red, everything else neutral.
  function stepStatusTone(status: string): string {
    switch (status.toLowerCase()) {
      case 'success':
      case 'completed':
        return 'status-completed';
      case 'error':
      case 'failed':
        return 'status-failed';
      case 'skipped':
        return 'status-neutral';
      default:
        return 'status-running';
    }
  }

  function formatDuration(ms: number | null): string {
    if (ms === null || ms === undefined) return '—';
    if (ms < 1000) return `${ms} ms`;
    return `${(ms / 1000).toFixed(2)} s`;
  }

  function closeTrace() {
    activeTraceController?.abort();
    activeTraceController = null;
    traceOpen = false;
  }

  function handleTraceKeydown(event: KeyboardEvent) {
    if (event.key === 'Escape' && traceOpen) closeTrace();
  }

  function historicalRunsForSource(sourceId: string): PrefectFlowRun[] {
    const flowIds = new Set(
      flows
        .filter((flow) => flow.spec?.data_source_id === sourceId)
        .map((flow) => flow.id)
    );

    return flowRuns
      .map((run) => ({ run, time: timestamp(run.start_time) }))
      .filter(
        (entry): entry is { run: PrefectFlowRun; time: number } =>
          flowIds.has(entry.run.flow_id) &&
          entry.time !== null &&
          entry.time < currentTimestamp
      )
      .sort((a, b) => b.time - a.time)
      .map((entry) => entry.run);
  }

  const selectedTraceRun = $derived(traceRuns[traceRunIndex] ?? null);

  async function loadTraceRun(run: PrefectFlowRun | null) {
    if (!run) return;

    activeTraceController?.abort();
    const controller = new AbortController();
    activeTraceController = controller;
    const timeout = window.setTimeout(() => controller.abort(), 15000);

    traceLoading = true;
    traceError = null;
    trace = null;

    try {
      const response = await fetch(
        `/api/prefect/flow-runs/${run.id}/trace?task_runs_limit=200&logs_limit=200&include_graph=false`,
        { signal: controller.signal }
      );
      const payload = await response.json();

      if (!response.ok) {
        const message =
          payload?.detail?.message ?? payload?.detail ?? payload?.message ?? 'Unable to load run trace.';
        throw new Error(typeof message === 'string' ? message : 'Unable to load run trace.');
      }

      if (activeTraceController === controller) {
        trace = payload as PrefectFlowRunTrace;
      }
    } catch (error) {
      if (activeTraceController !== controller) return;
      traceError =
        error instanceof DOMException && error.name === 'AbortError'
          ? 'Trace loading timed out. The Prefect run has a large trace or the backend is still processing it.'
          : error instanceof Error
            ? error.message
            : 'Unable to load run trace.';
    } finally {
      window.clearTimeout(timeout);
      if (activeTraceController === controller) {
        activeTraceController = null;
        traceLoading = false;
      }
    }
  }

  async function openTrace(group: Group) {
    const runs = historicalRunsForSource(group.sourceId);
    if (runs.length === 0) return;

    traceOpen = true;
    traceTitle = group.sourceName;
    traceRuns = runs;
    traceRunIndex = 0;
    await loadTraceRun(runs[0]);
  }

  async function pageTrace(direction: 'newer' | 'older') {
    const nextIndex = direction === 'older' ? traceRunIndex + 1 : traceRunIndex - 1;
    if (nextIndex < 0 || nextIndex >= traceRuns.length) return;
    traceRunIndex = nextIndex;
    await loadTraceRun(traceRuns[nextIndex] ?? null);
  }

  function runSummaryForSource(sourceId: string): RunSummary {
    const flowIds = new Set(
      flows
        .filter((flow) => flow.spec?.data_source_id === sourceId)
        .map((flow) => flow.id)
    );
    const runs = flowRuns.filter((run) => flowIds.has(run.flow_id));

    // An in-progress run (e.g. Pending/Submitting/Running) may not have a
    // start_time yet, so it would be missed by the "most recently started"
    // logic below. Surface it first so the badge reflects the live state.
    //
    // BUT only if it's *genuinely* in flight. A run can get orphaned in
    // PENDING — never picked up by a worker — with no start_time and an
    // expected_start_time far in the past. Such a stuck run must not mask the
    // real last completed run (it would show "Pending" with a blank runtime).
    // So a no-start_time pending run only counts as active when its expected
    // start is recent (around now), not stale.
    const STALE_PENDING_MS = 30 * 60 * 1000; // 30 min grace for queued runs
    const activeRun = runs
      .filter((run) => {
        if (!isActiveState(run.state_type, run.state_name)) return false;
        // Already running (has a start_time) → always active.
        if (timestamp(run.start_time) !== null) return true;
        // Queued but not started: only active if expected to start ~now,
        // i.e. its expected start isn't long past (orphaned).
        const expected = timestamp(run.expected_start_time);
        if (expected === null) return false;
        return expected >= currentTimestamp - STALE_PENDING_MS;
      })
      .map((run) => ({
        run,
        time:
          timestamp(run.start_time) ??
          timestamp(run.expected_start_time) ??
          timestamp(run.created) ??
          0
      }))
      .sort((a, b) => b.time - a.time)[0]?.run;

    const latestStartedRun = runs
      .map((run) => ({ run, time: timestamp(run.start_time) }))
      .filter(
        (entry): entry is { run: PrefectFlowRun; time: number } =>
          entry.time !== null && entry.time < currentTimestamp
      )
      .sort((a, b) => b.time - a.time)[0]?.run;

    const latestRun = activeRun ?? latestStartedRun;
    const nextRunAt =
      runs
        .map(nextRunTime)
        .filter((value): value is string => {
          const runTime = timestamp(value);
          return runTime !== null && runTime > currentTimestamp;
        })
        .sort((a, b) => Date.parse(a) - Date.parse(b))[0] ?? null;

    return {
      lastRunId: latestRun?.id ?? null,
      lastRunAt: formatDateTime(latestRun?.start_time),
      lastRunStatus: formatRunStatus(latestRun),
      nextRunAt: formatDateTime(nextRunAt)
    };
  }

  function deploymentForSource(sourceId: string): PrefectDeployment | null {
    const flowIds = new Set(
      flows
        .filter((flow) => flow.spec?.data_source_id === sourceId)
        .map((flow) => flow.id)
    );
    if (flowIds.size === 0) return null;
    return deployments.find((deployment) => flowIds.has(deployment.flow_id)) ?? null;
  }

  const groups = $derived.by<Group[]>(() => {
    const bySource = new Map<string, Ingestion[]>();
    for (const ing of ingestions) {
      const arr = bySource.get(ing.data_source_id) ?? [];
      arr.push(ing);
      bySource.set(ing.data_source_id, arr);
    }
    const out: Group[] = [];
    for (const [sourceId, pipelines] of bySource) {
      // Backend enforces that peer ingestions on a data source agree on
      // share_prepared_docs, so any() == all() — but use any() defensively
      // in case a row hasn't been migrated yet.
      const sharedDocs = pipelines.some((p) => p.share_prepared_docs === true);
      const deployment = deploymentForSource(sourceId);
      out.push({
        sourceId,
        sourceName: sourceName(sourceId),
        pipelines,
        sharedDocs,
        deploymentId: deployment?.id ?? null,
        hasSchedule: deployment !== null,
        runSummary: runSummaryForSource(sourceId)
      });
    }
    out.sort((a, b) => a.sourceName.localeCompare(b.sourceName));
    return out;
  });

  // Per-group expanded state, keyed by data_source_id. Default: all
  // collapsed — entries are absent until the user toggles, and the display
  // predicate reads `collapsed[id] !== false` so an undefined value means
  // "still collapsed". Toggling flips to explicit true/false.
  let collapsed = $state<Record<string, boolean>>({});
  function toggle(sourceId: string) {
    // Compare against the same predicate the template uses, so the toggle
    // is always "set to the opposite of what's on screen right now".
    const currentlyCollapsed = collapsed[sourceId] !== false;
    collapsed[sourceId] = !currentlyCollapsed;
  }
  // Total column count, used for `colspan` on the group header row.
  const TOTAL_COLS = 7;
</script>

<svelte:head>
  <title>Pipelines · Vantage</title>
</svelte:head>

<svelte:window onkeydown={handleTraceKeydown} />

<ConsoleShell {navitems} activeId="pipelines">
  <header class="page-header">
    <div class="page-header-text stack-2">
      <p class="eyebrow">Knowledge → Pipelines</p>
      <h1 class="page-title">Pipelines</h1>
      <p class="page-lead muted">
        A pipeline (Ingestion) tells Vantage how to process a data source — its kind
        (rag, graph, tabular), which provider to use, and whether to skip or reingest
        already-prepared docs.
      </p>
    </div>
    <a class="primary-button accent page-header-action" href="/pipelines/new">
      <span class="button-plus" aria-hidden="true">+</span>
      <span>Create new</span>
    </a>
  </header>

  <section class="stack-4">
    <div class="section-header">
      <p class="eyebrow">Configured pipelines</p>
      <div class="section-header-meta">
        {#if refreshError}
          <span class="refresh-error" role="status">{refreshError}</span>
        {:else if lastRefreshedAt}
          <span class="muted refresh-stamp">
            Updated {new Intl.DateTimeFormat('en-US', {
              hour: '2-digit',
              minute: '2-digit',
              second: '2-digit'
            }).format(new Date(lastRefreshedAt))}
          </span>
        {/if}
        <span class="muted">{ingestions.length} total</span>
        <button
          class="refresh-button"
          type="button"
          onclick={() => refreshRuns()}
          disabled={refreshing}
          aria-label="Refresh run status"
          title="Refresh last run status from Prefect"
        >
          <svg
            class="refresh-icon"
            class:spinning={refreshing}
            width="15"
            height="15"
            viewBox="0 0 24 24"
            fill="none"
            aria-hidden="true"
          >
            <path
              d="M4 12a8 8 0 0 1 13.7-5.6L20 8"
              stroke="currentColor"
              stroke-width="1.7"
              stroke-linecap="round"
              stroke-linejoin="round"
            />
            <path d="M20 4v4h-4" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" />
            <path
              d="M20 12a8 8 0 0 1-13.7 5.6L4 16"
              stroke="currentColor"
              stroke-width="1.7"
              stroke-linecap="round"
              stroke-linejoin="round"
            />
            <path d="M4 20v-4h4" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" />
          </svg>
          <span>{refreshing ? 'Refreshing…' : 'Refresh'}</span>
        </button>
      </div>
    </div>

    {#if form?.message}
      <div class={`banner ${form.status === 'success' ? 'success' : 'error'}`} role="status">
        {form.message}
      </div>
    {/if}

    {#if ingestions.length === 0}
      <article class="empty-card">
        <p class="muted">No pipelines configured yet.</p>
        <a class="primary-button accent" href="/pipelines/new">
          <span class="button-plus" aria-hidden="true">+</span>
          <span>Create your first pipeline</span>
        </a>
      </article>
    {:else}
      <div class="table-wrap card">
        <table class="pipeline-table">
          <thead>
            <tr>
              <th>Name</th>
              <th>Kind</th>
              <th>Ingestion policy</th>
              <th>Embedding provider</th>
              <th>LLM provider</th>
              <th>Configuration</th>
              <th class="actions-col" aria-label="Actions"></th>
            </tr>
          </thead>
          <tbody>
            {#each groups as group (group.sourceId)}
              {@const isCollapsed = collapsed[group.sourceId] !== false}
              <tr class="group-row">
                <th colspan={TOTAL_COLS} scope="colgroup">
                  <div class="group-header">
                    <button
                      class="group-toggle"
                      type="button"
                      aria-expanded={!isCollapsed}
                      onclick={() => toggle(group.sourceId)}
                    >
                      <span class="group-chevron" class:collapsed={isCollapsed} aria-hidden="true">
                        <svg width="14" height="14" viewBox="0 0 24 24" fill="none">
                          <path
                            d="M6 9l6 6 6-6"
                            stroke="currentColor"
                            stroke-width="1.5"
                            stroke-linecap="round"
                            stroke-linejoin="round"
                          />
                        </svg>
                      </span>
                      <span class="group-name">{group.sourceName}</span>
                      {#if group.sharedDocs}
                        <span class="chip shared">shared docs</span>
                      {/if}
                      <span class="group-count muted">
                        {group.pipelines.length} pipeline{group.pipelines.length === 1 ? '' : 's'}
                      </span>
                    </button>
                    <span class="run-summary" aria-label={`Prefect run summary for ${group.sourceName}`}>
                      <span class="run-summary-item runtime-badge">
                        <span class="run-label">Last runtime</span>
                        <span>{group.runSummary.lastRunAt ?? '—'}</span>
                      </span>
                      <button
                        class={`run-summary-item status-badge ${statusTone(group.runSummary.lastRunStatus)}`}
                        type="button"
                        disabled={!group.runSummary.lastRunId}
                        aria-label={`Open Prefect trace for ${group.sourceName}`}
                        onclick={() => openTrace(group)}
                      >
                        <span class="run-label">Status</span>
                        <span>{group.runSummary.lastRunStatus ?? '—'}</span>
                      </button>
                      <span class="run-summary-item next-runtime-badge">
                        <span class="run-label">Next runtime</span>
                        <span>{group.runSummary.nextRunAt ?? '—'}</span>
                      </span>
                      <a
                        class="schedule-link"
                        href={`/pipelines/${group.sourceId}/edit`}
                        aria-label={`Edit pipelines on ${group.sourceName}`}
                        title="Edit pipelines"
                      >
                        <svg width="15" height="15" viewBox="0 0 24 24" fill="none" aria-hidden="true">
                          <path
                            d="M4 20h4l10-10-4-4L4 16v4Z"
                            stroke="currentColor"
                            stroke-width="1.7"
                            stroke-linejoin="round"
                          />
                          <path d="m13 6 4 4" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" />
                        </svg>
                      </a>
                      <a
                        class="schedule-link"
                        href={`/pipelines/${group.sourceId}/schedule`}
                        aria-label={`Edit Prefect schedule for ${group.sourceName}`}
                        title="Edit schedule"
                      >
                        <svg width="15" height="15" viewBox="0 0 24 24" fill="none" aria-hidden="true">
                          <path
                            d="M7 3v3M17 3v3M4 9h16"
                            stroke="currentColor"
                            stroke-width="1.7"
                            stroke-linecap="round"
                          />
                          <path
                            d="M5 5h14a1 1 0 0 1 1 1v13a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V6a1 1 0 0 1 1-1Z"
                            stroke="currentColor"
                            stroke-width="1.7"
                            stroke-linejoin="round"
                          />
                          <path
                            d="M12 12v3l2 1"
                            stroke="currentColor"
                            stroke-width="1.7"
                            stroke-linecap="round"
                            stroke-linejoin="round"
                          />
                        </svg>
                      </a>
                      <form
                        method="POST"
                        action="?/quickrun"
                        class="icon-form"
                        use:enhance={() => {
                          quickRunSourceId = group.sourceId;
                          return async ({ update }) => {
                            await update();
                            quickRunSourceId = null;
                          };
                        }}
                      >
                        <input type="hidden" name="source_name" value={group.sourceName} />
                        <input type="hidden" name="deployment_id" value={group.deploymentId ?? ''} />
                        <button
                          class="quickrun-button"
                          type="submit"
                          aria-label={`Quick run ${group.sourceName}`}
                          title={group.hasSchedule
                            ? 'Trigger ingestion now (needs a set schedule)'
                            : 'Create a schedule before quick run is available'}
                          disabled={!group.hasSchedule || quickRunSourceId === group.sourceId}
                        >
                          <svg width="15" height="15" viewBox="0 0 24 24" fill="none" aria-hidden="true">
                            <path
                              d="M8 7.5v9l8-4.5-8-4.5Z"
                              stroke="currentColor"
                              stroke-width="1.7"
                              stroke-linejoin="round"
                            />
                            <path
                              d="M4 4v16"
                              stroke="currentColor"
                              stroke-width="1.7"
                              stroke-linecap="round"
                            />
                          </svg>
                        </button>
                      </form>
                    </span>
                  </div>
                </th>
              </tr>
              {#if !isCollapsed}
                {#each group.pipelines as ing (ing.id)}
                  {@const entries = configEntries(ing.config)}
                  {@const visibleEntries = entries.slice(0, 5)}
                  {@const overflowEntries = entries.slice(5)}
                  <tr>
                    <td class="name-cell priority-cell">
                      <strong>{ing.name ?? '—'}</strong>
                    </td>
                    <td class="priority-cell">
                      <span class="chip kind-{ing.kind}">{ing.kind}</span>
                    </td>
                    <td class="priority-cell">
                      <span class="chip policy-{ing.ingestion_policy}">
                        {ing.ingestion_policy}
                      </span>
                    </td>
                    <td class="priority-cell">{providerName(ing.embedding_provider_id)}</td>
                    <td class="priority-cell">{providerName(ing.llm_provider_id)}</td>
                    <td class="config-cell">
                      {#if entries.length === 0}
                        <span class="muted">No config</span>
                      {:else}
                        <ul class="config-list">
                          {#each visibleEntries as entry (entry.key)}
                            <li class="config-item">
                              <span class="config-key">{entry.key}</span>
                              <span class="config-value">{entry.value}</span>
                            </li>
                          {/each}
                          {#if overflowEntries.length > 0}
                            <li
                              class="config-item config-more"
                              title={overflowEntries.map((e) => `${e.key}: ${e.value}`).join('\n')}
                              aria-label={`${overflowEntries.length} more config entries: ${overflowEntries.map((e) => e.key).join(', ')}`}
                            >…</li>
                          {/if}
                        </ul>
                      {/if}
                    </td>
                    <td class="actions-cell"></td>
                  </tr>
                {/each}
              {/if}
            {/each}
          </tbody>
        </table>
      </div>
    {/if}
  </section>

  {#if traceOpen}
    <div class="trace-overlay" role="presentation">
      <div
        class="trace-modal"
        role="dialog"
        aria-modal="true"
        aria-labelledby="trace-modal-title"
      >
        <header class="trace-modal-header">
          <div class="stack-2 trace-header-copy">
            <p class="eyebrow">Prefect run trace</p>
            <h2 id="trace-modal-title">{traceTitle}</h2>
            {#if selectedTraceRun}
              <div class="trace-pager">
                <button
                  class="trace-pager-button"
                  type="button"
                  onclick={() => pageTrace('newer')}
                  disabled={traceRunIndex === 0 || traceLoading}
                >
                  Newer
                </button>
                <div class="trace-pager-summary">
                  <span class={`trace-pager-status ${statusTone(formatRunStatus(selectedTraceRun))}`}>
                    {formatRunStatus(selectedTraceRun) ?? 'Unknown'}
                  </span>
                  <span>{formatDateTime(selectedTraceRun.start_time) ?? 'No start time'}</span>
                  <span>Run {traceRunIndex + 1} of {traceRuns.length}</span>
                </div>
                <button
                  class="trace-pager-button"
                  type="button"
                  onclick={() => pageTrace('older')}
                  disabled={traceRunIndex >= traceRuns.length - 1 || traceLoading}
                >
                  Older
                </button>
              </div>
            {/if}
          </div>
          <button class="trace-close" type="button" aria-label="Close trace" onclick={closeTrace}>
            ×
          </button>
        </header>

        {#if traceLoading}
          <div class="trace-state muted">Loading trace…</div>
        {:else if traceError}
          <div class="trace-state error-card">{traceError}</div>
        {:else if trace}
          <div class="trace-body">
            <details class="expander log-expander" open>
              <summary class="expander-summary">
                <span class="expander-chevron" aria-hidden="true">
                  <svg width="14" height="14" viewBox="0 0 24 24" fill="none">
                    <path d="M9 6l6 6-6 6" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" />
                  </svg>
                </span>
                <span class="expander-title">Ingestion logs</span>
                <span class="muted expander-count">
                  {trace.ingestion_logs.length}
                  {trace.ingestion_logs.length === 1 ? 'step' : 'steps'}
                </span>
              </summary>
              <div class="expander-body" aria-label="Ingestion logs">
              {#if trace.ingestion_logs.length === 0}
                <p class="muted log-empty">
                  No ingestion steps recorded for this run.
                </p>
              {:else}
                <div class="ingestion-table-wrap">
                  <table class="ingestion-table">
                    <thead>
                      <tr>
                        <th>Document</th>
                        <th>Pipeline</th>
                        <th>Step</th>
                        <th>Status</th>
                        <th>Detail</th>
                        <th class="num-col">Chunks</th>
                        <th>Embedding provider</th>
                        <th class="num-col">Duration</th>
                      </tr>
                    </thead>
                    <tbody>
                      {#each trace.ingestion_logs as row (row.id)}
                        <tr>
                          <td class="doc-cell" title={row.document_name ?? row.document_id ?? '—'}>
                            {row.document_name ?? (row.document_id ? shortId(row.document_id) : '—')}
                          </td>
                          <td><span class="chip kind-{row.pipeline}">{row.pipeline}</span></td>
                          <td class="step-cell">{row.step}</td>
                          <td>
                            <span class={`step-status ${stepStatusTone(row.status)}`}>
                              {row.status}
                            </span>
                            {#if row.error_message}
                              <p class="step-error" title={row.error_message}>
                                {row.error_message}
                              </p>
                            {/if}
                          </td>
                          <td class="detail-cell" title={row.message ?? ''}>
                            {row.message ?? '—'}
                          </td>
                          <td class="num-col">{row.num_chunks ?? '—'}</td>
                          <td>{row.embedding_provider_name ?? '—'}</td>
                          <td class="num-col">{formatDuration(row.duration_ms)}</td>
                        </tr>
                      {/each}
                    </tbody>
                  </table>
                </div>
              {/if}
              </div>
            </details>

            <details class="expander log-expander">
              <summary class="expander-summary">
                <span class="expander-chevron" aria-hidden="true">
                  <svg width="14" height="14" viewBox="0 0 24 24" fill="none">
                    <path d="M9 6l6 6-6 6" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" />
                  </svg>
                </span>
                <span class="expander-title">Prefect logs</span>
                <span class="muted expander-count">
                  {trace.logs.length}
                  {trace.logs.length === 1 ? 'entry' : 'entries'}
                </span>
              </summary>
              <div class="expander-body">
              {#if trace.logs.length === 0}
                <p class="muted log-empty">No logs recorded for this flow run.</p>
              {:else}
                <div class="trace-console" aria-label="Prefect logs">
                  {#each trace.logs as log, index (log.id)}
                    {#if shouldShowLogDate(trace.logs, index)}
                      <div class="log-date-divider">
                        <span>{formatLogDate(log.timestamp)}</span>
                      </div>
                    {/if}
                    <article class="trace-log">
                      <span class={`log-level-badge ${logLevelTone(log.level)}`}>
                        {logLevelLabel(log.level)}
                      </span>
                      <pre>{log.message}</pre>
                      <aside class="log-meta">
                        <span>{formatLogTime(log.timestamp)}</span>
                        {#if shortId(log.task_run_id)}
                          <span>task {shortId(log.task_run_id)}</span>
                        {/if}
                        <strong>{log.name}</strong>
                      </aside>
                    </article>
                  {/each}
                </div>
              {/if}
              </div>
            </details>

            <details class="expander log-expander">
              <summary class="expander-summary">
                <span class="expander-chevron" aria-hidden="true">
                  <svg width="14" height="14" viewBox="0 0 24 24" fill="none">
                    <path d="M9 6l6 6-6 6" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" />
                  </svg>
                </span>
                <span class="expander-title">Application logs</span>
                <span class="muted expander-count">
                  {trace.app_logs.length}
                  {trace.app_logs.length === 1 ? 'entry' : 'entries'}
                </span>
              </summary>
              <div class="expander-body">
              {#if trace.app_logs.length === 0}
                <p class="muted log-empty">No application logs recorded for this run.</p>
              {:else}
                <div class="trace-console" aria-label="Application logs">
                  {#each trace.app_logs as entry (entry.id)}
                    <article class="trace-log">
                      <span class={`log-level-badge ${appLogLevelTone(entry.level)}`}>
                        {entry.level.toUpperCase()}
                      </span>
                      <pre>{entry.message}</pre>
                      <aside class="log-meta">
                        <span>{formatLogTime(entry.created_at)}</span>
                        {#if shortId(entry.ingestion_id)}
                          <span>ingestion {shortId(entry.ingestion_id)}</span>
                        {/if}
                        {#if shortId(entry.document_id)}
                          <span>doc {shortId(entry.document_id)}</span>
                        {/if}
                        <strong>{entry.source}</strong>
                      </aside>
                    </article>
                  {/each}
                </div>
              {/if}
              </div>
            </details>
          </div>
        {/if}
      </div>
    </div>
  {/if}
</ConsoleShell>

<style>
  .page-header {
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto;
    align-items: end;
    gap: var(--space-4);
    margin-bottom: var(--space-6);
  }

  .page-header-text {
    min-width: 0;
  }

  .page-header-action {
    flex-shrink: 0;
  }

  .page-lead {
    margin: 0;
    font-size: 15px;
  }

  .section-header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: var(--space-3);
  }

  .section-header-meta {
    display: inline-flex;
    align-items: center;
    gap: var(--space-3);
  }

  .refresh-stamp {
    font-size: 12px;
    font-variant-numeric: tabular-nums;
  }

  .refresh-error {
    color: var(--color-danger);
    font-size: 12px;
    font-weight: 500;
  }

  .refresh-button {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    padding: 6px 12px;
    border: 1px solid var(--color-border);
    border-radius: var(--radius-md);
    background: var(--color-surface);
    color: var(--color-text-primary);
    font: inherit;
    font-size: 12px;
    font-weight: 600;
    cursor: pointer;
    transition:
      background 0.15s ease,
      border-color 0.15s ease;
  }

  .refresh-button:hover:not(:disabled) {
    background: var(--color-surface-hover);
    border-color: var(--color-text-secondary);
  }

  .refresh-button:disabled {
    cursor: progress;
    opacity: 0.7;
  }

  .refresh-icon.spinning {
    animation: refresh-spin 0.8s linear infinite;
  }

  @keyframes refresh-spin {
    to {
      transform: rotate(360deg);
    }
  }

  .empty-card {
    display: grid;
    gap: var(--space-4);
    justify-items: center;
    padding: var(--space-12);
    border: 1px dashed var(--color-border);
    border-radius: var(--radius-md);
    text-align: center;
  }

  .banner {
    padding: var(--space-3) var(--space-4);
    border-radius: var(--radius-md);
    font-weight: 500;
  }

  .banner.success {
    background: color-mix(in srgb, var(--color-success) 10%, white);
    color: var(--color-success);
  }

  .banner.error {
    background: color-mix(in srgb, var(--color-danger) 10%, white);
    color: var(--color-danger);
  }

  .table-wrap {
    overflow-x: auto;
  }

  .pipeline-table {
    width: 100%;
    border-collapse: collapse;
    font-size: 13px;
  }

  .pipeline-table thead th {
    padding: 12px 16px;
    background: var(--color-surface-alt);
    color: var(--color-text-secondary);
    font-size: var(--text-caption-size);
    font-weight: 600;
    letter-spacing: 0.06em;
    text-transform: uppercase;
    text-align: left;
    white-space: nowrap;
  }

  .pipeline-table thead th.actions-col {
    width: 100px;
  }

  .actions-cell {
    text-align: right;
    white-space: nowrap;
  }

  .pipeline-table tbody td {
    padding: 14px 16px;
    border-bottom: 1px solid var(--color-border);
    vertical-align: top;
  }

  .priority-cell {
    white-space: nowrap;
  }

  .config-cell {
    width: 1%;
  }

  .pipeline-table tbody tr:last-child td {
    border-bottom: none;
  }

  .group-row > th {
    padding: 0;
    background: var(--color-surface-alt);
    border-bottom: 1px solid var(--color-border);
    border-top: 1px solid var(--color-border);
    text-align: left;
    text-transform: none;
    letter-spacing: 0;
  }

  .pipeline-table tbody tr.group-row:first-child > th {
    border-top: none;
  }

  .group-header {
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: var(--space-2);
    width: 100%;
    padding: 10px 16px;
  }

  .group-header:hover {
    background: var(--color-surface-hover);
  }

  .group-toggle {
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: var(--space-3);
    min-width: 240px;
    padding: 2px 0;
    background: transparent;
    border: none;
    cursor: pointer;
    font: inherit;
    color: var(--color-text-primary);
    text-align: left;
  }

  .group-chevron {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    color: var(--color-text-secondary);
    transition: transform 0.15s ease;
  }

  .group-chevron.collapsed {
    transform: rotate(-90deg);
  }

  .group-name {
    font-weight: 600;
    font-size: 14px;
  }

  .group-count {
    font-size: 12px;
    font-weight: 500;
  }

  .run-summary {
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: var(--space-2);
    margin-left: auto;
    color: var(--color-text-primary);
    font-size: 12px;
    font-weight: 500;
  }

  .run-summary-item {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    padding: 4px 8px;
    border: 1px solid transparent;
    border-radius: var(--radius-md);
    white-space: nowrap;
  }

  button.run-summary-item {
    cursor: pointer;
    font: inherit;
  }

  button.run-summary-item:hover:not(:disabled) {
    transform: translateY(-1px);
    box-shadow: var(--shadow-sm);
  }

  button.run-summary-item:disabled {
    cursor: not-allowed;
    opacity: 0.68;
  }

  .run-label {
    color: currentColor;
    font-size: 10px;
    font-weight: 700;
    letter-spacing: 0.06em;
    opacity: 0.72;
    text-transform: uppercase;
  }

  .runtime-badge,
  .next-runtime-badge {
    background: color-mix(in srgb, var(--color-text-primary) 10%, var(--color-surface));
    border-color: color-mix(in srgb, var(--color-text-primary) 22%, transparent);
    color: var(--color-text-primary);
  }

  .schedule-link {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 28px;
    height: 28px;
    border: 1px solid color-mix(in srgb, #203a5f 28%, transparent);
    border-radius: var(--radius-md);
    background: white;
    color: #203a5f;
    text-decoration: none;
    transition:
      background 0.15s ease,
      box-shadow 0.15s ease,
      transform 0.15s ease;
  }

  .schedule-link:hover {
    background: color-mix(in srgb, #203a5f 16%, var(--color-surface));
    box-shadow: var(--shadow-sm);
    transform: translateY(-1px);
  }

  .icon-form {
    display: inline-flex;
    margin: 0;
  }

  .quickrun-button {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 28px;
    height: 28px;
    border: 1px solid color-mix(in srgb, var(--color-success) 28%, transparent);
    border-radius: var(--radius-md);
    background: white;
    color: var(--color-success);
    cursor: pointer;
    transition:
      background 0.15s ease,
      box-shadow 0.15s ease,
      transform 0.15s ease;
  }

  .quickrun-button:hover:not(:disabled) {
    background: color-mix(in srgb, var(--color-success) 16%, var(--color-surface));
    box-shadow: var(--shadow-sm);
    transform: translateY(-1px);
  }

  .quickrun-button:disabled {
    cursor: not-allowed;
    opacity: 0.45;
    box-shadow: none;
    transform: none;
  }

  .status-badge.status-completed {
    background: color-mix(in srgb, var(--color-success) 14%, var(--color-surface));
    border-color: color-mix(in srgb, var(--color-success) 26%, transparent);
    color: var(--color-success);
  }

  .status-badge.status-running {
    background: color-mix(in srgb, var(--color-warning) 16%, var(--color-surface));
    border-color: color-mix(in srgb, var(--color-warning) 28%, transparent);
    color: var(--color-warning);
  }

  .status-badge.status-failed {
    background: color-mix(in srgb, var(--color-danger) 14%, var(--color-surface));
    border-color: color-mix(in srgb, var(--color-danger) 26%, transparent);
    color: var(--color-danger);
  }

  .status-badge.status-neutral {
    background: color-mix(in srgb, var(--color-text-secondary) 10%, var(--color-surface));
    border-color: color-mix(in srgb, var(--color-text-secondary) 18%, transparent);
    color: var(--color-text-secondary);
  }

  .trace-overlay {
    position: fixed;
    inset: 0;
    z-index: 60;
    display: grid;
    place-items: center;
    padding: var(--space-5);
    background: rgba(10, 15, 25, 0.48);
    backdrop-filter: blur(6px);
  }

  .trace-modal {
    display: grid;
    grid-template-rows: auto minmax(0, 1fr);
    gap: var(--space-4);
    width: min(1180px, 100%);
    max-height: min(860px, 92vh);
    overflow: hidden;
    padding: var(--space-4);
    border: 1px solid var(--color-border);
    border-radius: var(--radius-lg);
    background: var(--color-surface);
    box-shadow: var(--shadow-lg);
  }

  .trace-modal-header {
    display: flex;
    align-items: flex-start;
    justify-content: space-between;
    gap: var(--space-4);
    padding-bottom: var(--space-4);
    border-bottom: 1px solid var(--color-border);
  }

  .trace-modal-header h2 {
    margin: 0;
    color: var(--color-text-primary);
    font-size: 20px;
  }

  .trace-modal-header .eyebrow {
    color: var(--color-text-secondary);
  }

  /* Three collapsible sections (ingestion / Prefect / application logs).
     The body scrolls as a whole; each console or table also caps its own
     height so a long log scrolls inside its expander rather than pushing
     the other sections off-screen. */
  .trace-body {
    display: flex;
    flex-direction: column;
    gap: var(--space-4);
    min-height: 0;
    overflow: auto;
  }

  .log-expander {
    flex: 0 0 auto;
    border: 1px solid var(--color-border);
    border-radius: var(--radius-md);
    background: var(--color-surface);
    overflow: hidden;
  }

  .expander-summary {
    display: flex;
    align-items: center;
    gap: var(--space-2);
    padding: var(--space-3) var(--space-4);
    cursor: pointer;
    list-style: none;
    user-select: none;
    font-weight: 600;
    font-size: 13px;
    color: var(--color-text-primary);
  }

  .expander-summary::-webkit-details-marker {
    display: none;
  }

  .expander-summary:hover {
    background: var(--color-surface-hover);
  }

  .expander-chevron {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    color: var(--color-text-secondary);
    transition: transform 0.15s ease;
  }

  .log-expander[open] > .expander-summary > .expander-chevron {
    transform: rotate(90deg);
  }

  .expander-title {
    flex: 1;
  }

  .expander-count {
    font-size: 12px;
  }

  .expander-body {
    padding: var(--space-3) var(--space-4) var(--space-4);
    border-top: 1px solid var(--color-border);
  }

  .log-empty {
    margin: 0;
    padding: var(--space-4);
    border: 1px solid var(--color-border);
    border-radius: var(--radius-md);
    background: var(--color-surface-alt);
  }

  .trace-header-copy {
    min-width: 0;
  }

  .trace-pager {
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: var(--space-3);
  }

  .trace-pager-summary {
    display: inline-flex;
    align-items: center;
    flex-wrap: wrap;
    gap: var(--space-2);
    color: var(--color-text-secondary);
    font-size: 12px;
    font-weight: 600;
  }

  .trace-pager-status {
    display: inline-flex;
    align-items: center;
    padding: 4px 10px;
    border: 1px solid transparent;
    border-radius: var(--radius-pill);
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 0.04em;
    text-transform: uppercase;
  }

  .trace-pager-status.status-completed {
    background: color-mix(in srgb, var(--color-success) 14%, var(--color-surface-alt));
    border-color: color-mix(in srgb, var(--color-success) 26%, transparent);
    color: var(--color-success);
  }

  .trace-pager-status.status-running {
    background: color-mix(in srgb, var(--color-warning) 16%, var(--color-surface-alt));
    border-color: color-mix(in srgb, var(--color-warning) 28%, transparent);
    color: var(--color-warning);
  }

  .trace-pager-status.status-failed {
    background: color-mix(in srgb, var(--color-danger) 14%, var(--color-surface-alt));
    border-color: color-mix(in srgb, var(--color-danger) 26%, transparent);
    color: var(--color-danger);
  }

  .trace-pager-status.status-neutral {
    background: var(--color-surface-alt);
    border-color: var(--color-border);
    color: var(--color-text-secondary);
  }

  .trace-pager-button {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    min-width: 72px;
    padding: 6px 12px;
    border: 1px solid var(--color-border);
    border-radius: var(--radius-md);
    background: var(--color-surface);
    color: var(--color-text-primary);
    cursor: pointer;
    font: inherit;
    font-size: 12px;
    font-weight: 600;
  }

  .trace-pager-button:hover:not(:disabled) {
    background: var(--color-surface-hover);
  }

  .trace-pager-button:disabled {
    cursor: not-allowed;
    opacity: 0.45;
  }

  .trace-close {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 34px;
    height: 34px;
    border: 1px solid var(--color-border);
    border-radius: var(--radius-md);
    background: var(--color-surface);
    color: var(--color-text-primary);
    cursor: pointer;
    font-size: 20px;
    line-height: 1;
  }

  .trace-close:hover {
    background: var(--color-surface-hover);
  }

  .trace-state {
    padding: var(--space-5);
    border: 1px solid var(--color-border);
    border-radius: var(--radius-md);
    background: var(--color-surface-alt);
  }

  .error-card {
    border-color: color-mix(in srgb, var(--color-danger) 26%, var(--color-border));
    background: color-mix(in srgb, var(--color-danger) 10%, var(--color-surface));
    color: var(--color-danger);
  }

  .trace-console {
    display: grid;
    gap: 0;
    align-content: start;
    min-height: 120px;
    max-height: 48vh;
    overflow: auto;
    padding: 0 0 var(--space-2);
    border: 1px solid var(--color-border);
    border-radius: var(--radius-md);
    background: var(--color-surface-alt);
    color: var(--color-text-primary);
    font-family: var(--font-mono);
  }

  .trace-log {
    display: grid;
    grid-template-columns: 82px minmax(0, 1fr) 210px;
    gap: var(--space-4);
    align-items: start;
    padding: 14px 12px;
    border-bottom: 1px solid var(--color-border);
    font-size: 13px;
  }

  .trace-log:last-child {
    border-bottom: none;
  }

  .trace-log pre {
    margin: 0;
    min-width: 0;
    color: var(--color-text-primary);
    font: inherit;
    line-height: 1.55;
    white-space: pre-wrap;
    overflow-wrap: anywhere;
  }

  .log-date-divider {
    display: grid;
    grid-template-columns: minmax(32px, 1fr) auto minmax(32px, 1fr);
    align-items: center;
    gap: var(--space-3);
    padding: var(--space-2) var(--space-3) 0;
    color: var(--color-text-secondary);
    font-size: 12px;
    font-weight: 700;
  }

  .log-date-divider::before,
  .log-date-divider::after {
    content: '';
    height: 1px;
    background: var(--color-border);
  }

  .log-level-badge {
    justify-self: start;
    padding: 4px 12px;
    border-radius: 8px;
    color: #ffffff;
    font-family: var(--font-sans);
    font-size: 12px;
    font-weight: 800;
    line-height: 1;
  }

  .log-level-badge.level-info {
    background: #31578f;
  }

  .log-level-badge.level-error {
    background: #e52d27;
  }

  .log-level-badge.level-warn {
    background: #a76c17;
  }

  .log-level-badge.level-debug {
    background: #505661;
  }

  .log-meta {
    display: grid;
    justify-items: end;
    gap: 4px;
    color: var(--color-text-secondary);
    text-align: right;
  }

  .log-meta strong {
    color: var(--color-text-secondary);
    font-weight: 700;
    overflow-wrap: anywhere;
  }

  /* Ingested-documents table — joins ingestion_log to the document and
     embedding provider. Styled to match the pipeline table on the page. */
  .ingestion-table-wrap {
    overflow: auto;
    min-height: 0;
    max-height: 45vh;
    border: 1px solid var(--color-border);
    border-radius: var(--radius-md);
  }

  .ingestion-table {
    width: 100%;
    border-collapse: collapse;
    font-size: 13px;
  }

  .ingestion-table th {
    position: sticky;
    top: 0;
    z-index: 1;
    padding: var(--space-2) var(--space-3);
    background: var(--color-surface-alt);
    border-bottom: 1px solid var(--color-border);
    color: var(--color-text-secondary);
    font-size: 11px;
    font-weight: 700;
    text-align: left;
    text-transform: uppercase;
    letter-spacing: 0.04em;
    white-space: nowrap;
  }

  .ingestion-table td {
    padding: var(--space-2) var(--space-3);
    border-bottom: 1px solid var(--color-border);
    color: var(--color-text-primary);
    vertical-align: top;
  }

  .ingestion-table tbody tr:last-child td {
    border-bottom: none;
  }

  .ingestion-table .num-col {
    text-align: right;
    font-variant-numeric: tabular-nums;
    white-space: nowrap;
  }

  .doc-cell {
    max-width: 280px;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .detail-cell {
    max-width: 360px;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    color: var(--color-text-secondary);
  }

  .step-cell {
    font-family: var(--font-mono);
    font-size: 12px;
  }

  .step-status {
    display: inline-flex;
    align-items: center;
    padding: 3px 9px;
    border: 1px solid transparent;
    border-radius: var(--radius-pill);
    font-size: 11px;
    font-weight: 700;
    text-transform: capitalize;
  }

  .step-status.status-completed {
    background: color-mix(in srgb, var(--color-success) 12%, var(--color-surface));
    border-color: color-mix(in srgb, var(--color-success) 26%, transparent);
    color: var(--color-success);
  }

  .step-status.status-running {
    background: color-mix(in srgb, var(--color-warning) 14%, var(--color-surface));
    border-color: color-mix(in srgb, var(--color-warning) 28%, transparent);
    color: var(--color-warning);
  }

  .step-status.status-failed {
    background: color-mix(in srgb, var(--color-danger) 12%, var(--color-surface));
    border-color: color-mix(in srgb, var(--color-danger) 26%, transparent);
    color: var(--color-danger);
  }

  .step-status.status-neutral {
    background: var(--color-surface-alt);
    border-color: var(--color-border);
    color: var(--color-text-secondary);
  }

  .step-error {
    margin: var(--space-1) 0 0;
    max-width: 320px;
    overflow: hidden;
    color: var(--color-danger);
    font-size: 12px;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  @media (max-width: 760px) {
    .run-summary {
      width: 100%;
      margin-left: 0;
    }

    .trace-overlay {
      align-items: stretch;
      padding: var(--space-3);
    }

    .trace-modal {
      max-height: 94vh;
      padding: var(--space-4);
    }

    .trace-log {
      grid-template-columns: 1fr;
      gap: var(--space-2);
    }

    .trace-pager {
      align-items: stretch;
    }

    .trace-pager-button {
      min-width: 0;
    }

    .log-meta {
      justify-items: start;
      text-align: left;
    }
  }

  .name-cell {
    padding-left: 40px;
  }

  .chip {
    display: inline-flex;
    align-items: center;
    padding: 4px 10px;
    border-radius: var(--radius-pill);
    background: var(--color-surface-alt);
    color: var(--color-text-primary);
    font-size: 11px;
    font-weight: 600;
  }

  .chip.policy-reingest {
    background: color-mix(in srgb, var(--color-warning) 16%, transparent);
    color: var(--color-warning);
  }

  .chip.policy-skip {
    background: color-mix(in srgb, var(--color-success) 14%, transparent);
    color: var(--color-success);
  }

  .chip.kind-rag {
    background: color-mix(in srgb, var(--color-accent) 14%, transparent);
    color: var(--color-accent);
  }

  .chip.kind-graph {
    background: color-mix(in srgb, var(--color-info, var(--color-accent)) 14%, transparent);
    color: var(--color-info, var(--color-accent));
  }

  .chip.kind-tabular {
    background: color-mix(in srgb, var(--color-text-secondary) 16%, transparent);
    color: var(--color-text-primary);
  }

  .chip.shared {
    background: color-mix(in srgb, var(--color-success) 14%, transparent);
    color: var(--color-success);
  }

  .config-list {
    list-style: none;
    margin: 0;
    padding: 0;
    display: flex;
    flex-wrap: wrap;
    align-items: flex-start;
    gap: 6px;
  }

  .config-item {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    padding: 4px 10px;
    border: 1px solid var(--color-border);
    border-radius: var(--radius-pill);
    background: var(--color-surface);
    font-size: 12px;
    white-space: nowrap;
    width: max-content;
    max-width: 100%;
  }

  .config-key {
    font-family: var(--font-mono);
    color: var(--color-text-secondary);
    font-weight: 600;
    white-space: nowrap;
  }

  .config-value {
    font-family: var(--font-mono);
    color: var(--color-text-primary);
    white-space: nowrap;
  }

  .config-item.config-more {
    padding: 4px 12px;
    background: var(--color-surface-alt);
    color: var(--color-text-secondary);
    font-weight: 700;
    letter-spacing: 2px;
    cursor: help;
  }

  .row-action {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    padding: 6px 12px;
    border: 1px solid var(--color-border);
    border-radius: var(--radius-md);
    color: var(--color-text-primary);
    background: var(--color-surface);
    font-size: 12px;
    font-weight: 600;
    text-decoration: none;
  }

  .row-action:hover {
    background: var(--color-surface-hover);
    border-color: var(--color-text-secondary);
  }
</style>
