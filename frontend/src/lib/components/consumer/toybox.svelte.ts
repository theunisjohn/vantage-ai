import type { Artifacts } from '$lib/components/consumer/artifacts.svelte';
import type { ConsumerChat } from '$lib/components/consumer/chat.svelte';

/** The consumer dashboard's toy-box tools. Mirrors the backend contract in
 *  app/routers/v1/chat/toybox.py. */
export type ToyTool = 'humanizer' | 'visualizer' | 'summarizer' | 'formatter';
export type ExportFormat = 'pdf' | 'md' | 'pptx';

export const MAX_TOY_TURNS = 20;
export const EXPORT_FORMATS: ExportFormat[] = ['pdf', 'md', 'pptx'];

export const TOY_TOOLS: {
  id: ToyTool;
  label: string;
  desc: string;
  /** Whether the tool exposes the "how many turns" selector. */
  usesTurns: boolean;
}[] = [
  {
    id: 'humanizer',
    label: 'Humanizer',
    desc: 'Rewrite the last reply in a human voice',
    usesTurns: false
  },
  {
    id: 'visualizer',
    label: 'Visualizer',
    desc: 'Turn the last reply into a visual overview',
    usesTurns: false
  },
  {
    id: 'summarizer',
    label: 'Summarizer',
    desc: 'Condense recent turns into a brief',
    usesTurns: true
  },
  {
    id: 'formatter',
    label: 'Formatter',
    desc: 'Export recent turns to PDF, MD, or PPTX',
    usesTurns: true
  }
];

export type DashboardSpec = {
  title: string;
  kpis: { label: string; value: string; delta: string | null }[];
  charts: {
    type: 'bar' | 'line' | 'pie';
    title: string;
    labels: string[];
    series: { name: string; values: number[] }[];
  }[];
  highlights: string[];
};

type TransformResponse = {
  tool: string;
  kind: 'markdown' | 'dashboard';
  content: string | null;
  spec: DashboardSpec | null;
};

async function readErrorDetail(resp: Response, fallback: string): Promise<string> {
  try {
    const body = await resp.json();
    if (body && typeof body === 'object' && typeof body.detail === 'string') {
      return body.detail;
    }
  } catch {
    // ignore
  }
  return `${fallback} (status ${resp.status})`;
}

/** Headless toy-box state machine shared by every consumer-dashboard style.
 *
 *  Like ConsumerChat, all server interaction lives here so the visual shells
 *  stay markup-and-CSS only: they render the tool launcher buttons and drop
 *  a themed ToyBoxPanel on top of this state. */
export class ToyBox {
  openTool = $state<ToyTool | null>(null);
  busy = $state(false);
  error = $state<string | null>(null);

  /** Result of the last transform run (humanizer/visualizer/summarizer). */
  resultKind = $state<'markdown' | 'dashboard' | null>(null);
  resultText = $state<string>('');
  spec = $state<DashboardSpec | null>(null);
  /** Set after a formatter run so the panel can confirm the download. */
  exportedFile = $state<string | null>(null);

  turns = $state(1);
  format = $state<ExportFormat>('pdf');
  /** Optional name for the artifact this run stores in the library. */
  name = $state('');

  constructor(
    private chat: ConsumerChat,
    /** Every tool run is also persisted as a file server-side; refresh the
     *  artifact grid afterwards when the shell wires one up. */
    private artifacts: Artifacts | null = null
  ) {}

  get meta() {
    return TOY_TOOLS.find((t) => t.id === this.openTool) ?? null;
  }

  /** Turn selector upper bound: visible messages in the open session, capped. */
  get maxTurns(): number {
    return Math.max(1, Math.min(this.chat.messages.length, MAX_TOY_TURNS));
  }

  /** Tools need an open session with at least one message. */
  get ready(): boolean {
    return !!this.chat.activeThreadId && this.chat.messages.length > 0;
  }

  open(tool: ToyTool) {
    this.openTool = tool;
    this.error = this.ready
      ? null
      : 'Open a chat with some messages first, then come back to the toy box.';
    this.resultKind = null;
    this.resultText = '';
    this.spec = null;
    this.exportedFile = null;
    this.name = '';
    this.turns = Math.min(this.turns, this.maxTurns);
  }

  close() {
    if (this.busy) return;
    this.openTool = null;
  }

  async run() {
    if (!this.openTool || this.busy || !this.ready || !this.chat.activeThreadId) return;
    if (this.openTool === 'formatter') {
      await this.download();
      return;
    }

    this.busy = true;
    this.error = null;
    this.resultKind = null;
    this.spec = null;
    this.resultText = '';
    try {
      const resp = await fetch(`/api/chat/threads/${this.chat.activeThreadId}/toybox/transform`, {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({
          tool: this.openTool,
          turns: this.turns,
          name: this.name.trim() || null
        })
      });
      if (!resp.ok) {
        this.error = await readErrorDetail(resp, 'The tool run failed.');
        return;
      }
      const payload = (await resp.json()) as TransformResponse;
      if (payload.kind === 'dashboard' && payload.spec) {
        this.resultKind = 'dashboard';
        this.spec = payload.spec;
      } else {
        this.resultKind = 'markdown';
        this.resultText = payload.content ?? '';
      }
      void this.artifacts?.refresh();
    } catch (err) {
      this.error = `The tool run failed: ${err instanceof Error ? err.message : String(err)}`;
    } finally {
      this.busy = false;
    }
  }

  private async download() {
    if (!this.chat.activeThreadId) return;
    this.busy = true;
    this.error = null;
    this.exportedFile = null;
    try {
      const resp = await fetch(`/api/chat/threads/${this.chat.activeThreadId}/toybox/export`, {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({
          format: this.format,
          turns: this.turns,
          name: this.name.trim() || null
        })
      });
      if (!resp.ok) {
        this.error = await readErrorDetail(resp, 'The export failed.');
        return;
      }
      const disposition = resp.headers.get('content-disposition') ?? '';
      const filename =
        /filename="([^"]+)"/.exec(disposition)?.[1] ?? `vantage-chat.${this.format}`;
      const blob = await resp.blob();
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement('a');
      anchor.href = url;
      anchor.download = filename;
      anchor.click();
      URL.revokeObjectURL(url);
      this.exportedFile = filename;
      void this.artifacts?.refresh();
    } catch (err) {
      this.error = `The export failed: ${err instanceof Error ? err.message : String(err)}`;
    } finally {
      this.busy = false;
    }
  }
}
