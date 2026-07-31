/**
 * Type definitions for the pipeline canvas (datasource-scoped).
 *
 * Topology (left → right):
 *   [Datasource]  ──→  [Pipeline #1]  ──→  {Policy, Provider, Chunker|Semantic|TableMapper}
 *               └────→ [Pipeline #2]  ──→  {…}
 *
 *  - `Datasource` is the single linked data source — the canvas anchor.
 *    Max 1 on the canvas. Its outbound slot accepts up to 2 Pipeline nodes.
 *  - `Pipeline` represents one ingestion row (kind: rag / graph / tabular).
 *    Per-pipeline props (Display Name, Shared Docs, Classification,
 *    Collection) live on the Pipeline node itself — open via the cog. Its
 *    outbound slots accept Policy, Provider, and the kind-specific
 *    sub-component (Chunker, Semantic, Table Mapper).
 */

export type PipelineNodeType =
  | 'datasource'
  | 'pipeline'
  | 'policy'
  | 'provider'
  | 'chunker'
  | 'semantic'
  | 'table_mapper';

export type PipelineNode = {
  id: string;
  type: PipelineNodeType;
  /** Foreign-key reference, when applicable. For provider nodes this is
   *  the chosen provider id; for `datasource` it's the data source id;
   *  for `pipeline` it's the ingestion-row id (or null when the node is a
   *  staged-but-unsaved pipeline). Others store config in `data`. */
  ref_id: string | null;
  /** Free-form per-node configuration. Recognised keys:
   *    - `kind`           on `pipeline`  → 'rag' | 'graph' | 'tabular'
   *    - `providerKind`   on `provider`  → 'llm' | 'embedding'
   *    - `pendingDelete`  on `pipeline`  → true if removed in the UI but
   *                                        not yet PATCH'd (currently
   *                                        unused; remove-by-pull from
   *                                        layout is the source of truth) */
  data: Record<string, unknown>;
  x: number;
  y: number;
};

/** Slots an edge can target. Every edge is `node → node` plus a slot key
 *  identifying *which* port on the target the source attaches to.
 *
 *  The Datasource exposes two distinct pipeline ports along its bottom edge
 *  — `pipeline_a` and `pipeline_b` — so the canvas reads as "up to two
 *  pipelines can hang off this datasource". Each port accepts a single
 *  Pipeline source. */
export type PipelineSlot =
  | 'pipeline_a'      // outbound from Datasource → Pipeline (slot 1)
  | 'pipeline_b'      // outbound from Datasource → Pipeline (slot 2)
  | 'policy'          // outbound from a Pipeline
  | 'provider'        // outbound from a Pipeline
  | 'subcomponent';   // outbound from a Pipeline (for chunker/semantic/table_mapper)

export type PipelineEdge = {
  id: string;
  source: string;          // PipelineNode.id (the component on the right)
  target_node_id: string;  // PipelineNode.id (the host on the left)
  target_slot: PipelineSlot;
};

export type PipelineLayout = {
  nodes: PipelineNode[];
  edges: PipelineEdge[];
};
