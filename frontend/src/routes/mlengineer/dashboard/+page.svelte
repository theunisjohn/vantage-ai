<script lang="ts">
  import ConsoleShell from '$lib/components/console/ConsoleShell.svelte';
  import type { PageData } from './$types';

  let { data }: { data: PageData } = $props();

  const role = $derived(data.role);
  const navitems = $derived(role?.navitems ?? []);
  const overview = $derived(data.overview);

  // ---- Number formatting --------------------------------------------------
  const compactNumber = new Intl.NumberFormat(undefined, {
    notation: 'compact',
    maximumFractionDigits: 1
  });
  function fmtCompact(n: number | null | undefined): string {
    if (n === null || n === undefined || Number.isNaN(n)) return '—';
    return compactNumber.format(n);
  }
  function fmtSeconds(seconds: number | null | undefined): string {
    if (seconds === null || seconds === undefined || Number.isNaN(seconds)) return '—';
    return `${seconds.toFixed(2)}s`;
  }
  /** Log-row timestamp: short date + wall-clock time (runs span days, so
   *  time alone is ambiguous). The year still lives in the row's title. */
  function fmtTime(iso: string | null | undefined): string {
    if (!iso) return '—';
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return '—';
    return d.toLocaleString(undefined, {
      month: 'short',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
      second: '2-digit',
      hour12: false
    });
  }
  function fmtDateTime(iso: string | null | undefined): string {
    if (!iso) return '—';
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return iso ?? '—';
    return d.toLocaleString(undefined, {
      year: 'numeric',
      month: 'short',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
      second: '2-digit',
      hour12: false
    });
  }
  function fmtMB(bytes: number | null | undefined): string {
    if (bytes === null || bytes === undefined || Number.isNaN(bytes)) return '—';
    const mb = bytes / (1024 * 1024);
    return `${mb >= 100 ? Math.round(mb) : mb.toFixed(1)} MB`;
  }
  function fmtDuration(seconds: number | null | undefined): string {
    if (seconds === null || seconds === undefined || Number.isNaN(seconds)) return '—';
    if (seconds < 1) return `${Math.round(seconds * 1000)}ms`;
    if (seconds < 60) return `${seconds.toFixed(1)}s`;
    const mins = Math.floor(seconds / 60);
    const rem = Math.round(seconds - mins * 60);
    return `${mins}m ${String(rem).padStart(2, '0')}s`;
  }

  // ---- KPI strip ------------------------------------------------------------
  const totalTokens = $derived(
    overview ? overview.system.tokens_in_total + overview.system.tokens_out_total : 0
  );
  const avgLatencyLabel = $derived(
    overview ? fmtSeconds(overview.system.avg_elapsed_seconds) : '—'
  );

  const stateCounts = $derived.by(() => {
    if (!overview) return { completed: 0, running: 0, failed: 0 };
    let completed = 0;
    let running = 0;
    let failed = 0;
    for (const r of overview.prefect_runs) {
      const s = (r.state_type ?? '').toUpperCase();
      if (s === 'COMPLETED') completed += 1;
      else if (s === 'FAILED' || s === 'CRASHED') failed += 1;
      else running += 1;
    }
    return { completed, running, failed };
  });

  // ---- Recent ingestion runs (console log rows + pager) ---------------------
  const RUNS_PAGE_SIZE = 8;
  let runsPage = $state(0);
  /** Hide runs Prefect has only queued (SCHEDULED covers "Scheduled" and
   *  "Late") so the list shows work that actually happened. The KPI strip
   *  keeps counting every run in the window regardless. */
  let hideScheduled = $state(false);
  /** Show only FAILED/CRASHED runs — the triage view. */
  let failedOnly = $state(false);
  const runsList = $derived(
    (overview?.prefect_runs ?? []).filter((r) => {
      const s = (r.state_type ?? '').toUpperCase();
      if (failedOnly) return s === 'FAILED' || s === 'CRASHED';
      return !hideScheduled || s !== 'SCHEDULED';
    })
  );
  const totalRuns = $derived(runsList.length);
  const runsTotalPages = $derived(Math.max(1, Math.ceil(totalRuns / RUNS_PAGE_SIZE)));
  $effect(() => {
    if (runsPage >= runsTotalPages) runsPage = 0;
  });
  const visibleRuns = $derived(
    runsList.slice(runsPage * RUNS_PAGE_SIZE, (runsPage + 1) * RUNS_PAGE_SIZE)
  );

  /** Deep-link to the run's detail page in the Prefect UI (same base the
   *  pipelines page links to). */
  const PREFECT_UI_BASE = 'http://localhost:4200';
  function prefectRunUrl(runId: string): string {
    return `${PREFECT_UI_BASE}/runs/flow-run/${runId}`;
  }

  function stTone(stateType: string | null | undefined): 'ok' | 'run' | 'bad' {
    const s = (stateType ?? '').toUpperCase();
    if (s === 'COMPLETED') return 'ok';
    if (s === 'FAILED' || s === 'CRASHED') return 'bad';
    return 'run';
  }

  function runDuration(run: {
    total_run_time: number | null;
    estimated_run_time: number | null;
    start_time: string | null;
    end_time: string | null;
  }): number | null {
    if (run.total_run_time !== null && run.total_run_time !== undefined) {
      return run.total_run_time;
    }
    if (run.start_time && run.end_time) {
      const s = new Date(run.start_time).getTime();
      const e = new Date(run.end_time).getTime();
      if (!Number.isNaN(s) && !Number.isNaN(e)) return (e - s) / 1000;
    }
    return run.estimated_run_time ?? null;
  }

  /** Completed runs show their duration (concept: "2m 14s"), anything else
   *  shows the lowercased state name ("running", "failed"). */
  function runStatusLabel(run: {
    state_type: string | null;
    state_name: string | null;
    total_run_time: number | null;
    estimated_run_time: number | null;
    start_time: string | null;
    end_time: string | null;
  }): string {
    if (stTone(run.state_type) === 'ok') {
      const d = fmtDuration(runDuration(run));
      if (d !== '—') return d;
    }
    return (run.state_name ?? run.state_type ?? 'unknown').toLowerCase();
  }

  // ---- Top providers (usage bars scaled to the busiest provider) -----------
  const providerMaxTokens = $derived.by(() => {
    if (!overview) return 0;
    return overview.providers.reduce(
      (max, p) => Math.max(max, p.tokens_in_total + p.tokens_out_total),
      0
    );
  });
  function providerBarWidth(tokens: number): string {
    if (providerMaxTokens <= 0) return '0%';
    return `${Math.max(4, Math.round((tokens / providerMaxTokens) * 100))}%`;
  }
</script>

<svelte:head>
  <title>Operational Dashboard · Vantage</title>
</svelte:head>

<ConsoleShell {navitems}>
  <div class="console">
    {#if !overview}
      <div class="bcrumb">admin / dashboard</div>
      <h1 class="h1">Operational Dashboard</h1>
      <div class="banner-error" role="status">
        Unable to load dashboard data. The backend may be unreachable or you may not have
        permission to view this page.
      </div>
    {:else}
      <div class="head">
        <div>
          <div class="bcrumb">admin / dashboard</div>
          <h1 class="h1">Operational Dashboard</h1>
          <p class="lead">
            System-wide view of agents, ingestion runs and provider throughput over the last
            {overview.window_hours} hours.
          </p>
        </div>
        <a class="btn acc" href="/agentbuilder/new">+ New workspace</a>
      </div>

      <!-- KPI strip -->
      <div class="kpis">
        <div class="kpi">
          <div class="k">Active agents</div>
          <div class="v">{overview.active_agents}</div>
          <div class="d">configured workspaces</div>
        </div>
        <div class="kpi">
          <div class="k">Tokens / {overview.window_hours}h</div>
          <div class="v">{fmtCompact(totalTokens)}</div>
          <div class="d">
            {fmtCompact(overview.system.tokens_in_total)} in ·
            {fmtCompact(overview.system.tokens_out_total)} out
          </div>
        </div>
        <div class="kpi">
          <div class="k">Avg latency</div>
          <div class="v">{avgLatencyLabel}</div>
          <div class="d">{overview.system.turns} tracked turns</div>
        </div>
        <div class="kpi">
          <div class="k">Failed runs</div>
          <div class="v" class:bad-v={stateCounts.failed > 0}>{stateCounts.failed}</div>
          <div class="d" class:down={stateCounts.failed > 0}>
            of {overview.prefect_runs.length} runs in window
          </div>
        </div>
        <!-- Second row: corpus + directory totals (all-time, not windowed). -->
        <div class="kpi">
          <div class="k">Documents</div>
          <div class="v">{overview.content ? fmtCompact(overview.content.documents) : '—'}</div>
          <div class="d">
            {overview.content ? fmtMB(overview.content.documents_bytes) : '—'} ingested
          </div>
        </div>
        <div class="kpi">
          <div class="k">Chunks</div>
          <div class="v">{overview.content ? fmtCompact(overview.content.chunks) : '—'}</div>
          <div class="d">
            {overview.content ? fmtMB(overview.content.chunks_bytes) : '—'} of text
          </div>
        </div>
        <div class="kpi">
          <div class="k">Collections</div>
          <div class="v">{overview.content ? overview.content.collections : '—'}</div>
          <div class="d">document collections</div>
        </div>
        <div class="kpi">
          <div class="k">Users / groups</div>
          <div class="v">
            {overview.content ? `${overview.content.users} / ${overview.content.groups}` : '—'}
          </div>
          <div class="d">registered users · security groups</div>
        </div>
      </div>

      <div class="grid2">
        <!-- Recent ingestion runs -->
        <article class="card">
          <header class="ch">
            <h3>Recent ingestion runs</h3>
            <div class="tools">
              <label class="filter-toggle">
                <input type="checkbox" bind:checked={failedOnly} />
                <span>failed only</span>
              </label>
              <label class="filter-toggle" class:muted-toggle={failedOnly}>
                <input type="checkbox" bind:checked={hideScheduled} disabled={failedOnly} />
                <span>hide scheduled</span>
              </label>
              <span class="kv"><b>{totalRuns}</b> runs</span>
              <a class="btn sm" href="/pipelines">View pipelines</a>
            </div>
          </header>
          {#if totalRuns === 0}
            <p class="empty">No Prefect runs yet.</p>
          {:else}
            <div class="logs">
              {#each visibleRuns as run (run.id)}
                <a
                  class="logrow"
                  href={prefectRunUrl(run.id)}
                  target="_blank"
                  rel="noopener noreferrer"
                  title={`${fmtDateTime(run.start_time ?? run.expected_start_time)} — open in Prefect`}
                >
                  <span class="t">{fmtTime(run.start_time ?? run.expected_start_time)}</span>
                  <span class="nm"
                    >{run.flow_name ?? '—'}
                    <span class="faint">· {run.name ?? run.id.slice(0, 8)}</span></span
                  >
                  <span class={`st ${stTone(run.state_type)}`}>{runStatusLabel(run)}</span>
                </a>
              {/each}
            </div>
            {#if totalRuns > RUNS_PAGE_SIZE}
              <footer class="pager">
                <span class="kv">page <b>{runsPage + 1}</b> / {runsTotalPages}</span>
                <div class="pager-controls">
                  <button
                    class="btn sm"
                    type="button"
                    aria-label="Previous page"
                    disabled={runsPage === 0}
                    onclick={() => (runsPage = Math.max(0, runsPage - 1))}
                  >‹</button>
                  <button
                    class="btn sm"
                    type="button"
                    aria-label="Next page"
                    disabled={runsPage >= runsTotalPages - 1}
                    onclick={() => (runsPage = Math.min(runsTotalPages - 1, runsPage + 1))}
                  >›</button>
                </div>
              </footer>
            {/if}
          {/if}
        </article>

        <!-- Top providers -->
        <article class="card">
          <header class="ch">
            <h3>Top providers</h3>
            <span class="chip ok">last {overview.window_hours}h</span>
          </header>
          {#if overview.providers.length === 0}
            <p class="empty">No provider usage in the last {overview.window_hours}h.</p>
          {:else}
            <div class="plist">
              {#each overview.providers as provider (provider.llm_provider_id ?? provider.provider_name)}
                {@const tokens = provider.tokens_in_total + provider.tokens_out_total}
                <div class="prow">
                  <span class="nm">{provider.provider_name}</span>
                  <span class="meta">{fmtCompact(tokens)}</span>
                  <span class="bar"><i style={`width:${providerBarWidth(tokens)}`}></i></span>
                  <span class="meta">{provider.turns} turns</span>
                </div>
              {/each}
            </div>
          {/if}
        </article>
      </div>
    {/if}
  </div>
</ConsoleShell>

<style>
  /* Concept-A "Console" dashboard, light edition: same composition and
     density as the dark concept, palette mapped onto the app's light theme
     tokens, all font sizes scaled up 20%. */
  .console {
    --c-panel: var(--color-surface);
    --c-panel2: var(--color-surface-hover);
    --c-raised: var(--color-surface-alt);
    --c-line: var(--color-border);
    --c-line-soft: color-mix(in srgb, var(--color-border) 60%, transparent);
    --c-txt: var(--color-text-primary);
    --c-dim: var(--color-text-secondary);
    --c-faint: color-mix(in srgb, var(--color-text-secondary) 70%, transparent);
    --c-accent: var(--color-accent);
    --c-accent2: color-mix(in srgb, var(--color-accent) 55%, white);
    --c-ok: var(--color-success);
    --c-warn: var(--color-warning);
    --c-bad: var(--color-danger);

    color: var(--c-txt);
    font-size: 15.5px;
    line-height: 1.5;
  }

  .bcrumb {
    font-family: var(--font-mono);
    font-size: 13px;
    color: var(--c-faint);
    margin-bottom: 4px;
  }

  .h1 {
    margin: 0;
    font-size: 31px;
    font-weight: 700;
    letter-spacing: -0.01em;
    color: var(--c-txt);
  }

  .head {
    display: flex;
    align-items: flex-end;
    justify-content: space-between;
    gap: 16px;
    margin-bottom: 16px;
  }

  .lead {
    color: var(--c-dim);
    font-size: 15px;
    max-width: 64ch;
    margin: 6px 0 0;
  }

  .btn {
    display: inline-flex;
    align-items: center;
    gap: 7px;
    height: 34px;
    padding: 0 14px;
    border-radius: 6px;
    border: 1px solid var(--c-line);
    background: var(--c-panel2);
    color: var(--c-txt);
    font-family: var(--font-mono);
    font-size: 14.5px;
    cursor: pointer;
    text-decoration: none;
    white-space: nowrap;
  }

  .btn:hover:not(:disabled) {
    border-color: var(--c-faint);
  }

  .btn:disabled {
    opacity: 0.45;
    cursor: not-allowed;
  }

  .btn.sm {
    height: 30px;
    padding: 0 12px;
  }

  .btn.acc {
    background: color-mix(in srgb, var(--c-accent) 16%, var(--c-panel2));
    border-color: color-mix(in srgb, var(--c-accent) 45%, var(--c-line));
    color: var(--c-accent);
  }

  /* KPI strip: joined cells separated by hairlines. */
  .kpis {
    display: grid;
    grid-template-columns: repeat(4, 1fr);
    gap: 1px;
    background: var(--c-line);
    border: 1px solid var(--c-line);
    border-radius: 6px;
    overflow: hidden;
    margin-bottom: 16px;
  }

  .kpi {
    background: var(--c-panel);
    padding: 12px 14px;
  }

  .kpi .k {
    font-family: var(--font-mono);
    font-size: 12px;
    letter-spacing: 0.1em;
    text-transform: uppercase;
    color: var(--c-faint);
  }

  .kpi .v {
    font-family: var(--font-mono);
    font-size: 26.5px;
    font-weight: 600;
    margin-top: 6px;
    letter-spacing: -0.02em;
  }

  .kpi .v.bad-v {
    color: var(--c-bad);
  }

  .kpi .d {
    font-family: var(--font-mono);
    font-size: 13px;
    margin-top: 3px;
    color: var(--c-dim);
  }

  .kpi .d.down {
    color: var(--c-bad);
  }

  /* stretch (default) keeps both cards the same height — the runs card
     sets the row height and Top Providers matches it. */
  .grid2 {
    display: grid;
    grid-template-columns: minmax(0, 1fr) 300px;
    gap: 16px;
  }

  .card {
    display: flex;
    flex-direction: column;
  }

  .card {
    background: var(--c-panel);
    border: 1px solid var(--c-line);
    border-radius: 6px;
  }

  .ch {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    padding: 10px 14px;
    border-bottom: 1px solid var(--c-line-soft);
  }

  .ch h3 {
    margin: 0;
    font-size: 15px;
    font-weight: 600;
    color: var(--c-txt);
  }

  .tools {
    display: flex;
    gap: 8px;
    align-items: center;
  }

  .filter-toggle {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    font-family: var(--font-mono);
    font-size: 13px;
    color: var(--c-dim);
    cursor: pointer;
    user-select: none;
  }

  .filter-toggle input {
    accent-color: var(--c-accent);
    cursor: pointer;
    margin: 0;
  }

  .filter-toggle:hover {
    color: var(--c-txt);
  }

  /* "failed only" already implies the scheduled queue is hidden — grey the
     redundant toggle out while it's active. */
  .filter-toggle.muted-toggle {
    opacity: 0.45;
    cursor: not-allowed;
  }

  .filter-toggle.muted-toggle input {
    cursor: not-allowed;
  }

  .kv {
    font-family: var(--font-mono);
    font-size: 13px;
    color: var(--c-dim);
  }

  .kv b {
    color: var(--c-txt);
    font-weight: 600;
  }

  .chip {
    font-family: var(--font-mono);
    font-size: 12.5px;
    padding: 2px 8px;
    border-radius: 99px;
    border: 1px solid var(--c-line);
    color: var(--c-dim);
  }

  .chip.ok {
    color: var(--c-ok);
    border-color: color-mix(in srgb, var(--c-ok) 35%, var(--c-line));
  }

  .empty {
    margin: 0;
    padding: 14px;
    color: var(--c-dim);
    font-size: 15px;
  }

  /* Log rows: time | flow · run | status. */
  .logs {
    font-family: var(--font-mono);
    font-size: 14px;
    padding: 6px 0;
  }

  .logrow {
    display: grid;
    grid-template-columns: 168px minmax(0, 1fr) auto;
    gap: 12px;
    padding: 6px 14px;
    border-bottom: 1px solid var(--c-line-soft);
    align-items: baseline;
  }

  .logrow:last-child {
    border-bottom: none;
  }

  .logrow:hover {
    background: var(--c-panel2);
  }

  .logrow .t {
    color: var(--c-dim);
    white-space: nowrap;
  }

  .logrow .nm {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    color: var(--c-txt);
  }

  .faint {
    color: var(--c-faint);
  }

  .st {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    white-space: nowrap;
  }

  .st::before {
    content: '';
    width: 6px;
    height: 6px;
    border-radius: 9px;
    background: currentColor;
  }

  .st.ok {
    color: var(--c-ok);
  }

  .st.run {
    color: var(--c-warn);
  }

  .st.bad {
    color: var(--c-bad);
  }

  .pager {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    padding: 8px 14px;
    border-top: 1px solid var(--c-line-soft);
  }

  .pager-controls {
    display: inline-flex;
    gap: 6px;
  }

  /* Provider usage list with gradient bars, concept-style. */
  .plist {
    padding: 10px 14px;
    display: flex;
    flex-direction: column;
    gap: 10px;
  }

  .prow {
    display: grid;
    grid-template-columns: 1fr auto;
    gap: 4px;
  }

  .prow .nm {
    font-size: 15px;
    font-weight: 600;
    color: var(--c-txt);
  }

  .prow .meta {
    font-family: var(--font-mono);
    font-size: 12.5px;
    color: var(--c-faint);
  }

  .bar {
    grid-column: 1 / -1;
    height: 5px;
    border-radius: 9px;
    background: var(--c-raised);
    overflow: hidden;
  }

  .bar i {
    display: block;
    height: 100%;
    border-radius: 9px;
    background: linear-gradient(90deg, var(--c-accent), var(--c-accent2));
  }

  .banner-error {
    margin-top: 16px;
    padding: 14px;
    border-radius: 6px;
    border: 1px solid color-mix(in srgb, var(--c-bad) 35%, var(--c-line));
    background: color-mix(in srgb, var(--c-bad) 10%, var(--c-panel));
    color: var(--c-bad);
    font-size: 15.5px;
  }

  @media (max-width: 1100px) {
    .grid2 {
      grid-template-columns: minmax(0, 1fr);
    }
  }

  @media (max-width: 900px) {
    .kpis {
      grid-template-columns: repeat(2, 1fr);
    }
  }

  @media (max-width: 560px) {
    .kpis {
      grid-template-columns: 1fr;
    }

    .logrow {
      grid-template-columns: minmax(0, 1fr) auto;
    }

    .logrow .t {
      display: none;
    }
  }
</style>
