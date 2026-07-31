<script lang="ts">
  import { enhance } from '$app/forms';
  import type {
    Skill,
    SkillRegistryEntry,
    SkillRegistryField
  } from '$lib/types/skill';

  type Mode = 'create' | 'edit';

  type FormError = {
    action?: string;
    skillId?: string;
    message?: string;
    values?: Record<string, string>;
  } | null;

  type Props = {
    mode: Mode;
    registry: SkillRegistryEntry[];
    skill?: Skill | null;
    formError?: FormError;
  };

  let { mode, registry, skill = null, formError = null }: Props = $props();

  const isEdit = $derived(mode === 'edit');

  const initialIdentifier = $derived.by(() => {
    if (isEdit && skill) return skill.identifier;
    return formError?.values?.identifier ?? registry[0]?.key ?? '';
  });

  let selectedIdentifier = $state<string>('');
  let submitting = $state(false);

  $effect(() => {
    selectedIdentifier = initialIdentifier;
  });

  const selectedSpec = $derived(
    registry.find((entry) => entry.key === selectedIdentifier)
  );

  const requiredFields = $derived<SkillRegistryField[]>(
    selectedSpec?.required_config_keys ?? []
  );
  const optionalFields = $derived<SkillRegistryField[]>(
    selectedSpec?.optional_config_keys ?? []
  );

  // ----- visible_when machinery -------------------------------------------
  // We only track the *discriminator* fields in Svelte state — i.e. fields
  // that are mentioned on any other field's ``visible_when``. That gives
  // the form reactive awareness without mirroring every input into state.

  /** Set of field keys that act as discriminators (sibling references) for
   *  the current skill spec. */
  const discriminatorKeys = $derived.by<Set<string>>(() => {
    const out = new Set<string>();
    if (!selectedSpec) return out;
    const all = [
      ...selectedSpec.required_config_keys,
      ...selectedSpec.optional_config_keys
    ];
    for (const f of all) {
      const vw = f.visible_when;
      if (!vw) continue;
      for (const k of Object.keys(vw)) out.add(k);
    }
    return out;
  });

  /** Live values of the discriminator fields. Seeded from the persisted
   *  skill config on edit, then updated by ``onchange`` handlers on the
   *  matching inputs (see the dropdown / text branches below). */
  let discriminatorValues = $state<Record<string, string>>({});

  $effect(() => {
    // Re-seed whenever the spec or the underlying skill changes.
    void selectedSpec;
    void skill;
    const seeded: Record<string, string> = {};
    for (const key of discriminatorKeys) {
      // Prefer the persisted value (edit mode), then the form-error rerun,
      // then the spec's first dropdown option, then empty.
      const persisted = isEdit && skill?.config ? skill.config[key] : undefined;
      if (typeof persisted === 'string') {
        seeded[key] = persisted;
        continue;
      }
      const fromError = formError?.values?.[key];
      if (typeof fromError === 'string' && fromError.length > 0) {
        seeded[key] = fromError;
        continue;
      }
      // Fall back to whatever the dropdown defaults to.
      const field = [
        ...(selectedSpec?.required_config_keys ?? []),
        ...(selectedSpec?.optional_config_keys ?? [])
      ].find((f) => f.key === key);
      seeded[key] = field?.options?.[0]?.key ?? '';
    }
    discriminatorValues = seeded;
  });

  function isFieldVisible(field: SkillRegistryField): boolean {
    const vw = field.visible_when;
    if (!vw) return true;
    for (const [key, allowed] of Object.entries(vw)) {
      const live = discriminatorValues[key];
      if (live === undefined || !allowed.includes(live)) return false;
    }
    return true;
  }

  const visibleRequiredFields = $derived(requiredFields.filter(isFieldVisible));
  const visibleOptionalFields = $derived(optionalFields.filter(isFieldVisible));

  function existingValue(key: string): string {
    if (!isEdit || !skill?.config) return '';
    const value = skill.config[key];
    if (value === null || value === undefined) return '';
    if (typeof value === 'string') return value;
    if (typeof value === 'number' || typeof value === 'boolean') return String(value);
    if (Array.isArray(value)) return value.join(', ');
    try {
      return JSON.stringify(value, null, 2);
    } catch {
      return '';
    }
  }

  function existingBoolean(key: string): boolean {
    if (!isEdit || !skill?.config) return false;
    return skill.config[key] === true;
  }

  function isPasswordSet(key: string): boolean {
    if (!isEdit || !skill?.config) return false;
    const value = skill.config[key];
    return typeof value === 'string' && value.length > 0;
  }

  const action = $derived(isEdit ? '?/update' : '?/create');

  // ---------------------------------------------------------------------
  // MCP-specific UI: live "Discover" button + raw-config expander.
  // The form is mostly uncontrolled (native POST). To avoid mirroring
  // every field into Svelte state we read the live values straight off
  // the <form> via FormData and write back into the inputs by name.
  // ---------------------------------------------------------------------

  let formEl = $state<HTMLFormElement | null>(null);
  let discovering = $state(false);
  let discoverError = $state<string | null>(null);
  let discoverSuccess = $state<string | null>(null);
  /** Last discovery payload — stashed into a hidden input so Save persists
   *  it under config._discovered_tools. */
  let discoveredJson = $state<string>('');
  let rawConfigOpen = $state(false);
  let rawConfigText = $state<string>('');
  let rawConfigError = $state<string | null>(null);

  function readConfigFromForm(): Record<string, unknown> {
    if (!formEl || !selectedSpec) return {};
    const fd = new FormData(formEl);
    const out: Record<string, unknown> = {};
    const allFields = [
      ...selectedSpec.required_config_keys,
      ...selectedSpec.optional_config_keys
    ];
    for (const field of allFields) {
      const raw = fd.get(`config.${field.key}`);
      if (raw === null) continue;
      const value = typeof raw === 'string' ? raw.trim() : raw;
      if (value === '') continue;
      if (field.field_type === 'numeric') {
        const num = Number(value);
        if (!Number.isNaN(num)) out[field.key] = num;
      } else if (field.field_type === 'boolean') {
        out[field.key] = value === 'true' || value === 'on' || value === '1';
      } else {
        out[field.key] = value;
      }
    }
    return out;
  }

  function setInputValue(name: string, value: string) {
    if (!formEl) return;
    const el = formEl.elements.namedItem(name) as
      | HTMLInputElement
      | HTMLTextAreaElement
      | HTMLSelectElement
      | RadioNodeList
      | null;
    if (!el || el instanceof RadioNodeList) return;
    el.value = value;
  }

  async function discoverMcp() {
    if (!selectedSpec || selectedSpec.key !== 'mcp') return;
    discovering = true;
    discoverError = null;
    discoverSuccess = null;
    try {
      const config = readConfigFromForm();
      const resp = await fetch('/api/skills/discover-mcp', {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({ config })
      });
      if (!resp.ok) {
        const body = (await resp.json().catch(() => null)) as { detail?: string } | null;
        discoverError = body?.detail ?? `Discovery failed (${resp.status})`;
        return;
      }
      const payload = (await resp.json()) as {
        tools: { name: string; description?: string; input_schema?: unknown }[];
      };
      const tools = payload.tools ?? [];
      // Flatten tool names into the allowlist text field, comma-separated.
      const names = tools.map((t) => t.name).filter(Boolean);
      setInputValue('config.tool_allowlist', names.join(', '));
      // Cache the full payload for Save (persisted under config._discovered_tools).
      discoveredJson = JSON.stringify(tools);
      discoverSuccess = `Discovered ${names.length} tool${names.length === 1 ? '' : 's'}.`;
    } catch (err) {
      discoverError = err instanceof Error ? err.message : 'Unable to reach the discovery API.';
    } finally {
      discovering = false;
    }
  }

  function refreshRawConfig() {
    const cfg = readConfigFromForm();
    if (discoveredJson) {
      try {
        cfg._discovered_tools = JSON.parse(discoveredJson);
      } catch {
        // ignore — discoveredJson is set only by our own code path.
      }
    } else if (isEdit && skill?.config?._discovered_tools !== undefined) {
      cfg._discovered_tools = skill.config._discovered_tools;
    }
    rawConfigText = JSON.stringify(cfg, null, 2);
    rawConfigError = null;
  }

  function applyRawConfig() {
    if (!selectedSpec) return;
    rawConfigError = null;
    let parsed: unknown;
    try {
      parsed = JSON.parse(rawConfigText);
    } catch (err) {
      rawConfigError = err instanceof Error ? err.message : 'Invalid JSON.';
      return;
    }
    if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
      rawConfigError = 'Top-level JSON must be an object.';
      return;
    }
    const obj = parsed as Record<string, unknown>;
    const allFields = [
      ...selectedSpec.required_config_keys,
      ...selectedSpec.optional_config_keys
    ];
    for (const field of allFields) {
      const value = obj[field.key];
      if (value === null || value === undefined) {
        setInputValue(`config.${field.key}`, '');
        continue;
      }
      if (typeof value === 'string') {
        setInputValue(`config.${field.key}`, value);
      } else if (typeof value === 'number' || typeof value === 'boolean') {
        setInputValue(`config.${field.key}`, String(value));
      } else {
        setInputValue(`config.${field.key}`, JSON.stringify(value));
      }
    }
    // Internal cache — only mirror back if explicitly present.
    if (obj._discovered_tools !== undefined) {
      try {
        discoveredJson = JSON.stringify(obj._discovered_tools);
      } catch {
        // ignore
      }
    }
  }

  $effect(() => {
    if (rawConfigOpen) {
      refreshRawConfig();
    }
  });

  const isMcp = $derived(selectedSpec?.key === 'mcp');
  const isSql = $derived(selectedSpec?.key === 'sql');

  // ---------------------------------------------------------------------
  // SQL-specific UI: connection_string mask/reveal toggle + Train Now.
  // ---------------------------------------------------------------------

  /** Reveal state for the connection_string field. We don't store the value
   *  in Svelte state — the input stays the source of truth, we just flip
   *  its ``type`` attribute. */
  let connectionStringRevealed = $state(false);

  /** Live driver_type selection — mirrored from the dropdown so we can show
   *  driver-specific caveats (e.g. the Oracle thin-mode note) reactively. */
  let sqlDriverType = $state('');

  $effect(() => {
    // Seed from the persisted config (edit) or the dropdown's default option
    // whenever the selected skill spec changes.
    void selectedSpec;
    void skill;
    if (!isSql) {
      sqlDriverType = '';
      return;
    }
    const field = requiredFields.find((f) => f.key === 'driver_type');
    sqlDriverType = existingValue('driver_type') || field?.options?.[0]?.key || '';
  });

  // Training state — drives the Train Now button label, the inline banner,
  // and the summary <details> expander.
  let training = $state(false);
  let trainError = $state<string | null>(null);
  let trainSuccess = $state<string | null>(null);

  type TrainingSummary = {
    summary: string;
    tables_introspected: string[];
    /** Sample rows actually pulled during training (total / per table),
     *  plus the per-table cap that was requested. */
    sample_count: number;
    sample_rows?: Record<string, number>;
    sample_limit?: number;
    driver_type: string;
    trained_at: string;
    llm_provider_id?: string;
  };

  /** Most-recent summary. Hydrated from the persisted ``_training_summary``
   *  on edit, then replaced by Train Now responses. */
  let trainingSummary = $state<TrainingSummary | null>(null);
  let trainingExpanderOpen = $state(false);

  $effect(() => {
    // Hydrate the expander from the saved skill on first render of an
    // edit view. Keep the textarea editable so the operator can tune the
    // summary the next Save will persist (via the hidden cache below).
    if (!isEdit || !skill?.config) return;
    const cfg = skill.config as Record<string, unknown>;
    const persisted = typeof cfg._training_summary === 'string' ? cfg._training_summary : '';
    if (!persisted) return;
    trainingSummary = {
      summary: persisted,
      tables_introspected: Array.isArray(cfg._training_tables_introspected)
        ? (cfg._training_tables_introspected as unknown[]).map((v) => String(v))
        : [],
      sample_count:
        typeof cfg._training_sample_count === 'number' ? cfg._training_sample_count : 0,
      driver_type: '',
      trained_at: typeof cfg._training_trained_at === 'string' ? cfg._training_trained_at : '',
      llm_provider_id:
        typeof cfg._training_llm_provider_id === 'string'
          ? cfg._training_llm_provider_id
          : undefined
    };
  });

  async function trainSqlNow() {
    if (!skill || skill.identifier !== 'sql') {
      trainError = 'Save the skill once before training so we have an id to train.';
      return;
    }
    training = true;
    trainError = null;
    trainSuccess = null;
    try {
      // Send the live form values so Train Now uses what's on screen —
      // including unsaved edits to train_samples / query_tables / the
      // connection string. The backend layers them over the saved config
      // for this run only; Save still owns persistence.
      const resp = await fetch(`/api/skills/${skill.id}/train-sql`, {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({ config: readConfigFromForm() })
      });
      if (!resp.ok) {
        const body = (await resp.json().catch(() => null)) as { detail?: string } | null;
        trainError = body?.detail ?? `Training failed (${resp.status})`;
        return;
      }
      const payload = (await resp.json()) as TrainingSummary;
      trainingSummary = payload;
      trainingExpanderOpen = true;
      const tableCount = payload.tables_introspected.length;
      const requested =
        payload.sample_limit && payload.sample_count < payload.sample_limit * tableCount
          ? ` (requested ${payload.sample_limit} per table)`
          : '';
      trainSuccess =
        tableCount > 0
          ? `Trained against ${tableCount} table${tableCount === 1 ? '' : 's'} using ${
              payload.sample_count
            } sample row${payload.sample_count === 1 ? '' : 's'}${requested}.`
          : 'Training complete.';
    } catch (err) {
      trainError = err instanceof Error ? err.message : 'Unable to reach the training API.';
    } finally {
      training = false;
    }
  }
</script>

<form
  method="POST"
  {action}
  class="card skill-form"
  bind:this={formEl}
  use:enhance={() => {
    submitting = true;
    return async ({ update }) => {
      await update();
      submitting = false;
    };
  }}
>
  {#if isEdit && skill}
    <input type="hidden" name="skill_id" value={skill.id} />
  {/if}

  {#if formError?.message}
    <div class="banner error" role="alert">{formError.message}</div>
  {/if}

  <header class="form-header">
    <div class="form-header-text">
      <input
        class="title-input"
        type="text"
        name="name"
        required
        placeholder={isEdit ? 'Skill name' : 'Name your skill'}
        value={formError?.values?.name ?? skill?.name ?? ''}
        aria-label="Skill name"
      />
      <input
        class="description-input"
        type="text"
        name="description"
        placeholder="Add a short description"
        aria-label="Skill description"
        value={formError?.values?.description ?? skill?.description ?? ''}
      />



    </div>
    <div class="form-header-type">
      {#if isEdit}
        <span class="type-pill">{selectedSpec?.key ?? selectedIdentifier}</span>
      {:else}
        <select
          class="field"
          bind:value={selectedIdentifier}
          required
          aria-label="Skill type"
        >
          {#each registry as entry (entry.key)}
            <option value={entry.key}>{entry.key}</option>
          {/each}
        </select>
      {/if}
      <input type="hidden" name="identifier" value={selectedIdentifier} />
    </div>
  </header>

  {#if selectedSpec}
    {#if visibleRequiredFields.length > 0}
      <div class="stack-3">
        <h3 class="section-title">Required configuration</h3>
        <div class="form-grid">
          {#each visibleRequiredFields as field (field.key)}
            {@const passwordSet = field.field_type === 'password' && isPasswordSet(field.key)}
            <label class="field-block">
              <span class="field-label">
                {field.display_label ?? field.key}
                {#if !passwordSet}
                  <span class="required-mark" aria-hidden="true">*</span>
                {/if}
              </span>
              {#if field.field_type === 'boolean'}
                <label class="checkbox-row">
                  <input
                    type="checkbox"
                    name={`config.${field.key}`}
                    value="true"
                    checked={existingBoolean(field.key)}
                  />
                  <span>Enable</span>
                </label>
              {:else if field.field_type === 'dropdown'}
                <select
                  class="field"
                  name={`config.${field.key}`}
                  required
                  value={existingValue(field.key) || field.options?.[0]?.key || ''}
                  onchange={(e) => {
                    const value = (e.currentTarget as HTMLSelectElement).value;
                    if (discriminatorKeys.has(field.key)) {
                      discriminatorValues = {
                        ...discriminatorValues,
                        [field.key]: value
                      };
                    }
                    if (isSql && field.key === 'driver_type') {
                      sqlDriverType = value;
                    }
                  }}
                >
                  {#each field.options ?? [] as option (option.key)}
                    <option value={option.key}>{option.display_label}</option>
                  {/each}
                </select>
                {#if isSql && field.key === 'driver_type' && sqlDriverType === 'oracle'}
                  <div class="field-warning" role="alert">
                    <strong>Oracle: thin mode only.</strong>
                    Connections use python-oracledb thin mode, which supports
                    Oracle Database 12.1 and newer. Wallet/TCPS and LDAP
                    authentication require thick mode (Oracle Instant Client)
                    and are not currently supported.
                  </div>
                {/if}
              {:else if field.field_type === 'textarea'}
                <textarea
                  class="textarea mono"
                  name={`config.${field.key}`}
                  rows="6"
                  required={!isEdit}
                >{existingValue(field.key)}</textarea>
              {:else if field.field_type === 'numeric'}
                <input
                  class="field"
                  type="number"
                  name={`config.${field.key}`}
                  required={!isEdit}
                  value={existingValue(field.key)}
                />
              {:else if field.field_type === 'password'}
                <input
                  class="field"
                  type="password"
                  name={`config.${field.key}`}
                  placeholder={passwordSet ? 'Leave blank to keep existing' : field.key}
                  required={!passwordSet}
                />
              {:else if isSql && field.key === 'connection_string'}
                <!-- Masked-by-default with an eye toggle. We flip the
                     ``type`` attribute on the same <input> rather than
                     duplicate the element so cursor position / form
                     submission stays consistent. The value is still posted
                     as plain text on Save (existing convention for SQL
                     skill config). -->
                <div class="masked-field">
                  <input
                    class="field"
                    type={connectionStringRevealed ? 'text' : 'password'}
                    name={`config.${field.key}`}
                    placeholder={field.key}
                    required={!isEdit}
                    value={existingValue(field.key)}
                    autocomplete="off"
                    spellcheck="false"
                  />
                  <button
                    class="reveal-button"
                    type="button"
                    aria-label={connectionStringRevealed
                      ? 'Hide connection string'
                      : 'Show connection string'}
                    aria-pressed={connectionStringRevealed}
                    onclick={() => (connectionStringRevealed = !connectionStringRevealed)}
                  >
                    {#if connectionStringRevealed}
                      <!-- eye-off -->
                      <svg width="16" height="16" viewBox="0 0 24 24" fill="none" aria-hidden="true">
                        <path d="m3 3 18 18" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" />
                        <path
                          d="M10.6 6.1A11 11 0 0 1 12 6c5 0 8.5 4 9.5 6-.4.8-1.2 2.1-2.5 3.4M6.4 6.4C3.7 8 2.5 10.4 2.5 12c1 2 4.5 6 9.5 6 1.4 0 2.6-.3 3.7-.8"
                          stroke="currentColor"
                          stroke-width="1.5"
                          stroke-linecap="round"
                        />
                        <path
                          d="M9.5 9.5a3.5 3.5 0 0 0 5 5"
                          stroke="currentColor"
                          stroke-width="1.5"
                          stroke-linecap="round"
                        />
                      </svg>
                    {:else}
                      <!-- eye -->
                      <svg width="16" height="16" viewBox="0 0 24 24" fill="none" aria-hidden="true">
                        <path
                          d="M2.5 12c1-2 4.5-6 9.5-6s8.5 4 9.5 6c-1 2-4.5 6-9.5 6s-8.5-4-9.5-6Z"
                          stroke="currentColor"
                          stroke-width="1.5"
                        />
                        <circle cx="12" cy="12" r="3" stroke="currentColor" stroke-width="1.5" />
                      </svg>
                    {/if}
                  </button>
                </div>
              {:else}
                <input
                  class="field"
                  type="text"
                  name={`config.${field.key}`}
                  placeholder={field.key}
                  required={!isEdit}
                  value={existingValue(field.key)}
                />
              {/if}
              {#if field.description}
                <span class="muted">{field.description}</span>
              {/if}
            </label>
          {/each}
        </div>
      </div>
    {/if}

    {#if visibleOptionalFields.length > 0}
      <div class="stack-3">
        <h3 class="section-title">Optional configuration</h3>
        <div class="form-grid">
          {#each visibleOptionalFields as field (field.key)}
            <label class="field-block">
              <span class="field-label">{field.display_label ?? field.key}</span>
              {#if field.field_type === 'boolean'}
                <label class="checkbox-row">
                  <input
                    type="checkbox"
                    name={`config.${field.key}`}
                    value="true"
                    checked={existingBoolean(field.key)}
                  />
                  <span>Enable</span>
                </label>
              {:else if field.field_type === 'dropdown'}
                <select
                  class="field"
                  name={`config.${field.key}`}
                  value={existingValue(field.key) || ''}
                  onchange={(e) => {
                    if (discriminatorKeys.has(field.key)) {
                      discriminatorValues = {
                        ...discriminatorValues,
                        [field.key]: (e.currentTarget as HTMLSelectElement).value
                      };
                    }
                  }}
                >
                  <option value="">—</option>
                  {#each field.options ?? [] as option (option.key)}
                    <option value={option.key}>{option.display_label}</option>
                  {/each}
                </select>
              {:else if field.field_type === 'textarea'}
                <textarea
                  class="textarea mono"
                  name={`config.${field.key}`}
                  rows="6"
                >{existingValue(field.key)}</textarea>
              {:else if field.field_type === 'numeric'}
                <input
                  class="field"
                  type="number"
                  name={`config.${field.key}`}
                  value={existingValue(field.key)}
                />
              {:else if field.field_type === 'password'}
                <input
                  class="field"
                  type="password"
                  name={`config.${field.key}`}
                  placeholder={isPasswordSet(field.key) ? 'Leave blank to keep existing' : field.key}
                />
              {:else}
                <input
                  class="field"
                  type="text"
                  name={`config.${field.key}`}
                  placeholder={field.key}
                  value={existingValue(field.key)}
                />
              {/if}
              {#if field.description}
                <span class="muted">{field.description}</span>
              {/if}
            </label>
          {/each}
        </div>
      </div>
    {/if}
  {/if}

  {#if isMcp}
    {#if discoverError}
      <div class="banner error" role="alert">{discoverError}</div>
    {/if}
    {#if discoverSuccess}
      <div class="banner success" role="status">{discoverSuccess}</div>
    {/if}

    <!-- Hidden cache: when Discover succeeds, this carries the full tool
         schema list into the Save POST under config._discovered_tools.
         The backend's underscore-prefix passthrough preserves it. -->
    {#if discoveredJson}
      <input type="hidden" name="config._discovered_tools" value={discoveredJson} />
    {/if}

    <details class="raw-config" bind:open={rawConfigOpen}>
      <summary>Raw config (advanced)</summary>
      <p class="muted small">
        Live JSON view of the form's current config. Edit and click
        "Apply" to push values back into the fields above.
      </p>
      <textarea
        class="textarea mono raw-config-text"
        rows="10"
        spellcheck="false"
        bind:value={rawConfigText}
      ></textarea>
      {#if rawConfigError}
        <p class="error small">{rawConfigError}</p>
      {/if}
      <div class="raw-config-actions">
        <button class="ghost-button small" type="button" onclick={refreshRawConfig}>
          Refresh from form
        </button>
        <button class="primary-button small" type="button" onclick={applyRawConfig}>
          Apply to form
        </button>
      </div>
    </details>
  {/if}

  {#if isSql}
    {#if trainError}
      <div class="banner error" role="alert">{trainError}</div>
    {/if}
    {#if trainSuccess}
      <div class="banner success" role="status">{trainSuccess}</div>
    {/if}

    <!-- Hidden mirror: keeps config._training_summary on the next Save. The
         user can edit the textarea inside the expander to tune the prose
         the agent loop sees. -->
    {#if trainingSummary}
      <input
        type="hidden"
        name="config._training_summary"
        value={trainingSummary.summary}
      />
      {#if trainingSummary.trained_at}
        <input
          type="hidden"
          name="config._training_trained_at"
          value={trainingSummary.trained_at}
        />
      {/if}
      {#if trainingSummary.llm_provider_id}
        <input
          type="hidden"
          name="config._training_llm_provider_id"
          value={trainingSummary.llm_provider_id}
        />
      {/if}
      {#if trainingSummary.sample_count > 0}
        <input
          type="hidden"
          name="config._training_sample_count"
          value={String(trainingSummary.sample_count)}
        />
      {/if}
      {#if trainingSummary.tables_introspected.length > 0}
        <input
          type="hidden"
          name="config._training_tables_introspected"
          value={JSON.stringify(trainingSummary.tables_introspected)}
        />
      {/if}
    {/if}

    <details class="raw-config" bind:open={trainingExpanderOpen}>
      <summary>Training summary</summary>
      {#if trainingSummary}
        <p class="muted small">
          Cached briefing the agent splices into the SQL tool description.
          Edit freely — Save will persist your changes alongside the rest
          of the config.
          {#if trainingSummary.tables_introspected.length > 0}
            <br />
            <span class="muted">
              Tables analysed:
              {trainingSummary.tables_introspected.join(', ')}
            </span>
          {/if}
          {#if trainingSummary.sample_count > 0}
            <br />
            <span class="muted">
              Sample rows used: {trainingSummary.sample_count}
              {#if trainingSummary.sample_rows && Object.keys(trainingSummary.sample_rows).length > 0}
                ({Object.entries(trainingSummary.sample_rows)
                  .map(([table, n]) => `${table}: ${n}`)
                  .join(', ')})
              {/if}
            </span>
          {/if}
          {#if trainingSummary.trained_at}
            <br />
            <span class="muted">
              Last trained: {trainingSummary.trained_at}
            </span>
          {/if}
        </p>
        <textarea
          class="textarea mono raw-config-text"
          rows="10"
          spellcheck="false"
          bind:value={trainingSummary.summary}
        ></textarea>
      {:else}
        <p class="muted small">
          No training run yet. Click <strong>Train Now</strong> to inspect
          the database and generate a summary the agent can use.
        </p>
      {/if}
    </details>
  {/if}

  <div class="actions">
    {#if isEdit && skill && !skill.is_fixed}
      <button
        class="ghost-button danger"
        type="submit"
        formaction="?/delete"
        formnovalidate
        onclick={(e) => {
          if (!confirm(`Delete skill "${skill.name}"?`)) {
            e.preventDefault();
          }
        }}
      >
        Delete
      </button>
    {/if}
    <span class="actions-spacer"></span>
    {#if isMcp}
      <button
        class="ghost-button discover-button"
        type="button"
        onclick={discoverMcp}
        disabled={discovering || submitting}
        aria-label="Discover MCP tools"
      >
        {#if discovering}
          <span class="dots" aria-hidden="true"><span></span><span></span><span></span></span>
          <span class="sr-only">Discovering tools</span>
        {:else}
          Discover tools
        {/if}
      </button>
    {/if}
    {#if isSql && isEdit && skill}
      <button
        class="ghost-button discover-button"
        type="button"
        onclick={trainSqlNow}
        disabled={training || submitting}
        aria-label="Train SQL skill from the configured database"
        title="Inspect the database and write a context summary the agent will use."
      >
        {#if training}
          <span class="dots" aria-hidden="true"><span></span><span></span><span></span></span>
          <span class="sr-only">Training</span>
        {:else}
          Train Now
        {/if}
      </button>
    {/if}
    <button
      class="primary-button accent"
      type="submit"
      disabled={submitting || discovering || training || !selectedSpec}
    >
      {#if submitting}
        {isEdit ? 'Saving…' : 'Creating…'}
      {:else}
        {isEdit ? 'Save changes' : 'Create skill'}
      {/if}
    </button>
  </div>
</form>

<style>
  .skill-form {
    padding: var(--space-6);
    display: grid;
    gap: var(--space-6);
  }

  .form-header {
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto;
    gap: var(--space-4);
    align-items: start;
    padding-bottom: var(--space-4);
    border-bottom: 1px solid var(--color-border);
  }

  .form-header-text {
    display: grid;
    gap: var(--space-2);
    min-width: 0;
  }

  .title-input {
    border: none;
    background: transparent;
    padding: 0;
    margin: 0;
    font-size: 22px;
    font-weight: 700;
    color: var(--color-text-primary);
    width: 100%;
    font-family: inherit;
  }

  .title-input:focus {
    outline: none;
    box-shadow: 0 1px 0 0 var(--color-accent);
  }

  .title-input::placeholder {
    color: var(--color-text-secondary);
    font-weight: 600;
  }

  .description-input {
    border: none;
    background: transparent;
    padding: 0;
    margin: 0;
    font-family: inherit;
    font-size: 14px;
    color: var(--color-text-secondary);
    width: 100%;
  }

  .description-input:focus {
    outline: none;
    box-shadow: 0 1px 0 0 var(--color-accent);
  }

  .form-header-type {
    display: flex;
    align-items: flex-start;
    flex-shrink: 0;
  }

  .type-pill {
    display: inline-flex;
    align-items: center;
    padding: 4px 12px;
    border-radius: var(--radius-pill);
    background: var(--color-surface-alt);
    color: var(--color-text-secondary);
    font-size: 12px;
    font-weight: 600;
    font-family: var(--font-mono);
  }

  @media (max-width: 720px) {
    .form-header {
      grid-template-columns: 1fr;
    }
  }

  .form-grid {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: var(--space-4);
  }

  .field-block {
    display: grid;
    gap: var(--space-2);
  }

  .field-label {
    font-size: 13px;
    font-weight: 600;
  }

  .required-mark {
    color: var(--color-accent);
    margin-left: 2px;
  }

  .checkbox-row {
    display: inline-flex;
    align-items: center;
    gap: var(--space-2);
    height: 44px;
    padding: 0 14px;
    border: 1px solid var(--color-border);
    border-radius: var(--radius-md);
    cursor: pointer;
  }

  .section-title {
    font-size: 14px;
    font-weight: 600;
    margin: 0;
  }

  .actions {
    display: flex;
    align-items: center;
    gap: var(--space-3);
  }

  /* --- Masked input with eye toggle ------------------------------------ */
  .masked-field {
    position: relative;
  }
  .masked-field .field {
    /* Reserve room for the reveal button so long values don't sit
       underneath the icon. 36px button + 8px gap. */
    padding-right: 44px;
  }
  .reveal-button {
    position: absolute;
    top: 50%;
    right: 4px;
    transform: translateY(-50%);
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 32px;
    height: 32px;
    padding: 0;
    border: none;
    border-radius: var(--radius-sm);
    background: transparent;
    color: var(--color-text-secondary);
    cursor: pointer;
  }
  .reveal-button:hover {
    background: var(--color-surface-hover);
    color: var(--color-text-primary);
  }
  .reveal-button:focus-visible {
    outline: 2px solid var(--color-accent);
    outline-offset: 2px;
  }

  .actions-spacer {
    flex: 1;
  }

  .ghost-button.danger {
    color: var(--color-danger);
    border-color: color-mix(in srgb, var(--color-danger) 40%, transparent);
  }

  .ghost-button.danger:hover {
    background: color-mix(in srgb, var(--color-danger) 10%, transparent);
  }

  .banner {
    padding: var(--space-3) var(--space-4);
    border-radius: var(--radius-md);
    font-weight: 500;
  }

  .banner.error {
    background: color-mix(in srgb, var(--color-danger) 10%, white);
    color: var(--color-danger);
  }

  .banner.success {
    background: color-mix(in srgb, var(--color-success) 12%, white);
    color: var(--color-success);
  }

  /* Inline caveat shown under a specific field (e.g. Oracle thin-mode note). */
  .field-warning {
    padding: var(--space-2) var(--space-3);
    border-left: 3px solid var(--color-warning);
    border-radius: var(--radius-sm);
    background: color-mix(in srgb, var(--color-warning) 10%, transparent);
    color: var(--color-text-primary);
    font-size: 12px;
    font-weight: 400;
    line-height: 1.5;
  }

  .mono {
    font-family: var(--font-mono);
    color: var(--color-text-secondary);
  }

  /* --- MCP-specific UI ------------------------------------------------- */

  .raw-config {
    border: 1px solid var(--color-border);
    border-radius: var(--radius-md);
    padding: var(--space-3) var(--space-4);
    background: color-mix(in srgb, var(--color-text-primary) 2%, transparent);
  }

  .raw-config[open] {
    background: var(--color-surface);
  }

  .raw-config summary {
    cursor: pointer;
    font-weight: 600;
    font-size: 13px;
    user-select: none;
  }

  .raw-config-text {
    width: 100%;
    margin-top: var(--space-2);
    font-size: 12px;
    line-height: 1.45;
  }

  .raw-config-actions {
    display: flex;
    gap: var(--space-2);
    justify-content: flex-end;
    margin-top: var(--space-2);
  }

  .small {
    font-size: 12px;
    padding: 6px 10px;
  }

  .discover-button {
    min-width: 132px;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 6px;
  }

  /* Three-dot loader (CSS-only). Each dot pulses on its own 1.2s schedule
     so the trio reads as a connected animation rather than three blinks. */
  .dots {
    display: inline-flex;
    gap: 4px;
    align-items: center;
  }
  .dots span {
    width: 6px;
    height: 6px;
    border-radius: 50%;
    background: currentColor;
    opacity: 0.25;
    animation: dot-pulse 1.2s infinite ease-in-out;
  }
  .dots span:nth-child(2) {
    animation-delay: 0.18s;
  }
  .dots span:nth-child(3) {
    animation-delay: 0.36s;
  }
  @keyframes dot-pulse {
    0%, 60%, 100% { opacity: 0.25; transform: translateY(0); }
    30%           { opacity: 1;    transform: translateY(-2px); }
  }

  .sr-only {
    position: absolute;
    width: 1px;
    height: 1px;
    padding: 0;
    margin: -1px;
    overflow: hidden;
    clip: rect(0, 0, 0, 0);
    white-space: nowrap;
    border: 0;
  }

  .error.small {
    color: var(--color-danger);
    font-size: 12px;
    margin: var(--space-2) 0 0;
  }

  @media (max-width: 880px) {
    .form-grid {
      grid-template-columns: 1fr;
    }
  }
</style>
