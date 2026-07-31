/**
 * Pipeline canvas validation.
 *
 * Pure, client-side check run before a pipeline can be saved. Operates on the
 * live canvas state (nodes/edges + the per-pipeline config rows) and returns
 * a list of issues. The editor gates Save on a passing (zero-issue) result.
 *
 * Topology (left → right):
 *   [Datasource] → [Pipeline (rag|graph|tabular)] → {Policy, Provider, Sub}
 *
 * Per-kind requirements:
 *   rag      → an *embedding* Provider  + a Chunker      sub-component
 *   graph    → an *llm*       Provider  + a Semantic     sub-component
 *   tabular  → a Table Mapper sub-component (providers optional)
 */

import type {
  PipelineLayout,
  PipelineNode,
  PipelineNodeType
} from '$lib/types/ingestionbuilder';

export type CheckSeverity = 'error' | 'warning';

export type CheckIssue = {
  severity: CheckSeverity;
  /** Human-readable problem. */
  message: string;
  /** Node the issue is anchored to, when applicable (for future highlighting). */
  nodeId?: string;
};

export type CheckResult = {
  ok: boolean;
  issues: CheckIssue[];
};

/** Minimal view of a pipeline's config the check needs. Mirrors the page's
 *  PipelineState without dragging the whole type in. */
export type PipelineCheckRow = {
  nodeId: string;
  kind: 'rag' | 'graph' | 'tabular';
  name: string;
  removed: boolean;
  /** Providers wired to this pipeline, with their resolved ref selection. */
  providers: { kind: 'llm' | 'embedding'; ref: string }[];
  /** Chunker (rag): the embedder it will use, plus numeric window. */
  chunker?: { strategy: string; size: string; overlap: string };
  /** Tabular: number of fully-specified table mappings. */
  tableCount?: number;
};

export type PipelineCheckInput = {
  layout: PipelineLayout;
  pipelines: PipelineCheckRow[];
  /** node.id → owning pipeline node.id, for orphan detection. A node with no
   *  entry here (other than datasource/pipeline) is unwired. */
  ownerByNode: Record<string, string | undefined>;
};

/** Sub-component node type → the pipeline kind it belongs to. */
const SUB_KIND: Partial<Record<PipelineNodeType, 'rag' | 'graph' | 'tabular'>> = {
  chunker: 'rag',
  semantic: 'graph',
  table_mapper: 'tabular'
};

const SUB_LABEL: Record<string, string> = {
  chunker: 'Chunker',
  semantic: 'Semantic',
  table_mapper: 'Table Mapper'
};

const KIND_LABEL: Record<string, string> = {
  rag: 'RAG',
  graph: 'Graph',
  tabular: 'Tabular'
};

function isPositiveInt(value: string): boolean {
  const n = Number(value);
  return Number.isInteger(n) && n > 0;
}

function isNonNegativeInt(value: string): boolean {
  const n = Number(value);
  return Number.isInteger(n) && n >= 0;
}

/**
 * Validate the pipeline canvas. Returns `{ ok, issues }`; `ok` is true only
 * when there are zero error-severity issues. Warnings don't block saving but
 * are surfaced.
 */
export function checkPipelineCanvas(input: PipelineCheckInput): CheckResult {
  const { layout, pipelines, ownerByNode } = input;
  const issues: CheckIssue[] = [];

  const nodesById = new Map(layout.nodes.map((n) => [n.id, n]));
  const nodesByType = (type: PipelineNodeType) =>
    layout.nodes.filter((n) => n.type === type);

  // --- 1. Datasource present (exactly one) ---------------------------------
  const datasources = nodesByType('datasource');
  if (datasources.length === 0) {
    issues.push({ severity: 'error', message: 'No data source on the canvas.' });
  } else if (datasources.length > 1) {
    issues.push({
      severity: 'error',
      message: `Only one data source is allowed; found ${datasources.length}.`
    });
  }

  // --- 2. At least one (non-removed) pipeline ------------------------------
  const active = pipelines.filter((p) => !p.removed);
  if (active.length === 0) {
    issues.push({
      severity: 'error',
      message: 'Add at least one pipeline (rag, graph, or tabular).'
    });
  }

  // --- 3. Duplicate pipeline kinds -----------------------------------------
  const kindCounts = new Map<string, number>();
  for (const p of active) {
    kindCounts.set(p.kind, (kindCounts.get(p.kind) ?? 0) + 1);
  }
  for (const [kind, count] of kindCounts) {
    if (count > 1) {
      issues.push({
        severity: 'error',
        message: `Duplicate ${KIND_LABEL[kind] ?? kind} pipelines (${count}). Each kind may appear once per data source.`
      });
    }
  }

  // --- 4. Per-pipeline structural + compatibility + config -----------------
  for (const p of active) {
    const label = p.name?.trim() || `${KIND_LABEL[p.kind] ?? p.kind} pipeline`;

    // Display name set.
    if (!p.name?.trim()) {
      issues.push({
        severity: 'error',
        nodeId: p.nodeId,
        message: `${KIND_LABEL[p.kind] ?? p.kind} pipeline is missing a display name.`
      });
    }

    // Sub-components wired to this pipeline, by type.
    const subTypes = (['chunker', 'semantic', 'table_mapper'] as PipelineNodeType[]).filter(
      (t) =>
        layout.nodes.some(
          (n) => n.type === t && ownerByNode[n.id] === p.nodeId
        )
    );

    // 4a. Incompatible sub-components (e.g. tabular sub on a rag pipeline).
    for (const t of subTypes) {
      const requires = SUB_KIND[t];
      if (requires && requires !== p.kind) {
        issues.push({
          severity: 'error',
          nodeId: p.nodeId,
          message: `${SUB_LABEL[t]} can't be combined with a ${KIND_LABEL[p.kind] ?? p.kind} pipeline — it belongs to a ${KIND_LABEL[requires]} pipeline.`
        });
      }
    }

    // 4b. Required sub-component present for the kind.
    const requiredSub = (Object.keys(SUB_KIND) as PipelineNodeType[]).find(
      (t) => SUB_KIND[t] === p.kind
    );
    if (requiredSub && !subTypes.includes(requiredSub)) {
      issues.push({
        severity: 'error',
        nodeId: p.nodeId,
        message: `${label} needs a ${SUB_LABEL[requiredSub]} component wired to it.`
      });
    }

    // 4c. Provider requirements per kind.
    const providerKinds = new Set(p.providers.map((pr) => pr.kind));
    if (p.kind === 'rag' && !providerKinds.has('embedding')) {
      issues.push({
        severity: 'error',
        nodeId: p.nodeId,
        message: `${label} needs an embedding provider.`
      });
    }
    if (p.kind === 'graph' && !providerKinds.has('llm')) {
      issues.push({
        severity: 'error',
        nodeId: p.nodeId,
        message: `${label} needs an LLM provider.`
      });
    }

    // 4d. Duplicate provider kinds on one pipeline.
    const seenProviderKinds = new Set<string>();
    for (const pr of p.providers) {
      if (seenProviderKinds.has(pr.kind)) {
        issues.push({
          severity: 'error',
          nodeId: p.nodeId,
          message: `${label} has two ${pr.kind} providers; only one of each kind is allowed.`
        });
      }
      seenProviderKinds.add(pr.kind);
      // 4e. Provider must have a selection.
      if (!pr.ref?.trim()) {
        issues.push({
          severity: 'error',
          nodeId: p.nodeId,
          message: `${label} has a ${pr.kind} provider with no model selected.`
        });
      }
    }

    // 4f. Chunker numeric config (rag).
    if (p.kind === 'rag' && p.chunker) {
      const { strategy, size, overlap } = p.chunker;
      // Semantic chunking is size-less; other strategies need a window.
      if (strategy !== 'semantic') {
        if (!isPositiveInt(size)) {
          issues.push({
            severity: 'error',
            nodeId: p.nodeId,
            message: `${label}: chunk size must be a positive whole number.`
          });
        }
        if (!isNonNegativeInt(overlap)) {
          issues.push({
            severity: 'error',
            nodeId: p.nodeId,
            message: `${label}: chunk overlap must be zero or a positive whole number.`
          });
        } else if (isPositiveInt(size) && Number(overlap) >= Number(size)) {
          issues.push({
            severity: 'error',
            nodeId: p.nodeId,
            message: `${label}: chunk overlap (${overlap}) must be smaller than the chunk size (${size}).`
          });
        }
      }
    }

    // 4g. Tabular needs at least one fully-specified table mapping.
    if (p.kind === 'tabular' && (p.tableCount ?? 0) === 0) {
      issues.push({
        severity: 'error',
        nodeId: p.nodeId,
        message: `${label} has no table mappings configured.`
      });
    }
  }

  // --- 5. Orphan (unwired) nodes -------------------------------------------
  // Policy / Provider / sub-component nodes that aren't owned by any pipeline.
  const ownableTypes: PipelineNodeType[] = [
    'policy',
    'provider',
    'chunker',
    'semantic',
    'table_mapper'
  ];
  for (const node of layout.nodes) {
    if (!ownableTypes.includes(node.type)) continue;
    if (!ownerByNode[node.id]) {
      issues.push({
        severity: 'error',
        nodeId: node.id,
        message: `A ${labelForType(node)} node is not wired to any pipeline.`
      });
    }
  }

  // A pipeline node not connected to the datasource is also orphaned.
  if (datasources.length === 1) {
    const dsId = datasources[0].id;
    const pipelineConnectedToDs = new Set(
      layout.edges
        .filter((e) => e.target_node_id === dsId)
        .map((e) => e.source)
    );
    for (const p of active) {
      const node = nodesById.get(p.nodeId);
      if (node && !pipelineConnectedToDs.has(p.nodeId)) {
        issues.push({
          severity: 'error',
          nodeId: p.nodeId,
          message: `${p.name?.trim() || (KIND_LABEL[p.kind] ?? p.kind) + ' pipeline'} is not connected to the data source.`
        });
      }
    }
  }

  const ok = issues.every((i) => i.severity !== 'error');
  return { ok, issues };
}

function labelForType(node: PipelineNode): string {
  return SUB_LABEL[node.type] ?? node.type.charAt(0).toUpperCase() + node.type.slice(1);
}
