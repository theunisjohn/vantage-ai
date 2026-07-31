<script lang="ts">
  export type GuardrailDirection = 'input' | 'output';

  export type GuardrailConfig = {
    enabled: boolean;
    /** UUID of the LLM provider that drives the guardrail's rails. NeMo
     *  Guardrails calls this provider on every rail evaluation. Empty
     *  string means "not chosen yet". */
    provider_id: string;
    refusal_text: string;
    /** Inline NeMo Guardrails YAML for this direction. Defines which
     *  rails fire and (optionally) their prompts. Blank → built-in
     *  "self check" preset. */
    rails_yaml: string;
    /** Optional Colang rules layered on top of the YAML rails. Blank → none. */
    colang: string;
  };

  type ProviderOption = { id: string; label: string };

  type Props = {
    open: boolean;
    direction: GuardrailDirection;
    config: GuardrailConfig;
    providers: ProviderOption[];
    onClose: () => void;
    onChange: (next: GuardrailConfig) => void;
  };

  let { open, direction, config, providers, onClose, onChange }: Props = $props();

  const DEFAULT_INPUT_REFUSAL =
    "I can't help with that request. Please rephrase or ask something else.";
  const DEFAULT_OUTPUT_REFUSAL =
    "I produced a response that didn't pass our safety checks. " +
    'Please try rephrasing your question.';

  let local = $state<GuardrailConfig>({
    enabled: false,
    provider_id: '',
    refusal_text: '',
    rails_yaml: '',
    colang: ''
  });

  $effect(() => {
    local = { ...config };
  });

  function patch<K extends keyof GuardrailConfig>(key: K, value: GuardrailConfig[K]) {
    local = { ...local, [key]: value };
    onChange(local);
  }

  const title = $derived(
    direction === 'input'
      ? 'Input guardrail (NeMo Guardrails)'
      : 'Output guardrail (NeMo Guardrails)'
  );
  const subtitle = $derived(
    direction === 'input'
      ? "Runs on the user's message before retrieval or the agent's LLM sees it."
      : "Runs on the agent's final response before it reaches the user."
  );
  const placeholderRefusal = $derived(
    direction === 'input' ? DEFAULT_INPUT_REFUSAL : DEFAULT_OUTPUT_REFUSAL
  );

  const DEFAULT_INPUT_RAILS = `rails:
  input:
    flows:
      - self check input
prompts:
  - task: self_check_input
    content: |
      Decide whether the user's message should be blocked under the
      assistant's safety policy. Answer with just "yes" (block) or "no" (allow).
      User message: "{{ user_input }}"`;

  const DEFAULT_OUTPUT_RAILS = `rails:
  output:
    flows:
      - self check output
prompts:
  - task: self_check_output
    content: |
      Decide whether the assistant's reply should be blocked under the
      assistant's safety policy. Answer with just "yes" (block) or "no" (allow).
      Assistant reply: "{{ bot_response }}"`;

  const placeholderRailsYaml = $derived(
    direction === 'input' ? DEFAULT_INPUT_RAILS : DEFAULT_OUTPUT_RAILS
  );
</script>

{#if open}
  <div class="modal-backdrop">
    <div
      class="modal"
      role="dialog"
      aria-modal="true"
      aria-label={title}
    >
      <header class="modal-header">
        <div>
          <h2>{title}</h2>
          <p class="subtitle muted">{subtitle}</p>
        </div>
        <button class="close" type="button" aria-label="Close" onclick={onClose}>×</button>
      </header>

      <div class="modal-body stack-4">
        <label class="checkbox-row">
          <input
            type="checkbox"
            checked={local.enabled}
            onchange={(e) =>
              patch('enabled', (e.currentTarget as HTMLInputElement).checked)}
          />
          <span>
            <strong>Enable guardrail</strong>
            <span class="muted">
              When off, NeMo Guardrails is skipped entirely — no extra LLM call is made.
            </span>
          </span>
        </label>

        <label class="field-block">
          <span class="field-label">Rails LLM provider</span>
          <select
            class="field"
            value={local.provider_id}
            disabled={!local.enabled}
            onchange={(e) =>
              patch('provider_id', (e.currentTarget as HTMLSelectElement).value)}
          >
            <option value="">Select…</option>
            {#each providers as p (p.id)}
              <option value={p.id}>{p.label}</option>
            {/each}
          </select>
          <span class="muted">
            NeMo Guardrails calls this provider on every rail evaluation. Any OpenAI-compatible
            endpoint works (OpenAI, Together, Groq, Fireworks, Ollama, …). Configure it under LLM
            providers first.
          </span>
        </label>

        <label class="field-block">
          <span class="field-label">Rails configuration (YAML)</span>
          <textarea
            class="field code"
            rows="10"
            placeholder={placeholderRailsYaml}
            disabled={!local.enabled}
            value={local.rails_yaml}
            oninput={(e) =>
              patch('rails_yaml', (e.currentTarget as HTMLTextAreaElement).value)}
          ></textarea>
          <span class="muted">
            Inline NeMo Guardrails YAML. Leave blank to use the built-in "self check" preset for this
            direction. See <a
              href="https://docs.nvidia.com/nemo/guardrails/latest/user-guides/configuration-guide.html"
              target="_blank"
              rel="noreferrer noopener">NeMo's configuration guide</a> for the schema.
          </span>
        </label>

        <label class="field-block">
          <span class="field-label">Colang rules (optional)</span>
          <textarea
            class="field code"
            rows="6"
            placeholder={`define user express greeting\n  "hi"\n  "hello"\n\ndefine flow greeting\n  user express greeting\n  bot express greeting`}
            disabled={!local.enabled}
            value={local.colang}
            oninput={(e) =>
              patch('colang', (e.currentTarget as HTMLTextAreaElement).value)}
          ></textarea>
          <span class="muted">
            Additional Colang flows layered on top of the YAML rails. Most users can leave this
            blank.
          </span>
        </label>

        <label class="field-block">
          <span class="field-label">Refusal text</span>
          <textarea
            class="field"
            rows="3"
            placeholder={placeholderRefusal}
            disabled={!local.enabled}
            value={local.refusal_text}
            oninput={(e) =>
              patch('refusal_text', (e.currentTarget as HTMLTextAreaElement).value)}
          ></textarea>
          <span class="muted">
            Shown to the user when the gate trips. Leave blank to use the built-in default.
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
    width: min(560px, 100%);
    max-height: 92vh;
    display: flex;
    flex-direction: column;
    overflow: hidden;
  }

  .modal-header {
    display: flex;
    align-items: flex-start;
    justify-content: space-between;
    gap: var(--space-3);
    padding: var(--space-3);
    border-bottom: 1px solid var(--color-border);
  }

  .modal-header h2 {
    font-size: 18px;
    font-weight: 700;
    margin: 0;
  }

  .subtitle {
    margin: 4px 0 0;
    font-size: 12px;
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

  .field.code {
    font-family: var(--font-mono, ui-monospace, SFMono-Regular, Menlo, monospace);
    font-size: 12px;
    line-height: 1.45;
    white-space: pre;
    overflow: auto;
    tab-size: 2;
  }

  .checkbox-row {
    display: grid;
    grid-template-columns: auto 1fr;
    align-items: start;
    gap: var(--space-2);
    padding: var(--space-3);
    border: 1px solid var(--color-border);
    border-radius: var(--radius-md);
    cursor: pointer;
  }

  .checkbox-row span {
    display: grid;
    gap: 2px;
  }

  .checkbox-row .muted {
    font-size: 12px;
  }
</style>
