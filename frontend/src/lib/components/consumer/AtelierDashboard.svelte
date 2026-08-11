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
  import { themePreferences } from '$lib/stores/preferences.svelte';
  import { MODE_NAMES } from '$lib/theme/themes';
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

  const userInitial = $derived(
    (user?.full_name?.[0] ?? user?.email?.[0] ?? '?').toUpperCase()
  );
  const displayName = $derived(user?.full_name?.trim() || user?.email || 'Guest');

  let meOpen = $state(false);
  /** The account panel doubles as a small profile editor. */
  let meView = $state<'settings' | 'profile'>('settings');
  let signingOut = $state(false);

  async function handleSignOut() {
    signingOut = true;
    await signOut();
  }

  const today = new Date().toLocaleDateString(undefined, {
    weekday: 'long',
    year: 'numeric',
    month: 'long',
    day: 'numeric'
  });

  const romanNumerals = ['I', 'II', 'III', 'IV', 'V', 'VI', 'VII', 'VIII', 'IX', 'X'];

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

<div class="atelier">
  <!-- Masthead ------------------------------------------------------------- -->
  <header class="masthead">
    <span class="masthead-date">{today}</span>
    <div class="masthead-title">
      <h1>Vantage</h1>
      <span class="masthead-sub">The Atelier Desk · conversations with your agents</span>
    </div>
    <div class="masthead-me">
      <button
        class="me-button"
        type="button"
        aria-haspopup="dialog"
        aria-expanded={meOpen}
        onclick={() => {
          meOpen = !meOpen;
          meView = 'settings';
        }}
      >
        <span class="me-initial">{userInitial}</span>
        <span class="me-name">{displayName}</span>
      </button>
    </div>
  </header>
  <div class="double-rule" aria-hidden="true"></div>

  <!-- /me panel ------------------------------------------------------------ -->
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
      <header class="me-panel-head">
        <span class="me-initial large">{userInitial}</span>
        <div>
          <strong class="serif">{displayName}</strong>
          <span class="muted">{user?.email ?? ''}</span>
        </div>
        <button
          class="me-profile"
          class:on={meView === 'profile'}
          type="button"
          aria-label={meView === 'profile' ? 'Back to settings' : 'Edit profile'}
          aria-pressed={meView === 'profile'}
          onclick={() => (meView = meView === 'profile' ? 'settings' : 'profile')}
        >
          <svg width="15" height="15" viewBox="0 0 24 24" fill="none" aria-hidden="true">
            <circle cx="12" cy="8" r="3.2" stroke="currentColor" stroke-width="1.6" />
            <path d="M5 20a7 7 0 0 1 14 0" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" />
          </svg>
        </button>
      </header>

      {#if meView === 'profile'}
      <section class="me-section">
        <h3 class="me-heading">Profile</h3>
        <ProfileForm {user} />
      </section>
      {:else}
      <section class="me-section">
        <h3 class="me-heading">Appearance</h3>
        <div class="me-choices">
          {#each MODE_NAMES as mode (mode)}
            <button
              type="button"
              class="me-choice"
              class:active={themePreferences.mode === mode}
              onclick={() => themePreferences.setMode(mode)}
            >
              {mode === 'light' ? 'Daylight' : 'Candlelight'}
            </button>
          {/each}
        </div>
      </section>

      <section class="me-section">
        <h3 class="me-heading">Edition</h3>
        <div class="me-editions">
          {#each CONSUMER_STYLES as s (s)}
            <button
              type="button"
              class="me-edition"
              class:active={s === style}
              onclick={() => onStyleChange(s)}
            >
              <strong class="serif">{CONSUMER_STYLE_META[s].label}</strong>
              <span class="muted">{CONSUMER_STYLE_META[s].tagline}</span>
            </button>
          {/each}
        </div>
      </section>
      {/if}

      <section class="me-section">
        <button class="me-signout" type="button" onclick={handleSignOut} disabled={signingOut}>
          {signingOut ? 'Signing out…' : 'Sign out'}
        </button>
      </section>
    </div>
  {/if}

  <!-- Body ------------------------------------------------------------------ -->
  <div class="paper">
    <!-- Agents column ------------------------------------------------------ -->
    <aside class="col-agents">
      <h2 class="col-heading">Agents</h2>
      {#if chat.workspaces.length === 0}
        <p class="muted note">
          No agents are available yet. An administrator must add your group to a workspace.
        </p>
      {:else}
        <ol class="agent-index">
          {#each chat.workspaces as ws, i (ws.id)}
            <li>
              <button
                type="button"
                class="agent-entry"
                class:active={chat.activeWorkspaceId === ws.id}
                onclick={() => chat.selectWorkspace(ws.id)}
              >
                <span class="agent-numeral">{romanNumerals[i] ?? i + 1}</span>
                <span class="agent-body">
                  <span class="agent-name serif">{ws.name}</span>
                  {#if ws.description}
                    <span class="agent-desc">{ws.description}</span>
                  {/if}
                </span>
              </button>
            </li>
          {/each}
        </ol>
      {/if}

      <div class="col-rule" aria-hidden="true"></div>

      <div class="threads-head">
        <h2 class="col-heading">Sessions</h2>
        <button
          type="button"
          class="new-session"
          onclick={() => chat.startNewSession()}
          disabled={!chat.activeWorkspaceId}
        >
          + New
        </button>
      </div>
      {#if !chat.activeWorkspaceId}
        <p class="muted note">Choose an agent above.</p>
      {:else if chat.loadingThreads}
        <p class="muted note">Consulting the archive…</p>
      {:else if chat.threads.length === 0}
        <p class="muted note">Nothing on record. Write below to begin.</p>
      {:else}
        <ul class="toc">
          {#each chat.threads as thread (thread.id)}
            <li class="session-item">
              <button
                type="button"
                class="toc-entry"
                class:active={chat.activeThreadId === thread.id}
                onclick={() => chat.openThread(thread.id)}
              >
                <span class="toc-label">{thread.label}</span>
                <span class="toc-leader" aria-hidden="true"></span>
                <span class="toc-time">{relativeTime(thread.last_used)}</span>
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
            </li>
          {/each}
        </ul>
      {/if}
    </aside>

    <!-- Manuscript (chat) ---------------------------------------------------- -->
    <main class="manuscript">
      {#if loadError}
        <div class="banner">Unable to load agents. {loadError}</div>
      {/if}
      {#if chat.errorMessage}
        <div class="banner">{chat.errorMessage}</div>
      {/if}
      {#if chat.noticeMessage}
        <div class="banner banner-notice" role="status">{chat.noticeMessage}</div>
      {/if}

      {#if !chat.activeWorkspace}
        <div class="folio-empty">
          <h2 class="serif">A blank page</h2>
          <p class="muted">
            Select an agent from the left column and the conversation will unfold here, as a
            running manuscript.
          </p>
        </div>
      {:else}
        <header class="folio-head">
          <span class="folio-kicker">{chat.activeWorkspace.name}</span>
          <h2 class="folio-title serif">{chat.activeThread?.label ?? 'A new conversation'}</h2>
          {#if chat.activeThread}
            <span class="muted small">Last touched {relativeTime(chat.activeThread.last_used)}</span>
          {/if}
        </header>

        <div class="folio" bind:this={chat.messagesEl}>
          {#if chat.loadingMessages}
            <p class="muted note">Turning the pages…</p>
          {:else if chat.messages.length === 0 && !chat.pendingUser}
            <p class="muted note">The page is empty. Address your agent below.</p>
          {/if}

          {#each chat.messages as msg (msg.id)}
            {#if msg.role === 'user'}
              {@const parsed = parseUserContent(msg.content)}
              <article class="passage you">
                <span class="speaker">{displayName}</span>
                <p class="passage-text">{parsed.text}</p>
                {#if parsed.attachments.length > 0}
                  <p class="enclosures">
                    Enclosures:
                    {#each parsed.attachments as name, i (name)}
                      <span class="enclosure">{name}</span>{i < parsed.attachments.length - 1 ? ', ' : ''}
                    {/each}
                  </p>
                {/if}
              </article>
            {:else if msg.role === 'assistant'}
              {@const rating = chat.ratingFor(msg.id)}
              <article class="passage agent">
                <span class="speaker">{chat.activeWorkspace.name}</span>
                <!-- eslint-disable-next-line svelte/no-at-html-tags -->
                <div class="passage-text markdown">{@html renderMarkdown(msg.content)}</div>
                <div class="thumbs" aria-label="Was this answer helpful?">
                  <button
                    type="button"
                    class="thumb"
                    class:on={rating === 1}
                    aria-pressed={rating === 1}
                    aria-label="Good answer"
                    title="Good answer"
                    disabled={chat.ratingBusy[msg.id]}
                    onclick={() => void chat.rateMessage(msg.id, 1)}
                  >
                    <svg width="12" height="12" viewBox="0 0 24 24" fill="none" aria-hidden="true">
                      <path d="M7 22V10m0 0 5-8a3 3 0 0 1 3 3v4h5a2 2 0 0 1 2 2.4l-1.8 9A2 2 0 0 1 18.2 22H7Z" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round" />
                    </svg>
                    <span>Apt</span>
                  </button>
                  <button
                    type="button"
                    class="thumb"
                    class:on={rating === 0}
                    aria-pressed={rating === 0}
                    aria-label="Bad answer"
                    title="Bad answer"
                    disabled={chat.ratingBusy[msg.id]}
                    onclick={() => void chat.rateMessage(msg.id, 0)}
                  >
                    <svg width="12" height="12" viewBox="0 0 24 24" fill="none" aria-hidden="true">
                      <path d="M17 2v12m0 0-5 8a3 3 0 0 1-3-3v-4H4a2 2 0 0 1-2-2.4l1.8-9A2 2 0 0 1 5.8 2H17Z" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round" />
                    </svg>
                    <span>Amiss</span>
                  </button>
                </div>
              </article>
            {/if}
          {/each}

          {#if chat.pendingUser}
            <article class="passage you">
              <span class="speaker">{displayName}</span>
              <p class="passage-text">{chat.pendingUser}</p>
              {#if chat.pendingAttachmentNames.length > 0}
                <p class="enclosures">
                  Enclosures:
                  {#each chat.pendingAttachmentNames as name, i (name)}
                    <span class="enclosure">{name}</span>{i < chat.pendingAttachmentNames.length - 1 ? ', ' : ''}
                  {/each}
                </p>
              {/if}
            </article>
            <article class="passage agent">
              <span class="speaker">{chat.activeWorkspace.name}</span>
              {#if chat.streamingText}
                <!-- eslint-disable-next-line svelte/no-at-html-tags -->
                <div class="passage-text markdown">{@html renderMarkdown(chat.streamingText)}<span class="quill">▍</span></div>
              {:else if chat.stepIndicators.length > 0}
                <div class="steps">
                  {#each chat.stepIndicators as chip, i (i)}
                    {#if chip.type === 'status'}
                      <span class="step">{chip.text}</span>
                    {:else}
                      <span class="step tool">{chip.label}</span>
                    {/if}
                  {/each}
                  <span class="step-ellipsis" aria-label="Working">…</span>
                </div>
              {:else}
                <p class="passage-text muted"><em>Composing a reply…</em></p>
              {/if}
            </article>
          {/if}
        </div>

        <div class="quill-zone">
          {#if chat.attachmentError}
            <p class="attach-error" role="alert">{chat.attachmentError}</p>
          {/if}
          {#if chat.attachments.length > 0}
            <div class="attach-row">
              {#each chat.attachments as att, i (att.name + att.size)}
                <span class="attach-chip">
                  <span class="attach-name">{att.name}</span>
                  <span class="attach-size">({formatBytes(att.size)})</span>
                  <button
                    type="button"
                    class="attach-remove"
                    aria-label="Remove {att.name}"
                    onclick={() => chat.removeAttachment(i)}
                  >×</button>
                </span>
              {/each}
            </div>
          {/if}
          <form
            class="quill-desk"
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
              class="attach-btn"
              aria-label="Fork this chat into a new session"
              title="Fork this chat into a new session"
              onclick={() => void chat.forkThread()}
              disabled={!chat.activeThreadId || chat.sending || chat.forking || chat.messages.length === 0}
            >
              <svg width="16" height="16" viewBox="0 0 24 24" fill="none" aria-hidden="true">
                <circle cx="6" cy="6" r="2.2" stroke="currentColor" stroke-width="1.5" />
                <circle cx="18" cy="6" r="2.2" stroke="currentColor" stroke-width="1.5" />
                <circle cx="12" cy="18" r="2.2" stroke="currentColor" stroke-width="1.5" />
                <path d="M6 8.4v.8a3 3 0 0 0 3 3h6a3 3 0 0 0 3-3v-.8M12 12.2v3.4" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" />
              </svg>
            </button>
            <button
              type="button"
              class="attach-btn"
              aria-label="Attach files (PDF, images, text — max 5, 5 MB each)"
              title="Attach files (PDF, images, text — max 5, 5 MB each)"
              onclick={() => fileInput?.click()}
              disabled={!chat.activeWorkspaceId || chat.sending}
            >
              <svg width="16" height="16" viewBox="0 0 24 24" fill="none" aria-hidden="true">
                <path d="m21.44 11.05-9.19 9.19a6 6 0 0 1-8.49-8.49l8.57-8.57A4 4 0 1 1 18 8.84l-8.59 8.57a2 2 0 0 1-2.83-2.83l8.49-8.48" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" />
              </svg>
            </button>
            <textarea
              class="quill-input"
              placeholder="Address your agent…"
              bind:value={chat.composer}
              onkeydown={(e) => chat.onComposerKeydown(e)}
              rows="1"
              disabled={!chat.activeWorkspaceId || chat.sending}
            ></textarea>
            <button
              type="submit"
              class="quill-send"
              disabled={(!chat.composer.trim() && chat.attachments.length === 0) ||
                chat.sending ||
                !chat.activeWorkspaceId}
            >
              Send <span aria-hidden="true">→</span>
            </button>
          </form>
        </div>
      {/if}
    </main>

    <!-- Appendix (toy box & artifacts) ----------------------------------------- -->
    <aside class="col-appendix">
      <h2 class="col-heading">Toolbox</h2>
      <nav class="appendix-apps">
        {#each TOY_TOOLS as tool (tool.id)}
          <button type="button" class="app-link" onclick={() => toybox.open(tool.id)}>
            <span class="serif">{tool.label}</span>
            <span class="appendix-note">{tool.desc.toLowerCase()}</span>
          </button>
        {/each}
      </nav>

      <div class="col-rule" aria-hidden="true"></div>

      <h2 class="col-heading">My Artifacts</h2>
      <ArtifactsGrid {artifacts} />

      <div class="colophon">
        <span class="serif">Vantage Atelier</span>
        <span class="muted small">est. MMXXVI · set in Playfair &amp; Inter</span>
      </div>
    </aside>
  </div>

  <ToyBoxPanel {toybox} />
</div>

<style>
  .atelier {
    /* Scoped palette — deliberately independent from the global console
       tokens so this surface can't leak into the admin/ML/DE shells. */
    --at-bg: #f7f3ea;
    --at-surface: #fffdf6;
    --at-ink: #211d17;
    --at-muted: #877e6d;
    --at-hairline: #ddd5c3;
    --at-accent: #8b2635;
    --at-accent-soft: #f2e2df;
    --at-gold: #a8862f;
    --at-serif: 'Playfair Display', Georgia, 'Times New Roman', serif;
    --at-sans: 'Inter', system-ui, -apple-system, sans-serif;

    /* Toy-box panel theme: editorial — square corners, hairlines, serif heads. */
    --tb-surface: var(--at-surface);
    --tb-ink: var(--at-ink);
    --tb-muted: var(--at-muted);
    --tb-border: var(--at-hairline);
    --tb-accent: var(--at-accent);
    --tb-on-accent: #fdf9f0;
    --tb-danger: #a33a3a;
    --tb-radius: 0px;
    --tb-radius-sm: 0px;
    --tb-font: var(--at-sans);
    --tb-head-font: var(--at-serif);
    --tb-shadow: 0 18px 44px rgba(30, 22, 8, 0.18);
    --tb-scrim: rgba(33, 29, 23, 0.35);
    --tb-chart-1: var(--at-accent);
    --tb-chart-2: var(--at-gold);
    --tb-chart-3: #4f6d5f;
    --tb-chart-4: #5a6b8c;
    --tb-chart-5: #8c6d5a;

    display: flex;
    flex-direction: column;
    height: 100vh;
    background: var(--at-bg);
    color: var(--at-ink);
    font-family: var(--at-sans);
    font-size: 14px;
    line-height: 1.6;
  }
  :global([data-mode='dark']) .atelier {
    --at-bg: #1a1712;
    --at-surface: #211d17;
    --at-ink: #ece5d6;
    --at-muted: #9a9078;
    --at-hairline: #3a342a;
    --at-accent: #d4a24c;
    --at-accent-soft: #35291b;
    --at-gold: #d4a24c;
    /* Candlelight accent is gold; dark text reads better on it. */
    --tb-on-accent: #241d12;
    --tb-danger: #d47a6a;
    --tb-scrim: rgba(0, 0, 0, 0.55);
    --tb-chart-3: #7d9b8b;
    --tb-chart-4: #8a9cc0;
    --tb-chart-5: #bf9880;
  }

  .serif {
    font-family: var(--at-serif);
  }
  .muted {
    color: var(--at-muted);
  }
  .small {
    font-size: 12px;
  }
  .note {
    font-size: 13px;
    font-style: italic;
    margin: 0;
  }

  /* ---- Masthead --------------------------------------------------------- */
  .masthead {
    display: grid;
    grid-template-columns: 1fr auto 1fr;
    align-items: center;
    gap: var(--space-4);
    padding: 18px 40px 12px;
  }
  .masthead-date {
    font-size: 11px;
    letter-spacing: 0.14em;
    text-transform: uppercase;
    color: var(--at-muted);
  }
  .masthead-title {
    text-align: center;
  }
  .masthead-title h1 {
    margin: 0;
    font-family: var(--at-serif);
    font-size: 34px;
    font-weight: 600;
    letter-spacing: 0.02em;
  }
  .masthead-sub {
    display: block;
    font-size: 11px;
    letter-spacing: 0.18em;
    text-transform: uppercase;
    color: var(--at-muted);
    margin-top: 2px;
  }
  .masthead-me {
    justify-self: end;
  }
  .me-button {
    display: inline-flex;
    align-items: center;
    gap: 10px;
    padding: 4px 12px 4px 4px;
    background: transparent;
    border: 1px solid transparent;
    border-radius: 999px;
    color: inherit;
    font: inherit;
    cursor: pointer;
  }
  .me-button:hover {
    border-color: var(--at-hairline);
    background: var(--at-surface);
  }
  .me-initial {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 34px;
    height: 34px;
    border-radius: 50%;
    border: 1px solid var(--at-accent);
    color: var(--at-accent);
    font-family: var(--at-serif);
    font-size: 16px;
    font-weight: 600;
    background: var(--at-surface);
  }
  .me-initial.large {
    width: 44px;
    height: 44px;
    font-size: 20px;
  }
  .me-name {
    font-size: 13px;
    font-weight: 500;
  }

  .double-rule {
    margin: 0 40px;
    border-top: 2px solid var(--at-ink);
    border-bottom: 1px solid var(--at-ink);
    height: 4px;
    flex: 0 0 auto;
  }

  /* ---- /me panel --------------------------------------------------------- */
  .me-scrim {
    position: fixed;
    inset: 0;
    z-index: 40;
    background: transparent;
  }
  .me-panel {
    position: fixed;
    top: 70px;
    right: 40px;
    z-index: 41;
    width: 300px;
    background: var(--at-surface);
    border: 1px solid var(--at-hairline);
    box-shadow: 0 18px 44px rgba(30, 22, 8, 0.18);
    padding: var(--space-5, 20px) var(--space-6, 24px);
    display: grid;
    gap: 18px;
  }
  .me-panel-head {
    display: flex;
    align-items: center;
    gap: 12px;
    padding-bottom: 14px;
    border-bottom: 1px solid var(--at-hairline);
  }
  .me-panel-head > div {
    flex: 1;
    min-width: 0;
  }
  .me-profile {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 30px;
    height: 30px;
    border: 1px solid var(--at-hairline);
    border-radius: 999px;
    background: transparent;
    color: var(--at-muted);
    cursor: pointer;
    flex: 0 0 auto;
  }
  .me-profile:hover {
    border-color: var(--at-accent);
    color: var(--at-accent);
  }
  .me-profile.on {
    border-color: var(--at-accent);
    color: var(--at-accent);
    background: var(--at-accent-soft);
  }
  .me-panel-head strong {
    display: block;
    font-size: 16px;
  }
  .me-panel-head .muted {
    font-size: 12px;
  }
  .me-section {
    display: grid;
    gap: 8px;
  }
  .me-heading {
    margin: 0;
    font-size: 10px;
    font-weight: 600;
    letter-spacing: 0.2em;
    text-transform: uppercase;
    color: var(--at-muted);
  }
  .me-choices {
    display: flex;
    gap: 8px;
  }
  .me-choice {
    flex: 1;
    padding: 7px 0;
    background: transparent;
    border: 1px solid var(--at-hairline);
    color: var(--at-ink);
    font: inherit;
    font-size: 13px;
    cursor: pointer;
  }
  .me-choice:hover {
    border-color: var(--at-accent);
  }
  .me-choice.active {
    background: var(--at-accent);
    border-color: var(--at-accent);
    color: #fdf9f0;
  }
  .me-editions {
    display: grid;
    gap: 6px;
  }
  .me-edition {
    display: grid;
    gap: 1px;
    text-align: left;
    padding: 8px 10px;
    background: transparent;
    border: 1px solid var(--at-hairline);
    color: inherit;
    font: inherit;
    cursor: pointer;
  }
  .me-edition:hover {
    border-color: var(--at-accent);
  }
  .me-edition.active {
    border-color: var(--at-accent);
    background: var(--at-accent-soft);
  }
  .me-edition strong {
    font-size: 14px;
  }
  .me-edition .muted {
    font-size: 11px;
  }
  .me-signout {
    margin-top: 6px;
    padding: 8px 0;
    width: 100%;
    background: transparent;
    border: 1px solid var(--at-accent);
    color: var(--at-accent);
    font: inherit;
    font-size: 13px;
    font-weight: 500;
    cursor: pointer;
  }
  .me-signout:hover:not(:disabled) {
    background: var(--at-accent);
    color: #fdf9f0;
  }
  .me-signout:disabled {
    opacity: 0.6;
    cursor: default;
  }

  /* ---- Paper grid --------------------------------------------------------- */
  .paper {
    flex: 1 1 auto;
    min-height: 0;
    display: grid;
    grid-template-columns: 280px minmax(0, 1fr) 250px;
    gap: 0;
    padding: 24px 40px 28px;
  }

  .col-agents,
  .col-appendix {
    min-height: 0;
    overflow-y: auto;
    display: flex;
    flex-direction: column;
    gap: 14px;
  }
  .col-agents {
    padding-right: 28px;
    border-right: 1px solid var(--at-hairline);
  }
  .col-appendix {
    padding-left: 28px;
    border-left: 1px solid var(--at-hairline);
  }

  .col-heading {
    margin: 0;
    font-size: 11px;
    font-weight: 600;
    letter-spacing: 0.22em;
    text-transform: uppercase;
    color: var(--at-muted);
  }
  .col-rule {
    border-top: 1px solid var(--at-hairline);
    margin: 8px 0;
  }

  /* Agents index */
  .agent-index {
    list-style: none;
    margin: 0;
    padding: 0;
    display: grid;
    gap: 4px;
  }
  .agent-entry {
    display: grid;
    grid-template-columns: 28px 1fr;
    gap: 10px;
    align-items: baseline;
    width: 100%;
    padding: 8px 10px 8px 6px;
    background: transparent;
    border: none;
    border-left: 2px solid transparent;
    color: inherit;
    font: inherit;
    text-align: left;
    cursor: pointer;
  }
  .agent-entry:hover {
    background: var(--at-surface);
  }
  .agent-entry.active {
    border-left-color: var(--at-accent);
    background: var(--at-surface);
  }
  .agent-numeral {
    font-family: var(--at-serif);
    font-size: 15px;
    color: var(--at-gold);
    text-align: right;
  }
  .agent-body {
    display: grid;
    gap: 1px;
    min-width: 0;
  }
  .agent-name {
    font-size: 16px;
    font-weight: 600;
    line-height: 1.3;
  }
  .agent-entry.active .agent-name {
    color: var(--at-accent);
  }
  .agent-desc {
    font-size: 12px;
    font-style: italic;
    color: var(--at-muted);
  }

  /* Sessions: table of contents with dotted leaders */
  .threads-head {
    display: flex;
    align-items: baseline;
    justify-content: space-between;
  }
  .new-session {
    background: transparent;
    border: none;
    color: var(--at-accent);
    font: inherit;
    font-size: 12px;
    font-weight: 600;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    cursor: pointer;
    padding: 2px 4px;
  }
  .new-session:hover:not(:disabled) {
    text-decoration: underline;
  }
  .new-session:disabled {
    opacity: 0.4;
    cursor: default;
  }
  .toc {
    list-style: none;
    margin: 0;
    padding: 0;
    display: grid;
    gap: 2px;
  }
  .toc-entry {
    display: flex;
    align-items: baseline;
    gap: 6px;
    width: 100%;
    padding: 6px 4px;
    background: transparent;
    border: none;
    color: inherit;
    font: inherit;
    font-size: 13px;
    text-align: left;
    cursor: pointer;
  }
  .toc-entry:hover .toc-label {
    color: var(--at-accent);
  }
  .toc-entry.active .toc-label {
    color: var(--at-accent);
    font-weight: 600;
  }
  .toc-label {
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
    max-width: 65%;
  }
  .toc-leader {
    flex: 1;
    border-bottom: 1px dotted var(--at-hairline);
    transform: translateY(-3px);
  }
  .toc-time {
    font-size: 11px;
    color: var(--at-muted);
    white-space: nowrap;
  }
  /* Hover-revealed delete: takes the timestamp's spot in the toc row. */
  .session-item {
    position: relative;
  }
  .session-del {
    position: absolute;
    top: 50%;
    right: 2px;
    transform: translateY(-50%);
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 20px;
    height: 20px;
    border: none;
    border-radius: 999px;
    background: transparent;
    color: var(--at-muted);
    cursor: pointer;
    opacity: 0;
  }
  .session-item:hover .session-del,
  .session-del:focus-visible {
    opacity: 1;
  }
  .session-item:hover .toc-time {
    visibility: hidden;
  }
  .session-del:hover:not(:disabled) {
    color: var(--at-accent);
    background: color-mix(in srgb, var(--at-accent) 10%, transparent);
  }
  .session-del:disabled {
    cursor: default;
  }

  /* ---- Manuscript --------------------------------------------------------- */
  .manuscript {
    display: flex;
    flex-direction: column;
    min-height: 0;
    padding: 0 36px;
  }
  .banner {
    padding: 10px 14px;
    margin-bottom: 12px;
    border: 1px solid var(--at-accent);
    background: var(--at-accent-soft);
    color: var(--at-accent);
    font-size: 13px;
  }
  /* Success note: same editorial banner, ink-toned instead of crimson. */
  .banner-notice {
    border-color: var(--at-hairline);
    background: transparent;
    color: var(--at-muted);
    font-style: italic;
  }
  .folio-empty {
    margin: auto;
    max-width: 460px;
    text-align: center;
  }
  .folio-empty h2 {
    margin: 0 0 10px;
    font-size: 28px;
    font-weight: 500;
  }
  .folio-head {
    text-align: center;
    padding-bottom: 16px;
    margin-bottom: 8px;
    border-bottom: 1px solid var(--at-hairline);
  }
  .folio-kicker {
    display: block;
    font-size: 11px;
    letter-spacing: 0.22em;
    text-transform: uppercase;
    color: var(--at-gold);
    margin-bottom: 6px;
  }
  .folio-title {
    margin: 0;
    font-size: 26px;
    font-weight: 600;
    line-height: 1.25;
  }
  .folio-head .muted {
    display: block;
    margin-top: 4px;
    font-style: italic;
  }

  .folio {
    flex: 1 1 auto;
    min-height: 0;
    overflow-y: auto;
    padding: 20px 8px 12px;
    max-width: 720px;
    width: 100%;
    margin: 0 auto;
  }
  .passage {
    padding: 14px 0 18px;
    border-bottom: 1px solid var(--at-hairline);
  }
  .passage:last-child {
    border-bottom: none;
  }
  .speaker {
    display: block;
    font-size: 10px;
    font-weight: 700;
    letter-spacing: 0.24em;
    text-transform: uppercase;
    margin-bottom: 6px;
  }
  .passage.you .speaker {
    color: var(--at-gold);
  }
  .passage.agent .speaker {
    color: var(--at-accent);
  }
  .passage-text {
    margin: 0;
    font-size: 15px;
    line-height: 1.75;
    white-space: pre-wrap;
    word-break: break-word;
  }
  .passage.agent .passage-text {
    font-family: var(--at-serif);
    font-size: 16px;
  }
  /* Editorial register: the verdict reads as a marginal note, not a widget. */
  .thumbs {
    display: flex;
    gap: 14px;
    margin-top: 10px;
    opacity: 0;
    transition: opacity 0.2s ease;
  }
  .passage.agent:hover .thumbs,
  .thumbs:focus-within,
  .thumbs:has(.thumb.on) {
    opacity: 1;
  }
  .thumb {
    display: inline-flex;
    align-items: center;
    gap: 5px;
    padding: 0;
    border: none;
    background: none;
    color: var(--at-muted);
    font-family: inherit;
    font-size: 10px;
    font-weight: 700;
    letter-spacing: 0.18em;
    text-transform: uppercase;
    cursor: pointer;
    transition: color 0.15s ease;
  }
  .thumb:hover:not(:disabled) {
    color: var(--at-ink);
  }
  .thumb:disabled {
    cursor: progress;
    opacity: 0.55;
  }
  .thumb.on {
    color: var(--at-accent);
  }
  .thumb.on:last-child {
    color: var(--at-gold);
  }
  .quill {
    color: var(--at-accent);
    animation: at-blink 1s step-end infinite;
  }
  @keyframes at-blink {
    50% {
      opacity: 0;
    }
  }

  .steps {
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
    align-items: baseline;
  }
  .step {
    font-size: 12px;
    font-style: italic;
    color: var(--at-muted);
  }
  .step.tool {
    color: var(--at-accent);
    font-style: normal;
    border-bottom: 1px solid var(--at-accent);
  }
  .step-ellipsis {
    color: var(--at-gold);
    letter-spacing: 3px;
    animation: at-blink 1.2s step-end infinite;
  }

  /* Markdown inside agent passages */
  .markdown {
    white-space: normal;
  }
  .markdown :global(p) {
    margin: 0 0 0.6em;
  }
  .markdown :global(p:last-child) {
    margin-bottom: 0;
  }
  .markdown :global(ul),
  .markdown :global(ol) {
    margin: 0 0 0.6em;
    padding-left: 1.4em;
  }
  .markdown :global(h1),
  .markdown :global(h2),
  .markdown :global(h3),
  .markdown :global(h4) {
    font-family: var(--at-serif);
    font-weight: 600;
    line-height: 1.3;
    margin: 0.8em 0 0.3em;
  }
  .markdown :global(h1) {
    font-size: 1.5em;
  }
  .markdown :global(h2) {
    font-size: 1.3em;
  }
  .markdown :global(h3) {
    font-size: 1.15em;
  }
  .markdown :global(code) {
    font-family: 'JetBrains Mono', ui-monospace, monospace;
    font-size: 0.82em;
    background: color-mix(in srgb, currentColor 10%, transparent);
    padding: 0.1em 0.35em;
  }
  .markdown :global(pre) {
    margin: 0 0 0.6em;
    padding: 0.7em 0.9em;
    overflow-x: auto;
    background: color-mix(in srgb, currentColor 8%, transparent);
    font-size: 0.85em;
  }
  .markdown :global(pre code) {
    background: none;
    padding: 0;
  }
  .markdown :global(blockquote) {
    margin: 0 0 0.6em;
    padding-left: 0.9em;
    border-left: 2px solid var(--at-gold);
    font-style: italic;
  }
  .markdown :global(a) {
    color: var(--at-accent);
    text-decoration: underline;
  }

  /* ---- Composer ------------------------------------------------------------ */
  .quill-zone {
    flex: 0 0 auto;
    max-width: 720px;
    width: 100%;
    margin: 8px auto 0;
    display: grid;
    gap: 8px;
  }
  .file-input {
    display: none;
  }
  .attach-error {
    margin: 0;
    font-size: 12px;
    font-style: italic;
    color: var(--at-accent);
  }
  .attach-row {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
  }
  .attach-chip {
    display: inline-flex;
    align-items: baseline;
    gap: 6px;
    padding: 3px 8px;
    border: 1px solid var(--at-hairline);
    background: var(--at-surface);
    font-size: 12px;
    max-width: 260px;
  }
  .attach-name {
    font-family: var(--at-serif);
    font-weight: 600;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .attach-size {
    color: var(--at-muted);
    font-size: 11px;
    font-style: italic;
    flex: 0 0 auto;
  }
  .attach-remove {
    border: none;
    background: transparent;
    color: var(--at-muted);
    font: inherit;
    font-size: 14px;
    line-height: 1;
    cursor: pointer;
    padding: 0 2px;
  }
  .attach-remove:hover {
    color: var(--at-accent);
  }
  .attach-btn {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 34px;
    height: 34px;
    border: 1px solid var(--at-hairline);
    border-radius: 50%;
    background: transparent;
    color: var(--at-muted);
    cursor: pointer;
    flex: 0 0 auto;
  }
  .attach-btn:hover:not(:disabled) {
    border-color: var(--at-accent);
    color: var(--at-accent);
  }
  .attach-btn:disabled {
    opacity: 0.4;
    cursor: default;
  }
  /* Enclosure lines under user passages */
  .enclosures {
    margin: 8px 0 0;
    font-size: 12px;
    font-style: italic;
    color: var(--at-muted);
  }
  .enclosure {
    color: var(--at-accent);
    border-bottom: 1px dotted var(--at-accent);
    font-style: normal;
  }
  .quill-desk {
    display: flex;
    align-items: flex-end;
    gap: 14px;
    padding-top: 14px;
    border-top: 2px solid var(--at-ink);
  }
  .quill-input {
    flex: 1;
    background: transparent;
    border: none;
    border-bottom: 1px solid var(--at-hairline);
    padding: 6px 2px 8px;
    font-family: var(--at-serif);
    font-size: 16px;
    line-height: 1.5;
    color: var(--at-ink);
    resize: none;
    min-height: 34px;
    max-height: 140px;
  }
  .quill-input::placeholder {
    font-style: italic;
    color: var(--at-muted);
  }
  .quill-input:focus {
    outline: none;
    border-bottom-color: var(--at-accent);
  }
  .quill-send {
    background: transparent;
    border: 1px solid var(--at-ink);
    color: var(--at-ink);
    font: inherit;
    font-size: 13px;
    font-weight: 500;
    letter-spacing: 0.1em;
    text-transform: uppercase;
    padding: 9px 20px;
    cursor: pointer;
    transition:
      background 180ms ease,
      color 180ms ease;
  }
  .quill-send:hover:not(:disabled) {
    background: var(--at-ink);
    color: var(--at-bg);
  }
  .quill-send:disabled {
    opacity: 0.35;
    cursor: default;
  }

  /* ---- Appendix ------------------------------------------------------------ */
  .appendix-note {
    font-size: 11px;
    font-style: italic;
    color: var(--at-muted);
  }
  .appendix-apps {
    display: grid;
    gap: 8px;
  }
  .app-link {
    display: grid;
    gap: 1px;
    width: 100%;
    padding: 10px 12px;
    border: 1px solid var(--at-hairline);
    color: inherit;
    background: var(--at-surface);
    font: inherit;
    text-align: left;
    cursor: pointer;
  }
  .app-link:hover {
    border-color: var(--at-accent);
  }
  .app-link .serif {
    font-size: 15px;
    font-weight: 600;
  }
  .app-link:hover .serif {
    color: var(--at-accent);
  }
  .colophon {
    margin-top: auto;
    padding-top: 16px;
    text-align: center;
    display: grid;
    gap: 2px;
    border-top: 2px solid var(--at-ink);
  }
  .colophon .serif {
    font-size: 14px;
    font-weight: 600;
  }

  /* ---- Responsive ----------------------------------------------------------- */
  @media (max-width: 1180px) {
    .paper {
      grid-template-columns: 250px minmax(0, 1fr);
    }
    .col-appendix {
      display: none;
    }
  }
  @media (max-width: 780px) {
    .paper {
      grid-template-columns: 1fr;
      padding: 16px 20px;
    }
    .col-agents {
      border-right: none;
      border-bottom: 1px solid var(--at-hairline);
      padding-right: 0;
      padding-bottom: 16px;
      max-height: 260px;
    }
    .masthead {
      padding: 14px 20px 10px;
      grid-template-columns: 1fr auto;
    }
    .masthead-date {
      display: none;
    }
    .double-rule {
      margin: 0 20px;
    }
    .manuscript {
      padding: 12px 0 0;
    }
    .me-panel {
      right: 12px;
      left: 12px;
      width: auto;
    }
  }
</style>
