<script lang="ts">
  import type { LlmProvider } from '$lib/types/dataconnector';

  export type AgentConfig = {
    name: string;
    slug: string;
    description: string;
    query_router_enabled: boolean;
    query_classifier_provider_id: string;
    agent_http_timeout: number;
    agent_max_iters: number;
    /** Hard cap on user/assistant/tool messages sent to the LLM per turn.
     *  0 (or unset) → unlimited. Without the Extended Memory skill the
     *  overflow is silently dropped; with the skill it's summarised first. */
    agent_max_history_messages: number;
    /** Per-workspace MLflow observability toggle. Stored in
     *  WorkspaceConfig.config["mlflow"]["enabled"]; persisted via the same
     *  PATCH path as the rest of the workspace config. */
    mlflow_enabled: boolean;
    /** Expose this agent over the public, API-key-authed REST surface at
     *  /api/<slug>. Stored as WorkspaceConfig.config["api_access"]. Requires
     *  the workspace to be published and the caller's user to have allow_api. */
    api_access: boolean;
  };

  type Props = {
    open: boolean;
    config: AgentConfig;
    completionProviders: LlmProvider[];
    onClose: () => void;
    onChange: (next: AgentConfig) => void;
  };

  let { open, config, completionProviders, onClose, onChange }: Props = $props();

  let local = $state<AgentConfig>({
    name: '',
    slug: '',
    description: '',
    query_router_enabled: false,
    query_classifier_provider_id: '',
    agent_http_timeout: 60,
    agent_max_iters: 8,
    agent_max_history_messages: 0,
    mlflow_enabled: false,
    api_access: false
  });

  $effect(() => {
    local = { ...config };
  });

  function patch<K extends keyof AgentConfig>(key: K, value: AgentConfig[K]) {
    local = { ...local, [key]: value };
    onChange(local);
  }
</script>

{#if open}
  <button class="scrim" type="button" aria-label="Close drawer" onclick={onClose}></button>
  <aside class="drawer" aria-label="Agent configuration">
    <header class="drawer-header">
      <h2>Agent configuration</h2>
      <button class="close" type="button" aria-label="Close" onclick={onClose}>×</button>
    </header>

    <div class="drawer-body stack-4">
      <label class="field-block">
        <span class="field-label">Name</span>
        <input
          class="field"
          type="text"
          value={local.name}
          oninput={(e) => patch('name', (e.currentTarget as HTMLInputElement).value)}
          required
        />
      </label>

      <label class="field-block">
        <span class="field-label">Slug</span>
        <input
          class="field"
          type="text"
          value={local.slug}
          oninput={(e) => patch('slug', (e.currentTarget as HTMLInputElement).value)}
          required
        />
      </label>

      <label class="field-block">
        <span class="field-label">Description</span>
        <textarea
          class="textarea"
          rows="3"
          oninput={(e) => patch('description', (e.currentTarget as HTMLTextAreaElement).value)}
        >{local.description}</textarea>
      </label>

      <label class="checkbox-row">
        <input
          type="checkbox"
          checked={local.query_router_enabled}
          onchange={(e) => patch('query_router_enabled', (e.currentTarget as HTMLInputElement).checked)}
        />
        <span>
          <strong>Query router enabled</strong>
          <span class="muted">Route queries to a deterministic workflow vs. the agent loop.</span>
        </span>
      </label>

      <label class="checkbox-row">
        <input
          type="checkbox"
          checked={local.mlflow_enabled}
          onchange={(e) => patch('mlflow_enabled', (e.currentTarget as HTMLInputElement).checked)}
        />
        <span>
          <strong>MLflow observability</strong>
          <span class="muted">
            Log every chat turn to MLflow as a tracked run. View aggregates
            under Optimizer → Observability.
          </span>
        </span>
      </label>

      <label class="checkbox-row">
        <input
          type="checkbox"
          checked={local.api_access}
          onchange={(e) => patch('api_access', (e.currentTarget as HTMLInputElement).checked)}
        />
        <span>
          <strong>API access</strong>
          <span class="muted">
            Expose this agent over the REST API for users with an API key.
            The workspace must also be published.
          </span>
        </span>
      </label>

      {#if local.api_access}
        <div class="api-url" aria-live="polite">
          <span class="field-label">API base URL</span>
          <code class="api-url-value">/api/{local.slug || '<slug>'}</code>
          <span class="muted">
            Authenticate with the <code>X-API-Key</code> header on every call.
          </span>
        </div>
      {/if}

      <label class="field-block">
        <span class="field-label">Query classifier provider</span>
        <select
          class="field"
          value={local.query_classifier_provider_id}
          onchange={(e) => patch('query_classifier_provider_id', (e.currentTarget as HTMLSelectElement).value)}
        >
          <option value="">— use workspace default —</option>
          {#each completionProviders as p (p.id)}
            <option value={p.id}>{p.name}</option>
          {/each}
        </select>
        <span class="muted">LLM used to classify queries when the router is enabled.</span>
      </label>

      <label class="field-block">
        <span class="field-label">Agent HTTP timeout (seconds)</span>
        <input
          class="field"
          type="number"
          min="1"
          step="1"
          value={local.agent_http_timeout}
          oninput={(e) => {
            const v = Number((e.currentTarget as HTMLInputElement).value);
            patch('agent_http_timeout', Number.isFinite(v) ? v : 60);
          }}
        />
      </label>

      <label class="field-block">
        <span class="field-label">Agent max iterations</span>
        <input
          class="field"
          type="number"
          min="1"
          step="1"
          value={local.agent_max_iters}
          oninput={(e) => {
            const v = Number((e.currentTarget as HTMLInputElement).value);
            patch('agent_max_iters', Number.isFinite(v) ? v : 8);
          }}
        />
        <span class="muted">
          Maximum tool-calling rounds before the agent loop stops. Defaults to 8.
        </span>
      </label>

      <label class="field-block">
        <span class="field-label">Max history messages</span>
        <input
          class="field"
          type="number"
          min="0"
          step="1"
          value={local.agent_max_history_messages}
          oninput={(e) => {
            const v = Number((e.currentTarget as HTMLInputElement).value);
            patch(
              'agent_max_history_messages',
              Number.isFinite(v) && v >= 0 ? Math.floor(v) : 0
            );
          }}
        />
        <span class="muted">
          Cap on user/assistant/tool messages sent to the LLM per turn. 0 = unlimited.
          Without the Extended Memory skill, overflow is silently dropped (oldest
          first); with the skill, dropped messages are summarised into the system
          prompt before being removed.
        </span>
      </label>
    </div>
  </aside>
{/if}

<style>
  .scrim {
    position: fixed;
    inset: 0;
    background: rgba(0, 0, 0, 0.2);
    z-index: 40;
    border: none;
    padding: 0;
    cursor: pointer;
  }

  .drawer {
    position: fixed;
    right: 0;
    top: 0;
    bottom: 0;
    width: min(420px, 100vw);
    background: var(--color-surface);
    border-left: 1px solid var(--color-border);
    box-shadow: -8px 0 24px rgba(0, 0, 0, 0.08);
    z-index: 41;
    display: flex;
    flex-direction: column;
  }

  .drawer-header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: var(--space-3);
    border-bottom: 1px solid var(--color-border);
  }

  .drawer-header h2 {
    font-size: 16px;
    margin: 0;
  }

  .close {
    border: none;
    background: transparent;
    font-size: 22px;
    line-height: 1;
    cursor: pointer;
    color: var(--color-text-secondary);
    padding: 4px 8px;
    border-radius: var(--radius-sm);
  }

  .close:hover {
    background: var(--color-surface-hover);
    color: var(--color-text-primary);
  }

  .drawer-body {
    padding: var(--space-6);
    overflow-y: auto;
    flex: 1;
  }

  .field-block {
    display: grid;
    gap: 6px;
  }

  .field-label {
    font-size: 13px;
    font-weight: 600;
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

  .api-url {
    display: grid;
    gap: 4px;
    padding: var(--space-3);
    border: 1px solid var(--color-border);
    border-radius: var(--radius-md);
    background: var(--color-surface-alt, var(--color-surface));
  }

  .api-url-value {
    font-family: var(--font-mono);
    font-size: 13px;
    word-break: break-all;
  }

  .api-url .muted {
    font-size: 12px;
  }
</style>
