<script lang="ts">
  import ConsoleShell from '$lib/components/console/ConsoleShell.svelte';
  import type { PageData } from './$types';

  type Workspace = { id: string; name: string };

  type Metrics = {
    avg_faithfulness: number | null;
    avg_relevance: number | null;
    avg_correctness: number | null;
    composite_score: number | null;
    avg_tokens_in: number | null;
    avg_tokens_out: number | null;
    avg_elapsed_ms: number | null;
    avg_tool_calls: number | null;
    avg_iterations: number | null;
    efficiency_score: number | null;
    avg_tool_selection: number | null;
    avg_tool_arguments: number | null;
    avg_tool_efficiency: number | null;
    trajectory_score: number | null;
  };
  type Trial = {
    id: string;
    name: string;
    is_baseline: boolean;
    status: string;
    workspace_config_snapshot: Record<string, unknown>;
    ingestion_overrides?: Record<string, { chunker?: Record<string, unknown> }> | null;
    mlflow_run_id: string | null;
    metrics: Metrics;
    results?: TrialResult[];
  };
  type TrialResult = {
    id: string;
    question_id: string;
    answer: string;
    faithfulness: number | null;
    relevance: number | null;
    correctness: number | null;
    judge_rationale: string | null;
    trajectory_rationale: string | null;
    tokens_in: number;
    tokens_out: number;
    elapsed_ms: number | null;
    retrieval_hits: number;
    error: string | null;
  };
  type Question = { id: string; question: string; reference_answer: string | null; ord: number };
  type SkillInfo = { id: string; name: string; identifier: string };
  type LlmProviderInfo = {
    id: string;
    name: string;
    provider: string;
    is_default: boolean;
  };
  type RagDataSource = {
    data_source_id: string;
    name: string;
    chunker: Record<string, unknown>;
  };
  type WorkspaceContext = {
    system_prompt: string;
    preamble: string;
    classifier_prompt: string;
    skills: SkillInfo[];
    llm_providers: LlmProviderInfo[];
    retrieval: Record<string, Record<string, unknown>>;
    generation?: Record<string, unknown>;
    agent_max_iters: number;
    query_router_enabled: boolean;
    rag_data_sources: RagDataSource[];
  };
  type Experiment = {
    id: string;
    workspace_id: string;
    name: string;
    description: string | null;
    status: string;
    mlflow_experiment_id: string | null;
    champion_trial_id: string | null;
    questions?: Question[];
    trials?: Trial[];
    workspace_context?: WorkspaceContext;
  };

  let { data }: { data: PageData } = $props();
  const role = $derived(data.role);
  const navitems = $derived(role?.navitems ?? []);
  const workspaces = $derived<Workspace[]>(data.workspaces ?? []);

  let selectedWorkspaceId = $state<string | null>(null);
  let experiments = $state<Experiment[]>([]);
  let selected = $state<Experiment | null>(null);
  let results = $state<Experiment | null>(null);
  let statusByTrial = $state<Record<string, { status: string; done: number; total: number }>>({});
  let runningStatus = $state<string | null>(null);
  let errorMessage = $state<string | null>(null);
  let busy = $state(false);

  // Create-experiment form
  let newName = $state('');
  let newDescription = $state('');

  // Add-question form
  let qText = $state('');
  let qReference = $state('');

  // Ground-truth sheet import modal (Excel: col A = question, col B = answer).
  let importOpen = $state(false);
  let importFile = $state<File | null>(null);
  let importSkipFirstRow = $state(true);
  let importBusy = $state(false);
  let importError = $state<string | null>(null);

  // Add-trial form (config variant).
  let trialName = $state('');
  // RAG
  let cfgTopK = $state(5);
  let cfgMethod = $state<'vector' | 'bm25' | 'hybrid'>('vector');
  let cfgRerankTopN = $state(0);
  let cfgExpansion = $state(0);
  let cfgHyde = $state(false);
  let cfgRewrite = $state(false);
  let cfgMinSimilarity = $state(0);
  let cfgMaxIters = $state(8);
  // LLM provider variant. null = "use the workspace default provider".
  let cfgLlmProviderId = $state<string | null>(null);
  // Generation (sampling) params. null = "provider default" (key omitted).
  let cfgTemperature = $state<number | null>(null);
  let cfgTopP = $state<number | null>(null);
  let cfgSeed = $state<number | null>(null);
  let cfgMaxTokens = $state<number | null>(null);
  // Graph
  let cfgGraphLookupLimit = $state(3);
  let cfgGraphDocsLimit = $state(5);
  let cfgGraphMaxNames = $state(5);
  // Tabular
  let cfgTabularMaxAttempts = $state(8);
  // Prompt overrides (expanders). null = "don't override" (use workspace value).
  let ovSystemPrompt = $state<string | null>(null);
  let ovPreamble = $state<string | null>(null);
  let ovClassifierPrompt = $state<string | null>(null);
  // Skill toggles: skill_id → enabled. null map = "don't override skills".
  let ovSkillsEnabled = $state<Record<string, boolean> | null>(null);
  // Ingestion variant overrides (#2): data_source_id → chunker patch, only for
  // data sources the user opted to re-ingest. Empty = no ingestion variant.
  type ChunkerOverride = { strategy: string; size: number; overlap: number };
  let ovIngestion = $state<Record<string, ChunkerOverride>>({});
  // The "Add variant" editor is collapsed by default — it's a tall form.
  let addVariantOpen = $state(false);
  // When set, the variant editor is editing this existing trial (Save → PATCH)
  // instead of creating a new one. Only allowed while the experiment is a draft.
  let editingTrialId = $state<string | null>(null);

  // Which trials have their (read-only) settings summary expanded.
  let expandedTrials = $state<Set<string>>(new Set());
  function toggleTrial(trialId: string) {
    const next = new Set(expandedTrials);
    if (next.has(trialId)) next.delete(trialId);
    else next.add(trialId);
    expandedTrials = next;
  }

  /** Human-readable summary of the swept fields in a trial's config snapshot,
   *  for the read-only settings view under each variant. */
  function trialSummary(t: Trial): { label: string; value: string }[] {
    const snapshot = t.workspace_config_snapshot;
    const out: { label: string; value: string }[] = [];
    const retrieval = (snapshot?.retrieval as Record<string, unknown>) ?? {};
    const rag = (retrieval.rag as Record<string, unknown>) ?? null;
    const graph = (retrieval.graph as Record<string, unknown>) ?? null;
    const tab = (retrieval.tabular as Record<string, unknown>) ?? null;
    if (rag) {
      out.push({ label: 'RAG top_k', value: String(rag.top_k ?? '—') });
      out.push({ label: 'method', value: String(rag.method ?? '—') });
      out.push({ label: 'rerank_top_n', value: String(rag.rerank_top_n ?? 0) });
      out.push({ label: 'query_expansion', value: String(rag.query_expansion_count ?? 0) });
      out.push({ label: 'query_rewrite', value: rag.query_rewrite_enabled ? 'on' : 'off' });
      out.push({ label: 'HyDE', value: rag.hyde_enabled ? 'on' : 'off' });
      out.push({ label: 'min_similarity', value: String(rag.min_similarity ?? 0) });
    }
    const gen = (snapshot?.generation as Record<string, unknown>) ?? null;
    if (gen && Object.keys(gen).length > 0) {
      if ('temperature' in gen) out.push({ label: 'temperature', value: String(gen.temperature) });
      if ('top_p' in gen) out.push({ label: 'top_p', value: String(gen.top_p) });
      if ('random_seed' in gen) out.push({ label: 'random_seed', value: String(gen.random_seed) });
      if ('max_tokens' in gen) out.push({ label: 'max_tokens', value: String(gen.max_tokens) });
    }
    if (graph) {
      out.push({ label: 'graph lookup_limit', value: String(graph.lookup_limit ?? '—') });
      out.push({ label: 'graph docs_limit', value: String(graph.docs_limit ?? '—') });
      out.push({ label: 'graph max_names', value: String(graph.max_names ?? '—') });
    }
    if (tab) {
      out.push({ label: 'tabular max_attempts', value: String(tab.max_attempts ?? '—') });
    }
    out.push({ label: 'agent_max_iters', value: String(snapshot?.agent_max_iters ?? '—') });
    const ov = (snapshot?.__experiment_overrides__ as Record<string, unknown>) ?? null;
    if (ov) {
      if ('llm_provider_id' in ov) {
        const pid = String(ov.llm_provider_id);
        const name = wsCtx?.llm_providers.find((p) => p.id === pid)?.name ?? pid;
        out.push({ label: 'LLM provider', value: name });
      }
      if ('system_prompt' in ov) out.push({ label: 'system prompt', value: 'overridden' });
      if ('preamble' in ov) out.push({ label: 'preamble', value: 'overridden' });
      if ('classifier_prompt' in ov) out.push({ label: 'classifier prompt', value: 'overridden' });
      if (Array.isArray(ov.enabled_skill_ids))
        out.push({ label: 'skills', value: `${(ov.enabled_skill_ids as unknown[]).length} enabled` });
    }
    for (const [dsId, patch] of Object.entries(t.ingestion_overrides ?? {})) {
      const c = (patch?.chunker ?? {}) as Record<string, unknown>;
      const name =
        wsCtx?.rag_data_sources.find((d) => d.data_source_id === dsId)?.name ?? dsId;
      out.push({
        label: `re-ingest ${name}`,
        value: `${c.strategy ?? '—'} · size ${c.size ?? '—'} · overlap ${c.overlap ?? '—'}`
      });
    }
    return out;
  }

  /** Load an existing trial's snapshot into the shared variant editor for
   *  in-place editing (draft experiments only). */
  function startEditTrial(t: Trial) {
    editingTrialId = t.id;
    trialName = t.name;
    const snap = t.workspace_config_snapshot ?? {};
    const retrieval = (snap.retrieval as Record<string, unknown>) ?? {};
    const rag = (retrieval.rag as Record<string, unknown>) ?? {};
    const graph = (retrieval.graph as Record<string, unknown>) ?? {};
    const tab = (retrieval.tabular as Record<string, unknown>) ?? {};
    cfgTopK = Number(rag.top_k ?? 5);
    cfgMethod = (rag.method as 'vector' | 'bm25' | 'hybrid') ?? 'vector';
    cfgRerankTopN = Number(rag.rerank_top_n ?? 0);
    cfgExpansion = Number(rag.query_expansion_count ?? 0);
    cfgHyde = Boolean(rag.hyde_enabled ?? false);
    cfgRewrite = Boolean(rag.query_rewrite_enabled ?? false);
    cfgMinSimilarity = Number(rag.min_similarity ?? 0);
    cfgMaxIters = Number(snap.agent_max_iters ?? 8);
    const editGen = (snap.generation as Record<string, unknown>) ?? {};
    cfgTemperature = typeof editGen.temperature === 'number' ? editGen.temperature : null;
    cfgTopP = typeof editGen.top_p === 'number' ? editGen.top_p : null;
    cfgSeed = typeof editGen.random_seed === 'number' ? editGen.random_seed : null;
    cfgMaxTokens = typeof editGen.max_tokens === 'number' ? editGen.max_tokens : null;
    cfgGraphLookupLimit = Number(graph.lookup_limit ?? 3);
    cfgGraphDocsLimit = Number(graph.docs_limit ?? 5);
    cfgGraphMaxNames = Number(graph.max_names ?? 5);
    cfgTabularMaxAttempts = Number(tab.max_attempts ?? 8);
    const ov = (snap.__experiment_overrides__ as Record<string, unknown>) ?? {};
    cfgLlmProviderId = typeof ov.llm_provider_id === 'string' ? ov.llm_provider_id : null;
    ovSystemPrompt = typeof ov.system_prompt === 'string' ? ov.system_prompt : null;
    ovPreamble = typeof ov.preamble === 'string' ? ov.preamble : null;
    ovClassifierPrompt = typeof ov.classifier_prompt === 'string' ? ov.classifier_prompt : null;
    // Skill override: rebuild the id → enabled map from the saved id list
    // (and reset to "not overridden" when the trial has none, so state from
    // a previously edited trial doesn't leak in).
    if (Array.isArray(ov.enabled_skill_ids)) {
      const enabled = new Set(ov.enabled_skill_ids as string[]);
      const map: Record<string, boolean> = {};
      for (const s of wsCtx?.skills ?? []) map[s.id] = enabled.has(s.id);
      ovSkillsEnabled = map;
    } else {
      ovSkillsEnabled = null;
    }
    // Re-ingestion overrides: seed the per-data-source chunker editors from
    // the trial's saved ingestion_overrides.
    const ing: Record<string, ChunkerOverride> = {};
    for (const [dsId, patch] of Object.entries(t.ingestion_overrides ?? {})) {
      const c = (patch?.chunker ?? {}) as Record<string, unknown>;
      ing[dsId] = {
        strategy: String(c.strategy ?? 'character'),
        size: Number(c.size ?? 1000),
        overlap: Number(c.overlap ?? 150)
      };
    }
    ovIngestion = ing;
    addVariantOpen = true;
  }

  function cancelEditTrial() {
    editingTrialId = null;
    trialName = '';
    seedVariantEditor(wsCtx);
    addVariantOpen = false;
  }

  // Which question answer panels are expanded in the eval-questions section.
  let expandedAnswers = $state<Set<string>>(new Set());
  function toggleAnswers(questionId: string) {
    const next = new Set(expandedAnswers);
    if (next.has(questionId)) next.delete(questionId);
    else next.add(questionId);
    expandedAnswers = next;
  }

  // question_id → list of each trial's answer for that question, so the
  // eval-questions section can show every variant's answer inline.
  type AnswerEntry = { trialName: string; isBaseline: boolean; result: TrialResult };
  const answersByQuestion = $derived.by<Record<string, AnswerEntry[]>>(() => {
    const map: Record<string, AnswerEntry[]> = {};
    for (const t of results?.trials ?? []) {
      for (const r of t.results ?? []) {
        (map[r.question_id] ??= []).push({
          trialName: t.name,
          isBaseline: t.is_baseline,
          result: r
        });
      }
    }
    return map;
  });

  const wsCtx = $derived<WorkspaceContext | null>(selected?.workspace_context ?? null);
  const activeRetrievalKinds = $derived<string[]>(
    wsCtx?.retrieval ? Object.keys(wsCtx.retrieval) : []
  );
  // Retriever sections are always rendered; those not wired into the
  // workspace show up disabled rather than hidden, so the full shape of a
  // variant is always visible.
  const ragActive = $derived(activeRetrievalKinds.includes('rag'));
  const graphActive = $derived(activeRetrievalKinds.includes('graph'));
  const tabularActive = $derived(activeRetrievalKinds.includes('tabular'));

  // Seed the variant editor from the workspace's live config whenever an
  // experiment opens, so a new variant starts at the baseline and the user
  // edits from there.
  function seedVariantEditor(ctx: WorkspaceContext | null) {
    const rag = (ctx?.retrieval?.rag ?? {}) as Record<string, unknown>;
    const graph = (ctx?.retrieval?.graph ?? {}) as Record<string, unknown>;
    const tab = (ctx?.retrieval?.tabular ?? {}) as Record<string, unknown>;
    cfgTopK = Number(rag.top_k ?? 5);
    cfgMethod = (rag.method as 'vector' | 'bm25' | 'hybrid') ?? 'vector';
    cfgRerankTopN = Number(rag.rerank_top_n ?? 0);
    cfgExpansion = Number(rag.query_expansion_count ?? 0);
    cfgHyde = Boolean(rag.hyde_enabled ?? false);
    cfgRewrite = Boolean(rag.query_rewrite_enabled ?? false);
    cfgMinSimilarity = Number(rag.min_similarity ?? 0);
    cfgMaxIters = Number(ctx?.agent_max_iters ?? 8);
    const seedGen = ctx?.generation ?? {};
    cfgTemperature = typeof seedGen.temperature === 'number' ? seedGen.temperature : null;
    cfgTopP = typeof seedGen.top_p === 'number' ? seedGen.top_p : null;
    cfgSeed = typeof seedGen.random_seed === 'number' ? seedGen.random_seed : null;
    cfgMaxTokens = typeof seedGen.max_tokens === 'number' ? seedGen.max_tokens : null;
    cfgGraphLookupLimit = Number(graph.lookup_limit ?? 3);
    cfgGraphDocsLimit = Number(graph.docs_limit ?? 5);
    cfgGraphMaxNames = Number(graph.max_names ?? 5);
    cfgTabularMaxAttempts = Number(tab.max_attempts ?? 8);
    // Provider/prompts/skills/ingestion start as "not overridden".
    cfgLlmProviderId = null;
    ovSystemPrompt = null;
    ovPreamble = null;
    ovClassifierPrompt = null;
    ovSkillsEnabled = null;
    ovIngestion = {};
  }

  // Toggle re-ingest for a data source: seed the override from its current
  // chunker so the user edits from the real values; remove it to opt out.
  function toggleIngestion(ds: RagDataSource) {
    const next = { ...ovIngestion };
    if (next[ds.data_source_id]) {
      delete next[ds.data_source_id];
    } else {
      const c = ds.chunker ?? {};
      next[ds.data_source_id] = {
        strategy: String(c.strategy ?? 'character'),
        size: Number(c.size ?? 1000),
        overlap: Number(c.overlap ?? 150)
      };
    }
    ovIngestion = next;
  }

  $effect(() => {
    if (workspaces.length > 0 && selectedWorkspaceId === null) {
      selectedWorkspaceId = workspaces[0].id;
    }
  });

  $effect(() => {
    if (selectedWorkspaceId) void loadExperiments(selectedWorkspaceId);
  });

  // Live status polling while an experiment is running.
  $effect(() => {
    const exp = selected;
    if (!exp || exp.status !== 'running') return;
    const interval = setInterval(() => void pollStatus(exp.id), 3000);
    return () => clearInterval(interval);
  });

  async function readError(resp: Response, fallback: string): Promise<string> {
    try {
      const body = await resp.json();
      if (body && typeof body === 'object' && 'detail' in body) {
        const d = (body as { detail: unknown }).detail;
        if (typeof d === 'string') return d;
      }
    } catch {
      /* ignore */
    }
    return `${fallback} (HTTP ${resp.status})`;
  }

  async function loadExperiments(workspaceId: string) {
    errorMessage = null;
    try {
      const resp = await fetch(`/api/optimizer/experiments?workspace_id=${workspaceId}`);
      if (!resp.ok) {
        errorMessage = await readError(resp, 'Failed to load experiments.');
        experiments = [];
        return;
      }
      experiments = (await resp.json()) as Experiment[];
    } catch (err) {
      errorMessage = `Failed to load experiments: ${err instanceof Error ? err.message : String(err)}`;
    }
  }

  async function openExperiment(id: string) {
    errorMessage = null;
    selected = null;
    results = null;
    try {
      const resp = await fetch(`/api/optimizer/experiments/${id}`);
      if (!resp.ok) {
        errorMessage = await readError(resp, 'Failed to load experiment.');
        return;
      }
      selected = (await resp.json()) as Experiment;
      seedVariantEditor(selected.workspace_context ?? null);
      if (selected.status === 'completed' || selected.status === 'actualized') {
        await loadResults(id);
      }
    } catch (err) {
      errorMessage = `Failed to open experiment: ${err instanceof Error ? err.message : String(err)}`;
    }
  }

  async function createExperiment() {
    if (!selectedWorkspaceId || !newName.trim()) return;
    busy = true;
    try {
      const resp = await fetch('/api/optimizer/experiments', {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({
          workspace_id: selectedWorkspaceId,
          name: newName.trim(),
          description: newDescription.trim() || null
        })
      });
      if (!resp.ok) {
        errorMessage = await readError(resp, 'Failed to create experiment.');
        return;
      }
      const exp = (await resp.json()) as Experiment;
      newName = '';
      newDescription = '';
      await loadExperiments(selectedWorkspaceId);
      await openExperiment(exp.id);
    } finally {
      busy = false;
    }
  }

  async function deleteExperiment(exp: Experiment) {
    if (!confirm(`Delete experiment '${exp.name}' and all its trials and results?`)) return;
    busy = true;
    errorMessage = null;
    try {
      const resp = await fetch(`/api/optimizer/experiments/${exp.id}`, { method: 'DELETE' });
      if (!resp.ok) {
        errorMessage = await readError(resp, 'Failed to delete experiment.');
        return;
      }
      if (selected?.id === exp.id) {
        selected = null;
        results = null;
      }
      if (selectedWorkspaceId) await loadExperiments(selectedWorkspaceId);
    } finally {
      busy = false;
    }
  }

  async function addQuestion() {
    if (!selected || !qText.trim()) return;
    busy = true;
    try {
      const resp = await fetch(`/api/optimizer/experiments/${selected.id}/questions`, {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({ question: qText.trim(), reference_answer: qReference.trim() || null })
      });
      if (!resp.ok) {
        errorMessage = await readError(resp, 'Failed to add question.');
        return;
      }
      qText = '';
      qReference = '';
      await openExperiment(selected.id);
    } finally {
      busy = false;
    }
  }

  async function deleteQuestion(qid: string) {
    if (!selected) return;
    await fetch(`/api/optimizer/experiments/${selected.id}/questions/${qid}`, { method: 'DELETE' });
    await openExperiment(selected.id);
  }

  function openImport() {
    importFile = null;
    importSkipFirstRow = true;
    importError = null;
    importOpen = true;
  }

  async function confirmImport() {
    if (!selected || !importFile) return;
    importBusy = true;
    importError = null;
    try {
      const form = new FormData();
      form.append('file', importFile);
      form.append('skip_first_row', String(importSkipFirstRow));
      // No explicit content-type — the browser sets multipart with a boundary.
      const resp = await fetch(`/api/optimizer/experiments/${selected.id}/questions/import`, {
        method: 'POST',
        body: form
      });
      if (!resp.ok) {
        importError = await readError(resp, 'Failed to import questions.');
        return;
      }
      importOpen = false;
      await openExperiment(selected.id);
    } catch (err) {
      importError = `Failed to import questions: ${err instanceof Error ? err.message : String(err)}`;
    } finally {
      importBusy = false;
    }
  }

  function buildTrialConfig(): Record<string, unknown> {
    // Start from the baseline trial's snapshot so unedited keys are preserved,
    // then overlay the per-kind retriever blocks + agent_max_iters.
    const base = selected?.trials?.find((t) => t.is_baseline)?.workspace_config_snapshot ?? {};
    const cfg: Record<string, unknown> = JSON.parse(JSON.stringify(base));
    const retrieval = (cfg.retrieval as Record<string, unknown>) ?? {};

    // Only write a kind's block if that retriever is active for the workspace.
    const nextRetrieval: Record<string, unknown> = { ...retrieval };
    if (activeRetrievalKinds.includes('rag')) {
      const baseRag = (retrieval.rag as Record<string, unknown>) ?? {};
      nextRetrieval.rag = {
        ...baseRag,
        top_k: cfgTopK,
        method: cfgMethod,
        rerank_top_n: cfgRerankTopN,
        query_expansion_count: cfgExpansion,
        hyde_enabled: cfgHyde,
        query_rewrite_enabled: cfgRewrite,
        min_similarity: cfgMinSimilarity,
        // The RAG retriever gates ALL enhancements (query rewrite / expansion /
        // HyDE / reranking) on this master flag: with it off the swept settings
        // are inert at runtime (force_off) AND the builder canvas won't show the
        // enhancer/reranker after actualize. Turn it on whenever a swept
        // enhancement is active; never turn off a baseline that already had it
        // (e.g. a top_k-only sweep must not disable an existing enhancer).
        workflow_rag_enable_enhancements:
          cfgRewrite ||
          cfgExpansion > 0 ||
          cfgHyde ||
          cfgRerankTopN > 0 ||
          Boolean(baseRag.workflow_rag_enable_enhancements)
      };
    }
    if (activeRetrievalKinds.includes('graph')) {
      nextRetrieval.graph = {
        ...((retrieval.graph as Record<string, unknown>) ?? {}),
        lookup_limit: cfgGraphLookupLimit,
        docs_limit: cfgGraphDocsLimit,
        max_names: cfgGraphMaxNames
      };
    }
    if (activeRetrievalKinds.includes('tabular')) {
      nextRetrieval.tabular = {
        ...((retrieval.tabular as Record<string, unknown>) ?? {}),
        max_attempts: cfgTabularMaxAttempts
      };
    }
    cfg.retrieval = nextRetrieval;
    cfg.agent_max_iters = cfgMaxIters;

    // Generation (sampling) block: only non-null fields; drop the block
    // entirely when every field is left at "provider default".
    const gen: Record<string, unknown> = {};
    if (cfgTemperature !== null) gen.temperature = cfgTemperature;
    if (cfgTopP !== null) gen.top_p = cfgTopP;
    if (cfgSeed !== null) gen.random_seed = cfgSeed;
    if (cfgMaxTokens !== null) gen.max_tokens = cfgMaxTokens;
    if (Object.keys(gen).length > 0) cfg.generation = gen;
    else delete cfg.generation;

    // Prompt + skill overrides → __experiment_overrides__ block. Only include
    // fields the user actually chose to override (null = leave to workspace).
    const ov: Record<string, unknown> = {};
    if (cfgLlmProviderId !== null) ov.llm_provider_id = cfgLlmProviderId;
    if (ovSystemPrompt !== null) ov.system_prompt = ovSystemPrompt;
    if (ovPreamble !== null) ov.preamble = ovPreamble;
    if (ovClassifierPrompt !== null) ov.classifier_prompt = ovClassifierPrompt;
    if (ovSkillsEnabled !== null) {
      ov.enabled_skill_ids = Object.entries(ovSkillsEnabled)
        .filter(([, on]) => on)
        .map(([id]) => id);
    }
    if (Object.keys(ov).length > 0) cfg.__experiment_overrides__ = ov;

    return cfg;
  }

  // Toggle helpers for the override expanders. Enabling an override seeds it
  // from the current workspace value so the user edits from the real text.
  function toggleSystemOverride() {
    ovSystemPrompt = ovSystemPrompt === null ? (wsCtx?.system_prompt ?? '') : null;
  }
  function togglePreambleOverride() {
    ovPreamble = ovPreamble === null ? (wsCtx?.preamble ?? '') : null;
  }
  function toggleClassifierOverride() {
    ovClassifierPrompt = ovClassifierPrompt === null ? (wsCtx?.classifier_prompt ?? '') : null;
  }
  function toggleSkillsOverride() {
    if (ovSkillsEnabled === null) {
      // Seed: all currently-linked skills enabled.
      const map: Record<string, boolean> = {};
      for (const s of wsCtx?.skills ?? []) map[s.id] = true;
      ovSkillsEnabled = map;
    } else {
      ovSkillsEnabled = null;
    }
  }

  async function saveTrial() {
    if (!selected || !trialName.trim()) return;
    busy = true;
    try {
      // Ingestion overrides → {data_source_id: {chunker: {...}}}.
      const ingestionOverrides: Record<string, unknown> = {};
      for (const [dsId, c] of Object.entries(ovIngestion)) {
        ingestionOverrides[dsId] = {
          chunker: { strategy: c.strategy, size: c.size, overlap: c.overlap }
        };
      }
      // Always send the dict (possibly empty): create maps {} → NULL, and
      // PATCH needs {} to actually clear overrides — null means "unchanged".
      const payload = {
        name: trialName.trim(),
        workspace_config_snapshot: buildTrialConfig(),
        ingestion_overrides: ingestionOverrides
      };

      // Edit an existing trial (PATCH) vs. create a new one (POST).
      const isEdit = editingTrialId !== null;
      const url = isEdit
        ? `/api/optimizer/experiments/${selected.id}/trials/${editingTrialId}`
        : `/api/optimizer/experiments/${selected.id}/trials`;
      const resp = await fetch(url, {
        method: isEdit ? 'PATCH' : 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify(payload)
      });
      if (!resp.ok) {
        errorMessage = await readError(resp, isEdit ? 'Failed to save trial.' : 'Failed to add trial.');
        return;
      }
      trialName = '';
      editingTrialId = null;
      // Collapse the editor once the variant is saved (added or edited).
      addVariantOpen = false;
      await openExperiment(selected.id);
    } finally {
      busy = false;
    }
  }

  async function deleteTrial(tid: string) {
    if (!selected) return;
    await fetch(`/api/optimizer/experiments/${selected.id}/trials/${tid}`, { method: 'DELETE' });
    await openExperiment(selected.id);
  }

  /** Once an experiment has run to completion (completed / scored /
   *  actualized) it is immutable: no new questions or variants and no
   *  re-runs — the only remaining action is actualizing a configuration.
   *  Drafts are fully editable; failed runs can be retried but keep their
   *  locked config. */
  const isEditable = $derived(!!selected && selected.status === 'draft');

  // An experiment may hold at most this many config variants (non-baseline
  // trials); the auto-created baseline does not count. Kept in sync with the
  // backend cap (MAX_VARIANTS_PER_EXPERIMENT).
  const MAX_VARIANTS = 10;
  const variantCount = $derived(
    (selected?.trials ?? []).filter((t) => !t.is_baseline).length
  );
  const atVariantLimit = $derived(variantCount >= MAX_VARIANTS);

  const canRun = $derived(
    !!selected &&
      (selected.questions?.length ?? 0) >= 1 &&
      (selected.trials?.length ?? 0) >= 2 &&
      (selected.status === 'draft' || selected.status === 'failed')
  );

  async function runExperiment() {
    if (!selected) return;
    busy = true;
    errorMessage = null;
    try {
      const resp = await fetch(`/api/optimizer/experiments/${selected.id}/run`, { method: 'POST' });
      if (!resp.ok) {
        errorMessage = await readError(resp, 'Failed to start run.');
        return;
      }
      selected = { ...selected, status: 'running' };
      await pollStatus(selected.id);
    } finally {
      busy = false;
    }
  }

  async function pollStatus(id: string) {
    try {
      const resp = await fetch(`/api/optimizer/experiments/${id}/status`);
      if (!resp.ok) return;
      const body = (await resp.json()) as {
        status: string;
        trials: { trial_id: string; status: string; done: number; total: number }[];
      };
      runningStatus = body.status;
      const map: Record<string, { status: string; done: number; total: number }> = {};
      for (const t of body.trials) map[t.trial_id] = { status: t.status, done: t.done, total: t.total };
      statusByTrial = map;
      if (selected && body.status !== selected.status) {
        // Transition to a terminal state: refresh full detail + results.
        if (body.status === 'completed' || body.status === 'failed' || body.status === 'actualized') {
          await openExperiment(id);
          if (selectedWorkspaceId) await loadExperiments(selectedWorkspaceId);
        } else {
          selected = { ...selected, status: body.status };
        }
      }
    } catch {
      /* transient; next tick retries */
    }
  }

  async function loadResults(id: string) {
    try {
      const resp = await fetch(`/api/optimizer/experiments/${id}/results`);
      if (!resp.ok) return;
      const body = (await resp.json()) as {
        experiment: Experiment;
        questions: Question[];
        trials: Trial[];
      };
      results = { ...body.experiment, questions: body.questions, trials: body.trials };
    } catch {
      /* ignore */
    }
  }

  async function pickChampion(trialId: string) {
    if (!selected) return;
    busy = true;
    try {
      const resp = await fetch(`/api/optimizer/experiments/${selected.id}/champion`, {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({ trial_id: trialId })
      });
      if (!resp.ok) {
        errorMessage = await readError(resp, 'Failed to set champion.');
        return;
      }
      await openExperiment(selected.id);
    } finally {
      busy = false;
    }
  }

  // Actualize modal. The champion's saved re-ingestion overrides decide its
  // shape: plain confirmation without them, config-only vs. full re-ingest
  // choice (destructive, warned) with them.
  let actualizeOpen = $state(false);
  let actualizeReingest = $state(false);

  const championTrial = $derived<Trial | null>(
    selected?.trials?.find((t) => t.id === selected?.champion_trial_id) ?? null
  );
  type ReingestRow = { name: string; strategy: string; size: string; overlap: string };
  const championReingest = $derived.by<ReingestRow[]>(() => {
    const out: ReingestRow[] = [];
    for (const [dsId, patch] of Object.entries(championTrial?.ingestion_overrides ?? {})) {
      const c = (patch?.chunker ?? {}) as Record<string, unknown>;
      out.push({
        name: wsCtx?.rag_data_sources.find((d) => d.data_source_id === dsId)?.name ?? dsId,
        strategy: String(c.strategy ?? '—'),
        size: String(c.size ?? '—'),
        overlap: String(c.overlap ?? '—')
      });
    }
    return out;
  });

  function openActualize() {
    actualizeReingest = false;
    actualizeOpen = true;
  }

  // Download the eval questions + per-trial answers as an .xlsx (one row per
  // question, one answer column per trial). Fetch as a blob so the SPA stays
  // put instead of navigating to the download URL.
  async function exportResults() {
    if (!selected) return;
    errorMessage = null;
    try {
      const resp = await fetch(`/api/optimizer/experiments/${selected.id}/results/export`);
      if (!resp.ok) {
        errorMessage = await readError(resp, 'Failed to export results.');
        return;
      }
      const blob = await resp.blob();
      const disposition = resp.headers.get('content-disposition') ?? '';
      const match = disposition.match(/filename="?([^"]+)"?/);
      const filename = match ? match[1] : 'experiment_results.xlsx';
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    } catch (err) {
      errorMessage = `Failed to export results: ${err instanceof Error ? err.message : String(err)}`;
    }
  }

  async function confirmActualize() {
    if (!selected || !selected.champion_trial_id) return;
    busy = true;
    errorMessage = null;
    try {
      const resp = await fetch(`/api/optimizer/experiments/${selected.id}/actualize`, {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({
          enable_mlflow: false,
          reingest_data: actualizeReingest && championReingest.length > 0
        })
      });
      if (!resp.ok) {
        errorMessage = await readError(resp, 'Failed to actualize.');
        return;
      }
      actualizeOpen = false;
      await openExperiment(selected.id);
      if (selectedWorkspaceId) await loadExperiments(selectedWorkspaceId);
    } finally {
      busy = false;
    }
  }

  /** Undo an actualize: the backend puts the workspace back to the state it
   *  captured when the champion was applied, and the experiment returns to
   *  'completed' — which re-enables the Actualize button. */
  async function restoreBaseConfig() {
    if (!selected) return;
    const ok = confirm(
      'Restore the workspace to its configuration from before the champion was actualized?'
    );
    if (!ok) return;
    busy = true;
    errorMessage = null;
    try {
      const resp = await fetch(`/api/optimizer/experiments/${selected.id}/restore`, {
        method: 'POST'
      });
      if (!resp.ok) {
        errorMessage = await readError(resp, 'Failed to restore base config.');
        return;
      }
      await openExperiment(selected.id);
      if (selectedWorkspaceId) await loadExperiments(selectedWorkspaceId);
    } finally {
      busy = false;
    }
  }

  function fmt(v: number | null | undefined, digits = 2): string {
    return v === null || v === undefined ? '—' : v.toFixed(digits);
  }
  function fmtInt(v: number | null | undefined): string {
    return v === null || v === undefined ? '—' : Math.round(v).toString();
  }

  // For the comparison matrix: which trial leads each metric (higher is better
  // for quality; lower is better for tokens/latency).
  function bestTrialId(trials: Trial[], key: keyof Metrics, higher: boolean): string | null {
    let best: { id: string; v: number } | null = null;
    for (const t of trials) {
      const v = t.metrics[key];
      if (v === null || v === undefined) continue;
      if (!best || (higher ? v > best.v : v < best.v)) best = { id: t.id, v };
    }
    return best?.id ?? null;
  }
</script>

<svelte:head>
  <title>Experiments · Vantage Optimizer</title>
</svelte:head>

<ConsoleShell {navitems} activeId="experiments-sweeps">
  <header class="page-header">
    <div class="page-header-text stack-2">
      <p class="eyebrow">Optimizer → Experiments</p>
      <h1 class="page-title">Experiments</h1>
      <p class="page-lead muted">
        Compare workspace-config variants against an eval set. Each trial runs
        every question with its config, an LLM judge scores the answers, and you
        actualize the champion onto the live workspace.
      </p>
    </div>
    <label class="workspace-picker">
      <span class="muted">Workspace</span>
      <select bind:value={selectedWorkspaceId}>
        {#each workspaces as ws (ws.id)}
          <option value={ws.id}>{ws.name}</option>
        {/each}
      </select>
    </label>
  </header>

  {#if errorMessage}
    <div class="banner error" role="status">{errorMessage}</div>
  {/if}

  <div class="layout">
    <section class="list-pane card">
      <div class="pane-head">
        <h2>Experiments</h2>
      </div>
      {#if experiments.length === 0}
        <p class="muted empty">No experiments yet for this workspace.</p>
      {:else}
        <ul class="exp-list">
          {#each experiments as exp (exp.id)}
            <li>
              <div class="exp-row" class:active={selected?.id === exp.id}>
                <button class="exp-item" onclick={() => openExperiment(exp.id)}>
                  <span class="exp-name">{exp.name}</span>
                  <span class={`status-pill status-${exp.status}`}>{exp.status}</span>
                </button>
                <button
                  class="exp-delete"
                  disabled={busy || exp.status === 'running'}
                  title={exp.status === 'running' ? 'Stop the run before deleting' : 'Delete experiment'}
                  aria-label={`Delete experiment ${exp.name}`}
                  onclick={() => deleteExperiment(exp)}
                >
                  <svg width="15" height="15" viewBox="0 0 24 24" fill="none" aria-hidden="true">
                    <path d="M4 7h16" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" />
                    <path d="M9 7V5a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v2" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round" />
                    <path d="M6 7h12l-1 12a2 2 0 0 1-2 2H9a2 2 0 0 1-2-2L6 7Z" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round" />
                  </svg>
                </button>
              </div>
            </li>
          {/each}
        </ul>
      {/if}

      <div class="create-form stack-2">
        <h3>New experiment</h3>
        <input placeholder="Name" bind:value={newName} />
        <input placeholder="Description (optional)" bind:value={newDescription} />
        <button class="primary-button accent" disabled={busy || !newName.trim()} onclick={createExperiment}>
          Create
        </button>
      </div>
    </section>

    <section class="detail-pane">
      {#if !selected}
        <article class="empty-card">
          <p class="muted">Select an experiment, or create one to begin.</p>
        </article>
      {:else}
        <div class="detail-head card detail-card">
          <div class="stack-1">
            <h2>{selected.name}</h2>
            {#if selected.description}<p class="muted">{selected.description}</p>{/if}
          </div>
          <div class="detail-actions">
            <span class={`status-pill status-${selected.status}`}>{selected.status}</span>
            {#if selected.status === 'draft' || selected.status === 'failed' || selected.status === 'running'}
              <button class="primary-button accent" disabled={!canRun || busy} onclick={runExperiment}>
                {selected.status === 'running' ? 'Running…' : 'Run experiment'}
              </button>
            {:else}
              <span class="muted locked-note">Run finished — pick a configuration below to actualize.</span>
            {/if}
          </div>
        </div>

        <!-- Eval questions -->
        <div class="card stack-3 section-card eval-section">
          <h3>Eval questions ({selected.questions?.length ?? 0})</h3>
          {#if (selected.questions?.length ?? 0) > 0}
            <ul class="q-list">
              {#each selected.questions ?? [] as q (q.id)}
                {@const answers = answersByQuestion[q.id] ?? []}
                <li class="q-item-wrap">
                  <div class="q-item">
                    <div class="q-text">
                      <strong>{q.question}</strong>
                      {#if q.reference_answer}<span class="muted q-ref">ref: {q.reference_answer}</span>{/if}
                    </div>
                    {#if isEditable}
                      <button class="link-danger" onclick={() => deleteQuestion(q.id)} aria-label="Delete question">×</button>
                    {/if}
                  </div>
                  {#if answers.length > 0}
                    <button class="answers-toggle" type="button" onclick={() => toggleAnswers(q.id)}>
                      <span class="trace-caret" class:open={expandedAnswers.has(q.id)}>▸</span>
                      {answers.length} answer{answers.length === 1 ? '' : 's'}
                    </button>
                    {#if expandedAnswers.has(q.id)}
                      <div class="answers-list">
                        {#each answers as a (a.result.id)}
                          <div class="answer-item">
                            <p class="answer-q">
                              {a.trialName}{#if a.isBaseline}<span class="chip">base</span>{/if}
                            </p>
                            {#if a.result.error}
                              <p class="answer-err">⚠ {a.result.error}</p>
                            {:else}
                              <p class="answer-a">{a.result.answer || '(empty answer)'}</p>
                            {/if}
                            <div class="answer-meta">
                              <span>faith {fmt(a.result.faithfulness)}</span>
                              <span>rel {fmt(a.result.relevance)}</span>
                              <span>corr {fmt(a.result.correctness)}</span>
                              {#if a.result.judge_rationale}
                                <span class="answer-rationale" title={a.result.judge_rationale}>· {a.result.judge_rationale}</span>
                              {/if}
                            </div>
                          </div>
                        {/each}
                      </div>
                    {/if}
                  {/if}
                </li>
              {/each}
            </ul>
          {/if}
          {#if isEditable}
            <div class="inline-form">
              <input placeholder="Question" bind:value={qText} />
              <input placeholder="Expected answer (optional)" bind:value={qReference} />
              <button class="row-action" disabled={busy || !qText.trim()} onclick={addQuestion}>Add</button>
              <button
                type="button"
                class="excel-button"
                title="Upload ground truth sheet"
                aria-label="Upload ground truth sheet"
                disabled={busy}
                onclick={openImport}
              > Upload&nbsp;
                <svg width="18" height="18" viewBox="0 0 22 22" fill="none" aria-hidden="true">
                  <rect x="3" y="3" width="22" height="22" rx="2.5" fill="#1D6F42" />
                  <path
                    d="M9 8l6 8M15 8l-6 8"
                    stroke="#fff"
                    stroke-width="1.8"
                    stroke-linecap="round"
                    stroke-linejoin="round"
                  />
                </svg>
              </button>
            </div>
          {/if}
        </div>

        <!-- Trials / config variants -->
        <div class="card stack-3 section-card variants-section">
          <h3>Trials / config variants ({selected.trials?.length ?? 0})</h3>
          <ul class="trial-list">
            {#each selected.trials ?? [] as t (t.id)}
              {@const st = statusByTrial[t.id]}
              {@const pct = st && st.total > 0 ? Math.round((st.done / st.total) * 100) : 0}
              {@const showBar = !!st && st.total > 0 && st.status !== 'scored'}
              {@const isDraft = selected.status === 'draft'}
              <li class="trial-item" class:has-bar={showBar}>
                <div class="trial-row">
                  <div class="trial-meta">
                    <button
                      class="trial-toggle"
                      type="button"
                      aria-expanded={expandedTrials.has(t.id)}
                      onclick={() => toggleTrial(t.id)}
                    >
                      <span class="trace-caret" class:open={expandedTrials.has(t.id)}>▸</span>
                      <strong>{t.name}</strong>
                    </button>
                    {#if t.is_baseline}<span class="chip">baseline</span>{/if}
                    <span class={`status-pill status-${st?.status ?? t.status}`}>
                      {st ? `${st.status} ${st.done}/${st.total}` : t.status}
                    </span>
                  </div>
                  <div class="trial-actions">
                    {#if isDraft && !t.is_baseline}
                      <button class="link-edit" onclick={() => startEditTrial(t)}>Edit</button>
                      <button class="link-danger" onclick={() => deleteTrial(t.id)} aria-label="Delete trial">×</button>
                    {/if}
                  </div>
                </div>

                {#if expandedTrials.has(t.id)}
                  <dl class="trial-settings">
                    {#each trialSummary(t) as s (s.label)}
                      <div class="trial-setting">
                        <dt>{s.label}</dt>
                        <dd>{s.value}</dd>
                      </div>
                    {/each}
                  </dl>
                  {#if !isDraft}
                    <p class="trial-settings-note muted">
                      Read-only — settings are locked once the experiment has run.
                    </p>
                  {/if}
                {/if}

                {#if showBar}
                  <div
                    class="trial-progress"
                    role="progressbar"
                    aria-valuemin="0"
                    aria-valuemax="100"
                    aria-valuenow={pct}
                    aria-label={`${t.name} progress`}
                  >
                    <div class="trial-progress-fill" style={`width: ${pct}%`}></div>
                  </div>
                {/if}
              </li>
            {/each}
          </ul>

          {#if isEditable}
          <div class="trial-form">
            <button
              type="button"
              class="add-variant-toggle"
              aria-expanded={addVariantOpen}
              disabled={atVariantLimit && !editingTrialId && !addVariantOpen}
              onclick={() => (addVariantOpen ? cancelEditTrial() : (addVariantOpen = true))}
            >
              <span class="trace-caret" class:open={addVariantOpen}>▸</span>
              <span class="trace-caret-text">
                {editingTrialId ? `Editing variant: ${trialName}` : 'Add variant'}
              </span>
            </button>
            {#if atVariantLimit && !editingTrialId && !addVariantOpen}
              <p class="variant-limit-note muted">
                Variant limit reached ({MAX_VARIANTS}). Delete a variant to add another.
              </p>
            {/if}
            {#if addVariantOpen}
            <label class="full">Name<input placeholder="e.g. top_k=12 + rerank" bind:value={trialName} /></label>

            <!-- Row 1: RAG · Graph. Every retriever section is always
                 rendered; one not wired into the workspace shows disabled
                 fields (with a "not configured" tag) rather than hiding. -->
            <div class="cfg-row">
              <div class="cfg-group" class:disabled-group={!ragActive}>
                <p class="cfg-group-title">
                  RAG retrieval{#if !ragActive}<span class="not-configured">not configured</span>{/if}
                </p>
                <div class="cfg-grid">
                  <label>top_k<input type="number" min="1" disabled={!ragActive} bind:value={cfgTopK} /></label>
                  <label>method
                    <select disabled={!ragActive} bind:value={cfgMethod}>
                      <option value="vector">vector</option>
                      <option value="bm25">bm25</option>
                      <option value="hybrid">hybrid</option>
                    </select>
                  </label>
                  <label>rerank_top_n<input type="number" min="0" disabled={!ragActive} bind:value={cfgRerankTopN} /></label>
                  <label>query_expansion<input type="number" min="0" disabled={!ragActive} bind:value={cfgExpansion} /></label>
                  <label class="check">query_rewrite<input type="checkbox" disabled={!ragActive} bind:checked={cfgRewrite} /></label>
                  <label class="check">HyDE<input type="checkbox" disabled={!ragActive} bind:checked={cfgHyde} /></label>
                  <label>min_similarity<input
                    type="number"
                    min="0"
                    max="1"
                    step="0.01"
                    disabled={!ragActive}
                    value={cfgMinSimilarity}
                    oninput={(e) => {
                      const v = Number((e.currentTarget as HTMLInputElement).value);
                      cfgMinSimilarity = Number.isFinite(v) ? Math.min(Math.max(v, 0), 1) : 0;
                    }}
                  /></label>
                </div>
              </div>

              <div class="cfg-group" class:disabled-group={!graphActive}>
                <p class="cfg-group-title">
                  Graph retrieval{#if !graphActive}<span class="not-configured">not configured</span>{/if}
                </p>
                <div class="cfg-grid">
                  <label>lookup_limit<input type="number" min="1" disabled={!graphActive} bind:value={cfgGraphLookupLimit} /></label>
                  <label>docs_limit<input type="number" min="1" disabled={!graphActive} bind:value={cfgGraphDocsLimit} /></label>
                  <label>max_names<input type="number" min="1" disabled={!graphActive} bind:value={cfgGraphMaxNames} /></label>
                </div>
              </div>
            </div>

            <!-- Row 2: Tabular retrieval (25%) · Prompt overrides (75%). -->
            <div class="cfg-row split-25-75">
              <div class="cfg-group" class:disabled-group={!tabularActive}>
                <p class="cfg-group-title">
                  Tabular retrieval{#if !tabularActive}<span class="not-configured">not configured</span>{/if}
                </p>
                <div class="cfg-grid">
                  <label>max_attempts<input type="number" min="1" disabled={!tabularActive} bind:value={cfgTabularMaxAttempts} /></label>
                </div>
              </div>

              <!-- Prompt overrides (expanders) -->
              <div class="cfg-group">
                <p class="cfg-group-title">Prompt overrides</p>

                <div class="expander">
                  <label class="expander-head">
                    <input type="checkbox" checked={ovSystemPrompt !== null} onchange={toggleSystemOverride} />
                    <span>Override system prompt</span>
                  </label>
                  {#if ovSystemPrompt !== null}
                    <textarea class="ov-textarea" rows="4" bind:value={ovSystemPrompt}></textarea>
                  {/if}
                </div>

                <div class="expander">
                  <label class="expander-head">
                    <input type="checkbox" checked={ovPreamble !== null} onchange={togglePreambleOverride} />
                    <span>Override preamble</span>
                  </label>
                  {#if ovPreamble !== null}
                    <textarea class="ov-textarea" rows="4" bind:value={ovPreamble}></textarea>
                  {/if}
                </div>

                <div class="expander">
                  <label class="expander-head">
                    <input type="checkbox" checked={ovClassifierPrompt !== null} onchange={toggleClassifierOverride} />
                    <span>Override router prompt</span>
                  </label>
                  {#if ovClassifierPrompt !== null}
                    <textarea class="ov-textarea" rows="4" bind:value={ovClassifierPrompt}></textarea>
                  {/if}
                </div>
              </div>
            </div>

            <!-- Row 3: Agent · (Skills + Ingestion, stacked vertically). -->
            <div class="cfg-row">
              <div class="cfg-group">
                <p class="cfg-group-title">Agent</p>
                <div class="cfg-grid">
                  {#if (wsCtx?.llm_providers.length ?? 0) > 0}
                    <label class="full-span">LLM provider
                      <select
                        value={cfgLlmProviderId ?? ''}
                        onchange={(e) => {
                          const v = (e.currentTarget as HTMLSelectElement).value;
                          cfgLlmProviderId = v === '' ? null : v;
                        }}
                      >
                        <option value="">
                          Workspace default{#if wsCtx?.llm_providers.find((p) => p.is_default)}
                            ({wsCtx?.llm_providers.find((p) => p.is_default)?.name}){/if}
                        </option>
                        {#each wsCtx?.llm_providers ?? [] as p (p.id)}
                          <option value={p.id}>{p.name} · {p.provider}</option>
                        {/each}
                      </select>
                    </label>
                  {/if}
                  <label>agent_max_iters<input type="number" min="1" bind:value={cfgMaxIters} /></label>
                  <label>temperature<input
                    type="number"
                    min="0"
                    max="2"
                    step="0.1"
                    placeholder="default"
                    value={cfgTemperature ?? ''}
                    oninput={(e) => {
                      const raw = (e.currentTarget as HTMLInputElement).value;
                      const v = Number(raw);
                      cfgTemperature =
                        raw.trim() === '' || !Number.isFinite(v) ? null : Math.min(Math.max(v, 0), 2);
                    }}
                  /></label>
                  <label>top_p<input
                    type="number"
                    min="0"
                    max="1"
                    step="0.05"
                    placeholder="default"
                    value={cfgTopP ?? ''}
                    oninput={(e) => {
                      const raw = (e.currentTarget as HTMLInputElement).value;
                      const v = Number(raw);
                      cfgTopP =
                        raw.trim() === '' || !Number.isFinite(v) ? null : Math.min(Math.max(v, 0), 1);
                    }}
                  /></label>
                  <label>random_seed<input
                    type="number"
                    step="1"
                    placeholder="default"
                    value={cfgSeed ?? ''}
                    oninput={(e) => {
                      const raw = (e.currentTarget as HTMLInputElement).value;
                      const v = Number(raw);
                      cfgSeed = raw.trim() === '' || !Number.isFinite(v) ? null : Math.trunc(v);
                    }}
                  /></label>
                  <label>max_tokens<input
                    type="number"
                    min="1"
                    step="1"
                    placeholder="default"
                    value={cfgMaxTokens ?? ''}
                    oninput={(e) => {
                      const raw = (e.currentTarget as HTMLInputElement).value;
                      const v = Number(raw);
                      cfgMaxTokens =
                        raw.trim() === '' || !Number.isFinite(v)
                          ? null
                          : Math.max(Math.trunc(v), 1);
                    }}
                  /></label>
                </div>
              </div>

              <!-- Right column: Skills over Ingestion (re-chunk), stacked. -->
              <div class="cfg-col-stack">
                {#if (wsCtx?.skills.length ?? 0) > 0}
                  <div class="cfg-group">
                    <p class="cfg-group-title">Skills</p>
                    <label class="expander-head">
                      <input
                        type="checkbox"
                        checked={ovSkillsEnabled !== null}
                        onchange={toggleSkillsOverride}
                      />
                      <span>Override which skills are enabled</span>
                    </label>
                    {#if ovSkillsEnabled !== null}
                      <div class="skill-checks">
                        {#each wsCtx?.skills ?? [] as skill (skill.id)}
                          <label class="skill-check">
                            <input
                              type="checkbox"
                              checked={ovSkillsEnabled[skill.id] ?? false}
                              onchange={(e) => {
                                ovSkillsEnabled = {
                                  ...ovSkillsEnabled,
                                  [skill.id]: (e.currentTarget as HTMLInputElement).checked
                                };
                              }}
                            />
                            <span>{skill.name} <em class="skill-id">{skill.identifier}</em></span>
                          </label>
                        {/each}
                      </div>
                    {/if}
                  </div>
                {/if}

                <!-- Ingestion variants (#2): re-chunk a bounded doc subset into
                     a scratch collection. Heavy — re-embeds documents per trial. -->
                {#if (wsCtx?.rag_data_sources.length ?? 0) > 0}
                  <div class="cfg-group">
                    <p class="cfg-group-title">Ingestion (re-chunk · scratch re-ingest)</p>
                    <p class="cfg-note">
                      Re-ingests up to 25 documents per source into a temporary
                      collection with a different chunker, then runs this trial
                      against it. The live index is untouched.
                    </p>
                    {#each wsCtx?.rag_data_sources ?? [] as ds (ds.data_source_id)}
                      <div class="expander">
                        <label class="expander-head">
                          <input
                            type="checkbox"
                            checked={!!ovIngestion[ds.data_source_id]}
                            onchange={() => toggleIngestion(ds)}
                          />
                          <span>Re-ingest <strong>{ds.name}</strong></span>
                        </label>
                        {#if ovIngestion[ds.data_source_id]}
                          <div class="cfg-grid">
                            <label>strategy
                              <select bind:value={ovIngestion[ds.data_source_id].strategy}>
                                <option value="character">character</option>
                                <option value="token">token</option>
                                <option value="semantic">semantic</option>
                              </select>
                            </label>
                            <label>size<input type="number" min="1" bind:value={ovIngestion[ds.data_source_id].size} /></label>
                            <label>overlap<input type="number" min="0" bind:value={ovIngestion[ds.data_source_id].overlap} /></label>
                          </div>
                        {/if}
                      </div>
                    {/each}
                  </div>
                {/if}
              </div>
            </div>

            <div class="trial-form-actions">
              <button class="row-action" disabled={busy || !trialName.trim()} onclick={saveTrial}>
                {editingTrialId ? 'Save changes' : 'Save variant'}
              </button>
              {#if editingTrialId}
                <button class="row-action ghost" disabled={busy} onclick={cancelEditTrial}>Cancel</button>
              {/if}
            </div>
            {/if}
          </div>
          {/if}
        </div>

        <!-- Comparison matrix -->
        {#if results && (results.trials?.length ?? 0) > 0}
          {@const trials = results.trials ?? []}
          {@const bestComposite = bestTrialId(trials, 'composite_score', true)}
          {@const bestFaith = bestTrialId(trials, 'avg_faithfulness', true)}
          {@const bestRel = bestTrialId(trials, 'avg_relevance', true)}
          {@const bestCorr = bestTrialId(trials, 'avg_correctness', true)}
          {@const bestTok = bestTrialId(trials, 'avg_tokens_in', false)}
          {@const bestLat = bestTrialId(trials, 'avg_elapsed_ms', false)}
          {@const bestTurns = bestTrialId(trials, 'avg_iterations', false)}
          {@const bestEff = bestTrialId(trials, 'efficiency_score', true)}
          {@const bestTraj = bestTrialId(trials, 'trajectory_score', true)}
          <div class="card stack-3 section-card comparison-section">
            <div class="results-head">
              <h3>Comparison</h3>
              <div class="results-actions">
                <button
                  class="row-action icon-action"
                  type="button"
                  onclick={exportResults}
                  title="Export questions + results to Excel"
                  aria-label="Export questions and results to Excel"
                >
                  <svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true">
                    <path
                      fill="currentColor"
                      d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8l-6-6Zm0 2 4 4h-4V4ZM9.4 18l1.85-2.85L9.5 12.3h1.55l1 1.7 1-1.7h1.5l-1.72 2.85L14.55 18H13l-1.05-1.8L10.9 18H9.4Z"
                    />
                  </svg>
                  Excel
                </button>
                {#if selected.status === 'actualized'}
                  <button class="row-action" disabled={busy} onclick={restoreBaseConfig}>
                    Restore base config
                  </button>
                {/if}
                <button
                  class="primary-button accent"
                  disabled={busy || !selected.champion_trial_id || selected.status === 'actualized'}
                  onclick={openActualize}
                >
                  {selected.status === 'actualized' ? 'Deployed' : 'Deploy champion'}
                </button>
              </div>
            </div>
            <div class="table-wrap">
              <table class="cmp-table">
                <thead>
                  <tr>
                    <th>Champion</th>
                    <th>Trial</th>
                    <th>Composite</th>
                    <th>Faithful.</th>
                    <th>Relevance</th>
                    <th>Correct.</th>
                    <th>Tokens in</th>
                    <th>Latency ms</th>
                    <th>Tool calls</th>
                    <th>Tool traj.</th>
                    <th>Turns</th>
                    <th>Efficiency</th>
                  </tr>
                </thead>
                <tbody>
                  {#each [...trials].sort((a, b) => (b.metrics.composite_score ?? -1) - (a.metrics.composite_score ?? -1)) as t (t.id)}
                    <tr class:baseline-row={t.is_baseline} class:champion-row={selected.champion_trial_id === t.id}>
                      <td>
                        <input
                          type="radio"
                          name="champion"
                          checked={selected.champion_trial_id === t.id}
                          onchange={() => pickChampion(t.id)}
                          aria-label={`Pick ${t.name} as champion`}
                        />
                      </td>
                      <td><strong>{t.name}</strong>{#if t.is_baseline}<span class="chip">base</span>{/if}</td>
                      <td class:best={bestComposite === t.id}>{fmt(t.metrics.composite_score)}</td>
                      <td class:best={bestFaith === t.id}>{fmt(t.metrics.avg_faithfulness)}</td>
                      <td class:best={bestRel === t.id}>{fmt(t.metrics.avg_relevance)}</td>
                      <td class:best={bestCorr === t.id}>{fmt(t.metrics.avg_correctness)}</td>
                      <td class:best={bestTok === t.id}>{fmtInt(t.metrics.avg_tokens_in)}</td>
                      <td class:best={bestLat === t.id}>{fmtInt(t.metrics.avg_elapsed_ms)}</td>
                      <td>{fmt(t.metrics.avg_tool_calls, 1)}</td>
                      <td class:best={bestTraj === t.id}>{fmt(t.metrics.trajectory_score)}</td>
                      <td class:best={bestTurns === t.id}>{fmt(t.metrics.avg_iterations, 1)}</td>
                      <td class:best={bestEff === t.id}>{fmt(t.metrics.efficiency_score)}</td>
                    </tr>
                  {/each}
                </tbody>
              </table>
            </div>
          </div>
        {/if}
      {/if}
    </section>
  </div>
</ConsoleShell>

{#if actualizeOpen && selected}
  <div
    class="modal-backdrop"
    role="presentation"
    onclick={() => (actualizeOpen = false)}
    onkeydown={(e) => {
      if (e.key === 'Escape') actualizeOpen = false;
    }}
  >
    <div
      class="modal"
      role="dialog"
      tabindex="-1"
      aria-modal="true"
      aria-label="Deploychampion"
      onclick={(e) => e.stopPropagation()}
      onkeydown={(e) => e.stopPropagation()}
    >
      <header class="modal-header">
        <h2>Deploy champion</h2>
        <button class="modal-close" type="button" aria-label="Close" onclick={() => (actualizeOpen = false)}>×</button>
      </header>
      <div class="modal-body stack-3">
        <p>
          Apply <strong>{championTrial?.name ?? 'champion'}</strong> onto the live
          workspace. The workspace's current configuration is overwritten —
          “Restore base config” can undo the configuration change.
        </p>

        {#if championReingest.length > 0}
          <div class="stack-2">
            <p class="cfg-group-title">Champion re-ingestion overrides</p>
            <ul class="reingest-list">
              {#each championReingest as r (r.name)}
                <li><strong>{r.name}</strong> — {r.strategy} · size {r.size} · overlap {r.overlap}</li>
              {/each}
            </ul>
          </div>

          <label class="choice">
            <input
              type="radio"
              name="actualize-mode"
              checked={!actualizeReingest}
              onchange={() => (actualizeReingest = false)}
            />
            <span>
              <strong>Apply the new ingestion config only.</strong>
              The pipeline's chunker settings are updated; the currently indexed
              data stays as-is until the next ingestion run.
            </span>
          </label>
          <label class="choice">
            <input
              type="radio"
              name="actualize-mode"
              checked={actualizeReingest}
              onchange={() => (actualizeReingest = true)}
            />
            <span>
              <strong>Apply the config and re-ingest the data now.</strong>
              Rebuilds the index for the sources above with the new chunker.
            </span>
          </label>

          {#if actualizeReingest}
            <div class="warning-banner" role="alert">
              <strong>Warning:</strong> all currently ingested RAG / graph data of
              <strong>{championReingest.map((r) => r.name).join(', ')}</strong> will be
              deleted and rebuilt with the new chunker. This cannot be undone —
              “Restore base config” restores the configuration, not the data.
            </div>
          {/if}
        {/if}
      </div>
      <footer class="modal-footer">
        <button class="row-action ghost" type="button" disabled={busy} onclick={() => (actualizeOpen = false)}>
          Cancel
        </button>
        <button
          class={actualizeReingest ? 'danger-button' : 'primary-button accent'}
          type="button"
          disabled={busy}
          onclick={confirmActualize}
        >
          {busy ? 'Working…' : actualizeReingest ? 'Deploy + re-ingest data' : 'Deploy champion'}
        </button>
      </footer>
    </div>
  </div>
{/if}

{#if importOpen && selected}
  <div
    class="modal-backdrop"
    role="presentation"
    onclick={() => (importOpen = false)}
    onkeydown={(e) => {
      if (e.key === 'Escape') importOpen = false;
    }}
  >
    <div
      class="modal"
      role="dialog"
      tabindex="-1"
      aria-modal="true"
      aria-label="Upload ground truth sheet"
      onclick={(e) => e.stopPropagation()}
      onkeydown={(e) => e.stopPropagation()}
    >
      <header class="modal-header">
        <h2>Upload ground truth sheet</h2>
        <button class="modal-close" type="button" aria-label="Close" onclick={() => (importOpen = false)}>×</button>
      </header>
      <div class="modal-body stack-3">
        <p>
          Import eval questions from an Excel sheet. <strong>Column A</strong> is
          the question and <strong>Column B</strong> is the expected answer
          (optional). Rows are appended to the existing questions.
        </p>

        <label class="import-file">
          <span class="muted">Excel file (.xlsx)</span>
          <input
            type="file"
            accept=".xlsx"
            onchange={(e) => {
              const files = (e.currentTarget as HTMLInputElement).files;
              importFile = files && files.length > 0 ? files[0] : null;
            }}
          />
        </label>

        <label class="choice">
          <input type="checkbox" bind:checked={importSkipFirstRow} />
          <span>Skip 1st row (header row)</span>
        </label>

        {#if importError}
          <div class="warning-banner" role="alert">{importError}</div>
        {/if}
      </div>
      <footer class="modal-footer">
        <button class="row-action ghost" type="button" disabled={importBusy} onclick={() => (importOpen = false)}>
          Cancel
        </button>
        <button
          class="primary-button accent"
          type="button"
          disabled={importBusy || !importFile}
          onclick={confirmImport}
        >
          {importBusy ? 'Importing…' : 'Import questions'}
        </button>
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
    margin-bottom: var(--space-6);
  }
  .page-header-text {
    min-width: 0;
  }
  .page-lead {
    margin: 0;
    font-size: 15px;
  }
  .workspace-picker {
    display: grid;
    gap: 4px;
    font-size: 12px;
  }
  .workspace-picker select {
    min-width: 200px;
    padding: 8px 10px;
    border: 1px solid var(--color-border);
    border-radius: var(--radius-md);
    background: var(--color-surface);
    color: var(--color-text-primary);
    font: inherit;
    font-size: 13px;
    cursor: pointer;
  }
  .banner.error {
    margin-bottom: var(--space-4);
    padding: var(--space-3) var(--space-4);
    border-radius: var(--radius-md);
    background: color-mix(in srgb, var(--color-danger) 10%, var(--color-surface));
    color: var(--color-danger);
    font-weight: 500;
  }
  .layout {
    display: grid;
    grid-template-columns: 280px minmax(0, 1fr);
    gap: var(--space-4);
    align-items: start;
  }
  .card {
    padding: var(--space-4);
  }
  .list-pane {
    position: sticky;
    top: var(--space-4);
  }
  .list-pane .pane-head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding-bottom: var(--space-2);
    border-bottom: 1px solid var(--color-border);
  }
  .pane-head h2,
  .detail-head h2 {
    margin: 0;
    font-size: 16px;
  }
  .exp-list {
    list-style: none;
    margin: var(--space-3) 0;
    padding: 0;
    display: grid;
    gap: 6px;
    /* Scroll once the list grows past ~10 rows (each ~38px + 6px gap). */
    max-height: 440px;
    overflow-y: auto;
  }
  .locked-note {
    font-size: 13px;
  }

  .exp-row {
    display: flex;
    align-items: stretch;
    gap: 4px;
    border: 1px solid var(--color-border);
    border-radius: var(--radius-md);
    background: var(--color-surface);
    overflow: hidden;
    transition: border-color 0.15s ease, background 0.15s ease, transform 0.15s ease;
  }
  .exp-row:hover {
    border-color: color-mix(in srgb, var(--color-accent) 40%, var(--color-border));
  }
  .exp-row.active {
    border-color: var(--color-accent);
    background: color-mix(in srgb, var(--color-accent) 8%, var(--color-surface));
  }
  .exp-item {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: var(--space-2);
    flex: 1;
    min-width: 0;
    padding: 8px 10px;
    border: none;
    background: transparent;
    /* Buttons don't inherit color — without this the UA's black button
       text is invisible on the dark theme's surfaces. */
    color: var(--color-text-primary);
    cursor: pointer;
    font: inherit;
    text-align: left;
  }
  .exp-delete {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 34px;
    flex-shrink: 0;
    border: none;
    border-left: 1px solid var(--color-border);
    background: transparent;
    color: var(--color-text-secondary);
    cursor: pointer;
  }
  .exp-delete:hover:not(:disabled) {
    background: color-mix(in srgb, var(--color-danger) 12%, var(--color-surface));
    color: var(--color-danger);
  }
  .exp-delete:disabled {
    opacity: 0.4;
    cursor: not-allowed;
  }
  .exp-name {
    font-weight: 600;
    font-size: 13px;
  }
  .create-form {
    margin-top: var(--space-3);
    padding-top: var(--space-3);
    border-top: 1px solid var(--color-border);
  }
  .create-form h3 {
    margin: 0;
    font-size: 13px;
  }
  .add-variant-toggle {
    display: inline-flex;
    align-items: center;
    gap: 8px;
    width: fit-content;
    padding: 8px 14px;
    background: var(--color-surface);
    border: 1px solid var(--color-border);
    border-radius: var(--radius-md);
    cursor: pointer;
    color: var(--color-accent);
    font: inherit;
    font-weight: 600;
  }
  .add-variant-toggle:hover:not(:disabled) {
    background: var(--color-surface-hover);
  }
  .add-variant-toggle:disabled {
    opacity: 0.5;
    cursor: not-allowed;
  }
  .variant-limit-note {
    margin: 6px 0 0;
    font-size: 12px;
  }
  input,
  select {
    padding: 8px 10px;
    border: 1px solid var(--color-border);
    border-radius: var(--radius-md);
    background: var(--color-surface);
    /* Form controls don't inherit color; without this, dark mode gets the
       UA's black text on a dark field. */
    color: var(--color-text-primary);
    font: inherit;
    width: 100%;
  }

  input::placeholder {
    color: var(--color-text-secondary);
  }
  .detail-pane {
    display: grid;
    gap: var(--space-4);
    align-content: start;
  }
  .detail-head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: var(--space-4);
  }
  .detail-actions {
    display: inline-flex;
    align-items: center;
    gap: var(--space-3);
  }
  h3 {
    margin: 0;
    font-size: 14px;
  }
  .q-list,
  .trial-list {
    list-style: none;
    margin: 0;
    padding: 0;
    display: grid;
    gap: 6px;
  }
  .q-item,
  .trial-item {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: var(--space-2);
    padding: 8px 10px;
    border: 1px solid var(--color-border);
    border-radius: var(--radius-md);
    background: var(--color-surface);
  }
  .trial-item {
    /* Stack the meta row + (optional) progress bar vertically. */
    display: block;
  }
  .trial-row {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: var(--space-2);
  }
  .q-text {
    display: grid;
    gap: 2px;
  }
  .q-ref {
    font-size: 12px;
  }
  .trial-meta {
    display: inline-flex;
    align-items: center;
    gap: var(--space-2);
    flex-wrap: wrap;
    min-width: 0;
  }
  .trial-toggle {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    background: none;
    border: none;
    padding: 0;
    cursor: pointer;
    color: inherit;
    font: inherit;
    min-width: 0;
  }
  .trial-actions {
    display: inline-flex;
    align-items: center;
    gap: var(--space-2);
    flex: none;
  }
  .link-edit {
    background: none;
    border: none;
    padding: 0;
    cursor: pointer;
    font-size: 12px;
    color: var(--color-accent);
    text-decoration: underline;
  }
  .trial-settings {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(160px, 1fr));
    gap: 6px 16px;
    margin: 8px 0 0;
    padding: 8px 0 0;
    border-top: 1px dashed var(--color-border);
  }
  .trial-setting {
    display: flex;
    justify-content: space-between;
    gap: 10px;
    font-size: 12px;
    min-width: 0;
  }
  .trial-setting dt {
    color: var(--color-text-secondary);
  }
  .trial-setting dd {
    margin: 0;
    font-weight: 600;
    color: var(--color-text-primary);
    overflow-wrap: anywhere;
  }
  .trial-settings-note {
    margin: 6px 0 0;
    font-size: 11px;
  }
  .trial-form-actions {
    display: flex;
    gap: var(--space-2);
    align-items: center;
  }
  .row-action.ghost {
    background: none;
    border: 1px solid var(--color-border);
    color: var(--color-text-secondary);
  }
  /* Per-trial progress bar shown while the experiment runs. */
  .trial-progress {
    margin-top: 8px;
    height: 6px;
    border-radius: 999px;
    background: var(--color-accent-soft);
    overflow: hidden;
  }
  .trial-progress-fill {
    height: 100%;
    border-radius: 999px;
    background: var(--color-accent);
    transition: width 0.3s ease;
  }
  .inline-form {
    display: grid;
    grid-template-columns: minmax(0, 1fr) minmax(0, 1fr) auto auto;
    gap: var(--space-2);
  }
  .excel-button {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    padding: 0 10px;
    border: 1px solid var(--color-border);
    border-radius: var(--radius-md);
    background: var(--color-surface);
    color: var(--color-text-secondary);
    cursor: pointer;
  }
  .excel-button:hover:not(:disabled) {
    background: var(--color-surface-hover);
  }
  .excel-button:disabled {
    opacity: 0.5;
    cursor: not-allowed;
  }
  .trial-form {
    border-top: 1px solid var(--color-border);
    padding-top: var(--space-3);
    display: grid;
    gap: var(--space-3);
  }
  .cfg-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(120px, 1fr));
    gap: var(--space-2);
  }
  .cfg-grid label {
    display: grid;
    gap: 4px;
    font-size: 12px;
    color: var(--color-text-secondary);
  }
  .cfg-grid label.check {
    align-content: end;
    grid-auto-flow: column;
    justify-content: start;
    align-items: center;
    gap: 8px;
  }
  .cfg-grid label.full-span {
    grid-column: 1 / -1;
  }
  .cfg-grid label.check input {
    width: auto;
  }
  .trial-form > label.full {
    display: grid;
    gap: 4px;
    font-size: 12px;
    color: var(--color-text-secondary);
  }
  /* Pairs two .cfg-group blocks side by side; collapses to one column when
     the pane is narrow. Each child stretches to equal height. */
  .cfg-row {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: var(--space-3);
    align-items: stretch;
  }
  .cfg-row > .cfg-group {
    margin: 0;
  }
  /* Tabular (25%) + Prompt overrides (75%). */
  .cfg-row.split-25-75 {
    grid-template-columns: 1fr 3fr;
  }
  @media (max-width: 720px) {
    .cfg-row,
    .cfg-row.split-25-75 {
      grid-template-columns: 1fr;
    }
  }
  /* Right column of row 3: Skills stacked over Ingestion. */
  .cfg-col-stack {
    display: grid;
    gap: var(--space-3);
    align-content: start;
  }
  /* A retriever section that isn't wired into the workspace: fields stay
     visible for shape but are dimmed and disabled. */
  .cfg-group.disabled-group {
    opacity: 0.6;
  }
  .not-configured {
    margin-left: 8px;
    padding: 1px 6px;
    border: 1px solid var(--color-border);
    border-radius: var(--radius-sm);
    font-size: 9px;
    font-weight: 600;
    letter-spacing: 0.04em;
    text-transform: uppercase;
    color: var(--color-text-secondary);
    background: var(--color-surface);
  }
  .cfg-group {
    border: 1px solid var(--color-border);
    border-radius: var(--radius-md);
    padding: 12px 14px;
    display: grid;
    gap: 10px;
    align-content: start;
    background: var(--color-surface-alt);
  }
  .cfg-group-title {
    margin: 0;
    font-size: 11px;
    font-weight: 600;
    letter-spacing: 0.06em;
    text-transform: uppercase;
    color: var(--color-text-secondary);
  }
  .cfg-note {
    margin: 0;
    font-size: 12px;
    color: var(--color-text-secondary);
    line-height: 1.5;
  }

  /* ── per-question answers (shown inline under each eval question) ── */
  .q-item-wrap {
    display: grid;
    gap: 4px;
  }
  .answers-toggle {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    width: fit-content;
    padding: 2px 0 2px 4px;
    background: transparent;
    border: none;
    cursor: pointer;
    font: inherit;
    font-size: 12px;
    color: var(--color-text-secondary);
  }
  .answers-toggle:hover {
    color: var(--color-text-primary);
  }
  .trace-caret {
    display: inline-block;
    font-size: 16px;
    transition: transform 0.15s ease;
    color: var(--color-accent);
  }
  .trace-caret-text {
    font-size: 13px;
    font-weight: 600;
    color: var(--color-accent);
  }
  .trace-caret.open {
    transform: rotate(90deg);
  }
  .answers-list {
    display: grid;
    gap: 12px;
    margin-top: 10px;
    padding-left: 18px;
    /* Allow grid children to shrink below their content width so long answers
       wrap instead of forcing horizontal overflow. */
    min-width: 0;
  }
  .answer-item {
    border-left: 2px solid color-mix(in srgb, var(--color-accent) 50%, var(--color-border));
    padding-left: 12px;
    min-width: 0;
  }
  .answer-q {
    margin: 0 0 4px;
    font-size: 13px;
    font-weight: 600;
    color: var(--color-text-primary);
  }
  .answer-a {
    margin: 0;
    font-size: 13px;
    line-height: 1.55;
    color: var(--color-text-primary);
    /* Preserve the answer's own line breaks but wrap long lines; break very
       long unbroken tokens (URLs, ids) rather than overflow. */
    white-space: pre-wrap;
    overflow-wrap: anywhere;
    min-width: 0;
  }
  .answer-err {
    margin: 0;
    font-size: 13px;
    color: var(--color-danger);
  }
  .answer-meta {
    display: flex;
    flex-wrap: wrap;
    gap: 10px;
    margin-top: 6px;
    font-size: 11px;
    color: var(--color-text-secondary);
  }
  .answer-rationale {
    flex: 1;
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .expander {
    display: grid;
    gap: 6px;
  }
  .expander-head {
    display: inline-flex;
    align-items: center;
    gap: 8px;
    font-size: 13px;
    color: var(--color-text-primary);
    cursor: pointer;
  }
  .expander-head input {
    width: auto;
  }
  .ov-textarea {
    width: 100%;
    padding: 8px 10px;
    border: 1px solid var(--color-border);
    border-radius: var(--radius-md);
    background: var(--color-surface);
    color: var(--color-text-primary);
    font: inherit;
    font-size: 13px;
    line-height: 1.5;
    resize: vertical;
  }
  .skill-checks {
    display: grid;
    gap: 6px;
    padding-left: 4px;
  }
  .skill-check {
    display: inline-flex;
    align-items: center;
    gap: 8px;
    font-size: 13px;
    cursor: pointer;
  }
  .skill-check input {
    width: auto;
  }
  .skill-id {
    font-size: 11px;
    color: var(--color-text-secondary);
    font-style: normal;
    padding: 1px 6px;
    background: var(--color-surface-alt);
    border-radius: 4px;
  }
  .row-action {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    padding: 8px 14px;
    border: 1px solid var(--color-border);
    border-radius: var(--radius-md);
    background: var(--color-surface);
    color: var(--color-accent);
    font: inherit;
    font-weight: 600;
    cursor: pointer;
    text-decoration: none;
  }
  .row-action:hover {
    background: var(--color-surface-hover);
  }
  .icon-action {
    gap: 6px;
    color: #1d6f42; /* Excel green */
  }
  .icon-action svg {
    flex: none;
  }
  .primary-button.accent:hover:not(:disabled) {
    background: color-mix(in srgb, var(--color-accent) 88%, var(--color-text-primary));
    border-color: color-mix(in srgb, var(--color-accent) 88%, var(--color-text-primary));
  }
  .link-danger {
    border: none;
    background: transparent;
    color: var(--color-danger);
    font-size: 18px;
    line-height: 1;
    cursor: pointer;
  }
  .chip {
    display: inline-flex;
    padding: 2px 8px;
    border-radius: var(--radius-pill);
    background: var(--color-accent-soft);
    color: color-mix(in srgb, var(--color-accent) 80%, var(--color-text-primary));
    font-size: 11px;
    font-weight: 600;
  }
  .status-pill {
    display: inline-flex;
    padding: 3px 10px;
    border-radius: var(--radius-pill);
    font-size: 11px;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.04em;
    background: color-mix(in srgb, var(--color-text-secondary) 12%, var(--color-surface));
    color: var(--color-text-secondary);
  }
  .status-running {
    background: color-mix(in srgb, var(--color-warning) 14%, var(--color-surface));
    border: 1px solid color-mix(in srgb, var(--color-warning) 40%, var(--color-border));
    color: var(--color-warning);
  }
  .status-completed,
  .status-scored,
  .status-actualized {
    background: color-mix(in srgb, var(--color-success) 14%, var(--color-surface));
    border: 1px solid color-mix(in srgb, var(--color-success) 40%, var(--color-border));
    color: var(--color-success);
  }
  .status-failed {
    background: color-mix(in srgb, var(--color-danger) 14%, var(--color-surface));
    border: 1px solid color-mix(in srgb, var(--color-danger) 40%, var(--color-border));
    color: var(--color-danger);
  }
  .results-head,
  .results-actions {
    display: flex;
    align-items: center;
    gap: var(--space-3);
  }
  .results-head {
    justify-content: space-between;
  }
  .table-wrap {
    overflow-x: auto;
  }
  .cmp-table {
    width: 100%;
    border-collapse: collapse;
    font-size: 13px;
  }
  .cmp-table th,
  .cmp-table td {
    padding: 8px 10px;
    text-align: left;
    border-bottom: 1px solid var(--color-border);
    white-space: nowrap;
  }
  .cmp-table thead th {
    font-size: var(--text-caption-size);
    text-transform: uppercase;
    letter-spacing: 0.05em;
    color: var(--color-text-secondary);
    background: var(--color-surface-alt);
  }
  .baseline-row {
    background: var(--color-surface-alt);
  }
  .champion-row {
    outline: 2px solid var(--color-accent);
    outline-offset: -2px;
    background: color-mix(in srgb, var(--color-accent) 8%, var(--color-surface));
  }
  td.best {
    font-weight: 700;
    color: var(--color-success);
  }
  .empty,
  .empty-card {
    padding: var(--space-6);
    text-align: center;
  }
  .empty-card {
    border: 1px dashed var(--color-border);
    border-radius: var(--radius-md);
    background: var(--color-surface);
  }
  /* ── actualize modal (mirrors the observability run-detail modal) ── */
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
    width: min(560px, 100%);
    max-height: 80vh;
    overflow: hidden;
    display: flex;
    flex-direction: column;
  }
  .modal-header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: var(--space-3) var(--space-4);
    border-bottom: 1px solid var(--color-border);
  }
  .modal-header h2 {
    margin: 0;
    font-size: 16px;
  }
  .modal-close {
    border: none;
    background: transparent;
    font-size: 22px;
    line-height: 1;
    cursor: pointer;
    color: var(--color-text-secondary);
    padding: 4px 10px;
    border-radius: var(--radius-sm);
  }
  .modal-close:hover {
    background: var(--color-surface-hover);
  }
  .modal-body {
    padding: var(--space-4);
    overflow-y: auto;
    font-size: 13px;
    line-height: 1.55;
  }
  .modal-body p {
    margin: 0;
  }
  .modal-footer {
    display: flex;
    justify-content: flex-end;
    gap: var(--space-2);
    padding: var(--space-3) var(--space-4);
    border-top: 1px solid var(--color-border);
  }
  .reingest-list {
    margin: 0;
    padding-left: 18px;
    display: grid;
    gap: 2px;
  }
  .import-file {
    display: grid;
    gap: 6px;
    font-size: 12px;
  }
  .import-file input[type='file'] {
    font: inherit;
    font-size: 13px;
  }
  .choice {
    display: flex;
    align-items: flex-start;
    gap: 8px;
    cursor: pointer;
  }
  .choice input {
    width: auto;
    margin-top: 2px;
    flex: none;
  }
  .warning-banner {
    padding: var(--space-3);
    border: 1px solid color-mix(in srgb, var(--color-danger) 45%, var(--color-border));
    border-radius: var(--radius-md);
    background: color-mix(in srgb, var(--color-danger) 10%, var(--color-surface));
    color: var(--color-danger);
  }
  .danger-button {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    min-height: 42px;
    padding: 0 16px;
    border-radius: var(--radius-md);
    border: 1px solid var(--color-danger);
    background: var(--color-danger);
    color: var(--color-text-inverse);
    font-weight: 600;
    cursor: pointer;
  }
  .danger-button:hover:not(:disabled) {
    background: color-mix(in srgb, var(--color-danger) 88%, var(--color-text-primary));
  }
  .danger-button:disabled {
    opacity: 0.6;
    cursor: not-allowed;
  }

  @media (max-width: 900px) {
    .page-header {
      grid-template-columns: 1fr;
      align-items: start;
    }
    .layout {
      grid-template-columns: 1fr;
    }
    .list-pane {
      position: static;
    }
  }
</style>
