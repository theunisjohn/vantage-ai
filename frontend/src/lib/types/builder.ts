/** Component palette types — what the user can drop on the canvas. */
export type BuilderNodeType =
  | 'data_source'
  | 'skill'
  | 'ai_provider'
  | 'prompt'
  | 'retriever'
  | 'reranker'
  | 'enhancer'
  | 'guardrail';

/** Connection slots on the Agent node.
 *
 *  `guardrail_input` runs before the agent sees the user message;
 *  `guardrail_output` runs over the agent's final response. The two slots
 *  bracket the agent visually (top + bottom) and accept independent
 *  guardrail components. */
export type AgentSlot =
  | 'data_source'
  | 'skill'
  | 'ai_provider'
  | 'prompt'
  | 'retriever'
  | 'guardrail_input'
  | 'guardrail_output';

export type BuilderNode = {
  id: string;
  type: BuilderNodeType;
  /** UUID of the linked entity (provider, skill, data source, prompt).
   *  For capability nodes (retriever/reranker/enhancer/guardrail) this is
   *  the slot variant (e.g. "rag" for retriever) or null. */
  ref_id: string | null;
  /** Role of a `prompt` node for this workspace: system | preamble |
   *  classifier. Lives on the node (and is persisted on the workspace↔prompt
   *  link) so the same prompt can be reused under different roles without
   *  duplicating it in the palette. Undefined for non-prompt nodes; defaults
   *  to "system" when a prompt node is dropped. */
  prompt_type?: string;
  /** For `ai_provider` nodes only: marks the agent's default provider (the
   *  one used as the agent LLM). Multiple providers can be wired to the
   *  agent; exactly one is the default. Undefined/false for the rest and for
   *  all non-provider nodes. */
  is_default?: boolean;
  x: number;
  y: number;
};

/** An edge either targets the agent's named slot, or another node on the
 *  canvas. The latter is used for the enhancer, which attaches to a rag
 *  retriever rather than the agent. */
export type BuilderEdge =
  | {
      id: string;
      source: string;          // BuilderNode.id
      target: 'agent';
      target_slot: AgentSlot;
    }
  | {
      id: string;
      source: string;          // BuilderNode.id
      target: 'node';
      target_node_id: string;  // BuilderNode.id of the receiving node
    };

export type BuilderLayout = {
  nodes: BuilderNode[];
  edges: BuilderEdge[];
  /** Persisted agent-block position. When absent, the canvas defaults to
   *  anchoring the agent to the top-right of the viewport (legacy
   *  behavior). Once the user drags it, the explicit coords win. */
  agent?: { x: number; y: number };
};
