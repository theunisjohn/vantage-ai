<script lang="ts">
  import { untrack } from 'svelte';
  import { enhance } from '$app/forms';
  import { invalidateAll } from '$app/navigation';
  import {
    checkPipelineCanvas,
    type CheckResult,
    type PipelineCheckInput,
    type PipelineCheckRow
  } from '$lib/components/ingestionbuilder/pipelineCheck';
  import ConsoleShell from '$lib/components/console/ConsoleShell.svelte';
  import Canvas, { type NodeLabel } from '$lib/components/ingestionbuilder/Canvas.svelte';
  import Palette from '$lib/components/ingestionbuilder/Palette.svelte';
  import PolicyModal from '$lib/components/ingestionbuilder/PolicyModal.svelte';
  import ProviderModal from '$lib/components/ingestionbuilder/ProviderModal.svelte';
  import IngestorModal, {
    type PipelineProps
  } from '$lib/components/ingestionbuilder/IngestorModal.svelte';
  import DataSourceModal, {
    type DataSourceConfig
  } from '$lib/components/ingestionbuilder/DataSourceModal.svelte';
  import ChunkerModal, {
    type ChunkerConfig
  } from '$lib/components/ingestionbuilder/ChunkerModal.svelte';
  import SemanticModal from '$lib/components/ingestionbuilder/SemanticModal.svelte';
  import TableMapperModal, {
    type TableRow,
    type FkRow
  } from '$lib/components/ingestionbuilder/TableMapperModal.svelte';
  import type {
    PipelineEdge,
    PipelineLayout,
    PipelineNode,
    PipelineNodeType
  } from '$lib/types/ingestionbuilder';
  import type {
    DataSource,
    DocumentCollection,
    Ingestion,
    IngestionKind,
    IngestionPolicy,
    LlmProvider
  } from '$lib/types/dataconnector';
  import type { PageData, ActionData } from './$types';

  let { data, form }: { data: PageData; form: ActionData } = $props();

  const role = $derived(data.role);
  const navitems = $derived(role?.navitems ?? []);
  const source = $derived<DataSource>(data.source);
  const ingestions = $derived<Ingestion[]>(data.ingestions ?? []);
  const providers = $derived<LlmProvider[]>(data.providers ?? []);
  const collections = $derived<DocumentCollection[]>(data.collections ?? []);

  // ----- Per-Pipeline state --------------------------------------------------
  type ProviderEntry = { nodeId: string; kind: 'llm' | 'embedding'; ref: string };
  type PipelineState = {
    nodeId: string;
    ingestionId: string | null;
    props: PipelineProps;
    policy: IngestionPolicy;
    providers: ProviderEntry[];
    chunker: ChunkerConfig;
    entityTypesText: string;
    relationTypesText: string;
    tableRows: TableRow[];
    /** True when an existing pipeline was removed from the canvas. Save
     *  emits a DELETE for it. */
    removed: boolean;
  };

  function defaultSizeFor(s: string): string { return s === 'token' ? '512' : '1000'; }
  function defaultOverlapFor(s: string): string { return s === 'token' ? '64' : '150'; }

  function defaultChunker(): ChunkerConfig {
    return {
      strategy: 'character',
      size: '1000',
      overlap: '150',
      breakpointPercentile: '95',
      language: 'en',
      tokenizerProviderId: '',
      embeddingProviderId: ''
    };
  }
  function defaultProps(kind: IngestionKind): PipelineProps {
    return {
      kind,
      name: '',
      sharedDocs: false,
      classification: 'UNCLASSIFIED',
      collectionId: '',
      cleanText: true
    };
  }

  function chunkerFromIngestion(ing: Ingestion): ChunkerConfig {
    const cfg = (ing.config ?? {}) as Record<string, unknown>;
    const ck = (cfg.chunker && typeof cfg.chunker === 'object' && !Array.isArray(cfg.chunker)
      ? (cfg.chunker as Record<string, unknown>)
      : {}) as Record<string, unknown>;
    const strategy = String(ck.strategy ?? 'character');
    return {
      strategy,
      size: String(ck.size ?? defaultSizeFor(strategy)),
      overlap: String(ck.overlap ?? defaultOverlapFor(strategy)),
      breakpointPercentile: String(ck.breakpoint_percentile ?? '95'),
      language: String(ck.language ?? 'en'),
      tokenizerProviderId: String(ck.tokenizer_provider_id ?? ''),
      embeddingProviderId: String(ck.embedding_provider_id ?? '')
    };
  }

  function entityTypesFromIngestion(ing: Ingestion): string {
    const cfg = (ing.config ?? {}) as Record<string, unknown>;
    return Array.isArray(cfg.entity_types)
      ? (cfg.entity_types as unknown[]).map((v) => String(v)).join(', ')
      : '';
  }

  function relationTypesFromIngestion(ing: Ingestion): string {
    const cfg = (ing.config ?? {}) as Record<string, unknown>;
    return Array.isArray(cfg.relation_types)
      ? (cfg.relation_types as unknown[]).map((v) => String(v)).join(', ')
      : '';
  }

  function tableRowsFromIngestion(ing: Ingestion): TableRow[] {
    const cfg = (ing.config ?? {}) as Record<string, unknown>;
    const tablesRaw = cfg.tables;
    const rows: TableRow[] = [];
    if (tablesRaw && typeof tablesRaw === 'object' && !Array.isArray(tablesRaw)) {
      for (const [file, specRaw] of Object.entries(tablesRaw as Record<string, unknown>)) {
        if (!specRaw || typeof specRaw !== 'object' || Array.isArray(specRaw)) continue;
        const spec = specRaw as Record<string, unknown>;
        const nodeProps = Array.isArray(spec.node_properties)
          ? spec.node_properties.map((v) => String(v)).join(', ')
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
    return rows;
  }

  function propsFromIngestion(ing: Ingestion): PipelineProps {
    const cfg = (ing.config ?? {}) as Record<string, unknown>;
    const cleanCfg =
      cfg.clean_text && typeof cfg.clean_text === 'object' && !Array.isArray(cfg.clean_text)
        ? (cfg.clean_text as Record<string, unknown>)
        : {};
    return {
      kind: ing.kind,
      name: ing.name ?? '',
      sharedDocs: Boolean(ing.share_prepared_docs),
      classification: String(cfg.classification ?? 'UNCLASSIFIED'),
      collectionId: String(cfg.collection_id ?? ''),
      // Default true matches the prepare.py fallback. Legacy ingestions that
      // never set this stay enabled; tabular pipelines ignore it server-side.
      cleanText: cleanCfg.enabled === undefined ? true : Boolean(cleanCfg.enabled)
    };
  }

  function uid(): string {
    return Math.random().toString(36).slice(2, 10);
  }

  // ----- Initial layout + per-pipeline state ---------------------------------
  type Init = { layout: PipelineLayout; pipelines: PipelineState[] };

  /** Coerce a persisted `config_layout` JSON blob into a typed PipelineLayout
   *  fragment. Returns null when the blob is missing or unusable so callers
   *  can fall back to synthesis. */
  function loadPersistedLayout(
    raw: unknown
  ): { nodes: PipelineNode[]; edges: PipelineEdge[] } | null {
    if (!raw || typeof raw !== 'object') return null;
    const saved = raw as { nodes?: unknown; edges?: unknown };
    const savedNodes = Array.isArray(saved.nodes) ? saved.nodes : [];
    const savedEdges = Array.isArray(saved.edges) ? saved.edges : [];
    if (savedNodes.length === 0) return null;
    const nodes: PipelineNode[] = [];
    for (const r of savedNodes) {
      if (!r || typeof r !== 'object') continue;
      const n = r as Partial<PipelineNode> & { id?: unknown };
      if (typeof n.id !== 'string' || typeof n.type !== 'string') continue;
      nodes.push({
        id: n.id,
        type: n.type as PipelineNode['type'],
        ref_id: (n.ref_id as string | null | undefined) ?? null,
        data: (n.data as Record<string, unknown> | undefined) ?? {},
        x: typeof n.x === 'number' ? n.x : 0,
        y: typeof n.y === 'number' ? n.y : 0
      });
    }
    const edges: PipelineEdge[] = [];
    for (const r of savedEdges) {
      if (!r || typeof r !== 'object') continue;
      const e = r as Record<string, unknown>;
      if (
        typeof e.id !== 'string' ||
        typeof e.source !== 'string' ||
        typeof e.target_node_id !== 'string' ||
        typeof e.target_slot !== 'string'
      ) continue;
      edges.push({
        id: e.id,
        source: e.source,
        target_node_id: e.target_node_id,
        target_slot: e.target_slot as PipelineEdge['target_slot']
      });
    }
    return { nodes, edges };
  }

  function buildInitialState(): Init {
    const layout: PipelineLayout = { nodes: [], edges: [] };
    const eid = () => `e_${uid()}`;

    const dsId = 'datasource';
    layout.nodes.push({
      id: dsId,
      type: 'datasource',
      ref_id: source.id,
      data: {},
      x: 32,
      y: 200
    });

    const pipelines: PipelineState[] = [];
    ingestions.slice(0, 2).forEach((ing, idx) => {
      // Prefer the persisted canvas layout when it exists — it's the only
      // source that knows the actual node ids and the chain wiring (which
      // the legacy synthesis below hard-codes against the old Pipeline-
      // centric topology). Loading both side-by-side produces a duplicated
      // canvas: a synthesised baseline at fixed positions PLUS the
      // mergeLayoutFromIngestions overlay appending the saved n_xxxx nodes
      // verbatim because their ids don't match.
      const saved = loadPersistedLayout(ing.config_layout);
      if (saved) {
        // Adopt every saved node we haven't already added (de-dupe by id —
        // graph ingestions can share the datasource node across rows).
        const existing = new Set(layout.nodes.map((n) => n.id));
        for (const n of saved.nodes) {
          if (existing.has(n.id)) continue;
          layout.nodes.push(n);
          existing.add(n.id);
        }
        const existingEdges = new Set(
          layout.edges.map((e) => `${e.source}->${e.target_node_id}:${e.target_slot}`)
        );
        for (const e of saved.edges) {
          const key = `${e.source}->${e.target_node_id}:${e.target_slot}`;
          if (existingEdges.has(key)) continue;
          layout.edges.push(e);
          existingEdges.add(key);
        }
        // The saved layout owns the datasource position too; copy it onto
        // our stable `datasource` anchor node if a datasource entry exists.
        const savedDs = saved.nodes.find((n) => n.type === 'datasource');
        if (savedDs) {
          const ds = layout.nodes.find((n) => n.id === dsId);
          if (ds && savedDs.id !== dsId) {
            ds.x = savedDs.x;
            ds.y = savedDs.y;
          }
        }
        // Locate the pipeline node corresponding to *this* ingestion so the
        // PipelineState row references the right node id. We match on
        // ref_id first (most reliable across saves), then fall back to a
        // single pipeline node when there's only one.
        const pipelineNode =
          saved.nodes.find((n) => n.type === 'pipeline' && n.ref_id === ing.id) ??
          saved.nodes.find((n) => n.type === 'pipeline');
        if (!pipelineNode) {
          // Saved layout is missing its pipeline node — fall through to
          // legacy synthesis for this ingestion.
        } else {
          // Provider entries derived from saved provider nodes whose
          // ownership chain leads back to this ingestion's pipeline node.
          const providerEntries: ProviderEntry[] = [];
          for (const n of saved.nodes) {
            if (n.type !== 'provider') continue;
            // walk source → target_node_id transitively
            let current: string = n.id;
            let landed = false;
            for (let hop = 0; hop < 6; hop += 1) {
              const edge = saved.edges.find((e) => e.source === current);
              if (!edge) break;
              if (edge.target_node_id === pipelineNode.id) {
                landed = true;
                break;
              }
              current = edge.target_node_id;
            }
            if (!landed) continue;
            providerEntries.push({
              nodeId: n.id,
              kind:
                (n.data?.providerKind as 'llm' | 'embedding' | undefined) ??
                (ing.kind === 'graph' ? 'llm' : 'embedding'),
              ref: (n.ref_id as string | null) ?? ''
            });
          }
          pipelines.push({
            nodeId: pipelineNode.id,
            ingestionId: ing.id,
            props: propsFromIngestion(ing),
            policy: ing.ingestion_policy,
            providers: providerEntries,
            chunker: chunkerFromIngestion(ing),
            entityTypesText: entityTypesFromIngestion(ing),
            relationTypesText: relationTypesFromIngestion(ing),
            tableRows: tableRowsFromIngestion(ing),
            removed: false
          });
          return;
        }
      }

      // ---- Legacy fallback synthesis (no config_layout on the row) -----
      // Old topology: every component wires directly to the Pipeline node.
      // Used only for ingestions saved before the canvas started persisting
      // its layout (or when the persisted JSON is corrupt).
      const pipelineNodeId = `pipeline_${idx}`;
      layout.nodes.push({
        id: pipelineNodeId,
        type: 'pipeline',
        ref_id: ing.id,
        data: { kind: ing.kind },
        x: 320,
        y: 80 + idx * 280
      });
      layout.edges.push({
        id: eid(),
        source: pipelineNodeId,
        target_node_id: dsId,
        target_slot: idx === 0 ? 'pipeline_a' : 'pipeline_b'
      });

      const providerEntries: ProviderEntry[] = [];

      const policyNodeId = `policy_${idx}`;
      layout.nodes.push({
        id: policyNodeId,
        type: 'policy',
        ref_id: null,
        data: {},
        x: 600,
        y: 80 + idx * 280
      });
      layout.edges.push({
        id: eid(),
        source: policyNodeId,
        target_node_id: pipelineNodeId,
        target_slot: 'policy'
      });

      const primaryProviderKind: 'llm' | 'embedding' =
        ing.kind === 'graph' ? 'llm' : 'embedding';
      const primaryRef =
        primaryProviderKind === 'llm'
          ? ing.llm_provider_id ?? ''
          : ing.embedding_provider_id ?? '';
      const providerNodeId = `provider_${idx}_${primaryProviderKind}`;
      layout.nodes.push({
        id: providerNodeId,
        type: 'provider',
        ref_id: primaryRef || null,
        data: { providerKind: primaryProviderKind },
        x: 600,
        y: 170 + idx * 280
      });
      layout.edges.push({
        id: eid(),
        source: providerNodeId,
        target_node_id: pipelineNodeId,
        target_slot: 'provider'
      });
      providerEntries.push({
        nodeId: providerNodeId,
        kind: primaryProviderKind,
        ref: primaryRef
      });

      if (ing.kind === 'graph' && ing.embedding_provider_id) {
        const embNodeId = `provider_${idx}_embedding`;
        layout.nodes.push({
          id: embNodeId,
          type: 'provider',
          ref_id: ing.embedding_provider_id,
          data: { providerKind: 'embedding' },
          x: 600,
          y: 250 + idx * 280
        });
        layout.edges.push({
          id: eid(),
          source: embNodeId,
          target_node_id: pipelineNodeId,
          target_slot: 'provider'
        });
        providerEntries.push({
          nodeId: embNodeId,
          kind: 'embedding',
          ref: ing.embedding_provider_id
        });
      }

      if (ing.kind === 'rag') {
        const subId = `chunker_${idx}`;
        layout.nodes.push({
          id: subId, type: 'chunker', ref_id: null, data: {},
          x: 600, y: 0 + idx * 280
        });
        layout.edges.push({
          id: eid(),
          source: subId,
          target_node_id: pipelineNodeId,
          target_slot: 'subcomponent'
        });
      } else if (ing.kind === 'graph') {
        const subId = `semantic_${idx}`;
        layout.nodes.push({
          id: subId, type: 'semantic', ref_id: null, data: {},
          x: 600, y: 0 + idx * 280
        });
        layout.edges.push({
          id: eid(),
          source: subId,
          target_node_id: pipelineNodeId,
          target_slot: 'subcomponent'
        });
      } else if (ing.kind === 'tabular') {
        const subId = `table_mapper_${idx}`;
        layout.nodes.push({
          id: subId, type: 'table_mapper', ref_id: null, data: {},
          x: 600, y: 0 + idx * 280
        });
        layout.edges.push({
          id: eid(),
          source: subId,
          target_node_id: pipelineNodeId,
          target_slot: 'subcomponent'
        });
      }

      pipelines.push({
        nodeId: pipelineNodeId,
        ingestionId: ing.id,
        props: propsFromIngestion(ing),
        policy: ing.ingestion_policy,
        providers: providerEntries,
        chunker: chunkerFromIngestion(ing),
        entityTypesText: entityTypesFromIngestion(ing),
        relationTypesText: relationTypesFromIngestion(ing),
        tableRows: tableRowsFromIngestion(ing),
        removed: false
      });
    });

    return { layout, pipelines };
  }

  /** Merge persisted ``Ingestion.config_layout`` (per pipeline) into the
   *  synthesised baseline layout. The saved layout is authoritative for
   *  node positions and edge wiring whenever its ids match the seed; any
   *  unrecognised node id is appended verbatim (so future palette drops
   *  the user persisted still come back on reload).
   *
   *  Each saved layout describes only one pipeline's neighbourhood
   *  (pipeline node + its sub-nodes + its incoming edge from datasource).
   *  We overlay them in iteration order; the first one that mentions a
   *  given node id wins for position. */
  function mergeLayoutFromIngestions(base: PipelineLayout): PipelineLayout {
    const out: PipelineLayout = {
      nodes: base.nodes.map((n) => ({ ...n })),
      edges: base.edges.map((e) => ({ ...e }))
    };
    const nodeIndex = new Map(out.nodes.map((n, i) => [n.id, i] as const));
    const edgeKeys = new Set(
      out.edges.map((e) => `${e.source}->${e.target_node_id}:${e.target_slot}`)
    );

    for (const ing of ingestions) {
      const saved = ing.config_layout as
        | { nodes?: unknown[]; edges?: unknown[] }
        | null
        | undefined;
      if (!saved) continue;
      const savedNodes = Array.isArray(saved.nodes) ? saved.nodes : [];
      for (const raw of savedNodes) {
        if (!raw || typeof raw !== 'object') continue;
        const n = raw as Partial<PipelineNode> & { id?: unknown };
        if (typeof n.id !== 'string') continue;
        const at = nodeIndex.get(n.id);
        if (at !== undefined) {
          const current = out.nodes[at];
          if (typeof n.x === 'number') current.x = n.x;
          if (typeof n.y === 'number') current.y = n.y;
        } else if (typeof n.type === 'string') {
          out.nodes.push({
            id: n.id,
            type: n.type as PipelineNode['type'],
            ref_id: (n.ref_id as string | null | undefined) ?? null,
            data: (n.data as Record<string, unknown> | undefined) ?? {},
            x: typeof n.x === 'number' ? n.x : 0,
            y: typeof n.y === 'number' ? n.y : 0
          });
          nodeIndex.set(n.id, out.nodes.length - 1);
        }
      }
      const savedEdges = Array.isArray(saved.edges) ? saved.edges : [];
      for (const raw of savedEdges) {
        if (!raw || typeof raw !== 'object') continue;
        const e = raw as Record<string, unknown>;
        if (
          typeof e.id !== 'string' ||
          typeof e.source !== 'string' ||
          typeof e.target_node_id !== 'string' ||
          typeof e.target_slot !== 'string'
        ) continue;
        const key = `${e.source}->${e.target_node_id}:${e.target_slot}`;
        if (edgeKeys.has(key)) continue;
        // Only re-add edges that reference nodes we know about.
        if (!nodeIndex.has(e.source) || !nodeIndex.has(e.target_node_id)) continue;
        out.edges.push({
          id: e.id,
          source: e.source,
          target_node_id: e.target_node_id,
          target_slot: e.target_slot as PipelineEdge['target_slot']
        });
        edgeKeys.add(key);
      }
    }

    return out;
  }

  const initial: Init = buildInitialState();
  let layout = $state<PipelineLayout>(mergeLayoutFromIngestions(initial.layout));
  let pipelines = $state<PipelineState[]>(initial.pipelines);

  /** Rebuild the canvas + per-pipeline state from the current (post-save,
   *  reloaded) `data`. Called after a successful save so the page can stay on
   *  the canvas: created pipelines gain their new ingestion ids and deleted
   *  ones drop out, exactly as a fresh page load would have produced. */
  function reseedCanvasFromData() {
    const seeded = buildInitialState();
    layout = mergeLayoutFromIngestions(seeded.layout);
    pipelines = seeded.pipelines;
  }

  // Guards the "Delete pipelines" submit so a double-click can't fire twice.
  let deleting = $state(false);

  // ----- Helpers -------------------------------------------------------------
  function getPipelineByNodeId(pipelineNodeId: string): PipelineState | undefined {
    return pipelines.find((p) => p.nodeId === pipelineNodeId);
  }
  function pipelineForChildNode(childId: string): PipelineState | undefined {
    // Walk the ownership chain. The canvas wires components together
    // dependency-by-dependency (Provider→Policy→Pipeline; Sub→Provider→
    // Policy→Pipeline), so the immediate edge target is usually NOT the
    // pipeline. We follow source→target until we land on a pipeline.
    const pipelineId = walkToPipeline(childId, layout);
    if (!pipelineId) return undefined;
    return getPipelineByNodeId(pipelineId);
  }
  function providerName(id: string | null | undefined): string {
    if (!id) return '— none —';
    return providers.find((p) => p.id === id)?.name ?? '— missing —';
  }

  // ----- Canvas → state plumbing --------------------------------------------
  function handleLayoutChange(next: PipelineLayout) {
    const stillPresent = new Set(
      next.nodes.filter((n) => n.type === 'pipeline').map((n) => n.id)
    );
    const updated: PipelineState[] = [];
    for (const p of pipelines) {
      if (stillPresent.has(p.nodeId)) {
        updated.push(p);
        continue;
      }
      if (p.ingestionId) {
        updated.push({ ...p, removed: true });
      }
    }
    for (const node of next.nodes) {
      if (node.type !== 'pipeline') continue;
      if (updated.some((p) => p.nodeId === node.id)) continue;
      const k = (node.data?.kind as IngestionKind | undefined) ?? 'rag';
      updated.push({
        nodeId: node.id,
        ingestionId: null,
        props: defaultProps(k),
        policy: 'skip',
        providers: [],
        chunker: defaultChunker(),
        entityTypesText: '',
        relationTypesText: '',
        tableRows: [],
        removed: false
      });
    }
    const providerNodes = next.nodes.filter((n) => n.type === 'provider');
    const providerNodeIds = new Set(providerNodes.map((n) => n.id));
    const final = updated.map((p) => ({
      ...p,
      providers: p.providers.filter((pr) => providerNodeIds.has(pr.nodeId))
    }));
    for (const pn of providerNodes) {
      // Providers no longer wire directly to a Pipeline (chain is now
      // Provider → Policy → Pipeline). Walk the chain to find the owning
      // pipeline node id, then attach the provider entry to that state row.
      const pipelineId = walkToPipeline(pn.id, next);
      if (!pipelineId) continue;
      const owner = final.find((p) => p.nodeId === pipelineId);
      if (!owner) continue;
      if (owner.providers.some((pr) => pr.nodeId === pn.id)) continue;
      owner.providers.push({
        nodeId: pn.id,
        kind: (pn.data?.providerKind as 'llm' | 'embedding' | undefined) ?? 'embedding',
        ref: (pn.ref_id as string | null) ?? ''
      });
    }
    layout = next;
    pipelines = final;
  }

  // ----- Node settings dispatch ---------------------------------------------
  let policyEditingNodeId = $state<string | null>(null);
  let ingestorEditingNodeId = $state<string | null>(null);
  let providerEditingNodeId = $state<string | null>(null);
  let chunkerEditingNodeId = $state<string | null>(null);
  let semanticEditingNodeId = $state<string | null>(null);
  let tableMapperEditingNodeId = $state<string | null>(null);
  let datasourceModalOpen = $state(false);

  // ----- Data source flags (recursive) --------------------------------------
  // Hydrated from source.config; PATCHed back to /data/sources/{id} on save.
  // ``clean_text`` used to live here but has moved to the per-pipeline
  // Pipeline modal — it only makes sense for rag/graph kinds.
  const initialDataSourceConfig: DataSourceConfig = (() => {
    const cfg = (source.config ?? {}) as Record<string, unknown>;
    return { recursive: Boolean(cfg.recursive) };
  })();
  let dataSourceConfig = $state<DataSourceConfig>({ ...initialDataSourceConfig });

  /** Transient banner shown when the user tries to configure a sub-component
   *  that isn't wired to a Pipeline yet. The modal can't pick an owner so
   *  the edit would be silently dropped; this hint nudges the user to wire
   *  the connector first. Cleared on the next handleNodeSettings call. */
  let orphanWarning = $state<string | null>(null);

  function handleNodeSettings(node: PipelineNode) {
    orphanWarning = null;
    const requireOwner = (kind: string): boolean => {
      const owner = pipelineForChildNode(node.id);
      if (owner) return true;
      orphanWarning = `Wire this ${kind} node to a Pipeline first — drag from its
        left handle to the Pipeline's matching slot. Edits made on an unwired
        node can't be saved.`;
      return false;
    };
    switch (node.type) {
      case 'policy':
        if (requireOwner('Policy')) policyEditingNodeId = node.id;
        break;
      case 'pipeline':
        ingestorEditingNodeId = node.id;
        break;
      case 'provider':
        // Provider config (kind + ref) is stored on the node itself, so
        // the modal works even before the node is wired.
        providerEditingNodeId = node.id;
        break;
      case 'chunker':
        if (requireOwner('Chunker')) chunkerEditingNodeId = node.id;
        break;
      case 'semantic':
        if (requireOwner('Semantic')) semanticEditingNodeId = node.id;
        break;
      case 'table_mapper':
        if (requireOwner('Table Mapper')) tableMapperEditingNodeId = node.id;
        break;
      case 'datasource':
        datasourceModalOpen = true;
        break;
    }
  }

  function handleAddFromPalette(type: PipelineNodeType) {
    if (!canvas) return;
    canvas.addNode(type);
  }
  let canvas: Canvas | undefined = $state();

  // ----- Modal callbacks ----------------------------------------------------
  function updatePipeline(nodeId: string, patch: Partial<PipelineState>) {
    pipelines = pipelines.map((p) => (p.nodeId === nodeId ? { ...p, ...patch } : p));
  }
  function updatePipelineProps(nodeId: string, next: PipelineProps) {
    // Ruleset: a data source can carry at most 2 pipelines and the only
    // permitted mix is rag + graph. Two rag, two graph, two tabular, or any
    // combination involving tabular alongside another kind is blocked. The
    // check runs here (on kind change in the cog) because that's where the
    // user picks the kind — drop time still allows the placeholder Pipeline
    // node to land with its default 'rag' kind.
    const others = pipelines.filter((p) => p.nodeId !== nodeId);
    const clash = others.some((o) => {
      if (o.props.kind === next.kind) return true;
      // tabular cannot share a datasource with any other kind.
      if (next.kind === 'tabular' || o.props.kind === 'tabular') return true;
      return false;
    });
    if (clash) {
      orphanWarning =
        `Can't set this pipeline to '${next.kind}' — a data source may carry ` +
        `at most one of each kind, and tabular can't share with rag or graph.`;
      return;
    }

    // Detect whether this is the first kind selection on a "fresh" pipeline
    // node (no Policy wired yet). When true, auto-fan the companions:
    //   rag      → Policy + Provider(embedding) + Chunker
    //   graph    → Policy + Provider(llm) + Provider(embedding)
    //              (Semantic is added when the llm Provider is configured)
    //   tabular  → Policy + Provider(llm) + Table Mapper
    // Connectors go between dependencies, not back to the pipeline.
    const hasPolicyEdge = layout.edges.some(
      (e) => e.target_node_id === nodeId && e.target_slot === 'policy'
    );

    let nextLayout: PipelineLayout = {
      ...layout,
      nodes: layout.nodes.map((n) =>
        n.id === nodeId ? { ...n, data: { ...n.data, kind: next.kind } } : n
      )
    };
    let nextPipelines: PipelineState[] = pipelines;

    if (!hasPolicyEdge) {
      const fan = buildCompanionFan(nodeId, next.kind, nextLayout);
      nextLayout = fan.layout;
      // Mirror new Provider nodes into the pipeline state so the form
      // serialiser sees them (same shape as handleLayoutChange does on drop).
      nextPipelines = nextPipelines.map((p) =>
        p.nodeId === nodeId
          ? {
              ...p,
              providers: [
                ...p.providers,
                ...fan.providerEntries
              ]
            }
          : p
      );
    }

    layout = nextLayout;
    pipelines = nextPipelines.map((p) => (p.nodeId === nodeId ? { ...p, props: next } : p));
  }

  // ----- Auto-fan helpers ----------------------------------------------------
  /** Canvas node geometry constants. Kept in sync with the constants in
   *  Canvas.svelte (NODE_W=176, NODE_H=92, vertical gap ~24px). */
  const FAN_NODE_W = 176;
  const FAN_NODE_H = 92;
  const FAN_GAP_X = 40;
  const FAN_GAP_Y = 24;

  function uidNode() { return `n_${Math.random().toString(36).slice(2, 10)}`; }
  function uidEdge() { return `e_${Math.random().toString(36).slice(2, 10)}`; }

  /** Build the canonical companion graph for a given pipeline kind, anchored
   *  to the right of the pipeline node. Returns the updated layout plus a
   *  list of provider entries the page's `pipelines` state should mirror. */
  function buildCompanionFan(
    pipelineNodeId: string,
    kind: IngestionKind,
    l: PipelineLayout
  ): { layout: PipelineLayout; providerEntries: ProviderEntry[] } {
    const pipelineNode = l.nodes.find((n) => n.id === pipelineNodeId);
    if (!pipelineNode) return { layout: l, providerEntries: [] };

    const baseX = pipelineNode.x + FAN_NODE_W + FAN_GAP_X;
    const baseY = pipelineNode.y;

    const newNodes: PipelineNode[] = [];
    const newEdges: PipelineEdge[] = [];
    const providerEntries: ProviderEntry[] = [];

    // Lane 1 — Policy
    const policyId = uidNode();
    newNodes.push({
      id: policyId,
      type: 'policy',
      ref_id: null,
      data: {},
      x: baseX,
      y: baseY
    });
    newEdges.push({
      id: uidEdge(),
      source: policyId,
      target_node_id: pipelineNodeId,
      target_slot: 'policy'
    });

    // Lane 2 — Provider(s). graph gets two stacked vertically.
    const providerX = baseX + FAN_NODE_W + FAN_GAP_X;
    const providers: { kind: 'llm' | 'embedding'; y: number }[] =
      kind === 'graph'
        ? [
            { kind: 'llm',       y: baseY - (FAN_NODE_H + FAN_GAP_Y) / 2 },
            { kind: 'embedding', y: baseY + (FAN_NODE_H + FAN_GAP_Y) / 2 }
          ]
        : kind === 'tabular'
        ? [{ kind: 'llm',       y: baseY }]
        : [{ kind: 'embedding', y: baseY }];

    const providerIds: { id: string; kind: 'llm' | 'embedding' }[] = [];
    for (const p of providers) {
      const id = uidNode();
      newNodes.push({
        id,
        type: 'provider',
        ref_id: null,
        data: { providerKind: p.kind },
        x: providerX,
        y: p.y
      });
      newEdges.push({
        id: uidEdge(),
        source: id,
        target_node_id: policyId,
        target_slot: 'provider'
      });
      providerEntries.push({ nodeId: id, kind: p.kind, ref: '' });
      providerIds.push({ id, kind: p.kind });
    }

    // Lane 3 — Sub-component. rag → Chunker (off the embedding provider);
    //   tabular → Table Mapper (off the llm provider); graph → Semantic
    //   (off the llm provider). The llm provider kind is pre-set on the
    //   first provider during fan, so the Semantic component is attached
    //   here rather than waiting on a potentially-unfired onVariantChange.
    //   (updateProviderNodeKind still adds Semantic if the user later
    //   switches a graph provider to llm — covers the swap-kind case.)
    const subX = providerX + FAN_NODE_W + FAN_GAP_X;
    let subType: PipelineNodeType | null = null;
    let subOwnerProvider: { id: string; kind: 'llm' | 'embedding' } | undefined;
    if (kind === 'rag') {
      subType = 'chunker';
      subOwnerProvider = providerIds.find((p) => p.kind === 'embedding');
    } else if (kind === 'tabular') {
      subType = 'table_mapper';
      subOwnerProvider = providerIds.find((p) => p.kind === 'llm');
    } else if (kind === 'graph') {
      subType = 'semantic';
      subOwnerProvider = providerIds.find((p) => p.kind === 'llm');
    }
    if (subType && subOwnerProvider) {
      const subId = uidNode();
      const owner = providers.find((p) => p.kind === subOwnerProvider!.kind)!;
      newNodes.push({
        id: subId,
        type: subType,
        ref_id: null,
        data: {},
        x: subX,
        y: owner.y
      });
      newEdges.push({
        id: uidEdge(),
        source: subId,
        target_node_id: subOwnerProvider.id,
        target_slot: 'subcomponent'
      });
    }

    return {
      layout: {
        nodes: [...l.nodes, ...newNodes],
        edges: [...l.edges, ...newEdges]
      },
      providerEntries
    };
  }
  function updatePolicy(pipelineNodeId: string, value: IngestionPolicy) {
    updatePipeline(pipelineNodeId, { policy: value });
  }
  function updateProviderNodeKind(nodeId: string, kindNext: 'llm' | 'embedding') {
    let nextLayout: PipelineLayout = {
      ...layout,
      nodes: layout.nodes.map((n) =>
        n.id === nodeId
          ? { ...n, data: { ...n.data, providerKind: kindNext }, ref_id: null }
          : n
      )
    };

    // Auto-add Semantic when the provider's owning pipeline is `graph` and
    // the new kind is `llm` and no Semantic sub-component is wired to this
    // provider yet. embedding-kind providers don't get a sub-component on
    // graph (the kind is fed by the llm provider via the Semantic node).
    if (kindNext === 'llm') {
      const ownerPipelineId = walkToPipeline(nodeId, nextLayout);
      if (ownerPipelineId) {
        const ownerPipeline = pipelines.find((p) => p.nodeId === ownerPipelineId);
        const alreadyHasSub = nextLayout.edges.some(
          (e) => e.target_node_id === nodeId && e.target_slot === 'subcomponent'
        );
        if (ownerPipeline?.props.kind === 'graph' && !alreadyHasSub) {
          const provider = nextLayout.nodes.find((n) => n.id === nodeId);
          if (provider) {
            const semId = uidNode();
            nextLayout = {
              nodes: [
                ...nextLayout.nodes,
                {
                  id: semId,
                  type: 'semantic',
                  ref_id: null,
                  data: {},
                  x: provider.x + FAN_NODE_W + FAN_GAP_X,
                  y: provider.y
                }
              ],
              edges: [
                ...nextLayout.edges,
                {
                  id: uidEdge(),
                  source: semId,
                  target_node_id: nodeId,
                  target_slot: 'subcomponent'
                }
              ]
            };
          }
        }
      }
    }

    layout = nextLayout;
    pipelines = pipelines.map((p) => ({
      ...p,
      providers: p.providers.map((pr) =>
        pr.nodeId === nodeId ? { ...pr, kind: kindNext, ref: '' } : pr
      )
    }));
  }

  /** Walk the ownership chain (source → target_node_id) until we hit a
   *  Pipeline node. Mirror of Canvas.svelte's ownerPipelineId, repeated here
   *  because the page can't import private helpers from the component. */
  function walkToPipeline(nodeId: string, l: PipelineLayout): string | null {
    let current = nodeId;
    for (let i = 0; i < 6; i += 1) {
      const edge = l.edges.find((e) => e.source === current);
      if (!edge) return null;
      const host = l.nodes.find((n) => n.id === edge.target_node_id);
      if (!host) return null;
      if (host.type === 'pipeline') return host.id;
      current = host.id;
    }
    return null;
  }
  function updateProviderNodeRef(nodeId: string, ref: string) {
    layout = {
      ...layout,
      nodes: layout.nodes.map((n) =>
        n.id === nodeId ? { ...n, ref_id: ref || null } : n
      )
    };
    pipelines = pipelines.map((p) => ({
      ...p,
      providers: p.providers.map((pr) =>
        pr.nodeId === nodeId ? { ...pr, ref } : pr
      )
    }));
  }

  // ----- Labels for the canvas ----------------------------------------------
  const dataSourceName = $derived(source.name);
  const labels = $derived.by<Record<string, NodeLabel>>(() => {
    const out: Record<string, NodeLabel> = {};
    const pipelinesByNodeId = new Map(pipelines.map((p) => [p.nodeId, p]));
    for (const node of layout.nodes) {
      switch (node.type) {
        case 'datasource':
          // No `readOnly: true` — the datasource is movable on the canvas
          // and its position is persisted via config_layout. It's still
          // immutable in *value* (the linked source can't be relinked here),
          // but the node itself drags + has no cog (no `onNodeSettings`
          // handler for `datasource` exists in handleNodeSettings).
          out[node.id] = {
            title: 'Data source',
            subtitle: dataSourceName
          };
          break;
        case 'pipeline': {
          const state = pipelinesByNodeId.get(node.id);
          const k = state?.props.kind ?? ((node.data?.kind as string) ?? 'rag');
          const tag = state && state.ingestionId
            ? state.removed ? 'pending delete' : 'existing'
            : 'new';
          out[node.id] = {
            title: state?.props.name ? state.props.name : 'Pipeline',
            subtitle: `${k} · ${tag}`
          };
          break;
        }
        case 'policy': {
          const owner = pipelineForChildNode(node.id);
          out[node.id] = { title: 'Policy', subtitle: owner?.policy ?? 'unset' };
          break;
        }
        case 'provider': {
          const owner = pipelineForChildNode(node.id);
          const entry = owner?.providers.find((p) => p.nodeId === node.id);
          out[node.id] = {
            title: 'Provider',
            subtitle: `${entry?.kind ?? '—'} · ${providerName(entry?.ref ?? null)}`
          };
          break;
        }
        case 'chunker': {
          const owner = pipelineForChildNode(node.id);
          const c = owner?.chunker;
          out[node.id] = {
            title: 'Chunker',
            subtitle: c ? `${c.strategy} · ${c.size}/${c.overlap}` : 'unset'
          };
          break;
        }
        case 'semantic': {
          const owner = pipelineForChildNode(node.id);
          const entitiesTxt = owner?.entityTypesText ?? '';
          const relationsTxt = owner?.relationTypesText ?? '';
          const entityCount = entitiesTxt
            ? entitiesTxt.split(',').filter((s) => s.trim()).length
            : 0;
          const relationCount = relationsTxt
            ? relationsTxt.split(',').filter((s) => s.trim()).length
            : 0;
          out[node.id] = {
            title: 'Semantic',
            subtitle:
              entityCount === 0 && relationCount === 0
                ? 'no entity / relation types'
                : `${entityCount} entity · ${relationCount} relation`
          };
          break;
        }
        case 'table_mapper': {
          const owner = pipelineForChildNode(node.id);
          const n = owner?.tableRows.length ?? 0;
          out[node.id] = {
            title: 'Table Mapper',
            subtitle: `${n} table${n === 1 ? '' : 's'}`
          };
          break;
        }
      }
    }
    return out;
  });

  const pipelineKinds = $derived.by<Record<string, 'rag' | 'graph' | 'tabular'>>(() => {
    const out: Record<string, 'rag' | 'graph' | 'tabular'> = {};
    for (const p of pipelines) {
      out[p.nodeId] = p.props.kind;
    }
    return out;
  });

  // ----- Pre-save validation -------------------------------------------------
  // The pipeline can only be saved after a passing check; any canvas edit
  // invalidates the last result (see the $effect below), so Save re-locks.
  let checkResult = $state<CheckResult | null>(null);

  function countTableRows(rows: TableRow[]): number {
    return rows.filter(
      (r) => r.file.trim() && r.label.trim() && r.primaryKey.trim()
    ).length;
  }

  function buildCheckInput(): PipelineCheckInput {
    const ownerByNode: Record<string, string | undefined> = {};
    for (const n of layout.nodes) {
      if (n.type === 'datasource' || n.type === 'pipeline') continue;
      ownerByNode[n.id] = walkToPipeline(n.id, layout) ?? undefined;
    }
    const rows: PipelineCheckRow[] = pipelines.map((p) => ({
      nodeId: p.nodeId,
      kind: p.props.kind,
      name: p.props.name,
      removed: p.removed,
      providers: p.providers.map((pr) => ({ kind: pr.kind, ref: pr.ref })),
      chunker: {
        strategy: p.chunker.strategy,
        size: p.chunker.size,
        overlap: p.chunker.overlap
      },
      tableCount: countTableRows(p.tableRows)
    }));
    return { layout, pipelines: rows, ownerByNode };
  }

  function runCheck() {
    checkResult = checkPipelineCanvas(buildCheckInput());
  }

  const checkPassed = $derived(checkResult?.ok === true);

  // Invalidate the check whenever the canvas or per-pipeline config changes,
  // so a stale "OK" can't be used to save an edited-since pipeline.
  $effect(() => {
    // Touch the reactive sources we validate over.
    void layout;
    void pipelines;
    // Untracked write — clearing checkResult must not retrigger this effect.
    untrack(() => {
      if (checkResult !== null) checkResult = null;
    });
  });

  // ----- Modal binding helpers ----------------------------------------------
  const policyOwner = $derived(
    policyEditingNodeId ? pipelineForChildNode(policyEditingNodeId) : undefined
  );
  const ingestorTargetPipeline = $derived(
    ingestorEditingNodeId ? getPipelineByNodeId(ingestorEditingNodeId) : undefined
  );
  const providerOwner = $derived(
    providerEditingNodeId ? pipelineForChildNode(providerEditingNodeId) : undefined
  );
  /** Provider modal needs to work whether the Provider node is wired to a
   *  pipeline yet or not — orphan provider edits must still show + save the
   *  user's selection. We read from the cached pipeline-owner entry when it
   *  exists (the canvas registers entries on wire-up) and otherwise fall
   *  back to the node's own ``ref_id`` + ``data.providerKind``. */
  const providerEntry = $derived.by<
    { kind: 'llm' | 'embedding'; ref: string } | null
  >(() => {
    if (!providerEditingNodeId) return null;
    const owned = providerOwner?.providers.find(
      (pr) => pr.nodeId === providerEditingNodeId
    );
    if (owned) return { kind: owned.kind, ref: owned.ref };
    const node = layout.nodes.find((n) => n.id === providerEditingNodeId);
    if (!node) return null;
    const k = (node.data?.providerKind as 'llm' | 'embedding' | undefined) ?? 'embedding';
    return { kind: k, ref: (node.ref_id as string | null) ?? '' };
  });
  const chunkerOwner = $derived(
    chunkerEditingNodeId ? pipelineForChildNode(chunkerEditingNodeId) : undefined
  );
  const semanticOwner = $derived(
    semanticEditingNodeId ? pipelineForChildNode(semanticEditingNodeId) : undefined
  );
  const tableMapperOwner = $derived(
    tableMapperEditingNodeId ? pipelineForChildNode(tableMapperEditingNodeId) : undefined
  );

  // ----- Serialise per-pipeline form fragments ------------------------------
  function buildTablesJson(rows: TableRow[]): string {
    const seen = new Set<string>();
    const out: Record<string, unknown> = {};
    for (const r of rows) {
      const file = r.file.trim();
      const label = r.label.trim();
      const pk = r.primaryKey.trim();
      if (!file || !label || !pk) continue;
      if (seen.has(label)) continue;
      seen.add(label);
      const nodeProps = r.nodePropertiesText
        .split(',')
        .map((v) => v.trim())
        .filter(Boolean);
      const spec: Record<string, unknown> = { label, primary_key: pk };
      if (nodeProps.length) spec.node_properties = nodeProps;
      const fks: Record<string, unknown>[] = [];
      for (const fk of r.foreignKeys) {
        const column = fk.column.trim();
        const target = fk.target.trim();
        const edge = fk.edge.trim();
        if (!column || !target || !edge) continue;
        fks.push({ ...fk.extras, column, target, edge, direction: fk.direction });
      }
      if (fks.length) spec.foreign_keys = fks;
      out[file] = spec;
    }
    return JSON.stringify(out);
  }

  /** Find every node directly wired *into* a Pipeline node, plus the
   *  Datasource the Pipeline wires *to*. Used to (a) gate which fields
   *  get emitted on save and (b) carve out a per-pipeline layout subset. */
  function neighbourhoodOf(pipelineNodeId: string): {
    nodes: PipelineNode[];
    edges: PipelineEdge[];
    incomingByType: Record<string, PipelineNode[]>;
  } {
    // Walk the entire dependency chain that lands on this Pipeline. Each
    // edge is source(child) → target_node_id(host); to find descendants we
    // expand the host set by adding any node whose edge target is already in
    // the set. Loop until the set stops growing. The Datasource the
    // Pipeline wires to is included via the outgoing edge too.
    const descendantIds = new Set<string>([pipelineNodeId]);
    let grew = true;
    while (grew) {
      grew = false;
      for (const e of layout.edges) {
        if (descendantIds.has(e.target_node_id) && !descendantIds.has(e.source)) {
          descendantIds.add(e.source);
          grew = true;
        }
      }
    }
    const outgoing = layout.edges.filter((e) => e.source === pipelineNodeId);
    const nodeIds = new Set<string>(descendantIds);
    for (const e of outgoing) nodeIds.add(e.target_node_id);
    const nodes = layout.nodes.filter((n) => nodeIds.has(n.id));

    // incomingByType: every descendant grouped by its node type. Callers use
    // this to pluck e.g. all Provider nodes that ultimately belong to this
    // pipeline, regardless of whether their immediate host is a Policy or
    // the Pipeline itself.
    const incomingByType: Record<string, PipelineNode[]> = {};
    for (const id of descendantIds) {
      if (id === pipelineNodeId) continue;
      const node = layout.nodes.find((n) => n.id === id);
      if (!node) continue;
      (incomingByType[node.type] ??= []).push(node);
    }

    const edges = layout.edges.filter(
      (e) => nodeIds.has(e.source) || nodeIds.has(e.target_node_id)
    );
    return { nodes, edges, incomingByType };
  }

  function pipelineFormFragment(p: PipelineState, idx: number): Record<string, string> {
    const prefix = `pipeline_${idx}__`;

    // Removed pipelines: emit only the bookkeeping fields. The save action
    // takes the DELETE branch on `_removed=true` and never reads the rest.
    if (p.removed) {
      return {
        [`${prefix}_ingestion_id`]: p.ingestionId ?? '',
        [`${prefix}_removed`]: 'true',
        [`${prefix}data_source_id`]: source.id,
        [`${prefix}kind`]: p.props.kind,
        [`${prefix}name`]: p.props.name ?? '',
        [`${prefix}ingestion_policy`]: p.policy,
        [`${prefix}share_prepared_docs`]: 'false',
        [`${prefix}embedding_provider_id`]: '',
        [`${prefix}llm_provider_id`]: '',
        [`${prefix}collection_id`]: '',
        [`${prefix}classification`]: '',
        [`${prefix}chunker_strategy`]: 'character',
        [`${prefix}chunker_size`]: '1000',
        [`${prefix}chunker_overlap`]: '150',
        [`${prefix}chunker_breakpoint_percentile`]: '95',
        [`${prefix}chunker_language`]: 'en',
        [`${prefix}chunker_tokenizer_provider_id`]: '',
        [`${prefix}chunker_embedding_provider_id`]: '',
        [`${prefix}entity_types`]: '',
        [`${prefix}relation_types`]: '',
        [`${prefix}tables`]: '',
        [`${prefix}config`]: '',
        [`${prefix}config_layout`]: ''
      };
    }

    const hood = neighbourhoodOf(p.nodeId);
    // Derive provider mapping from the canvas itself rather than the cached
    // `pipelines[i].providers` list — that cache only tracks provider nodes
    // that were wired at registration time, so orphan-then-wired providers
    // would otherwise drop their value on save.
    const wiredProviderNodes = hood.incomingByType['provider'] ?? [];
    const providerById = (kind: 'llm' | 'embedding'): string => {
      const node = wiredProviderNodes.find(
        (pn) => (pn.data?.providerKind as string | undefined) === kind
      );
      return (node?.ref_id as string | null | undefined) ?? '';
    };
    const llm = providerById('llm');
    const embedding = providerById('embedding');

    // Pipeline-owned layout subset: this pipeline's node + wired neighbours
    // + the Datasource node it wires *to* (already included via outgoing).
    // We replicate the datasource entry across each pipeline so its position
    // round-trips no matter which ingestion was saved last.
    const layoutPayload = JSON.stringify({
      nodes: hood.nodes.map((n) => ({
        id: n.id,
        type: n.type,
        ref_id: n.ref_id,
        data: n.data,
        x: n.x,
        y: n.y
      })),
      edges: hood.edges.map((e) => ({
        id: e.id,
        source: e.source,
        target_node_id: e.target_node_id,
        target_slot: e.target_slot
      }))
    });

    // clean_text only applies to the text-shaped kinds (rag/graph); tabular
    // has its own non-text path and ignores it.
    const usesCleanText = p.props.kind !== 'tabular';

    return {
      [`${prefix}_ingestion_id`]: p.ingestionId ?? '',
      [`${prefix}_removed`]: 'false',
      [`${prefix}data_source_id`]: source.id,
      [`${prefix}kind`]: p.props.kind,
      [`${prefix}name`]: p.props.name,
      [`${prefix}ingestion_policy`]: p.policy,
      [`${prefix}share_prepared_docs`]: p.props.sharedDocs ? 'true' : 'false',
      // Provider fields gated by canvas presence — if no Provider node is
      // wired into this pipeline, we send empty strings and the backend
      // record drops the link.
      [`${prefix}embedding_provider_id`]: embedding,
      [`${prefix}llm_provider_id`]: llm,
      // Collection + classification are governance fields and apply to EVERY
      // kind, including tabular (its typed nodes/edges carry collection_id).
      // clean_text stays rag/graph-only.
      [`${prefix}collection_id`]: p.props.collectionId,
      [`${prefix}classification`]: p.props.classification,
      [`${prefix}clean_text`]: usesCleanText ? (p.props.cleanText ? 'true' : 'false') : '',
      // Chunker / semantic / tables fields always emit per-kind. The
      // sub-component node on the canvas is a visual cue, not a gate; the
      // backend always expects chunker config when kind=rag, etc.
      [`${prefix}chunker_strategy`]: p.chunker.strategy,
      [`${prefix}chunker_size`]: p.chunker.size,
      [`${prefix}chunker_overlap`]: p.chunker.overlap,
      [`${prefix}chunker_breakpoint_percentile`]: p.chunker.breakpointPercentile,
      [`${prefix}chunker_language`]: p.chunker.language,
      [`${prefix}chunker_tokenizer_provider_id`]: p.chunker.tokenizerProviderId,
      [`${prefix}chunker_embedding_provider_id`]: p.chunker.embeddingProviderId,
      [`${prefix}entity_types`]: p.entityTypesText,
      [`${prefix}relation_types`]: p.relationTypesText,
      [`${prefix}tables`]:
        p.props.kind === 'tabular' ? buildTablesJson(p.tableRows) : '',
      [`${prefix}config`]: '',
      [`${prefix}config_layout`]: layoutPayload
    };
  }

  const formFragments = $derived(
    pipelines.flatMap((p, idx) => Object.entries(pipelineFormFragment(p, idx)))
  );

  /** Top-level form fields covering the data-source flags. The save action
   *  picks these up and PATCHes /data/sources/{id} alongside the pipeline
   *  multiplex. Naming: ``datasource_*`` so the action can distinguish
   *  them from the ``pipeline_<i>__*`` blocks. */
  const datasourceFragments = $derived<[string, string][]>([
    ['datasource_recursive', dataSourceConfig.recursive ? 'true' : 'false']
  ]);
</script>

<svelte:head>
  <title>Edit pipelines · {source.name} · Vantage</title>
</svelte:head>

<ConsoleShell {navitems} activeId="pipelines">
  <header class="page-header">
    <div class="page-header-text stack-2">
      <p class="eyebrow">
        <a class="breadcrumb-link" href="/pipelines">Pipelines</a>
        <span aria-hidden="true">→ {source.name}</span>
      </p>
      <h1 class="page-title">{source.name}</h1>
      <p class="page-lead muted">
        One canvas per data source. Drag a Pipeline node to add a rag/graph/tabular
        run; the cog on a Pipeline opens its type and properties. Remove a
        Pipeline node to delete that ingestion on save.
      </p>
    </div>
    <div class="page-header-action">
      <button class="ghost-button" type="button" onclick={runCheck}>Check pipeline</button>
      <form
        method="POST"
        action="?/save"
        use:enhance={() => {
          return async ({ update, result }) => {
            await update();
            // The save now stays on the canvas (no redirect). Any non-failure
            // result means the rows were committed (`success` = "Saved.",
            // `warning` = committed with a soft notice), so re-seed the canvas
            // from the freshly-loaded data — otherwise a newly-created pipeline
            // keeps its null id and a second Save would POST it again, creating
            // a duplicate. Hard failures (`result.type === 'failure'`) leave
            // the canvas untouched so the user can fix and retry.
            if (result.type === 'success') {
              reseedCanvasFromData();
            }
          };
        }}
      >
        {#each formFragments as [name, value] (name)}
          <input type="hidden" {name} {value} />
        {/each}
        {#each datasourceFragments as [name, value] (name)}
          <input type="hidden" {name} {value} />
        {/each}
        <button
          class="primary-button accent"
          type="submit"
          disabled={!checkPassed}
          title={checkPassed
            ? 'Save the pipeline'
            : 'Run “Check pipeline” and resolve all issues before saving.'}
        >Save</button>
      </form>
      <a class="ghost-button" href="/pipelines">List</a>
      <form
        method="POST"
        action="?/deletepipelines"
        class="delete-form"
        use:enhance={({ cancel }) => {
          const n = ingestions.length;
          const ok = confirm(
            `Delete all ${n} pipeline(s) for '${source.name}'? ` +
              `The data source itself is not removed. This cannot be undone.`
          );
          if (!ok) {
            cancel();
            return;
          }
          deleting = true;
          return async ({ update }) => {
            await update();
            deleting = false;
          };
        }}
      >
        <button
          class="ghost-button delete-button"
          type="submit"
          disabled={ingestions.length === 0 || deleting}
          title={ingestions.length > 0
            ? `Delete all ${ingestions.length} pipeline(s) for this data source`
            : 'No saved pipelines to delete'}
        >{deleting ? 'Deleting…' : 'Delete'}</button>
      </form>
    </div>
  </header>

  {#if checkResult}
    {#if checkResult.ok}
      <div class="check-banner ok" role="status">
        <strong>Check passed.</strong> The pipeline is valid and ready to save.
      </div>
    {:else}
      <div class="check-banner issues" role="alert">
        <strong>
          {checkResult.issues.filter((i) => i.severity === 'error').length}
          issue{checkResult.issues.filter((i) => i.severity === 'error').length === 1 ? '' : 's'} found.
        </strong>
        Resolve these before saving:
        <ul class="check-issue-list">
          {#each checkResult.issues as issue (issue.message)}
            <li class={`check-issue ${issue.severity}`}>{issue.message}</li>
          {/each}
        </ul>
      </div>
    {/if}
  {/if}

  {#if form?.message}
    <!-- Full-width banner outside the page-header-action row so long
         backend errors wrap instead of pushing Cancel/Save off-screen. -->
    {@const status = (form as { status?: string }).status}
    <div
      class="save-banner"
      class:success={status === 'success'}
      class:warning={status === 'warning'}
      class:error={status !== 'warning' && status !== 'success'}
      role={status === 'success' ? 'status' : 'alert'}
    >{form.message}</div>
  {/if}

  {#if orphanWarning}
    <div class="orphan-banner" role="status">
      {orphanWarning}
      <button class="orphan-banner-dismiss" type="button" aria-label="Dismiss" onclick={() => (orphanWarning = null)}>×</button>
    </div>
  {/if}

  <section class="builder-layout">
    <Palette
      activeKind={null}
      onAdd={handleAddFromPalette}
    />
    <Canvas
      bind:this={canvas}
      layout={layout}
      labels={labels}
      pipelineKinds={pipelineKinds}
      onChange={handleLayoutChange}
      onNodeSettings={handleNodeSettings}
    />
  </section>
</ConsoleShell>

<PolicyModal
  open={policyEditingNodeId !== null}
  value={policyOwner?.policy ?? 'skip'}
  onClose={() => (policyEditingNodeId = null)}
  onChange={(next) => {
    if (policyOwner) updatePolicy(policyOwner.nodeId, next);
  }}
/>

<IngestorModal
  open={ingestorEditingNodeId !== null}
  value={ingestorTargetPipeline?.props ?? defaultProps('rag')}
  collections={collections}
  locked={!!ingestorTargetPipeline?.ingestionId}
  showRuntimeFields={(ingestorTargetPipeline?.props.kind ?? 'rag') !== 'tabular'}
  onClose={() => (ingestorEditingNodeId = null)}
  onChange={(next) => {
    if (ingestorEditingNodeId) updatePipelineProps(ingestorEditingNodeId, next);
  }}
  onCollectionsChanged={() => void invalidateAll()}
/>

<ProviderModal
  open={providerEditingNodeId !== null}
  variant={(providerEntry?.kind ?? 'llm') as 'llm' | 'embedding'}
  value={providerEntry?.ref ?? ''}
  providers={providers}
  onClose={() => (providerEditingNodeId = null)}
  onVariantChange={(next) => {
    if (providerEditingNodeId) updateProviderNodeKind(providerEditingNodeId, next);
  }}
  onChange={(next) => {
    if (providerEditingNodeId) updateProviderNodeRef(providerEditingNodeId, next);
  }}
/>

<ChunkerModal
  open={chunkerEditingNodeId !== null}
  value={chunkerOwner?.chunker ?? defaultChunker()}
  providers={providers}
  onClose={() => (chunkerEditingNodeId = null)}
  onChange={(next) => {
    if (chunkerOwner) updatePipeline(chunkerOwner.nodeId, { chunker: next });
  }}
/>

<SemanticModal
  open={semanticEditingNodeId !== null}
  value={semanticOwner?.entityTypesText ?? ''}
  relationValue={semanticOwner?.relationTypesText ?? ''}
  onClose={() => (semanticEditingNodeId = null)}
  onChange={(next) => {
    if (semanticOwner) updatePipeline(semanticOwner.nodeId, { entityTypesText: next });
  }}
  onRelationChange={(next) => {
    if (semanticOwner) updatePipeline(semanticOwner.nodeId, { relationTypesText: next });
  }}
/>

<TableMapperModal
  open={tableMapperEditingNodeId !== null}
  rows={tableMapperOwner?.tableRows ?? []}
  onClose={() => (tableMapperEditingNodeId = null)}
  onChange={(next) => {
    if (tableMapperOwner) updatePipeline(tableMapperOwner.nodeId, { tableRows: next });
  }}
/>

<DataSourceModal
  open={datasourceModalOpen}
  sourceName={source.name}
  value={dataSourceConfig}
  onClose={() => (datasourceModalOpen = false)}
  onChange={(next) => (dataSourceConfig = next)}
/>

<style>
  .page-header {
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto;
    align-items: end;
    gap: var(--space-4);
    margin-bottom: var(--space-6);
  }
  .page-header-text { min-width: 0; }
  .page-header-action {
    display: flex;
    align-items: center;
    gap: var(--space-3);
    flex-shrink: 0;
  }
  /* Destructive control kept visually apart from the primary Save cluster. */
  .delete-form {
    display: inline-flex;
    margin: 0 var(--space-3) 0 0;
  }
  .delete-button {
    color: var(--color-danger);
    border-color: color-mix(in srgb, var(--color-danger) 40%, var(--color-border));
  }
  .delete-button:hover:not(:disabled) {
    background: color-mix(in srgb, var(--color-danger) 10%, var(--color-surface));
    border-color: var(--color-danger);
  }
  .delete-button:disabled {
    opacity: 0.5;
    cursor: not-allowed;
  }
  .breadcrumb-link {
    color: var(--color-text-secondary);
    text-decoration: none;
  }
  .breadcrumb-link:hover { color: var(--color-text-primary); }
  .page-lead { margin: 0; font-size: 14px; }
  /* Save-action result banner. Lives below the page header (full width)
     so long backend errors wrap cleanly instead of stretching the
     header-action row and shoving Cancel / Save off-screen. */
  .save-banner {
    margin-bottom: var(--space-4);
    padding: var(--space-3) var(--space-4);
    border-radius: var(--radius-md);
    font-size: 14px;
    line-height: 1.5;
    /* Long error details (e.g. "Unknown data source config fields…")
       can exceed any single line; ensure they wrap, including
       continuous strings without spaces. */
    overflow-wrap: anywhere;
    word-break: break-word;
    white-space: pre-wrap;
  }
  .save-banner.success {
    background: color-mix(in srgb, var(--color-success) 12%, white);
    color: color-mix(in srgb, var(--color-success) 85%, var(--color-text-primary));
    border: 1px solid color-mix(in srgb, var(--color-success) 30%, transparent);
  }
  .save-banner.error {
    background: color-mix(in srgb, var(--color-danger) 10%, white);
    color: var(--color-danger);
    border: 1px solid color-mix(in srgb, var(--color-danger) 30%, transparent);
  }
  .save-banner.warning {
    background: color-mix(in srgb, var(--color-warning) 12%, white);
    color: color-mix(in srgb, var(--color-warning) 80%, var(--color-text-primary));
    border: 1px solid color-mix(in srgb, var(--color-warning) 30%, transparent);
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
  .orphan-banner {
    margin-bottom: var(--space-3);
    padding: var(--space-3) var(--space-4);
    border: 1px solid color-mix(in srgb, var(--color-warning) 30%, var(--color-border));
    border-radius: var(--radius-md);
    background: color-mix(in srgb, var(--color-warning) 10%, var(--color-surface));
    color: var(--color-text-primary);
    font-size: 13px;
    display: flex;
    align-items: flex-start;
    justify-content: space-between;
    gap: var(--space-3);
  }
  .orphan-banner-dismiss {
    flex-shrink: 0;
    border: none;
    background: transparent;
    color: var(--color-text-secondary);
    font-size: 18px;
    line-height: 1;
    cursor: pointer;
    padding: 0 6px;
  }
  .orphan-banner-dismiss:hover { color: var(--color-text-primary); }

  .builder-layout {
    display: grid;
    /* Palette column trimmed by 30% (280 → 196px) to give the canvas more room. */
    grid-template-columns: 196px minmax(0, 1fr);
    gap: var(--space-4);
    min-height: 640px;
    margin-bottom: var(--space-6);
  }
  @media (max-width: 880px) {
    .builder-layout { grid-template-columns: 1fr; }
  }
</style>
