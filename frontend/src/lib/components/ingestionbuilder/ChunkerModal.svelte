<script lang="ts">
  import type { LlmProvider } from '$lib/types/dataconnector';

  export type ChunkerConfig = {
    strategy: string;
    size: string;
    overlap: string;
    breakpointPercentile: string;
    language: string;
    tokenizerProviderId: string;
    embeddingProviderId: string;
  };

  type Props = {
    open: boolean;
    value: ChunkerConfig;
    providers: LlmProvider[];
    onClose: () => void;
    onChange: (next: ChunkerConfig) => void;
  };

  let { open, value, providers, onClose, onChange }: Props = $props();

  const chunkerStrategies = ['character', 'recursive', 'sentence', 'token', 'semantic'];

  function defaultSizeFor(strategy: string): string {
    return strategy === 'token' ? '512' : '1000';
  }
  function defaultOverlapFor(strategy: string): string {
    return strategy === 'token' ? '64' : '150';
  }

  let local = $state<ChunkerConfig>({
    strategy: 'character',
    size: '1000',
    overlap: '150',
    breakpointPercentile: '95',
    language: 'en',
    tokenizerProviderId: '',
    embeddingProviderId: ''
  });
  $effect(() => {
    local = { ...value };
  });

  const usesSizeOverlap = $derived(
    local.strategy === 'character' ||
      local.strategy === 'recursive' ||
      local.strategy === 'sentence' ||
      local.strategy === 'token'
  );
  const usesLanguage = $derived(
    local.strategy === 'sentence' || local.strategy === 'semantic'
  );
  const usesBreakpoint = $derived(local.strategy === 'semantic');
  const usesTokenizerProvider = $derived(local.strategy === 'token');
  const usesEmbeddingProviderOverride = $derived(local.strategy === 'semantic');

  const embeddingProviders = $derived(providers.filter((p) => p.llm_type === 'embedding'));
  const completionProviders = $derived(providers.filter((p) => p.llm_type === 'completion'));

  function patch<K extends keyof ChunkerConfig>(key: K, v: ChunkerConfig[K]) {
    local = { ...local, [key]: v };
    onChange(local);
  }

  // When the user switches strategy and current size/overlap look like an
  // untouched default for the previous strategy, auto-swap to the new
  // strategy's defaults. Custom values are preserved.
  let prevStrategy: string | null = null;
  $effect(() => {
    if (prevStrategy === null) {
      prevStrategy = local.strategy;
      return;
    }
    if (prevStrategy === local.strategy) return;
    const prevDefaults = new Set([
      `${defaultSizeFor(prevStrategy)}|${defaultOverlapFor(prevStrategy)}`,
      '1000|150',
      '512|64'
    ]);
    if (prevDefaults.has(`${local.size}|${local.overlap}`)) {
      const next = {
        ...local,
        size: defaultSizeFor(local.strategy),
        overlap: defaultOverlapFor(local.strategy)
      };
      local = next;
      onChange(next);
    }
    prevStrategy = local.strategy;
  });
</script>

{#if open}
  <div class="modal-backdrop" role="presentation" onclick={onClose} onkeydown={(e) => {
    if (e.key === 'Escape') onClose();
  }}>
    <div class="modal" role="dialog" tabindex="-1" aria-modal="true" aria-label="Chunker" onclick={(e) => e.stopPropagation()} onkeydown={(e) => e.stopPropagation()}>
      <header class="modal-header">
        <h2>Chunking</h2>
        <button class="close" type="button" aria-label="Close" onclick={onClose}>×</button>
      </header>
      <div class="modal-body">
        <div class="form-grid">
          <label class="field-block field-block--half">
            <span class="field-label">Strategy</span>
            <select
              class="field"
              value={local.strategy}
              onchange={(e) => patch('strategy', (e.currentTarget as HTMLSelectElement).value)}
            >
              {#each chunkerStrategies as strategy (strategy)}
                <option value={strategy}>{strategy}</option>
              {/each}
            </select>
            <span class="muted">
              {#if local.strategy === 'character'}Fixed-size character window.
              {:else if local.strategy === 'recursive'}Cascade of separators, falling back to a character window.
              {:else if local.strategy === 'sentence'}Sentence-aware (pysbd). Windows never cut mid-sentence.
              {:else if local.strategy === 'token'}Token-window using the bound tokenizer.
              {:else if local.strategy === 'semantic'}Embeds each sentence; breakpoints at high cosine distance.{/if}
            </span>
          </label>

          {#if usesSizeOverlap}
            <label class="field-block field-block--half">
              <span class="field-label">
                Size{local.strategy === 'token' ? ' (tokens)' : ' (chars)'}
              </span>
              <input
                class="field"
                type="number"
                min="1"
                step="1"
                value={local.size}
                oninput={(e) => patch('size', (e.currentTarget as HTMLInputElement).value)}
              />
            </label>
            <label class="field-block field-block--half">
              <span class="field-label">
                Overlap{local.strategy === 'token' ? ' (tokens)' : ' (chars)'}
              </span>
              <input
                class="field"
                type="number"
                min="0"
                step="1"
                value={local.overlap}
                oninput={(e) => patch('overlap', (e.currentTarget as HTMLInputElement).value)}
              />
            </label>
          {/if}

          {#if usesBreakpoint}
            <label class="field-block field-block--half">
              <span class="field-label">Breakpoint percentile</span>
              <input
                class="field"
                type="number"
                min="1"
                max="100"
                step="1"
                value={local.breakpointPercentile}
                oninput={(e) =>
                  patch('breakpointPercentile', (e.currentTarget as HTMLInputElement).value)}
              />
              <span class="muted">Higher = fewer, larger chunks. Defaults to 95.</span>
            </label>
          {/if}

          {#if usesLanguage}
            <label class="field-block field-block--half">
              <span class="field-label">Language</span>
              <input
                class="field"
                type="text"
                placeholder="en"
                value={local.language}
                oninput={(e) => patch('language', (e.currentTarget as HTMLInputElement).value)}
              />
              <span class="muted">pysbd language code (e.g. en, fr, de).</span>
            </label>
          {/if}

          {#if usesTokenizerProvider}
            <label class="field-block field-block--half">
              <span class="field-label">Tokenizer provider</span>
              <select
                class="field"
                value={local.tokenizerProviderId}
                onchange={(e) =>
                  patch('tokenizerProviderId', (e.currentTarget as HTMLSelectElement).value)}
              >
                <option value="">— use the ingestion's embedder —</option>
                {#each embeddingProviders as p (p.id)}
                  <option value={p.id}>{p.name}</option>
                {/each}
                {#each completionProviders as p (p.id)}
                  <option value={p.id}>{p.name}</option>
                {/each}
              </select>
              <span class="muted">Tokenizer auto-binds to the ingestion's embedder by default.</span>
            </label>
          {/if}

          {#if usesEmbeddingProviderOverride}
            <label class="field-block field-block--half">
              <span class="field-label">Embedder for breakpoints</span>
              <select
                class="field"
                value={local.embeddingProviderId}
                onchange={(e) =>
                  patch('embeddingProviderId', (e.currentTarget as HTMLSelectElement).value)}
              >
                <option value="">— use the ingestion's embedder —</option>
                {#each embeddingProviders as p (p.id)}
                  <option value={p.id}>{p.name}</option>
                {/each}
              </select>
              <span class="muted">
                Used only to compute sentence-distance breakpoints, not for the index.
              </span>
            </label>
          {/if}
        </div>
      </div>
      <footer class="modal-footer">
        <button class="primary-button accent" type="button" onclick={onClose}>Done</button>
      </footer>
    </div>
  </div>
{/if}

<style>
  .modal-backdrop {
    position: fixed; inset: 0;
    background: rgba(15, 23, 42, 0.45);
    display: flex; align-items: center; justify-content: center;
    z-index: 50;
    padding: var(--space-6);
  }
  .modal {
    background: var(--color-surface);
    border: 1px solid var(--color-border);
    border-radius: var(--radius-md);
    width: min(680px, 100%);
    max-height: 80vh;
    overflow: hidden;
    display: flex; flex-direction: column;
  }
  .modal-header {
    display: flex; align-items: center; justify-content: space-between;
    padding: var(--space-3);
    border-bottom: 1px solid var(--color-border);
  }
  .modal-header h2 { margin: 0; font-size: 16px; font-weight: 700; }
  .close {
    border: none; background: transparent; font-size: 22px; line-height: 1;
    cursor: pointer; color: var(--color-text-secondary);
    padding: 4px 10px; border-radius: var(--radius-sm);
  }
  .close:hover { background: var(--color-surface-hover); color: var(--color-text-primary); }
  .modal-body { padding: var(--space-4) var(--space-6); overflow-y: auto; }
  .modal-footer {
    display: flex; justify-content: flex-end;
    padding: var(--space-3) var(--space-6);
    border-top: 1px solid var(--color-border);
  }
  .form-grid {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: var(--space-4);
  }
  .field-block { display: grid; gap: 6px; }
  .field-block--half { grid-column: span 1; }
  .field-label { font-size: 13px; font-weight: 600; }
  @media (max-width: 720px) {
    .form-grid { grid-template-columns: 1fr; }
  }
</style>
