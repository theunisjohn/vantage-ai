<script lang="ts">
  import { onMount } from 'svelte';
  import ConsoleShell from '$lib/components/console/ConsoleShell.svelte';
  import type { PageData } from './$types';

  let { data }: { data: PageData } = $props();

  const role = $derived(data.role);
  const navitems = $derived(role?.navitems ?? []);

  type LogRow = {
    id: string;
    source: string;
    level: string;
    message: string;
    created_at: string;
  };

  const PAGE_SIZE = 50;
  const LEVELS = ['info', 'warning', 'error'] as const;

  let rows = $state<LogRow[]>([]);
  let total = $state(0);
  let page = $state(1);
  let loading = $state(false);
  let error = $state<string | null>(null);

  // Filters
  let level = $state('');
  let search = $state('');
  let dateFrom = $state('');
  let dateTo = $state('');

  const totalPages = $derived(Math.max(1, Math.ceil(total / PAGE_SIZE)));

  async function load() {
    loading = true;
    error = null;
    try {
      const params = new URLSearchParams({ page: String(page), page_size: String(PAGE_SIZE) });
      if (level) params.set('level', level);
      if (search.trim()) params.set('search', search.trim());
      // Date inputs are local days; send inclusive UTC bounds for the range.
      if (dateFrom) params.set('created_from', new Date(`${dateFrom}T00:00:00`).toISOString());
      if (dateTo) params.set('created_to', new Date(`${dateTo}T23:59:59.999`).toISOString());

      const resp = await fetch(`/api/system/logs?${params.toString()}`);
      if (!resp.ok) {
        error = `Could not load logs (status ${resp.status}).`;
        return;
      }
      const body = (await resp.json()) as { items: LogRow[]; total: number };
      rows = body.items;
      total = body.total;
    } catch (err) {
      error = `Could not load logs: ${err instanceof Error ? err.message : String(err)}`;
    } finally {
      loading = false;
    }
  }

  onMount(() => {
    void load();
  });

  /** Filter changes reset to page 1; the search box is debounced. */
  function applyFilters() {
    page = 1;
    void load();
  }

  let searchTimer: ReturnType<typeof setTimeout> | undefined;
  function onSearchInput() {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(applyFilters, 350);
  }

  function clearFilters() {
    level = '';
    search = '';
    dateFrom = '';
    dateTo = '';
    applyFilters();
  }

  function goTo(next: number) {
    if (next < 1 || next > totalPages || next === page) return;
    page = next;
    void load();
  }

  function fmtTime(iso: string): string {
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return iso;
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
</script>

<svelte:head>
  <title>Logging · Vantage</title>
</svelte:head>

<ConsoleShell {navitems} activeId="logs">
  <header class="page-header">
    <p class="eyebrow">Config &amp; Settings → Logging</p>
    <h1 class="page-title">Logging</h1>
    <p class="page-lead muted">Application log — rows from runtime.app_log, newest first.</p>
  </header>

  <div class="canvas-divider"></div>

  <section class="stack-4">
    <div class="filters card">
      <label class="filter-block">
        <span class="field-label">Level</span>
        <select
          class="field"
          bind:value={level}
          onchange={applyFilters}
          disabled={loading}
        >
          <option value="">All levels</option>
          {#each LEVELS as l (l)}
            <option value={l}>{l}</option>
          {/each}
        </select>
      </label>

      <label class="filter-block grow">
        <span class="field-label">Message</span>
        <input
          class="field"
          type="search"
          placeholder="Search message text…"
          bind:value={search}
          oninput={onSearchInput}
        />
      </label>

      <label class="filter-block">
        <span class="field-label">From</span>
        <input class="field" type="date" bind:value={dateFrom} onchange={applyFilters} />
      </label>

      <label class="filter-block">
        <span class="field-label">To</span>
        <input class="field" type="date" bind:value={dateTo} onchange={applyFilters} />
      </label>

      <button class="ghost-button clear-btn" type="button" onclick={clearFilters} disabled={loading}>
        Clear
      </button>
    </div>

    {#if error}
      <div class="banner error" role="alert">{error}</div>
    {/if}

    <div class="table-wrap card">
      <table class="log-table">
        <thead>
          <tr>
            <th>Created</th>
            <th>Level</th>
            <th>Source</th>
            <th>Message</th>
          </tr>
        </thead>
        <tbody>
          {#if rows.length === 0}
            <tr>
              <td colspan="4" class="empty-cell">
                {loading ? 'Loading…' : 'No log entries match the current filters.'}
              </td>
            </tr>
          {:else}
            {#each rows as row (row.id)}
              <tr>
                <td class="cell-time">{fmtTime(row.created_at)}</td>
                <td><span class={`chip level-${row.level.toLowerCase()}`}>{row.level}</span></td>
                <td class="cell-source">{row.source}</td>
                <td class="cell-message">{row.message}</td>
              </tr>
            {/each}
          {/if}
        </tbody>
      </table>
    </div>

    <div class="pager">
      <span class="muted">
        {total} row{total === 1 ? '' : 's'} · page {page} of {totalPages}
      </span>
      <div class="pager-buttons">
        <button class="ghost-button" type="button" disabled={loading || page <= 1} onclick={() => goTo(page - 1)}>
          ← Previous
        </button>
        <button
          class="ghost-button"
          type="button"
          disabled={loading || page >= totalPages}
          onclick={() => goTo(page + 1)}
        >
          Next →
        </button>
      </div>
    </div>
  </section>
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

  .filters {
    display: flex;
    flex-wrap: wrap;
    align-items: flex-end;
    gap: var(--space-4);
    padding: var(--space-4) var(--space-5);
  }

  .filter-block {
    display: grid;
    gap: var(--space-2);
    min-width: 140px;
  }

  .filter-block.grow {
    flex: 1 1 220px;
  }

  .field-label {
    font-size: 12px;
    font-weight: 600;
    color: var(--color-text-secondary);
  }

  .clear-btn {
    margin-left: auto;
  }

  .banner.error {
    padding: var(--space-3) var(--space-4);
    border-radius: var(--radius-md);
    background: color-mix(in srgb, var(--color-danger) 10%, transparent);
    color: var(--color-danger);
    font-weight: 500;
  }

  .table-wrap {
    overflow: auto;
  }

  .log-table {
    width: 100%;
    min-width: 760px;
    border-collapse: collapse;
    font-size: 13px;
  }

  .log-table thead th {
    padding: 12px 16px;
    background: var(--color-surface-alt);
    color: var(--color-text-secondary);
    font-size: var(--text-caption-size);
    font-weight: 600;
    letter-spacing: 0.06em;
    text-align: left;
    text-transform: uppercase;
    position: sticky;
    top: 0;
  }

  .log-table thead th:nth-child(1) {
    width: 170px;
  }
  .log-table thead th:nth-child(2) {
    width: 90px;
  }
  .log-table thead th:nth-child(3) {
    width: 180px;
  }

  .log-table tbody td {
    padding: 10px 16px;
    border-bottom: 1px solid var(--color-border);
    vertical-align: top;
  }

  .log-table tbody tr:last-child td {
    border-bottom: none;
  }

  .empty-cell {
    text-align: center;
    color: var(--color-text-secondary);
    padding: var(--space-8) 16px;
  }

  .cell-time {
    white-space: nowrap;
    color: var(--color-text-secondary);
    font-variant-numeric: tabular-nums;
  }

  .cell-source {
    font-family: var(--font-mono);
    font-size: 12px;
    overflow-wrap: anywhere;
  }

  .cell-message {
    overflow-wrap: anywhere;
  }

  .chip {
    display: inline-flex;
    align-items: center;
    padding: 2px 10px;
    border-radius: var(--radius-pill);
    font-size: 11px;
    font-weight: 600;
    line-height: 1.4;
    text-transform: lowercase;
  }

  .level-info {
    background: color-mix(in srgb, var(--color-accent) 14%, transparent);
    color: var(--color-accent);
  }

  .level-warning {
    background: color-mix(in srgb, var(--color-warning) 18%, transparent);
    color: var(--color-warning);
  }

  .level-error {
    background: color-mix(in srgb, var(--color-danger) 14%, transparent);
    color: var(--color-danger);
  }

  .pager {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: var(--space-3);
  }

  .pager-buttons {
    display: flex;
    gap: var(--space-2);
  }
</style>
