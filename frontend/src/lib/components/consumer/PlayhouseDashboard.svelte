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

  /** Each toy-box tool gets its own pastel hue, matching the agent chips. */
  const toyHues = ['tangerine', 'blueberry', 'mint', 'bubblegum'] as const;

  const userInitial = $derived(
    (user?.full_name?.[0] ?? user?.email?.[0] ?? '?').toUpperCase()
  );
  const firstName = $derived(
    user?.full_name?.trim().split(/\s+/)[0] || user?.email?.split('@')[0] || 'friend'
  );

  let meOpen = $state(false);
  /** The /me modal doubles as a small profile editor. */
  let meView = $state<'settings' | 'profile'>('settings');
  let signingOut = $state(false);

  async function handleSignOut() {
    signingOut = true;
    await signOut();
  }

  /** Rotating pastel hues so each agent bubble gets its own colour. */
  const bubbleHues = ['tangerine', 'blueberry', 'mint', 'bubblegum', 'grape'] as const;
  function hueFor(i: number): (typeof bubbleHues)[number] {
    return bubbleHues[i % bubbleHues.length];
  }

  /** Keep thread titles short enough that the session list never needs to scroll sideways. */
  const THREAD_LABEL_MAX = 25;
  function shortLabel(label: string): string {
    return label.length > THREAD_LABEL_MAX ? `${label.slice(0, THREAD_LABEL_MAX).trimEnd()}...` : label;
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

<div class="play">
  <div class="play-frame">
    <!-- Sidebar: agents + sessions -------------------------------------------- -->
    <aside class="clay side">
      <div class="side-brand">
        <span class="brand-blob" aria-hidden="true">
          <svg width="22" height="22" viewBox="0 0 24 24" fill="none">
            <path
              d="M12 3c4.97 0 9 3.58 9 8s-4.03 8-9 8c-.9 0-1.77-.11-2.58-.32L5 20.5l1.1-3.3C4.8 15.8 3 13.55 3 11c0-4.42 4.03-8 9-8Z"
              stroke="currentColor"
              stroke-width="2.2"
              stroke-linejoin="round"
            />
          </svg>
        </span>
        <div>
          <strong class="brand-name">Vantage</strong>
          <span class="brand-tag">playhouse</span>
        </div>
      </div>

      <h2 class="side-heading">Your agents</h2>
      {#if chat.workspaces.length === 0}
        <p class="soft-note">
          No agents in the toy box yet! Ask an administrator to add your group to a workspace.
        </p>
      {:else}
        <ul class="agent-list">
          {#each chat.workspaces as ws, i (ws.id)}
            <li>
              <button
                type="button"
                class="agent-chip hue-{hueFor(i)}"
                class:active={chat.activeWorkspaceId === ws.id}
                onclick={() => chat.selectWorkspace(ws.id)}
              >
                <span class="agent-bubble" aria-hidden="true">{ws.name[0]?.toUpperCase() ?? '?'}</span>
                <span class="agent-meta">
                  <span class="agent-name">{ws.name}</span>
                  {#if ws.description}
                    <span class="agent-desc">{ws.description}</span>
                  {/if}
                </span>
              </button>
            </li>
          {/each}
        </ul>
      {/if}

      <div class="side-sessions">
        <div class="side-sessions-head">
          <h2 class="side-heading">Chats</h2>
          <button
            type="button"
            class="squish-btn small"
            onclick={() => chat.startNewSession()}
            disabled={!chat.activeWorkspaceId}
          >
            + New
          </button>
        </div>
        {#if !chat.activeWorkspaceId}
          <p class="soft-note">Pick an agent first!</p>
        {:else if chat.loadingThreads}
          <p class="soft-note">Fetching your chats…</p>
        {:else if chat.threads.length === 0}
          <p class="soft-note">No chats yet — say hi below!</p>
        {:else}
          <ul class="session-list">
            {#each chat.threads as thread (thread.id)}
              <li class="session-item">
                <button
                  type="button"
                  class="session-pill"
                  class:active={chat.activeThreadId === thread.id}
                  onclick={() => chat.openThread(thread.id)}
                  title={thread.label}
                >
                  <span class="session-label">{shortLabel(thread.label)}</span>
                  <span class="session-time">{relativeTime(thread.last_used)}</span>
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
    </aside>

    <!-- Chat card ---------------------------------------------------------------- -->
    <main class="clay board">
      <header class="board-head">
        <div class="board-title">
          <h1>
            {#if chat.activeWorkspace}
              {chat.activeThread?.label ?? `Hi ${firstName}!`}
            {:else}
              Hi {firstName}!
            {/if}
          </h1>
          {#if chat.activeWorkspace}
            <span class="board-sub">
              chatting with <strong>{chat.activeWorkspace.name}</strong>
              {#if chat.activeThread}
                · {relativeTime(chat.activeThread.last_used)}
              {/if}
            </span>
          {:else}
            <span class="board-sub">pick an agent to start playing</span>
          {/if}
        </div>

        <button
          class="me-bubble"
          type="button"
          aria-haspopup="dialog"
          aria-expanded={meOpen}
          aria-label="Account menu"
          onclick={() => {
            meOpen = !meOpen;
            meView = 'settings';
          }}
        >
          {userInitial}
        </button>
      </header>

      {#if loadError}
        <div class="uh-oh">Uh oh — couldn't load your agents. {loadError}</div>
      {/if}
      {#if chat.errorMessage}
        <div class="uh-oh">{chat.errorMessage}</div>
      {/if}
      {#if chat.noticeMessage}
        <div class="yay" role="status">{chat.noticeMessage}</div>
      {/if}

      {#if !chat.activeWorkspace}
        <div class="board-empty">
          <span class="empty-blob" aria-hidden="true">
            <svg width="42" height="42" viewBox="0 0 24 24" fill="none">
              <circle cx="9" cy="10" r="1.6" fill="currentColor" />
              <circle cx="15" cy="10" r="1.6" fill="currentColor" />
              <path d="M8.5 15c1 1.2 2.2 1.8 3.5 1.8s2.5-.6 3.5-1.8" stroke="currentColor" stroke-width="2" stroke-linecap="round" />
              <path
                d="M12 3c4.97 0 9 3.58 9 8s-4.03 8-9 8c-.9 0-1.77-.11-2.58-.32L5 20.5l1.1-3.3C4.8 15.8 3 13.55 3 11c0-4.42 4.03-8 9-8Z"
                stroke="currentColor"
                stroke-width="2"
                stroke-linejoin="round"
              />
            </svg>
          </span>
          <h2>Choose a buddy to chat with</h2>
          <p class="soft-note">Your agents live in the left panel — tap one to open the chat.</p>
        </div>
      {:else}
        <div class="bubbles" bind:this={chat.messagesEl}>
          {#if chat.loadingMessages}
            <p class="soft-note center">Unpacking the conversation…</p>
          {:else if chat.messages.length === 0 && !chat.pendingUser}
            <p class="soft-note center">It's quiet in here… say hello!</p>
          {/if}

          {#each chat.messages as msg (msg.id)}
            {#if msg.role === 'user'}
              {@const parsed = parseUserContent(msg.content)}
              <div class="bubble-row me-row">
                <div class="chat-bubble mine">{parsed.text}{#if parsed.attachments.length > 0}<span class="file-chips">
                      {#each parsed.attachments as name (name)}
                        <span class="file-chip">
                          <svg width="11" height="11" viewBox="0 0 24 24" fill="none" aria-hidden="true">
                            <path d="m21.44 11.05-9.19 9.19a6 6 0 0 1-8.49-8.49l8.57-8.57A4 4 0 1 1 18 8.84l-8.59 8.57a2 2 0 0 1-2.83-2.83l8.49-8.48" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" />
                          </svg>
                          {name}
                        </span>
                      {/each}
                    </span>{/if}</div>
              </div>
            {:else if msg.role === 'assistant'}
              {@const rating = chat.ratingFor(msg.id)}
              <div class="bubble-row">
                <span class="peer-bubble" aria-hidden="true">{chat.activeWorkspace.name[0]?.toUpperCase()}</span>
                <div class="reply-stack">
                  <!-- eslint-disable-next-line svelte/no-at-html-tags -->
                  <div class="chat-bubble theirs markdown">{@html renderMarkdown(msg.content)}</div>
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
                        <path d="M7 22V10m0 0 5-8a3 3 0 0 1 3 3v4h5a2 2 0 0 1 2 2.4l-1.8 9A2 2 0 0 1 18.2 22H7Z" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round" />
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
                        <path d="M17 2v12m0 0-5 8a3 3 0 0 1-3-3v-4H4a2 2 0 0 1-2-2.4l1.8-9A2 2 0 0 1 5.8 2H17Z" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round" />
                      </svg>
                    </button>
                  </div>
                </div>
              </div>
            {/if}
          {/each}

          {#if chat.pendingUser}
            <div class="bubble-row me-row">
              <div class="chat-bubble mine">{chat.pendingUser}{#if chat.pendingAttachmentNames.length > 0}<span class="file-chips">
                    {#each chat.pendingAttachmentNames as name (name)}
                      <span class="file-chip">
                        <svg width="11" height="11" viewBox="0 0 24 24" fill="none" aria-hidden="true">
                          <path d="m21.44 11.05-9.19 9.19a6 6 0 0 1-8.49-8.49l8.57-8.57A4 4 0 1 1 18 8.84l-8.59 8.57a2 2 0 0 1-2.83-2.83l8.49-8.48" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" />
                        </svg>
                        {name}
                      </span>
                    {/each}
                  </span>{/if}</div>
            </div>
            <div class="bubble-row">
              <span class="peer-bubble" aria-hidden="true">{chat.activeWorkspace.name[0]?.toUpperCase()}</span>
              {#if chat.streamingText}
                <!-- eslint-disable-next-line svelte/no-at-html-tags -->
                <div class="chat-bubble theirs markdown">{@html renderMarkdown(chat.streamingText)}<span class="wiggle-cursor">●</span></div>
              {:else if chat.stepIndicators.length > 0}
                <div class="chat-bubble theirs">
                  <div class="busy-chips">
                    {#each chat.stepIndicators as chip, i (i)}
                      {#if chip.type === 'status'}
                        <span class="busy-chip">{chip.text}</span>
                      {:else}
                        <span class="busy-chip tool">
                          <svg width="11" height="11" viewBox="0 0 24 24" fill="none" aria-hidden="true">
                            <path d="m3 21 6-6m6-12-9 9 3 3 9-9-3-3Z" stroke="currentColor" stroke-width="2.4" stroke-linejoin="round" />
                          </svg>
                          {chip.label}
                        </span>
                      {/if}
                    {/each}
                  </div>
                </div>
              {:else}
                <div class="chat-bubble theirs thinking">
                  <span></span><span></span><span></span>
                </div>
              {/if}
            </div>
          {/if}
        </div>

        <div class="playmposer-zone">
          {#if chat.attachmentError}
            <p class="attach-error" role="alert">{chat.attachmentError}</p>
          {/if}
          {#if chat.attachments.length > 0}
            <div class="attach-row">
              {#each chat.attachments as att, i (att.name + att.size)}
                <span class="attach-chip">
                  <svg width="12" height="12" viewBox="0 0 24 24" fill="none" aria-hidden="true">
                    <path d="m21.44 11.05-9.19 9.19a6 6 0 0 1-8.49-8.49l8.57-8.57A4 4 0 1 1 18 8.84l-8.59 8.57a2 2 0 0 1-2.83-2.83l8.49-8.48" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" />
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
                      <path d="M6 6l12 12M18 6 6 18" stroke="currentColor" stroke-width="3" stroke-linecap="round" />
                    </svg>
                  </button>
                </span>
              {/each}
            </div>
          {/if}
          <form
            class="playmposer"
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
              class="attach-blob"
              aria-label="Fork this chat into a new session"
              title="Fork this chat into a new session"
              onclick={() => void chat.forkThread()}
              disabled={!chat.activeThreadId || chat.sending || chat.forking || chat.messages.length === 0}
            >
              <svg width="17" height="17" viewBox="0 0 24 24" fill="none" aria-hidden="true">
                <circle cx="6" cy="6" r="2.2" stroke="currentColor" stroke-width="2.2" />
                <circle cx="18" cy="6" r="2.2" stroke="currentColor" stroke-width="2.2" />
                <circle cx="12" cy="18" r="2.2" stroke="currentColor" stroke-width="2.2" />
                <path d="M6 8.4v.8a3 3 0 0 0 3 3h6a3 3 0 0 0 3-3v-.8M12 12.2v3.4" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" />
              </svg>
            </button>
            <button
              type="button"
              class="attach-blob"
              aria-label="Attach files (PDF, images, text — max 5, 5 MB each)"
              title="Attach files (PDF, images, text — max 5, 5 MB each)"
              onclick={() => fileInput?.click()}
              disabled={!chat.activeWorkspaceId || chat.sending}
            >
              <svg width="17" height="17" viewBox="0 0 24 24" fill="none" aria-hidden="true">
                <path d="m21.44 11.05-9.19 9.19a6 6 0 0 1-8.49-8.49l8.57-8.57A4 4 0 1 1 18 8.84l-8.59 8.57a2 2 0 0 1-2.83-2.83l8.49-8.48" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" />
              </svg>
            </button>
            <textarea
              class="playmposer-input"
              placeholder="Type something fun…"
              bind:value={chat.composer}
              onkeydown={(e) => chat.onComposerKeydown(e)}
              rows="1"
              disabled={!chat.activeWorkspaceId || chat.sending}
            ></textarea>
            <button
              type="submit"
              class="send-blob"
              aria-label="Send"
              disabled={(!chat.composer.trim() && chat.attachments.length === 0) ||
                chat.sending ||
                !chat.activeWorkspaceId}
            >
              <svg width="20" height="20" viewBox="0 0 24 24" fill="none" aria-hidden="true">
                <path
                  d="M4 12 20 4l-4 16-4-7-8-1Z"
                  stroke="currentColor"
                  stroke-width="2.2"
                  stroke-linejoin="round"
                />
              </svg>
            </button>
          </form>
        </div>
      {/if}
    </main>

    <!-- Toy box: tools & apps ------------------------------------------------------ -->
    <aside class="clay toybox">
      <h2 class="side-heading">Toy Box</h2>
      <nav class="app-stack">
        {#each TOY_TOOLS as tool, i (tool.id)}
          <button type="button" class="app-btn" onclick={() => toybox.open(tool.id)}>
            <span class="app-dot hue-{toyHues[i % toyHues.length]}" aria-hidden="true">
              {#if tool.id === 'humanizer'}
                <svg width="13" height="13" viewBox="0 0 24 24" fill="none">
                  <circle cx="12" cy="12" r="9" stroke="currentColor" stroke-width="2.2" />
                  <circle cx="9" cy="10" r="1.3" fill="currentColor" />
                  <circle cx="15" cy="10" r="1.3" fill="currentColor" />
                  <path d="M8.8 14.5c.9 1 2 1.5 3.2 1.5s2.3-.5 3.2-1.5" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" />
                </svg>
              {:else if tool.id === 'visualizer'}
                <svg width="13" height="13" viewBox="0 0 24 24" fill="none">
                  <path d="M5 20V10m7 10V4m7 16v-7" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" />
                </svg>
              {:else if tool.id === 'summarizer'}
                <svg width="13" height="13" viewBox="0 0 24 24" fill="none">
                  <path d="M4 6h16M4 11h11M4 16h7" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" />
                </svg>
              {:else}
                <svg width="13" height="13" viewBox="0 0 24 24" fill="none">
                  <path d="M5 4h10l4 4v12H5V4Z" stroke="currentColor" stroke-width="2.2" stroke-linejoin="round" />
                  <path d="M12 9v7m0 0-2.5-2.5M12 16l2.5-2.5" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" />
                </svg>
              {/if}
            </span>
            {tool.label}
          </button>
        {/each}
      </nav>

      <h2 class="side-heading">My Artifacts</h2>
      <ArtifactsGrid {artifacts} />

      <div class="toybox-footer">
        <span class="footer-face" aria-hidden="true">
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none">
            <circle cx="12" cy="12" r="9" stroke="currentColor" stroke-width="2.2" />
            <circle cx="9" cy="10" r="1.3" fill="currentColor" />
            <circle cx="15" cy="10" r="1.3" fill="currentColor" />
            <path d="M8.8 14.5c.9 1 2 1.5 3.2 1.5s2.3-.5 3.2-1.5" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" />
          </svg>
        </span>
        <span>Have a lovely session!</span>
      </div>
    </aside>
  </div>

  <ToyBoxPanel {toybox} />

  <!-- /me modal --------------------------------------------------------------------- -->
  {#if meOpen}
    <!-- Card is a *sibling* of the scrim (like the other shells): nested,
         every click inside the card would bubble into the scrim's close. -->
    <div
      class="me-scrim"
      role="presentation"
      onclick={() => (meOpen = false)}
      onkeydown={(e) => {
        if (e.key === 'Escape') meOpen = false;
      }}
    ></div>
    <div class="me-card clay" role="dialog" aria-label="Account menu">
        <header class="me-head">
          <span class="me-avatar">{userInitial}</span>
          <div>
            <strong>{user?.full_name ?? user?.email ?? 'You'}</strong>
            <span class="soft-note">{user?.email ?? ''}</span>
          </div>
          <button
            class="me-close me-profile"
            class:on={meView === 'profile'}
            type="button"
            aria-label={meView === 'profile' ? 'Back to settings' : 'Edit profile'}
            aria-pressed={meView === 'profile'}
            onclick={() => (meView = meView === 'profile' ? 'settings' : 'profile')}
          >
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" aria-hidden="true">
              <circle cx="12" cy="8" r="3.4" stroke="currentColor" stroke-width="2.2" />
              <path d="M5 20a7 7 0 0 1 14 0" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" />
            </svg>
          </button>
          <button class="me-close" type="button" aria-label="Close" onclick={() => (meOpen = false)}>
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" aria-hidden="true">
              <path d="M6 6l12 12M18 6 6 18" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" />
            </svg>
          </button>
        </header>

        {#if meView === 'profile'}
        <section class="me-block">
          <h3 class="me-title">Profile</h3>
          <ProfileForm {user} />
        </section>
        {:else}
        <section class="me-block">
          <h3 class="me-title">Mood</h3>
          <div class="me-mode-row">
            {#each MODE_NAMES as mode (mode)}
              <button
                type="button"
                class="mode-pill"
                class:active={themePreferences.mode === mode}
                onclick={() => themePreferences.setMode(mode)}
              >
                {mode === 'light' ? 'Sunny' : 'Cozy dark'}
              </button>
            {/each}
          </div>
        </section>

        <section class="me-block">
          <h3 class="me-title">Dashboard style</h3>
          <div class="me-style-stack">
            {#each CONSUMER_STYLES as s (s)}
              <button
                type="button"
                class="style-pill"
                class:active={s === style}
                onclick={() => onStyleChange(s)}
              >
                <strong>{CONSUMER_STYLE_META[s].label}</strong>
                <span>{CONSUMER_STYLE_META[s].tagline}</span>
              </button>
            {/each}
          </div>
        </section>
        {/if}

        <section class="me-block me-actions">
          <button class="squish-btn bye" type="button" onclick={handleSignOut} disabled={signingOut}>
            {signingOut ? 'Waving goodbye…' : 'Log out'}
          </button>
        </section>
    </div>
  {/if}
</div>

<style>
  .play {
    /* Scoped clay palette — independent from the global console tokens so
       nothing here leaks into the admin/ML/DE dashboards. */
    --p-bg: #fff3e2;
    --p-bg-spot: #ffe8cf;
    --p-surface: #fffdfa;
    --p-ink: #46372e;
    --p-muted: #a08c7d;
    --p-line: #f3ddc2;
    --p-tangerine: #f97316;
    --p-tangerine-soft: #ffe1c7;
    --p-blueberry: #2563eb;
    --p-blueberry-soft: #dbe7ff;
    --p-mint: #10b981;
    --p-mint-soft: #d3f5e8;
    --p-bubblegum: #ec4899;
    --p-bubblegum-soft: #fcdcec;
    --p-grape: #8b5cf6;
    --p-grape-soft: #e9dfff;
    --p-danger: #dc2626;
    --p-round: 'Fredoka', 'Nunito', system-ui, sans-serif;
    --p-body: 'Nunito', system-ui, sans-serif;
    --p-clay-shadow:
      0 6px 0 rgba(70, 55, 46, 0.08),
      0 14px 30px rgba(70, 55, 46, 0.1),
      inset 0 -4px 0 rgba(70, 55, 46, 0.05),
      inset 0 2px 0 rgba(255, 255, 255, 0.85);

    /* Toy-box panel theme: clay — big radii, playful hues. */
    --tb-surface: var(--p-surface);
    --tb-ink: var(--p-ink);
    --tb-muted: var(--p-muted);
    --tb-border: var(--p-line);
    --tb-border-width: 3px;
    --tb-accent: var(--p-tangerine);
    --tb-on-accent: #fff;
    --tb-danger: var(--p-danger);
    --tb-radius: 26px;
    --tb-radius-sm: 14px;
    --tb-font: var(--p-body);
    --tb-head-font: var(--p-round);
    --tb-shadow: var(--p-clay-shadow);
    --tb-scrim: rgba(70, 55, 46, 0.4);
    --tb-chart-1: var(--p-tangerine);
    --tb-chart-2: var(--p-blueberry);
    --tb-chart-3: var(--p-mint);
    --tb-chart-4: var(--p-bubblegum);
    --tb-chart-5: var(--p-grape);

    height: 100vh;
    background:
      radial-gradient(circle at 12% 18%, var(--p-bg-spot) 0, transparent 32%),
      radial-gradient(circle at 88% 78%, var(--p-bg-spot) 0, transparent 30%),
      var(--p-bg);
    color: var(--p-ink);
    font-family: var(--p-body);
    font-size: 14.5px;
    line-height: 1.55;
    overflow: hidden;
  }
  :global([data-mode='dark']) .play {
    --p-bg: #251a2e;
    --p-bg-spot: #2f2140;
    --p-surface: #322644;
    --p-ink: #f4ecff;
    --p-muted: #b3a4c4;
    --p-line: #453458;
    --p-tangerine-soft: #4a3020;
    --p-blueberry: #7ea4ff;
    --p-blueberry-soft: #26314f;
    --p-mint: #4ade80;
    --p-mint-soft: #1d3b30;
    --p-bubblegum-soft: #46243a;
    --p-grape-soft: #3a2c55;
    --p-clay-shadow:
      0 6px 0 rgba(0, 0, 0, 0.28),
      0 14px 30px rgba(0, 0, 0, 0.35),
      inset 0 -4px 0 rgba(0, 0, 0, 0.2),
      inset 0 2px 0 rgba(255, 255, 255, 0.06);
  }

  .play-frame {
    display: grid;
    grid-template-columns: 300px minmax(0, 1fr) 250px;
    gap: 20px;
    height: 100%;
    padding: 20px;
  }

  .clay {
    background: var(--p-surface);
    border-radius: 26px;
    box-shadow: var(--p-clay-shadow);
  }

  .soft-note {
    margin: 0;
    font-size: 13px;
    color: var(--p-muted);
  }
  .soft-note.center {
    text-align: center;
  }

  /* ---- Sidebar ------------------------------------------------------------ */
  .side {
    display: flex;
    flex-direction: column;
    gap: 14px;
    padding: 22px;
    min-height: 0;
  }
  .side-brand {
    display: flex;
    align-items: center;
    gap: 12px;
    margin-bottom: 4px;
  }
  .brand-blob {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 44px;
    height: 44px;
    border-radius: 16px;
    background: var(--p-tangerine);
    color: #fff;
    box-shadow:
      0 5px 0 rgba(70, 55, 46, 0.12),
      inset 0 2px 0 rgba(255, 255, 255, 0.35);
  }
  .brand-name {
    display: block;
    font-family: var(--p-round);
    font-size: 20px;
    font-weight: 600;
    line-height: 1.1;
  }
  .brand-tag {
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 0.14em;
    text-transform: uppercase;
    color: var(--p-tangerine);
  }
  .side-heading {
    margin: 0;
    font-family: var(--p-round);
    font-size: 15px;
    font-weight: 600;
    color: var(--p-muted);
  }

  .agent-list {
    list-style: none;
    margin: 0;
    padding: 0;
    display: grid;
    gap: 10px;
  }
  .agent-chip {
    display: flex;
    align-items: center;
    gap: 12px;
    width: 100%;
    padding: 10px;
    background: var(--p-surface);
    border: 3px solid var(--p-line);
    border-radius: 20px;
    color: inherit;
    font: inherit;
    text-align: left;
    cursor: pointer;
    transition:
      transform 180ms cubic-bezier(0.34, 1.56, 0.64, 1),
      border-color 180ms ease;
  }
  .agent-chip:hover {
    transform: translateY(-2px);
  }
  .agent-chip:active {
    transform: scale(0.97);
  }
  .agent-bubble {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 42px;
    height: 42px;
    border-radius: 16px;
    font-family: var(--p-round);
    font-size: 18px;
    font-weight: 600;
    color: #fff;
    flex: 0 0 auto;
    box-shadow: inset 0 2px 0 rgba(255, 255, 255, 0.35), inset 0 -3px 0 rgba(0, 0, 0, 0.12);
  }
  .hue-tangerine .agent-bubble { background: var(--p-tangerine); }
  .hue-blueberry .agent-bubble { background: var(--p-blueberry); }
  .hue-mint .agent-bubble { background: var(--p-mint); }
  .hue-bubblegum .agent-bubble { background: var(--p-bubblegum); }
  .hue-grape .agent-bubble { background: var(--p-grape); }
  .agent-chip.active.hue-tangerine { border-color: var(--p-tangerine); background: var(--p-tangerine-soft); }
  .agent-chip.active.hue-blueberry { border-color: var(--p-blueberry); background: var(--p-blueberry-soft); }
  .agent-chip.active.hue-mint { border-color: var(--p-mint); background: var(--p-mint-soft); }
  .agent-chip.active.hue-bubblegum { border-color: var(--p-bubblegum); background: var(--p-bubblegum-soft); }
  .agent-chip.active.hue-grape { border-color: var(--p-grape); background: var(--p-grape-soft); }
  .agent-meta {
    display: grid;
    gap: 0;
    min-width: 0;
  }
  .agent-name {
    font-family: var(--p-round);
    font-size: 15px;
    font-weight: 600;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .agent-desc {
    font-size: 12px;
    color: var(--p-muted);
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .side-sessions {
    display: flex;
    flex-direction: column;
    gap: 10px;
    min-height: 0;
    flex: 1 1 auto;
  }
  .side-sessions-head {
    display: flex;
    align-items: center;
    justify-content: space-between;
  }
  .session-list {
    list-style: none;
    margin: 0;
    padding: 2px;
    display: grid;
    gap: 8px;
    overflow-y: auto;
    min-height: 0;
  }
  .session-pill {
    display: flex;
    align-items: baseline;
    justify-content: space-between;
    gap: 8px;
    width: 100%;
    padding: 9px 14px;
    background: var(--p-surface);
    border: 3px solid var(--p-line);
    border-radius: 16px;
    color: inherit;
    font: inherit;
    font-size: 13px;
    text-align: left;
    cursor: pointer;
    transition: transform 160ms cubic-bezier(0.34, 1.56, 0.64, 1), border-color 160ms ease;
  }
  .session-pill:hover {
    transform: translateY(-1px);
    border-color: var(--p-blueberry);
  }
  .session-pill.active {
    border-color: var(--p-blueberry);
    background: var(--p-blueberry-soft);
  }
  .session-label {
    font-weight: 700;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .session-time {
    font-size: 11px;
    color: var(--p-muted);
    flex: 0 0 auto;
  }
  /* Hover-revealed delete: takes the timestamp's spot at the pill's right. */
  .session-item {
    position: relative;
  }
  .session-del {
    position: absolute;
    top: 50%;
    right: 12px;
    transform: translateY(-50%);
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 22px;
    height: 22px;
    border: none;
    border-radius: 999px;
    background: transparent;
    color: var(--p-muted);
    cursor: pointer;
    opacity: 0;
  }
  .session-item:hover .session-del,
  .session-del:focus-visible {
    opacity: 1;
  }
  .session-item:hover .session-time {
    visibility: hidden;
  }
  .session-del:hover:not(:disabled) {
    color: var(--p-danger);
    background: color-mix(in srgb, var(--p-danger) 12%, transparent);
  }
  .session-del:disabled {
    cursor: default;
  }

  /* ---- Squishy buttons ------------------------------------------------------- */
  .squish-btn {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 6px;
    padding: 10px 18px;
    background: var(--p-tangerine);
    border: none;
    border-radius: 999px;
    color: #fff;
    font-family: var(--p-round);
    font-size: 14px;
    font-weight: 600;
    cursor: pointer;
    box-shadow:
      0 4px 0 color-mix(in srgb, var(--p-tangerine) 60%, black),
      inset 0 2px 0 rgba(255, 255, 255, 0.3);
    transition: transform 140ms cubic-bezier(0.34, 1.56, 0.64, 1), box-shadow 140ms ease;
  }
  .squish-btn:hover:not(:disabled) {
    transform: translateY(-1px);
  }
  .squish-btn:active:not(:disabled) {
    transform: translateY(2px) scale(0.98);
    box-shadow:
      0 2px 0 color-mix(in srgb, var(--p-tangerine) 60%, black),
      inset 0 2px 0 rgba(255, 255, 255, 0.3);
  }
  .squish-btn:disabled {
    opacity: 0.45;
    cursor: default;
  }
  .squish-btn.small {
    padding: 6px 14px;
    font-size: 12px;
  }
  .squish-btn.ghost {
    background: var(--p-surface);
    color: var(--p-ink);
    border: 3px solid var(--p-line);
    box-shadow: none;
  }
  .squish-btn.ghost:hover {
    border-color: var(--p-blueberry);
  }
  .squish-btn.bye {
    background: var(--p-danger);
    box-shadow:
      0 4px 0 color-mix(in srgb, var(--p-danger) 55%, black),
      inset 0 2px 0 rgba(255, 255, 255, 0.3);
  }

  /* ---- Board (chat) ------------------------------------------------------------ */
  .board {
    display: flex;
    flex-direction: column;
    min-height: 0;
    padding: 22px 26px;
    gap: 12px;
  }
  .board-head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 16px;
    flex: 0 0 auto;
  }
  .board-title h1 {
    margin: 0;
    font-family: var(--p-round);
    font-size: 26px;
    font-weight: 600;
    line-height: 1.2;
  }
  .board-sub {
    font-size: 13px;
    color: var(--p-muted);
  }
  .me-bubble {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 52px;
    height: 52px;
    border-radius: 20px;
    border: none;
    background: var(--p-grape);
    color: #fff;
    font-family: var(--p-round);
    font-size: 20px;
    font-weight: 600;
    cursor: pointer;
    box-shadow:
      0 5px 0 color-mix(in srgb, var(--p-grape) 55%, black),
      inset 0 2px 0 rgba(255, 255, 255, 0.35);
    transition: transform 140ms cubic-bezier(0.34, 1.56, 0.64, 1);
    flex: 0 0 auto;
  }
  .me-bubble:hover {
    transform: translateY(-2px) rotate(-3deg);
  }
  .me-bubble:active {
    transform: translateY(2px) scale(0.96);
  }

  .uh-oh {
    flex: 0 0 auto;
    padding: 12px 16px;
    background: color-mix(in srgb, var(--p-danger) 10%, var(--p-surface));
    border: 3px solid color-mix(in srgb, var(--p-danger) 40%, transparent);
    border-radius: 18px;
    color: var(--p-danger);
    font-size: 13px;
    font-weight: 700;
  }

  .yay {
    flex: 0 0 auto;
    padding: 12px 16px;
    background: var(--p-mint-soft);
    border: 3px solid color-mix(in srgb, var(--p-mint) 40%, transparent);
    border-radius: 18px;
    color: var(--p-mint);
    font-size: 13px;
    font-weight: 700;
  }

  .board-empty {
    flex: 1;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    gap: 10px;
    text-align: center;
  }
  .board-empty h2 {
    margin: 0;
    font-family: var(--p-round);
    font-size: 22px;
    font-weight: 600;
  }
  .empty-blob {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 84px;
    height: 84px;
    border-radius: 30px;
    background: var(--p-tangerine-soft);
    color: var(--p-tangerine);
    box-shadow: inset 0 -5px 0 rgba(70, 55, 46, 0.08), inset 0 3px 0 rgba(255, 255, 255, 0.7);
  }

  .bubbles {
    flex: 1 1 auto;
    min-height: 0;
    overflow-y: auto;
    display: grid;
    gap: 14px;
    align-content: start;
    padding: 6px 4px;
  }
  .bubble-row {
    display: flex;
    align-items: flex-end;
    gap: 10px;
  }
  .bubble-row.me-row {
    justify-content: flex-end;
  }
  .peer-bubble {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 36px;
    height: 36px;
    border-radius: 14px;
    background: var(--p-mint);
    color: #fff;
    font-family: var(--p-round);
    font-weight: 600;
    flex: 0 0 auto;
    box-shadow: inset 0 2px 0 rgba(255, 255, 255, 0.35), inset 0 -3px 0 rgba(0, 0, 0, 0.12);
  }
  .chat-bubble {
    max-width: 72%;
    padding: 13px 18px;
    border-radius: 22px;
    font-size: 14.5px;
    white-space: pre-wrap;
    word-break: break-word;
  }
  .chat-bubble.mine {
    background: var(--p-tangerine);
    color: #fff;
    border-bottom-right-radius: 8px;
    box-shadow:
      0 4px 0 color-mix(in srgb, var(--p-tangerine) 60%, black),
      inset 0 2px 0 rgba(255, 255, 255, 0.25);
  }
  .chat-bubble.theirs {
    background: var(--p-surface);
    border: 3px solid var(--p-line);
    border-bottom-left-radius: 8px;
  }
  /* The bubble's 72% cap moves onto the stack so the thumbs sit under the
     bubble without widening the row. */
  .reply-stack {
    display: flex;
    flex-direction: column;
    align-items: flex-start;
    gap: 4px;
    max-width: 72%;
    min-width: 0;
  }
  .reply-stack .chat-bubble {
    max-width: 100%;
  }
  .thumbs {
    display: flex;
    gap: 4px;
    padding-left: 6px;
    /* Idle thumbs stay out of the way; a recorded verdict always shows. */
    opacity: 0;
    transition: opacity 0.15s ease;
  }
  .bubble-row:hover .thumbs,
  .thumbs:focus-within,
  .thumbs:has(.thumb.on) {
    opacity: 1;
  }
  .thumb {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 26px;
    height: 26px;
    border-radius: 50%;
    border: 2px solid var(--p-line);
    background: var(--p-surface);
    color: var(--p-muted);
    cursor: pointer;
    transition: transform 0.12s ease, color 0.12s ease, border-color 0.12s ease;
  }
  .thumb:hover:not(:disabled) {
    transform: translateY(-1px) scale(1.06);
    border-color: var(--p-blueberry);
    color: var(--p-blueberry);
  }
  .thumb:disabled {
    cursor: progress;
    opacity: 0.55;
  }
  .thumb.on {
    border-color: var(--p-mint);
    background: var(--p-mint);
    color: #fff;
  }
  .thumb.on:last-child {
    border-color: var(--p-bubblegum);
    background: var(--p-bubblegum);
  }
  .wiggle-cursor {
    display: inline-block;
    color: var(--p-tangerine);
    animation: p-bounce 0.9s ease-in-out infinite;
    margin-left: 2px;
    font-size: 0.8em;
  }
  .chat-bubble.thinking {
    display: inline-flex;
    gap: 5px;
    padding: 16px 20px;
  }
  .chat-bubble.thinking span {
    width: 8px;
    height: 8px;
    border-radius: 50%;
    background: var(--p-tangerine);
    animation: p-bounce 1.1s infinite ease-in-out;
  }
  .chat-bubble.thinking span:nth-child(2) {
    animation-delay: 0.14s;
    background: var(--p-blueberry);
  }
  .chat-bubble.thinking span:nth-child(3) {
    animation-delay: 0.28s;
    background: var(--p-bubblegum);
  }
  @keyframes p-bounce {
    0%, 70%, 100% {
      transform: translateY(0);
    }
    35% {
      transform: translateY(-5px);
    }
  }
  .busy-chips {
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
  }
  .busy-chip {
    display: inline-flex;
    align-items: center;
    gap: 5px;
    padding: 4px 12px;
    border-radius: 999px;
    background: var(--p-blueberry-soft);
    color: var(--p-blueberry);
    font-size: 12px;
    font-weight: 700;
  }
  .busy-chip.tool {
    background: var(--p-tangerine-soft);
    color: var(--p-tangerine);
  }

  /* Markdown in agent bubbles */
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
    font-family: var(--p-round);
    font-weight: 600;
    line-height: 1.3;
    margin: 0.7em 0 0.3em;
  }
  .markdown :global(h1) { font-size: 1.4em; }
  .markdown :global(h2) { font-size: 1.25em; }
  .markdown :global(h3) { font-size: 1.1em; }
  .markdown :global(code) {
    font-family: 'JetBrains Mono', ui-monospace, monospace;
    font-size: 0.85em;
    background: var(--p-blueberry-soft);
    color: var(--p-blueberry);
    padding: 0.12em 0.4em;
    border-radius: 8px;
  }
  .markdown :global(pre) {
    margin: 0 0 0.5em;
    padding: 0.7em 0.9em;
    overflow-x: auto;
    background: color-mix(in srgb, var(--p-ink) 6%, var(--p-surface));
    border-radius: 14px;
  }
  .markdown :global(pre code) {
    background: none;
    color: inherit;
    padding: 0;
  }
  .markdown :global(blockquote) {
    margin: 0 0 0.5em;
    padding-left: 0.9em;
    border-left: 4px solid var(--p-bubblegum);
    border-radius: 2px;
  }
  .markdown :global(a) {
    color: var(--p-blueberry);
    text-decoration: underline;
    font-weight: 700;
  }

  /* ---- Composer -------------------------------------------------------------- */
  .playmposer-zone {
    flex: 0 0 auto;
    display: grid;
    gap: 8px;
  }
  .file-input {
    display: none;
  }
  .attach-error {
    margin: 0;
    font-size: 12px;
    font-weight: 800;
    color: var(--p-danger);
  }
  .attach-row {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
  }
  .attach-chip {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    padding: 5px 8px 5px 12px;
    background: var(--p-blueberry-soft);
    color: var(--p-blueberry);
    border-radius: 999px;
    font-size: 12px;
    font-weight: 700;
    max-width: 260px;
  }
  .attach-chip > svg {
    flex: 0 0 auto;
  }
  .attach-name {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .attach-size {
    font-size: 10px;
    opacity: 0.75;
    flex: 0 0 auto;
  }
  .attach-remove {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 18px;
    height: 18px;
    border: none;
    border-radius: 999px;
    background: rgba(255, 255, 255, 0.55);
    color: var(--p-danger);
    cursor: pointer;
    flex: 0 0 auto;
  }
  :global([data-mode='dark']) .play .attach-remove {
    background: rgba(0, 0, 0, 0.3);
  }
  .attach-blob {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 42px;
    height: 42px;
    border: 3px solid var(--p-line);
    border-radius: 999px;
    background: var(--p-surface);
    color: var(--p-muted);
    cursor: pointer;
    flex: 0 0 auto;
    align-self: flex-end;
    margin-bottom: 2px;
    transition: transform 140ms cubic-bezier(0.34, 1.56, 0.64, 1), border-color 140ms ease;
  }
  .attach-blob:hover:not(:disabled) {
    transform: translateY(-2px) rotate(-8deg);
    border-color: var(--p-tangerine);
    color: var(--p-tangerine);
  }
  .attach-blob:disabled {
    opacity: 0.4;
    cursor: default;
  }
  /* Filename chips inside chat bubbles */
  .file-chips {
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
    margin-top: 8px;
    white-space: normal;
  }
  .file-chip {
    display: inline-flex;
    align-items: center;
    gap: 5px;
    padding: 3px 10px;
    border-radius: 999px;
    background: rgba(255, 255, 255, 0.25);
    color: inherit;
    font-size: 11px;
    font-weight: 800;
    max-width: 240px;
  }
  .file-chip > svg {
    flex: 0 0 auto;
  }
  .playmposer {
    display: flex;
    align-items: flex-end;
    gap: 12px;
    padding: 8px 8px 8px 20px;
    background: var(--p-surface);
    border: 3px solid var(--p-line);
    border-radius: 999px;
    box-shadow: inset 0 3px 0 rgba(70, 55, 46, 0.04);
  }
  .playmposer:focus-within {
    border-color: var(--p-tangerine);
  }
  .playmposer-input {
    flex: 1;
    background: transparent;
    border: none;
    font-family: var(--p-body);
    font-size: 15px;
    font-weight: 600;
    line-height: 1.4;
    color: var(--p-ink);
    resize: none;
    min-height: 26px;
    max-height: 130px;
    padding: 8px 0;
  }
  .playmposer-input::placeholder {
    color: var(--p-muted);
    font-weight: 600;
  }
  .playmposer-input:focus {
    outline: none;
  }
  .send-blob {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 46px;
    height: 46px;
    border: none;
    border-radius: 999px;
    background: var(--p-blueberry);
    color: #fff;
    cursor: pointer;
    flex: 0 0 auto;
    box-shadow:
      0 4px 0 color-mix(in srgb, var(--p-blueberry) 55%, black),
      inset 0 2px 0 rgba(255, 255, 255, 0.3);
    transition: transform 140ms cubic-bezier(0.34, 1.56, 0.64, 1), box-shadow 140ms ease;
  }
  .send-blob:hover:not(:disabled) {
    transform: translateY(-2px);
  }
  .send-blob:active:not(:disabled) {
    transform: translateY(2px) scale(0.95);
    box-shadow:
      0 1px 0 color-mix(in srgb, var(--p-blueberry) 55%, black),
      inset 0 2px 0 rgba(255, 255, 255, 0.3);
  }
  .send-blob:disabled {
    opacity: 0.4;
    cursor: default;
  }

  /* ---- Toy box ------------------------------------------------------------------ */
  .toybox {
    display: flex;
    flex-direction: column;
    gap: 14px;
    padding: 22px;
    min-height: 0;
    overflow-y: auto;
  }
  .app-stack {
    display: grid;
    gap: 10px;
  }
  .app-btn {
    display: flex;
    align-items: center;
    gap: 10px;
    width: 100%;
    padding: 11px 14px;
    background: var(--p-surface);
    border: 3px solid var(--p-line);
    border-radius: 18px;
    color: inherit;
    font-family: var(--p-round);
    font-size: 14px;
    font-weight: 600;
    text-align: left;
    cursor: pointer;
    transition: transform 160ms cubic-bezier(0.34, 1.56, 0.64, 1), border-color 160ms ease;
  }
  .app-btn:hover {
    transform: translateY(-2px);
    border-color: var(--p-blueberry);
  }
  .app-dot {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 30px;
    height: 30px;
    border-radius: 12px;
    color: #fff;
  }
  .app-dot.hue-tangerine { background: var(--p-tangerine); }
  .app-dot.hue-blueberry { background: var(--p-blueberry); }
  .app-dot.hue-mint { background: var(--p-mint); }
  .app-dot.hue-bubblegum { background: var(--p-bubblegum); }
  .toybox-footer {
    margin-top: auto;
    display: flex;
    align-items: center;
    gap: 8px;
    justify-content: center;
    color: var(--p-muted);
    font-size: 12px;
    font-weight: 700;
  }
  .footer-face {
    color: var(--p-tangerine);
    display: inline-flex;
  }

  /* ---- /me modal ------------------------------------------------------------------ */
  .me-scrim {
    position: fixed;
    inset: 0;
    z-index: 50;
    background: rgba(70, 55, 46, 0.4);
  }
  .me-card {
    position: fixed;
    z-index: 51;
    top: 50%;
    left: 50%;
    transform: translate(-50%, -50%);
    width: min(380px, calc(100vw - 40px));
    max-height: calc(100vh - 40px);
    overflow-y: auto;
    padding: 24px;
    display: grid;
    gap: 18px;
    border-radius: 30px;
  }
  .me-head {
    display: flex;
    align-items: center;
    gap: 12px;
  }
  .me-head > div {
    display: grid;
    gap: 0;
    min-width: 0;
    flex: 1;
  }
  .me-head strong {
    font-family: var(--p-round);
    font-size: 17px;
    font-weight: 600;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .me-avatar {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 50px;
    height: 50px;
    border-radius: 18px;
    background: var(--p-grape);
    color: #fff;
    font-family: var(--p-round);
    font-size: 20px;
    font-weight: 600;
    flex: 0 0 auto;
    box-shadow: inset 0 2px 0 rgba(255, 255, 255, 0.35), inset 0 -3px 0 rgba(0, 0, 0, 0.12);
  }
  .me-close {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 34px;
    height: 34px;
    border: 3px solid var(--p-line);
    border-radius: 14px;
    background: transparent;
    color: var(--p-muted);
    cursor: pointer;
    flex: 0 0 auto;
  }
  .me-close:hover {
    border-color: var(--p-danger);
    color: var(--p-danger);
  }
  .me-profile:hover {
    border-color: var(--p-tangerine);
    color: var(--p-tangerine);
  }
  .me-profile.on {
    border-color: var(--p-tangerine);
    background: var(--p-tangerine-soft);
    color: var(--p-tangerine);
  }
  .me-block {
    display: grid;
    gap: 8px;
  }
  .me-title {
    margin: 0;
    font-family: var(--p-round);
    font-size: 13px;
    font-weight: 600;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    color: var(--p-muted);
  }
  .me-mode-row {
    display: flex;
    gap: 8px;
  }
  .mode-pill {
    flex: 1;
    padding: 9px 0;
    background: var(--p-surface);
    border: 3px solid var(--p-line);
    border-radius: 999px;
    color: var(--p-ink);
    font-family: var(--p-round);
    font-size: 13px;
    font-weight: 600;
    cursor: pointer;
  }
  .mode-pill:hover {
    border-color: var(--p-tangerine);
  }
  .mode-pill.active {
    background: var(--p-tangerine);
    border-color: var(--p-tangerine);
    color: #fff;
  }
  .me-style-stack {
    display: grid;
    gap: 8px;
  }
  .style-pill {
    display: grid;
    gap: 0;
    padding: 10px 14px;
    background: var(--p-surface);
    border: 3px solid var(--p-line);
    border-radius: 18px;
    color: inherit;
    font: inherit;
    text-align: left;
    cursor: pointer;
  }
  .style-pill:hover {
    border-color: var(--p-blueberry);
  }
  .style-pill.active {
    border-color: var(--p-blueberry);
    background: var(--p-blueberry-soft);
  }
  .style-pill strong {
    font-family: var(--p-round);
    font-size: 14px;
    font-weight: 600;
  }
  .style-pill span {
    font-size: 11px;
    color: var(--p-muted);
  }
  .me-actions {
    grid-auto-flow: row;
  }

  /* ---- Responsive ------------------------------------------------------------------- */
  @media (max-width: 1180px) {
    .play-frame {
      grid-template-columns: 270px minmax(0, 1fr);
    }
    .toybox {
      display: none;
    }
  }
  @media (max-width: 780px) {
    .play {
      overflow: auto;
    }
    .play-frame {
      grid-template-columns: 1fr;
      grid-template-rows: auto minmax(420px, 1fr);
      height: auto;
      min-height: 100vh;
      padding: 12px;
      gap: 12px;
    }
    .side {
      max-height: 320px;
    }
    .board {
      padding: 16px;
    }
    .chat-bubble {
      max-width: 85%;
    }
  }

  @media (prefers-reduced-motion: reduce) {
    .agent-chip,
    .session-pill,
    .squish-btn,
    .send-blob,
    .me-bubble,
    .app-btn {
      transition: none;
    }
    .wiggle-cursor,
    .chat-bubble.thinking span {
      animation: none;
    }
  }
</style>
