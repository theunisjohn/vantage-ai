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
  const displayName = $derived(user?.full_name?.trim() || user?.email || 'You');

  let meOpen = $state(false);
  /** The /me popover doubles as a small profile editor. */
  let meView = $state<'settings' | 'profile'>('settings');
  let signingOut = $state(false);

  async function handleSignOut() {
    signingOut = true;
    await signOut();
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

<div class="std">
  <!-- Sidebar ---------------------------------------------------------------- -->
  <aside class="sidebar">
    <div class="brand">
      <span class="brand-mark" aria-hidden="true">
        <svg width="18" height="18" viewBox="0 0 24 24" fill="none">
          <path
            d="M5 17a4 4 0 0 1-.9-7.9A6 6 0 0 1 16 9a4 4 0 0 1 0 8H5Z"
            stroke="currentColor"
            stroke-width="1.6"
            stroke-linejoin="round"
          />
        </svg>
      </span>
      <div class="brand-text">
        <strong>Vantage</strong>
        <span>Workspace</span>
      </div>
    </div>

    <button
      type="button"
      class="new-chat"
      onclick={() => chat.startNewSession()}
      disabled={!chat.activeWorkspaceId}
    >
      <svg width="14" height="14" viewBox="0 0 24 24" fill="none" aria-hidden="true">
        <path d="M12 5v14M5 12h14" stroke="currentColor" stroke-width="2" stroke-linecap="round" />
      </svg>
      New chat
    </button>

    <div class="sidebar-scroll">
      <p class="section-label">Agents</p>
      {#if chat.workspaces.length === 0}
        <p class="hint">
          No agents available yet. An administrator needs to add your group to a workspace.
        </p>
      {:else}
        <ul class="nav-list">
          {#each chat.workspaces as ws (ws.id)}
            <li>
              <button
                type="button"
                class="nav-row"
                class:active={chat.activeWorkspaceId === ws.id}
                onclick={() => chat.selectWorkspace(ws.id)}
              >
                <span class="nav-icon" aria-hidden="true">
                  <svg width="15" height="15" viewBox="0 0 24 24" fill="none">
                    <rect x="5" y="7" width="14" height="12" rx="2.5" stroke="currentColor" stroke-width="1.6" />
                    <path d="M12 7V4m-8 9H2m20 0h-2" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" />
                    <circle cx="9.5" cy="12.5" r="1" fill="currentColor" />
                    <circle cx="14.5" cy="12.5" r="1" fill="currentColor" />
                  </svg>
                </span>
                <span class="nav-body">
                  <span class="nav-title">{ws.name}</span>
                  {#if ws.description}
                    <span class="nav-sub">{ws.description}</span>
                  {/if}
                </span>
              </button>
            </li>
          {/each}
        </ul>
      {/if}

      <p class="section-label">Chats</p>
      {#if !chat.activeWorkspaceId}
        <p class="hint">Select an agent first.</p>
      {:else if chat.loadingThreads}
        <p class="hint">Loading…</p>
      {:else if chat.threads.length === 0}
        <p class="hint">No chats yet. Send a message to start one.</p>
      {:else}
        <ul class="nav-list">
          {#each chat.threads as thread (thread.id)}
            <li class="session-item">
              <button
                type="button"
                class="nav-row thread"
                class:active={chat.activeThreadId === thread.id}
                onclick={() => chat.openThread(thread.id)}
              >
                <span class="nav-body">
                  <span class="nav-title">{thread.label}</span>
                  <span class="nav-sub">{relativeTime(thread.last_used)}</span>
                </span>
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
    </div>

    <button
      class="user-card"
      type="button"
      aria-haspopup="dialog"
      aria-expanded={meOpen}
      onclick={() => {
        meOpen = !meOpen;
        meView = 'settings';
      }}
    >
      <span class="avatar" aria-hidden="true">{userInitial}</span>
      <span class="user-meta">
        <strong>{displayName}</strong>
        <span>{user?.is_root ? 'Root' : (user?.roles?.[0] ?? 'User')}</span>
      </span>
      <svg width="14" height="14" viewBox="0 0 24 24" fill="none" aria-hidden="true">
        <path d="m8 10 4 4 4-4" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" />
      </svg>
    </button>
  </aside>

  <!-- /me popover ---------------------------------------------------------------- -->
  {#if meOpen}
    <div
      class="me-scrim"
      role="presentation"
      onclick={() => (meOpen = false)}
      onkeydown={(e) => {
        if (e.key === 'Escape') meOpen = false;
      }}
    ></div>
    <div class="me-pop" role="dialog" aria-label="Account menu">
      <header class="me-head">
        <span class="avatar large" aria-hidden="true">{userInitial}</span>
        <div class="me-id">
          <strong>{displayName}</strong>
          <span>{user?.email ?? ''}</span>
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
            <circle cx="12" cy="8" r="3.2" stroke="currentColor" stroke-width="1.8" />
            <path d="M5 20a7 7 0 0 1 14 0" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" />
          </svg>
        </button>
      </header>

      {#if meView === 'profile'}
      <section class="me-section">
        <p class="section-label">Profile</p>
        <ProfileForm {user} />
      </section>
      {:else}
      <section class="me-section">
        <p class="section-label">Appearance</p>
        <div class="segmented" role="radiogroup" aria-label="Color mode">
          {#each MODE_NAMES as mode (mode)}
            <button
              type="button"
              role="radio"
              aria-checked={themePreferences.mode === mode}
              class="segment"
              class:active={themePreferences.mode === mode}
              onclick={() => themePreferences.setMode(mode)}
            >
              {mode === 'light' ? 'Light' : 'Dark'}
            </button>
          {/each}
        </div>
      </section>

      <section class="me-section">
        <p class="section-label">Dashboard style</p>
        <div class="style-list">
          {#each CONSUMER_STYLES as s (s)}
            <button
              type="button"
              class="style-row"
              class:active={s === style}
              onclick={() => onStyleChange(s)}
            >
              <span class="style-body">
                <strong>{CONSUMER_STYLE_META[s].label}</strong>
                <span>{CONSUMER_STYLE_META[s].tagline}</span>
              </span>
              {#if s === style}
                <svg width="15" height="15" viewBox="0 0 24 24" fill="none" aria-hidden="true">
                  <path d="m5 13 4 4 10-10" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" />
                </svg>
              {/if}
            </button>
          {/each}
        </div>
      </section>
      {/if}

      <section class="me-section me-links">
        <button class="me-link danger" type="button" onclick={handleSignOut} disabled={signingOut}>
          <svg width="15" height="15" viewBox="0 0 24 24" fill="none" aria-hidden="true">
            <path d="M14 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h6a2 2 0 0 0 2-2v-2" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" />
            <path d="M9 12h11m0 0-3-3m3 3-3 3" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" />
          </svg>
          {signingOut ? 'Signing out…' : 'Sign out'}
        </button>
      </section>
    </div>
  {/if}

  <!-- Chat pane ------------------------------------------------------------------- -->
  <main class="chat">
    {#if loadError}
      <div class="banner error">Unable to load agents. {loadError}</div>
    {/if}
    {#if chat.errorMessage}
      <div class="banner error">{chat.errorMessage}</div>
    {/if}
    {#if chat.noticeMessage}
      <div class="banner notice" role="status">{chat.noticeMessage}</div>
    {/if}

    {#if !chat.activeWorkspace}
      <div class="empty">
        <h2>Pick an agent to get started</h2>
        <p class="hint">
          Your administrator decides which agents appear in the sidebar. Select one and the
          conversation opens here.
        </p>
      </div>
    {:else}
      <header class="chat-head">
        <div>
          <h1>{chat.activeThread?.label ?? 'New chat'}</h1>
          <p class="hint">
            with <strong>{chat.activeWorkspace.name}</strong>
            {#if chat.activeThread}
              · updated {relativeTime(chat.activeThread.last_used)}
            {/if}
          </p>
        </div>
      </header>

      <div class="messages" bind:this={chat.messagesEl}>
        {#if chat.loadingMessages}
          <p class="hint center">Loading conversation…</p>
        {:else if chat.messages.length === 0 && !chat.pendingUser}
          <p class="hint center">No messages yet. Say hello below to get started.</p>
        {/if}

        {#each chat.messages as msg (msg.id)}
          {#if msg.role === 'user'}
            {@const parsed = parseUserContent(msg.content)}
            <div class="row user">
              <div class="bubble user">{parsed.text}{#if parsed.attachments.length > 0}<span class="file-chips">
                    {#each parsed.attachments as name (name)}
                      <span class="file-chip">
                        <svg width="11" height="11" viewBox="0 0 24 24" fill="none" aria-hidden="true">
                          <path d="m21.44 11.05-9.19 9.19a6 6 0 0 1-8.49-8.49l8.57-8.57A4 4 0 1 1 18 8.84l-8.59 8.57a2 2 0 0 1-2.83-2.83l8.49-8.48" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" />
                        </svg>
                        {name}
                      </span>
                    {/each}
                  </span>{/if}</div>
            </div>
          {:else if msg.role === 'assistant'}
            {@const rating = chat.ratingFor(msg.id)}
            <div class="row assistant">
              <span class="peer" aria-hidden="true">{chat.activeWorkspace.name[0]?.toUpperCase()}</span>
              <div class="reply-stack">
                <!-- eslint-disable-next-line svelte/no-at-html-tags -->
                <div class="bubble assistant markdown">{@html renderMarkdown(msg.content)}</div>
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
                    <svg width="13" height="13" viewBox="0 0 24 24" fill="none" aria-hidden="true">
                      <path d="M7 22V10m0 0 5-8a3 3 0 0 1 3 3v4h5a2 2 0 0 1 2 2.4l-1.8 9A2 2 0 0 1 18.2 22H7Z" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round" />
                    </svg>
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
                    <svg width="13" height="13" viewBox="0 0 24 24" fill="none" aria-hidden="true">
                      <path d="M17 2v12m0 0-5 8a3 3 0 0 1-3-3v-4H4a2 2 0 0 1-2-2.4l1.8-9A2 2 0 0 1 5.8 2H17Z" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round" />
                    </svg>
                  </button>
                </div>
              </div>
            </div>
          {/if}
        {/each}

        {#if chat.pendingUser}
          <div class="row user">
            <div class="bubble user">{chat.pendingUser}{#if chat.pendingAttachmentNames.length > 0}<span class="file-chips">
                  {#each chat.pendingAttachmentNames as name (name)}
                    <span class="file-chip">
                      <svg width="11" height="11" viewBox="0 0 24 24" fill="none" aria-hidden="true">
                        <path d="m21.44 11.05-9.19 9.19a6 6 0 0 1-8.49-8.49l8.57-8.57A4 4 0 1 1 18 8.84l-8.59 8.57a2 2 0 0 1-2.83-2.83l8.49-8.48" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" />
                      </svg>
                      {name}
                    </span>
                  {/each}
                </span>{/if}</div>
          </div>
          <div class="row assistant">
            <span class="peer" aria-hidden="true">{chat.activeWorkspace.name[0]?.toUpperCase()}</span>
            {#if chat.streamingText}
              <!-- eslint-disable-next-line svelte/no-at-html-tags -->
              <div class="bubble assistant markdown">{@html renderMarkdown(chat.streamingText)}<span class="caret">▍</span></div>
            {:else if chat.stepIndicators.length > 0}
              <div class="bubble assistant">
                <div class="chips">
                  {#each chat.stepIndicators as chip, i (i)}
                    {#if chip.type === 'status'}
                      <span class="chip">{chip.text}</span>
                    {:else}
                      <span class="chip tool">
                        <svg width="11" height="11" viewBox="0 0 24 24" fill="none" aria-hidden="true">
                          <path d="m3 21 6-6m6-12-9 9 3 3 9-9-3-3Z" stroke="currentColor" stroke-width="2" stroke-linejoin="round" />
                        </svg>
                        {chip.label}
                      </span>
                    {/if}
                  {/each}
                  <span class="spinner" aria-label="Working"></span>
                </div>
              </div>
            {:else}
              <div class="bubble assistant typing">
                <span></span><span></span><span></span>
              </div>
            {/if}
          </div>
        {/if}
      </div>

      <div class="composer-zone">
        {#if chat.attachmentError}
          <p class="attach-error" role="alert">{chat.attachmentError}</p>
        {/if}
        {#if chat.attachments.length > 0}
          <div class="attach-row">
            {#each chat.attachments as att, i (att.name + att.size)}
              <span class="attach-chip">
                <svg width="12" height="12" viewBox="0 0 24 24" fill="none" aria-hidden="true">
                  <path d="m21.44 11.05-9.19 9.19a6 6 0 0 1-8.49-8.49l8.57-8.57A4 4 0 1 1 18 8.84l-8.59 8.57a2 2 0 0 1-2.83-2.83l8.49-8.48" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" />
                </svg>
                <span class="attach-name">{att.name}</span>
                <span class="attach-size">{formatBytes(att.size)}</span>
                <button
                  type="button"
                  class="attach-remove"
                  aria-label="Remove {att.name}"
                  onclick={() => chat.removeAttachment(i)}
                >
                  <svg width="10" height="10" viewBox="0 0 24 24" fill="none" aria-hidden="true">
                    <path d="M6 6l12 12M18 6 6 18" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" />
                  </svg>
                </button>
              </span>
            {/each}
          </div>
        {/if}
        <form
          class="composer"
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
            <svg width="17" height="17" viewBox="0 0 24 24" fill="none" aria-hidden="true">
              <circle cx="6" cy="6" r="2.2" stroke="currentColor" stroke-width="1.7" />
              <circle cx="18" cy="6" r="2.2" stroke="currentColor" stroke-width="1.7" />
              <circle cx="12" cy="18" r="2.2" stroke="currentColor" stroke-width="1.7" />
              <path d="M6 8.4v.8a3 3 0 0 0 3 3h6a3 3 0 0 0 3-3v-.8M12 12.2v3.4" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" />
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
            <svg width="17" height="17" viewBox="0 0 24 24" fill="none" aria-hidden="true">
              <path d="m21.44 11.05-9.19 9.19a6 6 0 0 1-8.49-8.49l8.57-8.57A4 4 0 1 1 18 8.84l-8.59 8.57a2 2 0 0 1-2.83-2.83l8.49-8.48" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" />
            </svg>
          </button>
          <textarea
            class="composer-input"
            placeholder="Message {chat.activeWorkspace.name}…"
            bind:value={chat.composer}
            onkeydown={(e) => chat.onComposerKeydown(e)}
            rows="1"
            disabled={!chat.activeWorkspaceId || chat.sending}
          ></textarea>
          <button
            type="submit"
            class="send"
            aria-label="Send"
            disabled={(!chat.composer.trim() && chat.attachments.length === 0) ||
              chat.sending ||
              !chat.activeWorkspaceId}
          >
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" aria-hidden="true">
              <path d="M4 12 20 4l-4 16-4-7-8-1Z" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round" />
            </svg>
          </button>
        </form>
      </div>
    {/if}
  </main>

  <!-- Right rail -------------------------------------------------------------------- -->
  <aside class="rail">
    <section class="card">
      <h3>Tools</h3>
      <nav class="app-list">
        {#each TOY_TOOLS as tool (tool.id)}
          <button type="button" class="app-row" onclick={() => toybox.open(tool.id)}>
            <span class="app-icon" aria-hidden="true">
              {#if tool.id === 'humanizer'}
                <svg width="14" height="14" viewBox="0 0 24 24" fill="none">
                  <circle cx="12" cy="8" r="4" stroke="currentColor" stroke-width="1.6" />
                  <path d="M4 20c1.6-3.4 4.5-5 8-5s6.4 1.6 8 5" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" />
                </svg>
              {:else if tool.id === 'visualizer'}
                <svg width="14" height="14" viewBox="0 0 24 24" fill="none">
                  <path d="M5 20V10m7 10V4m7 16v-7" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" />
                </svg>
              {:else if tool.id === 'summarizer'}
                <svg width="14" height="14" viewBox="0 0 24 24" fill="none">
                  <path d="M4 6h16M4 11h11M4 16h7" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" />
                </svg>
              {:else}
                <svg width="14" height="14" viewBox="0 0 24 24" fill="none">
                  <path d="M6 3h9l4 4v14H6V3Z" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round" />
                  <path d="M12 9v7m0 0-2.5-2.5M12 16l2.5-2.5" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" />
                </svg>
              {/if}
            </span>
            <span class="app-meta">
              <strong>{tool.label}</strong>
              <span>{tool.desc}</span>
            </span>
          </button>
        {/each}
      </nav>
    </section>

    <section class="card">
      <h3>My Artifacts</h3>
      <ArtifactsGrid {artifacts} />
    </section>
  </aside>

  <ToyBoxPanel {toybox} />
</div>

<style>
  /* Standard style: intentionally built on the global theme contract
     (var(--color-*), var(--font-sans), var(--radius-*), var(--space-*)) so
     it reads as the Vantage house look and follows light/dark for free.
     It only consumes those tokens — it never redefines them, so the
     admin/ML/DE consoles are unaffected. */
  .std {
    display: grid;
    grid-template-columns: 272px minmax(0, 1fr) 288px;
    height: 100vh;
    background: var(--color-surface-alt);
    color: var(--color-text-primary);
    font-family: var(--font-sans);
    font-size: var(--text-body-size);
    line-height: 1.55;

    /* Toy-box panel theme: reuse the house tokens. */
    --tb-surface: var(--color-surface);
    --tb-ink: var(--color-text-primary);
    --tb-muted: var(--color-text-secondary);
    --tb-border: var(--color-border);
    --tb-accent: var(--color-accent);
    --tb-on-accent: var(--color-text-inverse);
    --tb-danger: var(--color-danger);
    --tb-radius: var(--radius-lg);
    --tb-radius-sm: var(--radius-md);
    --tb-font: var(--font-sans);
    --tb-mono: var(--font-mono, monospace);
    --tb-shadow: var(--shadow-card);
  }

  .hint {
    margin: 0;
    color: var(--color-text-secondary);
    font-size: 13px;
  }
  .hint.center {
    text-align: center;
  }
  .section-label {
    margin: 0;
    font-size: 11px;
    font-weight: 600;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    color: var(--color-text-secondary);
  }

  /* ---- Sidebar ----------------------------------------------------------- */
  .sidebar {
    display: flex;
    flex-direction: column;
    gap: var(--space-4);
    min-height: 0;
    padding: var(--space-4);
    background: var(--color-surface);
    border-right: 1px solid var(--color-border);
  }
  .brand {
    display: flex;
    align-items: center;
    gap: var(--space-3);
    padding: var(--space-1) var(--space-2);
  }
  .brand-mark {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 32px;
    height: 32px;
    border-radius: var(--radius-md);
    background: var(--color-accent);
    color: var(--color-text-inverse);
  }
  .brand-text {
    display: grid;
    line-height: 1.2;
  }
  .brand-text strong {
    font-size: 15px;
  }
  .brand-text span {
    font-size: 11px;
    color: var(--color-text-secondary);
  }

  .new-chat {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: var(--space-2);
    min-height: 38px;
    padding: 0 var(--space-4);
    border: none;
    border-radius: var(--radius-md);
    background: var(--color-accent);
    color: var(--color-text-inverse);
    font: inherit;
    font-size: 13px;
    font-weight: 600;
    cursor: pointer;
  }
  .new-chat:hover:not(:disabled) {
    filter: brightness(0.95);
  }
  .new-chat:disabled {
    opacity: 0.5;
    cursor: not-allowed;
  }

  .sidebar-scroll {
    flex: 1 1 auto;
    min-height: 0;
    overflow-y: auto;
    display: grid;
    gap: var(--space-3);
    align-content: start;
  }
  .nav-list {
    list-style: none;
    margin: 0;
    padding: 0;
    display: grid;
    gap: 2px;
  }
  .nav-row {
    display: flex;
    align-items: flex-start;
    gap: var(--space-3);
    width: 100%;
    padding: 8px 10px;
    background: transparent;
    border: none;
    border-radius: var(--radius-md);
    color: inherit;
    font: inherit;
    text-align: left;
    cursor: pointer;
  }
  .nav-row:hover {
    background: var(--color-surface-hover);
  }
  .nav-row.active {
    background: var(--color-accent-soft);
  }
  .nav-row.active .nav-title {
    color: var(--color-accent);
  }
  .nav-icon {
    display: inline-flex;
    color: var(--color-text-secondary);
    padding-top: 2px;
    flex: 0 0 auto;
  }
  .nav-row.active .nav-icon {
    color: var(--color-accent);
  }
  .nav-body {
    display: grid;
    gap: 1px;
    min-width: 0;
  }
  .nav-title {
    font-size: 13px;
    font-weight: 600;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .nav-sub {
    font-size: 11px;
    color: var(--color-text-secondary);
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  /* Hover-revealed session delete at the row's right edge. */
  .session-item {
    position: relative;
  }
  .session-del {
    position: absolute;
    top: 50%;
    right: 8px;
    transform: translateY(-50%);
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 20px;
    height: 20px;
    border: none;
    border-radius: 999px;
    background: transparent;
    color: var(--color-text-secondary);
    cursor: pointer;
    opacity: 0;
  }
  .session-item:hover .session-del,
  .session-del:focus-visible {
    opacity: 1;
  }
  .session-del:hover:not(:disabled) {
    color: var(--color-danger);
    background: color-mix(in srgb, var(--color-danger) 12%, transparent);
  }
  .session-del:disabled {
    cursor: default;
  }
  .nav-row.thread {
    padding: 7px 10px;
  }

  .user-card {
    display: flex;
    align-items: center;
    gap: var(--space-3);
    width: 100%;
    padding: var(--space-2) var(--space-3);
    background: transparent;
    border: 1px solid var(--color-border);
    border-radius: var(--radius-lg);
    color: inherit;
    font: inherit;
    text-align: left;
    cursor: pointer;
  }
  .user-card:hover {
    background: var(--color-surface-hover);
  }
  .user-card > svg {
    color: var(--color-text-secondary);
    flex: 0 0 auto;
  }
  .avatar {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 34px;
    height: 34px;
    border-radius: var(--radius-pill);
    background: var(--color-accent);
    color: var(--color-text-inverse);
    font-size: 14px;
    font-weight: 700;
    flex: 0 0 auto;
  }
  .avatar.large {
    width: 42px;
    height: 42px;
    font-size: 17px;
  }
  .user-meta {
    display: grid;
    gap: 0;
    min-width: 0;
    flex: 1;
    line-height: 1.3;
  }
  .user-meta strong {
    font-size: 13px;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .user-meta span {
    font-size: 11px;
    color: var(--color-text-secondary);
  }

  /* ---- /me popover --------------------------------------------------------- */
  .me-scrim {
    position: fixed;
    inset: 0;
    z-index: 40;
    background: transparent;
  }
  .me-pop {
    position: fixed;
    left: var(--space-4);
    bottom: 72px;
    z-index: 41;
    width: 300px;
    background: var(--color-surface);
    border: 1px solid var(--color-border);
    border-radius: var(--radius-lg);
    box-shadow: var(--shadow-card);
    padding: var(--space-4);
    display: grid;
    gap: var(--space-4);
  }
  .me-head {
    display: flex;
    align-items: center;
    gap: var(--space-3);
    padding-bottom: var(--space-3);
    border-bottom: 1px solid var(--color-border);
  }
  .me-id {
    display: grid;
    min-width: 0;
    flex: 1;
  }
  .me-profile {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 30px;
    height: 30px;
    border: 1px solid var(--color-border);
    border-radius: var(--radius-pill);
    background: transparent;
    color: var(--color-text-secondary);
    cursor: pointer;
    flex: 0 0 auto;
  }
  .me-profile:hover {
    color: var(--color-text-primary);
    background: var(--color-surface-hover);
  }
  .me-profile.on {
    border-color: var(--color-accent);
    color: var(--color-accent);
    background: color-mix(in srgb, var(--color-accent) 10%, transparent);
  }
  .me-id strong {
    font-size: 14px;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .me-id span {
    font-size: 12px;
    color: var(--color-text-secondary);
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .me-section {
    display: grid;
    gap: var(--space-2);
  }
  .segmented {
    display: flex;
    padding: 3px;
    border: 1px solid var(--color-border);
    border-radius: var(--radius-pill);
    background: var(--color-surface-alt);
  }
  .segment {
    flex: 1;
    padding: 6px 0;
    border: none;
    border-radius: var(--radius-pill);
    background: transparent;
    color: var(--color-text-secondary);
    font: inherit;
    font-size: 13px;
    font-weight: 500;
    cursor: pointer;
  }
  .segment.active {
    background: var(--color-surface);
    color: var(--color-text-primary);
    box-shadow: var(--shadow-card);
  }
  .style-list {
    display: grid;
    gap: 4px;
  }
  .style-row {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: var(--space-2);
    width: 100%;
    padding: 8px 10px;
    background: transparent;
    border: 1px solid var(--color-border);
    border-radius: var(--radius-md);
    color: inherit;
    font: inherit;
    text-align: left;
    cursor: pointer;
  }
  .style-row:hover {
    background: var(--color-surface-hover);
  }
  .style-row.active {
    border-color: var(--color-accent);
    background: var(--color-accent-soft);
  }
  .style-row > svg {
    color: var(--color-accent);
    flex: 0 0 auto;
  }
  .style-body {
    display: grid;
    gap: 0;
    min-width: 0;
  }
  .style-body strong {
    font-size: 13px;
  }
  .style-body span {
    font-size: 11px;
    color: var(--color-text-secondary);
  }
  .me-links {
    gap: 2px;
  }
  .me-link {
    display: flex;
    align-items: center;
    gap: var(--space-3);
    width: 100%;
    padding: 8px 10px;
    background: transparent;
    border: none;
    border-radius: var(--radius-md);
    color: inherit;
    font: inherit;
    font-size: 13px;
    text-align: left;
    cursor: pointer;
  }
  .me-link:hover {
    background: var(--color-surface-hover);
  }
  .me-link > svg {
    color: var(--color-text-secondary);
    flex: 0 0 auto;
  }
  .me-link.danger {
    color: var(--color-danger);
  }
  .me-link.danger > svg {
    color: var(--color-danger);
  }
  .me-link.danger:disabled {
    opacity: 0.6;
    cursor: default;
  }

  /* ---- Chat pane -------------------------------------------------------------- */
  .chat {
    display: flex;
    flex-direction: column;
    min-height: 0;
    min-width: 0;
    padding: var(--space-6) var(--space-8);
    gap: var(--space-4);
  }
  .banner {
    flex: 0 0 auto;
    padding: var(--space-3) var(--space-4);
    border-radius: var(--radius-md);
    border: 1px solid var(--color-border);
    font-size: 13px;
  }
  .banner.error {
    background: color-mix(in srgb, var(--color-danger) 10%, var(--color-surface));
    color: var(--color-danger);
    border-color: color-mix(in srgb, var(--color-danger) 30%, transparent);
  }
  .banner.notice {
    background: color-mix(in srgb, var(--color-success) 10%, var(--color-surface));
    color: var(--color-success);
    border-color: color-mix(in srgb, var(--color-success) 30%, transparent);
  }
  .empty {
    margin: auto;
    max-width: 460px;
    text-align: center;
    display: grid;
    gap: var(--space-2);
  }
  .empty h2 {
    margin: 0;
    font-size: 22px;
    font-weight: 600;
  }
  .chat-head {
    flex: 0 0 auto;
    padding-bottom: var(--space-3);
    border-bottom: 1px solid var(--color-border);
  }
  .chat-head h1 {
    margin: 0;
    font-size: 20px;
    font-weight: 600;
    line-height: 1.3;
  }
  .chat-head .hint strong {
    color: var(--color-text-primary);
    font-weight: 600;
  }

  .messages {
    flex: 1 1 auto;
    min-height: 0;
    overflow-y: auto;
    display: grid;
    gap: var(--space-4);
    align-content: start;
    padding: var(--space-2) 0;
    max-width: 820px;
    width: 100%;
    margin: 0 auto;
  }
  .row {
    display: flex;
    gap: var(--space-3);
    align-items: flex-start;
  }
  .row.user {
    justify-content: flex-end;
  }
  .peer {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 30px;
    height: 30px;
    border-radius: var(--radius-pill);
    background: var(--color-button-dark);
    color: var(--color-surface);
    font-size: 12px;
    font-weight: 700;
    flex: 0 0 auto;
  }
  .bubble {
    max-width: 76%;
    padding: var(--space-3) var(--space-4);
    border-radius: var(--radius-lg);
    font-size: 14px;
    white-space: pre-wrap;
    word-break: break-word;
  }
  .bubble.user {
    background: var(--color-accent-soft);
    border: 1px solid color-mix(in srgb, var(--color-accent) 25%, transparent);
    border-bottom-right-radius: var(--radius-sm);
  }
  .bubble.assistant {
    background: var(--color-surface);
    border: 1px solid var(--color-border);
    border-bottom-left-radius: var(--radius-sm);
  }
  /* The bubble's width cap moves onto the stack so the thumbs sit under the
     bubble without widening the row. */
  .reply-stack {
    display: flex;
    flex-direction: column;
    align-items: flex-start;
    gap: 2px;
    max-width: 76%;
    min-width: 0;
  }
  .reply-stack .bubble {
    max-width: 100%;
  }
  .thumbs {
    display: flex;
    gap: 2px;
    padding-left: var(--space-2);
    /* Idle thumbs stay out of the way; a recorded verdict always shows. */
    opacity: 0;
    transition: opacity 0.15s ease;
  }
  .row.assistant:hover .thumbs,
  .thumbs:focus-within,
  .thumbs:has(.thumb.on) {
    opacity: 1;
  }
  .thumb {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 24px;
    height: 24px;
    border: 1px solid transparent;
    border-radius: var(--radius-sm);
    background: transparent;
    color: var(--color-text-muted);
    cursor: pointer;
    transition: color 0.12s ease, background 0.12s ease, border-color 0.12s ease;
  }
  .thumb:hover:not(:disabled) {
    background: var(--color-surface-alt);
    border-color: var(--color-border);
    color: var(--color-text);
  }
  .thumb:disabled {
    cursor: progress;
    opacity: 0.55;
  }
  .thumb.on {
    color: var(--color-accent);
    background: var(--color-accent-soft);
    border-color: color-mix(in srgb, var(--color-accent) 25%, transparent);
  }
  .caret {
    color: var(--color-accent);
    animation: std-blink 1s step-end infinite;
    margin-left: 1px;
  }
  @keyframes std-blink {
    50% {
      opacity: 0;
    }
  }
  .bubble.typing {
    display: inline-flex;
    gap: 4px;
    padding: var(--space-4) var(--space-4);
  }
  .bubble.typing span {
    width: 6px;
    height: 6px;
    border-radius: var(--radius-pill);
    background: var(--color-text-secondary);
    animation: std-dot 1.2s infinite ease-in-out;
  }
  .bubble.typing span:nth-child(2) {
    animation-delay: 0.15s;
  }
  .bubble.typing span:nth-child(3) {
    animation-delay: 0.3s;
  }
  @keyframes std-dot {
    0%, 80%, 100% {
      opacity: 0.3;
      transform: translateY(0);
    }
    40% {
      opacity: 1;
      transform: translateY(-3px);
    }
  }
  .chips {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 6px;
  }
  .chip {
    display: inline-flex;
    align-items: center;
    gap: 5px;
    padding: 3px 10px;
    border-radius: var(--radius-pill);
    background: color-mix(in srgb, var(--color-text-secondary) 14%, transparent);
    color: var(--color-text-secondary);
    font-size: 12px;
    font-weight: 500;
  }
  .chip.tool {
    background: var(--color-accent-soft);
    color: var(--color-accent);
  }
  .spinner {
    width: 12px;
    height: 12px;
    border: 2px solid color-mix(in srgb, var(--color-accent) 30%, transparent);
    border-top-color: var(--color-accent);
    border-radius: 50%;
    animation: std-spin 0.7s linear infinite;
  }
  @keyframes std-spin {
    to {
      transform: rotate(360deg);
    }
  }

  /* Markdown in assistant bubbles */
  .markdown {
    white-space: normal;
  }
  .markdown :global(p) {
    margin: 0 0 0.5em;
  }
  .markdown :global(p:last-child) {
    margin-bottom: 0;
  }
  .markdown :global(ul),
  .markdown :global(ol) {
    margin: 0 0 0.5em;
    padding-left: 1.4em;
  }
  .markdown :global(h1),
  .markdown :global(h2),
  .markdown :global(h3),
  .markdown :global(h4) {
    font-weight: 700;
    line-height: 1.3;
    margin: 0.7em 0 0.3em;
  }
  .markdown :global(h1) {
    font-size: 1.4em;
  }
  .markdown :global(h2) {
    font-size: 1.25em;
  }
  .markdown :global(h3) {
    font-size: 1.1em;
  }
  .markdown :global(code) {
    font-family: var(--font-mono, monospace);
    font-size: 0.88em;
    background: color-mix(in srgb, currentColor 10%, transparent);
    padding: 0.1em 0.35em;
    border-radius: 4px;
  }
  .markdown :global(pre) {
    margin: 0 0 0.5em;
    padding: 0.6em 0.8em;
    overflow-x: auto;
    background: color-mix(in srgb, currentColor 8%, transparent);
    border-radius: var(--radius-md);
  }
  .markdown :global(pre code) {
    background: none;
    padding: 0;
  }
  .markdown :global(blockquote) {
    margin: 0 0 0.5em;
    padding-left: 0.8em;
    border-left: 3px solid var(--color-border);
    color: var(--color-text-secondary);
  }
  .markdown :global(a) {
    color: var(--color-link);
    text-decoration: underline;
  }

  /* ---- Composer ------------------------------------------------------------------ */
  .composer-zone {
    flex: 0 0 auto;
    max-width: 820px;
    width: 100%;
    margin: 0 auto;
    display: grid;
    gap: var(--space-2);
  }
  .file-input {
    display: none;
  }
  .attach-error {
    margin: 0;
    font-size: 12px;
    color: var(--color-danger);
  }
  .attach-row {
    display: flex;
    flex-wrap: wrap;
    gap: var(--space-2);
  }
  .attach-chip {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    padding: 4px 6px 4px 10px;
    border: 1px solid var(--color-border);
    border-radius: var(--radius-pill);
    background: var(--color-surface);
    font-size: 12px;
    color: var(--color-text-primary);
    max-width: 260px;
  }
  .attach-chip > svg {
    color: var(--color-accent);
    flex: 0 0 auto;
  }
  .attach-name {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .attach-size {
    color: var(--color-text-secondary);
    font-size: 11px;
    flex: 0 0 auto;
  }
  .attach-remove {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 18px;
    height: 18px;
    border: none;
    border-radius: var(--radius-pill);
    background: transparent;
    color: var(--color-text-secondary);
    cursor: pointer;
    flex: 0 0 auto;
  }
  .attach-remove:hover {
    background: var(--color-surface-hover);
    color: var(--color-danger);
  }
  .attach-btn {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 34px;
    height: 34px;
    border: none;
    border-radius: var(--radius-md);
    background: transparent;
    color: var(--color-text-secondary);
    cursor: pointer;
    flex: 0 0 auto;
    align-self: flex-end;
    margin-bottom: 2px;
  }
  .attach-btn:hover:not(:disabled) {
    background: var(--color-surface-hover);
    color: var(--color-text-primary);
  }
  .attach-btn:disabled {
    opacity: 0.4;
    cursor: not-allowed;
  }
  /* Filename chips rendered inside user bubbles (historic + pending). */
  .file-chips {
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
    margin-top: 8px;
    /* Bubbles are pre-wrap; template whitespace must not become flex items. */
    white-space: normal;
  }
  .file-chip {
    display: inline-flex;
    align-items: center;
    gap: 5px;
    padding: 3px 10px;
    border-radius: var(--radius-pill);
    background: color-mix(in srgb, var(--color-accent) 14%, transparent);
    color: var(--color-accent);
    font-size: 11px;
    font-weight: 600;
    max-width: 240px;
  }
  .file-chip > svg {
    flex: 0 0 auto;
  }
  .composer {
    display: flex;
    align-items: flex-end;
    gap: var(--space-3);
    padding: var(--space-2) var(--space-2) var(--space-2) var(--space-2);
    background: var(--color-surface);
    border: 1px solid var(--color-border);
    border-radius: var(--radius-lg);
    box-shadow: var(--shadow-card);
  }
  .composer:focus-within {
    border-color: var(--color-accent);
  }
  .composer-input {
    flex: 1;
    background: transparent;
    border: none;
    font: inherit;
    font-size: 14px;
    line-height: 1.5;
    color: var(--color-text-primary);
    resize: none;
    min-height: 24px;
    max-height: 150px;
    padding: 7px 0;
  }
  .composer-input::placeholder {
    color: var(--color-text-secondary);
  }
  .composer-input:focus {
    outline: none;
  }
  .send {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 38px;
    height: 38px;
    border: none;
    border-radius: var(--radius-md);
    background: var(--color-button-dark);
    color: var(--color-text-inverse);
    cursor: pointer;
    flex: 0 0 auto;
  }
  .send:hover:not(:disabled) {
    filter: brightness(1.15);
  }
  .send:disabled {
    opacity: 0.4;
    cursor: not-allowed;
  }

  /* ---- Right rail ------------------------------------------------------------------ */
  .rail {
    min-height: 0;
    overflow-y: auto;
    padding: var(--space-6) var(--space-4);
    display: grid;
    gap: var(--space-4);
    align-content: start;
    border-left: 1px solid var(--color-border);
    background: var(--color-surface);
  }
  .card {
    display: grid;
    gap: var(--space-3);
    padding: var(--space-4);
    border: 1px solid var(--color-border);
    border-radius: var(--radius-lg);
    background: var(--color-surface);
  }
  .card h3 {
    margin: 0;
    font-size: 13px;
    font-weight: 700;
    letter-spacing: 0.04em;
  }
  .app-list {
    display: grid;
    gap: var(--space-2);
  }
  .app-row {
    display: flex;
    align-items: center;
    gap: var(--space-3);
    width: 100%;
    padding: var(--space-2) var(--space-3);
    border: 1px solid var(--color-border);
    border-radius: var(--radius-md);
    background: transparent;
    color: inherit;
    font: inherit;
    text-align: left;
    cursor: pointer;
  }
  .app-row:hover {
    background: var(--color-surface-hover);
  }
  .app-icon {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 28px;
    height: 28px;
    border-radius: var(--radius-md);
    background: var(--color-accent-soft);
    color: var(--color-accent);
    flex: 0 0 auto;
  }
  .app-meta {
    display: grid;
    gap: 0;
    min-width: 0;
  }
  .app-meta strong {
    font-size: 13px;
  }
  .app-meta span {
    font-size: 11px;
    color: var(--color-text-secondary);
  }

  /* ---- Responsive -------------------------------------------------------------------- */
  @media (max-width: 1180px) {
    .std {
      grid-template-columns: 250px minmax(0, 1fr);
    }
    .rail {
      display: none;
    }
  }
  @media (max-width: 780px) {
    .std {
      grid-template-columns: 1fr;
      grid-template-rows: auto minmax(0, 1fr);
      height: auto;
      min-height: 100vh;
    }
    .sidebar {
      border-right: none;
      border-bottom: 1px solid var(--color-border);
      max-height: 320px;
    }
    .chat {
      padding: var(--space-4);
    }
    .bubble {
      max-width: 88%;
    }
    .me-pop {
      left: var(--space-4);
      right: var(--space-4);
      width: auto;
    }
  }
</style>
