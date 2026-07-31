/**
 * Agent canvas validation.
 *
 * Pure, client-side check run before an agent can be published.
 * Operates on the live builder layout (nodes + edges) and returns a list of
 * issues. Saving is always allowed; the editor gates only Publish on a passing
 * (zero-error) result.
 *
 * Topology: an Agent node with named slots —
 *   guardrail_input, data_source, ai_provider, prompt, skill,
 *   retriever (multi: up to one rag / graph / tabular), guardrail_output
 * — plus enhancer/reranker capability nodes that attach to a *rag* retriever
 * (node→node edges), not to the agent.
 */

import type {
  BuilderLayout,
  BuilderNode,
  BuilderNodeType,
  AgentSlot
} from '$lib/types/builder';

export type CheckSeverity = 'error' | 'warning';

export type CheckIssue = {
  severity: CheckSeverity;
  message: string;
  nodeId?: string;
};

export type CheckResult = {
  ok: boolean;
  issues: CheckIssue[];
};

export type AgentCheckInput = {
  layout: BuilderLayout;
  /** Agent display name — validated for presence. */
  agentName: string;
};

const NODE_LABEL: Record<BuilderNodeType, string> = {
  data_source: 'Data source',
  skill: 'Skill',
  ai_provider: 'AI provider',
  prompt: 'Prompt',
  retriever: 'Retriever',
  reranker: 'Reranker',
  enhancer: 'Enhancer',
  guardrail: 'Guardrail'
};

/** Slots that accept at most one wired component (mirrors the canvas). */
const SINGLE_SLOTS: Set<AgentSlot> = new Set([
  'guardrail_input',
  'guardrail_output'
]);

const RETRIEVER_VARIANT_LABEL: Record<string, string> = {
  rag: 'RAG',
  graph: 'Graph',
  tabular: 'Tabular'
};

/** Node types that need a ref_id selection when present on the canvas. */
const REF_REQUIRED: Set<BuilderNodeType> = new Set([
  'ai_provider',
  'data_source',
  'skill',
  'prompt'
]);

/**
 * Validate the agent canvas. Returns `{ ok, issues }`; `ok` is true only when
 * there are zero error-severity issues. Warnings surface but don't block.
 */
export function checkAgentCanvas(input: AgentCheckInput): CheckResult {
  const { layout, agentName } = input;
  const issues: CheckIssue[] = [];

  const nodeById = new Map(layout.nodes.map((n) => [n.id, n] as const));

  // Edges to the agent, grouped by slot; and node→node edges (enhancer/reranker).
  const agentEdges = layout.edges.filter((e) => e.target === 'agent');
  const nodeEdges = layout.edges.filter((e) => e.target === 'node');

  const wiredBySlot = new Map<AgentSlot, BuilderNode[]>();
  for (const e of agentEdges) {
    const src = nodeById.get(e.source);
    if (!src) continue;
    const list = wiredBySlot.get(e.target_slot) ?? [];
    list.push(src);
    wiredBySlot.set(e.target_slot, list);
  }
  const wiredNodeIds = new Set<string>([
    ...agentEdges.map((e) => e.source),
    ...nodeEdges.flatMap((e) => [e.source, e.target_node_id])
  ]);

  // --- 1. Agent name -------------------------------------------------------
  if (!agentName?.trim()) {
    issues.push({ severity: 'error', message: 'The agent needs a name.' });
  }

  // --- 2. Required components ----------------------------------------------
  // At least one AI provider is mandatory, and exactly one of the wired
  // providers must be flagged as the default (the agent LLM). Several
  // providers may be attached; the default is a per-node flag, not the slot.
  const wiredProviders = (wiredBySlot.get('ai_provider') ?? []).filter(
    (n) => n.type === 'ai_provider'
  );
  if (wiredProviders.length === 0) {
    issues.push({
      severity: 'error',
      message: 'No AI provider wired — the agent needs a completion provider.'
    });
  } else {
    const defaults = wiredProviders.filter((n) => n.is_default === true);
    if (defaults.length === 0) {
      issues.push({
        severity: 'error',
        message:
          'No default AI provider — mark one provider as default in its settings.'
      });
    } else if (defaults.length > 1) {
      issues.push({
        severity: 'error',
        message: `Only one AI provider can be the default, but ${defaults.length} are marked.`
      });
    }
  }
  // A prompt is required.
  if ((wiredBySlot.get('prompt') ?? []).length === 0) {
    issues.push({
      severity: 'error',
      message: 'No prompt wired to the agent.'
    });
  }
  // If any retriever is present, retrieval needs at least one data source.
  const retrievers = (wiredBySlot.get('retriever') ?? []).filter(
    (n) => n.type === 'retriever'
  );
  const dataSourcesWired = (wiredBySlot.get('data_source') ?? []).filter(
    (n) => n.type === 'data_source'
  );
  if (retrievers.length > 0 && dataSourcesWired.length === 0) {
    issues.push({
      severity: 'error',
      message:
        'A retriever is wired but no data source is — retrieval has nothing to read from.'
    });
  }

  // --- 3. Single-slot cardinality ------------------------------------------
  for (const slot of SINGLE_SLOTS) {
    const list = wiredBySlot.get(slot) ?? [];
    if (list.length > 1) {
      issues.push({
        severity: 'error',
        message: `Slot "${slot}" accepts one component but has ${list.length}.`
      });
    }
  }

  // --- 4. Duplicate retriever variants -------------------------------------
  const seenVariants = new Set<string>();
  for (const r of retrievers) {
    const variant = r.ref_id ?? '';
    if (!variant) {
      issues.push({
        severity: 'error',
        nodeId: r.id,
        message: 'A retriever has no variant (rag / graph / tabular) set.'
      });
      continue;
    }
    if (seenVariants.has(variant)) {
      issues.push({
        severity: 'error',
        nodeId: r.id,
        message: `Duplicate ${RETRIEVER_VARIANT_LABEL[variant] ?? variant} retriever — each variant may appear once.`
      });
    }
    seenVariants.add(variant);
  }

  // --- 5. Enhancer / Reranker attachment -----------------------------------
  // Both attach to a *rag* retriever via a node→node edge. Flag any that
  // dangle or land on a non-rag retriever.
  for (const node of layout.nodes) {
    if (node.type !== 'enhancer' && node.type !== 'reranker') continue;
    const attach = nodeEdges.find((e) => e.source === node.id);
    if (!attach) {
      issues.push({
        severity: 'error',
        nodeId: node.id,
        message: `${NODE_LABEL[node.type]} is not attached to a RAG retriever.`
      });
      continue;
    }
    const target = nodeById.get(attach.target_node_id);
    if (!target || target.type !== 'retriever' || target.ref_id !== 'rag') {
      issues.push({
        severity: 'error',
        nodeId: node.id,
        message: `${NODE_LABEL[node.type]} must attach to a RAG retriever${
          target ? `, not a ${target.type === 'retriever' ? (RETRIEVER_VARIANT_LABEL[target.ref_id ?? ''] ?? 'non-RAG') + ' retriever' : NODE_LABEL[target.type]}` : ''
        }.`
      });
    }
  }

  // --- 6. Orphans (unwired component nodes) --------------------------------
  // Every component node should be wired: to a slot, or (enhancer/reranker)
  // to a retriever. ai_provider is exempt — extra providers may sit unwired on
  // the canvas as non-default options (see buildPayload).
  for (const node of layout.nodes) {
    if (node.type === 'ai_provider') continue;
    if (!wiredNodeIds.has(node.id)) {
      issues.push({
        severity: 'error',
        nodeId: node.id,
        message: `A ${NODE_LABEL[node.type]} node is not wired to anything.`
      });
    }
  }

  // --- 7. Ref selection on wired entity nodes ------------------------------
  for (const node of layout.nodes) {
    if (!REF_REQUIRED.has(node.type)) continue;
    if (!wiredNodeIds.has(node.id)) continue; // orphan already reported above
    if (!node.ref_id) {
      issues.push({
        severity: 'error',
        nodeId: node.id,
        message: `A wired ${NODE_LABEL[node.type]} node has no selection.`
      });
    }
  }

  const ok = issues.every((i) => i.severity !== 'error');
  return { ok, issues };
}
