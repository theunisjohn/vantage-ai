<script lang="ts">
  import { onMount } from 'svelte';
  import ConsoleShell from '$lib/components/console/ConsoleShell.svelte';
  import type { PageData } from './$types';

  let { data }: { data: PageData } = $props();

  const role = $derived(data.role);
  const navitems = $derived(role?.navitems ?? []);
  const agents = $derived(data.agents ?? []);

  // ---- Tabs ------------------------------------------------------------------
  type Tab = 'smtp' | 'notifications' | 'demo';
  const TABS: { key: Tab; label: string }[] = [
    { key: 'smtp', label: 'SMTP settings' },
    { key: 'notifications', label: 'Notification settings' }
    //{ key: 'demo', label: 'Demo data' }
  ];
  let activeTab = $state<Tab>('smtp');

  async function readDetail(resp: Response, fallback: string): Promise<string> {
    try {
      const body = (await resp.json()) as { detail?: string };
      if (typeof body.detail === 'string') return body.detail;
    } catch {
      // ignore
    }
    return `${fallback} (status ${resp.status})`;
  }

  // ---- SMTP settings -----------------------------------------------------------
  type SmtpSettings = {
    host: string;
    port: number;
    username: string;
    use_tls: boolean;
    from_address: string;
    has_password: boolean;
  };

  let host = $state('');
  let port = $state(587);
  let username = $state('');
  let password = $state('');
  let useTls = $state(true);
  let fromAddress = $state('');
  let hasPassword = $state(false);

  let smtpLoading = $state(true);
  let smtpSaving = $state(false);
  let smtpError = $state<string | null>(null);
  let smtpSaved = $state(false);

  function applySmtp(s: SmtpSettings) {
    host = s.host;
    port = s.port;
    username = s.username;
    useTls = s.use_tls;
    fromAddress = s.from_address;
    hasPassword = s.has_password;
  }

  async function loadSmtp() {
    try {
      const resp = await fetch('/api/system/smtp');
      if (!resp.ok) {
        smtpError = await readDetail(resp, 'Could not load SMTP settings.');
        return;
      }
      applySmtp((await resp.json()) as SmtpSettings);
    } catch (err) {
      smtpError = `Could not load SMTP settings: ${err instanceof Error ? err.message : String(err)}`;
    } finally {
      smtpLoading = false;
    }
  }

  async function saveSmtp(event: SubmitEvent) {
    event.preventDefault();
    smtpSaving = true;
    smtpError = null;
    smtpSaved = false;
    try {
      const resp = await fetch('/api/system/smtp', {
        method: 'PUT',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({
          host,
          port,
          username,
          // Empty = keep the stored password.
          password: password || null,
          use_tls: useTls,
          from_address: fromAddress
        })
      });
      if (!resp.ok) {
        smtpError = await readDetail(resp, 'Could not save SMTP settings.');
        return;
      }
      applySmtp((await resp.json()) as SmtpSettings);
      password = '';
      smtpSaved = true;
      setTimeout(() => (smtpSaved = false), 2500);
    } catch (err) {
      smtpError = `Could not save SMTP settings: ${err instanceof Error ? err.message : String(err)}`;
    } finally {
      smtpSaving = false;
    }
  }

  // ---- Notification settings -----------------------------------------------------
  type AgentThreshold = {
    workspace_id: string;
    max_tokens_in: number | null;
    max_tokens_out: number | null;
    avg_latency_ms: number | null;
  };
  type NotificationInterval = 'day' | 'week' | 'month';
  type NotificationSettings = {
    receivers: string[];
    interval: NotificationInterval;
    thresholds: AgentThreshold[];
  };
  type MatrixCell = { tokensIn: string; tokensOut: string; latency: string };

  const INTERVALS: { key: NotificationInterval; label: string }[] = [
    { key: 'day', label: 'Day' },
    { key: 'week', label: 'Week' },
    { key: 'month', label: 'Month' }
  ];

  let receivers = $state<string[]>([]);
  let receiverDraft = $state('');
  let interval = $state<NotificationInterval>('day');
  /** Editable matrix keyed by workspace id; '' = not monitored. Seeded from
   *  the server-loaded agent list so every row binds safely before the
   *  stored settings arrive. */
  // svelte-ignore state_referenced_locally
  let matrix = $state<Record<string, MatrixCell>>(
    Object.fromEntries(
      (data.agents ?? []).map((a) => [a.id, { tokensIn: '', tokensOut: '', latency: '' }])
    )
  );

  let notifLoading = $state(true);
  let notifSaving = $state(false);
  let notifError = $state<string | null>(null);
  let notifSaved = $state(false);

  function emptyMatrix(): Record<string, MatrixCell> {
    const out: Record<string, MatrixCell> = {};
    for (const agent of agents) out[agent.id] = { tokensIn: '', tokensOut: '', latency: '' };
    return out;
  }

  function applyNotifications(s: NotificationSettings) {
    receivers = s.receivers;
    interval = s.interval ?? 'day';
    const next = emptyMatrix();
    for (const t of s.thresholds) {
      next[t.workspace_id] = {
        tokensIn: t.max_tokens_in != null ? String(t.max_tokens_in) : '',
        tokensOut: t.max_tokens_out != null ? String(t.max_tokens_out) : '',
        latency: t.avg_latency_ms != null ? String(t.avg_latency_ms) : ''
      };
    }
    matrix = next;
  }

  async function loadNotifications() {
    try {
      const resp = await fetch('/api/system/notifications');
      if (!resp.ok) {
        notifError = await readDetail(resp, 'Could not load notification settings.');
        return;
      }
      applyNotifications((await resp.json()) as NotificationSettings);
    } catch (err) {
      notifError = `Could not load notification settings: ${err instanceof Error ? err.message : String(err)}`;
    } finally {
      notifLoading = false;
    }
  }

  function addReceiver() {
    const email = receiverDraft.trim().toLowerCase();
    if (!email) return;
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) {
      notifError = `'${email}' is not a valid email address.`;
      return;
    }
    notifError = null;
    if (!receivers.includes(email)) receivers = [...receivers, email];
    receiverDraft = '';
  }

  function removeReceiver(email: string) {
    receivers = receivers.filter((r) => r !== email);
  }

  function parsedThreshold(raw: string): number | null {
    const n = Number.parseInt(raw, 10);
    return Number.isFinite(n) && n > 0 ? n : null;
  }

  async function saveNotifications(event: SubmitEvent) {
    event.preventDefault();
    notifSaving = true;
    notifError = null;
    notifSaved = false;
    try {
      const thresholds: AgentThreshold[] = [];
      for (const agent of agents) {
        const cell = matrix[agent.id];
        if (!cell) continue;
        const tokensIn = parsedThreshold(cell.tokensIn);
        const tokensOut = parsedThreshold(cell.tokensOut);
        const latency = parsedThreshold(cell.latency);
        if (tokensIn != null || tokensOut != null || latency != null) {
          thresholds.push({
            workspace_id: agent.id,
            max_tokens_in: tokensIn,
            max_tokens_out: tokensOut,
            avg_latency_ms: latency
          });
        }
      }
      const resp = await fetch('/api/system/notifications', {
        method: 'PUT',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({ receivers, interval, thresholds })
      });
      if (!resp.ok) {
        notifError = await readDetail(resp, 'Could not save notification settings.');
        return;
      }
      applyNotifications((await resp.json()) as NotificationSettings);
      notifSaved = true;
      setTimeout(() => (notifSaved = false), 2500);
    } catch (err) {
      notifError = `Could not save notification settings: ${err instanceof Error ? err.message : String(err)}`;
    } finally {
      notifSaving = false;
    }
  }

  onMount(() => {
    void loadSmtp();
    void loadNotifications();
  });
</script>

<svelte:head>
  <title>Settings · Vantage</title>
</svelte:head>

<ConsoleShell {navitems} activeId="settings">
  <header class="page-header">
    <p class="eyebrow">Config &amp; Settings → Settings</p>
    <h1 class="page-title">Settings</h1>
    <p class="page-lead muted">Application configuration for the enterprise console.</p>
  </header>

  <div class="canvas-divider"></div>

  <div class="tab-bar" role="tablist" aria-label="Settings sections">
    {#each TABS as tab (tab.key)}
      <button
        class="tab"
        class:active={activeTab === tab.key}
        type="button"
        role="tab"
        aria-selected={activeTab === tab.key}
        onclick={() => (activeTab = tab.key)}
      >
        {tab.label}
      </button>
    {/each}
  </div>

  {#if activeTab === 'smtp'}
    <!-- 1 · SMTP ------------------------------------------------------------- -->
    <form class="card settings-card" onsubmit={saveSmtp}>
      <h2 class="card-title">SMTP server</h2>
      <p class="muted card-note">
        Used for outbound mail: user invites and alert notifications.
      </p>

      {#if smtpError}
        <div class="banner error" role="alert">{smtpError}</div>
      {/if}
      {#if smtpSaved}
        <div class="banner success" role="status">SMTP settings saved.</div>
      {/if}

      <div class="form-grid">
        <label class="field-block span-2">
          <span class="field-label">Server host</span>
          <input
            class="field"
            type="text"
            placeholder="smtp.example.com"
            bind:value={host}
            disabled={smtpLoading || smtpSaving}
          />
        </label>

        <label class="field-block">
          <span class="field-label">Port</span>
          <input
            class="field"
            type="number"
            min="1"
            max="65535"
            bind:value={port}
            disabled={smtpLoading || smtpSaving}
          />
        </label>

        <label class="checkbox-row">
          <input type="checkbox" bind:checked={useTls} disabled={smtpLoading || smtpSaving} />
          <span>Use TLS</span>
        </label>

        <label class="field-block">
          <span class="field-label">Username</span>
          <input
            class="field"
            type="text"
            autocomplete="off"
            placeholder="mailer@example.com"
            bind:value={username}
            disabled={smtpLoading || smtpSaving}
          />
        </label>

        <label class="field-block">
          <span class="field-label">Password</span>
          <input
            class="field"
            type="password"
            autocomplete="new-password"
            placeholder={hasPassword ? '•••••••• (leave blank to keep)' : 'Not set'}
            bind:value={password}
            disabled={smtpLoading || smtpSaving}
          />
        </label>

        <label class="field-block span-2">
          <span class="field-label">From address</span>
          <input
            class="field"
            type="text"
            placeholder="Vantage <no-reply@example.com>"
            bind:value={fromAddress}
            disabled={smtpLoading || smtpSaving}
          />
        </label>
      </div>

      <div class="actions">
        <button class="primary-button accent" type="submit" disabled={smtpLoading || smtpSaving}>
          {smtpSaving ? 'Saving…' : 'Save SMTP settings'}
        </button>
      </div>
    </form>
  {:else if activeTab === 'notifications'}
    <!-- 2 · Notifications ------------------------------------------------------ -->
    <form class="card settings-card wide" onsubmit={saveNotifications}>
      <h2 class="card-title">Alert notifications</h2>
      <p class="muted card-note">
        These settings are the master for all system messaging. When an agent exceeds a
        threshold (measured over the current day/week/month, checked every 5 minutes) or a
        pipeline run fails, a system message appears in the bell drawer (for admins and the
        receivers below) and is emailed to the receivers via the SMTP settings. Each event
        is notified once; a breached metric only re-notifies when the next period still
        exceeds its threshold. No receivers means messaging is off.
      </p>

      {#if notifError}
        <div class="banner error" role="alert">{notifError}</div>
      {/if}
      {#if notifSaved}
        <div class="banner success" role="status">Notification settings saved.</div>
      {/if}

      <div class="stack-3">
        <h3 class="section-title">Receivers</h3>
        {#if receivers.length > 0}
          <div class="receiver-row">
            {#each receivers as email (email)}
              <span class="receiver-chip">
                {email}
                <button
                  type="button"
                  class="receiver-remove"
                  aria-label="Remove {email}"
                  onclick={() => removeReceiver(email)}
                >×</button>
              </span>
            {/each}
          </div>
        {:else}
          <p class="muted small-note">No receivers configured — alerting is off.</p>
        {/if}
        <div class="receiver-add">
          <input
            class="field"
            type="email"
            placeholder="ops@example.com"
            bind:value={receiverDraft}
            disabled={notifLoading || notifSaving}
            onkeydown={(e) => {
              if (e.key === 'Enter') {
                e.preventDefault();
                addReceiver();
              }
            }}
          />
          <button class="ghost-button" type="button" onclick={addReceiver} disabled={notifLoading || notifSaving}>
            Add receiver
          </button>
        </div>
      </div>

      <div class="stack-3">
        <h3 class="section-title">Measurement interval</h3>
        <label class="field-block interval-block">
          <span class="field-label">Thresholds are calculated over the current</span>
          <select class="field interval-select" bind:value={interval} disabled={notifLoading || notifSaving}>
            {#each INTERVALS as opt (opt.key)}
              <option value={opt.key}>{opt.label}</option>
            {/each}
          </select>
        </label>
      </div>

      <div class="stack-3">
        <h3 class="section-title">Per-agent thresholds</h3>
        {#if agents.length === 0}
          <p class="muted small-note">No agents (workspaces) exist yet.</p>
        {:else}
          <div class="table-wrap">
            <table class="matrix-table">
              <thead>
                <tr>
                  <th>Agent</th>
                  <th>Max tokens in</th>
                  <th>Max tokens out</th>
                  <th>Avg latency (ms)</th>
                </tr>
              </thead>
              <tbody>
                {#each agents as agent (agent.id)}
                  <tr>
                    <td class="cell-agent">{agent.name}</td>
                    <td>
                      <input
                        class="field cell-input"
                        type="number"
                        min="1"
                        placeholder="off"
                        bind:value={matrix[agent.id].tokensIn}
                        disabled={notifLoading || notifSaving}
                      />
                    </td>
                    <td>
                      <input
                        class="field cell-input"
                        type="number"
                        min="1"
                        placeholder="off"
                        bind:value={matrix[agent.id].tokensOut}
                        disabled={notifLoading || notifSaving}
                      />
                    </td>
                    <td>
                      <input
                        class="field cell-input"
                        type="number"
                        min="1"
                        placeholder="off"
                        bind:value={matrix[agent.id].latency}
                        disabled={notifLoading || notifSaving}
                      />
                    </td>
                  </tr>
                {/each}
              </tbody>
            </table>
          </div>
          <p class="muted small-note">
            Max tokens in/out compare against the largest single turn in the interval;
            leave a cell blank to skip that metric. Failed-pipeline messages are always
            sent while receivers are configured.
          </p>
        {/if}
      </div>

      <div class="actions">
        <button class="primary-button accent" type="submit" disabled={notifLoading || notifSaving}>
          {notifSaving ? 'Saving…' : 'Save notification settings'}
        </button>
      </div>
    </form>
  {:else}
    <!-- 3 · Demo data ---------------------------------------------------------- -->
    <div class="card settings-card">
      <h2 class="card-title">Sample content</h2>
      <p class="muted card-note">
        Load a demo workspace with sample documents, agents, and chat history to
        explore Vantage — or remove it again. Coming soon.
      </p>
      <div class="demo-actions">
        <button class="ghost-button" type="button" disabled title="Coming soon">
          Load demo data
        </button>
        <button class="ghost-button danger" type="button" disabled title="Coming soon">
          Remove demo data
        </button>
      </div>
    </div>
  {/if}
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
    margin: var(--space-6) 0 var(--space-6);
    background: var(--color-border);
  }

  /* ---- Tabs ---------------------------------------------------------------- */
  .tab-bar {
    display: flex;
    gap: var(--space-2);
    margin-bottom: var(--space-6);
    border-bottom: 1px solid var(--color-border);
  }

  .tab {
    padding: 10px 16px;
    border: none;
    border-bottom: 2px solid transparent;
    background: transparent;
    color: var(--color-text-secondary);
    font: inherit;
    font-size: 13px;
    font-weight: 600;
    cursor: pointer;
  }

  .tab:hover {
    color: var(--color-text-primary);
  }

  .tab.active {
    color: var(--color-accent);
    border-bottom-color: var(--color-accent);
  }

  /* ---- Cards ---------------------------------------------------------------- */
  .settings-card {
    display: grid;
    gap: var(--space-5);
    padding: var(--space-6);
    max-width: 720px;
  }

  .settings-card.wide {
    max-width: 860px;
  }

  .card-title {
    margin: 0;
    font-size: 15px;
    font-weight: 700;
  }

  .card-note {
    margin: 0;
    font-size: 13px;
  }

  .section-title {
    margin: 0;
    font-size: 13px;
    font-weight: 700;
    letter-spacing: 0.04em;
    text-transform: uppercase;
    color: var(--color-text-secondary);
    padding-top: var(--space-4);
  }

  .form-grid {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: var(--space-4);
  }

  .span-2 {
    grid-column: 1 / -1;
  }

  .field-block {
    display: grid;
    gap: var(--space-2);
  }

  .field-label {
    font-size: 13px;
    font-weight: 600;
  }

  .checkbox-row {
    display: inline-flex;
    align-items: center;
    gap: var(--space-2);
    min-height: 44px;
    padding: 0 14px;
    border: 1px solid var(--color-border);
    border-radius: var(--radius-md);
    cursor: pointer;
    align-self: end;
  }

  .actions {
    display: flex;
    justify-content: flex-end;
  }

  .banner {
    padding: var(--space-3) var(--space-4);
    border-radius: var(--radius-md);
    font-weight: 500;
  }

  .banner.error {
    background: color-mix(in srgb, var(--color-danger) 10%, transparent);
    color: var(--color-danger);
  }

  .banner.success {
    background: color-mix(in srgb, var(--color-success) 12%, transparent);
    color: var(--color-text-primary);
  }

  /* ---- Receivers -------------------------------------------------------------- */
  .receiver-row {
    display: flex;
    flex-wrap: wrap;
    gap: var(--space-2);
  }

  .receiver-chip {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    padding: 5px 8px 5px 12px;
    border-radius: var(--radius-pill);
    background: color-mix(in srgb, var(--color-accent) 12%, transparent);
    color: var(--color-accent);
    font-size: 12px;
    font-weight: 600;
  }

  .receiver-remove {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 16px;
    height: 16px;
    border: none;
    border-radius: 999px;
    background: transparent;
    color: inherit;
    font-size: 13px;
    line-height: 1;
    cursor: pointer;
  }

  .receiver-remove:hover {
    background: color-mix(in srgb, var(--color-danger) 15%, transparent);
    color: var(--color-danger);
  }

  .receiver-add {
    display: flex;
    gap: var(--space-2);
    max-width: 420px;
  }

  .interval-block {
    max-width: 420px;
  }

  .interval-select {
    width: 160px;
  }

  .small-note {
    margin: 0;
    font-size: 12px;
  }

  /* ---- Threshold matrix ---------------------------------------------------------- */
  .table-wrap {
    overflow: auto;
    border: 1px solid var(--color-border);
    border-radius: var(--radius-md);
  }

  .matrix-table {
    width: 100%;
    border-collapse: collapse;
    font-size: 13px;
  }

  .matrix-table thead th {
    padding: 10px 14px;
    background: var(--color-surface-alt);
    color: var(--color-text-secondary);
    font-size: var(--text-caption-size);
    font-weight: 600;
    letter-spacing: 0.06em;
    text-align: left;
    text-transform: uppercase;
  }

  .matrix-table tbody td {
    padding: 8px 14px;
    border-top: 1px solid var(--color-border);
    vertical-align: middle;
  }

  .cell-agent {
    font-weight: 600;
  }

  .cell-input {
    width: 140px;
  }

  .demo-actions {
    display: flex;
    gap: var(--space-3);
  }

  .ghost-button.danger {
    color: var(--color-danger);
    border-color: color-mix(in srgb, var(--color-danger) 40%, transparent);
  }

  @media (max-width: 720px) {
    .form-grid {
      grid-template-columns: 1fr;
    }
  }
</style>
