<script lang="ts">
  import { untrack } from 'svelte';
  import ConsoleShell from '$lib/components/console/ConsoleShell.svelte';
  import Palette from '$lib/components/agentbuilder/Palette.svelte';
  import Canvas from '$lib/components/agentbuilder/Canvas.svelte';
  import {
    checkAgentCanvas,
    type CheckResult
  } from '$lib/components/agentbuilder/agentCheck';
  import AgentDrawer, {
    type AgentConfig
  } from '$lib/components/agentbuilder/AgentDrawer.svelte';
  import EnhancerDrawer, {
    type EnhancerConfig
  } from '$lib/components/agentbuilder/EnhancerDrawer.svelte';
  import RerankerModal, {
    type RerankerConfig
  } from '$lib/components/agentbuilder/RerankerModal.svelte';
  import RagRetrieverModal, {
    type RagRetrieverConfig
  } from '$lib/components/agentbuilder/RagRetrieverModal.svelte';
  import GraphRetrieverModal, {
    type GraphRetrieverConfig
  } from '$lib/components/agentbuilder/GraphRetrieverModal.svelte';
  import TabularRetrieverModal, {
    type TabularRetrieverConfig
  } from '$lib/components/agentbuilder/TabularRetrieverModal.svelte';
  import GuardrailModal, {
    type GuardrailConfig,
    type GuardrailDirection
  } from '$lib/components/agentbuilder/GuardrailModal.svelte';
  import AiProviderModal, {
    type GenerationConfig
  } from '$lib/components/agentbuilder/AiProviderModal.svelte';
  import PromptLibraryModal from '$lib/components/promptlibrary/PromptLibraryModal.svelte';
  import type {
    AgentSlot,
    BuilderEdge,
    BuilderLayout,
    BuilderNode,
    BuilderNodeType
  } from '$lib/types/builder';
  import type { PageData, ActionData } from './$types';

  let { data, form }: { data: PageData; form: ActionData } = $props();

  const role = $derived(data.role);
  const navitems = $derived(role?.navitems ?? []);
  const workspace = $derived(data.workspace);
  // Published state: after a publish/unpublish action the form result carries
  // the fresh published_at; otherwise fall back to the loaded workspace.
  const isPublished = $derived(
    form && 'published_at' in form
      ? form.published_at !== null
      : workspace.published_at !== null
  );
  const completionProviders = $derived(data.completionProviders);
  const allProviders = $derived(data.allProviders);
  const skills = $derived(data.skills);
  const dataSources = $derived(data.dataSources);
  const prompts = $derived(data.prompts);

  // --- Initial agent config drawn from workspace + workspace.config ----------
  function initialAgentConfig(): AgentConfig {
    const cfg = (workspace.config ?? {}) as Record<string, unknown>;
    const mlflowBlock =
      (cfg.mlflow as Record<string, unknown> | undefined) ?? {};
    return {
      name: workspace.name,
      slug: workspace.slug,
      description: workspace.description ?? '',
      query_router_enabled: Boolean(cfg.query_router_enabled),
      query_classifier_provider_id:
        (cfg.query_classifier_provider_id as string | undefined) ?? '',
      agent_http_timeout:
        typeof cfg.agent_http_timeout === 'number' ? cfg.agent_http_timeout : 60,
      agent_max_iters:
        typeof cfg.agent_max_iters === 'number' ? cfg.agent_max_iters : 8,
      agent_max_history_messages:
        typeof cfg.agent_max_history_messages === 'number'
          ? cfg.agent_max_history_messages
          : 0,
      mlflow_enabled: Boolean(mlflowBlock.enabled),
      api_access: Boolean(cfg.api_access)
    };
  }

  /** Read the nested retrieval.rag block (if present) plus any legacy flat
   *  `retrieval_*` keys for backwards compatibility. Nested wins. */
  function readRagBlock(): Record<string, unknown> {
    const cfg = (workspace.config ?? {}) as Record<string, unknown>;
    const retrieval = cfg.retrieval as Record<string, unknown> | undefined;
    const rag = (retrieval?.rag ?? {}) as Record<string, unknown>;
    return rag;
  }

  function readGraphBlock(): Record<string, unknown> {
    const cfg = (workspace.config ?? {}) as Record<string, unknown>;
    const retrieval = cfg.retrieval as Record<string, unknown> | undefined;
    return (retrieval?.graph ?? {}) as Record<string, unknown>;
  }

  function readTabularBlock(): Record<string, unknown> {
    const cfg = (workspace.config ?? {}) as Record<string, unknown>;
    const retrieval = cfg.retrieval as Record<string, unknown> | undefined;
    return (retrieval?.tabular ?? {}) as Record<string, unknown>;
  }

  function pickNumber(value: unknown, fallback: number): number {
    return typeof value === 'number' ? value : fallback;
  }

  function initialEnhancerConfig(): EnhancerConfig {
    const cfg = (workspace.config ?? {}) as Record<string, unknown>;
    const rag = readRagBlock();
    return {
      retrieval_query_rewrite_enabled: Boolean(
        rag.query_rewrite_enabled ?? cfg.retrieval_query_rewrite_enabled
      ),
      retrieval_query_expansion_count: pickNumber(
        rag.query_expansion_count ?? cfg.retrieval_query_expansion_count,
        0
      ),
      retrieval_hyde_enabled: Boolean(
        rag.hyde_enabled ?? cfg.retrieval_hyde_enabled
      )
    };
  }

  function initialRerankerConfig(): RerankerConfig {
    const cfg = (workspace.config ?? {}) as Record<string, unknown>;
    const rag = readRagBlock();
    const rawKind = rag.rerank_kind;
    const kind: RerankerConfig['retrieval_rerank_kind'] =
      rawKind === 'cross_encoder' ? 'cross_encoder' : 'llm';
    return {
      retrieval_rerank_top_n: pickNumber(
        rag.rerank_top_n ?? cfg.retrieval_rerank_top_n,
        0
      ),
      retrieval_rerank_kind: kind
    };
  }

  function initialRagRetrieverConfig(): RagRetrieverConfig {
    const rag = readRagBlock();
    const rawMethod = typeof rag.method === 'string' ? rag.method : 'vector';
    const method: RagRetrieverConfig['method'] =
      rawMethod === 'bm25' || rawMethod === 'hybrid' ? rawMethod : 'vector';
    return {
      top_k: pickNumber(rag.top_k, 5),
      method,
      rrf_k: pickNumber(rag.rrf_k, 60),
      min_similarity: pickNumber(rag.min_similarity, 0)
    };
  }

  function initialGraphRetrieverConfig(): GraphRetrieverConfig {
    const graph = readGraphBlock();
    const rawTypes = graph.query_ner_entity_types;
    const types = Array.isArray(rawTypes)
      ? rawTypes.filter((t): t is string => typeof t === 'string')
      : [];
    return {
      lookup_limit: pickNumber(graph.lookup_limit, 3),
      docs_limit: pickNumber(graph.docs_limit, 5),
      max_names: pickNumber(graph.max_names, 5),
      query_ner_entity_types: types
    };
  }

  function initialTabularRetrieverConfig(): TabularRetrieverConfig {
    const tabular = readTabularBlock();
    return {
      max_attempts: pickNumber(tabular.max_attempts, 8)
    };
  }

  function initialGenerationConfig(): GenerationConfig {
    const cfg = (workspace.config ?? {}) as Record<string, unknown>;
    const block = (cfg.generation as Record<string, unknown> | undefined) ?? {};
    const num = (v: unknown): number | null => (typeof v === 'number' ? v : null);
    return {
      temperature: num(block.temperature),
      top_p: num(block.top_p),
      random_seed: num(block.random_seed),
      max_tokens: num(block.max_tokens)
    };
  }

  function initialGuardrailConfig(direction: GuardrailDirection): GuardrailConfig {
    const cfg = (workspace.config ?? {}) as Record<string, unknown>;
    const block = (cfg.guardrails as Record<string, unknown> | undefined) ?? {};
    const side = (block[direction] as Record<string, unknown> | undefined) ?? {};
    return {
      enabled: Boolean(side.enabled),
      provider_id: typeof side.provider_id === 'string' ? side.provider_id : '',
      refusal_text:
        typeof side.refusal_text === 'string' ? side.refusal_text : '',
      rails_yaml: typeof side.rails_yaml === 'string' ? side.rails_yaml : '',
      colang: typeof side.colang === 'string' ? side.colang : ''
    };
  }

  let agentConfig = $state<AgentConfig>(initialAgentConfig());
  let enhancerConfig = $state<EnhancerConfig>(initialEnhancerConfig());
  let rerankerConfig = $state<RerankerConfig>(initialRerankerConfig());
  let ragRetrieverConfig = $state<RagRetrieverConfig>(initialRagRetrieverConfig());
  let generationConfig = $state<GenerationConfig>(initialGenerationConfig());
  let graphRetrieverConfig = $state<GraphRetrieverConfig>(initialGraphRetrieverConfig());
  let tabularRetrieverConfig = $state<TabularRetrieverConfig>(initialTabularRetrieverConfig());
  let guardrailInputConfig = $state<GuardrailConfig>(initialGuardrailConfig('input'));
  let guardrailOutputConfig = $state<GuardrailConfig>(initialGuardrailConfig('output'));

  // --- Initial layout: read saved builder_layout, else derive from link rows --
  function deriveLayoutFromLinks(): BuilderLayout {
    const nodes: BuilderNode[] = [];
    const edges: BuilderEdge[] = [];
    let y = 40;
    const stepY = 96;

    workspace.llm_providers.forEach((link) => {
      const id = `n_${crypto.randomUUID()}`;
      // Every provider is wired to the agent; the default is a per-node flag.
      nodes.push({
        id,
        type: 'ai_provider',
        ref_id: link.llm_provider_id,
        is_default: link.is_default,
        x: 40,
        y
      });
      edges.push({ id: `e_${crypto.randomUUID()}`, source: id, target: 'agent', target_slot: 'ai_provider' });
      y += stepY;
    });
    workspace.data_sources.forEach((link) => {
      const id = `n_${crypto.randomUUID()}`;
      nodes.push({ id, type: 'data_source', ref_id: link.data_source_id, x: 40, y });
      edges.push({ id: `e_${crypto.randomUUID()}`, source: id, target: 'agent', target_slot: 'data_source' });
      y += stepY;
    });
    workspace.skills.forEach((link) => {
      const id = `n_${crypto.randomUUID()}`;
      nodes.push({ id, type: 'skill', ref_id: link.skill_id, x: 40, y });
      edges.push({ id: `e_${crypto.randomUUID()}`, source: id, target: 'agent', target_slot: 'skill' });
      y += stepY;
    });
    workspace.prompt_stores.forEach((link) => {
      const id = `n_${crypto.randomUUID()}`;
      nodes.push({
        id,
        type: 'prompt',
        ref_id: link.prompt_store_id,
        prompt_type: link.prompt_type || 'system',
        x: 40,
        y
      });
      edges.push({ id: `e_${crypto.randomUUID()}`, source: id, target: 'agent', target_slot: 'prompt' });
      y += stepY;
    });

    return { nodes, edges };
  }

  function initialLayout(): BuilderLayout {
    const saved = workspace.config_layout as
      | { nodes?: BuilderNode[]; edges?: unknown[]; agent?: { x: number; y: number } }
      | null;
    const savedAgent =
      saved &&
      typeof saved === 'object' &&
      saved.agent &&
      typeof saved.agent.x === 'number' &&
      typeof saved.agent.y === 'number'
        ? { x: saved.agent.x, y: saved.agent.y }
        : undefined;
    if (saved && typeof saved === 'object') {
      if (Array.isArray(saved.nodes) && Array.isArray(saved.edges)) {
        // Migration 1: legacy split retriever slots into the single retriever slot.
        const legacyVariant: Record<string, string> = {
          retriever_rag: 'rag',
          retriever_graph: 'graph',
          retriever_tabular: 'tabular'
        };
        const nodesById = new Map(saved.nodes.map((n) => [n.id, n] as const));

        // Migration 2: enhancer no longer has an agent slot. Keep enhancer
        // nodes (the user may have re-attached them to a rag retriever in the
        // new shape), but drop any legacy edge that points at the removed
        // `enhancer` agent slot. Below, in the agent-edge branch, those
        // legacy slot strings are filtered out — so we only need to leave
        // the nodes alone here.
        const nodes = saved.nodes;

        const edges: BuilderEdge[] = [];
        for (const raw of saved.edges as Array<Record<string, unknown>>) {
          if (!raw || typeof raw !== 'object') continue;
          if (typeof raw.source !== 'string') continue;

          if (raw.target === 'node' && typeof raw.target_node_id === 'string') {
            edges.push({
              id: typeof raw.id === 'string' ? raw.id : `e_${crypto.randomUUID()}`,
              source: raw.source,
              target: 'node',
              target_node_id: raw.target_node_id
            });
            continue;
          }

          // Default: an agent-targeted edge. Apply legacy slot migration.
          const slotKey =
            typeof raw.target_slot === 'string' ? raw.target_slot : '';
          const variant = legacyVariant[slotKey];
          if (variant) {
            const src = nodesById.get(raw.source);
            if (src && src.type === 'retriever' && !src.ref_id) {
              src.ref_id = variant;
            }
          }
          let mappedSlot: string = variant ? 'retriever' : slotKey;
          // Drop legacy `enhancer` / `reranker` agent slots — both now
          // attach as node-edges onto a rag retriever rather than to the
          // agent. The nodes themselves are kept (see migration 2) so the
          // user can rewire them by hand.
          if (!mappedSlot || mappedSlot === 'enhancer' || mappedSlot === 'reranker') continue;
          // Migration 3: the single `guardrail` slot was split into input
          // and output. Preserve previously-wired guardrails as output
          // guardrails (the slot's original semantics — runs after the
          // agent produces a response).
          if (mappedSlot === 'guardrail') mappedSlot = 'guardrail_output';
          edges.push({
            id: typeof raw.id === 'string' ? raw.id : `e_${crypto.randomUUID()}`,
            source: raw.source,
            target: 'agent',
            target_slot: mappedSlot as AgentSlot
          });
        }

        return { nodes, edges, agent: savedAgent };
      }
    }
    return deriveLayoutFromLinks();
  }

  /** Link rows are edited outside the builder too — actualizing an
   *  experiment champion swaps prompt/skill links, and the prompt library
   *  can attach prompts directly — so a saved canvas drifts from the DB.
   *  The DB links are the truth: prune nodes whose link row is gone, sync
   *  prompt roles, and create visuals (node + agent edge) for links that
   *  have none, stacked below the existing nodes. Without this, the stale
   *  canvas wouldn't just look wrong — the next Save would silently
   *  re-link the old rows from the canvas and undo the outside change. */
  function reconcileLayoutWithLinks(l: BuilderLayout): BuilderLayout {
    type LinkedType = 'ai_provider' | 'data_source' | 'skill' | 'prompt';
    type LinkMeta = { prompt_type?: string; is_default?: boolean };
    const linked: Record<LinkedType, Map<string, LinkMeta>> = {
      ai_provider: new Map(
        workspace.llm_providers.map((r) => [r.llm_provider_id, { is_default: r.is_default }])
      ),
      data_source: new Map(workspace.data_sources.map((r) => [r.data_source_id, {}])),
      skill: new Map(workspace.skills.map((r) => [r.skill_id, {}])),
      prompt: new Map(
        workspace.prompt_stores.map((r) => [
          r.prompt_store_id,
          { prompt_type: r.prompt_type || 'system' }
        ])
      )
    };
    const isLinkedType = (t: string): t is LinkedType => t in linked;

    // Prune stale nodes; sync the prompt role on survivors. Nodes with no
    // ref_id are unconfigured drafts and stay untouched.
    const removed = new Set<string>();
    const nodes: BuilderNode[] = [];
    for (const n of l.nodes) {
      if (isLinkedType(n.type) && n.ref_id) {
        const link = linked[n.type].get(n.ref_id);
        if (!link) {
          removed.add(n.id);
          continue;
        }
        if (n.type === 'prompt' && link.prompt_type && n.prompt_type !== link.prompt_type) {
          nodes.push({ ...n, prompt_type: link.prompt_type });
          continue;
        }
        // The DB link is the source of truth for which provider is default.
        if (n.type === 'ai_provider') {
          nodes.push({ ...n, is_default: link.is_default === true });
          continue;
        }
      }
      nodes.push(n);
    }
    const edges = l.edges.filter(
      (e) => !removed.has(e.source) && !(e.target === 'node' && removed.has(e.target_node_id))
    );

    // Create visuals for links that have no node yet, wired to the agent.
    const seen: Record<LinkedType, Set<string>> = {
      ai_provider: new Set(),
      data_source: new Set(),
      skill: new Set(),
      prompt: new Set()
    };
    for (const n of nodes) {
      if (isLinkedType(n.type) && n.ref_id) seen[n.type].add(n.ref_id);
    }
    let y = nodes.length > 0 ? Math.max(...nodes.map((n) => n.y)) + 96 : 40;
    for (const type of ['ai_provider', 'data_source', 'skill', 'prompt'] as const) {
      for (const [refId, meta] of linked[type]) {
        if (seen[type].has(refId)) continue;
        const id = `n_${crypto.randomUUID()}`;
        nodes.push({
          id,
          type,
          ref_id: refId,
          ...(type === 'prompt' ? { prompt_type: meta.prompt_type } : {}),
          ...(type === 'ai_provider' ? { is_default: meta.is_default === true } : {}),
          x: 40,
          y
        });
        y += 96;
        // Every provider wires to the agent (default is a per-node flag);
        // everything else connects to its slot.
        edges.push({ id: `e_${crypto.randomUUID()}`, source: id, target: 'agent', target_slot: type });
      }
    }

    // Normalize providers: older layouts left non-default providers unwired,
    // so ensure every provider node is wired to the agent, and guarantee
    // exactly one default (promote the first if a legacy layout has none).
    const providerIds = nodes.filter((n) => n.type === 'ai_provider').map((n) => n.id);
    const wiredProviders = new Set(
      edges
        .filter((e) => e.target === 'agent' && e.target_slot === 'ai_provider')
        .map((e) => e.source)
    );
    for (const pid of providerIds) {
      if (!wiredProviders.has(pid)) {
        edges.push({ id: `e_${crypto.randomUUID()}`, source: pid, target: 'agent', target_slot: 'ai_provider' });
      }
    }
    let normNodes = nodes;
    if (providerIds.length > 0 && !nodes.some((n) => n.type === 'ai_provider' && n.is_default)) {
      normNodes = nodes.map((n) =>
        n.id === providerIds[0] ? { ...n, is_default: true } : n
      );
    }

    return { nodes: normNodes, edges, agent: l.agent };
  }

  /** Reconcile the config-driven capability nodes (enhancer / reranker) against
   *  the saved workspace config — the counterpart of reconcileLayoutWithLinks
   *  for components that aren't link rows.
   *
   *  Their on/off state lives in `config.retrieval.rag`, not in a link table,
   *  so when the config is changed outside the builder (most notably when an
   *  experiment champion is actualized) the canvas would otherwise never show a
   *  newly-enabled enhancer, and a later Save — which derives the flag from
   *  node presence — would silently write it back off. We make node presence
   *  match the config so the round-trip is stable:
   *    - enhancer node ⇔ retrieval.rag.workflow_rag_enable_enhancements === true
   *    - reranker node ⇔ retrieval.rag.rerank_top_n > 0
   *  Both attach to the rag retriever via a node→node edge; with no rag
   *  retriever on the canvas there's nothing to enhance, so we leave the layout
   *  untouched. Dangling nodes (a capability not wired to the rag retriever) are
   *  left alone — the user may be mid-wiring, and the pre-save check flags them. */
  function reconcileCapabilityNodes(l: BuilderLayout): BuilderLayout {
    const ragNode = l.nodes.find((n) => n.type === 'retriever' && n.ref_id === 'rag');
    if (!ragNode) return l;

    const rag = readRagBlock();
    const desired: Record<'enhancer' | 'reranker', boolean> = {
      enhancer: Boolean(rag.workflow_rag_enable_enhancements),
      reranker: pickNumber(rag.rerank_top_n, 0) > 0
    };

    let nodes = l.nodes;
    let edges = l.edges;

    for (const type of ['enhancer', 'reranker'] as const) {
      const nodeType = (id: string) => nodes.find((n) => n.id === id)?.type;
      const wiredSources = new Set(
        edges
          .filter(
            (e) =>
              e.target === 'node' &&
              e.target_node_id === ragNode.id &&
              nodeType(e.source) === type
          )
          .map((e) => e.source)
      );

      if (desired[type] && wiredSources.size === 0) {
        // Enabled in config but not wired: reuse a dangling node of this type
        // if one exists, otherwise synthesize one, and wire it to the rag node.
        const existing = nodes.find((n) => n.type === type);
        const nodeId = existing?.id ?? `n_${crypto.randomUUID()}`;
        if (!existing) {
          const maxY = nodes.length > 0 ? Math.max(...nodes.map((n) => n.y)) : 40;
          nodes = [...nodes, { id: nodeId, type, ref_id: null, x: 320, y: maxY + 96 }];
        }
        edges = [
          ...edges,
          { id: `e_${crypto.randomUUID()}`, source: nodeId, target: 'node', target_node_id: ragNode.id }
        ];
      } else if (!desired[type] && wiredSources.size > 0) {
        // Disabled in config but still wired to the rag retriever: drop the
        // node(s) + their edges so the canvas matches config and a Save can't
        // silently re-enable it.
        nodes = nodes.filter((n) => !wiredSources.has(n.id));
        edges = edges.filter(
          (e) =>
            !wiredSources.has(e.source) &&
            !(e.target === 'node' && wiredSources.has(e.target_node_id))
        );
      }
    }

    return { nodes, edges, agent: l.agent };
  }

  let layout = $state<BuilderLayout>(
    reconcileCapabilityNodes(reconcileLayoutWithLinks(initialLayout()))
  );
  let layoutVersion = $state(0);

  /** Re-stack every node into tidy columns — linked components (providers,
   *  prompts, skills, data sources) on the left, capability nodes
   *  (retrievers, enhancer, reranker, guardrails) in a second column.
   *  Positions only; wiring is untouched. */
  function arrangeLayout() {
    const order: Record<BuilderNodeType, number> = {
      ai_provider: 0,
      prompt: 1,
      skill: 2,
      data_source: 3,
      retriever: 4,
      enhancer: 5,
      reranker: 6,
      guardrail: 7
    };
    const sorted = [...layout.nodes].sort((a, b) => order[a.type] - order[b.type]);
    const leftTypes = new Set<BuilderNodeType>(['ai_provider', 'prompt', 'skill', 'data_source']);
    let leftY = 40;
    let midY = 40;
    const nodes = sorted.map((n) => {
      if (leftTypes.has(n.type)) {
        const y = leftY;
        leftY += 96;
        return { ...n, x: 40, y };
      }
      const y = midY;
      midY += 96;
      return { ...n, x: 320, y };
    });
    layout = { ...layout, nodes };
    layoutVersion += 1;
  }

  // ----- Pre-publish validation ----------------------------------------------
  // Saving is always allowed (a work-in-progress agent must be persistable).
  // Only Publish is gated on a passing check; any canvas/name edit invalidates
  // the last result (see the $effect below) so the publish gate re-locks.
  let checkResult = $state<CheckResult | null>(null);

  function runCheck() {
    checkResult = checkAgentCanvas({ layout, agentName: agentConfig.name });
  }

  const checkPassed = $derived(checkResult?.ok === true);

  $effect(() => {
    // Touch the reactive sources the check reads over.
    void layout;
    void agentConfig.name;
    // Untracked clear so resetting the result doesn't retrigger this effect.
    untrack(() => {
      if (checkResult !== null) checkResult = null;
    });
  });

  /** Locally-augmented prompts list (data.prompts + any prompts created
   *  during this session via the library modal), used to feed the dropdown. */
  let extraPrompts = $state<typeof prompts>([]);
  const allPrompts = $derived([...prompts, ...extraPrompts]);

  // --- Ref options surfaced to canvas selects --------------------------------
  const refOptions = $derived<Record<string, { id: string; label: string; sublabel?: string }[]>>({
    ai_provider: completionProviders.map((p) => ({ id: p.id, label: p.name })),
    data_source: dataSources.map((d) => ({ id: d.id, label: d.name })),
    skill: skills.map((s) => ({ id: s.id, label: s.name })),
    prompt: allPrompts.map((p) => ({ id: p.id, label: p.title }))
  });

  let canvas: Canvas | undefined = $state();
  let drawerOpen = $state(false);
  let enhancerDrawerOpen = $state(false);
  let rerankerModalOpen = $state(false);
  let ragRetrieverModalOpen = $state(false);
  let aiProviderModalOpen = $state(false);
  /** The AI-provider node whose props modal is open, so the default toggle
   *  acts on the right provider. */
  let aiProviderModalNodeId = $state<string | null>(null);
  let graphRetrieverModalOpen = $state(false);
  let tabularRetrieverModalOpen = $state(false);
  let guardrailModalOpen = $state(false);
  let guardrailModalDirection = $state<GuardrailDirection>('input');
  let promptLibraryOpen = $state(false);
  /** The id of the prompt node that triggered the library modal, so we know
   *  which node to bind the newly-created prompt to. */
  let promptLibraryTriggerNodeId = $state<string | null>(null);

  /** True iff at least one enhancer node is attached to a rag retriever.
   *  Drives the `workflow_rag_enable_enhancements` workspace flag automatically. */
  const isEnhancerWired = $derived.by<boolean>(() => {
    const nodeById = new Map(layout.nodes.map((n) => [n.id, n] as const));
    return layout.edges.some((e) => {
      if (e.target !== 'node') return false;
      const source = nodeById.get(e.source);
      if (source?.type !== 'enhancer') return false;
      const target = nodeById.get(e.target_node_id);
      return target?.type === 'retriever' && target.ref_id === 'rag';
    });
  });

  /** True iff at least one reranker node is attached to a rag retriever.
   *  Reranking only runs when this is true. */
  const isRerankerWired = $derived.by<boolean>(() => {
    const nodeById = new Map(layout.nodes.map((n) => [n.id, n] as const));
    return layout.edges.some((e) => {
      if (e.target !== 'node') return false;
      const source = nodeById.get(e.source);
      if (source?.type !== 'reranker') return false;
      const target = nodeById.get(e.target_node_id);
      return target?.type === 'retriever' && target.ref_id === 'rag';
    });
  });

  /** Retriever variants currently wired to the agent's retriever slot.
   *  Drives which `retrieval.<kind>` config blocks get persisted: only
   *  wired kinds are written, so the backend can treat block-presence as
   *  the activation gate. */
  const wiredRetrieverKinds = $derived.by<Set<'rag' | 'graph' | 'tabular'>>(() => {
    const out = new Set<'rag' | 'graph' | 'tabular'>();
    const nodeById = new Map(layout.nodes.map((n) => [n.id, n] as const));
    for (const e of layout.edges) {
      if (e.target !== 'agent' || e.target_slot !== 'retriever') continue;
      const source = nodeById.get(e.source);
      if (source?.type !== 'retriever') continue;
      const variant = source.ref_id;
      if (variant === 'rag' || variant === 'graph' || variant === 'tabular') {
        out.add(variant);
      }
    }
    return out;
  });

  /** True iff at least one guardrail node is wired to the agent's input
   *  / output slot respectively. The backend only runs a gate when the
   *  corresponding slot is wired (in addition to the per-side `enabled`
   *  flag in the modal). */
  function isGuardrailWired(direction: GuardrailDirection): boolean {
    const slot = direction === 'input' ? 'guardrail_input' : 'guardrail_output';
    const nodeById = new Map(layout.nodes.map((n) => [n.id, n] as const));
    return layout.edges.some((e) => {
      if (e.target !== 'agent' || e.target_slot !== slot) return false;
      const source = nodeById.get(e.source);
      return source?.type === 'guardrail';
    });
  }
  const isInputGuardrailWired = $derived(isGuardrailWired('input'));
  const isOutputGuardrailWired = $derived(isGuardrailWired('output'));

  function handleLayoutChange(
    nodes: BuilderNode[],
    edges: BuilderEdge[],
    agent: { x: number; y: number } | null,
  ) {
    layout = { nodes, edges, agent: agent ?? undefined };
  }

  /** Whether the provider node backing the open AI-provider modal is the
   *  agent's default (the `is_default` flag on the node). */
  const aiProviderModalIsDefault = $derived.by<boolean>(() => {
    if (!aiProviderModalNodeId) return false;
    return (
      layout.nodes.find((n) => n.id === aiProviderModalNodeId)?.is_default === true
    );
  });

  /** Promote an AI-provider node to the agent's default: flag it and clear the
   *  flag on every other provider (so the previous default is auto-unchecked).
   *  Wiring is untouched — all attached providers stay connected. */
  function setDefaultProvider(nodeId: string) {
    const nodes = layout.nodes.map((n) =>
      n.type === 'ai_provider' ? { ...n, is_default: n.id === nodeId } : n
    );
    layout = { ...layout, nodes };
    layoutVersion += 1;
  }

  function handlePromptCreated(result: { id: string; name: string; promptType: string }) {
    // The role buttons link an existing prompt from the shared store, so it
    // may already be in `prompts`. Only add it to the local augmentation list
    // if it isn't already known — otherwise the keyed lookup would see a
    // duplicate id and crash.
    const known = allPrompts.some((p) => p.id === result.id);
    if (!known) {
      extraPrompts = [
        ...extraPrompts,
        {
          id: result.id,
          domain: 'Custom',
          title: result.name,
          prompt_text: '',
          workspaces: [workspace.id]
        }
      ];
    }
    // Bind it (and the role picked in the library) to the triggering node
    // and force the canvas to re-read.
    if (promptLibraryTriggerNodeId) {
      const idx = layout.nodes.findIndex((n) => n.id === promptLibraryTriggerNodeId);
      if (idx !== -1) {
        const nextNodes = layout.nodes.slice();
        nextNodes[idx] = { ...nextNodes[idx], ref_id: result.id, prompt_type: result.promptType };
        layout = { nodes: nextNodes, edges: layout.edges };
        layoutVersion += 1;
      }
    }
  }

  function handleAdd(type: BuilderNodeType) {
    canvas?.addNode(type);
  }

  // --- Translate layout + agent config → save payload ------------------------
  function buildPayload(): string {
    const cfg = { ...((workspace.config ?? {}) as Record<string, unknown>) };
    cfg.query_router_enabled = agentConfig.query_router_enabled;
    cfg.api_access = agentConfig.api_access;
    cfg.agent_http_timeout = agentConfig.agent_http_timeout;
    cfg.agent_max_iters = agentConfig.agent_max_iters;
    if (agentConfig.agent_max_history_messages > 0) {
      cfg.agent_max_history_messages = agentConfig.agent_max_history_messages;
    } else {
      delete cfg.agent_max_history_messages;
    }
    if (agentConfig.query_classifier_provider_id) {
      cfg.query_classifier_provider_id = agentConfig.query_classifier_provider_id;
    } else {
      delete cfg.query_classifier_provider_id;
    }

    // MLflow observability lives under a nested `mlflow` block so future
    // per-workspace knobs (sampling rate, autopilot schedule) can sit
    // alongside `enabled` without polluting the top-level config keys.
    const existingMlflow =
      (cfg.mlflow as Record<string, unknown> | undefined) ?? {};
    cfg.mlflow = { ...existingMlflow, enabled: agentConfig.mlflow_enabled };

    // Per-agent sampling overrides (AI provider node modal). The block is
    // dropped entirely when every field is blank so provider defaults apply
    // and the backend skips the generation kwarg.
    const generationEntries = Object.entries({
      temperature: generationConfig.temperature,
      top_p: generationConfig.top_p,
      random_seed: generationConfig.random_seed,
      max_tokens: generationConfig.max_tokens
    }).filter(([, v]) => v !== null);
    if (generationEntries.length > 0) {
      cfg.generation = Object.fromEntries(generationEntries);
    } else {
      delete cfg.generation;
    }

    // Build the nested `retrieval.{rag,graph,tabular}` blocks. Preserve any
    // pre-existing values that the UI doesn't manage yet.
    const existingRetrieval =
      (cfg.retrieval as Record<string, unknown> | undefined) ?? {};
    const existingRag =
      (existingRetrieval.rag as Record<string, unknown> | undefined) ?? {};
    const existingGraph =
      (existingRetrieval.graph as Record<string, unknown> | undefined) ?? {};
    const existingTabular =
      (existingRetrieval.tabular as Record<string, unknown> | undefined) ?? {};

    // Only persist `retrieval.<kind>` blocks for retriever variants actually
    // wired on the canvas. Block presence is the backend's activation gate
    // for that kind, so dropping a retriever node off the canvas truly
    // disables it. Any pre-existing block for an unwired variant is stripped
    // from the saved document.
    const nextRetrieval: Record<string, unknown> = { ...existingRetrieval };

    if (wiredRetrieverKinds.has('rag')) {
      const rag: Record<string, unknown> = {
        ...existingRag,
        // Retriever modal — core RAG knobs.
        top_k: ragRetrieverConfig.top_k,
        method: ragRetrieverConfig.method,
        rrf_k: ragRetrieverConfig.rrf_k,
        min_similarity: ragRetrieverConfig.min_similarity,
        // Enhancer drawer settings — only meaningful when the enhancer
        // component is wired, but persisted alongside the rag block so
        // toggling the component off/on retains the user's tuning.
        query_rewrite_enabled: enhancerConfig.retrieval_query_rewrite_enabled,
        query_expansion_count: enhancerConfig.retrieval_query_expansion_count,
        hyde_enabled: enhancerConfig.retrieval_hyde_enabled,
        // Reranker drawer — only takes effect when a reranker node is
        // wired to the rag retriever. Persisted unconditionally so toggling
        // off/on retains the user's tuning.
        rerank_top_n: isRerankerWired ? rerankerConfig.retrieval_rerank_top_n : 0,
        rerank_kind: rerankerConfig.retrieval_rerank_kind,
        // Driven by the presence/absence of an enhancer node wired to the
        // rag retriever.
        workflow_rag_enable_enhancements: isEnhancerWired
      };
      nextRetrieval.rag = rag;
    } else {
      delete nextRetrieval.rag;
    }

    if (wiredRetrieverKinds.has('graph')) {
      const graph: Record<string, unknown> = {
        ...existingGraph,
        lookup_limit: graphRetrieverConfig.lookup_limit,
        docs_limit: graphRetrieverConfig.docs_limit,
        max_names: graphRetrieverConfig.max_names
      };
      if (graphRetrieverConfig.query_ner_entity_types.length > 0) {
        graph.query_ner_entity_types =
          graphRetrieverConfig.query_ner_entity_types;
      } else {
        delete graph.query_ner_entity_types;
      }
      nextRetrieval.graph = graph;
    } else {
      delete nextRetrieval.graph;
    }

    if (wiredRetrieverKinds.has('tabular')) {
      nextRetrieval.tabular = {
        ...existingTabular,
        max_attempts: tabularRetrieverConfig.max_attempts
      };
    } else {
      delete nextRetrieval.tabular;
    }

    if (Object.keys(nextRetrieval).length > 0) {
      cfg.retrieval = nextRetrieval;
    } else {
      delete cfg.retrieval;
    }

    // Build the nested `guardrails.{input,output}` block. Each side is only
    // marked enabled when (a) the modal's enable checkbox is on AND (b) a
    // guardrail node is wired to the matching agent slot.
    const existingGuardrails =
      (cfg.guardrails as Record<string, unknown> | undefined) ?? {};
    const inputBlock: Record<string, unknown> = {
      enabled: guardrailInputConfig.enabled && isInputGuardrailWired,
      provider_id: guardrailInputConfig.provider_id || null,
      refusal_text: guardrailInputConfig.refusal_text || '',
      rails_yaml: guardrailInputConfig.rails_yaml || '',
      colang: guardrailInputConfig.colang || ''
    };
    const outputBlock: Record<string, unknown> = {
      enabled: guardrailOutputConfig.enabled && isOutputGuardrailWired,
      provider_id: guardrailOutputConfig.provider_id || null,
      refusal_text: guardrailOutputConfig.refusal_text || '',
      rails_yaml: guardrailOutputConfig.rails_yaml || '',
      colang: guardrailOutputConfig.colang || ''
    };
    cfg.guardrails = {
      ...existingGuardrails,
      input: inputBlock,
      output: outputBlock
    };

    // Drop legacy flat keys so the document stays clean and we never have
    // a value drift between the nested and flat sources.
    delete cfg.retrieval_top_k;
    delete cfg.retrieval_query_rewrite_enabled;
    delete cfg.retrieval_query_expansion_count;
    delete cfg.retrieval_hyde_enabled;
    delete cfg.retrieval_rerank_top_n;
    delete cfg.workflow_rag_enable_enhancements;

    // Legacy carry-over: an earlier build wrote the layout into config.builder_layout.
    // Strip it so the column-based config_layout is the only source.
    if ('builder_layout' in cfg) {
      delete cfg.builder_layout;
    }

    // Map wired components → link rows.
    const nodeById = new Map(layout.nodes.map((n) => [n.id, n] as const));

    const llm_providers: { llm_provider_id: string; is_default: boolean }[] = [];
    const data_sources: { data_source_id: string }[] = [];
    const skills_out: { skill_id: string }[] = [];
    const prompt_stores: { prompt_store_id: string; prompt_type: string }[] = [];
    const seenLlm = new Set<string>();
    const seenDs = new Set<string>();
    const seenSk = new Set<string>();
    const seenPr = new Set<string>();

    for (const edge of layout.edges) {
      if (edge.target !== 'agent') continue;
      const n = nodeById.get(edge.source);
      if (!n || !n.ref_id) continue;
      if (n.type === 'data_source' && edge.target_slot === 'data_source' && !seenDs.has(n.ref_id)) {
        data_sources.push({ data_source_id: n.ref_id });
        seenDs.add(n.ref_id);
      } else if (n.type === 'skill' && edge.target_slot === 'skill' && !seenSk.has(n.ref_id)) {
        skills_out.push({ skill_id: n.ref_id });
        seenSk.add(n.ref_id);
      } else if (n.type === 'prompt' && edge.target_slot === 'prompt' && !seenPr.has(n.ref_id)) {
        prompt_stores.push({
          prompt_store_id: n.ref_id,
          prompt_type: n.prompt_type || 'system'
        });
        seenPr.add(n.ref_id);
      }
    }

    // LLM providers: every provider node on the canvas becomes a link. The
    // default (the agent LLM) is carried by the node's `is_default` flag, not
    // by which slot it's wired to — several providers can be attached at once.
    for (const n of layout.nodes) {
      if (n.type !== 'ai_provider' || !n.ref_id) continue;
      if (seenLlm.has(n.ref_id)) continue;
      llm_providers.push({ llm_provider_id: n.ref_id, is_default: n.is_default === true });
      seenLlm.add(n.ref_id);
    }
    // Guarantee exactly one default so the backend always has an agent LLM.
    if (llm_providers.length > 0 && !llm_providers.some((p) => p.is_default)) {
      llm_providers[0].is_default = true;
    } else {
      const firstDefault = llm_providers.findIndex((p) => p.is_default);
      for (let i = 0; i < llm_providers.length; i++) {
        if (i !== firstDefault) llm_providers[i].is_default = false;
      }
    }

    return JSON.stringify({
      name: agentConfig.name,
      slug: agentConfig.slug,
      description: agentConfig.description || null,
      config: cfg,
      config_layout: layout,
      llm_providers,
      skills: skills_out,
      data_sources,
      prompt_stores
    });
  }

  let payloadInput: HTMLInputElement | undefined = $state();
</script>

<svelte:head>
  <title>Builder · {workspace.name} · Vantage</title>
</svelte:head>

<ConsoleShell {navitems} activeId="workspaces">
  <header class="page-header">
    <div class="page-header-text stack-2">
      <p class="eyebrow">
        <a class="breadcrumb-link" href="/workspaces">Workspaces</a>
        <span aria-hidden="true">→ Builder</span>
      </p>
      <h1 class="page-title">{workspace.name}</h1>
      <p class="page-lead muted">
        Drag components from the left, drop them on the canvas, then drag from a component's
        right-side connector to one of the Agent's slots.
      </p>
    </div>
    <div class="page-header-action">
      {#if form?.ok}
        <span class="save-status success">Saved.</span>
      {:else if form?.message}
        <span class="save-status error">{form.message}</span>
      {/if}
      <a
        class="ghost-button"
        href="/agentbuilder"
        style="margin-bottom: var(--space-4);"
        title="Return to the agent list without saving"
      >Cancel</a>
      <form method="POST" action="?/publish">
        <input type="hidden" name="published" value={isPublished ? 'false' : 'true'} />
        <button
          class="primary-button publish-button"
          class:is-published={isPublished}
          type="submit"
          style="margin-bottom: var(--space-4);"
          disabled={!isPublished && !checkPassed}
          title={isPublished
            ? 'Draft — hide this workspace from consumers'
            : checkPassed
              ? 'Publish — make this workspace available to consumers'
              : 'Run “Check agent” and resolve all issues before publishing.'}
        >
          {isPublished ? 'Draft' : 'Publish'}
        </button>
      </form>
      <button
        class="ghost-button"
        type="button"
        style="margin-bottom: var(--space-4);"
        onclick={runCheck}
      >Check agent</button>
      <form
        method="POST"
        action="?/save"
        onsubmit={() => {
          if (payloadInput) payloadInput.value = buildPayload();
        }}
      >
        <input type="hidden" name="payload" bind:this={payloadInput} />
        <button
          class="primary-button accent"
          type="submit"
          style="margin-bottom: var(--space-4);"
          title="Save the agent (drafts and incomplete agents can be saved)"
        >Save</button>
      </form>
    </div>
  </header>

  {#if checkResult}
    {#if checkResult.ok}
      <div class="check-banner ok" role="status">
        <strong>Check passed.</strong> The agent is valid and ready to publish.
      </div>
    {:else}
      <div class="check-banner issues" role="alert">
        <strong>
          {checkResult.issues.filter((i) => i.severity === 'error').length}
          issue{checkResult.issues.filter((i) => i.severity === 'error').length === 1 ? '' : 's'} found.
        </strong>
        Resolve these before publishing:
        <ul class="check-issue-list">
          {#each checkResult.issues as issue (issue.message)}
            <li class={`check-issue ${issue.severity}`}>{issue.message}</li>
          {/each}
        </ul>
      </div>
    {/if}
  {/if}

  <section class="builder-layout">
    <Palette onAdd={handleAdd} />
    <Canvas
      bind:this={canvas}
      nodes={layout.nodes}
      edges={layout.edges}
      refOptions={refOptions}
      layoutVersion={layoutVersion}
      agentTitle={agentConfig.name}
      agentPosition={layout.agent ?? null}
      onChange={handleLayoutChange}
      onAgentClick={() => (drawerOpen = true)}
      onNodeSettings={(node) => {
        if (node.type === 'prompt') {
          promptLibraryTriggerNodeId = node.id;
          promptLibraryOpen = true;
        } else if (node.type === 'ai_provider') {
          aiProviderModalNodeId = node.id;
          aiProviderModalOpen = true;
        } else if (node.type === 'enhancer') {
          enhancerDrawerOpen = true;
        } else if (node.type === 'reranker') {
          rerankerModalOpen = true;
        } else if (node.type === 'retriever') {
          if (node.ref_id === 'rag') ragRetrieverModalOpen = true;
          else if (node.ref_id === 'graph') graphRetrieverModalOpen = true;
          else if (node.ref_id === 'tabular') tabularRetrieverModalOpen = true;
        } else if (node.type === 'guardrail') {
          // The same palette type powers both input and output guardrails;
          // which one this node configures is decided by which agent slot
          // it's wired to. Unwired nodes default to input.
          const wiredEdge = layout.edges.find(
            (e) =>
              e.target === 'agent' &&
              e.source === node.id &&
              (e.target_slot === 'guardrail_input' ||
                e.target_slot === 'guardrail_output')
          );
          guardrailModalDirection =
            wiredEdge && wiredEdge.target === 'agent' &&
            wiredEdge.target_slot === 'guardrail_output'
              ? 'output'
              : 'input';
          guardrailModalOpen = true;
        }
      }}
    />
  </section>
</ConsoleShell>

<AgentDrawer
  open={drawerOpen}
  config={agentConfig}
  completionProviders={allProviders.filter((p) => p.llm_type === 'completion')}
  onClose={() => (drawerOpen = false)}
  onChange={(next) => (agentConfig = next)}
/>

<EnhancerDrawer
  open={enhancerDrawerOpen}
  config={enhancerConfig}
  onClose={() => (enhancerDrawerOpen = false)}
  onChange={(next) => (enhancerConfig = next)}
/>

<RerankerModal
  open={rerankerModalOpen}
  config={rerankerConfig}
  onClose={() => (rerankerModalOpen = false)}
  onChange={(next) => (rerankerConfig = next)}
/>

<RagRetrieverModal
  open={ragRetrieverModalOpen}
  config={ragRetrieverConfig}
  onClose={() => (ragRetrieverModalOpen = false)}
  onChange={(next) => (ragRetrieverConfig = next)}
/>

<AiProviderModal
  open={aiProviderModalOpen}
  config={generationConfig}
  isDefault={aiProviderModalIsDefault}
  onMakeDefault={
    aiProviderModalNodeId
      ? () => setDefaultProvider(aiProviderModalNodeId!)
      : undefined
  }
  onClose={() => {
    aiProviderModalOpen = false;
    aiProviderModalNodeId = null;
  }}
  onChange={(next) => (generationConfig = next)}
/>

<GraphRetrieverModal
  open={graphRetrieverModalOpen}
  config={graphRetrieverConfig}
  onClose={() => (graphRetrieverModalOpen = false)}
  onChange={(next) => (graphRetrieverConfig = next)}
/>

<TabularRetrieverModal
  open={tabularRetrieverModalOpen}
  config={tabularRetrieverConfig}
  onClose={() => (tabularRetrieverModalOpen = false)}
  onChange={(next) => (tabularRetrieverConfig = next)}
/>

<GuardrailModal
  open={guardrailModalOpen}
  direction={guardrailModalDirection}
  config={guardrailModalDirection === 'input' ? guardrailInputConfig : guardrailOutputConfig}
  providers={completionProviders.map((p) => ({ id: p.id, label: p.name }))}
  onClose={() => (guardrailModalOpen = false)}
  onChange={(next) => {
    if (guardrailModalDirection === 'input') guardrailInputConfig = next;
    else guardrailOutputConfig = next;
  }}
/>

<PromptLibraryModal
  open={promptLibraryOpen}
  workspaceId={workspace.id}
  onClose={() => {
    promptLibraryOpen = false;
    promptLibraryTriggerNodeId = null;
  }}
  onPromptCreated={handlePromptCreated}
/>

<style>
  .page-header {
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto;
    align-items: end;
    gap: var(--space-4);
  }

  .page-header-text {
    min-width: 0;
  }

  .page-header-action {
    display: flex;
    align-items: center;
    gap: var(--space-3);
    flex-shrink: 0;
  }

  /* Publish: outlined success when the workspace is NOT yet published (a
     call to action). When already published, it becomes the muted
     "Unpublish" variant. */
  .publish-button {
    background: transparent;
    border: 1px solid var(--color-success);
    color: var(--color-success);
  }
  .publish-button:hover {
    background: color-mix(in srgb, var(--color-success) 12%, transparent);
  }
  .publish-button.is-published {
    border-color: var(--color-border);
    color: var(--color-text-secondary);
  }
  .publish-button.is-published:hover {
    background: var(--color-surface-hover, color-mix(in srgb, var(--color-text-secondary) 10%, transparent));
  }

  .save-status {
    font-size: 12px;
    font-weight: 600;
  }

  .save-status.success {
    color: var(--color-success);
  }

  .save-status.error {
    color: var(--color-danger);
  }

  .check-banner {
    margin-bottom: var(--space-4);
    padding: var(--space-3) var(--space-4);
    border-radius: var(--radius-md);
    font-size: 14px;
    line-height: 1.5;
    overflow-wrap: anywhere;
  }
  .check-banner.ok {
    background: color-mix(in srgb, var(--color-success) 12%, white);
    color: color-mix(in srgb, var(--color-success) 85%, var(--color-text-primary));
    border: 1px solid color-mix(in srgb, var(--color-success) 30%, transparent);
  }
  .check-banner.issues {
    background: color-mix(in srgb, var(--color-danger) 10%, white);
    color: color-mix(in srgb, var(--color-danger) 85%, var(--color-text-primary));
    border: 1px solid color-mix(in srgb, var(--color-danger) 30%, transparent);
  }
  .check-issue-list {
    margin: var(--space-2) 0 0;
    padding-left: var(--space-5);
    display: grid;
    gap: var(--space-1);
  }
  .check-issue.warning {
    color: color-mix(in srgb, var(--color-warning) 80%, var(--color-text-primary));
  }

  .breadcrumb-link {
    color: var(--color-text-secondary);
    text-decoration: none;
  }

  .breadcrumb-link:hover {
    color: var(--color-text-primary);
  }

  .page-lead {
    margin: 0;
    font-size: 14px;
    margin-bottom: var(--space-4);
  }

  .canvas-divider {
    height: 1px;
    margin: var(--space-4) 0 var(--space-6);
    background: var(--color-border);
  }

  .builder-layout {
    display: grid;
    grid-template-columns: 220px minmax(0, 1fr);
    gap: var(--space-4);
    height: calc(100vh - 260px);
    min-height: 560px;
  }

  @media (max-width: 960px) {
    .builder-layout {
      grid-template-columns: 1fr;
      height: auto;
    }
  }
</style>
