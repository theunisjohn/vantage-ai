<script lang="ts">
  import { enhance } from '$app/forms';
  import type {
    DataSource,
    DocumentCollection,
    Ingestion,
    IngestionKind,
    IngestionPolicy,
    LlmProvider
  } from '$lib/types/dataconnector';

  type Mode = 'create' | 'edit';

  type Props = {
    mode: Mode;
    sources: DataSource[];
    providers: LlmProvider[];
    collections: DocumentCollection[];
    /** Existing pipeline when mode === 'edit'. */
    pipeline?: Ingestion | null;
    action: string;
    formError?: { message?: string; values?: Record<string, string> } | null;
  };

  let {
    mode,
    sources,
    providers,
    collections,
    pipeline = null,
    action,
    formError = null
  }: Props = $props();

  const isEdit = $derived(mode === 'edit');

  // ---------- form state ----------
  let dataSourceId = $state<string>('');
  let kind = $state<IngestionKind>('rag');
  let name = $state<string>('');
  let policy = $state<IngestionPolicy>('skip');
  let sharedDocs = $state<boolean>(false);
  let embeddingProviderId = $state<string>('');
  let llmProviderId = $state<string>('');
  let collectionId = $state<string>('');
  let classification = $state<string>('UNCLASSIFIED');
  let chunkerStrategy = $state<string>('character');
  let chunkerSize = $state<string>('1000');
  let chunkerOverlap = $state<string>('150');
  let chunkerBreakpointPercentile = $state<string>('95');
  let chunkerLanguage = $state<string>('en');
  let chunkerTokenizerProviderId = $state<string>('');
  let chunkerEmbeddingProviderId = $state<string>('');
  let entityTypesText = $state<string>('');
  let configText = $state<string>('');

  // Structured editor state for kind='tabular'. Each row is a TableSpec
  // entry; foreign_keys are a structured sub-list. extras carries any
  // unknown fields on an FK entry (e.g. edge_properties) so they survive
  // round-trip even though the UI doesn't expose them.
  type FkRow = {
    column: string;
    target: string;
    edge: string;
    direction: 'out' | 'in';
    extras: Record<string, unknown>;
  };
  type TableRow = {
    file: string;
    label: string;
    primaryKey: string;
    nodePropertiesText: string;
    foreignKeys: FkRow[];
    fkOpen: boolean;
  };
  let tableRows = $state<TableRow[]>([]);
  let tableError = $state<string | null>(null);

  let submitting = $state(false);

  const chunkerStrategies = ['character', 'recursive', 'sentence', 'token', 'semantic'];
  const classificationOptions = [
    'UNCLASSIFIED',
    'INTERNAL',
    'CONFIDENTIAL',
    'SECRET',
    'TOP_SECRET'
  ];

  function splitPipelineConfig(config: Record<string, unknown> | null | undefined): {
    collectionId: string;
    classification: string;
    chunkerStrategy: string;
    chunkerSize: string;
    chunkerOverlap: string;
    chunkerBreakpointPercentile: string;
    chunkerLanguage: string;
    chunkerTokenizerProviderId: string;
    chunkerEmbeddingProviderId: string;
    entityTypesText: string;
    tableRows: TableRow[];
    remainder: Record<string, unknown>;
  } {
    const remainder = { ...(config ?? {}) };
    const runtimeCollectionId = String(remainder.collection_id ?? '');
    const runtimeClassification = String(remainder.classification ?? 'UNCLASSIFIED');
    const chunker = remainder.chunker;
    const chunkerRecord =
      chunker && typeof chunker === 'object' && !Array.isArray(chunker)
        ? (chunker as Record<string, unknown>)
        : {};
    const runtimeStrategy = String(chunkerRecord.strategy ?? 'character');
    const runtimeEntityTypes = Array.isArray(remainder.entity_types)
      ? remainder.entity_types.map((value) => String(value)).join(', ')
      : '';
    // Pull tables out of the JSON blob so the structured editor can drive
    // them, and so they don't appear twice (once in editor, once in the
    // Advanced JSON textarea).
    const tablesRaw = remainder.tables;
    const rows: TableRow[] = [];
    if (tablesRaw && typeof tablesRaw === 'object' && !Array.isArray(tablesRaw)) {
      for (const [file, specRaw] of Object.entries(tablesRaw as Record<string, unknown>)) {
        if (!specRaw || typeof specRaw !== 'object' || Array.isArray(specRaw)) continue;
        const spec = specRaw as Record<string, unknown>;
        const nodeProps = Array.isArray(spec.node_properties)
          ? spec.node_properties.map((value) => String(value)).join(', ')
          : '';
        const rawFks = Array.isArray(spec.foreign_keys) ? (spec.foreign_keys as unknown[]) : [];
        const fks: FkRow[] = [];
        for (const item of rawFks) {
          if (!item || typeof item !== 'object' || Array.isArray(item)) continue;
          const fk = item as Record<string, unknown>;
          const known = new Set(['column', 'target', 'edge', 'direction']);
          const extras: Record<string, unknown> = {};
          for (const [k, v] of Object.entries(fk)) {
            if (!known.has(k)) extras[k] = v;
          }
          const dir = String(fk.direction ?? 'out').toLowerCase();
          fks.push({
            column: String(fk.column ?? ''),
            target: String(fk.target ?? ''),
            edge: String(fk.edge ?? ''),
            direction: dir === 'in' ? 'in' : 'out',
            extras
          });
        }
        rows.push({
          file,
          label: String(spec.label ?? ''),
          primaryKey: String(spec.primary_key ?? ''),
          nodePropertiesText: nodeProps,
          foreignKeys: fks,
          fkOpen: fks.length > 0
        });
      }
    }
    delete remainder.collection_id;
    delete remainder.classification;
    delete remainder.chunker;
    delete remainder.entity_types;
    delete remainder.tables;
    return {
      collectionId: runtimeCollectionId,
      classification: runtimeClassification,
      chunkerStrategy: runtimeStrategy,
      chunkerSize: String(chunkerRecord.size ?? defaultSizeFor(runtimeStrategy)),
      chunkerOverlap: String(chunkerRecord.overlap ?? defaultOverlapFor(runtimeStrategy)),
      chunkerBreakpointPercentile: String(chunkerRecord.breakpoint_percentile ?? '95'),
      chunkerLanguage: String(chunkerRecord.language ?? 'en'),
      chunkerTokenizerProviderId: String(chunkerRecord.tokenizer_provider_id ?? ''),
      chunkerEmbeddingProviderId: String(chunkerRecord.embedding_provider_id ?? ''),
      entityTypesText: runtimeEntityTypes,
      tableRows: rows,
      remainder
    };
  }

  function defaultSizeFor(strategy: string): string {
    return strategy === 'token' ? '512' : '1000';
  }

  function defaultOverlapFor(strategy: string): string {
    return strategy === 'token' ? '64' : '150';
  }

  function formValue(key: string, fallback: string): string {
    return formError?.values?.[key] ?? fallback;
  }

  $effect(() => {
    if (isEdit && pipeline) {
      const runtimeConfig = splitPipelineConfig(pipeline.config);
      dataSourceId = pipeline.data_source_id;
      kind = pipeline.kind;
      name = formValue('name', pipeline.name ?? '');
      policy = formValue('ingestion_policy', pipeline.ingestion_policy) as IngestionPolicy;
      sharedDocs = pipeline.share_prepared_docs;
      embeddingProviderId = formValue('embedding_provider_id', pipeline.embedding_provider_id ?? '');
      llmProviderId = formValue('llm_provider_id', pipeline.llm_provider_id ?? '');
      collectionId = collections.some((collection) => collection.id === runtimeConfig.collectionId)
        ? formValue('collection_id', runtimeConfig.collectionId)
        : collections[0]?.id ?? '';
      classification = formValue('classification', runtimeConfig.classification);
      chunkerStrategy = formValue('chunker_strategy', runtimeConfig.chunkerStrategy);
      chunkerSize = formValue('chunker_size', runtimeConfig.chunkerSize);
      chunkerOverlap = formValue('chunker_overlap', runtimeConfig.chunkerOverlap);
      chunkerBreakpointPercentile = formValue(
        'chunker_breakpoint_percentile',
        runtimeConfig.chunkerBreakpointPercentile
      );
      chunkerLanguage = formValue('chunker_language', runtimeConfig.chunkerLanguage);
      chunkerTokenizerProviderId = formValue(
        'chunker_tokenizer_provider_id',
        runtimeConfig.chunkerTokenizerProviderId
      );
      chunkerEmbeddingProviderId = formValue(
        'chunker_embedding_provider_id',
        runtimeConfig.chunkerEmbeddingProviderId
      );
      entityTypesText = formValue('entity_types', runtimeConfig.entityTypesText);
      tableRows = runtimeConfig.tableRows;
      configText = formValue(
        'config',
        Object.keys(runtimeConfig.remainder).length
        ? JSON.stringify(runtimeConfig.remainder, null, 2)
        : ''
      );
      return;
    }
    name = formValue('name', '');
    policy = formValue('ingestion_policy', 'skip') as IngestionPolicy;
    embeddingProviderId = formValue('embedding_provider_id', '');
    llmProviderId = formValue('llm_provider_id', '');
    classification = formValue('classification', 'UNCLASSIFIED');
    chunkerStrategy = formValue('chunker_strategy', 'character');
    chunkerSize = formValue('chunker_size', defaultSizeFor(chunkerStrategy));
    chunkerOverlap = formValue('chunker_overlap', defaultOverlapFor(chunkerStrategy));
    chunkerBreakpointPercentile = formValue('chunker_breakpoint_percentile', '95');
    chunkerLanguage = formValue('chunker_language', 'en');
    chunkerTokenizerProviderId = formValue('chunker_tokenizer_provider_id', '');
    chunkerEmbeddingProviderId = formValue('chunker_embedding_provider_id', '');
    entityTypesText = formValue('entity_types', '');
    configText = formValue('config', '');
    if (!sources.some((s) => s.id === dataSourceId)) {
      dataSourceId = formValue('data_source_id', sources[0]?.id ?? '');
    }
    if (!collections.some((collection) => collection.id === collectionId)) {
      collectionId = formValue('collection_id', collections[0]?.id ?? '');
    }
  });

  const embeddingProviders = $derived(
    providers.filter((p) => p.llm_type === 'embedding')
  );
  const completionProviders = $derived(
    providers.filter((p) => p.llm_type === 'completion')
  );

  // When the user switches strategy, swap size/overlap to that strategy's
  // defaults — but only when the prior values look like an untouched default
  // (1000/150 for char/recursive/sentence, 512/64 for token).
  // User-customized values are preserved.
  let prevChunkerStrategy: string | null = null;
  $effect(() => {
    if (prevChunkerStrategy === null) {
      prevChunkerStrategy = chunkerStrategy;
      return;
    }
    if (prevChunkerStrategy === chunkerStrategy) return;
    const prevDefaults = new Set([
      `${defaultSizeFor(prevChunkerStrategy)}|${defaultOverlapFor(prevChunkerStrategy)}`,
      '1000|150',
      '512|64'
    ]);
    if (prevDefaults.has(`${chunkerSize}|${chunkerOverlap}`)) {
      chunkerSize = defaultSizeFor(chunkerStrategy);
      chunkerOverlap = defaultOverlapFor(chunkerStrategy);
    }
    prevChunkerStrategy = chunkerStrategy;
  });

  const usesSizeOverlap = $derived(
    chunkerStrategy === 'character' ||
      chunkerStrategy === 'recursive' ||
      chunkerStrategy === 'sentence' ||
      chunkerStrategy === 'token'
  );
  const usesLanguage = $derived(
    chunkerStrategy === 'sentence' || chunkerStrategy === 'semantic'
  );
  const usesBreakpoint = $derived(chunkerStrategy === 'semantic');
  const usesTokenizerProvider = $derived(chunkerStrategy === 'token');
  const usesEmbeddingProviderOverride = $derived(chunkerStrategy === 'semantic');

  // Per-kind provider hints
  const requiresEmbedding = $derived(kind === 'rag');
  const requiresLlm = $derived(kind === 'graph');
  const showEmbedding = $derived(kind === 'rag' || kind === 'graph');
  const showLlm = $derived(kind === 'graph');
  const showRuntimeConfig = $derived(kind === 'rag' || kind === 'graph');
  // Collection + classification apply to every kind that writes governed
  // data — including tabular (its typed nodes/edges carry collection_id).
  const showCollection = $derived(kind === 'rag' || kind === 'graph' || kind === 'tabular');
  const showChunking = $derived(kind === 'rag');
  const showSemantics = $derived(kind === 'graph');
  const showTables = $derived(kind === 'tabular');

  function selectedSourceName(): string {
    return sources.find((s) => s.id === dataSourceId)?.name ?? '';
  }

  // Validation regexes mirror app/graph/tabular_mapping.py so the UI
  // surfaces the same errors the backend would, before round-tripping.
  const LABEL_RE = /^[A-Za-z_][A-Za-z0-9_]*$/;
  const EDGE_RE = /^[A-Z_][A-Z0-9_]*$/;

  function emptyTableRow(): TableRow {
    return {
      file: '',
      label: '',
      primaryKey: '',
      nodePropertiesText: '',
      foreignKeys: [],
      fkOpen: false
    };
  }

  function emptyFkRow(): FkRow {
    return { column: '', target: '', edge: '', direction: 'out', extras: {} };
  }

  function addTableRow() {
    tableRows = [...tableRows, emptyTableRow()];
  }

  function removeTableRow(index: number) {
    tableRows = tableRows.filter((_, i) => i !== index);
  }

  function toggleFkSection(rowIndex: number) {
    tableRows = tableRows.map((r, i) =>
      i === rowIndex ? { ...r, fkOpen: !r.fkOpen } : r
    );
  }

  function addFk(rowIndex: number) {
    tableRows = tableRows.map((r, i) =>
      i === rowIndex
        ? { ...r, foreignKeys: [...r.foreignKeys, emptyFkRow()], fkOpen: true }
        : r
    );
  }

  function removeFk(rowIndex: number, fkIndex: number) {
    tableRows = tableRows.map((r, i) =>
      i === rowIndex
        ? { ...r, foreignKeys: r.foreignKeys.filter((_, j) => j !== fkIndex) }
        : r
    );
  }

  // When the user switches to kind=tabular in create mode and there are no
  // rows yet, surface a single empty row so they have something to fill in.
  $effect(() => {
    if (kind === 'tabular' && tableRows.length === 0 && !isEdit) {
      tableRows = [emptyTableRow()];
    }
  });

  /** Serialize a single FK row into the on-wire shape. Returns null when
   *  the row is partially filled (treat as "user is still editing"). */
  function serializeFk(fk: FkRow): Record<string, unknown> | null {
    const column = fk.column.trim();
    const target = fk.target.trim();
    const edge = fk.edge.trim();
    if (!column || !target || !edge) return null;
    return {
      ...fk.extras,
      column,
      target,
      edge,
      direction: fk.direction
    };
  }

  /** Build the config.tables object from the editor state. Returns null +
   *  sets tableError when validation fails. */
  function buildTablesPayload(): Record<string, unknown> | null {
    tableError = null;
    if (tableRows.length === 0) {
      tableError = 'At least one table mapping is required for tabular pipelines.';
      return null;
    }
    const seenLabels = new Set<string>();
    // First pass: collect declared labels so FK target validation can
    // reference them.
    const declaredLabels = new Set(
      tableRows.map((r) => r.label.trim()).filter(Boolean)
    );
    const out: Record<string, unknown> = {};
    for (let i = 0; i < tableRows.length; i++) {
      const r = tableRows[i];
      const file = r.file.trim();
      const label = r.label.trim();
      const pk = r.primaryKey.trim();
      if (!file) {
        tableError = `Row ${i + 1}: file is required.`;
        return null;
      }
      if (!LABEL_RE.test(label)) {
        tableError = `Row ${i + 1}: label must match ${LABEL_RE.source}.`;
        return null;
      }
      if (!pk) {
        tableError = `Row ${i + 1}: primary key is required.`;
        return null;
      }
      if (seenLabels.has(label)) {
        tableError = `Row ${i + 1}: duplicate label "${label}".`;
        return null;
      }
      seenLabels.add(label);
      const nodeProps = r.nodePropertiesText
        .split(',')
        .map((value) => value.trim())
        .filter(Boolean);
      const spec: Record<string, unknown> = {
        label,
        primary_key: pk
      };
      if (nodeProps.length) spec.node_properties = nodeProps;

      const fks: Record<string, unknown>[] = [];
      for (let j = 0; j < r.foreignKeys.length; j++) {
        const fk = r.foreignKeys[j];
        const column = fk.column.trim();
        const target = fk.target.trim();
        const edge = fk.edge.trim();
        if (!column) {
          tableError = `Row ${i + 1}, FK ${j + 1}: column is required.`;
          return null;
        }
        if (!LABEL_RE.test(target)) {
          tableError = `Row ${i + 1}, FK ${j + 1}: target must match ${LABEL_RE.source}.`;
          return null;
        }
        if (!declaredLabels.has(target)) {
          tableError = `Row ${i + 1}, FK ${j + 1}: target "${target}" is not a declared table label.`;
          return null;
        }
        if (!EDGE_RE.test(edge)) {
          tableError = `Row ${i + 1}, FK ${j + 1}: edge name must be UPPER_SNAKE_CASE matching ${EDGE_RE.source}.`;
          return null;
        }
        fks.push({
          ...fk.extras,
          column,
          target,
          edge,
          direction: fk.direction
        });
      }
      if (fks.length) spec.foreign_keys = fks;
      out[file] = spec;
    }
    return out;
  }

  // Hidden field value updated on every render so submit picks up the
  // latest editor state without an extra binding step. We don't surface
  // validation errors here — that's done on submit by buildTablesPayload.
  const tablesHiddenValue = $derived.by(() => {
    if (kind !== 'tabular') return '';
    try {
      const seen = new Set<string>();
      const out: Record<string, unknown> = {};
      for (const r of tableRows) {
        const file = r.file.trim();
        const label = r.label.trim();
        const pk = r.primaryKey.trim();
        if (!file || !label || !pk) continue;
        if (seen.has(label)) continue;
        seen.add(label);
        const nodeProps = r.nodePropertiesText
          .split(',')
          .map((value) => value.trim())
          .filter(Boolean);
        const spec: Record<string, unknown> = { label, primary_key: pk };
        if (nodeProps.length) spec.node_properties = nodeProps;
        const fks = r.foreignKeys
          .map(serializeFk)
          .filter((fk): fk is Record<string, unknown> => fk !== null);
        if (fks.length) spec.foreign_keys = fks;
        out[file] = spec;
      }
      return JSON.stringify(out);
    } catch {
      return '';
    }
  });
</script>

<form
  method="POST"
  {action}
  class="card create-form"
  use:enhance={({ cancel }) => {
    if (showTables) {
      // Re-run the structured validation; abort the submission if it fails
      // so we surface a precise UI error instead of the backend's 422.
      if (buildTablesPayload() === null) {
        cancel();
        return async () => {};
      }
    }
    submitting = true;
    return async ({ update }) => {
      await update();
      submitting = false;
    };
  }}
>
  {#if formError?.message}
    <div class="banner error" role="alert">{formError.message}</div>
  {/if}

  {#if sources.length === 0}
    <div class="banner warning" role="alert">
      No data sources exist yet. <a href="/datasources/new">Create one first</a>.
    </div>
  {/if}

  {#if showCollection && collections.length === 0}
    <div class="banner warning" role="alert">
      No document collections exist yet. Create one before saving this pipeline.
    </div>
  {/if}

  <div class="form-grid">
    <label class="field-block field-block--half">
      <span class="field-label">
        Data source
        <span class="required-mark" aria-hidden="true">*</span>
      </span>
      {#if isEdit}
        <input class="field" type="text" value={selectedSourceName()} disabled />
        <span class="muted">Data source cannot be changed. Create a new pipeline instead.</span>
        <input type="hidden" name="data_source_id" value={dataSourceId} />
      {:else}
        <select
          class="field"
          name="data_source_id"
          bind:value={dataSourceId}
          required
          disabled={sources.length === 0}
        >
          {#each sources as src (src.id)}
            <option value={src.id}>{src.name}</option>
          {/each}
        </select>
      {/if}
    </label>

    <label class="field-block field-block--half">
      <span class="field-label">Display name</span>
      <input
        class="field"
        type="text"
        name="name"
        placeholder="e.g. Finance reports — RAG"
        bind:value={name}
      />
    </label>

    <label class="field-block field-block--half">
      <span class="field-label">
        Kind
        <span class="required-mark" aria-hidden="true">*</span>
      </span>
      {#if isEdit}
        <input class="field" type="text" value={kind} disabled />
        <input type="hidden" name="kind" value={kind} />
      {:else}
        <select class="field" name="kind" bind:value={kind} required>
          <option value="rag">rag</option>
          <option value="graph">graph</option>
          <option value="tabular">tabular</option>
        </select>
      {/if}
      <span class="muted">
        {#if kind === 'rag'}
          Embeds chunks for retrieval. Requires an embedding provider.
        {:else if kind === 'graph'}
          Extracts entities + assertions. Requires an LLM provider.
        {:else}
          Builds typed-node graph from tabular data.
        {/if}
      </span>
    </label>

    <label class="field-block field-block--half">
      <span class="field-label">
        Ingestion policy
        <span class="required-mark" aria-hidden="true">*</span>
      </span>
      <select class="field" name="ingestion_policy" bind:value={policy} required>
        <option value="skip">skip — leave matched-hash docs alone</option>
        <option value="reingest">reingest — re-process every doc</option>
      </select>
    </label>

    {#if showEmbedding}
      <label class="field-block field-block--half">
        <span class="field-label">
          Embedding provider
          {#if requiresEmbedding}
            <span class="required-mark" aria-hidden="true">*</span>
          {/if}
        </span>
        <select
          class="field"
          name="embedding_provider_id"
          bind:value={embeddingProviderId}
          required={requiresEmbedding}
        >
          <option value="">— none —</option>
          {#each embeddingProviders as p (p.id)}
            <option value={p.id}>{p.name}</option>
          {/each}
        </select>
      </label>
    {:else}
      <input type="hidden" name="embedding_provider_id" value="" />
    {/if}

    {#if showLlm}
      <label class="field-block field-block--half">
        <span class="field-label">
          LLM provider
          {#if requiresLlm}
            <span class="required-mark" aria-hidden="true">*</span>
          {/if}
        </span>
        <select
          class="field"
          name="llm_provider_id"
          bind:value={llmProviderId}
          required={requiresLlm}
        >
          <option value="">— none —</option>
          {#each completionProviders as p (p.id)}
            <option value={p.id}>{p.name}</option>
          {/each}
        </select>
      </label>
    {:else}
      <input type="hidden" name="llm_provider_id" value="" />
    {/if}

    {#if showCollection}
      <label class="field-block field-block--half">
        <span class="field-label">
          Collection
          <span class="required-mark" aria-hidden="true">*</span>
        </span>
        <select
          class="field"
          name="collection_id"
          bind:value={collectionId}
          required
          disabled={collections.length === 0}
        >
          {#each collections as collection (collection.id)}
            <option value={collection.id}>{collection.name}</option>
          {/each}
        </select>
      </label>

      <label class="field-block field-block--half">
        <span class="field-label">Document classification</span>
        <select class="field" name="classification" bind:value={classification}>
          {#each classificationOptions as option}
            <option value={option}>{option}</option>
          {/each}
        </select>
      </label>
    {:else}
      <input type="hidden" name="collection_id" value="" />
      <input type="hidden" name="classification" value="UNCLASSIFIED" />
    {/if}
  </div>

  <div class="stack-3">
    <h3 class="section-title">Behavior</h3>
    <div class="form-grid">
      <label class="field-block">
        <span class="field-label">Shared Docs</span>
        <label class="checkbox-inline">
          <input
            type="checkbox"
            name="share_prepared_docs"
            value="true"
            bind:checked={sharedDocs}
          />
          <span>Share prepared documents with peer ingestions on this source</span>
        </label>
      </label>
    </div>
  </div>

  {#if showChunking}
    <div class="stack-3">
      <h3 class="section-title">Chunking</h3>
      <div class="form-grid">
        <label class="field-block field-block--half">
          <span class="field-label">Strategy</span>
          <select class="field" name="chunker_strategy" bind:value={chunkerStrategy}>
            {#each chunkerStrategies as strategy}
              <option value={strategy}>{strategy}</option>
            {/each}
          </select>
          <span class="muted">
            {#if chunkerStrategy === 'character'}
              Fixed-size character window.
            {:else if chunkerStrategy === 'recursive'}
              Splits on a cascade of separators, falling back to a character window.
            {:else if chunkerStrategy === 'sentence'}
              Sentence-aware (pysbd). Windows never cut mid-sentence.
            {:else if chunkerStrategy === 'token'}
              Token-window using the bound tokenizer.
            {:else if chunkerStrategy === 'semantic'}
              Embeds each sentence; breakpoints at high cosine distance.
            {/if}
          </span>
        </label>

        {#if usesSizeOverlap}
          <label class="field-block field-block--half">
            <span class="field-label">
              Size{chunkerStrategy === 'token' ? ' (tokens)' : ' (chars)'}
            </span>
            <input
              class="field"
              type="number"
              name="chunker_size"
              min="1"
              step="1"
              bind:value={chunkerSize}
            />
          </label>

          <label class="field-block field-block--half">
            <span class="field-label">
              Overlap{chunkerStrategy === 'token' ? ' (tokens)' : ' (chars)'}
            </span>
            <input
              class="field"
              type="number"
              name="chunker_overlap"
              min="0"
              step="1"
              bind:value={chunkerOverlap}
            />
          </label>
        {/if}

        {#if usesBreakpoint}
          <label class="field-block field-block--half">
            <span class="field-label">Breakpoint percentile</span>
            <input
              class="field"
              type="number"
              name="chunker_breakpoint_percentile"
              min="1"
              max="100"
              step="1"
              bind:value={chunkerBreakpointPercentile}
            />
            <span class="muted">
              Higher = fewer, larger chunks. Defaults to 95.
            </span>
          </label>
        {/if}

        {#if usesLanguage}
          <label class="field-block field-block--half">
            <span class="field-label">Language</span>
            <input
              class="field"
              type="text"
              name="chunker_language"
              placeholder="en"
              bind:value={chunkerLanguage}
            />
            <span class="muted">pysbd language code (e.g. en, fr, de).</span>
          </label>
        {/if}

        {#if usesTokenizerProvider}
          <label class="field-block field-block--half">
            <span class="field-label">Tokenizer provider</span>
            <select
              class="field"
              name="chunker_tokenizer_provider_id"
              bind:value={chunkerTokenizerProviderId}
            >
              <option value="">— use the ingestion's embedder —</option>
              {#each embeddingProviders as provider (provider.id)}
                <option value={provider.id}>{provider.name}</option>
              {/each}
              {#each completionProviders as provider (provider.id)}
                <option value={provider.id}>{provider.name}</option>
              {/each}
            </select>
            <span class="muted">
              Tokenizer auto-binds to the ingestion's embedder by default.
            </span>
          </label>
        {/if}

        {#if usesEmbeddingProviderOverride}
          <label class="field-block field-block--half">
            <span class="field-label">Embedder for breakpoints</span>
            <select
              class="field"
              name="chunker_embedding_provider_id"
              bind:value={chunkerEmbeddingProviderId}
            >
              <option value="">— use the ingestion's embedder —</option>
              {#each embeddingProviders as provider (provider.id)}
                <option value={provider.id}>{provider.name}</option>
              {/each}
            </select>
            <span class="muted">
              Used only to compute sentence-distance breakpoints, not for the index.
            </span>
          </label>
        {/if}
      </div>
    </div>
  {:else}
    <input type="hidden" name="chunker_strategy" value="character" />
    <input type="hidden" name="chunker_size" value="1000" />
    <input type="hidden" name="chunker_overlap" value="150" />
  {/if}

  {#if showSemantics}
    <div class="stack-3">
      <h3 class="section-title">Semantics</h3>
      <label class="field-block">
        <span class="field-label">Entity types</span>
        <textarea
          class="textarea"
          name="entity_types"
          rows="4"
          placeholder='"Person", "Organization", "Policy", "Product"'
          bind:value={entityTypesText}
        ></textarea>
        <span class="muted">Comma-separated list of entity labels the graph extractor should look for.</span>
      </label>
    </div>
  {:else}
    <input type="hidden" name="entity_types" value="" />
  {/if}

  {#if showTables}
    <div class="stack-3">
      <h3 class="section-title">
        Tables
        <span class="required-mark" aria-hidden="true">*</span>
      </h3>
      <p class="muted">
        One mapping per source file (CSV / XLSX sheet). Each row becomes a typed
        node in the graph; the primary key column is encoded into the node id.
        Foreign keys can be added later via the Advanced JSON block.
      </p>

      {#if tableError}
        <div class="banner error" role="alert">{tableError}</div>
      {/if}

      <div class="tables-editor">
        {#each tableRows as row, i (i)}
          <div class="tables-row">
            <div class="tables-row-top">
              <div class="tables-row-grid">
                <label class="field-block">
                  <span class="field-label">File</span>
                  <input
                    class="field"
                    type="text"
                    placeholder="customers.csv"
                    bind:value={row.file}
                  />
                </label>
                <label class="field-block">
                  <span class="field-label">Label</span>
                  <input
                    class="field"
                    type="text"
                    placeholder="Customer"
                    bind:value={row.label}
                  />
                </label>
                <label class="field-block">
                  <span class="field-label">Primary key</span>
                  <input
                    class="field"
                    type="text"
                    placeholder="customer_id"
                    bind:value={row.primaryKey}
                  />
                </label>
                <label class="field-block">
                  <span class="field-label">Node properties</span>
                  <input
                    class="field"
                    type="text"
                    placeholder="name, segment, country"
                    bind:value={row.nodePropertiesText}
                  />
                </label>
              </div>
              <button
                class="ghost-button tables-row-remove"
                type="button"
                onclick={() => removeTableRow(i)}
                aria-label="Remove table row"
              >Remove</button>
            </div>

            <div class="fk-section">
              <button
                class="fk-toggle"
                type="button"
                aria-expanded={row.fkOpen}
                onclick={() => toggleFkSection(i)}
              >
                <span class="fk-chevron" class:open={row.fkOpen} aria-hidden="true">
                  <svg width="12" height="12" viewBox="0 0 24 24" fill="none">
                    <path
                      d="M9 6l6 6-6 6"
                      stroke="currentColor"
                      stroke-width="1.7"
                      stroke-linecap="round"
                      stroke-linejoin="round"
                    />
                  </svg>
                </span>
                Foreign keys ({row.foreignKeys.length})
              </button>

              {#if row.fkOpen}
                <div class="fk-body">
                  {#if row.foreignKeys.length === 0}
                    <p class="muted fk-empty">
                      No foreign keys. Add one to create a graph edge from a column
                      of this table to another table's nodes.
                    </p>
                  {:else}
                    <div class="fk-list">
                      {#each row.foreignKeys as fk, j (j)}
                        <div class="fk-row">
                          <label class="field-block">
                            <span class="field-label">Column</span>
                            <input
                              class="field"
                              type="text"
                              placeholder="customer_id"
                              bind:value={fk.column}
                            />
                          </label>
                          <label class="field-block">
                            <span class="field-label">Target label</span>
                            <input
                              class="field"
                              type="text"
                              placeholder="Customer"
                              bind:value={fk.target}
                            />
                          </label>
                          <label class="field-block">
                            <span class="field-label">Edge name</span>
                            <input
                              class="field"
                              type="text"
                              placeholder="HAS_ADDRESS"
                              bind:value={fk.edge}
                            />
                          </label>
                          <label class="field-block">
                            <span class="field-label">Direction</span>
                            <select class="field" bind:value={fk.direction}>
                              <option value="out">out — this → target</option>
                              <option value="in">in — target → this</option>
                            </select>
                          </label>
                          <button
                            class="ghost-button fk-row-remove"
                            type="button"
                            onclick={() => removeFk(i, j)}
                            aria-label="Remove foreign key"
                          >Remove</button>
                        </div>
                      {/each}
                    </div>
                  {/if}
                  <button
                    class="ghost-button fk-add"
                    type="button"
                    onclick={() => addFk(i)}
                  >+ Add foreign key</button>
                </div>
              {/if}
            </div>
          </div>
        {/each}
      </div>

      <button class="ghost-button tables-add" type="button" onclick={addTableRow}>
        + Add table
      </button>

      <input type="hidden" name="tables" value={tablesHiddenValue} />
    </div>
  {:else}
    <input type="hidden" name="tables" value="" />
  {/if}

  <details class="expander">
    <summary class="expander-summary">
      <span class="expander-chevron" aria-hidden="true">
        <svg width="14" height="14" viewBox="0 0 24 24" fill="none">
          <path
            d="M9 6l6 6-6 6"
            stroke="currentColor"
            stroke-width="1.5"
            stroke-linecap="round"
            stroke-linejoin="round"
          />
        </svg>
      </span>
      <span class="expander-title">Advanced — Config (JSON)</span>
    </summary>
    <div class="expander-body">
      <label class="field-block">
        <span class="field-label">Config</span>
        <textarea
          class="textarea mono"
          name="config"
          placeholder={'{ }'}
          rows="10"
          bind:value={configText}
        ></textarea>
        <span class="muted">
          Free-form JSON. Schema depends on kind (e.g. tabular requires a
          <code>tables</code> mapping).
        </span>
      </label>
    </div>
  </details>

  <div class="actions">
    <a class="ghost-button" href="/pipelines">Cancel</a>
    <button
      class="primary-button accent"
      type="submit"
      disabled={submitting || sources.length === 0 || (showRuntimeConfig && collections.length === 0)}
    >
      {#if submitting}
        {isEdit ? 'Saving…' : 'Creating…'}
      {:else}
        {isEdit ? 'Save changes' : 'Create pipeline'}
      {/if}
    </button>
  </div>
</form>

<style>
  .create-form {
    padding: var(--space-6);
    display: grid;
    gap: var(--space-6);
  }

  .form-grid {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: var(--space-4);
  }

  .field-block {
    display: grid;
    gap: var(--space-2);
    align-content: start;
  }

  .field-block--half {
    grid-column: span 1;
  }

  .field-label {
    font-size: 13px;
    font-weight: 600;
  }

  .required-mark {
    color: var(--color-accent);
    margin-left: 2px;
  }

  .checkbox-inline {
    display: inline-flex;
    align-items: center;
    gap: var(--space-2);
    padding: 6px 0;
    cursor: pointer;
    font-size: 13px;
    color: var(--color-text-primary);
  }

  .checkbox-inline input[type='checkbox'] {
    accent-color: var(--color-accent);
  }

  .expander {
    border: 1px solid var(--color-border);
    border-radius: var(--radius-md);
    background: var(--color-surface);
    overflow: hidden;
  }

  .expander-summary {
    display: flex;
    align-items: center;
    gap: var(--space-2);
    padding: var(--space-3) var(--space-4);
    cursor: pointer;
    list-style: none;
    user-select: none;
    font-weight: 600;
    font-size: 13px;
    color: var(--color-text-primary);
  }

  .expander-summary::-webkit-details-marker {
    display: none;
  }

  .expander-summary:hover {
    background: var(--color-surface-hover);
  }

  .expander-chevron {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    color: var(--color-text-secondary);
    transition: transform 0.15s ease;
  }

  .expander[open] > .expander-summary > .expander-chevron {
    transform: rotate(90deg);
  }

  .expander-title {
    flex: 1;
  }

  .expander-body {
    padding: var(--space-6);
    border-top: 1px solid var(--color-border);
  }

  .actions {
    display: flex;
    justify-content: flex-end;
    gap: var(--space-3);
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

  .banner.warning {
    background: color-mix(in srgb, var(--color-warning) 12%, white);
    color: var(--color-warning);
  }

  .banner.warning a {
    color: inherit;
    text-decoration: underline;
  }

  .mono {
    font-family: var(--font-mono);
    color: var(--color-text-secondary);
  }

  code {
    font-family: var(--font-mono);
    font-size: 12px;
    background: var(--color-surface-alt);
    padding: 1px 6px;
    border-radius: var(--radius-sm);
  }

  .tables-editor {
    display: grid;
    gap: var(--space-3);
  }

  .tables-row {
    display: grid;
    gap: var(--space-3);
    border: 1px solid var(--color-border);
    border-radius: var(--radius-md);
    padding: var(--space-3) var(--space-4);
    background: var(--color-surface-alt);
  }

  .tables-row-top {
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto;
    gap: var(--space-3);
    align-items: end;
  }

  .tables-row-grid {
    display: grid;
    grid-template-columns: repeat(4, minmax(0, 1fr));
    gap: var(--space-3);
  }

  .tables-row-remove {
    align-self: end;
    margin-bottom: 1px;
  }

  .tables-add {
    justify-self: start;
  }

  .fk-section {
    border-top: 1px dashed var(--color-border);
    padding-top: var(--space-2);
  }

  .fk-toggle {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    border: none;
    background: transparent;
    color: var(--color-text-secondary);
    cursor: pointer;
    font: inherit;
    font-size: 12px;
    font-weight: 600;
    padding: 4px 6px;
    border-radius: var(--radius-sm);
  }

  .fk-toggle:hover {
    background: var(--color-surface-hover);
    color: var(--color-text-primary);
  }

  .fk-chevron {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    transition: transform 0.15s ease;
  }

  .fk-chevron.open {
    transform: rotate(90deg);
  }

  .fk-body {
    display: grid;
    gap: var(--space-2);
    padding: var(--space-2) 0 0;
  }

  .fk-empty {
    margin: 0;
    font-size: 12px;
  }

  .fk-list {
    display: grid;
    gap: var(--space-2);
  }

  .fk-row {
    display: grid;
    grid-template-columns: repeat(4, minmax(0, 1fr)) auto;
    gap: var(--space-2);
    align-items: end;
    padding: var(--space-2);
    border: 1px solid var(--color-border);
    border-radius: var(--radius-sm);
    background: var(--color-surface);
  }

  .fk-row-remove {
    align-self: end;
    margin-bottom: 1px;
  }

  .fk-add {
    justify-self: start;
  }

  @media (max-width: 880px) {
    .tables-row-top {
      grid-template-columns: 1fr;
    }
    .tables-row-grid {
      grid-template-columns: 1fr 1fr;
    }
    .fk-row {
      grid-template-columns: 1fr 1fr;
    }
    .fk-row-remove {
      grid-column: 1 / -1;
      justify-self: start;
    }
  }

  @media (max-width: 880px) {
    .form-grid {
      grid-template-columns: 1fr;
    }

    .field-block--half {
      grid-column: 1 / -1;
    }
  }
</style>
