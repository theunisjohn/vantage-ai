<script lang="ts">
  import { tick } from 'svelte';
  import ConsoleShell from '$lib/components/console/ConsoleShell.svelte';
  import { renderMarkdown } from '$lib/markdown';
  import { lookupLlmProviderIcon } from '$lib/llmproviders/icons';
  import type { PageData } from './$types';
  import type { CurrentUser } from '$lib/types/user';

  let { data }: { data: PageData } = $props();

  const role = $derived(data.role);
  const navitems = $derived(role?.navitems ?? []);
  const workspaces = $derived(data.workspaces);
  const llmProviders = $derived(data.llmProviders);
  const currentUser = $derived<CurrentUser | null>(data.user ?? null);

  /** Lookup table: llm_provider_id → provider key (e.g. "openai") for icon resolution. */
  const providerKeyById = $derived(
    new Map(llmProviders.map((p) => [p.id, p.provider]))
  );

  type ThreadDto = {
    id: string;
    label: string;
    workspace_id: string;
    user_id: string | null;
    last_used: string;
    last_used_llm_provider_id: string | null;
  };

  type MessageDto = {
    id: string;
    thread_id: string;
    role: 'user' | 'assistant' | 'tool' | 'system' | string;
    content: string;
    tool_calls: unknown[] | null;
    tool_call_id: string | null;
    tool_name: string | null;
    llm_provider_id: string | null;
    turn_ord: number;
    created_at: string;
  };

  type StatsDto = {
    id: string;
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

  type WorkspaceStats = {
    workspace_id: string;
    turns: number;
    avg_tokens_in: number | null;
    avg_tokens_out: number | null;
    avg_elapsed_ms: number | null;
    avg_rating: number | null;
  };

  /** Per-workspace averaged turn stats, keyed by workspace id. */
  let workspaceStats = $state<Record<string, WorkspaceStats>>({});

  let activeWorkspaceId = $state<string | null>(null);
  let threads = $state<ThreadDto[]>([]);
  let activeThreadId = $state<string | null>(null);
  let messages = $state<MessageDto[]>([]);
  let pendingUser = $state<string | null>(null);
  let sending = $state(false);

  type StepChip = { type: 'status'; text: string } | { type: 'tool'; name: string; label: string };
  type TraceStep = { name: string; label: string; error: string | null };

  let stepIndicators = $state<StepChip[]>([]);
  let streamingText = $state<string>('');
  let lastTrace = $state<TraceStep[]>([]);
  // Which message ids have their trace row expanded
  let expandedTraces = $state<Set<string>>(new Set());
  let loadingThread = $state(false);
  let errorMessage = $state<string | null>(null);
  let composer = $state('');
  let messagesEl: HTMLDivElement | undefined = $state();
  let threadDropdownOpen = $state<string | null>(null);
  /** Thread being renamed via the modal, or null when no modal is open. */
  let renamingThread = $state<ThreadDto | null>(null);
  let renameDraft = $state('');
  let renaming = $state(false);

  /** Per-assistant-message ratings cached locally so the icons reflect state. */
  let ratings = $state<Record<string, number | null>>({});
  /** Rating mutation in flight, per message id, to disable buttons briefly. */
  let ratingBusy = $state<Record<string, boolean>>({});
  /** Stats modal state. */
  let statsModal = $state<StatsDto | null>(null);
  let statsLoadingFor = $state<string | null>(null);
  /** Clear-history confirm modal. */
  let confirmClearOpen = $state(false);
  let clearingHistory = $state(false);

  function toggleThreadDropdown(workspaceId: string) {
    threadDropdownOpen = threadDropdownOpen === workspaceId ? null : workspaceId;
  }

  function closeThreadDropdown() {
    threadDropdownOpen = null;
  }

  function openRenameModal(thread: ThreadDto) {
    renamingThread = thread;
    renameDraft = thread.label;
    threadDropdownOpen = null;
  }

  function closeRenameModal() {
    if (renaming) return;
    renamingThread = null;
    renameDraft = '';
  }

  async function submitRename() {
    if (!renamingThread) return;
    const target = renamingThread;
    const next = renameDraft.trim();
    if (!next) return;
    if (next === target.label) {
      closeRenameModal();
      return;
    }
    renaming = true;
    try {
      const resp = await fetch(`/api/chat/threads/${target.id}`, {
        method: 'PATCH',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({ label: next })
      });
      if (!resp.ok) {
        errorMessage = await readErrorMessage(resp, 'Failed to rename thread.');
        return;
      }
      const updated: ThreadDto = await resp.json();
      threads = threads.map((t) => (t.id === target.id ? updated : t));
      renamingThread = null;
      renameDraft = '';
    } catch (err) {
      errorMessage = `Rename failed: ${err instanceof Error ? err.message : String(err)}`;
    } finally {
      renaming = false;
    }
  }

  function onRenameKeydown(event: KeyboardEvent) {
    if (event.key === 'Enter') {
      event.preventDefault();
      submitRename();
    } else if (event.key === 'Escape') {
      event.preventDefault();
      closeRenameModal();
    }
  }

  const activeThreadLabel = $derived(
    threads.find((t) => t.id === activeThreadId)?.label ?? null
  );

  const activeWorkspace = $derived(
    workspaces.find((w) => w.id === activeWorkspaceId) ?? null
  );

  const userInitial = $derived(
    (currentUser?.full_name?.trim() || currentUser?.email || '?')
      .charAt(0)
      .toUpperCase()
  );

  async function activateWorkspace(workspaceId: string) {
    if (activeWorkspaceId === workspaceId) return;
    activeWorkspaceId = workspaceId;
    activeThreadId = null;
    threads = [];
    messages = [];
    pendingUser = null;
    ratings = {};
    errorMessage = null;
    await refreshThreads(workspaceId);
    // Auto-open the most recently used thread, if any.
    if (threads.length > 0) {
      await openThread(threads[0].id);
    }
  }

  async function refreshWorkspaceStats() {
    try {
      const resp = await fetch('/api/chat/stats/by-workspace');
      if (!resp.ok) return;
      const list: WorkspaceStats[] = await resp.json();
      const map: Record<string, WorkspaceStats> = {};
      for (const s of list) map[s.workspace_id] = s;
      workspaceStats = map;
    } catch {
      // Non-fatal: the overview just stays as it was.
    }
  }

  // Load the per-agent overview once on mount; it's refreshed after each send.
  $effect(() => {
    refreshWorkspaceStats();
  });

  function fmtInt(n: number | null | undefined): string {
    if (n === null || n === undefined) return '—';
    return Math.round(n).toLocaleString();
  }

  function fmtLatency(ms: number | null | undefined): string {
    if (ms === null || ms === undefined) return '—';
    return ms >= 1000 ? `${(ms / 1000).toFixed(1)}s` : `${Math.round(ms)}ms`;
  }

  /** Avg rating is the mean of 0/1 ratings → render as a thumbs-up percentage. */
  function fmtRating(r: number | null | undefined): string {
    if (r === null || r === undefined) return '—';
    return `${Math.round(r * 100)}%`;
  }

  async function refreshThreads(workspaceId: string) {
    try {
      // Per-user thread visibility: even admins only see threads they
      // created themselves. The unfiltered ``/threads`` endpoint still
      // exists for backend tooling, but every UI surface should fetch
      // ``/threads/mine`` so users don't see each other's conversations.
      const resp = await fetch(`/api/chat/workspaces/${workspaceId}/threads/mine`);
      if (!resp.ok) {
        errorMessage = await readErrorMessage(resp, 'Failed to load threads.');
        return;
      }
      const list: ThreadDto[] = await resp.json();
      // Sort by last_used desc.
      list.sort((a, b) => (a.last_used < b.last_used ? 1 : -1));
      threads = list;
    } catch (err) {
      errorMessage = `Failed to load threads: ${err instanceof Error ? err.message : String(err)}`;
    }
  }

  async function openThread(threadId: string) {
    if (activeThreadId === threadId) return;
    activeThreadId = threadId;
    messages = [];
    pendingUser = null;
    ratings = {};
    loadingThread = true;
    errorMessage = null;
    try {
      const [msgResp, ratingsResp] = await Promise.all([
        fetch(`/api/chat/threads/${threadId}/messages`),
        fetch(`/api/chat/threads/${threadId}/ratings`)
      ]);
      if (!msgResp.ok) {
        errorMessage = await readErrorMessage(msgResp, 'Failed to load messages.');
        return;
      }
      const list: MessageDto[] = await msgResp.json();
      list.sort((a, b) => a.turn_ord - b.turn_ord);
      messages = list;
      if (ratingsResp.ok) {
        ratings = (await ratingsResp.json()) as Record<string, number | null>;
      } else {
        // Non-fatal: keep messages, surface a quiet warning.
        ratings = {};
        console.warn('Failed to load ratings (HTTP', ratingsResp.status, ')');
      }
      await scrollMessagesToEnd();
    } catch (err) {
      errorMessage = `Failed to load messages: ${err instanceof Error ? err.message : String(err)}`;
    } finally {
      loadingThread = false;
    }
  }

  async function createThread() {
    if (!activeWorkspaceId) return;
    errorMessage = null;
    try {
      const resp = await fetch(`/api/chat/workspaces/${activeWorkspaceId}/threads`, {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({ label: defaultThreadLabel() })
      });
      if (!resp.ok) {
        errorMessage = await readErrorMessage(resp, 'Failed to create thread.');
        return;
      }
      const newThread: ThreadDto = await resp.json();
      threads = [newThread, ...threads];
      await openThread(newThread.id);
    } catch (err) {
      errorMessage = `Failed to create thread: ${err instanceof Error ? err.message : String(err)}`;
    }
  }

  function defaultThreadLabel(): string {
    const d = new Date();
    return `New thread · ${d.toLocaleString()}`;
  }

  async function sendMessage() {
    const query = composer.trim();
    if (!query || sending || !activeWorkspaceId) return;

    if (!activeThreadId) {
      await createThread();
      if (!activeThreadId) return;
    }

    sending = true;
    errorMessage = null;
    pendingUser = query;
    stepIndicators = [];
    streamingText = '';
    composer = '';
    await scrollMessagesToEnd();

    try {
      const resp = await fetch(`/api/chat/threads/${activeThreadId}/chats/stream`, {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({ query })
      });

      if (!resp.ok || !resp.body) {
        errorMessage = await readErrorMessage(resp, 'Agent run failed.');
        pendingUser = null;
        return;
      }

      const reader = resp.body.getReader();
      const decoder = new TextDecoder();
      let buf = '';

      outer: while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buf += decoder.decode(value, { stream: true });

        // Parse SSE lines from the buffer
        const parts = buf.split('\n\n');
        buf = parts.pop() ?? '';

        for (const block of parts) {
          const lines = block.split('\n');
          let eventName = '';
          let dataStr = '';
          for (const line of lines) {
            if (line.startsWith('event:')) eventName = line.slice(6).trim();
            if (line.startsWith('data:'))  dataStr  = line.slice(5).trim();
          }
          if (!dataStr) continue;

          let payload: Record<string, unknown>;
          try { payload = JSON.parse(dataStr); } catch { continue; }

          if (eventName === 'status') {
            const text = String(payload.text ?? '');
            stepIndicators = [...stepIndicators, { type: 'status', text }];
            await scrollMessagesToEnd();

          } else if (eventName === 'tool_call') {
            const name  = String(payload.name ?? '');
            const label = String(payload.label ?? name);
            stepIndicators = [...stepIndicators, { type: 'tool', name, label }];
            await scrollMessagesToEnd();

          } else if (eventName === 'token') {
            streamingText += String(payload.text ?? '');
            await scrollMessagesToEnd();

          } else if (eventName === 'error') {
            errorMessage = String(payload.detail ?? 'Agent run failed.');
            break outer;

          } else if (eventName === 'done') {
            const trace = (payload.trace as TraceStep[] | undefined) ??
              (payload.tool_trace as TraceStep[] | undefined) ?? [];
            lastTrace = trace.filter((t) => t.name && !t.name.startsWith('retriev'));
            break outer;
          }
        }
      }

      // Replace streamed state with the authoritative persisted messages,
      // and refresh the per-agent overview now that a new turn was recorded.
      await reloadMessages();
      await refreshWorkspaceStats();
    } catch (err) {
      errorMessage = `Send failed: ${err instanceof Error ? err.message : String(err)}`;
      pendingUser = null;
    } finally {
      sending = false;
      pendingUser = null;
      stepIndicators = [];
      streamingText = '';
      await scrollMessagesToEnd();
    }
  }

  async function reloadMessages() {
    if (!activeThreadId) return;
    const resp = await fetch(`/api/chat/threads/${activeThreadId}/messages`);
    if (!resp.ok) return;
    const list: MessageDto[] = await resp.json();
    list.sort((a, b) => a.turn_ord - b.turn_ord);
    messages = list;
  }

  async function readErrorMessage(resp: Response, fallback: string): Promise<string> {
    try {
      const body = await resp.json();
      if (body && typeof body === 'object' && 'detail' in body) {
        const detail = (body as { detail: unknown }).detail;
        if (typeof detail === 'string') return detail;
      }
    } catch {
      // ignore
    }
    return `${fallback} (HTTP ${resp.status})`;
  }

  async function scrollMessagesToEnd() {
    await tick();
    if (messagesEl) {
      messagesEl.scrollTop = messagesEl.scrollHeight;
    }
  }

  function onComposerKeydown(event: KeyboardEvent) {
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault();
      sendMessage();
    }
  }

  /** Filter the transcript down to what the user should actually see:
   *  - drop system + tool rows (internal to the agent loop),
   *  - drop intermediate assistant turns that only carried tool_calls and
   *    have no text content — those are how the LLM asks for a tool, not a
   *    reply, and render as empty bubbles. */
  function visibleMessages(rows: MessageDto[]): MessageDto[] {
    return rows.filter((m) => {
      if (m.role === 'user') return true;
      if (m.role === 'assistant') return (m.content ?? '').trim().length > 0;
      return false;
    });
  }

  // The id of the most recent visible assistant message — the trace row
  // attaches only here (the trace describes the most recent turn).
  const latestAssistantId = $derived.by(() => {
    const vis = visibleMessages(messages);
    for (let i = vis.length - 1; i >= 0; i--) {
      if (vis[i].role === 'assistant') return vis[i].id;
    }
    return null;
  });

  function toggleTrace(id: string) {
    const next = new Set(expandedTraces);
    if (next.has(id)) next.delete(id);
    else next.add(id);
    expandedTraces = next;
  }

  function assistantIconFor(m: MessageDto): string | null {
    const key = providerKeyById.get(m.llm_provider_id ?? '');
    return lookupLlmProviderIcon(key);
  }

  /** Resolve the rating shown under an assistant bubble. Local state wins so
   *  optimistic thumbs respond immediately; server value is loaded lazily by
   *  the rate() call itself (no auto-fetch — the user usually only inspects a
   *  handful of replies). */
  function ratingFor(messageId: string): number | null {
    return ratings[messageId] ?? null;
  }

  async function rateMessage(messageId: string, next: 0 | 1) {
    if (ratingBusy[messageId]) return;
    const previous = ratings[messageId] ?? null;
    // Toggle off when clicking the same thumb again.
    const target: number | null = previous === next ? null : next;
    ratings = { ...ratings, [messageId]: target };
    ratingBusy = { ...ratingBusy, [messageId]: true };
    try {
      const resp = await fetch(`/api/chat/messages/${messageId}/rating`, {
        method: 'PATCH',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({ user_rating: target })
      });
      if (!resp.ok) {
        // Revert optimistic update.
        ratings = { ...ratings, [messageId]: previous };
        errorMessage = await readErrorMessage(resp, 'Failed to record rating.');
      } else {
        // Rating changed → the workspace's avg rating moved too.
        refreshWorkspaceStats();
      }
    } catch (err) {
      ratings = { ...ratings, [messageId]: previous };
      errorMessage = `Failed to record rating: ${err instanceof Error ? err.message : String(err)}`;
    } finally {
      const { [messageId]: _drop, ...rest } = ratingBusy;
      ratingBusy = rest;
    }
  }

  async function openStats(messageId: string) {
    if (statsLoadingFor === messageId) return;
    statsLoadingFor = messageId;
    errorMessage = null;
    try {
      const resp = await fetch(`/api/chat/messages/${messageId}/stats`);
      if (!resp.ok) {
        errorMessage = await readErrorMessage(resp, 'Failed to load stats.');
        return;
      }
      const stats: StatsDto = await resp.json();
      statsModal = stats;
      // Keep our local rating cache in sync with the server's.
      ratings = { ...ratings, [messageId]: stats.user_rating };
    } catch (err) {
      errorMessage = `Failed to load stats: ${err instanceof Error ? err.message : String(err)}`;
    } finally {
      statsLoadingFor = null;
    }
  }

  function closeStatsModal() {
    statsModal = null;
  }

  let forking = $state(false);
  let confirmForkOpen = $state(false);
  let noticeMessage = $state<string | null>(null);
  let noticeTimer: ReturnType<typeof setTimeout> | undefined;

  function showNotice(text: string) {
    noticeMessage = text;
    clearTimeout(noticeTimer);
    noticeTimer = setTimeout(() => (noticeMessage = null), 5000);
  }

  function openForkConfirm() {
    if (!activeThreadId) return;
    confirmForkOpen = true;
  }

  function closeForkConfirm() {
    if (forking) return;
    confirmForkOpen = false;
  }

  /** Fork the open thread: the server creates a new thread pre-seeded with
   *  the last (≤20) visible turns, and we switch straight to it. */
  async function confirmForkThread() {
    if (!activeThreadId || sending || forking) return;
    forking = true;
    errorMessage = null;
    try {
      const resp = await fetch(`/api/chat/threads/${activeThreadId}/fork`, {
        method: 'POST'
      });
      if (!resp.ok) {
        errorMessage = await readErrorMessage(resp, 'Failed to fork thread.');
        return;
      }
      const forked = (await resp.json()) as ThreadDto;
      threads = [forked, ...threads];
      await openThread(forked.id);
      showNotice(`Forked into '${forked.label}' — you're now chatting in the copy.`);
    } catch (err) {
      errorMessage = `Failed to fork thread: ${err instanceof Error ? err.message : String(err)}`;
    } finally {
      forking = false;
      confirmForkOpen = false;
    }
  }

  function openClearConfirm() {
    if (!activeThreadId) return;
    confirmClearOpen = true;
  }

  function closeClearConfirm() {
    if (clearingHistory) return;
    confirmClearOpen = false;
  }

  async function confirmClearHistory() {
    if (!activeThreadId || clearingHistory) return;
    clearingHistory = true;
    errorMessage = null;
    try {
      const resp = await fetch(`/api/chat/threads/${activeThreadId}/messages`, {
        method: 'DELETE'
      });
      if (!resp.ok && resp.status !== 204) {
        errorMessage = await readErrorMessage(resp, 'Failed to clear thread history.');
        return;
      }
      messages = [];
      pendingUser = null;
      ratings = {};
      confirmClearOpen = false;
    } catch (err) {
      errorMessage = `Clear failed: ${err instanceof Error ? err.message : String(err)}`;
    } finally {
      clearingHistory = false;
    }
  }

  function toolCallsLabel(stats: StatsDto): string {
    if (!stats.tool_calls || stats.tool_calls.length === 0) return '—';
    return stats.tool_calls
      .map((tc) => (typeof tc === 'string' ? tc : JSON.stringify(tc)))
      .join(', ');
  }
</script>

<svelte:head>
  <title>Playground · Vantage</title>
</svelte:head>

<ConsoleShell {navitems} activeId="playground">
  <header class="page-header">
    <div class="page-header-text stack-2">
      <h1 class="page-title">
        {activeWorkspace ? activeWorkspace.name : 'Select a workspace'}
      </h1>
      <p class="page-lead muted">
        {activeWorkspace
          ? activeWorkspace.description ?? 'Chat with the configured agent.'
          : 'Pick a workspace from the lane on the right to start chatting.'}
      </p>
    </div>
  </header>

  <section class="playground-layout">
    <!-- Chat panel -->
    <div class="chat-panel" aria-label="Chat panel">
      {#if activeWorkspaceId}
        <div class="messages" bind:this={messagesEl} aria-live="polite">
          {#if loadingThread}
            <p class="muted">Loading…</p>
          {:else if visibleMessages(messages).length === 0 && !pendingUser}
            <div class="empty-state">
              <p>Send a message to begin. Press <kbd>Enter</kbd> to send, <kbd>Shift</kbd>+<kbd>Enter</kbd> for a new line.</p>
            </div>
          {/if}

          {#each visibleMessages(messages) as m (m.id)}
            <div class="message-row" data-role={m.role}>
              {#if m.role === 'assistant'}
                {@const icon = assistantIconFor(m)}
                {@const rating = ratingFor(m.id)}
                {@const busy = ratingBusy[m.id] === true}
                <span class="bubble-avatar assistant" aria-hidden="true">
                  {#if icon}
                    <img src={icon} alt="" />
                  {:else}
                    AI
                  {/if}
                </span>
                <div class="bubble-stack">
                  <div class="bubble assistant">
                    <!-- eslint-disable-next-line svelte/no-at-html-tags -->
                    <div class="bubble-text markdown">{@html renderMarkdown(m.content)}</div>
                  </div>
                  {#if m.id === latestAssistantId && lastTrace.length > 0}
                    <div class="trace-row">
                      <button
                        type="button"
                        class="trace-toggle"
                        onclick={() => toggleTrace(m.id)}
                      >
                        <span class="trace-caret" class:open={expandedTraces.has(m.id)}>▸</span>
                        {lastTrace.length} step{lastTrace.length === 1 ? '' : 's'}
                      </button>
                      {#if expandedTraces.has(m.id)}
                        <div class="trace-steps">
                          {#each lastTrace as step}
                            <span class="trace-step" class:err={step.error}>
                              {step.label}{step.error ? ' ⚠' : ''}
                            </span>
                          {/each}
                        </div>
                      {/if}
                    </div>
                  {/if}
                  <div class="reply-actions" aria-label="Reply actions">
                    <button
                      type="button"
                      class="reply-action"
                      data-active={rating === 1 ? 'true' : 'false'}
                      aria-pressed={rating === 1}
                      aria-label="Mark reply as good"
                      title="Good reply"
                      disabled={busy}
                      onclick={() => rateMessage(m.id, 1)}
                    >
                      <svg width="14" height="14" viewBox="0 0 24 24" fill="none" aria-hidden="true">
                        <path
                          d="M7 22V10m0 0 5-8a3 3 0 0 1 3 3v4h5a2 2 0 0 1 2 2.4l-1.8 9A2 2 0 0 1 18.2 22H7Z"
                          stroke="currentColor"
                          stroke-width="1.5"
                          stroke-linejoin="round"
                        />
                      </svg>
                    </button>
                    <button
                      type="button"
                      class="reply-action"
                      data-active={rating === 0 ? 'true' : 'false'}
                      aria-pressed={rating === 0}
                      aria-label="Mark reply as bad"
                      title="Bad reply"
                      disabled={busy}
                      onclick={() => rateMessage(m.id, 0)}
                    >
                      <svg width="14" height="14" viewBox="0 0 24 24" fill="none" aria-hidden="true">
                        <path
                          d="M17 2v12m0 0-5 8a3 3 0 0 1-3-3v-4H4a2 2 0 0 1-2-2.4l1.8-9A2 2 0 0 1 5.8 2H17Z"
                          stroke="currentColor"
                          stroke-width="1.5"
                          stroke-linejoin="round"
                        />
                      </svg>
                    </button>
                    <button
                      type="button"
                      class="reply-action"
                      aria-label="Show stats for this reply"
                      title="Stats"
                      disabled={statsLoadingFor === m.id}
                      onclick={() => openStats(m.id)}
                    >
                      <svg width="14" height="14" viewBox="0 0 24 24" fill="none" aria-hidden="true">
                        <path
                          d="M5 21V10m7 11V3m7 18v-7"
                          stroke="currentColor"
                          stroke-width="1.6"
                          stroke-linecap="round"
                        />
                      </svg>
                    </button>
                  </div>
                </div>
              {:else}
                <div class="bubble user">
                  <p class="bubble-text">{m.content}</p>
                </div>
                <span class="bubble-avatar user" aria-hidden="true">{userInitial}</span>
              {/if}
            </div>
          {/each}

          {#if pendingUser}
            <div class="message-row" data-role="user">
              <div class="bubble user">
                <p class="bubble-text">{pendingUser}</p>
              </div>
              <span class="bubble-avatar user" aria-hidden="true">{userInitial}</span>
            </div>
            <div class="message-row" data-role="assistant">
              <span class="bubble-avatar assistant" aria-hidden="true">AI</span>
              <div class="bubble assistant">
                {#if streamingText}
                  <div class="bubble-text markdown">
                    <!-- eslint-disable-next-line svelte/no-at-html-tags -->
                    {@html renderMarkdown(streamingText)}<span class="cursor-blink">▋</span>
                  </div>
                {:else if stepIndicators.length > 0}
                  <div class="step-chips">
                    {#each stepIndicators as chip}
                      {#if chip.type === 'status'}
                        <span class="step-chip step-status">{chip.text}</span>
                      {:else}
                        <span class="step-chip step-tool">
                          <svg width="11" height="11" viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M14.7 6.3a1 1 0 0 0 0 1.4l1.6 1.6a1 1 0 0 0 1.4 0l3.77-3.77a6 6 0 0 1-7.94 7.94l-6.91 6.91a2.12 2.12 0 0 1-3-3l6.91-6.91a6 6 0 0 1 7.94-7.94l-3.76 3.76Z" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/></svg>
                          {chip.label}
                        </span>
                      {/if}
                    {/each}
                    <span class="step-spinner" aria-label="Thinking"></span>
                  </div>
                {:else}
                  <div class="typing">
                    <span class="dot"></span><span class="dot"></span><span class="dot"></span>
                  </div>
                {/if}
              </div>
            </div>
          {/if}
        </div>

        {#if errorMessage}
          <p class="error-banner">{errorMessage}</p>
        {/if}
        {#if noticeMessage}
          <p class="notice-banner" role="status">{noticeMessage}</p>
        {/if}

        <div class="composer-wrap">
          <div class="composer">
            <textarea
              class="composer-input"
              placeholder={activeWorkspace
                ? `Message ${activeWorkspace.name}…`
                : 'Pick a workspace first'}
              value={composer}
              oninput={(e) => (composer = (e.currentTarget as HTMLTextAreaElement).value)}
              onkeydown={onComposerKeydown}
              rows="2"
              disabled={sending}
            ></textarea>
            <div class="composer-divider" aria-hidden="true"></div>
            <div class="composer-actions">
              <div class="composer-actions-left">
 
                <button
                  class="icon-action"
                  type="button"
                  aria-label="Fork thread"
                  title="Fork thread — copies the last turns into a new thread"
                  disabled={!activeThreadId || sending || forking || visibleMessages(messages).length === 0}
                  onclick={openForkConfirm}
                >
                  <svg width="18" height="18" viewBox="0 0 24 24" fill="none" aria-hidden="true">
                    <circle cx="6" cy="6" r="2.2" stroke="currentColor" stroke-width="1.5" />
                    <circle cx="18" cy="6" r="2.2" stroke="currentColor" stroke-width="1.5" />
                    <circle cx="12" cy="18" r="2.2" stroke="currentColor" stroke-width="1.5" />
                    <path
                      d="M6 8.4v.8a3 3 0 0 0 3 3h6a3 3 0 0 0 3-3v-.8M12 12.2v3.4"
                      stroke="currentColor"
                      stroke-width="1.5"
                      stroke-linecap="round"
                    />
                  </svg>
                </button>
                <button
                  class="icon-action"
                  type="button"
                  aria-label="Clear thread history"
                  title="Clear thread history"
                  disabled={!activeThreadId || sending || visibleMessages(messages).length === 0}
                  onclick={openClearConfirm}
                >
                  <svg width="18" height="18" viewBox="0 0 24 24" fill="none" aria-hidden="true">
                    <path
                      d="M4 7h16M9 7V5a2 2 0 0 1 2-2h2a2 2 0 0 1 2 2v2m-7 0v12a2 2 0 0 0 2 2h6a2 2 0 0 0 2-2V7M10 11v6m4-6v6"
                      stroke="currentColor"
                      stroke-width="1.5"
                      stroke-linecap="round"
                      stroke-linejoin="round"
                    />
                  </svg>
                </button>
              </div>
              <button
                class="icon-action send"
                type="button"
                aria-label="Send message"
                title="Send"
                onclick={sendMessage}
                disabled={sending || composer.trim().length === 0}
              >
                <svg width="18" height="18" viewBox="0 0 24 24" fill="none" aria-hidden="true">
                  <path
                    d="M5 12h14M13 6l6 6-6 6"
                    stroke="currentColor"
                    stroke-width="1.8"
                    stroke-linecap="round"
                    stroke-linejoin="round"
                  />
                </svg>
              </button>
            </div>
          </div>
        </div>
      {:else}
        <div class="empty-state">
          <p>No workspace selected.</p>
          <p class="muted">Pick a workspace from the lane on the right to begin a chat.</p>
        </div>
      {/if}
    </div>

    <!-- Workspace lane -->
    <aside class="workspace-lane" aria-label="Workspaces">
      <header class="lane-header">
        <h2 class="lane-title">Workspaces</h2>
        <p class="lane-sub muted">{workspaces.length} available</p>
      </header>
      <ul class="lane-list">
        {#each workspaces as w, idx (w.id)}
          {@const isActive = activeWorkspaceId === w.id}
          {@const ws = workspaceStats[w.id]}
          <li
            class="workspace-row"
            data-stripe={idx % 2 === 0 ? 'a' : 'b'}
            data-active={isActive ? 'true' : 'false'}
          >
            <div class="workspace-top">
              <button
                class="workspace-head"
                type="button"
                aria-pressed={isActive}
                onclick={() => activateWorkspace(w.id)}
              >
                <span class="ws-name">{w.name}</span>
                {#if w.description}
                  <span class="ws-desc muted">{w.description}</span>
                {:else}
                  <span class="ws-desc muted">No description</span>
                {/if}
                <span class="ws-meta">
                  <span class="badge">{w.llm_providers.length} provider{w.llm_providers.length === 1 ? '' : 's'}</span>
                  <span class="badge">{w.data_sources.length} source{w.data_sources.length === 1 ? '' : 's'}</span>
                </span>
                <span class="ws-stats" aria-label="Agent stats">
                  {#if ws && ws.turns > 0}
                    <span class="ws-stat" title="Average tokens in per turn">
                      <span class="ws-stat-label">Tok in</span>
                      <span class="ws-stat-value">{fmtInt(ws.avg_tokens_in)}</span>
                    </span>
                    <span class="ws-stat" title="Average tokens out per turn">
                      <span class="ws-stat-label">Tok out</span>
                      <span class="ws-stat-value">{fmtInt(ws.avg_tokens_out)}</span>
                    </span>
                    <span class="ws-stat" title="Average end-to-end latency per turn">
                      <span class="ws-stat-label">Latency</span>
                      <span class="ws-stat-value">{fmtLatency(ws.avg_elapsed_ms)}</span>
                    </span>
                    <span class="ws-stat" data-accent="true" title="Thumbs-up rate across rated turns">
                      <span class="ws-stat-label">Rated</span>
                      <span class="ws-stat-value">{fmtRating(ws.avg_rating)}</span>
                    </span>
                  {:else}
                    <span class="ws-stat-empty muted">No turns yet</span>
                  {/if}
                </span>
              </button>
              <a
                class="workspace-edit"
                href={`/agentbuilder/${w.id}`}
                aria-label={`Edit ${w.name} in the builder`}
                title="Open in builder"
              >
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" aria-hidden="true">
                  <path
                    d="M4 20h4l10-10-4-4L4 16v4Z"
                    stroke="currentColor"
                    stroke-width="1.5"
                    stroke-linejoin="round"
                  />
                  <path d="m13 6 4 4" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" />
                </svg>
              </a>
            </div>

            {#if isActive}
              <div class="ws-threads">
                <div class="thread-dropdown" data-open={threadDropdownOpen === w.id ? 'true' : 'false'}>
                  <button
                    class="thread-trigger"
                    type="button"
                    aria-haspopup="listbox"
                    aria-expanded={threadDropdownOpen === w.id}
                    onclick={() => toggleThreadDropdown(w.id)}
                  >
                    <span class="thread-trigger-label">
                      {activeThreadLabel ?? (threads.length === 0 ? 'No threads yet' : 'Select a thread…')}
                    </span>
                    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" aria-hidden="true">
                      <path d="m6 9 6 6 6-6" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" />
                    </svg>
                  </button>

                  {#if threadDropdownOpen === w.id}
                    <ul class="thread-menu" role="listbox">
                      {#if threads.length === 0}
                        <li class="thread-empty muted">No threads yet — hit + to create one</li>
                      {:else}
                        {#each threads as t (t.id)}
                          <li class="thread-row">
                            <button
                              type="button"
                              role="option"
                              aria-selected={t.id === activeThreadId}
                              class="thread-option"
                              data-selected={t.id === activeThreadId ? 'true' : 'false'}
                              onclick={() => {
                                openThread(t.id);
                                closeThreadDropdown();
                              }}
                            >{t.label}</button>
                            <button
                              type="button"
                              class="thread-edit"
                              aria-label="Rename thread"
                              title="Rename thread"
                              onclick={(e) => {
                                e.stopPropagation();
                                openRenameModal(t);
                              }}
                            >
                              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" aria-hidden="true">
                                <path
                                  d="M4 20h4l10-10-4-4L4 16v4Z"
                                  stroke="currentColor"
                                  stroke-width="1.5"
                                  stroke-linejoin="round"
                                />
                                <path d="m13 6 4 4" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" />
                              </svg>
                            </button>
                          </li>
                        {/each}
                      {/if}
                    </ul>
                  {/if}
                </div>

                <button
                  class="thread-add"
                  type="button"
                  aria-label="New thread"
                  title="New thread"
                  onclick={() => {
                    closeThreadDropdown();
                    createThread();
                  }}
                >+</button>
              </div>
            {/if}
          </li>
        {/each}
      </ul>
    </aside>
  </section>
</ConsoleShell>

{#if statsModal}
  {@const stats = statsModal}
  <div
    class="modal-backdrop"
    role="presentation"
    onclick={closeStatsModal}
    onkeydown={(e) => {
      if (e.key === 'Escape') closeStatsModal();
    }}
  >
    <div
      class="modal stats-modal"
      role="dialog"
      tabindex="-1"
      aria-modal="true"
      aria-label="Reply stats"
      onclick={(e) => e.stopPropagation()}
      onkeydown={(e) => e.stopPropagation()}
    >
      <header class="modal-header">
        <h2>Reply stats</h2>
        <button class="close" type="button" aria-label="Close" onclick={closeStatsModal}>×</button>
      </header>
      <div class="modal-body stats-body">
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
          <dd>{toolCallsLabel(stats)}</dd>
          <dt>Tokens in</dt>
          <dd>{stats.tokens_in}</dd>
          <dt>Tokens out</dt>
          <dd>{stats.tokens_out}</dd>
        </dl>
      </div>
      <footer class="modal-footer">
        <button class="ghost-button" type="button" onclick={closeStatsModal}>Close</button>
      </footer>
    </div>
  </div>
{/if}

{#if confirmClearOpen}
  <div
    class="modal-backdrop"
    role="presentation"
    onclick={closeClearConfirm}
    onkeydown={(e) => {
      if (e.key === 'Escape') closeClearConfirm();
    }}
  >
    <div
      class="modal"
      role="dialog"
      tabindex="-1"
      aria-modal="true"
      aria-label="Clear thread history"
      onclick={(e) => e.stopPropagation()}
      onkeydown={(e) => e.stopPropagation()}
    >
      <header class="modal-header">
        <h2>Clear thread history?</h2>
        <button class="close" type="button" aria-label="Close" onclick={closeClearConfirm}>×</button>
      </header>
      <div class="modal-body">
        <p>
          This will permanently delete every message in
          <strong>{activeThreadLabel ?? 'this thread'}</strong>. The thread itself stays, but its
          conversation history will be gone.
        </p>
      </div>
      <footer class="modal-footer">
        <button
          class="ghost-button"
          type="button"
          onclick={closeClearConfirm}
          disabled={clearingHistory}
        >No</button>
        <button
          class="primary-button danger"
          type="button"
          onclick={confirmClearHistory}
          disabled={clearingHistory}
        >{clearingHistory ? 'Clearing…' : 'Yes, delete'}</button>
      </footer>
    </div>
  </div>
{/if}

{#if confirmForkOpen}
  <div
    class="modal-backdrop"
    role="presentation"
    onclick={closeForkConfirm}
    onkeydown={(e) => {
      if (e.key === 'Escape') closeForkConfirm();
    }}
  >
    <div
      class="modal"
      role="dialog"
      tabindex="-1"
      aria-modal="true"
      aria-label="Fork thread"
      onclick={(e) => e.stopPropagation()}
      onkeydown={(e) => e.stopPropagation()}
    >
      <header class="modal-header">
        <h2>Fork this thread?</h2>
        <button class="close" type="button" aria-label="Close" onclick={closeForkConfirm}>×</button>
      </header>
      <div class="modal-body">
        <p>
          This copies the last turns (up to 20) of
          <strong>{activeThreadLabel ?? 'this thread'}</strong> into a new thread and switches
          you to it. The original thread stays untouched.
        </p>
      </div>
      <footer class="modal-footer">
        <button
          class="ghost-button"
          type="button"
          onclick={closeForkConfirm}
          disabled={forking}
        >Cancel</button>
        <button
          class="primary-button accent"
          type="button"
          onclick={confirmForkThread}
          disabled={forking}
        >{forking ? 'Forking…' : 'Yes, fork'}</button>
      </footer>
    </div>
  </div>
{/if}

{#if renamingThread}
  <div
    class="modal-backdrop"
    role="presentation"
    onclick={closeRenameModal}
    onkeydown={(e) => {
      if (e.key === 'Escape') closeRenameModal();
    }}
  >
    <div
      class="modal"
      role="dialog"
      tabindex="-1"
      aria-modal="true"
      aria-label="Rename thread"
      onclick={(e) => e.stopPropagation()}
      onkeydown={(e) => e.stopPropagation()}
    >
      <header class="modal-header">
        <h2>Rename thread</h2>
        <button class="close" type="button" aria-label="Close" onclick={closeRenameModal}>×</button>
      </header>
      <div class="modal-body">
        <label class="field-block">
          <span class="field-label">Thread name</span>
          <!-- svelte-ignore a11y_autofocus -->
          <input
            class="field"
            type="text"
            value={renameDraft}
            oninput={(e) => (renameDraft = (e.currentTarget as HTMLInputElement).value)}
            onkeydown={onRenameKeydown}
            autofocus
            disabled={renaming}
          />
        </label>
      </div>
      <footer class="modal-footer">
        <button
          class="ghost-button"
          type="button"
          onclick={closeRenameModal}
          disabled={renaming}
        >Cancel</button>
        <button
          class="primary-button accent"
          type="button"
          onclick={submitRename}
          disabled={renaming || renameDraft.trim().length === 0 || renameDraft.trim() === renamingThread.label}
        >{renaming ? 'Saving…' : 'Save'}</button>
      </footer>
    </div>
  </div>
{/if}

<style>
  .page-header {
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto;
    align-items: end;
    gap: var(--space-4);
  }

  .page-header-text {
    min-width: 0;
  }

  .eyebrow {
    color: var(--color-text-secondary);
    font-size: var(--text-caption-size);
  }

  .page-lead {
    margin: 0;
    font-size: 14px;
    margin-bottom: var(--space-4);
  }

  .playground-layout {
    display: grid;
    grid-template-columns: minmax(0, 1fr) 320px;
    gap: var(--space-4);
    height: calc(100vh - 260px);
    min-height: 560px;
  }

  .chat-panel {
    position: relative;
    display: grid;
    grid-template-rows: 1fr auto;
    gap: var(--space-4);
    min-height: 0;
    border: 1px solid var(--color-border);
    border-radius: var(--radius-md);
    background: var(--color-surface);
    padding: var(--space-4);
    overflow: hidden;
  }

  .messages {
    overflow-y: auto;
    padding: 0 var(--space-2);
    display: flex;
    flex-direction: column;
    gap: var(--space-3);
    min-height: 0;
  }

  .empty-state {
    display: grid;
    place-content: center;
    text-align: center;
    color: var(--color-text-secondary);
    padding: var(--space-8);
    gap: var(--space-2);
  }

  .message-row {
    display: flex;
    align-items: flex-end;
    gap: var(--space-3);
    max-width: 100%;
  }

  .message-row[data-role='user'] {
    justify-content: flex-end;
  }

  .message-row[data-role='assistant'] {
    justify-content: flex-start;
  }

  .bubble-avatar {
    flex-shrink: 0;
    width: 32px;
    height: 32px;
    border-radius: var(--radius-pill);
    display: inline-flex;
    align-items: center;
    justify-content: center;
    font-weight: 600;
    font-size: 12px;
    overflow: hidden;
  }

  .bubble-avatar.assistant {
    background: var(--color-surface-alt);
    color: var(--color-text-secondary);
    border: 1px solid var(--color-border);
  }

  /* Workspace icons are drawn for light surfaces, so in dark mode they
     vanish on a dark circle — keep the avatar disc white there. */
  :global(html[data-mode='dark']) .bubble-avatar.assistant {
    background: #ffffff;
    color: #3d3d3a;
    border-color: transparent;
  }

  .bubble-avatar img {
    background: transparent;
    width: 22px;
    height: 22px;
    object-fit: contain;
  }

  .bubble {
    max-width: min(640px, 70%);
    padding: 10px 14px;
    border-radius: 18px;
    line-height: 1.45;
    font-size: 14px;
    box-shadow: var(--shadow-card);
    border: none;
  }

  /* Bubble colors come from the theme contract so both modes stay readable:
     the user bubble inverts (dark-on-light themes get a dark bubble with
     inverse text and vice versa), the assistant bubble is the accent tint
     with regular text. Every theme/mode pairing keeps ≥4.5:1 contrast. */
  .bubble.user {
    background: var(--color-button-dark);
    color: var(--color-text-inverse);
    /* Balloon: pointy top-left, the other three corners extra-rounded. */
    border-top-left-radius: 0;
  }

  /* Soften the user bubble in both modes by mixing the token toward the
     opposite pole: near-black → dark gray in light mode, near-white →
     light gray in dark mode. Keeps each theme's hue and stays ~7:1 or
     better against the inverse text. */
  :global(html[data-mode='light']) .bubble.user,
  :global(html[data-mode='light']) .bubble-avatar.user {
    background: color-mix(in srgb, var(--color-button-dark) 75%, white);
  }

  :global(html[data-mode='dark']) .bubble.user,
  :global(html[data-mode='dark']) .bubble-avatar.user {
    background: color-mix(in srgb, var(--color-button-dark) 78%, black);
  }

  .bubble.assistant {
    background: var(--color-accent-soft);
    color: var(--color-text-primary);
    /* Balloon: pointy top-right, the other three corners extra-rounded. */
    border-top-right-radius: 0;
  }

  .bubble-stack {
    display: flex;
    flex-direction: column;
    align-items: flex-start;
    gap: 4px;
    min-width: 0;
    max-width: min(640px, 70%);
  }

  .bubble-stack .bubble {
    max-width: 100%;
  }

  .reply-actions {
    display: inline-flex;
    align-items: center;
    gap: 2px;
    padding-left: 4px;
  }

  .reply-action {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 26px;
    height: 26px;
    border: none;
    background: transparent;
    color: var(--color-text-secondary);
    cursor: pointer;
    border-radius: var(--radius-pill);
    padding: 0;
  }

  .reply-action:hover:not(:disabled) {
    background: var(--color-surface-hover);
    color: var(--color-text-primary);
  }

  .reply-action[data-active='true'] {
    background: color-mix(in srgb, var(--color-accent) 18%, var(--color-surface));
    color: var(--color-accent);
  }

  .reply-action:disabled {
    opacity: 0.45;
    cursor: not-allowed;
  }

  .bubble-avatar.user {
    background: var(--color-button-dark);
    color: var(--color-text-inverse);
  }

  .bubble .typing {
    display: inline-flex;
    align-items: center;
    gap: 6px;
  }

  .bubble .typing .dot {
    width: 6px;
    height: 6px;
    border-radius: 50%;
    background: var(--color-text-secondary);
    opacity: 0.5;
    animation: bubble-typing 1.2s infinite ease-in-out;
  }

  .bubble .typing .dot:nth-child(2) {
    animation-delay: 0.15s;
  }

  .bubble .typing .dot:nth-child(3) {
    animation-delay: 0.3s;
  }

  @keyframes bubble-typing {
    0%, 80%, 100% { transform: translateY(0); opacity: 0.4; }
    40% { transform: translateY(-3px); opacity: 1; }
  }

  /* ── live step indicators (while the agent runs) ─────────── */
  .step-chips {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 6px;
  }
  .step-chip {
    display: inline-flex;
    align-items: center;
    gap: 5px;
    padding: 3px 10px;
    border-radius: 999px;
    font-size: 12px;
    font-weight: 500;
    animation: chip-in 0.2s ease;
  }
  .step-status {
    background: color-mix(in srgb, var(--color-text-secondary) 14%, transparent);
    color: var(--color-text-secondary);
  }
  .step-tool {
    background: color-mix(in srgb, var(--color-accent) 14%, transparent);
    color: var(--color-accent);
  }
  .step-spinner {
    width: 12px;
    height: 12px;
    border: 2px solid color-mix(in srgb, var(--color-accent) 30%, transparent);
    border-top-color: var(--color-accent);
    border-radius: 50%;
    animation: spin 0.7s linear infinite;
  }
  @keyframes spin { to { transform: rotate(360deg); } }
  @keyframes chip-in { from { opacity: 0; transform: translateY(3px); } to { opacity: 1; transform: none; } }

  .cursor-blink {
    animation: cursor 1s step-end infinite;
    color: var(--color-accent);
    margin-left: 1px;
  }
  @keyframes cursor { 50% { opacity: 0; } }

  /* ── post-answer trace (collapsible) ─────────────────────── */
  .trace-row {
    margin-top: 4px;
  }
  .trace-toggle {
    display: inline-flex;
    align-items: center;
    gap: 5px;
    padding: 2px 4px;
    background: transparent;
    border: none;
    color: var(--color-text-secondary);
    font-size: 11px;
    cursor: pointer;
    border-radius: 4px;
  }
  .trace-toggle:hover { color: var(--color-text-primary); }
  .trace-caret { transition: transform 0.15s ease; display: inline-block; }
  .trace-caret.open { transform: rotate(90deg); }
  .trace-steps {
    display: flex;
    flex-wrap: wrap;
    gap: 5px;
    margin-top: 5px;
    padding-left: 6px;
  }
  .trace-step {
    padding: 2px 8px;
    border-radius: 6px;
    font-size: 11px;
    background: var(--color-surface-alt);
    color: var(--color-text-secondary);
  }
  .trace-step.err { color: var(--color-danger); }

  .bubble-text {
    margin: 0;
    white-space: pre-wrap;
    word-break: break-word;
  }

  /* Rendered-markdown bubbles: the renderer emits real block elements, so
     drop pre-wrap (which would double the spacing) and give tags a roomy
     vertical rhythm — chat answers read better airy than compact. */
  .bubble-text.markdown {
    white-space: normal;
    line-height: 1.6;
    /* Slightly lighter ink than the UI chrome: answers are long-form prose,
       so take the text down a notch (still ~10:1 on the bubble tint). The
       font ships as a single static weight, so opacity — not font-weight —
       is the reliable way to lighten it. */
    color: color-mix(in srgb, currentColor 86%, transparent);
  }
  .markdown :global(p) {
    margin: 0 0 0.9em;
  }
  .markdown :global(p:last-child) {
    margin-bottom: 0;
  }
  .markdown :global(ul),
  .markdown :global(ol) {
    margin: 0 0 0.9em;
    padding-left: 1.4em;
  }
  .markdown :global(li) {
    margin: 0.35em 0;
  }
  .markdown :global(li > ul),
  .markdown :global(li > ol) {
    margin: 0.35em 0 0;
  }
  .markdown :global(h1),
  .markdown :global(h2),
  .markdown :global(h3),
  .markdown :global(h4),
  .markdown :global(h5),
  .markdown :global(h6) {
    font-weight: 600;
    line-height: 1.25;
  }
  .markdown :global(h1:first-child),
  .markdown :global(h2:first-child),
  .markdown :global(h3:first-child),
  .markdown :global(h4:first-child),
  .markdown :global(h5:first-child),
  .markdown :global(h6:first-child) {
    margin-top: 0;
  }
  /* Size + surrounding space scale with level: bigger titles get more
     breathing room than subheadings. Sizes/margins are in em so they track
     the bubble's base font. */
  .markdown :global(h1) { font-size: 1.6em; margin: 1.1em 0 0.5em; }
  .markdown :global(h2) { font-size: 1.4em; margin: 1em 0 0.45em; }
  .markdown :global(h3) { font-size: 1.2em; margin: 0.9em 0 0.4em; }
  .markdown :global(h4) { font-size: 1.1em; margin: 0.8em 0 0.35em; }
  .markdown :global(h5) { font-size: 1em; margin: 0.7em 0 0.3em; }
  .markdown :global(h6) {
    font-size: 0.9em;
    margin: 0.6em 0 0.3em;
    text-transform: uppercase;
    letter-spacing: 0.03em;
  }
  .markdown :global(code) {
    font-family: var(--font-mono, monospace);
    font-size: 0.9em;
    background: color-mix(in srgb, currentColor 12%, transparent);
    padding: 0.1em 0.35em;
    border-radius: 4px;
  }
  .markdown :global(pre) {
    margin: 0 0 0.9em;
    padding: 0.6em 0.8em;
    overflow-x: auto;
    background: color-mix(in srgb, currentColor 10%, transparent);
    border-radius: 8px;
  }
  .markdown :global(pre code) {
    background: none;
    padding: 0;
  }
  .markdown :global(blockquote) {
    margin: 0 0 0.9em;
    padding-left: 0.8em;
    border-left: 3px solid color-mix(in srgb, currentColor 30%, transparent);
    opacity: 0.9;
  }
  .markdown :global(a) {
    color: inherit;
    text-decoration: underline;
  }
  .markdown :global(strong) {
    font-weight: 600;
  }

  .error-banner {
    margin: 0;
    padding: var(--space-3) var(--space-4);
    background: color-mix(in srgb, var(--color-danger) 14%, transparent);
    color: var(--color-danger);
    font-size: 13px;
    border-top: 1px solid var(--color-border);
  }

  .notice-banner {
    margin: 0;
    padding: var(--space-3) var(--space-4);
    background: color-mix(in srgb, var(--color-success) 14%, transparent);
    color: var(--color-success);
    font-size: 13px;
    border-top: 1px solid var(--color-border);
  }

  .composer-wrap {
    display: flex;
    justify-content: center;
  }

  .composer {
    width: 100%;
    max-width: 760px;
    display: grid;
    grid-template-rows: auto auto auto;
    background: var(--color-surface);
    border: 1px solid var(--color-border);
    border-radius: var(--radius-md);
    overflow: hidden;
  }

  .composer-input {
    resize: none;
    width: 100%;
    padding: 12px 14px 10px;
    border: none;
    background: transparent;
    color: var(--color-text-primary);
    font: inherit;
    line-height: 1.45;
    outline: none;
  }

  .composer-divider {
    height: 1px;
    background: var(--color-border);
    margin: 0 var(--space-3);
  }

  .composer-actions {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 6px 10px;
  }

  .composer-actions-left {
    display: inline-flex;
    align-items: center;
    gap: 2px;
  }

  .icon-action {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 30px;
    height: 30px;
    border: none;
    background: transparent;
    color: var(--color-text-secondary);
    cursor: pointer;
    border-radius: var(--radius-pill);
    padding: 0;
  }

  .icon-action:hover:not(:disabled) {
    background: var(--color-surface-hover);
    color: var(--color-text-primary);
  }

  .icon-action:disabled {
    cursor: not-allowed;
    opacity: 0.45;
  }

  .icon-action.send {
    background: var(--color-accent);
    color: var(--color-text-inverse);
  }

  .icon-action.send:hover:not(:disabled) {
    background: var(--color-accent);
    filter: brightness(0.95);
    color: var(--color-text-inverse);
  }

  .icon-action.send:disabled {
    background: color-mix(in srgb, var(--color-accent) 35%, var(--color-surface));
    color: var(--color-text-inverse);
  }

  /* Workspace lane */
  .workspace-lane {
    display: flex;
    flex-direction: column;
    border: 1px solid var(--color-border);
    border-radius: var(--radius-md);
    background: var(--color-surface-alt);
    overflow: hidden;
    min-height: 0;
  }

  .lane-header {
    background: var(--color-accent);
    padding: var(--space-4);
    border-bottom: 1px solid var(--color-border);
    display: grid;
    gap: 4px;
  }

  .lane-title {
    margin: 0;
    font-size: 14px;
    color: var(--color-text-inverse);
    font-weight: 700;
  }

  .lane-sub {
    margin: 0;
    font-size: 12px;
    color: var(--color-text-inverse);
  }

  .lane-list {
    list-style: none;
    margin: 0;
    padding: 0;
    overflow-y: auto;
    min-height: 0;
    flex: 1;
  }

  .workspace-row {
    background: var(--color-surface-alt);
    border-bottom: 1px solid var(--color-border);
  }

  .workspace-row[data-stripe='b'] {
    background: color-mix(in srgb, var(--color-text-primary) 6%, var(--color-surface-alt));
  }

  .workspace-row[data-active='true'] {
    background: color-mix(in srgb, var(--color-accent) 14%, var(--color-surface));
    border-left: 3px solid var(--color-accent);
  }

  .workspace-top {
    display: flex;
    align-items: stretch;
    gap: var(--space-2);
  }

  .workspace-head {
    display: grid;
    gap: 4px;
    flex: 1;
    min-width: 0;
    text-align: left;
    padding: var(--space-3) var(--space-2) var(--space-3) var(--space-4);
    border: none;
    background: transparent;
    color: var(--color-text-primary);
    cursor: pointer;
    font: inherit;
  }

  .workspace-row[data-active='true'] .workspace-head {
    padding-left: calc(var(--space-4) - 3px);
  }

  .workspace-row:not([data-active='true']):hover {
    background: var(--color-surface-hover);
  }

  .workspace-edit {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    flex-shrink: 0;
    width: 32px;
    margin: var(--space-3) var(--space-3) var(--space-3) 0;
    border: 1px solid var(--color-border);
    border-radius: var(--radius-sm);
    background: transparent;
    color: var(--color-text-secondary);
    text-decoration: none;
    align-self: start;
    height: 32px;
  }

  .workspace-edit:hover {
    background: var(--color-surface-hover);
    color: var(--color-text-primary);
    border-color: var(--color-text-secondary);
  }

  .ws-threads {
    display: flex;
    align-items: center;
    gap: var(--space-2);
    padding: 0 var(--space-4) var(--space-3);
  }

  .workspace-row[data-active='true'] .ws-threads {
    padding-left: calc(var(--space-4) - 3px);
  }

  .thread-dropdown {
    position: relative;
    flex: 1;
    min-width: 0;
  }

  .thread-trigger {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: var(--space-2);
    width: 100%;
    padding: 6px 10px;
    border: 1px solid var(--color-border);
    border-radius: var(--radius-md);
    background: var(--color-surface);
    color: var(--color-text-primary);
    font: inherit;
    font-size: 12px;
    cursor: pointer;
    text-align: left;
  }

  .thread-trigger:hover {
    background: var(--color-surface-hover);
  }

  .thread-trigger-label {
    flex: 1;
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .thread-dropdown[data-open='true'] .thread-trigger svg {
    transform: rotate(180deg);
        border-radius: var(--radius-md);
  }

  .thread-menu {
    position: absolute;
    top: calc(100% + 4px);
    left: 0;
    right: 0;
    z-index: 10;
    list-style: none;
    margin: 0;
    padding: 4px;
    background: var(--color-surface);
    border: 1px solid var(--color-border);
    border-radius: var(--radius-md);
    box-shadow: 0 8px 24px rgba(15, 23, 42, 0.12);
    max-height: 240px;
    overflow-y: auto;
  }

  .thread-empty {
    padding: 6px 8px;
    font-size: 12px;
  }

  .thread-row {
    display: flex;
    align-items: center;
    gap: 2px;
  }

  .thread-option {
    flex: 1;
    min-width: 0;
    display: block;
    padding: 6px 8px;
    border: none;
    background: transparent;
    color: var(--color-text-primary);
    font: inherit;
    font-size: 12px;
    text-align: left;
    cursor: pointer;
    border-radius: var(--radius-sm);
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .thread-edit {
    flex-shrink: 0;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 24px;
    height: 24px;
    border: none;
    background: transparent;
    color: var(--color-text-secondary);
    cursor: pointer;
    border-radius: var(--radius-sm);
    padding: 0;
  }

  .thread-edit:hover {
    background: var(--color-surface-hover);
    color: var(--color-text-primary);
  }

  .thread-option:hover {
    background: var(--color-surface-hover);
  }

  .thread-option[data-selected='true'] {
    background: color-mix(in srgb, var(--color-accent) 18%, var(--color-surface));
    color: var(--color-text-primary);
  }

  .thread-add {
    flex-shrink: 0;
    width: 28px;
    height: 28px;
    border: 1px solid var(--color-border);
    border-radius: var(--radius-sm);
    background: var(--color-surface);
    color: var(--color-text-primary);
    font-size: 18px;
    line-height: 1;
    cursor: pointer;
    padding: 0;
    display: inline-flex;
    align-items: center;
    justify-content: center;
  }

  .thread-add:hover {
    background: var(--color-surface-hover);
  }

  /* Rename modal */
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
    box-shadow: 0 24px 64px rgba(15, 23, 42, 0.25);
    width: min(440px, 100%);
    display: flex;
    flex-direction: column;
    overflow: hidden;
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

  .close:hover {
    background: var(--color-surface-hover);
    color: var(--color-text-primary);
  }

  .modal-body {
    padding: var(--space-4) var(--space-6);
  }

  .modal-footer {
    display: flex;
    justify-content: flex-end;
    gap: var(--space-2);
    padding: var(--space-3) var(--space-6);
    border-top: 1px solid var(--color-border);
  }

  .field-block {
    display: grid;
    gap: 6px;
  }

  .field-label {
    font-size: 13px;
    font-weight: 600;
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

  .ghost-button:hover:not(:disabled) {
    background: var(--color-surface-hover);
  }

  .ghost-button:disabled {
    opacity: 0.5;
    cursor: not-allowed;
  }

  .primary-button.danger {
    background: var(--color-danger);
    color: var(--color-text-inverse);
    border-color: var(--color-danger);
  }

  .primary-button.danger:hover:not(:disabled) {
    filter: brightness(0.95);
  }

  /* Stats modal */
  .stats-modal {
    width: min(640px, 100%);
  }

  .stats-body {
    max-height: 60vh;
    overflow-y: auto;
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

  .ws-name {
    font-weight: 600;
    font-size: 13px;
    color: var(--color-accent);
  }

  .ws-desc {
    font-size: 12px;
    overflow: hidden;
    text-overflow: ellipsis;
    display: -webkit-box;
    -webkit-line-clamp: 2;
    line-clamp: 2;
    -webkit-box-orient: vertical;
  }

  .ws-meta {
    display: flex;
    gap: 6px;
    margin-top: 4px;
  }

  /* Per-agent overview: averaged turn stats under each workspace. */
  .ws-stats {
    display: flex;
    flex-wrap: wrap;
    align-items: baseline;
    gap: 4px 14px;
    margin-top: 8px;
  }

  .ws-stat {
    display: inline-flex;
    align-items: baseline;
    gap: 5px;
  }

  .ws-stat-label {
    font-size: 9px;
    line-height: 1;
    text-transform: uppercase;
    letter-spacing: 0.06em;
    font-weight: 600;
    color: var(--color-text-secondary);
  }

  .ws-stat-value {
    font-size: 12px;
    line-height: 1;
    font-weight: 650;
    color: var(--color-text-primary);
    font-variant-numeric: tabular-nums;
    letter-spacing: -0.01em;
  }

  .ws-stat[data-accent='true'] .ws-stat-value {
    color: var(--color-accent);
  }

  .ws-stat-empty {
    font-size: 11px;
  }

  .badge {
    font-size: 10px;
    line-height: 1;
    padding: 4px 6px;
    border-radius: var(--radius-pill);
    background: var(--color-surface);
    border: 1px solid var(--color-border);
    color: var(--color-text-secondary);
  }

  @media (max-width: 960px) {
    .playground-layout {
      grid-template-columns: 1fr;
      height: auto;
    }
  }
</style>
