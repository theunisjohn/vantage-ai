<script lang="ts">
  import { renderMarkdown } from '$lib/markdown';
  import { Artifacts } from '$lib/components/consumer/artifacts.svelte';
  import ArtifactsGrid from '$lib/components/consumer/ArtifactsGrid.svelte';
  import {
    ATTACHMENT_ACCEPT,
    formatBytes,
    parseUserContent,
    relativeTime,
    type ConsumerChat
  } from '$lib/components/consumer/chat.svelte';
  import {
    CONSUMER_STYLES,
    CONSUMER_STYLE_META,
    signOut,
    type ConsumerStyle
  } from '$lib/components/consumer/style';
  import ProfileForm from '$lib/components/consumer/ProfileForm.svelte';
  import { TOY_TOOLS, ToyBox } from '$lib/components/consumer/toybox.svelte';
  import ToyBoxPanel from '$lib/components/consumer/ToyBoxPanel.svelte';
  import type { CurrentUser } from '$lib/types/user';

  type Props = {
    chat: ConsumerChat;
    user: CurrentUser | null;
    loadError: string | null;
    style: ConsumerStyle;
    onStyleChange: (style: ConsumerStyle) => void;
  };

  let { chat, user, loadError, style, onStyleChange }: Props = $props();

  // Shared toy-box state machine; this shell only renders its launcher and
  // the themed panel. Chat is fixed for the shell's lifetime.
  // Artifact grid state; the toy box and chat refresh it when new files land.
  const artifacts = new Artifacts();
  // svelte-ignore state_referenced_locally
  const toybox = new ToyBox(chat, artifacts);
  // svelte-ignore state_referenced_locally
  chat.onArtifactsChanged = () => void artifacts.refresh();

  const handle = $derived(
    (user?.email?.split('@')[0] ?? 'operator').toLowerCase().replace(/[^a-z0-9._-]/g, '')
  );

  let meOpen = $state(false);
  /** The account panel doubles as a small profile editor. */
  let meView = $state<'settings' | 'profile'>('settings');
  let signingOut = $state(false);

  async function handleSignOut() {
    signingOut = true;
    await signOut();
  }

  // Live clock for the status bar.
  let clock = $state('');
  $effect(() => {
    const fmt = () =>
      (clock = new Date().toLocaleTimeString(undefined, { hour12: false }));
    fmt();
    const id = setInterval(fmt, 1000);
    return () => clearInterval(id);
  });

  /** Three-letter module keys for the toy-box tools, HUD-style. */
  const toolKeys: Record<string, string> = {
    humanizer: 'HUM',
    visualizer: 'VIZ',
    summarizer: 'SUM',
    formatter: 'FMT'
  };

  function pad(n: number): string {
    return String(n).padStart(2, '0');
  }

  let fileInput: HTMLInputElement | undefined = $state();

  function onFilesPicked(event: Event) {
    const input = event.currentTarget as HTMLInputElement;
    void chat.addFiles(input.files);
    input.value = '';
  }
</script>

<svelte:window
  onkeydown={(e) => {
    if (e.key === 'Escape') meOpen = false;
  }}
/>

<div class="term">
  <!-- Status bar ------------------------------------------------------------ -->
  <header class="statusbar">
    <div class="status-left">
      <span class="wordmark">VANTAGE<span class="wordmark-dim">::OPS</span></span>
      <span class="status-sep" aria-hidden="true">│</span>
      <span class="status-item">
        <span class="led" class:led-ok={!loadError && !chat.errorMessage} class:led-err={!!(loadError || chat.errorMessage)}></span>
        {loadError || chat.errorMessage ? 'DEGRADED' : 'ONLINE'}
      </span>
      <span class="status-sep" aria-hidden="true">│</span>
      <span class="status-item">agents:{pad(chat.workspaces.length)}</span>
      <span class="status-item">sessions:{pad(chat.threads.length)}</span>
    </div>
    <div class="status-right">
      <span class="status-item clock">{clock}</span>
      <span class="status-sep" aria-hidden="true">│</span>
      <button
        class="me-toggle"
        type="button"
        aria-haspopup="dialog"
        aria-expanded={meOpen}
        onclick={() => {
          meOpen = !meOpen;
          meView = 'settings';
        }}
      >
        {handle}@vantage <span class="me-caret" aria-hidden="true">▾</span>
      </button>
    </div>
  </header>

  <!-- /me panel -------------------------------------------------------------- -->
  {#if meOpen}
    <div
      class="me-scrim"
      role="presentation"
      onclick={() => (meOpen = false)}
      onkeydown={(e) => {
        if (e.key === 'Escape') meOpen = false;
      }}
    ></div>
    <div class="me-panel" role="dialog" aria-label="Account menu">
      <button
        class="me-profile"
        class:on={meView === 'profile'}
        type="button"
        aria-label={meView === 'profile' ? 'Back to settings' : 'Edit profile'}
        aria-pressed={meView === 'profile'}
        onclick={() => (meView = meView === 'profile' ? 'settings' : 'profile')}
      >
        <svg width="13" height="13" viewBox="0 0 24 24" fill="none" aria-hidden="true">
          <circle cx="12" cy="8" r="3.2" stroke="currentColor" stroke-width="2" />
          <path d="M5 20a7 7 0 0 1 14 0" stroke="currentColor" stroke-width="2" stroke-linecap="round" />
        </svg>
      </button>

      {#if meView === 'profile'}
      <p class="me-line">-- PROFILE -------------------------</p>
      <ProfileForm {user} />
      {:else}
      <p class="me-line">-- USER ----------------------------</p>
      <p class="me-kv"><span class="me-k">name</span>{user?.full_name ?? '—'}</p>
      <p class="me-kv"><span class="me-k">mail</span>{user?.email ?? '—'}</p>
      <p class="me-kv"><span class="me-k">role</span>{user?.is_root ? 'root' : (user?.roles?.[0] ?? 'consumer')}</p>

      <p class="me-line">-- INTERFACE -----------------------</p>
      <div class="me-styles">
        {#each CONSUMER_STYLES as s (s)}
          <button
            type="button"
            class="me-style"
            class:active={s === style}
            onclick={() => onStyleChange(s)}
          >
            <span class="me-style-mark">{s === style ? '[x]' : '[ ]'}</span>
            <span class="me-style-body">
              <span class="me-style-name">{CONSUMER_STYLE_META[s].label.toLowerCase()}</span>
              <span class="me-style-tag">{CONSUMER_STYLE_META[s].tagline}</span>
            </span>
          </button>
        {/each}
      </div>
      {/if}

      <p class="me-line">-- SYSTEM --------------------------</p>
      <button class="me-exit" type="button" onclick={handleSignOut} disabled={signingOut}>
        {signingOut ? '[ EXITING… ]' : '[ EXIT SESSION ]'}
      </button>
    </div>
  {/if}

  <!-- Console grid ------------------------------------------------------------ -->
  <div class="grid">
    <!-- Agents panel ---------------------------------------------------------- -->
    <aside class="panel panel-agents">
      <header class="panel-head">
        <span>AGENTS</span>
        <span class="panel-count">{pad(chat.workspaces.length)}</span>
      </header>
      <div class="panel-body">
        {#if chat.workspaces.length === 0}
          <p class="dim-note">// no agents assigned.<br />// contact an administrator.</p>
        {:else}
          <ul class="agent-tree">
            {#each chat.workspaces as ws (ws.id)}
              <li>
                <button
                  type="button"
                  class="agent-row"
                  class:active={chat.activeWorkspaceId === ws.id}
                  onclick={() => chat.selectWorkspace(ws.id)}
                >
                  <span class="tree-glyph" aria-hidden="true">
                    {chat.activeWorkspaceId === ws.id ? '▾' : '▸'}
                  </span>
                  <span class="agent-label">{ws.name}</span>
                </button>
                {#if chat.activeWorkspaceId === ws.id}
                  <div class="thread-tree">
                    <button
                      type="button"
                      class="thread-row new"
                      onclick={() => chat.startNewSession()}
                    >
                      <span class="tree-glyph" aria-hidden="true">├─</span>
                      <span class="thread-label">+ new_session</span>
                    </button>
                    {#if chat.loadingThreads}
                      <p class="dim-note indent">// loading…</p>
                    {:else if chat.threads.length === 0}
                      <p class="dim-note indent">// no sessions on file</p>
                    {:else}
                      {#each chat.threads as thread, i (thread.id)}
                        <div class="session-item">
                          <button
                            type="button"
                            class="thread-row"
                            class:active={chat.activeThreadId === thread.id}
                            onclick={() => chat.openThread(thread.id)}
                          >
                            <span class="tree-glyph" aria-hidden="true">
                              {i === chat.threads.length - 1 ? '└─' : '├─'}
                            </span>
                            <span class="thread-label">{thread.label}</span>
                            <span class="thread-time">{relativeTime(thread.last_used)}</span>
                          </button>
                          <button
                            type="button"
                            class="session-del"
                            aria-label="Delete chat {thread.label}"
                            title="Delete chat"
                            disabled={chat.deletingThreadId !== null || chat.sending}
                            onclick={() => void chat.deleteThread(thread)}
                          >
                            <svg width="10" height="10" viewBox="0 0 24 24" fill="none" aria-hidden="true">
                              <path d="M6 6l12 12M18 6 6 18" stroke="currentColor" stroke-width="3" stroke-linecap="round" />
                            </svg>
                          </button>
                        </div>
                      {/each}
                    {/if}
                  </div>
                {/if}
              </li>
            {/each}
          </ul>
        {/if}
      </div>
    </aside>

    <!-- Session log ------------------------------------------------------------ -->
    <main class="panel panel-log">
      <header class="panel-head">
        <span>
          SESSION LOG
          {#if chat.activeWorkspace}
            <span class="head-path">/ {chat.activeWorkspace.slug || chat.activeWorkspace.name}
              {#if chat.activeThread}/ {chat.activeThread.label}{/if}
            </span>
          {/if}
        </span>
        {#if chat.sending}
          <span class="head-busy">BUSY<span class="blink">_</span></span>
        {/if}
      </header>

      {#if loadError}
        <div class="alert">ERR: unable to load agents — {loadError}</div>
      {/if}
      {#if chat.errorMessage}
        <div class="alert">ERR: {chat.errorMessage}</div>
      {/if}
      {#if chat.noticeMessage}
        <div class="alert alert-ok" role="status">OK: {chat.noticeMessage}</div>
      {/if}

      {#if !chat.activeWorkspace}
        <div class="log-empty">
          <pre class="ascii" aria-hidden="true">
┌─────────────────────────────┐
│  NO AGENT SELECTED          │
│  select target from AGENTS  │
└─────────────────────────────┘</pre>
        </div>
      {:else}
        <div class="log" bind:this={chat.messagesEl}>
          {#if chat.loadingMessages}
            <p class="dim-note">// replaying transcript…</p>
          {:else if chat.messages.length === 0 && !chat.pendingUser}
            <p class="dim-note">// channel open. type below to transmit.</p>
          {/if}

          {#each chat.messages as msg (msg.id)}
            {#if msg.role === 'user'}
              {@const parsed = parseUserContent(msg.content)}
              <div class="log-line user">
                <span class="log-prompt" aria-hidden="true">❯</span>
                <span class="log-text">{parsed.text}{#if parsed.attachments.length > 0}<span class="log-uploads">
                      {#each parsed.attachments as name (name)}
                        <span class="log-upload">↑ {name}</span>
                      {/each}
                    </span>{/if}</span>
              </div>
            {:else if msg.role === 'assistant'}
              {@const rating = chat.ratingFor(msg.id)}
              <div class="log-block">
                <span class="log-origin">[{chat.activeWorkspace.name}]</span>
                <!-- eslint-disable-next-line svelte/no-at-html-tags -->
                <div class="log-md markdown">{@html renderMarkdown(msg.content)}</div>
                <div class="thumbs" aria-label="Was this answer helpful?">
                  <span class="thumbs-label" aria-hidden="true">eval:</span>
                  <button
                    type="button"
                    class="thumb"
                    class:on={rating === 1}
                    aria-pressed={rating === 1}
                    aria-label="Good answer"
                    title="Good answer"
                    disabled={chat.ratingBusy[msg.id]}
                    onclick={() => void chat.rateMessage(msg.id, 1)}
                  >[+1]</button>
                  <button
                    type="button"
                    class="thumb"
                    class:on={rating === 0}
                    aria-pressed={rating === 0}
                    aria-label="Bad answer"
                    title="Bad answer"
                    disabled={chat.ratingBusy[msg.id]}
                    onclick={() => void chat.rateMessage(msg.id, 0)}
                  >[-1]</button>
                </div>
              </div>
            {/if}
          {/each}

          {#if chat.pendingUser}
            <div class="log-line user">
              <span class="log-prompt" aria-hidden="true">❯</span>
              <span class="log-text">{chat.pendingUser}{#if chat.pendingAttachmentNames.length > 0}<span class="log-uploads">
                    {#each chat.pendingAttachmentNames as name (name)}
                      <span class="log-upload">↑ {name}</span>
                    {/each}
                  </span>{/if}</span>
            </div>
            <div class="log-block">
              <span class="log-origin">[{chat.activeWorkspace.name}]</span>
              {#if chat.streamingText}
                <!-- eslint-disable-next-line svelte/no-at-html-tags -->
                <div class="log-md markdown">{@html renderMarkdown(chat.streamingText)}<span class="blink">▍</span></div>
              {:else if chat.stepIndicators.length > 0}
                <div class="log-steps">
                  {#each chat.stepIndicators as chip, i (i)}
                    {#if chip.type === 'status'}
                      <span class="log-step">:: {chip.text}</span>
                    {:else}
                      <span class="log-step tool">exec {chip.name || chip.label}()</span>
                    {/if}
                  {/each}
                  <span class="log-step wait">awaiting response<span class="blink">_</span></span>
                </div>
              {:else}
                <span class="log-step wait">processing<span class="blink">_</span></span>
              {/if}
            </div>
          {/if}
        </div>

        {#if chat.attachmentError}
          <p class="attach-error" role="alert">ERR: {chat.attachmentError}</p>
        {/if}
        {#if chat.attachments.length > 0}
          <div class="attach-row">
            <span class="attach-head">payload [{chat.attachments.length}/5]:</span>
            {#each chat.attachments as att, i (att.name + att.size)}
              <span class="attach-chip">
                {att.name} <span class="attach-size">{formatBytes(att.size)}</span>
                <button
                  type="button"
                  class="attach-remove"
                  aria-label="Remove {att.name}"
                  onclick={() => chat.removeAttachment(i)}
                >[x]</button>
              </span>
            {/each}
          </div>
        {/if}
        <form
          class="cmdline"
          onsubmit={(e) => {
            e.preventDefault();
            void chat.sendMessage();
          }}
        >
          <input
            type="file"
            class="file-input"
            accept={ATTACHMENT_ACCEPT}
            multiple
            bind:this={fileInput}
            onchange={onFilesPicked}
          />
          <button
            type="button"
            class="cmd-attach"
            aria-label="Fork this chat into a new session"
            title="Fork this chat into a new session"
            onclick={() => void chat.forkThread()}
            disabled={!chat.activeThreadId || chat.sending || chat.forking || chat.messages.length === 0}
          >
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" aria-hidden="true">
              <circle cx="6" cy="6" r="2.2" stroke="currentColor" stroke-width="1.7" />
              <circle cx="18" cy="6" r="2.2" stroke="currentColor" stroke-width="1.7" />
              <circle cx="12" cy="18" r="2.2" stroke="currentColor" stroke-width="1.7" />
              <path d="M6 8.4v.8a3 3 0 0 0 3 3h6a3 3 0 0 0 3-3v-.8M12 12.2v3.4" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" />
            </svg>
          </button>
          <button
            type="button"
            class="cmd-attach"
            aria-label="Attach files (PDF, images, text — max 5, 5 MB each)"
            title="Attach files (PDF, images, text — max 5, 5 MB each)"
            onclick={() => fileInput?.click()}
            disabled={!chat.activeWorkspaceId || chat.sending}
          >
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" aria-hidden="true">
              <path d="m21.44 11.05-9.19 9.19a6 6 0 0 1-8.49-8.49l8.57-8.57A4 4 0 1 1 18 8.84l-8.59 8.57a2 2 0 0 1-2.83-2.83l8.49-8.48" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" />
            </svg>
          </button>
          <span class="cmd-prompt" aria-hidden="true">{handle}@vantage:~$</span>
          <textarea
            class="cmd-input"
            placeholder="transmit message…"
            bind:value={chat.composer}
            onkeydown={(e) => chat.onComposerKeydown(e)}
            rows="1"
            disabled={!chat.activeWorkspaceId || chat.sending}
          ></textarea>
          <button
            type="submit"
            class="cmd-send"
            disabled={(!chat.composer.trim() && chat.attachments.length === 0) ||
              chat.sending ||
              !chat.activeWorkspaceId}
          >
            [SEND]
          </button>
        </form>
      {/if}
    </main>

    <!-- Toy box ----------------------------------------------------------------- -->
    <aside class="panel panel-tools">
      <header class="panel-head"><span>TOOLBOX</span></header>
      <div class="panel-body">
        <ul class="mod-list">
          {#each TOY_TOOLS as tool (tool.id)}
            <li>
              <button type="button" class="mod-row" onclick={() => toybox.open(tool.id)}>
                <span class="mod-key">{toolKeys[tool.id]}</span>
                <span class="mod-name">{tool.id}</span>
                <span class="mod-run" aria-hidden="true">[run]</span>
              </button>
            </li>
          {/each}
        </ul>

        <p class="tools-rule">-- MY ARTIFACTS ----------</p>
        <ArtifactsGrid {artifacts} />

      </div>
    </aside>
  </div>

  <ToyBoxPanel {toybox} />
</div>

<style>
  .term {
    /* Scoped OLED palette — never reads the global console tokens, so the
       admin/ML/DE dashboards are untouched by this style. Deliberately
       dark-only: this is the night-ops edition. */
    --t-bg: #04070a;
    --t-panel: #0a1016;
    --t-panel-alt: #0d151d;
    --t-border: #16242f;
    --t-green: #2ee66b;
    --t-green-dim: #1d9448;
    --t-cyan: #39c5cf;
    --t-amber: #e6b450;
    --t-red: #ff5c57;
    --t-text: #c3d2c9;
    --t-muted: #587068;
    --t-mono: 'JetBrains Mono', ui-monospace, SFMono-Regular, Menlo, monospace;
    --t-display: 'Orbitron', var(--t-mono);

    /* Toy-box panel theme: HUD — square, mono, green-on-black. */
    --tb-surface: var(--t-panel);
    --tb-ink: var(--t-text);
    --tb-muted: var(--t-muted);
    --tb-border: var(--t-border);
    --tb-accent: var(--t-green);
    --tb-on-accent: #04070a;
    --tb-danger: var(--t-red);
    --tb-radius: 0px;
    --tb-radius-sm: 0px;
    --tb-font: var(--t-mono);
    --tb-mono: var(--t-mono);
    --tb-shadow: 0 0 0 1px rgba(46, 230, 107, 0.12), 0 18px 50px rgba(0, 0, 0, 0.7);
    --tb-scrim: rgba(0, 0, 0, 0.6);
    --tb-chart-1: var(--t-green);
    --tb-chart-2: var(--t-cyan);
    --tb-chart-3: var(--t-amber);
    --tb-chart-4: var(--t-red);
    --tb-chart-5: var(--t-green-dim);

    display: flex;
    flex-direction: column;
    height: 100vh;
    background: var(--t-bg);
    color: var(--t-text);
    font-family: var(--t-mono);
    font-size: 13px;
    line-height: 1.6;
    position: relative;
  }
  /* Faint scanlines over everything; pure decoration. */
  .term::after {
    content: '';
    position: fixed;
    inset: 0;
    pointer-events: none;
    background: repeating-linear-gradient(
      to bottom,
      transparent 0 2px,
      rgba(0, 0, 0, 0.14) 2px 4px
    );
    z-index: 5;
  }
  @media (prefers-reduced-motion: no-preference) {
    .blink {
      animation: t-blink 1s step-end infinite;
    }
  }
  @keyframes t-blink {
    50% {
      opacity: 0;
    }
  }

  /* ---- Status bar --------------------------------------------------------- */
  .statusbar {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 16px;
    padding: 10px 18px;
    background: var(--t-panel);
    border-bottom: 1px solid var(--t-border);
    flex: 0 0 auto;
  }
  .status-left,
  .status-right {
    display: flex;
    align-items: center;
    gap: 12px;
    min-width: 0;
  }
  .wordmark {
    font-family: var(--t-display);
    font-size: 15px;
    font-weight: 800;
    letter-spacing: 0.14em;
    color: var(--t-green);
    text-shadow: 0 0 12px rgba(46, 230, 107, 0.45);
  }
  .wordmark-dim {
    color: var(--t-muted);
    text-shadow: none;
  }
  .status-sep {
    color: var(--t-border);
  }
  .status-item {
    font-size: 12px;
    color: var(--t-muted);
    white-space: nowrap;
  }
  .clock {
    color: var(--t-cyan);
  }
  .led {
    display: inline-block;
    width: 8px;
    height: 8px;
    border-radius: 50%;
    margin-right: 6px;
    vertical-align: baseline;
  }
  .led-ok {
    background: var(--t-green);
    box-shadow: 0 0 8px rgba(46, 230, 107, 0.8);
  }
  .led-err {
    background: var(--t-red);
    box-shadow: 0 0 8px rgba(255, 92, 87, 0.8);
  }
  .me-toggle {
    background: transparent;
    border: 1px solid var(--t-border);
    color: var(--t-green);
    font: inherit;
    font-size: 12px;
    padding: 4px 10px;
    cursor: pointer;
  }
  .me-toggle:hover {
    border-color: var(--t-green-dim);
    background: var(--t-panel-alt);
  }
  .me-caret {
    color: var(--t-muted);
  }

  /* ---- /me panel ------------------------------------------------------------ */
  .me-scrim {
    position: fixed;
    inset: 0;
    z-index: 40;
    background: transparent;
  }
  .me-panel {
    position: fixed;
    top: 46px;
    right: 18px;
    z-index: 41;
    width: 320px;
    background: var(--t-panel);
    border: 1px solid var(--t-green-dim);
    box-shadow:
      0 0 0 1px rgba(46, 230, 107, 0.12),
      0 18px 50px rgba(0, 0, 0, 0.7);
    padding: 14px 16px;
    display: grid;
    gap: 6px;
  }
  .me-profile {
    position: absolute;
    top: 8px;
    right: 8px;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 22px;
    height: 22px;
    border: 1px solid var(--t-green-dim);
    border-radius: 2px;
    background: transparent;
    color: var(--t-muted);
    cursor: pointer;
  }
  .me-profile:hover {
    color: var(--t-green);
    border-color: var(--t-green);
  }
  .me-profile.on {
    color: var(--t-green);
    border-color: var(--t-green);
    background: rgba(46, 230, 107, 0.1);
  }
  .me-line {
    margin: 4px 0 2px;
    color: var(--t-muted);
    font-size: 11px;
    white-space: pre;
    overflow: hidden;
  }
  .me-kv {
    margin: 0;
    font-size: 12px;
    display: flex;
    gap: 10px;
    min-width: 0;
  }
  .me-kv > :last-child {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .me-k {
    color: var(--t-cyan);
    width: 44px;
    flex: 0 0 auto;
  }
  .me-styles {
    display: grid;
    gap: 4px;
  }
  .me-style {
    display: flex;
    align-items: baseline;
    gap: 8px;
    width: 100%;
    padding: 5px 6px;
    background: transparent;
    border: 1px solid transparent;
    color: var(--t-text);
    font: inherit;
    font-size: 12px;
    text-align: left;
    cursor: pointer;
  }
  .me-style:hover {
    border-color: var(--t-border);
    background: var(--t-panel-alt);
  }
  .me-style.active {
    border-color: var(--t-green-dim);
  }
  .me-style-mark {
    color: var(--t-green);
    flex: 0 0 auto;
  }
  .me-style-body {
    display: grid;
    gap: 0;
    min-width: 0;
  }
  .me-style-name {
    color: var(--t-text);
  }
  .me-style.active .me-style-name {
    color: var(--t-green);
  }
  .me-style-tag {
    font-size: 10px;
    color: var(--t-muted);
  }
  .me-exit {
    margin-top: 8px;
    padding: 7px 0;
    background: transparent;
    border: 1px solid var(--t-red);
    color: var(--t-red);
    font: inherit;
    font-size: 12px;
    letter-spacing: 0.1em;
    cursor: pointer;
  }
  .me-exit:hover:not(:disabled) {
    background: rgba(255, 92, 87, 0.12);
    text-shadow: 0 0 8px rgba(255, 92, 87, 0.6);
  }
  .me-exit:disabled {
    opacity: 0.6;
    cursor: default;
  }

  /* ---- Grid + panels ---------------------------------------------------------- */
  .grid {
    flex: 1 1 auto;
    min-height: 0;
    display: grid;
    grid-template-columns: 280px minmax(0, 1fr) 250px;
    gap: 10px;
    padding: 10px;
  }
  .panel {
    display: flex;
    flex-direction: column;
    min-height: 0;
    background: var(--t-panel);
    border: 1px solid var(--t-border);
    /* Chamfered corners, HUD-style. */
    clip-path: polygon(
      10px 0,
      100% 0,
      100% calc(100% - 10px),
      calc(100% - 10px) 100%,
      0 100%,
      0 10px
    );
  }
  .panel-head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    padding: 8px 14px;
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 0.22em;
    color: var(--t-green);
    background: var(--t-panel-alt);
    border-bottom: 1px solid var(--t-border);
    flex: 0 0 auto;
    min-width: 0;
  }
  .panel-count {
    color: var(--t-muted);
    letter-spacing: 0.1em;
  }
  .head-path {
    color: var(--t-muted);
    font-weight: 400;
    letter-spacing: 0.04em;
    text-transform: none;
  }
  .head-busy {
    color: var(--t-amber);
    letter-spacing: 0.1em;
  }
  .panel-body {
    flex: 1 1 auto;
    min-height: 0;
    overflow-y: auto;
    padding: 12px;
  }
  .dim-note {
    margin: 0;
    color: var(--t-muted);
    font-size: 12px;
  }
  .dim-note.indent {
    padding-left: 26px;
  }

  /* ---- Agents tree --------------------------------------------------------------- */
  .agent-tree {
    list-style: none;
    margin: 0;
    padding: 0;
    display: grid;
    gap: 2px;
  }
  .agent-row {
    display: flex;
    align-items: baseline;
    gap: 8px;
    width: 100%;
    padding: 6px 8px;
    background: transparent;
    border: none;
    color: var(--t-text);
    font: inherit;
    font-size: 13px;
    text-align: left;
    cursor: pointer;
  }
  .agent-row:hover {
    background: var(--t-panel-alt);
  }
  .agent-row.active {
    color: var(--t-green);
    background: rgba(46, 230, 107, 0.07);
  }
  .tree-glyph {
    color: var(--t-muted);
    flex: 0 0 auto;
  }
  .agent-label {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .thread-tree {
    display: grid;
    gap: 1px;
    padding: 2px 0 6px 10px;
  }
  .thread-row {
    display: flex;
    align-items: baseline;
    gap: 6px;
    width: 100%;
    padding: 3px 8px;
    background: transparent;
    border: none;
    color: var(--t-muted);
    font: inherit;
    font-size: 12px;
    text-align: left;
    cursor: pointer;
    min-width: 0;
  }
  .thread-row:hover {
    color: var(--t-text);
    background: var(--t-panel-alt);
  }
  .thread-row.active {
    color: var(--t-cyan);
  }
  .thread-row.new {
    color: var(--t-green-dim);
  }
  .thread-row.new:hover {
    color: var(--t-green);
  }
  .thread-label {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    flex: 1;
  }
  .thread-time {
    font-size: 10px;
    color: var(--t-muted);
    flex: 0 0 auto;
  }
  /* Hover-revealed delete: takes the timestamp's spot in the tree row. */
  .session-item {
    position: relative;
  }
  .session-del {
    position: absolute;
    top: 50%;
    right: 6px;
    transform: translateY(-50%);
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 18px;
    height: 18px;
    border: none;
    border-radius: 2px;
    background: transparent;
    color: var(--t-muted);
    cursor: pointer;
    opacity: 0;
  }
  .session-item:hover .session-del,
  .session-del:focus-visible {
    opacity: 1;
  }
  .session-item:hover .thread-time {
    visibility: hidden;
  }
  .session-del:hover:not(:disabled) {
    color: var(--t-red);
    background: color-mix(in srgb, var(--t-red) 14%, transparent);
  }
  .session-del:disabled {
    cursor: default;
  }

  /* ---- Session log ------------------------------------------------------------------ */
  .panel-log {
    background: #060b10;
  }
  .alert {
    margin: 10px 14px 0;
    padding: 8px 12px;
    border: 1px solid var(--t-red);
    background: rgba(255, 92, 87, 0.08);
    color: var(--t-red);
    font-size: 12px;
    flex: 0 0 auto;
  }
  .alert.alert-ok {
    border-color: var(--t-green-dim);
    background: rgba(46, 230, 107, 0.08);
    color: var(--t-green);
  }
  .log-empty {
    flex: 1;
    display: flex;
    align-items: center;
    justify-content: center;
  }
  .ascii {
    margin: 0;
    color: var(--t-muted);
    font-size: 13px;
    line-height: 1.4;
  }
  .log {
    flex: 1 1 auto;
    min-height: 0;
    overflow-y: auto;
    padding: 16px 18px;
    display: grid;
    gap: 14px;
    align-content: start;
  }
  .log-line.user {
    display: flex;
    gap: 10px;
    align-items: baseline;
  }
  .log-prompt {
    color: var(--t-green);
    text-shadow: 0 0 8px rgba(46, 230, 107, 0.5);
    flex: 0 0 auto;
  }
  .log-text {
    color: #e4f0e8;
    white-space: pre-wrap;
    word-break: break-word;
  }
  .log-block {
    border-left: 2px solid var(--t-green-dim);
    padding: 4px 0 4px 14px;
    display: grid;
    gap: 4px;
  }
  .log-origin {
    font-size: 10px;
    letter-spacing: 0.14em;
    color: var(--t-cyan);
  }
  .log-md {
    color: var(--t-text);
    font-size: 13px;
  }
  /* Verdict as a log annotation — monospace brackets, no chrome. */
  .thumbs {
    display: flex;
    align-items: center;
    gap: 8px;
    margin-top: 4px;
    font-size: 11px;
    letter-spacing: 0.08em;
    opacity: 0;
    transition: opacity 0.15s ease;
  }
  .log-block:hover .thumbs,
  .thumbs:focus-within,
  .thumbs:has(.thumb.on) {
    opacity: 1;
  }
  .thumbs-label {
    color: var(--t-muted);
  }
  .thumb {
    padding: 0;
    border: none;
    background: none;
    font: inherit;
    color: var(--t-muted);
    cursor: pointer;
    transition: color 0.12s ease;
  }
  .thumb:hover:not(:disabled) {
    color: var(--t-text);
  }
  .thumb:disabled {
    cursor: progress;
    opacity: 0.55;
  }
  .thumb.on {
    color: var(--t-green);
  }
  .thumb.on:last-child {
    color: var(--t-red);
  }
  .log-steps {
    display: grid;
    gap: 2px;
  }
  .log-step {
    font-size: 12px;
    color: var(--t-muted);
  }
  .log-step.tool {
    color: var(--t-amber);
  }
  .log-step.wait {
    color: var(--t-green-dim);
  }

  /* Markdown in log blocks */
  .markdown :global(p) {
    margin: 0 0 0.5em;
  }
  .markdown :global(p:last-child) {
    margin-bottom: 0;
  }
  .markdown :global(ul),
  .markdown :global(ol) {
    margin: 0 0 0.5em;
    padding-left: 1.5em;
  }
  .markdown :global(h1),
  .markdown :global(h2),
  .markdown :global(h3),
  .markdown :global(h4) {
    color: var(--t-green);
    font-size: 1em;
    font-weight: 700;
    letter-spacing: 0.06em;
    text-transform: uppercase;
    margin: 0.8em 0 0.3em;
  }
  .markdown :global(h1)::before,
  .markdown :global(h2)::before,
  .markdown :global(h3)::before {
    content: '## ';
    color: var(--t-green-dim);
  }
  .markdown :global(code) {
    color: var(--t-cyan);
    background: rgba(57, 197, 207, 0.08);
    padding: 0.05em 0.3em;
    font-size: 0.95em;
  }
  .markdown :global(pre) {
    margin: 0 0 0.5em;
    padding: 0.7em 0.9em;
    overflow-x: auto;
    background: #04080c;
    border: 1px solid var(--t-border);
  }
  .markdown :global(pre code) {
    background: none;
    padding: 0;
  }
  .markdown :global(blockquote) {
    margin: 0 0 0.5em;
    padding-left: 0.8em;
    border-left: 2px solid var(--t-amber);
    color: var(--t-muted);
  }
  .markdown :global(a) {
    color: var(--t-cyan);
    text-decoration: underline;
  }
  .markdown :global(strong) {
    color: #e4f0e8;
  }

  /* ---- Attachments ---------------------------------------------------------------------- */
  .file-input {
    display: none;
  }
  .attach-error {
    margin: 0;
    padding: 6px 14px;
    font-size: 12px;
    color: var(--t-red);
    border-top: 1px solid var(--t-border);
    flex: 0 0 auto;
  }
  .attach-row {
    display: flex;
    flex-wrap: wrap;
    align-items: baseline;
    gap: 8px;
    padding: 8px 14px;
    border-top: 1px solid var(--t-border);
    background: var(--t-panel-alt);
    flex: 0 0 auto;
  }
  .attach-head {
    font-size: 11px;
    color: var(--t-muted);
  }
  .attach-chip {
    display: inline-flex;
    align-items: baseline;
    gap: 6px;
    padding: 2px 8px;
    border: 1px solid var(--t-border);
    color: var(--t-cyan);
    font-size: 12px;
    max-width: 260px;
    overflow: hidden;
  }
  .attach-size {
    color: var(--t-muted);
    font-size: 10px;
  }
  .attach-remove {
    border: none;
    background: transparent;
    color: var(--t-red);
    font: inherit;
    font-size: 11px;
    cursor: pointer;
    padding: 0;
  }
  .attach-remove:hover {
    text-shadow: 0 0 8px rgba(255, 92, 87, 0.6);
  }
  .cmd-attach {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 28px;
    height: 28px;
    margin-bottom: 2px;
    border: 1px solid var(--t-border);
    background: transparent;
    color: var(--t-amber);
    cursor: pointer;
    flex: 0 0 auto;
  }
  .cmd-attach:hover:not(:disabled) {
    border-color: var(--t-amber);
    text-shadow: 0 0 8px rgba(230, 180, 80, 0.6);
  }
  .cmd-attach:disabled {
    color: var(--t-muted);
    cursor: default;
  }
  /* Upload lines under user log entries */
  .log-uploads {
    display: block;
    white-space: normal;
  }
  .log-upload {
    display: block;
    font-size: 11px;
    color: var(--t-amber);
  }

  /* ---- Command line ------------------------------------------------------------------- */
  .cmdline {
    display: flex;
    align-items: flex-end;
    gap: 10px;
    padding: 10px 14px;
    border-top: 1px solid var(--t-border);
    background: var(--t-panel-alt);
    flex: 0 0 auto;
  }
  .cmd-prompt {
    color: var(--t-green);
    font-size: 12px;
    padding-bottom: 6px;
    white-space: nowrap;
    flex: 0 0 auto;
  }
  .cmd-input {
    flex: 1;
    background: transparent;
    border: none;
    color: #e4f0e8;
    font: inherit;
    font-size: 13px;
    line-height: 1.5;
    caret-color: var(--t-green);
    resize: none;
    min-height: 26px;
    max-height: 120px;
    padding: 4px 0;
  }
  .cmd-input::placeholder {
    color: var(--t-muted);
  }
  .cmd-input:focus {
    outline: none;
  }
  .cmd-send {
    background: transparent;
    border: none;
    color: var(--t-green);
    font: inherit;
    font-size: 12px;
    font-weight: 700;
    letter-spacing: 0.08em;
    padding: 6px 4px;
    cursor: pointer;
    flex: 0 0 auto;
  }
  .cmd-send:hover:not(:disabled) {
    text-shadow: 0 0 10px rgba(46, 230, 107, 0.8);
  }
  .cmd-send:disabled {
    color: var(--t-muted);
    cursor: default;
  }

  /* ---- Toolbelt ---------------------------------------------------------------------- */
  .mod-list {
    list-style: none;
    margin: 0;
    padding: 0;
    display: grid;
    gap: 6px;
  }
  .mod-row {
    display: flex;
    align-items: baseline;
    gap: 10px;
    width: 100%;
    padding: 7px 10px;
    border: 1px solid var(--t-border);
    background: var(--t-panel-alt);
    color: inherit;
    font: inherit;
    font-size: 12px;
    text-align: left;
    cursor: pointer;
  }
  .mod-row:hover {
    border-color: var(--t-green-dim);
  }
  .mod-row:hover .mod-name {
    color: var(--t-green);
  }
  .mod-key {
    color: var(--t-amber);
    font-weight: 700;
    letter-spacing: 0.1em;
    flex: 0 0 auto;
  }
  .mod-name {
    color: var(--t-text);
    flex: 1;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .mod-run {
    color: var(--t-green);
  }
  .tools-rule {
    margin: 16px 0 8px;
    color: var(--t-muted);
    font-size: 11px;
    white-space: pre;
    overflow: hidden;
  }
  .readout {
    margin: 0;
    display: grid;
    gap: 4px;
    font-size: 12px;
  }
  .readout div {
    display: flex;
    gap: 10px;
    min-width: 0;
  }
  .readout dt {
    color: var(--t-muted);
    width: 64px;
    flex: 0 0 auto;
  }
  .readout dd {
    margin: 0;
    color: var(--t-text);
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .readout dd.ok {
    color: var(--t-green);
  }

  /* ---- Responsive ------------------------------------------------------------------------ */
  @media (max-width: 1180px) {
    .grid {
      grid-template-columns: 250px minmax(0, 1fr);
    }
    .panel-tools {
      display: none;
    }
  }
  @media (max-width: 780px) {
    .grid {
      grid-template-columns: 1fr;
      grid-template-rows: auto minmax(0, 1fr);
    }
    .panel-agents {
      max-height: 240px;
    }
    .statusbar {
      flex-wrap: wrap;
    }
    .status-left {
      flex-wrap: wrap;
    }
    .me-panel {
      right: 10px;
      left: 10px;
      width: auto;
    }
    .cmd-prompt {
      display: none;
    }
  }
</style>
