<script lang="ts">
  import { renderMarkdown } from '$lib/markdown';
  import {
    EXPORT_FORMATS,
    MAX_TOY_TURNS,
    type DashboardSpec,
    type ToyBox
  } from '$lib/components/consumer/toybox.svelte';

  let { toybox }: { toybox: ToyBox } = $props();

  const meta = $derived(toybox.meta);

  let copied = $state(false);
  async function copyResult() {
    try {
      await navigator.clipboard.writeText(toybox.resultText);
      copied = true;
      setTimeout(() => (copied = false), 1600);
    } catch {
      // Clipboard may be unavailable (http, permissions); fail silently.
    }
  }

  const runLabel = $derived.by(() => {
    switch (toybox.openTool) {
      case 'humanizer':
        return 'Humanize';
      case 'visualizer':
        return 'Visualize';
      case 'summarizer':
        return 'Summarize';
      case 'formatter':
        return 'Download';
      default:
        return 'Run';
    }
  });

  // ---- Chart geometry ------------------------------------------------------
  // Hand-rolled SVG, no chart library — consistent with the app's
  // zero-dependency frontend. Shells recolor via --tb-chart-* variables.

  type Chart = DashboardSpec['charts'][number];

  const COLORS = [
    'var(--tb-chart-1, #6366f1)',
    'var(--tb-chart-2, #f59e0b)',
    'var(--tb-chart-3, #10b981)',
    'var(--tb-chart-4, #ec4899)',
    'var(--tb-chart-5, #38bdf8)'
  ];

  const W = 340;
  const H = 190;
  const PAD_X = 10;
  const PAD_TOP = 10;
  const PAD_BOTTOM = 26;

  function chartRange(chart: Chart): { min: number; max: number } {
    const all = chart.series.flatMap((s) => s.values);
    const min = Math.min(0, ...all);
    const max = Math.max(0, ...all);
    return max === min ? { min, max: min + 1 } : { min, max };
  }

  function yFor(value: number, range: { min: number; max: number }): number {
    const usable = H - PAD_TOP - PAD_BOTTOM;
    return PAD_TOP + usable * (1 - (value - range.min) / (range.max - range.min));
  }

  function barRects(chart: Chart) {
    const range = chartRange(chart);
    const n = chart.labels.length;
    const groupW = (W - PAD_X * 2) / n;
    const barW = Math.max(2, (groupW * 0.7) / chart.series.length);
    const baseline = yFor(0, range);
    const rects: { x: number; y: number; w: number; h: number; color: string; tip: string }[] = [];
    chart.series.forEach((s, si) => {
      s.values.slice(0, n).forEach((v, i) => {
        const y = yFor(v, range);
        rects.push({
          x: PAD_X + i * groupW + groupW * 0.15 + si * barW,
          y: Math.min(y, baseline),
          w: barW,
          h: Math.max(1, Math.abs(baseline - y)),
          color: COLORS[si % COLORS.length],
          tip: `${s.name ? s.name + ' · ' : ''}${chart.labels[i]}: ${v}`
        });
      });
    });
    return { rects, baseline };
  }

  function linePaths(chart: Chart) {
    const range = chartRange(chart);
    const n = chart.labels.length;
    const step = n > 1 ? (W - PAD_X * 2) / (n - 1) : 0;
    return chart.series.map((s, si) => {
      const pts = s.values
        .slice(0, n)
        .map((v, i) => ({ x: PAD_X + i * step, y: yFor(v, range), v, label: chart.labels[i] }));
      return {
        name: s.name,
        color: COLORS[si % COLORS.length],
        points: pts,
        path: pts.map((p, i) => `${i === 0 ? 'M' : 'L'}${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(' ')
      };
    });
  }

  function pieSlices(chart: Chart) {
    // Pies read the first series only; negative values can't be drawn.
    const values = (chart.series[0]?.values ?? []).map((v) => Math.max(0, v));
    const total = values.reduce((a, b) => a + b, 0);
    if (total <= 0) return [];
    const cx = W / 2;
    const cy = (H - 8) / 2 + 4;
    const r = Math.min(cx, cy) - 14;
    let angle = -Math.PI / 2;
    return values.map((v, i) => {
      const sweep = (v / total) * Math.PI * 2;
      const x1 = cx + r * Math.cos(angle);
      const y1 = cy + r * Math.sin(angle);
      angle += sweep;
      const x2 = cx + r * Math.cos(angle);
      const y2 = cy + r * Math.sin(angle);
      const large = sweep > Math.PI ? 1 : 0;
      return {
        path:
          sweep >= Math.PI * 2 - 1e-4
            ? `M${cx - r},${cy} a${r},${r} 0 1,0 ${r * 2},0 a${r},${r} 0 1,0 ${-r * 2},0`
            : `M${cx},${cy} L${x1.toFixed(1)},${y1.toFixed(1)} A${r},${r} 0 ${large} 1 ${x2.toFixed(1)},${y2.toFixed(1)} Z`,
        color: COLORS[i % COLORS.length],
        tip: `${chart.labels[i] ?? ''}: ${v} (${Math.round((v / total) * 100)}%)`
      };
    });
  }

  /** Thin x labels so up to 24 categories never collide. */
  function xLabels(chart: Chart): { text: string; x: number }[] {
    const n = chart.labels.length;
    const every = Math.ceil(n / 6);
    const groupW = (W - PAD_X * 2) / Math.max(1, n);
    return chart.labels
      .map((text, i) => ({
        text: text.length > 9 ? text.slice(0, 8) + '…' : text,
        x: PAD_X + i * groupW + groupW / 2,
        i
      }))
      .filter(({ i }) => i % every === 0);
  }
</script>

{#if toybox.openTool && meta}
  <div
    class="tb-scrim"
    role="presentation"
    onclick={() => toybox.close()}
    onkeydown={(e) => {
      if (e.key === 'Escape') toybox.close();
    }}
  ></div>
  <div class="tb-panel" role="dialog" aria-label="{meta.label} tool">
    <header class="tb-head">
      <div class="tb-title">
        <strong>{meta.label}</strong>
        <span>{meta.desc}</span>
      </div>
      <button
        type="button"
        class="tb-close"
        aria-label="Close"
        onclick={() => toybox.close()}
        disabled={toybox.busy}
      >
        <svg width="14" height="14" viewBox="0 0 24 24" fill="none" aria-hidden="true">
          <path d="M6 6l12 12M18 6 6 18" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" />
        </svg>
      </button>
    </header>

    <div class="tb-controls">
      {#if meta.usesTurns}
        <label class="tb-field">
          <span class="tb-field-label">Chat turns</span>
          <span class="tb-turns">
            <input
              type="range"
              min="1"
              max={toybox.maxTurns}
              bind:value={toybox.turns}
              disabled={toybox.busy || !toybox.ready}
            />
            <span class="tb-turns-value">
              last {toybox.turns} of {toybox.maxTurns} (max {MAX_TOY_TURNS})
            </span>
          </span>
        </label>
      {/if}
      {#if toybox.openTool === 'formatter'}
        <div class="tb-field" role="radiogroup" aria-label="Export format">
          <span class="tb-field-label">Format</span>
          <span class="tb-formats">
            {#each EXPORT_FORMATS as fmt (fmt)}
              <button
                type="button"
                role="radio"
                aria-checked={toybox.format === fmt}
                class="tb-format"
                class:active={toybox.format === fmt}
                onclick={() => (toybox.format = fmt)}
                disabled={toybox.busy}
              >
                {fmt.toUpperCase()}
              </button>
            {/each}
          </span>
        </div>
      {/if}
      <label class="tb-field">
        <span class="tb-field-label">Artifact name</span>
        <input
          type="text"
          class="tb-name"
          placeholder="Optional — names the saved file"
          maxlength="120"
          bind:value={toybox.name}
          disabled={toybox.busy || !toybox.ready}
        />
      </label>
      <button
        type="button"
        class="tb-run"
        onclick={() => toybox.run()}
        disabled={toybox.busy || !toybox.ready}
      >
        {#if toybox.busy}
          <span class="tb-spinner" aria-hidden="true"></span> Working…
        {:else}
          {runLabel}
        {/if}
      </button>
    </div>

    {#if toybox.error}
      <p class="tb-error" role="alert">{toybox.error}</p>
    {/if}

    <div class="tb-body">
      {#if toybox.exportedFile}
        <p class="tb-done">Saved <strong>{toybox.exportedFile}</strong> to your downloads.</p>
      {:else if toybox.resultKind === 'markdown' && toybox.resultText}
        {#if toybox.openTool === 'humanizer'}
          <div class="tb-result-bar">
            <button type="button" class="tb-copy" onclick={copyResult}>
              {copied ? 'Copied!' : 'Copy text'}
            </button>
          </div>
        {/if}
        <!-- eslint-disable-next-line svelte/no-at-html-tags -->
        <div class="tb-markdown">{@html renderMarkdown(toybox.resultText)}</div>
      {:else if toybox.resultKind === 'dashboard' && toybox.spec}
        {@const spec = toybox.spec}
        <h3 class="tb-spec-title">{spec.title}</h3>
        {#if spec.kpis.length > 0}
          <div class="tb-kpis">
            {#each spec.kpis as kpi (kpi.label)}
              <div class="tb-kpi">
                <span class="tb-kpi-value">{kpi.value}</span>
                <span class="tb-kpi-label">{kpi.label}</span>
                {#if kpi.delta}
                  <span class="tb-kpi-delta">{kpi.delta}</span>
                {/if}
              </div>
            {/each}
          </div>
        {/if}
        {#each spec.charts as chart, ci (ci)}
          <figure class="tb-chart">
            {#if chart.title}
              <figcaption>{chart.title}</figcaption>
            {/if}
            <svg viewBox="0 0 {W} {H}" role="img" aria-label={chart.title || 'chart'}>
              {#if chart.type === 'bar'}
                {@const geo = barRects(chart)}
                <line x1={PAD_X} y1={geo.baseline} x2={W - PAD_X} y2={geo.baseline} class="tb-axis" />
                {#each geo.rects as r, i (i)}
                  <rect x={r.x} y={r.y} width={r.w} height={r.h} fill={r.color} rx="1.5">
                    <title>{r.tip}</title>
                  </rect>
                {/each}
                {#each xLabels(chart) as lbl (lbl.x)}
                  <text x={lbl.x} y={H - 8} class="tb-tick" text-anchor="middle">{lbl.text}</text>
                {/each}
              {:else if chart.type === 'line'}
                {@const lines = linePaths(chart)}
                <line x1={PAD_X} y1={H - PAD_BOTTOM} x2={W - PAD_X} y2={H - PAD_BOTTOM} class="tb-axis" />
                {#each lines as ln (ln.name)}
                  <path d={ln.path} fill="none" stroke={ln.color} stroke-width="2" stroke-linejoin="round" />
                  {#each ln.points as p, i (i)}
                    <circle cx={p.x} cy={p.y} r="2.6" fill={ln.color}>
                      <title>{ln.name ? ln.name + ' · ' : ''}{p.label}: {p.v}</title>
                    </circle>
                  {/each}
                {/each}
                {#each xLabels(chart) as lbl (lbl.x)}
                  <text x={lbl.x} y={H - 8} class="tb-tick" text-anchor="middle">{lbl.text}</text>
                {/each}
              {:else}
                {#each pieSlices(chart) as slice, i (i)}
                  <path d={slice.path} fill={slice.color} stroke="var(--tb-surface, #fff)" stroke-width="1.5">
                    <title>{slice.tip}</title>
                  </path>
                {/each}
              {/if}
            </svg>
            {#if chart.type === 'pie' || chart.series.length > 1}
              <div class="tb-legend">
                {#if chart.type === 'pie'}
                  {#each chart.labels.slice(0, chart.series[0]?.values.length ?? 0) as label, i (label)}
                    <span class="tb-key"><i style="background:{COLORS[i % COLORS.length]}"></i>{label}</span>
                  {/each}
                {:else}
                  {#each chart.series as s, i (s.name)}
                    <span class="tb-key"><i style="background:{COLORS[i % COLORS.length]}"></i>{s.name || `Series ${i + 1}`}</span>
                  {/each}
                {/if}
              </div>
            {/if}
          </figure>
        {/each}
        {#if spec.highlights.length > 0}
          <ul class="tb-highlights">
            {#each spec.highlights as hl (hl)}
              <li>{hl}</li>
            {/each}
          </ul>
        {/if}
      {:else if !toybox.busy && toybox.ready}
        <p class="tb-hint">
          {#if toybox.openTool === 'formatter'}
            Pick a format and how many turns to include, then hit {runLabel}.
          {:else}
            Hit {runLabel} to run the tool on this chat.
          {/if}
        </p>
      {/if}
    </div>
  </div>
{/if}

<style>
  /* Themed entirely through --tb-* custom properties inherited from the
     hosting shell; the fallbacks keep it presentable if a shell sets none. */
  .tb-scrim {
    position: fixed;
    inset: 0;
    z-index: 60;
    background: var(--tb-scrim, rgba(15, 15, 20, 0.35));
  }
  .tb-panel {
    position: fixed;
    z-index: 61;
    top: 50%;
    left: 50%;
    transform: translate(-50%, -50%);
    width: min(560px, calc(100vw - 32px));
    max-height: min(80vh, 720px);
    display: flex;
    flex-direction: column;
    background: var(--tb-surface, #fff);
    color: var(--tb-ink, #1c1c1c);
    border: var(--tb-border-width, 1px) solid var(--tb-border, #d9d9de);
    border-radius: var(--tb-radius, 12px);
    box-shadow: var(--tb-shadow, 0 24px 60px rgba(0, 0, 0, 0.25));
    font-family: var(--tb-font, inherit);
    font-size: 14px;
  }
  .tb-head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    padding: 16px 18px 12px;
    border-bottom: 1px solid var(--tb-border, #d9d9de);
  }
  .tb-title {
    display: grid;
    gap: 1px;
    min-width: 0;
  }
  .tb-title strong {
    font-family: var(--tb-head-font, var(--tb-font, inherit));
    font-size: 16px;
  }
  .tb-title span {
    font-size: 12px;
    color: var(--tb-muted, #77777f);
  }
  .tb-close {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 30px;
    height: 30px;
    border: 1px solid var(--tb-border, #d9d9de);
    border-radius: var(--tb-radius-sm, 8px);
    background: transparent;
    color: var(--tb-muted, #77777f);
    cursor: pointer;
    flex: 0 0 auto;
  }
  .tb-close:hover:not(:disabled) {
    color: var(--tb-accent, #6366f1);
    border-color: var(--tb-accent, #6366f1);
  }
  .tb-close:disabled {
    opacity: 0.5;
    cursor: default;
  }

  .tb-controls {
    display: flex;
    flex-wrap: wrap;
    align-items: flex-end;
    gap: 14px;
    padding: 14px 18px;
    border-bottom: 1px solid var(--tb-border, #d9d9de);
  }
  .tb-field {
    display: grid;
    gap: 5px;
    min-width: 0;
  }
  .tb-field-label {
    font-size: 11px;
    font-weight: 600;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    color: var(--tb-muted, #77777f);
  }
  .tb-turns {
    display: flex;
    align-items: center;
    gap: 10px;
  }
  .tb-turns input[type='range'] {
    width: 130px;
    accent-color: var(--tb-accent, #6366f1);
  }
  .tb-turns-value {
    font-size: 12px;
    color: var(--tb-muted, #77777f);
    white-space: nowrap;
  }
  .tb-formats {
    display: flex;
    gap: 6px;
  }
  .tb-name {
    width: 200px;
    max-width: 100%;
    padding: 7px 10px;
    border: 1px solid var(--tb-border, #d9d9de);
    border-radius: var(--tb-radius-sm, 8px);
    background: transparent;
    color: var(--tb-ink, #1c1c1c);
    font: inherit;
    font-size: 13px;
  }
  .tb-name::placeholder {
    color: var(--tb-muted, #77777f);
  }
  .tb-name:focus {
    outline: none;
    border-color: var(--tb-accent, #6366f1);
  }
  .tb-name:disabled {
    opacity: 0.55;
  }
  .tb-format {
    padding: 6px 12px;
    border: 1px solid var(--tb-border, #d9d9de);
    border-radius: var(--tb-radius-sm, 8px);
    background: transparent;
    color: var(--tb-ink, #1c1c1c);
    font: inherit;
    font-size: 12px;
    font-weight: 600;
    cursor: pointer;
  }
  .tb-format.active {
    background: var(--tb-accent, #6366f1);
    border-color: var(--tb-accent, #6366f1);
    color: var(--tb-on-accent, #fff);
  }
  .tb-run {
    display: inline-flex;
    align-items: center;
    gap: 8px;
    margin-left: auto;
    padding: 8px 18px;
    border: none;
    border-radius: var(--tb-radius-sm, 8px);
    background: var(--tb-accent, #6366f1);
    color: var(--tb-on-accent, #fff);
    font: inherit;
    font-size: 13px;
    font-weight: 600;
    cursor: pointer;
  }
  .tb-run:hover:not(:disabled) {
    filter: brightness(0.94);
  }
  .tb-run:disabled {
    opacity: 0.55;
    cursor: default;
  }
  .tb-spinner {
    width: 12px;
    height: 12px;
    border: 2px solid color-mix(in srgb, currentColor 35%, transparent);
    border-top-color: currentColor;
    border-radius: 50%;
    animation: tb-spin 0.7s linear infinite;
  }
  @keyframes tb-spin {
    to {
      transform: rotate(360deg);
    }
  }

  .tb-error {
    margin: 10px 18px 0;
    padding: 8px 12px;
    border: 1px solid var(--tb-danger, #dc2626);
    border-radius: var(--tb-radius-sm, 8px);
    background: color-mix(in srgb, var(--tb-danger, #dc2626) 8%, transparent);
    color: var(--tb-danger, #dc2626);
    font-size: 13px;
  }

  .tb-body {
    min-height: 90px;
    overflow-y: auto;
    padding: 14px 18px 18px;
    display: grid;
    gap: 12px;
    align-content: start;
  }
  .tb-hint,
  .tb-done {
    margin: 0;
    font-size: 13px;
    color: var(--tb-muted, #77777f);
  }
  .tb-done strong {
    color: var(--tb-ink, #1c1c1c);
  }
  .tb-result-bar {
    display: flex;
    justify-content: flex-end;
  }
  .tb-copy {
    padding: 5px 12px;
    border: 1px solid var(--tb-border, #d9d9de);
    border-radius: var(--tb-radius-sm, 8px);
    background: transparent;
    color: var(--tb-muted, #77777f);
    font: inherit;
    font-size: 12px;
    cursor: pointer;
  }
  .tb-copy:hover {
    color: var(--tb-accent, #6366f1);
    border-color: var(--tb-accent, #6366f1);
  }

  /* Markdown result */
  .tb-markdown {
    font-size: 14px;
    line-height: 1.6;
    word-break: break-word;
  }
  .tb-markdown :global(p) {
    margin: 0 0 0.5em;
  }
  .tb-markdown :global(p:last-child) {
    margin-bottom: 0;
  }
  .tb-markdown :global(ul),
  .tb-markdown :global(ol) {
    margin: 0 0 0.5em;
    padding-left: 1.4em;
  }
  .tb-markdown :global(h1),
  .tb-markdown :global(h2),
  .tb-markdown :global(h3),
  .tb-markdown :global(h4) {
    font-family: var(--tb-head-font, var(--tb-font, inherit));
    font-weight: 700;
    line-height: 1.3;
    margin: 0.7em 0 0.3em;
  }
  .tb-markdown :global(h1) {
    font-size: 1.3em;
  }
  .tb-markdown :global(h2) {
    font-size: 1.18em;
  }
  .tb-markdown :global(h3) {
    font-size: 1.05em;
  }
  .tb-markdown :global(code) {
    font-family: var(--tb-mono, ui-monospace, monospace);
    font-size: 0.86em;
    background: color-mix(in srgb, currentColor 10%, transparent);
    padding: 0.1em 0.35em;
    border-radius: 4px;
  }
  .tb-markdown :global(pre) {
    margin: 0 0 0.5em;
    padding: 0.6em 0.8em;
    overflow-x: auto;
    background: color-mix(in srgb, currentColor 8%, transparent);
    border-radius: var(--tb-radius-sm, 8px);
  }
  .tb-markdown :global(pre code) {
    background: none;
    padding: 0;
  }
  .tb-markdown :global(blockquote) {
    margin: 0 0 0.5em;
    padding-left: 0.8em;
    border-left: 3px solid var(--tb-border, #d9d9de);
    color: var(--tb-muted, #77777f);
  }
  .tb-markdown :global(a) {
    color: var(--tb-accent, #6366f1);
    text-decoration: underline;
  }

  /* Dashboard result */
  .tb-spec-title {
    margin: 0;
    font-family: var(--tb-head-font, var(--tb-font, inherit));
    font-size: 16px;
    font-weight: 700;
  }
  .tb-kpis {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(110px, 1fr));
    gap: 10px;
  }
  .tb-kpi {
    display: grid;
    gap: 1px;
    padding: 10px 12px;
    border: 1px solid var(--tb-border, #d9d9de);
    border-radius: var(--tb-radius-sm, 8px);
    background: color-mix(in srgb, var(--tb-accent, #6366f1) 6%, transparent);
  }
  .tb-kpi-value {
    font-family: var(--tb-head-font, var(--tb-font, inherit));
    font-size: 19px;
    font-weight: 700;
    color: var(--tb-accent, #6366f1);
  }
  .tb-kpi-label {
    font-size: 11px;
    color: var(--tb-muted, #77777f);
  }
  .tb-kpi-delta {
    font-size: 11px;
    font-weight: 600;
  }
  .tb-chart {
    margin: 0;
    display: grid;
    gap: 6px;
  }
  .tb-chart figcaption {
    font-size: 12px;
    font-weight: 600;
    color: var(--tb-muted, #77777f);
  }
  .tb-chart svg {
    width: 100%;
    height: auto;
    display: block;
  }
  .tb-axis {
    stroke: var(--tb-border, #d9d9de);
    stroke-width: 1;
  }
  .tb-tick {
    font-size: 9px;
    fill: var(--tb-muted, #77777f);
  }
  .tb-legend {
    display: flex;
    flex-wrap: wrap;
    gap: 4px 12px;
  }
  .tb-key {
    display: inline-flex;
    align-items: center;
    gap: 5px;
    font-size: 11px;
    color: var(--tb-muted, #77777f);
  }
  .tb-key i {
    width: 9px;
    height: 9px;
    border-radius: 2px;
    display: inline-block;
  }
  .tb-highlights {
    margin: 0;
    padding-left: 1.3em;
    display: grid;
    gap: 4px;
    font-size: 13px;
  }
</style>
