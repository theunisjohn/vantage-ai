<script lang="ts">
  import { untrack } from 'svelte';
  import ConsoleShell from '$lib/components/console/ConsoleShell.svelte';
  import type { PageData } from './$types';

  type Workspace = { id: string; name: string };

  type Summary = {
    workspace_id: string;
    turns: number;
    tokens_in_total: number;
    tokens_out_total: number;
    rated_good: number;
    rated_bad: number;
    retrieval_modes: Record<string, number>;
    retrieval_paths: Record<string, number>;
    avg_elapsed_seconds: number | null;
    p95_elapsed_seconds: number | null;
    runs_with_mlflow: number;
    runs_without_mlflow: number;
    window_start: string | null;
    window_end: string | null;
  };

  type RunRow = {
    mlflow_run_id: string | null;
    thread_id: string;
    assistant_message_id: string | null;
    user_query: string;
    retrieval_mode: string | null;
    retrieval_path: string | null;
    tool_calls: unknown[] | null;
    tokens_in: number;
    tokens_out: number;
    user_rating: number | null;
    elapsed_seconds: number | null;
    created_at: string;
  };

  type RunDetail = {
    stats: {
      thread_id: string;
      assistant_message_id: string | null;
      user_query: string;
      assistant_answer: string;
      retrieval_mode: string | null;
      retrieval_path: string | null;
      tool_calls: unknown[] | null;
      tokens_in: number;
      tokens_out: number;
      user_rating: number | null;
      created_at: string;
    };
    mlflow: {
      run_id?: string;
      experiment_id?: string;
      status?: string;
      start_time?: number;
      end_time?: number;
      metrics?: Record<string, number>;
      params?: Record<string, string>;
      tags?: Record<string, string>;
    };
  };

  type RunsPage = {
    items: RunRow[];
    total: number;
    limit: number;
    offset: number;
  };

  let { data }: { data: PageData } = $props();

  const role = $derived(data.role);
  const navitems = $derived(role?.navitems ?? []);
  const workspaces = $derived<Workspace[]>(data.workspaces ?? []);

  const PAGE_SIZE = 15;

  // Format a Date as the value a <input type="datetime-local"> expects
  // (local time, minute precision).
  function toLocalInput(d: Date): string {
    const pad = (n: number) => String(n).padStart(2, '0');
    return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
  }

  // Default window: last 7 days (matches the summary's server-side default),
  // so summary + turns are aligned from the first render.
  const _now = new Date();
  const _weekAgo = new Date(_now.getTime() - 7 * 24 * 3600 * 1000);

  let selectedWorkspaceId = $state<string | null>(null);
  // Draft values bound to the inputs; applied to `active*` on "Apply".
  let fromDraft = $state(toLocalInput(_weekAgo));
  let toDraft = $state(toLocalInput(_now));
  // Applied window that actually drives both queries (kept in lockstep).
  let activeFrom = $state(toLocalInput(_weekAgo));
  let activeTo = $state(toLocalInput(_now));
  let page = $state(0);

  let summary = $state<Summary | null>(null);
  let runs = $state<RunRow[]>([]);
  let total = $state(0);
  let loading = $state(false);
  let errorMessage = $state<string | null>(null);

  let detailOpen = $state(false);
  let detail = $state<RunDetail | null>(null);
  let detailLoadingFor = $state<string | null>(null);

  const totalPages = $derived(Math.max(1, Math.ceil(total / PAGE_SIZE)));
  const rangeInvalid = $derived(
    !!fromDraft && !!toDraft && new Date(fromDraft).getTime() > new Date(toDraft).getTime()
  );

  $effect(() => {
    if (workspaces.length > 0 && selectedWorkspaceId === null) {
      selectedWorkspaceId = workspaces[0].id;
    }
  });

  // Only the workspace selection drives this effect; range/page changes are
  // applied imperatively from the controls (wrapped in untrack so reads of
  // the window state here don't re-subscribe the effect).
  $effect(() => {
    const wsId = selectedWorkspaceId;
    if (!wsId) return;
    untrack(() => {
      page = 0;
      void reloadAll();
    });
  });

  function localToIso(v: string): string | null {
    if (!v) return null;
    const d = new Date(v);
    return Number.isNaN(d.getTime()) ? null : d.toISOString();
  }

  /** since/until shared by both queries — this is what keeps the summary and
   *  the turns list on the same window. */
  function rangeParams(): URLSearchParams {
    const p = new URLSearchParams();
    const since = localToIso(activeFrom);
    const until = localToIso(activeTo);
    if (since) p.set('since', since);
    if (until) p.set('until', until);
    return p;
  }

  async function loadSummary(workspaceId: string) {
    const resp = await fetch(
      `/api/optimizer/workspaces/${workspaceId}/observability/summary?${rangeParams().toString()}`
    );
    if (!resp.ok) {
      errorMessage = await readError(resp, 'Failed to load summary.');
      summary = null;
      return;
    }
    summary = (await resp.json()) as Summary;
  }

  async function loadRuns(workspaceId: string) {
    const p = rangeParams();
    p.set('limit', String(PAGE_SIZE));
    p.set('offset', String(page * PAGE_SIZE));
    const resp = await fetch(
      `/api/optimizer/workspaces/${workspaceId}/observability/runs?${p.toString()}`
    );
    if (!resp.ok) {
      errorMessage = await readError(resp, 'Failed to load runs.');
      runs = [];
      total = 0;
      return;
    }
    const body = (await resp.json()) as RunsPage;
    runs = body.items;
    total = body.total;
  }

  async function reloadAll() {
    const wsId = selectedWorkspaceId;
    if (!wsId) return;
    loading = true;
    errorMessage = null;
    try {
      await Promise.all([loadSummary(wsId), loadRuns(wsId)]);
    } catch (err) {
      errorMessage = `Failed to load observability: ${err instanceof Error ? err.message : String(err)}`;
    } finally {
      loading = false;
    }
  }

  async function reloadRuns() {
    const wsId = selectedWorkspaceId;
    if (!wsId) return;
    loading = true;
    errorMessage = null;
    try {
      await loadRuns(wsId);
    } catch (err) {
      errorMessage = `Failed to load turns: ${err instanceof Error ? err.message : String(err)}`;
    } finally {
      loading = false;
    }
  }

  function applyRange() {
    if (rangeInvalid) return;
    activeFrom = fromDraft;
    activeTo = toDraft;
    page = 0;
    void reloadAll();
  }

  function resetRange(range: 'week' | 'day' | null = 'week') {
    const now = new Date();
    const spanMs = range === 'day' ? 24 * 3600 * 1000 : 7 * 24 * 3600 * 1000;
    fromDraft = toLocalInput(new Date(now.getTime() - spanMs));
    toDraft = toLocalInput(now);
    applyRange();
  }

  function gotoPage(next: number) {
    if (next < 0 || next >= totalPages || next === page) return;
    page = next;
    void reloadRuns();
  }

  async function readError(resp: Response, fallback: string): Promise<string> {
    try {
      const body = await resp.json();
      if (body && typeof body === 'object' && 'detail' in body) {
        const d = (body as { detail: unknown }).detail;
        if (typeof d === 'string') return d;
      }
    } catch {
      // ignore
    }
    return `${fallback} (HTTP ${resp.status})`;
  }

  async function openRun(row: RunRow) {
    if (!selectedWorkspaceId || !row.mlflow_run_id) return;
    detailLoadingFor = row.mlflow_run_id;
    errorMessage = null;
    try {
      const resp = await fetch(
        `/api/optimizer/workspaces/${selectedWorkspaceId}/observability/runs/${row.mlflow_run_id}`
      );
      if (!resp.ok) {
        errorMessage = await readError(resp, 'Failed to load run detail.');
        return;
      }
      detail = (await resp.json()) as RunDetail;
      detailOpen = true;
    } catch (err) {
      errorMessage = `Failed to load run detail: ${err instanceof Error ? err.message : String(err)}`;
    } finally {
      detailLoadingFor = null;
    }
  }

  function closeDetail() {
    detailOpen = false;
    detail = null;
  }

  function fmtDate(iso: string | null | undefined): string {
    if (!iso) return '—';
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return iso;
    return d.toLocaleString();
  }

  function fmtSeconds(s: number | null | undefined): string {
    if (s === null || s === undefined) return '—';
    return `${s.toFixed(2)}s`;
  }

  function toolsLabel(t: unknown[] | null): string {
    if (!t || t.length === 0) return '—';
    return t.map((x) => (typeof x === 'string' ? x : JSON.stringify(x))).join(', ');
  }

</script>

<svelte:head>
  <title>Observability · Vantage Optimizer</title>
</svelte:head>

{#snippet thumbIcon(up: boolean)}
  <svg width="13" height="13" viewBox="0 0 24 24" fill="none" aria-hidden="true">
    {#if up}
      <path
        d="M7 10v12M15 5.88 14 10h5.83a2 2 0 0 1 1.92 2.56l-2.33 8A2 2 0 0 1 17.5 22H4a2 2 0 0 1-2-2v-8a2 2 0 0 1 2-2h2.76a2 2 0 0 0 1.79-1.11L12 2a3.13 3.13 0 0 1 3 3.88Z"
        stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"
      />
    {:else}
      <path
        d="M17 14V2M9 18.12 10 14H4.17a2 2 0 0 1-1.92-2.56l2.33-8A2 2 0 0 1 6.5 2H20a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2h-2.76a2 2 0 0 0-1.79 1.11L12 22a3.13 3.13 0 0 1-3-3.88Z"
        stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"
      />
    {/if}
  </svg>
{/snippet}

{#snippet ratingBadge(r: number | null)}
  {#if r === 1}
    <span class="rated good" title="Rated good">{@render thumbIcon(true)}</span>
  {:else if r === 0}
    <span class="rated bad" title="Rated bad">{@render thumbIcon(false)}</span>
  {:else}
    <span class="muted">—</span>
  {/if}
{/snippet}

<ConsoleShell {navitems} activeId="experiments-observability">
  <header class="page-header">
    <div class="page-header-text stack-2">
      <p class="eyebrow">Optimizer → Observability</p>
      <h1 class="page-title">Observability</h1>
      <p class="page-lead muted">
        Per-workspace aggregates from MLflow traces. Toggle observability on a
        workspace via the agent builder; turns logged after that point appear here.
      </p>
    </div>
  </header>

  <section class="stack-4">
    <div class="controls">
      <div class="ws-picker">
        <label class="field-label" for="ws-select">Workspace</label>
        <select
          id="ws-select"
          class="field"
          bind:value={selectedWorkspaceId}
          disabled={workspaces.length === 0}
        >
          {#each workspaces as ws (ws.id)}
            <option value={ws.id}>{ws.name}</option>
          {/each}
        </select>
      </div>

      <div class="range-field">
        <label class="field-label" for="from-input">From</label>
        <input id="from-input" class="field" type="datetime-local" bind:value={fromDraft} />
      </div>
      <div class="range-field">
        <label class="field-label" for="to-input">To</label>
        <input id="to-input" class="field" type="datetime-local" bind:value={toDraft} />
      </div>
      <div class="range-actions">
        <button
          class="primary-button accent"
          type="button"
          onclick={applyRange}
          disabled={loading || rangeInvalid}
        >Apply</button>
        <button class="ghost-button" type="button" onclick={() => resetRange('week')} disabled={loading}>
          Last 7 days
        </button>
        <button class="ghost-button" type="button" onclick={() => resetRange('day')} disabled={loading}>
          Last 24 hours
        </button>
      </div>
    </div>

    {#if rangeInvalid}
      <div class="banner error" role="alert">The “From” date must be before the “To” date.</div>
    {/if}

    {#if errorMessage}
      <div class="banner error" role="alert">{errorMessage}</div>
    {/if}

    {#if loading}
      <p class="muted">Loading…</p>
    {/if}

    {#if summary}
      <div class="summary-grid">
        <article class="summary-card">
          <p class="summary-label">Turns</p>
          <p class="summary-value">{summary.turns}</p>
          <p class="summary-sub muted">
            {summary.runs_with_mlflow} logged · {summary.runs_without_mlflow} untraced
          </p>
        </article>
        <article class="summary-card">
          <p class="summary-label">Tokens in</p>
          <p class="summary-value">{summary.tokens_in_total.toLocaleString()}</p>
        </article>
        <article class="summary-card">
          <p class="summary-label">Tokens out</p>
          <p class="summary-value">{summary.tokens_out_total.toLocaleString()}</p>
        </article>
        <article class="summary-card">
          <p class="summary-label">Rated</p>
          <p class="summary-value rated-row">
            <span class="rated good">{@render thumbIcon(true)}{summary.rated_good}</span>
            <span class="rated bad">{@render thumbIcon(false)}{summary.rated_bad}</span>
          </p>
        </article>
        <article class="summary-card">
          <p class="summary-label">Latency (p95)</p>
          <p class="summary-value">{fmtSeconds(summary.p95_elapsed_seconds)}</p>
          <p class="summary-sub muted">avg {fmtSeconds(summary.avg_elapsed_seconds)}</p>
        </article>
        <article class="summary-card">
          <p class="summary-label">Retrieval modes</p>
          <ul class="mode-list">
            {#each Object.entries(summary.retrieval_modes) as [mode, count] (mode)}
              <li><span class="muted">{mode}</span> × {count}</li>
            {/each}
          </ul>
        </article>
        <article class="summary-card">
          <p class="summary-label">Retrieval paths</p>
          <ul class="mode-list">
            {#each Object.entries(summary.retrieval_paths ?? {}) as [path, count] (path)}
              <li><span class="muted">{path}</span> × {count}</li>
            {/each}
          </ul>
        </article>
      </div>
    {/if}

    <div class="section-header">
      <p class="eyebrow">Turns</p>
      <span class="muted">
        {#if total > 0}
          {page * PAGE_SIZE + 1}–{Math.min((page + 1) * PAGE_SIZE, total)} of {total}
        {:else}
          0 in range
        {/if}
      </span>
    </div>

    <div class="table-wrap card runs-card">
      <table class="runs-table">
        <thead>
          <tr>
            <th>When</th>
            <th>Query</th>
            <th>Path</th>
            <th>Mode</th>
            <th>Tokens</th>
            <th>Latency</th>
            <th>Tools</th>
            <th>Rating</th>
            <th>MLflow</th>
          </tr>
        </thead>
        <tbody>
          {#each runs as r (r.thread_id + (r.mlflow_run_id ?? '') + r.created_at)}
            <tr>
              <td class="nowrap">{fmtDate(r.created_at)}</td>
              <td class="query-cell">{r.user_query}</td>
              <td>{r.retrieval_path ?? '—'}</td>
              <td>{r.retrieval_mode ?? '—'}</td>
              <td>{r.tokens_in} / {r.tokens_out}</td>
              <td>{fmtSeconds(r.elapsed_seconds)}</td>
              <td class="tools-cell">{toolsLabel(r.tool_calls)}</td>
              <td>{@render ratingBadge(r.user_rating)}</td>
              <td>
                {#if r.mlflow_run_id}
                  <button
                    class="link-button"
                    type="button"
                    disabled={detailLoadingFor === r.mlflow_run_id}
                    onclick={() => openRun(r)}
                  >Inspect</button>
                {:else}
                  <span class="muted">—</span>
                {/if}
              </td>
            </tr>
          {/each}
          {#if runs.length === 0 && !loading}
            <tr>
              <td colspan="9" class="empty-row muted">
                No turns in the selected range. Widen the date range, or enable
                observability in the agent builder and send a chat.
              </td>
            </tr>
          {/if}
        </tbody>
      </table>
    </div>

    {#if total > PAGE_SIZE}
      <div class="pager">
        <button
          class="ghost-button"
          type="button"
          onclick={() => gotoPage(page - 1)}
          disabled={loading || page <= 0}
        >← Prev</button>
        <span class="muted">Page {page + 1} of {totalPages}</span>
        <button
          class="ghost-button"
          type="button"
          onclick={() => gotoPage(page + 1)}
          disabled={loading || page >= totalPages - 1}
        >Next →</button>
      </div>
    {/if}
  </section>
</ConsoleShell>

{#if detailOpen && detail}
  {@const stats = detail.stats}
  {@const mlflow = detail.mlflow}
  <div
    class="modal-backdrop"
    role="presentation"
    onclick={closeDetail}
    onkeydown={(e) => {
      if (e.key === 'Escape') closeDetail();
    }}
  >
    <div
      class="modal"
      role="dialog"
      tabindex="-1"
      aria-modal="true"
      aria-label="Run detail"
      onclick={(e) => e.stopPropagation()}
      onkeydown={(e) => e.stopPropagation()}
    >
      <header class="modal-header">
        <h2>Run detail</h2>
        <button class="close" type="button" aria-label="Close" onclick={closeDetail}>×</button>
      </header>
      <div class="modal-body">
        <dl class="stats-grid">
          <dt>User query</dt>
          <dd><pre class="stats-pre">{stats.user_query}</pre></dd>
          <dt>Assistant answer</dt>
          <dd><pre class="stats-pre">{stats.assistant_answer}</pre></dd>
          <dt>Retrieval path</dt>
          <dd>{stats.retrieval_path ?? '—'}</dd>
          <dt>Retrieval mode</dt>
          <dd>{stats.retrieval_mode ?? '—'}</dd>
          <dt>Tool calls</dt>
          <dd>{toolsLabel(stats.tool_calls)}</dd>
          <dt>Tokens in / out</dt>
          <dd>{stats.tokens_in} / {stats.tokens_out}</dd>
          <dt>Rating</dt>
          <dd>{@render ratingBadge(stats.user_rating)}</dd>
          <dt>MLflow status</dt>
          <dd>{mlflow.status ?? '—'}</dd>
          <dt>Metrics</dt>
          <dd>
            {#if mlflow.metrics && Object.keys(mlflow.metrics).length > 0}
              <ul class="kv-list">
                {#each Object.entries(mlflow.metrics) as [k, v] (k)}
                  <li><span class="kv-k">{k}</span><span class="kv-v">{v}</span></li>
                {/each}
              </ul>
            {:else}<span class="muted">—</span>{/if}
          </dd>
          <dt>Tags</dt>
          <dd>
            {#if mlflow.tags && Object.keys(mlflow.tags).length > 0}
              <ul class="kv-list">
                {#each Object.entries(mlflow.tags) as [k, v] (k)}
                  <li><span class="kv-k">{k}</span><span class="kv-v">{v}</span></li>
                {/each}
              </ul>
            {:else}<span class="muted">—</span>{/if}
          </dd>
        </dl>
      </div>
      <footer class="modal-footer">
        <button class="ghost-button" type="button" onclick={closeDetail}>Close</button>
      </footer>
    </div>
  </div>
{/if}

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
  .controls {
    display: flex;
    flex-wrap: wrap;
    align-items: flex-end;
    gap: var(--space-3);
  }
  .ws-picker {
    display: grid;
    gap: 6px;
    min-width: 220px;
    flex: 1 1 220px;
    max-width: 360px;
  }
  .range-field {
    display: grid;
    gap: 6px;
  }
  .range-actions {
    display: flex;
    gap: var(--space-2);
  }
  .pager {
    display: flex;
    align-items: center;
    justify-content: flex-end;
    gap: var(--space-3);
    padding: var(--space-1) var(--space-1) 0;
  }
  .summary-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
    gap: var(--space-3);
  }
  .summary-card {
    padding: var(--space-3) var(--space-4);
    border: 1px solid var(--color-border);
    border-radius: var(--radius-md);
    background: var(--color-surface);
    display: grid;
    gap: 4px;
    box-shadow: var(--shadow-card);
  }
  .summary-label {
    margin: 0;
    font-size: 11px;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.06em;
    color: var(--color-text-secondary);
  }
  .summary-value {
    margin: 0;
    font-size: 22px;
    font-weight: 700;
    color: var(--color-text-primary);
  }
  .rated-row {
    display: flex;
    align-items: center;
    gap: var(--space-3);
  }
  .rated {
    display: inline-flex;
    align-items: center;
    gap: 4px;
  }
  .rated.good {
    color: var(--color-success);
  }
  .rated.bad {
    color: var(--color-danger);
  }
  .summary-sub {
    margin: 0;
    font-size: 12px;
  }
  .mode-list {
    list-style: none;
    margin: 0;
    padding: 0;
    font-size: 12px;
    display: grid;
    gap: 2px;
  }
  .section-header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 0 var(--space-1);
  }
  .table-wrap {
    overflow-x: auto;
  }
  .runs-table {
    width: 100%;
    border-collapse: collapse;
    font-size: 13px;
  }
  .runs-table thead th {
    padding: 8px 10px;
    background: var(--color-surface-alt);
    color: var(--color-text-secondary);
    font-size: 11px;
    font-weight: 600;
    letter-spacing: 0.06em;
    text-transform: uppercase;
    text-align: left;
    white-space: nowrap;
  }
  .runs-table tbody td {
    padding: 8px 10px;
    border-bottom: 1px solid var(--color-border);
    vertical-align: top;
  }
  .runs-table tbody tr:hover td {
    background: color-mix(in srgb, var(--color-accent) 5%, transparent);
  }
  .nowrap {
    white-space: nowrap;
  }
  .query-cell {
    max-width: 360px;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .tools-cell {
    max-width: 240px;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .empty-row {
    text-align: center;
    padding: var(--space-6);
  }
  .banner {
    padding: var(--space-3) var(--space-4);
    border-radius: var(--radius-md);
    font-weight: 500;
  }
  .banner.error {
    background: color-mix(in srgb, var(--color-danger) 10%, var(--color-surface));
    color: var(--color-danger);
  }
  .link-button {
    background: transparent;
    border: none;
    color: var(--color-accent);
    cursor: pointer;
    font: inherit;
    padding: 0;
    text-decoration: underline;
  }
  .link-button:disabled {
    opacity: 0.5;
    cursor: not-allowed;
  }

  /* Modal — mirrors playground stats modal */
  .modal-backdrop {
    position: fixed;
    inset: 0;
    background: rgba(15, 23, 42, 0.45);
    display: flex;
    align-items: center;
    justify-content: center;
    z-index: 50;
    padding: var(--space-6);
  }
  .modal {
    background: var(--color-surface);
    border: 1px solid var(--color-border);
    border-radius: var(--radius-md);
    width: min(720px, 100%);
    max-height: 80vh;
    overflow: hidden;
    display: flex;
    flex-direction: column;
  }
  .modal-header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: var(--space-3);
    border-bottom: 1px solid var(--color-border);
  }
  .modal-header h2 {
    margin: 0;
    font-size: 16px;
    font-weight: 700;
  }
  .close {
    border: none;
    background: transparent;
    font-size: 22px;
    line-height: 1;
    cursor: pointer;
    color: var(--color-text-secondary);
    padding: 4px 10px;
    border-radius: var(--radius-sm);
  }
  .modal-body {
    padding: var(--space-4) var(--space-6);
    overflow-y: auto;
  }
  .modal-footer {
    display: flex;
    justify-content: flex-end;
    padding: var(--space-3) var(--space-6);
    border-top: 1px solid var(--color-border);
  }
  .stats-grid {
    display: grid;
    grid-template-columns: max-content minmax(0, 1fr);
    column-gap: var(--space-4);
    row-gap: var(--space-2);
    margin: 0;
  }
  .stats-grid dt {
    font-size: 12px;
    font-weight: 600;
    color: var(--color-text-secondary);
    text-transform: uppercase;
    letter-spacing: 0.04em;
    align-self: start;
    padding-top: 2px;
  }
  .stats-grid dd {
    margin: 0;
    min-width: 0;
    font-size: 13px;
    color: var(--color-text-primary);
    word-break: break-word;
  }
  .stats-pre {
    margin: 0;
    padding: var(--space-2) var(--space-3);
    background: var(--color-surface-alt);
    border-radius: var(--radius-sm);
    font: inherit;
    font-size: 12px;
    white-space: pre-wrap;
    word-break: break-word;
    max-height: 180px;
    overflow-y: auto;
  }
  .kv-list {
    margin: 0;
    padding: 0;
    list-style: none;
    display: grid;
    gap: 4px;
  }
  .kv-list li {
    display: flex;
    gap: var(--space-3);
    font-family: var(--font-mono);
    font-size: 12px;
  }
  .kv-k {
    color: var(--color-text-secondary);
  }
  .ghost-button {
    border: 1px solid var(--color-border);
    background: transparent;
    color: var(--color-text-primary);
    padding: 6px 12px;
    border-radius: var(--radius-sm);
    cursor: pointer;
    font: inherit;
  }
  .ghost-button:hover {
    background: var(--color-surface-hover);
  }
</style>
