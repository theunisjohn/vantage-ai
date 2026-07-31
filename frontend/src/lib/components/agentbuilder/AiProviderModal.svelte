<script lang="ts">
  export type GenerationConfig = {
    temperature: number | null;
    top_p: number | null;
    random_seed: number | null;
    max_tokens: number | null;
  };

  type Props = {
    open: boolean;
    config: GenerationConfig;
    /** Whether the provider node this modal was opened for is the agent's
     *  default (the LLM wired to the agent). */
    isDefault?: boolean;
    /** Promote this provider to the agent's default. Wiring it unwires any
     *  previous default (handled by the parent). Omitted → toggle hidden. */
    onMakeDefault?: () => void;
    onClose: () => void;
    onChange: (next: GenerationConfig) => void;
  };

  let { open, config, isDefault = false, onMakeDefault, onClose, onChange }: Props = $props();

  let local = $state<GenerationConfig>({
    temperature: null,
    top_p: null,
    random_seed: null,
    max_tokens: null
  });

  $effect(() => {
    local = { ...config };
  });

  function patch<K extends keyof GenerationConfig>(key: K, value: GenerationConfig[K]) {
    local = { ...local, [key]: value };
    onChange(local);
  }

  /** Blank input means "use the provider's default" → null. */
  function parseOptional(raw: string, clamp: (n: number) => number): number | null {
    if (raw.trim() === '') return null;
    const v = Number(raw);
    return Number.isFinite(v) ? clamp(v) : null;
  }
</script>

{#if open}
  <div class="modal-backdrop">
    <div
      class="modal"
      role="dialog"
      aria-modal="true"
      aria-label="Generation settings"
    >
      <header class="modal-header">
        <h2>Generation settings</h2>
        <button class="close" type="button" aria-label="Close" onclick={onClose}>×</button>
      </header>

      <div class="modal-body stack-4">
        {#if onMakeDefault}
          <div class="default-block">
            <label class="default-toggle" class:is-default={isDefault}>
              <input
                type="checkbox"
                checked={isDefault}
                disabled={isDefault}
                onchange={() => {
                  if (!isDefault) onMakeDefault?.();
                }}
              />
              <span class="default-text">
                <span class="field-label">Default provider</span>
                <span class="muted">
                  {isDefault
                    ? 'This provider is used as the agent’s LLM. Set another provider as default to change it.'
                    : 'Use this provider as the agent’s LLM.'}
                </span>
              </span>
            </label>
          </div>
        {/if}

        <p class="muted intro">
          Sampling parameters for this agent's main completion calls. Blank fields
          use the provider's own defaults.
        </p>

        <label class="field-block">
          <span class="field-label">Temperature</span>
          <input
            class="field"
            type="number"
            min="0"
            max="2"
            step="0.1"
            placeholder="provider default"
            value={local.temperature ?? ''}
            oninput={(e) =>
              patch(
                'temperature',
                parseOptional((e.currentTarget as HTMLInputElement).value, (n) =>
                  Math.min(Math.max(n, 0), 2)
                )
              )}
          />
          <span class="muted">
            0 = deterministic and grounded, higher = more varied wording. 0–0.3 is a
            good range for RAG agents. Anthropic caps this at 1.
          </span>
        </label>

        <label class="field-block">
          <span class="field-label">Top P</span>
          <input
            class="field"
            type="number"
            min="0"
            max="1"
            step="0.05"
            placeholder="provider default"
            value={local.top_p ?? ''}
            oninput={(e) =>
              patch(
                'top_p',
                parseOptional((e.currentTarget as HTMLInputElement).value, (n) =>
                  Math.min(Math.max(n, 0), 1)
                )
              )}
          />
          <span class="muted">
            Nucleus sampling cutoff. Tune either temperature or top_p, not both.
          </span>
        </label>

        <label class="field-block">
          <span class="field-label">Random seed</span>
          <input
            class="field"
            type="number"
            step="1"
            placeholder="provider default"
            value={local.random_seed ?? ''}
            oninput={(e) =>
              patch(
                'random_seed',
                parseOptional((e.currentTarget as HTMLInputElement).value, Math.trunc)
              )}
          />
          <span class="muted">
            Best-effort reproducibility for experiment runs. OpenAI / Azure only —
            Anthropic has no seed parameter and ignores it.
          </span>
        </label>

        <label class="field-block">
          <span class="field-label">Max tokens</span>
          <input
            class="field"
            type="number"
            min="1"
            step="1"
            placeholder="provider default"
            value={local.max_tokens ?? ''}
            oninput={(e) =>
              patch(
                'max_tokens',
                parseOptional((e.currentTarget as HTMLInputElement).value, (n) =>
                  Math.max(Math.trunc(n), 1)
                )
              )}
          />
          <span class="muted">
            Caps the length of the generated response. Blank falls back to 4096
            on Anthropic / Azure (Anthropic requires a limit) and is uncapped on
            OpenAI.
          </span>
        </label>
      </div>

      <footer class="modal-footer">
        <button class="primary-button accent" type="button" onclick={onClose}>Done</button>
      </footer>
    </div>
  </div>
{/if}

<style>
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
    width: min(520px, 100%);
    max-height: 92vh;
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
    font-size: 18px;
    font-weight: 700;
    margin: 0;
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
    padding: var(--space-6);
    overflow-y: auto;
    flex: 1;
  }

  .intro {
    margin: 0;
    font-size: 13px;
  }

  .modal-footer {
    display: flex;
    justify-content: flex-end;
    gap: var(--space-3);
    padding: var(--space-4) var(--space-6);
    border-top: 1px solid var(--color-border);
  }

  .field-block {
    display: grid;
    gap: 6px;
    align-content: start;
  }

  .field-label {
    font-size: 13px;
    font-weight: 600;
  }

  .default-block {
    padding: var(--space-3);
    border: 1px solid var(--color-border);
    border-radius: var(--radius-md);
    background: color-mix(in srgb, var(--color-text-primary) 3%, var(--color-surface));
  }

  .default-toggle {
    display: flex;
    align-items: flex-start;
    gap: 10px;
    cursor: pointer;
  }

  .default-toggle.is-default {
    cursor: default;
  }

  .default-toggle input {
    margin-top: 2px;
    flex: 0 0 auto;
  }

  .default-text {
    display: grid;
    gap: 2px;
  }
</style>
