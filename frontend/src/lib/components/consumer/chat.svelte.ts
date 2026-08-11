import { tick } from 'svelte';
import type { WorkspaceListItem } from '$lib/types/workspace';

/** DTOs loosely mirroring backend pydantic shapes. */
export type ThreadDto = {
  id: string;
  label: string;
  workspace_id: string;
  user_id: string | null;
  last_used: string;
  last_used_llm_provider_id: string | null;
};

export type MessageDto = {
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

export type StepChip =
  | { type: 'status'; text: string }
  | { type: 'tool'; name: string; label: string };

// ---------------------------------------------------------------------------
// Attachments (multimodal turns)
// ---------------------------------------------------------------------------

/** Give up on a silent SSE stream. Strictly longer than the server's own
 *  120s per-event budget so a live-but-slow turn is never cut short here. */
const STREAM_IDLE_TIMEOUT_MS = 180_000;

export const MAX_ATTACHMENTS = 5;
export const MAX_ATTACHMENT_BYTES = 5 * 1024 * 1024; // 5 MB per file

/** Mirrors the backend allowlist in app/agent/attachments.py. */
export const ATTACHMENT_ACCEPT = [
  'application/pdf',
  'image/png',
  'image/jpeg',
  'image/webp',
  'image/gif',
  'text/plain',
  'text/markdown',
  'text/csv',
  'text/tab-separated-values',
  'application/json',
  'application/xml',
  'text/xml',
  '.pdf',
  '.png',
  '.jpg',
  '.jpeg',
  '.webp',
  '.gif',
  '.txt',
  '.md',
  '.csv',
  '.tsv',
  '.json',
  '.xml',
  '.yaml',
  '.yml'
].join(',');

const ALLOWED_EXTENSIONS = new Set([
  'pdf',
  'png',
  'jpg',
  'jpeg',
  'webp',
  'gif',
  'txt',
  'md',
  'markdown',
  'csv',
  'tsv',
  'json',
  'xml',
  'yaml',
  'yml'
]);

export type PendingAttachment = {
  name: string;
  mime: string;
  size: number;
  dataB64: string;
};

export function formatBytes(bytes: number): string {
  if (bytes >= 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  if (bytes >= 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${bytes} B`;
}

/** The backend folds attachment payloads into the persisted user message as
 *  ``[[attachment:name]]…[[/attachment]]`` / ``[[attachment-image:name]]``
 *  markers. Fold them back into filename chips for display. */
export function parseUserContent(content: string): { text: string; attachments: string[] } {
  const attachments: string[] = [];
  let text = content.replace(
    /\n*\[\[attachment:([^\]]+)\]\][\s\S]*?\[\[\/attachment\]\]/g,
    (_, name: string) => {
      attachments.push(name);
      return '';
    }
  );
  text = text.replace(/\n*\[\[attachment-image:([^\]]+)\]\]/g, (_, name: string) => {
    attachments.push(name);
    return '';
  });
  return { text: text.trim(), attachments };
}

function fileToBase64(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onerror = () => reject(reader.error ?? new Error('read failed'));
    reader.onload = () => {
      // readAsDataURL yields "data:<mime>;base64,<payload>" — keep the payload.
      const result = String(reader.result ?? '');
      resolve(result.slice(result.indexOf(',') + 1));
    };
    reader.readAsDataURL(file);
  });
}

function isAllowedFile(file: File): boolean {
  const ext = file.name.split('.').pop()?.toLowerCase() ?? '';
  return ALLOWED_EXTENSIONS.has(ext);
}

export function relativeTime(iso: string | null | undefined): string {
  if (!iso) return '';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '';
  const diff = (Date.now() - d.getTime()) / 1000;
  if (diff < 60) return 'just now';
  if (diff < 3600) return `${Math.floor(diff / 60)}m ago`;
  if (diff < 86400) return `${Math.floor(diff / 3600)}h ago`;
  return `${Math.floor(diff / 86400)}d ago`;
}

/** Threads are created lazily on the first send, so the first query is what
 *  names the session: collapsed whitespace, cut at a word boundary. */
export function threadLabelFromQuery(query: string): string {
  const collapsed = query.replace(/\s+/g, ' ').trim();
  if (!collapsed) return 'New session';
  if (collapsed.length <= 60) return collapsed;
  const cut = collapsed.slice(0, 59);
  const lastSpace = cut.lastIndexOf(' ');
  return (lastSpace > 30 ? cut.slice(0, lastSpace) : cut).trimEnd() + '…';
}

/** Backend faults arrive as raw adapter text ("502: Anthropic api_key is
 *  required", "Connection refused", …). Consumer shells are end-user surfaces,
 *  so lead with a plain-language sentence and keep the technical detail in
 *  parentheses for whoever admins the workspace. */
const PROVIDER_HINTS: { test: RegExp; text: string }[] = [
  {
    test: /api[_ -]?key|unauthor|forbidden|invalid[_ -]?key|credential|401|403/,
    text: "The AI provider wouldn't accept this workspace's credentials."
  },
  {
    test: /rate[_ -]?limit|429|quota|billing|insufficient[_ -]?funds|credit/,
    text: 'The AI provider is busy or out of quota right now.'
  },
  {
    test: /timed out|timeout|deadline/,
    text: 'The AI provider took too long to answer.'
  },
  {
    test: /connect|network|unreachable|refused|dns|resolve|502|503|504/,
    text: "The AI provider couldn't be reached."
  },
  {
    test: /model|deployment|not found|404/,
    text: "The configured model isn't available from the AI provider."
  }
];

export function friendlyProviderError(raw: string): string {
  // Strip the HTTP status FastAPI prefixes onto the detail ("502: …").
  const detail = raw.replace(/^\d{3}:\s*/, '').trim();
  const hint = PROVIDER_HINTS.find((h) => h.test.test(detail.toLowerCase()));
  const lead = hint?.text ?? 'The AI provider had a problem.';
  return detail ? `${lead} (${detail})` : lead;
}

async function readErrorMessage(resp: Response, fallback: string): Promise<string> {
  try {
    const body = await resp.json();
    if (body && typeof body === 'object' && 'detail' in body) {
      const detail = (body as { detail?: unknown }).detail;
      if (typeof detail === 'string') return detail;
    }
  } catch {
    // ignore
  }
  return `${fallback} (status ${resp.status})`;
}

/** Headless chat state machine shared by every consumer-dashboard style.
 *
 *  All server interaction (workspace → thread → message loading, SSE
 *  streaming of new turns) lives here so the three visual shells stay
 *  markup-and-CSS only. Shells bind their scroll container through
 *  ``messagesEl`` so auto-scroll follows streaming output. */
export class ConsumerChat {
  workspaces: WorkspaceListItem[];

  activeWorkspaceId = $state<string | null>(null);
  threads = $state<ThreadDto[]>([]);
  activeThreadId = $state<string | null>(null);
  messages = $state<MessageDto[]>([]);
  composer = $state('');
  pendingUser = $state<string | null>(null);
  sending = $state(false);

  attachments = $state<PendingAttachment[]>([]);
  attachmentError = $state<string | null>(null);
  /** Names shown under the optimistic user bubble while a turn streams. */
  pendingAttachmentNames = $state<string[]>([]);

  stepIndicators = $state<StepChip[]>([]);
  streamingText = $state<string>('');

  /** ``{ assistant_message_id: 1 | 0 | null }`` — thumbs state for every reply
   *  in the open thread. Rehydrated with the messages so historical replies
   *  keep their verdict across reloads. */
  ratings = $state<Record<string, number | null>>({});
  /** Message ids with an in-flight rating PATCH, so the pair can't be
   *  double-clicked into a state the server disagrees with. */
  ratingBusy = $state<Record<string, boolean>>({});

  loadingThreads = $state(false);
  loadingMessages = $state(false);
  deletingThreadId = $state<string | null>(null);
  forking = $state(false);
  errorMessage = $state<string | null>(null);
  /** Transient success note (e.g. after forking); auto-clears. */
  noticeMessage = $state<string | null>(null);
  private noticeTimer: ReturnType<typeof setTimeout> | undefined;

  private showNotice(text: string) {
    this.noticeMessage = text;
    clearTimeout(this.noticeTimer);
    this.noticeTimer = setTimeout(() => (this.noticeMessage = null), 5000);
  }

  /** Scroll container for the message list; each shell binds its own. */
  messagesEl: HTMLElement | undefined = $state();

  /** Invoked after a turn that carried attachments completes — the backend
   *  stores their extracted text as artifacts, so shells refresh the grid. */
  onArtifactsChanged: (() => void) | null = null;

  constructor(workspaces: WorkspaceListItem[]) {
    this.workspaces = workspaces;
  }

  get activeWorkspace(): WorkspaceListItem | null {
    return this.workspaces.find((w) => w.id === this.activeWorkspaceId) ?? null;
  }

  get activeThread(): ThreadDto | null {
    return this.threads.find((t) => t.id === this.activeThreadId) ?? null;
  }

  async selectWorkspace(workspaceId: string) {
    if (this.activeWorkspaceId === workspaceId) return;
    this.activeWorkspaceId = workspaceId;
    this.activeThreadId = null;
    this.messages = [];
    this.ratings = {};
    this.threads = [];
    await this.refreshThreads();
  }

  async refreshThreads() {
    if (!this.activeWorkspaceId) return;
    this.loadingThreads = true;
    this.errorMessage = null;
    try {
      const resp = await fetch(`/api/chat/workspaces/${this.activeWorkspaceId}/threads/mine`);
      if (!resp.ok) {
        this.errorMessage = await readErrorMessage(resp, 'Failed to load sessions.');
        return;
      }
      this.threads = (await resp.json()) as ThreadDto[];
      // Auto-open the most recently used session.
      if (!this.activeThreadId && this.threads.length > 0) {
        await this.openThread(this.threads[0].id);
      }
    } catch (err) {
      this.errorMessage = `Failed to load sessions: ${err instanceof Error ? err.message : String(err)}`;
    } finally {
      this.loadingThreads = false;
    }
  }

  async openThread(threadId: string) {
    if (this.activeThreadId === threadId) return;
    this.activeThreadId = threadId;
    this.messages = [];
    this.ratings = {};
    await this.loadMessages(threadId);
  }

  /** ``silent``: re-read a thread that is already on screen (the refresh after
   *  a turn). It skips the loading placeholder — which would otherwise be
   *  inserted above a bottom-pinned list and reflow it — and skips the scroll,
   *  so no render flushes between the fetch landing and the caller clearing
   *  its optimistic bubbles. That keeps the swap to a single frame. */
  async loadMessages(threadId: string, opts: { silent?: boolean } = {}) {
    if (!opts.silent) {
      this.loadingMessages = true;
      this.errorMessage = null;
    }
    try {
      // Ratings ride along in parallel — a serial second round trip here would
      // reintroduce exactly the reload delay the silent path exists to avoid.
      const [resp, ratingsResp] = await Promise.all([
        fetch(`/api/chat/threads/${threadId}/messages`),
        fetch(`/api/chat/threads/${threadId}/ratings`)
      ]);
      if (ratingsResp.ok) {
        this.ratings = (await ratingsResp.json()) as Record<string, number | null>;
      }
      // A failed ratings fetch leaves the thumbs unlit rather than clearing
      // them — the messages are what matter, and the next load retries.
      if (!resp.ok) {
        this.errorMessage = await readErrorMessage(resp, 'Failed to load messages.');
        return;
      }
      // Drop tool-call placeholder rows and empty-content assistant rows so
      // the chat surface stays clean — they're useful for replay debugging
      // but noisy in an end-user view.
      const raw = (await resp.json()) as MessageDto[];
      this.messages = raw.filter(
        (m) =>
          m.role !== 'tool' &&
          !(m.role === 'assistant' && !m.content) &&
          m.role !== 'system'
      );
      if (!opts.silent) await this.scrollToBottom();
    } catch (err) {
      this.errorMessage = `Failed to load messages: ${err instanceof Error ? err.message : String(err)}`;
    } finally {
      if (!opts.silent) this.loadingMessages = false;
    }
  }

  /** Thumbs verdict for a reply: 1 good, 0 bad, null unrated. */
  ratingFor(messageId: string): number | null {
    return this.ratings[messageId] ?? null;
  }

  /** Record (or clear) a thumbs rating on an assistant reply. Clicking the lit
   *  thumb again clears the verdict, so a mis-click is always undoable. The
   *  update is optimistic and reverts if the server rejects it. */
  async rateMessage(messageId: string, next: 0 | 1) {
    if (this.ratingBusy[messageId]) return;
    const previous = this.ratings[messageId] ?? null;
    const target: number | null = previous === next ? null : next;

    this.ratings = { ...this.ratings, [messageId]: target };
    this.ratingBusy = { ...this.ratingBusy, [messageId]: true };
    try {
      const resp = await fetch(`/api/chat/messages/${messageId}/rating`, {
        method: 'PATCH',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({ user_rating: target })
      });
      if (!resp.ok) {
        this.ratings = { ...this.ratings, [messageId]: previous };
        // Ratings hang off the turn's stats row, which older replies (and any
        // turn that failed before stats were written) don't have.
        this.errorMessage =
          resp.status === 404
            ? "This reply is too old to rate — it has no recorded stats."
            : await readErrorMessage(resp, 'Failed to record your rating.');
      }
    } catch (err) {
      this.ratings = { ...this.ratings, [messageId]: previous };
      this.errorMessage = `Failed to record your rating: ${err instanceof Error ? err.message : String(err)}`;
    } finally {
      const { [messageId]: _drop, ...rest } = this.ratingBusy;
      this.ratingBusy = rest;
    }
  }

  /** Fork the open session (confirm included, so the four shells stay
   *  lean): the server creates a new thread pre-seeded with the last (≤20)
   *  visible turns, and we switch straight to it. */
  async forkThread() {
    if (!this.activeThreadId || this.sending || this.forking) return;
    const label = this.activeThread?.label ?? 'this chat';
    if (
      !confirm(
        `Fork '${label}'? The last turns (up to 20) are copied into a new chat and you switch to it.`
      )
    ) {
      return;
    }
    this.forking = true;
    this.errorMessage = null;
    try {
      const resp = await fetch(`/api/chat/threads/${this.activeThreadId}/fork`, {
        method: 'POST'
      });
      if (!resp.ok) {
        this.errorMessage = await readErrorMessage(resp, 'Failed to fork chat.');
        return;
      }
      const thread = (await resp.json()) as ThreadDto;
      this.threads = [thread, ...this.threads];
      this.activeThreadId = thread.id;
      this.messages = [];
      await this.loadMessages(thread.id);
      this.showNotice(`Forked into '${thread.label}' — you're now chatting in the copy.`);
    } catch (err) {
      this.errorMessage = `Failed to fork chat: ${err instanceof Error ? err.message : String(err)}`;
    } finally {
      this.forking = false;
    }
  }

  /** Delete a session (confirm included, so the four shells stay lean);
   *  clears the message view when the open session is the one deleted. */
  async deleteThread(thread: ThreadDto) {
    if (this.sending || this.deletingThreadId) return;
    if (!confirm(`Delete chat '${thread.label}'? This cannot be undone.`)) return;
    this.deletingThreadId = thread.id;
    this.errorMessage = null;
    try {
      const resp = await fetch(`/api/chat/threads/${thread.id}`, { method: 'DELETE' });
      if (!resp.ok && resp.status !== 404) {
        this.errorMessage = await readErrorMessage(resp, 'Failed to delete chat.');
        return;
      }
      // 404 means it's already gone — dropping the row is right either way.
      this.threads = this.threads.filter((t) => t.id !== thread.id);
      if (this.activeThreadId === thread.id) {
        this.activeThreadId = null;
        this.messages = [];
      }
    } catch (err) {
      this.errorMessage = `Failed to delete chat: ${err instanceof Error ? err.message : String(err)}`;
    } finally {
      this.deletingThreadId = null;
    }
  }

  async scrollToBottom() {
    await tick();
    if (this.messagesEl) this.messagesEl.scrollTop = this.messagesEl.scrollHeight;
  }

  // ---- Attachments --------------------------------------------------------

  async addFiles(files: FileList | File[] | null | undefined) {
    if (!files) return;
    this.attachmentError = null;
    for (const file of Array.from(files)) {
      if (this.attachments.length >= MAX_ATTACHMENTS) {
        this.attachmentError = `Max ${MAX_ATTACHMENTS} files per message.`;
        break;
      }
      if (!isAllowedFile(file)) {
        this.attachmentError = `'${file.name}' is not a supported type (PDF, images, or text files).`;
        continue;
      }
      if (file.size > MAX_ATTACHMENT_BYTES) {
        this.attachmentError = `'${file.name}' is ${formatBytes(file.size)} — the limit is 5 MB per file.`;
        continue;
      }
      if (this.attachments.some((a) => a.name === file.name && a.size === file.size)) {
        continue; // silently skip duplicates
      }
      try {
        const dataB64 = await fileToBase64(file);
        this.attachments = [
          ...this.attachments,
          { name: file.name, mime: file.type, size: file.size, dataB64 }
        ];
      } catch {
        this.attachmentError = `Could not read '${file.name}'.`;
      }
    }
  }

  removeAttachment(index: number) {
    this.attachments = this.attachments.filter((_, i) => i !== index);
    this.attachmentError = null;
  }

  private async ensureThread(query: string): Promise<string | null> {
    if (this.activeThreadId) return this.activeThreadId;
    if (!this.activeWorkspaceId) return null;
    const resp = await fetch(`/api/chat/workspaces/${this.activeWorkspaceId}/threads`, {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ label: threadLabelFromQuery(query) })
    });
    if (!resp.ok) {
      this.errorMessage = await readErrorMessage(resp, 'Failed to create session.');
      return null;
    }
    const thread = (await resp.json()) as ThreadDto;
    this.threads = [thread, ...this.threads];
    this.activeThreadId = thread.id;
    return thread.id;
  }

  async sendMessage() {
    let query = this.composer.trim();
    if ((!query && this.attachments.length === 0) || this.sending || !this.activeWorkspaceId) {
      return;
    }
    // Attachment-only sends get a neutral instruction so the model has a task.
    if (!query) query = 'Please review the attached file(s).';
    const threadId = await this.ensureThread(query);
    if (!threadId) return;

    const sentAttachments = this.attachments;
    this.pendingUser = query;
    this.pendingAttachmentNames = sentAttachments.map((a) => a.name);
    this.composer = '';
    this.attachments = [];
    this.attachmentError = null;
    this.sending = true;
    this.errorMessage = null;
    this.stepIndicators = [];
    this.streamingText = '';
    await this.scrollToBottom();

    // Put the query and uploads back in the composer when the turn never
    // reached the model, so the user can retry without retyping or re-picking.
    // The backend rolls its transaction back on a provider fault, so nothing
    // was persisted and a resend can't duplicate the turn.
    const restoreComposer = () => {
      if (sentAttachments.length > 0 && this.attachments.length === 0) {
        this.attachments = sentAttachments;
      }
      if (!this.composer.trim()) this.composer = query;
    };

    // The turn is only successful if the server said so. Anything else — a
    // provider fault, a dropped connection, a stream that just stops — has to
    // surface as a warning rather than a silently vanishing bubble.
    let terminalEvent: 'done' | 'error' | null = null;

    // Watchdog: the server's own per-event budget is 120s, so silence past
    // this means the connection itself died and reader.read() would otherwise
    // wait forever with the composer stuck disabled.
    const controller = new AbortController();
    let idleTimedOut = false;
    let idleTimer: ReturnType<typeof setTimeout> | undefined;
    const armIdleTimer = () => {
      clearTimeout(idleTimer);
      idleTimer = setTimeout(() => {
        idleTimedOut = true;
        controller.abort();
      }, STREAM_IDLE_TIMEOUT_MS);
    };

    try {
      armIdleTimer();
      const resp = await fetch(`/api/chat/threads/${threadId}/chats/stream`, {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({
          query,
          attachments: sentAttachments.map((a) => ({
            name: a.name,
            mime: a.mime,
            data_b64: a.dataB64
          }))
        }),
        signal: controller.signal
      });

      if (!resp.ok || !resp.body) {
        this.errorMessage = friendlyProviderError(
          await readErrorMessage(resp, 'Failed to send message.')
        );
        this.pendingUser = null;
        restoreComposer();
        return;
      }

      const reader = resp.body.getReader();
      const decoder = new TextDecoder();
      let buf = '';

      outer: while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        armIdleTimer();
        buf += decoder.decode(value, { stream: true });
        const parts = buf.split('\n\n');
        buf = parts.pop() ?? '';

        for (const block of parts) {
          let eventName = '';
          let dataStr = '';
          for (const line of block.split('\n')) {
            if (line.startsWith('event:')) eventName = line.slice(6).trim();
            if (line.startsWith('data:')) dataStr = line.slice(5).trim();
          }
          if (!dataStr) continue;
          let payload: Record<string, unknown>;
          try {
            payload = JSON.parse(dataStr);
          } catch {
            continue;
          }

          if (eventName === 'status') {
            this.stepIndicators = [
              ...this.stepIndicators,
              { type: 'status', text: String(payload.text ?? '') }
            ];
            await this.scrollToBottom();
          } else if (eventName === 'tool_call') {
            const name = String(payload.name ?? '');
            this.stepIndicators = [
              ...this.stepIndicators,
              { type: 'tool', name, label: String(payload.label ?? name) }
            ];
            await this.scrollToBottom();
          } else if (eventName === 'token') {
            this.streamingText += String(payload.text ?? '');
            await this.scrollToBottom();
          } else if (eventName === 'error') {
            terminalEvent = 'error';
            this.errorMessage = friendlyProviderError(
              String(payload.detail ?? 'Failed to send message.')
            );
            break outer;
          } else if (eventName === 'done') {
            terminalEvent = 'done';
            break outer;
          }
        }
      }

      if (terminalEvent === null) {
        // The body ended without a done/error event: the worker died or a
        // proxy cut the stream mid-turn. The answer may still land server-side.
        this.errorMessage =
          'The connection to your assistant dropped before it finished. ' +
          'Any answer it did produce will show up when you reopen this chat.';
      } else if (terminalEvent === 'error') {
        // A fault before the model replied — the server rolled the turn back,
        // so hand the query back for a one-key retry.
        restoreComposer();
      }

      // loadMessages/refreshThreads clear errorMessage on entry, which is
      // right for their own failures but would erase the warning we just set.
      const turnError = this.errorMessage;

      // Swap, then clear. The optimistic bubbles stay up for the whole reload
      // round trip, and only come down in the same tick the server copy is
      // assigned — so the thread never renders a frame that is missing both
      // the question and the answer. Clearing first made that gap as long as
      // the query took, which is what blinked on a slow database.
      await this.loadMessages(threadId, { silent: true });
      this.pendingUser = null;
      this.pendingAttachmentNames = [];
      this.streamingText = '';
      this.stepIndicators = [];
      await this.scrollToBottom();

      await this.refreshThreads();
      if (turnError) this.errorMessage = turnError;
      if (terminalEvent === 'done' && sentAttachments.length > 0) this.onArtifactsChanged?.();
    } catch (err) {
      this.errorMessage = idleTimedOut
        ? 'Your assistant stopped responding, so we gave up waiting. ' +
          'It may still be working — reopen this chat in a moment to check.'
        : friendlyProviderError(err instanceof Error ? err.message : String(err));
      this.pendingUser = null;
      if (!idleTimedOut) restoreComposer();
    } finally {
      clearTimeout(idleTimer);
      this.sending = false;
      this.stepIndicators = [];
      this.streamingText = '';
      this.pendingAttachmentNames = [];
    }
  }

  onComposerKeydown(event: KeyboardEvent) {
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault();
      void this.sendMessage();
    }
  }

  startNewSession() {
    if (!this.activeWorkspaceId) return;
    this.activeThreadId = null;
    this.messages = [];
    this.ratings = {};
    this.composer = '';
    this.attachments = [];
    this.attachmentError = null;
  }
}
