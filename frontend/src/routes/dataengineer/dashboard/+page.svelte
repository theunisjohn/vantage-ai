<script lang="ts">
  import ConsoleShell from '$lib/components/console/ConsoleShell.svelte';
  import knowledgeIcon from '$lib/assets/navitems/knowledge.png';
  import type { CurrentUser } from '$lib/types/user';
  import type { PageData } from './$types';

  let { data }: { data: PageData } = $props();

  const role = $derived(data.role);
  const navitems = $derived(role?.navitems ?? []);
  const overview = $derived(data.overview);
  const currentUser = $derived<CurrentUser | null>(data.user ?? null);

  // ---- Landing greeting ---------------------------------------------------
  const greeting = $derived.by<string>(() => {
    const h = new Date().getHours();
    if (h < 12) return 'Good morning';
    if (h < 18) return 'Good afternoon';
    return 'Good evening';
  });
  /** First name from the user's full name, else the email local-part. */
  const firstName = $derived.by<string>(() => {
    const full = currentUser?.full_name?.trim();
    if (full) return full.split(/\s+/)[0];
    const email = currentUser?.email ?? '';
    return email ? email.split('@')[0] : 'there';
  });

  // ---- Quick-action badges ------------------------------------------------
  const quickActions = [
    { label: 'Connect Knowledge', href: '/dataconnectors', tone: 'ingest', icon: knowledgeIcon },
    { label: 'Create a Pipeline', href: '/pipelines', tone: 'ingest', icon: knowledgeIcon }
  ];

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
  // Full date + time, used by the recent ingestion runs widget so a run's
  // calendar day is visible (not just the wall-clock time).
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
  function fmtDuration(seconds: number | null | undefined): string {
    if (seconds === null || seconds === undefined || Number.isNaN(seconds)) return '—';
    if (seconds < 1) return `${Math.round(seconds * 1000)}ms`;
    if (seconds < 60) return `${seconds.toFixed(1)}s`;
    const mins = Math.floor(seconds / 60);
    const rem = Math.round(seconds - mins * 60);
    return `${mins}m ${rem}s`;
  }

  // ---- Derived stat cards -------------------------------------------------
  /** Map Prefect state_type → an existing .status-pill modifier in the page
   *  CSS. COMPLETED → indexed (green), FAILED/CRASHED → failed (red),
   *  RUNNING/SCHEDULED/PENDING → queued (amber); fallthrough is queued. */
  function pillClassFor(stateType: string | null | undefined): string {
    const s = (stateType ?? '').toUpperCase();
    if (s === 'COMPLETED') return 'status-indexed';
    if (s === 'FAILED' || s === 'CRASHED') return 'status-failed';
    return 'status-queued';
  }

  const totalTokens = $derived(
    overview ? overview.system.tokens_in_total + overview.system.tokens_out_total : 0
  );
  const tokenThroughputLabel = $derived(
    overview ? `${fmtCompact(totalTokens)}/${overview.window_hours}h` : '—'
  );
  const avgLatencyLabel = $derived(
    overview ? fmtSeconds(overview.system.avg_elapsed_seconds) : '—'
  );

  // Prefect state-type counts → repurposed legend chips on the table.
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

  // Recent Ingestion Runs is collapsible; collapsed by default to keep the
  // landing area compact.
  let ingestionOpen = $state(false);

  // ---- Recent Ingestion Runs pager ---------------------------------------
  // We show at most PAGE_SIZE rows at a time and let the user step
  // through the full overview.prefect_runs list. Paging is purely
  // client-side — the runs list comes pre-bounded by the admin overview
  // endpoint, so the cost is negligible.
  const RUNS_PAGE_SIZE = 5;
  let runsPage = $state(0);
  const totalRuns = $derived(overview?.prefect_runs.length ?? 0);
  const runsTotalPages = $derived(Math.max(1, Math.ceil(totalRuns / RUNS_PAGE_SIZE)));
  // Reset to page 0 whenever the underlying list shrinks past the current
  // page (e.g. data refetch after a workspace deletes runs). Cheap and
  // avoids "Page 4 of 2" rendering glitches.
  $effect(() => {
    if (runsPage >= runsTotalPages) runsPage = 0;
  });
  const visibleRuns = $derived(
    overview
      ? overview.prefect_runs.slice(
          runsPage * RUNS_PAGE_SIZE,
          (runsPage + 1) * RUNS_PAGE_SIZE
        )
      : []
  );
  const runsRangeLabel = $derived.by<string>(() => {
    if (totalRuns === 0) return '0 of 0';
    const start = runsPage * RUNS_PAGE_SIZE + 1;
    const end = Math.min(totalRuns, (runsPage + 1) * RUNS_PAGE_SIZE);
    return `${start}–${end} of ${totalRuns}`;
  });

  // Run duration helper — prefer total_run_time, then end-start, else null.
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

</script>

<svelte:head>
  <title>Operational Dashboard · Vantage</title>
</svelte:head>

<ConsoleShell {navitems}>
  <div class="canvas-grid">
    <div class="canvas-main stack-8">
      <!-- Landing greeting — always shown, independent of overview data. -->
      <section class="landing stack-2">
        <p class="eyebrow">Data Engineer → Dashboard</p>
        <h1 class="greeting">{greeting}, {firstName}</h1>
        <p class="page-lead muted">
          Jump back in, or check the latest ingestion activity below.
        </p>
      </section>

      <!-- Quick actions — always shown. -->
      <section class="stack-3">
        <p class="eyebrow">Quick Actions</p>
        <div class="quick-actions">
          {#each quickActions as action (action.href)}
            <a class={`quick-badge tone-${action.tone}`} href={action.href}>
              <span class="quick-icon" aria-hidden="true">
                <img src={action.icon} alt="" />
              </span>
              <span class="quick-label">{action.label}</span>
            </a>
          {/each}
        </div>
      </section>

      <!-- Platform data only renders when the overview loaded (Data Engineer's
           clearance may not grant access; we omit the section rather than
           show an error banner). -->
      {#if overview}
        <section class="stack-4">
          <p class="eyebrow">Ingestion Activity</p>
          <article class="card activity-card">
            <header class="activity-header">
              <button
                class="activity-title activity-toggle"
                type="button"
                aria-expanded={ingestionOpen}
                onclick={() => (ingestionOpen = !ingestionOpen)}
              >
                <span class="activity-caret" class:open={ingestionOpen} aria-hidden="true">▸</span>
                <span class="activity-title-icon" aria-hidden="true">
                  <svg width="18" height="18" viewBox="0 0 24 24" fill="none">
                    <rect
                      x="4"
                      y="4"
                      width="16"
                      height="16"
                      rx="2"
                      stroke="currentColor"
                      stroke-width="1.5"
                    />
                    <path
                      d="M8 9h8M8 13h8M8 17h5"
                      stroke="currentColor"
                      stroke-width="1.5"
                      stroke-linecap="round"
                    />
                  </svg>
                </span>
                <h2>Recent Ingestion Runs</h2>
              </button>
              <div class="activity-actions">
                <div class="activity-legend" aria-label="Status counts">
                  <span class="legend-dot legend-indexed">{stateCounts.completed}</span>
                  <span class="legend-dot legend-queued">{stateCounts.running}</span>
                  <span class="legend-dot legend-failed">{stateCounts.failed}</span>
                </div>
                <a class="activity-link" href="/pipelines">View Pipelines</a>
              </div>
            </header>

            {#if ingestionOpen}

            <div class="table-wrap">
              <table class="activity-table">
                <thead>
                  <tr>
                    <th>Started</th>
                    <th>Flow</th>
                    <th>Run</th>
                    <th>Status</th>
                    <th>Duration</th>
                  </tr>
                </thead>
                <tbody>
                  {#if overview.prefect_runs.length === 0}
                    <tr>
                      <td colspan="5"><span class="muted">No Prefect runs yet.</span></td>
                    </tr>
                  {:else}
                    {#each visibleRuns as run (run.id)}
                      <tr>
                        <td class="mono">{fmtDateTime(run.start_time ?? run.expected_start_time)}</td>
                        <td><strong>{run.flow_name ?? '—'}</strong></td>
                        <td class="muted">{run.name ?? run.id.slice(0, 8)}</td>
                        <td>
                          <span class={`status-pill ${pillClassFor(run.state_type)}`}>
                            {run.state_name ?? run.state_type ?? 'UNKNOWN'}
                          </span>
                        </td>
                        <td class="muted">{fmtDuration(runDuration(run))}</td>
                      </tr>
                    {/each}
                  {/if}
                </tbody>
              </table>
            </div>

            {#if totalRuns > RUNS_PAGE_SIZE}
              <footer class="pager" aria-label="Recent ingestion runs pager">
                <span class="pager-range muted">{runsRangeLabel}</span>
                <div class="pager-controls">
                  <button
                    class="pager-button"
                    type="button"
                    aria-label="Previous page"
                    disabled={runsPage === 0}
                    onclick={() => (runsPage = Math.max(0, runsPage - 1))}
                  >‹</button>
                  <span class="pager-page muted" aria-live="polite">
                    Page {runsPage + 1} of {runsTotalPages}
                  </span>
                  <button
                    class="pager-button"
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
        </section>
      {/if}
      </div>

      {#if overview}
      <aside class="canvas-aside stack-6">
        <section class="stack-3">
          <p class="eyebrow">Stats Overview</p>
          <div class="aside-stats">
            <article class="card stat-card">
              <header class="stat-header">
                <span class="stat-icon-tile" aria-hidden="true">
                  <svg width="20" height="20" viewBox="0 0 24 24" fill="none">
                    <circle cx="12" cy="5" r="2" stroke="currentColor" stroke-width="1.5" />
                    <circle cx="5" cy="18" r="2" stroke="currentColor" stroke-width="1.5" />
                    <circle cx="19" cy="18" r="2" stroke="currentColor" stroke-width="1.5" />
                    <path d="M12 7v4m0 0-5 5m5-5 5 5" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" />
                  </svg>
                </span>
                <span class="stat-label">Active Agents</span>
              </header>
              <div class="stat-value-row">
                <strong class="stat-value">{overview.active_agents}</strong>
              </div>
              <p class="stat-description muted">Configured workspaces in the platform</p>
            </article>

            <article class="card stat-card">
              <header class="stat-header">
                <span class="stat-icon-tile" aria-hidden="true">
                  <svg width="20" height="20" viewBox="0 0 24 24" fill="none">
                    <rect x="5" y="5" width="14" height="14" rx="2" stroke="currentColor" stroke-width="1.5" />
                    <rect x="9" y="9" width="6" height="6" stroke="currentColor" stroke-width="1.5" />
                    <path d="M5 9H3M5 15H3M21 9h-2M21 15h-2M9 5V3M15 5V3M9 21v-2M15 21v-2" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" />
                  </svg>
                </span>
                <span class="stat-label">Token Throughput</span>
              </header>
              <div class="stat-value-row">
                <strong class="stat-value">{tokenThroughputLabel}</strong>
              </div>
              <p class="stat-description muted">
                In: {fmtCompact(overview.system.tokens_in_total)} · Out:
                {fmtCompact(overview.system.tokens_out_total)} ({overview.system.turns} turns)
              </p>
            </article>

            <article class="card stat-card">
              <header class="stat-header">
                <span class="stat-icon-tile" aria-hidden="true">
                  <svg width="20" height="20" viewBox="0 0 24 24" fill="none">
                    <circle cx="12" cy="12" r="8" stroke="currentColor" stroke-width="1.5" />
                    <path d="M12 12l4-3" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" />
                  </svg>
                </span>
                <span class="stat-label">Avg Latency</span>
              </header>
              <div class="stat-value-row">
                <strong class="stat-value">{avgLatencyLabel}</strong>
              </div>
              <p class="stat-description muted">
                Mean MLflow-tracked turn elapsed time over the window
              </p>
            </article>
          </div>
        </section>

        <section class="stack-3">
          <p class="eyebrow">Top Providers</p>
          <article class="card provider-health">
            <header class="provider-health-header">
              <span class="provider-icon-tile" aria-hidden="true">
                <svg width="18" height="18" viewBox="0 0 24 24" fill="none">
                  <path
                    d="M7 17a4 4 0 0 1-.9-7.9A6 6 0 0 1 18 10a3.5 3.5 0 0 1 0 7H7Z"
                    stroke="currentColor"
                    stroke-width="1.5"
                    stroke-linejoin="round"
                  />
                </svg>
              </span>
              <h3 class="provider-health-title">TOP PROVIDERS</h3>
              <span class="provider-health-dot" aria-hidden="true"></span>
            </header>

            {#if overview.providers.length === 0}
              <p class="muted">No provider usage in the last {overview.window_hours}h.</p>
            {:else}
              <ul class="provider-list">
                {#each overview.providers as provider (provider.llm_provider_id ?? provider.provider_name)}
                  <li class="provider-row">
                    <span class="provider-bar" aria-hidden="true"></span>
                    <div class="provider-id">
                      <strong>{provider.provider_name}</strong>
                      <span class="muted">{provider.turns} turns</span>
                    </div>
                    <div class="provider-latency">
                      <strong>{fmtCompact(provider.tokens_in_total + provider.tokens_out_total)}</strong>
                      <span class="muted">TOKENS</span>
                    </div>
                  </li>
                {/each}
              </ul>
            {/if}
          </article>
        </section>
      </aside>
      {/if}
    </div>
</ConsoleShell>

<style>
  .page-header {
    display: grid;
    gap: var(--space-2);
    max-width: var(--content-max-width);
  }

  .page-lead {
    margin: 0;
    font-size: 15px;
  }

  .canvas-divider {
    height: 1px;
    margin: var(--space-6) 0 var(--space-8);
    background: var(--color-border);
  }

  .dashboard-banner {
    padding: var(--space-4);
    border-radius: var(--radius-md);
    border: 1px solid var(--color-border);
    background: var(--color-surface);
    font-size: 14px;
  }
  .dashboard-banner.error {
    background: color-mix(in srgb, var(--color-danger) 10%, white);
    color: var(--color-danger);
    border-color: color-mix(in srgb, var(--color-danger) 30%, transparent);
  }

  .canvas-grid {
    display: grid;
    grid-template-columns: minmax(0, 1fr) 320px;
    gap: var(--space-8);
    align-items: start;
  }

  /* Landing greeting */
  .landing {
    max-width: var(--content-max-width);
  }
  .greeting {
    margin: 0;
    font-size: 30px;
    line-height: 1.15;
    font-weight: 700;
    letter-spacing: -0.02em;
  }

  /* Quick-action badges — large, card-like tiles with the matching left-menu
     icon. Roughly 3x the previous pill size. */
  .quick-actions {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(220px, 1fr));
    gap: var(--space-4);
  }
  .quick-badge {
    display: flex;
    align-items: center;
    gap: var(--space-4);
    padding: var(--space-6);
    border-radius: var(--radius-lg, 16px);
    border: 1px solid var(--badge-color, var(--color-border));
    background: color-mix(in srgb, var(--badge-color, var(--color-accent)) 8%, var(--color-surface));
    color: var(--color-text-primary);
    text-decoration: none;
    min-height: 120px;
    transition: background 0.12s ease, transform 0.12s ease, box-shadow 0.12s ease;
  }
  .quick-badge:hover {
    background: color-mix(in srgb, var(--badge-color, var(--color-accent)) 16%, var(--color-surface));
    transform: translateY(-2px);
    box-shadow: var(--shadow-card);
  }
  .quick-icon {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 56px;
    height: 56px;
    border-radius: var(--radius-md);
    background: color-mix(in srgb, var(--badge-color, var(--color-accent)) 16%, var(--color-surface));
    flex-shrink: 0;
  }
  .quick-icon img {
    width: 32px;
    height: 32px;
    object-fit: contain;
  }
  .quick-label {
    color: var(--color-text-primary);
    font-size: 17px;
    font-weight: 700;
    line-height: 1.2;
  }
  .tone-providers { --badge-color: #2563eb; }
  .tone-ingest { --badge-color: #0d9488; }
  .tone-workspace { --badge-color: #7c3aed; }
  .tone-experiment { --badge-color: #d97706; }
  .tone-playground { --badge-color: #16a34a; }

  /* Aside stat cards stack vertically. */
  .aside-stats {
    display: grid;
    gap: var(--space-4);
  }

  .stat-card {
    display: grid;
    gap: var(--space-3);
    padding: var(--space-6);
  }

  .stat-header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: var(--space-3);
  }

  .stat-icon-tile {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 36px;
    height: 36px;
    border-radius: var(--radius-md);
    background: var(--color-surface-alt);
    color: var(--color-text-secondary);
  }

  .stat-label {
    color: var(--color-text-secondary);
    font-size: var(--text-caption-size);
    line-height: var(--text-caption-lh);
    font-weight: 600;
    letter-spacing: 0.06em;
    text-transform: uppercase;
    text-align: right;
    flex: 1;
  }

  .stat-value-row {
    display: flex;
    align-items: baseline;
    gap: var(--space-2);
  }

  .stat-value {
    font-size: 28px;
    line-height: 1;
    font-weight: 700;
    letter-spacing: -0.02em;
  }

  .stat-description {
    margin: 0;
    font-size: 13px;
  }

  .activity-card {
    padding: var(--space-6);
    display: grid;
    gap: var(--space-4);
  }

  .activity-header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: var(--space-4);
  }

  .activity-title {
    display: flex;
    align-items: center;
    gap: var(--space-3);
  }

  /* The title doubles as the expander toggle. */
  .activity-toggle {
    background: none;
    border: none;
    padding: 0;
    cursor: pointer;
    color: inherit;
    font: inherit;
    text-align: left;
  }

  .activity-caret {
    color: var(--color-text-secondary);
    font-size: 12px;
    transition: transform 0.15s ease;
  }
  .activity-caret.open {
    transform: rotate(90deg);
  }

  .activity-title h2 {
    margin: 0;
    font-size: 18px;
    font-weight: 700;
  }

  .activity-title-icon {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 32px;
    height: 32px;
    border-radius: var(--radius-md);
    background: var(--color-surface-alt);
    color: var(--color-text-secondary);
  }

  .activity-actions {
    display: flex;
    align-items: center;
    gap: var(--space-4);
  }

  .activity-legend {
    display: inline-flex;
    align-items: center;
    gap: 4px;
  }

  .legend-dot {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    min-width: 22px;
    height: 22px;
    padding: 0 6px;
    border-radius: var(--radius-pill);
    color: white;
    font-size: 11px;
    font-weight: 700;
  }

  .legend-indexed {
    background: var(--color-success);
  }

  .legend-queued {
    background: var(--color-warning);
  }

  .legend-failed {
    background: var(--color-danger);
  }

  .activity-link {
    color: var(--color-text-primary);
    font-weight: 600;
    text-decoration: none;
  }

  .activity-link:hover {
    color: var(--color-accent);
  }

  .table-wrap {
    overflow-x: auto;
  }

  /* Pager footer for the Recent Ingestion Runs card. Sits flush with the
     table's bottom border and visually demotes the controls (small,
     muted) so the card still reads as "table-first". */
  .pager {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: var(--space-3);
    padding: 10px 16px 0;
    margin-top: var(--space-2);
    border-top: 1px solid var(--color-border);
    font-size: 12px;
  }

  .pager-range {
    font-variant-numeric: tabular-nums;
  }

  .pager-controls {
    display: inline-flex;
    align-items: center;
    gap: var(--space-2);
  }

  .pager-page {
    font-variant-numeric: tabular-nums;
    min-width: 88px;
    text-align: center;
  }

  .pager-button {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    min-width: 28px;
    height: 28px;
    padding: 0 8px;
    border: 1px solid var(--color-border);
    border-radius: var(--radius-md);
    background: var(--color-surface);
    color: var(--color-text-primary);
    font: inherit;
    font-size: 14px;
    line-height: 1;
    cursor: pointer;
  }

  .pager-button:hover:not(:disabled) {
    background: var(--color-surface-hover);
  }

  .pager-button:disabled {
    opacity: 0.4;
    cursor: not-allowed;
  }

  .pager-button:focus-visible {
    outline: 2px solid var(--color-accent);
    outline-offset: 2px;
  }

  .activity-table {
    width: 100%;
    border-collapse: collapse;
    font-size: 13px;
  }

  .activity-table thead th {
    padding: 10px 16px;
    background: var(--color-surface-alt);
    color: var(--color-text-secondary);
    font-size: var(--text-caption-size);
    font-weight: 600;
    letter-spacing: 0.06em;
    text-transform: uppercase;
    text-align: left;
  }

  .activity-table thead th:first-child {
    border-top-left-radius: var(--radius-md);
    border-bottom-left-radius: var(--radius-md);
  }

  .activity-table thead th:last-child {
    border-top-right-radius: var(--radius-md);
    border-bottom-right-radius: var(--radius-md);
    text-align: right;
  }

  .activity-table tbody td {
    padding: 12px 16px;
    border-bottom: 1px solid var(--color-border);
  }

  .activity-table tbody tr:last-child td {
    border-bottom: none;
  }

  .activity-table tbody td:last-child {
    text-align: right;
  }

  .mono {
    font-family: var(--font-mono);
    color: var(--color-text-secondary);
  }

  .status-pill {
    display: inline-flex;
    align-items: center;
    padding: 4px 10px;
    border-radius: var(--radius-sm);
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 0.04em;
  }

  .status-indexed {
    background: color-mix(in srgb, var(--color-success) 14%, white);
    color: var(--color-success);
  }

  .status-queued {
    background: color-mix(in srgb, var(--color-warning) 18%, white);
    color: var(--color-warning);
  }

  .status-failed {
    background: color-mix(in srgb, var(--color-danger) 14%, white);
    color: var(--color-danger);
  }

  .provider-health {
    padding: var(--space-6);
    display: grid;
    gap: var(--space-4);
  }

  .provider-health-header {
    display: flex;
    align-items: center;
    gap: var(--space-3);
  }

  .provider-icon-tile {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 28px;
    height: 28px;
    color: var(--color-text-secondary);
  }

  .provider-health-title {
    margin: 0;
    flex: 1;
    font-size: 14px;
    font-weight: 700;
    letter-spacing: 0.04em;
  }

  .provider-health-dot {
    width: 8px;
    height: 8px;
    border-radius: 999px;
    background: var(--color-success);
  }

  .provider-list {
    list-style: none;
    margin: 0;
    padding: 0;
    display: grid;
    gap: var(--space-3);
  }

  .provider-row {
    position: relative;
    display: grid;
    grid-template-columns: 4px minmax(0, 1fr) auto;
    gap: var(--space-3);
    align-items: center;
    padding: var(--space-3) var(--space-4) var(--space-3) var(--space-3);
    border: 1px solid var(--color-border);
    border-radius: var(--radius-md);
    background: var(--color-surface);
  }

  .provider-bar {
    width: 4px;
    height: 100%;
    border-radius: 999px;
    background: var(--color-success);
  }

  .provider-id {
    display: grid;
    gap: 2px;
    line-height: 1.2;
  }

  .provider-id strong {
    font-size: 14px;
  }

  .provider-id .muted {
    font-size: 12px;
  }

  .provider-latency {
    display: grid;
    justify-items: end;
    gap: 2px;
    line-height: 1.2;
  }

  .provider-latency strong {
    font-size: 14px;
  }

  .provider-latency .muted {
    font-size: 11px;
    letter-spacing: 0.06em;
  }

  @media (max-width: 1180px) {
    .canvas-grid {
      grid-template-columns: minmax(0, 1fr);
    }

    /* When the aside drops below the main column it has full width, so lay the
       three stat cards out in a row instead of a tall stack. */
    .aside-stats {
      grid-template-columns: repeat(3, minmax(0, 1fr));
    }
  }

  @media (max-width: 720px) {
    .aside-stats {
      grid-template-columns: 1fr;
    }
  }
</style>
