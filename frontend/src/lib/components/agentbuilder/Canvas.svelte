<script lang="ts">
  import type {
    AgentSlot,
    BuilderEdge,
    BuilderNode,
    BuilderNodeType
  } from '$lib/types/builder';

  type RefOption = { id: string; label: string; sublabel?: string };

  type Props = {
    nodes: BuilderNode[];
    edges: BuilderEdge[];
    refOptions: Record<string, RefOption[]>;
    /** Bumps when the parent hands in a new `nodes`/`edges` set (load, undo). */
    layoutVersion: number;
    /** Title shown on the agent block (typically workspace.name). */
    agentTitle: string;
    /** Persisted agent position. When undefined, the agent auto-anchors to
     *  the top-right of the viewport until the user drags it. */
    agentPosition?: { x: number; y: number } | null;
    onChange: (
      nodes: BuilderNode[],
      edges: BuilderEdge[],
      agent: { x: number; y: number } | null,
    ) => void;
    onAgentClick: () => void;
    /** Per-node settings-icon click. Currently used by the prompt node to open
     *  the Prompt Library modal. */
    onNodeSettings?: (node: BuilderNode) => void;
  };

  let {
    nodes,
    edges,
    refOptions,
    layoutVersion,
    agentTitle,
    agentPosition = null,
    onChange,
    onAgentClick,
    onNodeSettings
  }: Props = $props();

  // --- Local mutable copies so this component owns drag/move state. ----------
  let localNodes = $state<BuilderNode[]>([]);
  let localEdges = $state<BuilderEdge[]>([]);
  /** Once the user drags the agent, the explicit position wins over the
   *  viewport-anchored default. Null means "auto-anchor right". */
  let agentPos = $state<{ x: number; y: number } | null>(null);

  // Reset when the parent says the layout changed (id changed, save reload).
  $effect(() => {
    void layoutVersion;
    localNodes = nodes.map((n) => ({ ...n }));
    localEdges = edges.map((e) => ({ ...e }));
    agentPos = agentPosition ? { ...agentPosition } : null;
  });

  function emit() {
    onChange(
      localNodes.map((n) => ({ ...n })),
      localEdges.map((e) => ({ ...e })),
      agentPos ? { ...agentPos } : null,
    );
  }

  // --- Constants -------------------------------------------------------------
  const NODE_W = 200;
  const NODE_H = 76;
  /** Role → highlight color for the prompt node's initial badge (S/P/C).
   *  Keep in sync with PROMPT_ROLES in PromptLibraryModal.svelte. */
  const PROMPT_ROLE_COLORS: Record<string, string> = {
    system: '#6366f1',
    preamble: '#10b981',
    classifier: '#ec4899'
  };

  /** AI provider nodes carry the extra "Default" badge and a longer model
   *  label, so they get 15% more body than the standard node. */
  const AI_PROVIDER_NODE_H = Math.round(NODE_H * 1.15);

  /** Rendered height of a node. Prompt nodes lost their two dropdowns (the
   *  role badge + name row fits the standard body), so every node is NODE_H
   *  apart from ai_provider; the function stays so edge/connector midpoint
   *  math has one source. */
  function nodeHeight(node: BuilderNode): number {
    return node.type === 'ai_provider' ? AI_PROVIDER_NODE_H : NODE_H;
  }
  const AGENT_W = 208;
  const AGENT_PADDING_X = 20;
  const AGENT_PADDING_Y = 24;
  const AGENT_HEADER_H = 64;
  const SLOT_H = 43;
  const SLOTS_TOP_PAD = 8;
  const GRID = 20;

  const SLOTS: { key: AgentSlot; label: string }[] = [
    { key: 'guardrail_input', label: 'Guardrail (input)' },
    { key: 'data_source', label: 'Data source' },
    { key: 'ai_provider', label: 'AI provider' },
    { key: 'prompt', label: 'Prompt' },
    { key: 'skill', label: 'Skill' },
    { key: 'retriever', label: 'Retriever' },
    { key: 'guardrail_output', label: 'Guardrail (output)' }
  ];

  /** Which palette node types are compatible with which agent slot. */
  const SLOT_ALLOWED: Record<AgentSlot, BuilderNodeType[]> = {
    data_source: ['data_source'],
    ai_provider: ['ai_provider'],
    prompt: ['prompt'],
    skill: ['skill'],
    retriever: ['retriever'],
    guardrail_input: ['guardrail'],
    guardrail_output: ['guardrail']
  };

  /** Slots that accept at most one wired component.
   *  Retriever is intentionally multi: up to three retrievers
   *  (one per variant rag/graph/tabular) may connect. AI provider is also
   *  multi: several providers can be attached to the agent, with exactly one
   *  flagged as the default (the agent LLM) via its props modal. */
  const SINGLE_SLOTS: Set<AgentSlot> = new Set([
    'guardrail_input',
    'guardrail_output'
  ]);

  let canvasEl: HTMLDivElement | undefined = $state();
  let canvasW = $state(800);
  let canvasH = $state(600);

  // Zoom is a CSS transform on the inner .canvas-stage wrapper; the dotted
  // background and the zoom controls themselves live on the outer .canvas
  // so they stay fixed. Every pointer-math site below divides client-relative
  // coords by `zoom` so node-drag and drop placement stay accurate.
  const ZOOM_MIN = 0.5;
  const ZOOM_MAX = 2.0;
  const ZOOM_STEP = 0.1;
  let zoom = $state(1);

  function clampZoom(value: number): number {
    return Math.max(ZOOM_MIN, Math.min(ZOOM_MAX, Math.round(value * 100) / 100));
  }

  function zoomIn() {
    zoom = clampZoom(zoom + ZOOM_STEP);
  }

  function zoomOut() {
    zoom = clampZoom(zoom - ZOOM_STEP);
  }

  function zoomReset() {
    zoom = 1;
  }

  function onCanvasWheel(event: WheelEvent) {
    // Ctrl/Cmd + wheel zooms the canvas. Without the modifier the page
    // can still scroll normally, which is the expected canvas-tool gesture.
    if (!event.ctrlKey && !event.metaKey) return;
    event.preventDefault();
    if (event.deltaY < 0) zoomIn();
    else zoomOut();
  }

  $effect(() => {
    if (!canvasEl) return;
    const ro = new ResizeObserver(() => {
      if (!canvasEl) return;
      canvasW = canvasEl.clientWidth;
      canvasH = canvasEl.clientHeight;
    });
    ro.observe(canvasEl);
    canvasW = canvasEl.clientWidth;
    canvasH = canvasEl.clientHeight;
    return () => ro.disconnect();
  });

  const agentH = $derived(
    AGENT_HEADER_H + AGENT_PADDING_Y * 2 + SLOTS_TOP_PAD + SLOTS.length * SLOT_H
  );
  /** Default agent position: anchored to the top-right of the viewport. The
   *  user's dragged position (when set) wins over this default. */
  const defaultAgentX = $derived(Math.max(canvasW - AGENT_W - 32, 320));
  const defaultAgentY = 32;
  const agentX = $derived(agentPos ? agentPos.x : defaultAgentX);
  const agentY = $derived(agentPos ? agentPos.y : defaultAgentY);

  // --- Stage sizing — drives the scroll container ---------------------------
  // The stage grows to contain every node, the agent panel, and a small
  // pan margin past the right/bottom edges. The viewport size is always
  // included so an empty / small layout still fills the visible area.
  const STAGE_MARGIN = 200;
  const stageContentW = $derived.by<number>(() => {
    let maxX = agentX + AGENT_W;
    for (const n of localNodes) {
      const right = n.x + NODE_W;
      if (right > maxX) maxX = right;
    }
    return Math.max(canvasW, maxX + STAGE_MARGIN);
  });
  const stageContentH = $derived.by<number>(() => {
    let maxY = agentY + agentH;
    for (const n of localNodes) {
      const bottom = n.y + nodeHeight(n);
      if (bottom > maxY) maxY = bottom;
    }
    return Math.max(canvasH, maxY + STAGE_MARGIN);
  });

  /** Translate a client (viewport-space) pointer event into stage coordinates,
   *  accounting for canvas scroll position and the current zoom level. */
  function clientToStage(event: { clientX: number; clientY: number }): {
    x: number;
    y: number;
  } {
    if (!canvasEl) return { x: 0, y: 0 };
    const rect = canvasEl.getBoundingClientRect();
    return {
      x: (event.clientX - rect.left + canvasEl.scrollLeft) / zoom,
      y: (event.clientY - rect.top + canvasEl.scrollTop) / zoom
    };
  }

  function snap(v: number): number {
    return Math.round(v / GRID) * GRID;
  }

  function nodeColor(type: BuilderNodeType): string {
    switch (type) {
      case 'data_source': return '#3b82f6';
      case 'skill': return '#8b5cf6';
      case 'ai_provider': return '#10b981';
      case 'prompt': return '#f59e0b';
      case 'retriever': return '#ec4899';
      case 'reranker': return '#f43f5e';
      case 'enhancer': return '#06b6d4';
      case 'guardrail': return '#eab308';
    }
  }

  /** True when this AI-provider node is flagged as the agent's default (the
   *  provider used as the agent LLM). Several providers may be wired to the
   *  agent at once; the default is chosen via the node's props modal, not by
   *  which one is wired. */
  function isDefaultProvider(node: BuilderNode): boolean {
    return node.type === 'ai_provider' && node.is_default === true;
  }

  function nodeLabel(type: BuilderNodeType): string {
    switch (type) {
      case 'data_source': return 'Data source';
      case 'skill': return 'Skill';
      case 'ai_provider': return 'AI provider';
      case 'prompt': return 'Prompt';
      case 'retriever': return 'Retriever';
      case 'reranker': return 'Reranker';
      case 'enhancer': return 'Enhancer';
      case 'guardrail': return 'Guardrail';
    }
  }

  // --- Drag move of an existing node ----------------------------------------
  type DragMoveState = {
    nodeId: string;
    offsetX: number;
    offsetY: number;
  };
  let dragMove: DragMoveState | null = null;

  function onNodePointerDown(event: PointerEvent, node: BuilderNode) {
    if (!canvasEl) return;
    if (event.button !== 0) return;
    if ((event.target as HTMLElement).closest('.connector')) return;
    if ((event.target as HTMLElement).closest('select')) return;
    const p = clientToStage(event);
    dragMove = {
      nodeId: node.id,
      offsetX: p.x - node.x,
      offsetY: p.y - node.y
    };
    (event.currentTarget as HTMLElement).setPointerCapture(event.pointerId);
    event.preventDefault();
  }

  function onNodePointerMove(event: PointerEvent) {
    if (!dragMove || !canvasEl) return;
    const p = clientToStage(event);
    const x = snap(p.x - dragMove.offsetX);
    const y = snap(p.y - dragMove.offsetY);
    const idx = localNodes.findIndex((n) => n.id === dragMove!.nodeId);
    if (idx === -1) return;
    // Clamp only against the origin and the agent panel's left edge — the
    // stage grows past the viewport to absorb anything we move into, and the
    // scroll container will surface scrollbars when content overflows.
    localNodes[idx] = {
      ...localNodes[idx],
      x: Math.max(0, Math.min(x, agentX - NODE_W - 8)),
      y: Math.max(0, y)
    };
  }

  function onNodePointerUp(event: PointerEvent) {
    if (!dragMove) return;
    (event.currentTarget as HTMLElement).releasePointerCapture(event.pointerId);
    dragMove = null;
    emit();
  }

  // --- Drag move of the agent block -----------------------------------------
  // Tracks the pointer down location so a small movement still counts as a
  // click (header opens the drawer). Beyond the threshold the gesture is
  // treated as a drag and the header click is swallowed in capture phase.
  const AGENT_DRAG_THRESHOLD = 4;
  type AgentDrag = {
    offsetX: number;
    offsetY: number;
    startX: number;
    startY: number;
    moved: boolean;
  };
  let agentDrag = $state<AgentDrag | null>(null);

  /** Set true at the end of a drag that actually moved the agent. Consumed
   *  by the next header click so the drawer doesn't open after a drag. */
  let agentJustDragged = false;
  /** Element the pointer was captured on; needed to release on pointerup. */
  let agentDragCaptor: HTMLElement | null = null;

  function onAgentPointerDown(event: PointerEvent) {
    if (!canvasEl) return;
    if (event.button !== 0) return;
    // Slot ports drive the connection logic; never start a drag from one.
    if ((event.target as HTMLElement).closest('.slot-port')) return;
    const p = clientToStage(event);
    agentDrag = {
      offsetX: p.x - agentX,
      offsetY: p.y - agentY,
      startX: event.clientX,
      startY: event.clientY,
      moved: false
    };
    // NOTE: do not setPointerCapture here. Capturing on the outer block
    // would redirect the click from the inner header button to the div,
    // breaking the click-to-open-drawer flow. We promote to pointer
    // capture only once the gesture exceeds the drag threshold.
  }

  function onAgentPointerMove(event: PointerEvent) {
    if (!agentDrag || !canvasEl) return;
    const dx = event.clientX - agentDrag.startX;
    const dy = event.clientY - agentDrag.startY;
    if (!agentDrag.moved && Math.hypot(dx, dy) < AGENT_DRAG_THRESHOLD) return;
    if (!agentDrag.moved) {
      // Crossed the threshold — promote to a real drag. Take pointer
      // capture now so move/up keep firing even if the cursor leaves the
      // block, and remember the captor for release on pointerup.
      agentDragCaptor = event.currentTarget as HTMLElement;
      try {
        agentDragCaptor.setPointerCapture(event.pointerId);
      } catch {
        // Some browsers throw if the pointer was already released; ignore.
      }
    }
    agentDrag.moved = true;
    const p = clientToStage(event);
    agentPos = {
      x: Math.max(0, snap(p.x - agentDrag.offsetX)),
      y: Math.max(0, snap(p.y - agentDrag.offsetY))
    };
  }

  function onAgentPointerUp(event: PointerEvent) {
    if (!agentDrag) return;
    if (agentDragCaptor) {
      try {
        agentDragCaptor.releasePointerCapture(event.pointerId);
      } catch {
        // Ignore — capture may already have been released by the browser.
      }
      agentDragCaptor = null;
    }
    const moved = agentDrag.moved;
    agentDrag = null;
    if (moved) {
      agentJustDragged = true;
      emit();
    }
  }

  function onAgentHeaderClickCapture(event: MouseEvent) {
    if (agentJustDragged) {
      event.preventDefault();
      event.stopPropagation();
      agentJustDragged = false;
    }
  }

  // --- Drag-to-connect from a node's right-side connector --------------------
  type Connecting = {
    sourceNodeId: string;
    sourceType: BuilderNodeType;
    /** Current pointer position (canvas-relative) for the rubber-band line. */
    x: number;
    y: number;
  };
  let connecting = $state<Connecting | null>(null);

  function nodeConnectorPoint(node: BuilderNode): { x: number; y: number } {
    return { x: node.x + NODE_W, y: node.y + nodeHeight(node) / 2 };
  }

  /** Return the canvas-space endpoint for an edge's target — either an
   *  agent slot port, or the centre of another node (currently only used
   *  for enhancer → retriever links). */
  function edgeTargetPoint(edge: BuilderEdge): { x: number; y: number } | null {
    if (edge.target === 'agent') {
      return slotConnectorPoint(edge.target_slot);
    }
    const node = localNodes.find((n) => n.id === edge.target_node_id);
    if (!node) return null;
    return { x: node.x, y: node.y + nodeHeight(node) / 2 };
  }

  function slotConnectorPoint(slotKey: AgentSlot): { x: number; y: number } {
    const idx = SLOTS.findIndex((s) => s.key === slotKey);
    // Line up with the slot's vertical center. Slot list starts after the
    // header + the top padding inside the agent body.
    const y =
      agentY +
      AGENT_HEADER_H +
      AGENT_PADDING_Y +
      SLOTS_TOP_PAD +
      idx * SLOT_H +
      SLOT_H / 2;
    return { x: agentX, y };
  }

  function onConnectorPointerDown(event: PointerEvent, node: BuilderNode) {
    if (!canvasEl) return;
    if (event.button !== 0) return;
    event.stopPropagation();
    const p = clientToStage(event);
    connecting = {
      sourceNodeId: node.id,
      sourceType: node.type,
      x: p.x,
      y: p.y
    };
    (event.currentTarget as HTMLElement).setPointerCapture(event.pointerId);
    event.preventDefault();
  }

  function onConnectorPointerMove(event: PointerEvent) {
    if (!connecting || !canvasEl) return;
    const p = clientToStage(event);
    connecting = {
      ...connecting,
      x: p.x,
      y: p.y
    };
  }

  function onConnectorPointerUp(event: PointerEvent) {
    if (!connecting) return;
    const target = document.elementFromPoint(event.clientX, event.clientY);
    const slotEl = target?.closest('[data-agent-slot]') as HTMLElement | null;
    const nodeEl = target?.closest('[data-node-id]') as HTMLElement | null;
    if (slotEl) {
      const slot = slotEl.dataset.agentSlot as AgentSlot;
      maybeAddEdgeToSlot(connecting.sourceNodeId, connecting.sourceType, slot);
    } else if (nodeEl) {
      const targetNodeId = nodeEl.dataset.nodeId as string;
      if (targetNodeId && targetNodeId !== connecting.sourceNodeId) {
        maybeAddEdgeToNode(connecting.sourceNodeId, connecting.sourceType, targetNodeId);
      }
    }
    (event.currentTarget as HTMLElement).releasePointerCapture(event.pointerId);
    connecting = null;
  }

  function maybeAddEdgeToSlot(
    sourceId: string,
    sourceType: BuilderNodeType,
    slot: AgentSlot,
  ) {
    if (!SLOT_ALLOWED[slot].includes(sourceType)) return;

    const sourceNode = localNodes.find((n) => n.id === sourceId);
    if (!sourceNode) return;

    let next = localEdges;

    if (SINGLE_SLOTS.has(slot)) {
      // Drop any existing edge wired to this single-only slot.
      next = next.filter((e) => !(e.target === 'agent' && e.target_slot === slot));
    } else if (slot === 'retriever') {
      // Multi slot but at most one edge per retriever variant (rag/graph/tabular).
      const incomingVariant = sourceNode.ref_id;
      next = next.filter((e) => {
        if (e.target !== 'agent' || e.target_slot !== 'retriever') return true;
        const existing = localNodes.find((n) => n.id === e.source);
        return existing?.ref_id !== incomingVariant;
      });
    }

    // De-dup: same source -> same slot already wired?
    if (
      next.some(
        (e) => e.target === 'agent' && e.source === sourceId && e.target_slot === slot,
      )
    ) {
      return;
    }
    next = [
      ...next,
      {
        id: `e_${crypto.randomUUID()}`,
        source: sourceId,
        target: 'agent',
        target_slot: slot,
      },
    ];
    localEdges = next;
    emit();
  }

  /** Attach a node-scoped component (enhancer or reranker) onto another
   *  node. Both are only allowed onto a rag retriever, and a retriever
   *  hosts at most one of each kind. */
  function maybeAddEdgeToNode(
    sourceId: string,
    sourceType: BuilderNodeType,
    targetNodeId: string,
  ) {
    const targetNode = localNodes.find((n) => n.id === targetNodeId);
    if (!targetNode) return;

    if (sourceType !== 'enhancer' && sourceType !== 'reranker') return;
    if (targetNode.type !== 'retriever' || targetNode.ref_id !== 'rag') return;

    let next = localEdges;
    // Each retriever node hosts at most one enhancer AND one reranker.
    // Drop any prior node-edge of the same kind landing on this target.
    next = next.filter((e) => {
      if (e.target !== 'node' || e.target_node_id !== targetNodeId) return true;
      const existingSource = localNodes.find((n) => n.id === e.source);
      return existingSource?.type !== sourceType;
    });
    // De-dup: this exact (source → target) already wired?
    if (
      next.some(
        (e) =>
          e.target === 'node' &&
          e.source === sourceId &&
          e.target_node_id === targetNodeId,
      )
    ) {
      return;
    }
    next = [
      ...next,
      {
        id: `e_${crypto.randomUUID()}`,
        source: sourceId,
        target: 'node',
        target_node_id: targetNodeId,
      },
    ];
    localEdges = next;
    emit();
  }

  function removeEdge(edgeId: string) {
    localEdges = localEdges.filter((e) => e.id !== edgeId);
    emit();
  }

  function removeNode(nodeId: string) {
    const removed = localNodes.find((n) => n.id === nodeId);
    localNodes = localNodes.filter((n) => n.id !== nodeId);
    localEdges = localEdges.filter((e) => {
      if (e.source === nodeId) return false;
      if (e.target === 'node' && e.target_node_id === nodeId) return false;
      return true;
    });
    // Removing the default provider promotes the first remaining provider so
    // the agent always has a default while any provider is on the canvas.
    if (
      removed?.type === 'ai_provider' &&
      removed.is_default &&
      !localNodes.some((n) => n.type === 'ai_provider' && n.is_default)
    ) {
      const next = localNodes.find((n) => n.type === 'ai_provider');
      if (next) {
        localNodes = localNodes.map((n) =>
          n.id === next.id ? { ...n, is_default: true } : n
        );
      }
    }
    emit();
  }

  function updateRefId(nodeId: string, refId: string) {
    const idx = localNodes.findIndex((n) => n.id === nodeId);
    if (idx === -1) return;
    const previous = localNodes[idx];
    localNodes[idx] = { ...previous, ref_id: refId || null };

    if (previous.type === 'retriever') {
      // (1) Agent retriever slot allows at most one edge per variant. If the
      //     change collides with another retriever already wired with that
      //     variant, drop the older edge.
      // (2) Enhancers and rerankers may only attach to rag retrievers. If this
      //     retriever just switched away from `rag`, detach any node-edge
      //     pointing at it.
      localEdges = localEdges.filter((e) => {
        if (e.target === 'agent') {
          if (e.target_slot !== 'retriever') return true;
          if (e.source === nodeId) return true;
          const other = localNodes.find((n) => n.id === e.source);
          return other?.ref_id !== refId;
        }
        // node-targeted edge — drop enhancer→this-retriever if no longer rag.
        if (e.target_node_id === nodeId && refId !== 'rag') {
          return false;
        }
        return true;
      });
    }
    emit();
  }

  // --- External drop (palette → canvas) -------------------------------------
  function onCanvasDragOver(event: DragEvent) {
    if (!event.dataTransfer?.types.includes('application/x-builder-node-type')) return;
    event.preventDefault();
    event.dataTransfer.dropEffect = 'copy';
  }

  function onCanvasDrop(event: DragEvent) {
    if (!canvasEl || !event.dataTransfer) return;
    const raw = event.dataTransfer.getData('application/x-builder-node-type');
    if (!raw) return;
    event.preventDefault();
    const p = clientToStage(event);
    const type = raw as BuilderNodeType;
    const h = type === 'ai_provider' ? AI_PROVIDER_NODE_H : NODE_H;
    addNode(
      type,
      snap(p.x - NODE_W / 2),
      snap(p.y - h / 2)
    );
  }

  /** Public-ish: parent calls this via `addNode` exported below. */
  export function addNode(type: BuilderNodeType, x?: number, y?: number) {
    const fallbackX = 40;
    const fallbackY = 40 + localNodes.length * (NODE_H + 16);
    const xs = Math.max(0, Math.min(x ?? fallbackX, agentX - NODE_W - 8));
    const ys = Math.max(0, y ?? fallbackY);
    // For capability nodes, ref_id is the variant ("rag" for retriever, etc).
    const defaultRef =
      type === 'retriever' ? 'rag' :
      type === 'data_source' || type === 'ai_provider' || type === 'skill' || type === 'prompt'
        ? null
        : type;
    // The first AI provider dropped becomes the agent's default; later
    // providers attach as non-default options (promoted via their props modal).
    const firstProvider =
      type === 'ai_provider' && !localNodes.some((n) => n.type === 'ai_provider');
    const newNode: BuilderNode = {
      id: `n_${crypto.randomUUID()}`,
      type,
      ref_id: defaultRef,
      // Prompt nodes default to the `system` role; changeable via the node's
      // type dropdown. The role lives on the link, not the prompt.
      ...(type === 'prompt' ? { prompt_type: 'system' } : {}),
      ...(firstProvider ? { is_default: true } : {}),
      x: xs,
      y: ys
    };
    localNodes = [...localNodes, newNode];
    autoConnect(newNode);
    emit();
  }

  /** Drop-time auto-wire: connect the freshly-added node to its conventional
   *  host so the user doesn't have to drag from the connector for the common
   *  case. Mirrors the cardinality rules of {@link maybeAddEdgeToSlot} and
   *  {@link maybeAddEdgeToNode}, so a manual disconnect afterwards behaves
   *  identically.
   *
   *  - `data_source` / `ai_provider` / `skill` / `prompt` / `retriever` →
   *    same-named agent slot (retriever respects the per-variant cap).
   *  - `enhancer` / `reranker` → the first rag retriever on the canvas; if
   *    none exists, no edge is drawn (the user can wire later by hand).
   *  - `guardrail` → never auto-wired: which side (input/output) it gates is
   *    not derivable from the drop alone, so we leave it to the user.
   */
  function autoConnect(node: BuilderNode): void {
    if (node.type === 'guardrail') return;

    if (node.type === 'enhancer' || node.type === 'reranker') {
      // Attach to the first rag retriever that doesn't already host this
      // kind. Mirrors the per-kind cap inside maybeAddEdgeToNode.
      const ragRetrievers = localNodes.filter(
        (n) => n.type === 'retriever' && n.ref_id === 'rag',
      );
      const host = ragRetrievers.find(
        (r) => !localEdges.some(
          (e) =>
            e.target === 'node' &&
            e.target_node_id === r.id &&
            localNodes.find((s) => s.id === e.source)?.type === node.type,
        ),
      ) ?? ragRetrievers[0];
      if (!host) return;
      localEdges = [
        ...localEdges,
        {
          id: `e_${crypto.randomUUID()}`,
          source: node.id,
          target: 'node',
          target_node_id: host.id,
        },
      ];
      return;
    }

    // The rest map 1:1 onto same-named agent slots. `guardrail_input` /
    // `guardrail_output` are skipped above so no slot lookup is needed.
    const slot = node.type as AgentSlot;
    if (!(slot in SLOT_ALLOWED)) return;
    if (!SLOT_ALLOWED[slot].includes(node.type)) return;

    let next = localEdges;
    if (SINGLE_SLOTS.has(slot)) {
      next = next.filter((e) => !(e.target === 'agent' && e.target_slot === slot));
    } else if (slot === 'retriever') {
      // At most one retriever per variant — drop the older one wired to the
      // same variant if any.
      next = next.filter((e) => {
        if (e.target !== 'agent' || e.target_slot !== 'retriever') return true;
        const existing = localNodes.find((n) => n.id === e.source);
        return existing?.ref_id !== node.ref_id;
      });
    }
    localEdges = [
      ...next,
      {
        id: `e_${crypto.randomUUID()}`,
        source: node.id,
        target: 'agent',
        target_slot: slot,
      },
    ];
  }
</script>

<div class="canvas-frame">
  <!-- Zoom controls — pinned to the top-left of the visible viewport,
       sitting above the scroll container so they don't move when the
       user pans. -->
  <div class="zoom-controls" aria-label="Canvas zoom controls">
    <button
      type="button"
      class="zoom-button"
      aria-label="Zoom in"
      title="Zoom in (Ctrl/⌘ + scroll up)"
      disabled={zoom >= ZOOM_MAX}
      onclick={zoomIn}
    >
      <svg width="14" height="14" viewBox="0 0 24 24" fill="none" aria-hidden="true">
        <path d="M12 5v14M5 12h14" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" />
      </svg>
    </button>
    <button
      type="button"
      class="zoom-button"
      aria-label="Zoom out"
      title="Zoom out (Ctrl/⌘ + scroll down)"
      disabled={zoom <= ZOOM_MIN}
      onclick={zoomOut}
    >
      <svg width="14" height="14" viewBox="0 0 24 24" fill="none" aria-hidden="true">
        <path d="M5 12h14" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" />
      </svg>
    </button>
    <button
      type="button"
      class="zoom-button zoom-reset"
      aria-label="Reset zoom to 100%"
      title="Reset zoom (100%)"
      disabled={zoom === 1}
      onclick={zoomReset}
    >{Math.round(zoom * 100)}%</button>
  </div>

  <div
    class="canvas"
    bind:this={canvasEl}
    role="application"
    aria-label="Agent builder canvas"
    ondragover={onCanvasDragOver}
    ondrop={onCanvasDrop}
    onpointermove={onConnectorPointerMove}
    onwheel={onCanvasWheel}
  >
  <div
    class="stage-spacer"
    style:width={`${stageContentW * zoom}px`}
    style:height={`${stageContentH * zoom}px`}
  >
  <div
    class="canvas-stage"
    style:transform={`scale(${zoom})`}
    style:width={`${stageContentW}px`}
    style:height={`${stageContentH}px`}
  >
  <!-- Edges -->
  <svg class="edges" width={stageContentW} height={stageContentH} aria-hidden="true">
    {#each localEdges as edge (edge.id)}
      {@const node = localNodes.find((n) => n.id === edge.source)}
      {@const to = edgeTargetPoint(edge)}
      {#if node && to}
        {@const from = nodeConnectorPoint(node)}
        {@const c1x = from.x + Math.max(40, (to.x - from.x) / 2)}
        {@const c2x = to.x - Math.max(40, (to.x - from.x) / 2)}
        <path
          d={`M ${from.x} ${from.y} C ${c1x} ${from.y}, ${c2x} ${to.y}, ${to.x} ${to.y}`}
          class="edge-path"
          stroke={nodeColor(node.type)}
        />
      {/if}
    {/each}

    {#if connecting}
      {@const node = localNodes.find((n) => n.id === connecting!.sourceNodeId)}
      {#if node}
        {@const from = nodeConnectorPoint(node)}
        <path
          d={`M ${from.x} ${from.y} L ${connecting.x} ${connecting.y}`}
          class="edge-path edge-rubber"
          stroke={nodeColor(node.type)}
        />
      {/if}
    {/if}
  </svg>

  <!-- Edge labels (click to remove) -->
  {#each localEdges as edge (edge.id)}
    {@const node = localNodes.find((n) => n.id === edge.source)}
    {@const to = edgeTargetPoint(edge)}
    {#if node && to}
      {@const from = nodeConnectorPoint(node)}
      <button
        class="edge-remove"
        type="button"
        style:left={`${(from.x + to.x) / 2 - 8}px`}
        style:top={`${(from.y + to.y) / 2 - 8}px`}
        title="Disconnect"
        aria-label="Disconnect edge"
        onclick={() => removeEdge(edge.id)}
      >×</button>
    {/if}
  {/each}

  <!-- Component nodes -->
  {#each localNodes as node (node.id)}
    {@const opts = refOptions[node.type] ?? []}
    {@const showRetrieverVariant = node.type === 'retriever'}
    {@const fixed = ['retriever', 'reranker', 'enhancer', 'guardrail'].includes(node.type)}
    <div
      class="node"
      role="group"
      aria-label={nodeLabel(node.type)}
      data-node-id={node.id}
      style:left={`${node.x}px`}
      style:top={`${node.y}px`}
      style:width={`${NODE_W}px`}
      style:height={`${nodeHeight(node)}px`}
      style:--accent={nodeColor(node.type)}
      onpointerdown={(e) => onNodePointerDown(e, node)}
      onpointermove={onNodePointerMove}
      onpointerup={onNodePointerUp}
    >
      <div class="node-header">
        <span class="node-dot" aria-hidden="true"></span>
        <span class="node-title">{nodeLabel(node.type)}</span>
        {#if isDefaultProvider(node)}
          <span class="node-badge" title="Used as the agent's LLM">Default</span>
        {/if}
        {#if (node.type === 'prompt' || node.type === 'ai_provider' || node.type === 'enhancer' || node.type === 'reranker' || node.type === 'retriever' || node.type === 'guardrail') && onNodeSettings}
          {@const tip =
            node.type === 'prompt'
              ? 'Open prompt library'
              : node.type === 'ai_provider'
                ? 'Generation settings'
                : node.type === 'enhancer'
                  ? 'Configure enhancer'
                  : node.type === 'reranker'
                    ? 'Configure reranker'
                    : node.type === 'guardrail'
                      ? 'Configure guardrail'
                      : 'Configure retriever'}
          <button
            class="node-action"
            type="button"
            aria-label={tip}
            title={tip}
            onpointerdown={(e) => e.stopPropagation()}
            onclick={() => onNodeSettings?.(node)}
          >
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" aria-hidden="true">
              <circle cx="12" cy="12" r="3" stroke="currentColor" stroke-width="1.5" />
              <path
                d="M19.4 15a1.7 1.7 0 0 0 .34 1.87l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.7 1.7 0 0 0-1.87-.34 1.7 1.7 0 0 0-1.03 1.56V21a2 2 0 0 1-4 0v-.09a1.7 1.7 0 0 0-1.11-1.56 1.7 1.7 0 0 0-1.87.34l-.06.06A2 2 0 1 1 4.13 16.92l.06-.06a1.7 1.7 0 0 0 .34-1.87 1.7 1.7 0 0 0-1.56-1.03H3a2 2 0 0 1 0-4h.09a1.7 1.7 0 0 0 1.56-1.11 1.7 1.7 0 0 0-.34-1.87l-.06-.06A2 2 0 1 1 7.08 4.13l.06.06a1.7 1.7 0 0 0 1.87.34H9a1.7 1.7 0 0 0 1.03-1.56V3a2 2 0 0 1 4 0v.09c0 .68.4 1.3 1.03 1.56a1.7 1.7 0 0 0 1.87-.34l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.7 1.7 0 0 0-.34 1.87V9c.26.63.88 1.03 1.56 1.03H21a2 2 0 0 1 0 4h-.09a1.7 1.7 0 0 0-1.51 1z"
                stroke="currentColor"
                stroke-width="1.5"
                stroke-linejoin="round"
              />
            </svg>
          </button>
        {/if}
        <button
          class="node-remove"
          type="button"
          aria-label="Remove node"
          onpointerdown={(e) => e.stopPropagation()}
          onclick={() => removeNode(node.id)}
        >×</button>
      </div>
      <div class="node-body">
        {#if node.type === 'prompt'}
          {@const role = node.prompt_type ?? 'system'}
          {@const chosen = opts.find((o) => o.id === node.ref_id) ?? null}
          <!-- Prompt is picked in the library (gear icon); the role is chosen
               there too and shows here as a colored initial: S/P/C. -->
          <div class="prompt-pick" title="Role: {role}">
            <span
              class="prompt-initial"
              style:--role-color={PROMPT_ROLE_COLORS[role] ?? '#6366f1'}
            >{role.charAt(0).toUpperCase()}</span>
            <span class="prompt-name" class:unset={!chosen}>
              {chosen ? chosen.label : 'Pick a prompt from the library'}
            </span>
          </div>
        {:else if showRetrieverVariant}
          <select
            class="node-select"
            value={node.ref_id ?? 'rag'}
            onchange={(e) => updateRefId(node.id, (e.currentTarget as HTMLSelectElement).value)}
          >
            <option value="rag">rag</option>
            <option value="graph">graph</option>
            <option value="tabular">tabular</option>
          </select>
        {:else if fixed}
          <span class="node-meta muted">{nodeLabel(node.type)} enabled</span>
        {:else if opts.length === 0}
          <span class="node-meta muted">no entries — create one first</span>
        {:else}
          <select
            class="node-select"
            value={node.ref_id ?? ''}
            onchange={(e) => updateRefId(node.id, (e.currentTarget as HTMLSelectElement).value)}
          >
            <option value="" disabled>Select…</option>
            {#each opts as opt (opt.id)}
              <option value={opt.id}>{opt.label}</option>
            {/each}
          </select>
        {/if}
      </div>
      <button
        class="connector"
        type="button"
        aria-label="Drag to connect"
        onpointerdown={(e) => onConnectorPointerDown(e, node)}
        onpointerup={onConnectorPointerUp}
      ></button>
    </div>
  {/each}

  <!-- Agent node -->
  <div
    class="agent"
    role="group"
    aria-label="Agent block (drag to move)"
    style:left={`${agentX}px`}
    style:top={`${agentY}px`}
    style:width={`${AGENT_W}px`}
    style:height={`${agentH}px`}
    style:cursor={agentDrag ? 'grabbing' : 'grab'}
    onpointerdown={onAgentPointerDown}
    onpointermove={onAgentPointerMove}
    onpointerup={onAgentPointerUp}
  >
    <button
      class="agent-header"
      type="button"
      onclick={onAgentClick}
      onclickcapture={onAgentHeaderClickCapture}
      title="Edit agent configuration (drag to move)"
      style:height={`${AGENT_HEADER_H}px`}
    >
      <span class="agent-title" title={agentTitle}>{agentTitle || 'Untitled agent'}</span>
      <span class="agent-edit-icon" aria-label="Edit agent configuration">
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" aria-hidden="true">
          <path
            d="M4 20h4l10-10-4-4L4 16v4Z"
            stroke="currentColor"
            stroke-width="1.5"
            stroke-linejoin="round"
          />
          <path
            d="m13 6 4 4"
            stroke="currentColor"
            stroke-width="1.5"
            stroke-linecap="round"
          />
        </svg>
      </span>
    </button>
    <ul
      class="agent-slots"
      style:padding={`${AGENT_PADDING_Y}px ${AGENT_PADDING_X}px`}
      style:padding-top={`${AGENT_PADDING_Y + SLOTS_TOP_PAD}px`}
    >
      {#each SLOTS as slot (slot.key)}
        <li class="agent-slot" data-agent-slot={slot.key} style:height={`${SLOT_H}px`}>
          <span class="slot-port" aria-hidden="true"></span>
          <span class="slot-label">{slot.label}</span>
        </li>
      {/each}
    </ul>
  </div>
  </div>
  </div>
  </div>
</div>

<style>
  /* Outer frame — non-scrolling. Hosts the scroll container plus any
     overlays (zoom controls) that should remain pinned to the viewport. */
  .canvas-frame {
    position: relative;
    width: 100%;
    height: 100%;
    min-height: 560px;
  }

  .canvas {
    position: relative;
    width: 100%;
    height: 100%;
    border: 1px solid var(--color-border);
    border-radius: var(--radius-md);
    overflow: auto;
    background-color: color-mix(in srgb, var(--color-text-primary) 4%, var(--color-surface));
  }

  /* Sized in pixels via inline style to reserve the post-zoom footprint of
     the stage. Gives the browser a real scrolling area; the inner
     .canvas-stage paints into the top-left corner pre-scale. */
  .stage-spacer {
    position: relative;
  }

  /* The stage holds every scaled child (edges svg, edge labels, nodes,
     agent panel). transform-origin top-left keeps coordinate math simple:
     a node at (200, 100) in stage space stays anchored to that point as
     zoom changes, growing/shrinking around the top-left of the canvas.
     The dotted grid lives here so it scrolls and scales with the content. */
  .canvas-stage {
    position: absolute;
    top: 0;
    left: 0;
    transform-origin: 0 0;
    will-change: transform;
    background-image: radial-gradient(
      circle,
      color-mix(in srgb, var(--color-text-secondary) 35%, transparent) 1px,
      transparent 1.5px
    );
    background-size: 20px 20px;
    background-position: 10px 10px;
  }

  .zoom-controls {
    position: absolute;
    top: 8px;
    left: 8px;
    z-index: 20;
    display: inline-flex;
    align-items: center;
    gap: 2px;
    padding: 4px;
    background: var(--color-surface);
    border: 1px solid var(--color-border);
    border-radius: var(--radius-md);
    box-shadow: var(--shadow-sm);
  }

  .zoom-button {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    min-width: 28px;
    height: 28px;
    padding: 0 8px;
    border: none;
    border-radius: var(--radius-sm);
    background: transparent;
    color: var(--color-text-primary);
    cursor: pointer;
    font: inherit;
    font-size: 12px;
    font-weight: 600;
  }

  .zoom-button:hover:not(:disabled) {
    background: var(--color-surface-hover);
  }

  .zoom-button:disabled {
    opacity: 0.4;
    cursor: not-allowed;
  }

  .zoom-reset {
    min-width: 48px;
    color: var(--color-text-secondary);
    font-variant-numeric: tabular-nums;
  }

  .edges {
    position: absolute;
    inset: 0;
    pointer-events: none;
  }

  .edge-path {
    fill: none;
    stroke-width: 1;
    stroke-linecap: round;
    /* stroke-dasharray: 2 6; */
  }

  .edge-rubber {
    opacity: 0.5;
  }

  .edge-remove {
    position: absolute;
    width: 16px;
    height: 16px;
    border-radius: 50%;
    border: 1px solid var(--color-border);
    background: var(--color-surface);
    color: var(--color-text-secondary);
    font-size: 12px;
    line-height: 1;
    cursor: pointer;
    padding: 0;
    display: inline-flex;
    align-items: center;
    justify-content: center;
  }

  .edge-remove:hover {
    background: var(--color-surface-hover);
    color: var(--color-text-primary);
  }

  .node {
    position: absolute;
    box-sizing: border-box;
    background: var(--color-surface);
    border: 1px solid var(--color-border);
    border-radius: var(--radius-md);
    box-shadow: var(--shadow-card);
    display: flex;
    flex-direction: column;
    gap: 4px;
    padding: 8px 10px;
    cursor: grab;
    user-select: none;
  }

  .node:active {
    cursor: grabbing;
  }

  .node-header {
    display: flex;
    align-items: center;
    gap: 6px;
  }

  .node-dot {
    width: 8px;
    height: 8px;
    border-radius: 50%;
    background: var(--accent);
  }

  .node-title {
    font-size: 12px;
    font-weight: 600;
    flex: 1;
  }

  /* "Default" pill on the AI provider node wired as the agent LLM. */
  .node-badge {
    flex: 0 0 auto;
    font-size: 10px;
    font-weight: 700;
    letter-spacing: 0.02em;
    text-transform: uppercase;
    padding: 2px 6px;
    border-radius: 999px;
    background: color-mix(in srgb, var(--accent) 16%, transparent);
    color: var(--accent);
  }

  .node-action {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 22px;
    height: 22px;
    border: none;
    background: transparent;
    color: var(--color-text-secondary);
    cursor: pointer;
    padding: 0;
    border-radius: var(--radius-sm);
  }

  .node-action:hover {
    background: var(--color-surface-hover);
    color: var(--color-text-primary);
  }

  .node-remove {
    width: 18px;
    height: 18px;
    border: none;
    background: transparent;
    color: var(--color-text-secondary);
    cursor: pointer;
    padding: 0;
    font-size: 14px;
    line-height: 1;
    border-radius: var(--radius-sm);
  }

  .node-remove:hover {
    background: var(--color-surface-hover);
    color: var(--color-text-primary);
  }

  .node-body {
    flex: 1;
    display: flex;
    flex-direction: column;
    justify-content: center;
    gap: 4px;
  }

  /* Prompt node: colored role initial (S/P/C) + the chosen prompt's name. */
  .prompt-pick {
    display: flex;
    align-items: center;
    gap: 8px;
    min-width: 0;
  }

  .prompt-initial {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 22px;
    height: 22px;
    border-radius: 6px;
    flex: 0 0 auto;
    background: color-mix(in srgb, var(--role-color) 18%, transparent);
    color: var(--role-color);
    font-size: 12px;
    font-weight: 800;
  }

  .prompt-name {
    font-size: 12px;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .prompt-name.unset {
    color: var(--color-text-secondary);
    font-style: italic;
  }

  .node-select {
    width: 100%;
    font-size: 12px;
    padding: 4px 6px;
    border: 1px solid var(--color-border);
    border-radius: var(--radius-sm);
    background: var(--color-surface);
    color: var(--color-text-primary);
  }

  .node-meta {
    font-size: 11px;
  }

  .connector {
    position: absolute;
    right: -7px;
    top: 50%;
    transform: translateY(-50%);
    width: 14px;
    height: 14px;
    border-radius: 50%;
    background: var(--accent);
    border: 1px solid var(--color-surface);
    cursor: crosshair;
    padding: 0;
  }

  .connector:hover {
    box-shadow: 0 0 0 4px color-mix(in srgb, var(--accent) 30%, transparent);
  }

  .agent {
    position: absolute;
    box-sizing: border-box;
    background: color-mix(in srgb, var(--color-text-primary) 4%, var(--color-surface));
    border: 1px solid var(--color-border);
    border-radius: var(--radius-md);
    box-shadow: var(--shadow-card);
    display: flex;
    flex-direction: column;
    padding: 0;
    overflow: hidden;
  }

  .agent-header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 0 20px;
    gap: 12px;
    border: none;
    border-bottom: 1px solid var(--color-border);
    background: var(--color-surface-hover);
    width: 100%;
    /* Inherit the agent block's grab/grabbing cursor so the whole block
       reads as draggable; clicks without movement still open the drawer. */
    cursor: inherit;
    text-align: left;
    color: inherit;
    font: inherit;
  }

  .agent-header:hover {
    background: var(--color-surface);
  }

  .agent-title {
    font-size: 14px;
    font-weight: 700;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    flex: 1;
  }

  .agent-edit-icon {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 28px;
    height: 28px;
    border-radius: var(--radius-sm);
    color: var(--color-text-secondary);
    flex-shrink: 0;
  }

  .agent-header:hover .agent-edit-icon {
    color: var(--color-text-primary);
    background: var(--color-surface);
  }

  .agent-slots {
    list-style: none;
    margin: 0;
    display: grid;
    gap: 0;
  }

  .agent-slot {
    position: relative;
    display: flex;
    align-items: center;
    gap: 10px;
    font-size: 12px;
    cursor: default;
    border-radius: var(--radius-sm);
    padding-right: 4px;
  }

  .agent-slot:hover {
    background: var(--color-surface-hover);
  }

  .slot-port {
    position: absolute;
    /* Slot list has 20px left padding; pull the port back 27px so its
       center sits on the agent block's left edge (=agentX). The port is
       14px wide, so its center lands exactly on the border and it sits
       half inside, half outside the agent block. */
    left: -27px;
    top: 50%;
    transform: translateY(-50%);
    width: 14px;
    height: 14px;
    border-radius: 50%;
    background: var(--slot-color, #4b5563);
    border: 2px solid var(--color-surface);
    cursor: default;
  }

  .agent-slot[data-agent-slot='data_source'] .slot-port { --slot-color: #3b82f6; }
  .agent-slot[data-agent-slot='skill'] .slot-port       { --slot-color: #8b5cf6; }
  .agent-slot[data-agent-slot='ai_provider'] .slot-port { --slot-color: #10b981; }
  .agent-slot[data-agent-slot='prompt'] .slot-port      { --slot-color: #f59e0b; }
  .agent-slot[data-agent-slot='retriever'] .slot-port   { --slot-color: #ec4899; }
  .agent-slot[data-agent-slot='guardrail_input'] .slot-port  { --slot-color: #eab308; }
  .agent-slot[data-agent-slot='guardrail_output'] .slot-port { --slot-color: #eab308; }

  .agent-slot:hover .slot-port {
    box-shadow: 0 0 0 4px color-mix(in srgb, var(--slot-color, #4b5563) 30%, transparent);
  }

  .slot-label {
    color: var(--color-text-primary);
  }
</style>
