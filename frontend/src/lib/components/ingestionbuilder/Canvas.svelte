<script lang="ts">
  import type {
    PipelineEdge,
    PipelineLayout,
    PipelineNode,
    PipelineNodeType,
    PipelineSlot
  } from '$lib/types/ingestionbuilder';

  export type NodeLabel = {
    title: string;
    subtitle: string;
    /** When true the node is locked: no drag, no remove, no settings click.
     *  Used for the Datasource node (only one allowed; immutable link). */
    readOnly?: boolean;
  };

  type Props = {
    layout: PipelineLayout;
    /** Per-node display metadata. */
    labels: Record<string, NodeLabel>;
    /** Map pipeline-node-id → its kind. Used to validate sub-component
     *  edges (chunker→rag, semantic→graph, table_mapper→tabular). */
    pipelineKinds: Record<string, 'rag' | 'graph' | 'tabular'>;
    onChange: (next: PipelineLayout) => void;
    /** Open the modal for a regular node. */
    onNodeSettings: (node: PipelineNode) => void;
  };

  let {
    layout,
    labels,
    pipelineKinds,
    onChange,
    onNodeSettings
  }: Props = $props();

  // --- Sizing ----------------------------------------------------------------
  // Regular component nodes are 20% narrower than the original 220px layout.
  const NODE_W = 176;
  const NODE_H = 92;
  const GRID = 8;

  // --- Slot config -----------------------------------------------------------
  /** Each node *type* exposes some outbound slots — i.e. ports that
   *  *other* component types can connect to. The canvas renders one port
   *  per slot, on the edge declared in `edge` (default 'right').
   *
   *  `accepts` lists the source-node types this slot accepts.
   *  `single`  is true when the slot accepts at most one source. */
  type SlotEdge = 'right' | 'bottom' | 'top';
  type SlotConfig = {
    key: PipelineSlot;
    label: string;
    accepts: PipelineNodeType[];
    single: boolean;
    /** Max sources accepted (overrides `single`). Used for Datasource→Pipeline. */
    max?: number;
    /** Which edge of the host node hosts this port. Defaults to 'right'. */
    edge?: SlotEdge;
  };

  // Topology: dependency chain, drawn left → right, with edges between the
  // immediate dependency (not all back to the Pipeline). The shape is
  //
  //   Datasource ──→ Pipeline ──→ Policy ──→ Provider ──→ Sub-component
  //                                              ↑
  //                                              └ multiple Providers allowed
  //                                                (graph: one llm + one embedding)
  //
  // Sub-components are scoped per-Provider but still constrained by the
  // owning Pipeline's kind via a walk-back in canConnect.
  const SLOTS_BY_HOST: Partial<Record<PipelineNodeType, SlotConfig[]>> = {
    datasource: [
      // Two distinct ports on the bottom edge — one per pipeline.
      { key: 'pipeline_a', label: 'Pipeline 1', accepts: ['pipeline'], single: true, edge: 'bottom' },
      { key: 'pipeline_b', label: 'Pipeline 2', accepts: ['pipeline'], single: true, edge: 'bottom' }
    ],
    pipeline: [
      // Single Policy hangs off the right edge — first link in the chain.
      { key: 'policy', label: 'Policy', accepts: ['policy'], single: true, edge: 'right' }
    ],
    policy: [
      // Providers hang off the Policy (one for rag/tabular, two for graph).
      { key: 'provider', label: 'Provider', accepts: ['provider'], single: false, edge: 'right' }
    ],
    provider: [
      // Each Provider can host at most one sub-component. Kind compatibility
      // (chunker↔rag, semantic↔graph, table_mapper↔tabular) is enforced in
      // canConnect by walking back to the owning Pipeline.
      { key: 'subcomponent', label: 'Sub-component', accepts: ['chunker', 'semantic', 'table_mapper'], single: true, edge: 'right' }
    ]
  };

  /** Sub-component → required pipeline kind. */
  const SUB_REQUIRES_KIND: Partial<Record<PipelineNodeType, 'rag' | 'graph' | 'tabular'>> = {
    chunker:      'rag',
    semantic:     'graph',
    table_mapper: 'tabular'
  };

  // --- Canvas size ----------------------------------------------------------
  let canvasEl: HTMLDivElement | undefined = $state();
  let canvasW = $state(800);
  let canvasH = $state(600);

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

  // --- Zoom ------------------------------------------------------------------
  const ZOOM_MIN = 0.5;
  const ZOOM_MAX = 2.0;
  const ZOOM_STEP = 0.1;
  let zoom = $state(1);
  function clampZoom(v: number): number {
    return Math.max(ZOOM_MIN, Math.min(ZOOM_MAX, Math.round(v * 100) / 100));
  }
  function zoomIn()    { zoom = clampZoom(zoom + ZOOM_STEP); }
  function zoomOut()   { zoom = clampZoom(zoom - ZOOM_STEP); }
  function zoomReset() { zoom = 1; }
  function onCanvasWheel(event: WheelEvent) {
    if (!event.ctrlKey && !event.metaKey) return;
    event.preventDefault();
    if (event.deltaY < 0) zoomIn(); else zoomOut();
  }

  function nodeColor(type: PipelineNodeType): string {
    switch (type) {
      case 'datasource':   return '#3b82f6';
      case 'pipeline':     return '#ec4899';
      case 'policy':       return '#f59e0b';
      case 'provider':     return '#10b981';
      // Chunker / Semantic / Table Mapper all hang off the Pipeline's
      // `subcomponent` slot and only one is valid per kind, so they share
      // a single colour — they're variants of one role.
      case 'chunker':      return '#06b6d4';
      case 'semantic':     return '#06b6d4';
      case 'table_mapper': return '#06b6d4';
    }
  }

  function widthOf(_node: PipelineNode): number {
    return NODE_W;
  }
  function heightOf(_node: PipelineNode): number {
    return NODE_H;
  }

  // --- Drag-move existing node ----------------------------------------------
  type DragMoveState = { nodeId: string; offsetX: number; offsetY: number };
  let dragMove: DragMoveState | null = null;

  function snap(v: number): number {
    return Math.round(v / GRID) * GRID;
  }

  function onNodePointerDown(event: PointerEvent, node: PipelineNode) {
    if (!canvasEl) return;
    if (event.button !== 0) return;
    const label = labels[node.id];
    if (label?.readOnly) return;
    if ((event.target as HTMLElement).closest('.connector')) return;
    if ((event.target as HTMLElement).closest('.node-action')) return;
    const rect = canvasEl.getBoundingClientRect();
    dragMove = {
      nodeId: node.id,
      offsetX: (event.clientX - rect.left) / zoom - node.x,
      offsetY: (event.clientY - rect.top) / zoom - node.y
    };
    (event.currentTarget as HTMLElement).setPointerCapture(event.pointerId);
    event.preventDefault();
  }

  function onNodePointerMove(event: PointerEvent) {
    if (!dragMove || !canvasEl) return;
    const rect = canvasEl.getBoundingClientRect();
    const moving = layout.nodes.find((n) => n.id === dragMove!.nodeId);
    if (!moving) return;
    const w = widthOf(moving);
    const h = heightOf(moving);
    const x = snap((event.clientX - rect.left) / zoom - dragMove.offsetX);
    const y = snap((event.clientY - rect.top) / zoom - dragMove.offsetY);
    const next = layout.nodes.map((n) =>
      n.id === dragMove!.nodeId
        ? {
            ...n,
            x: Math.max(0, Math.min(x, Math.max(0, canvasW - w - 8))),
            y: Math.max(8, Math.min(y, Math.max(8, canvasH - h - 8)))
          }
        : n
    );
    onChange({ ...layout, nodes: next });
  }

  function onNodePointerUp(event: PointerEvent) {
    if (!dragMove) return;
    (event.currentTarget as HTMLElement).releasePointerCapture?.(event.pointerId);
    dragMove = null;
  }

  function removeNode(nodeId: string) {
    // Cascade-delete strict downstream: any node whose ownership chain
    // ultimately points at the removed node is also removed. Edges are
    // collected by walking the source→target_node_id graph backwards
    // (i.e. children-of-X = sources whose target_node_id is in the set).
    const condemned = new Set<string>([nodeId]);
    let grew = true;
    while (grew) {
      grew = false;
      for (const e of layout.edges) {
        if (condemned.has(e.target_node_id) && !condemned.has(e.source)) {
          condemned.add(e.source);
          grew = true;
        }
      }
    }
    const nodes = layout.nodes.filter((n) => !condemned.has(n.id));
    const edges = layout.edges.filter(
      (e) => !condemned.has(e.source) && !condemned.has(e.target_node_id)
    );
    onChange({ nodes, edges });
  }

  // --- Drop from palette ----------------------------------------------------
  function onCanvasDragOver(event: DragEvent) {
    if (!event.dataTransfer) return;
    if (!Array.from(event.dataTransfer.types).includes('application/x-pipeline-node')) return;
    event.preventDefault();
    event.dataTransfer.dropEffect = 'copy';
  }

  function onCanvasDrop(event: DragEvent) {
    if (!canvasEl || !event.dataTransfer) return;
    const raw = event.dataTransfer.getData('application/x-pipeline-node');
    if (!raw) return;
    event.preventDefault();
    let payload: { type: PipelineNodeType };
    try {
      payload = JSON.parse(raw);
    } catch {
      return;
    }
    const rect = canvasEl.getBoundingClientRect();
    const x = snap((event.clientX - rect.left) / zoom - NODE_W / 2);
    const y = snap((event.clientY - rect.top) / zoom - NODE_H / 2);
    addNode(payload.type, x, y);
  }

  /** Public: parent can call addNode after a palette click. Auto-wires to
   *  the unambiguous default host when one exists (e.g. a Pipeline drops
   *  next to the Datasource and wires to it; a Chunker drops next to a
   *  rag Pipeline and wires to it). */
  export function addNode(type: PipelineNodeType, x?: number, y?: number) {
    // Refuse to drop more than what cardinality allows.
    if (type === 'datasource' && layout.nodes.some((n) => n.type === 'datasource')) {
      return;
    }
    if (type === 'pipeline') {
      const count = layout.nodes.filter((n) => n.type === 'pipeline').length;
      if (count >= 2) return;
    }
    const fallbackX = 280 + (layout.nodes.length % 4) * (NODE_W + 24);
    const fallbackY = 80 + Math.floor(layout.nodes.length / 4) * (NODE_H + 24);
    const xs = Math.max(0, Math.min(x ?? fallbackX, Math.max(0, canvasW - NODE_W - 8)));
    const ys = Math.max(8, Math.min(y ?? fallbackY, Math.max(8, canvasH - NODE_H - 8)));
    const id = `n_${Math.random().toString(36).slice(2, 10)}`;
    const node: PipelineNode = { id, type, ref_id: null, data: {}, x: xs, y: ys };

    let edges = layout.edges;
    // Auto-wire to the unambiguous host when possible.
    const target = pickAutoTarget(type, layout, id);
    if (target) {
      edges = [
        ...edges,
        {
          id: `e_${Math.random().toString(36).slice(2, 10)}`,
          source: id,
          target_node_id: target.hostId,
          target_slot: target.slot
        }
      ];
    }
    onChange({ nodes: [...layout.nodes, node], edges });
  }

  /** Walk the ownership chain to the Pipeline a node ultimately belongs to.
   *  Used by the kind-match guard on sub-components so chunker/semantic/
   *  table_mapper still bind to the Pipeline kind through Provider → Policy. */
  function ownerPipelineId(
    nodeId: string, l: PipelineLayout
  ): string | null {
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

  function pickAutoTarget(
    sourceType: PipelineNodeType,
    l: PipelineLayout,
    sourceId: string
  ): { hostId: string; slot: PipelineSlot } | null {
    if (sourceType === 'pipeline') {
      const ds = l.nodes.find((n) => n.type === 'datasource');
      if (!ds) return null;
      for (const slot of ['pipeline_a', 'pipeline_b'] as const) {
        if (canConnect(sourceType, ds.id, slot, l, sourceId)) {
          return { hostId: ds.id, slot };
        }
      }
      return null;
    }
    // Policy hangs off the single Pipeline (when unambiguous).
    if (sourceType === 'policy') {
      const pipelines = l.nodes.filter((n) => n.type === 'pipeline');
      if (pipelines.length !== 1) return null;
      return canConnect(sourceType, pipelines[0].id, 'policy', l, sourceId)
        ? { hostId: pipelines[0].id, slot: 'policy' }
        : null;
    }
    // Provider hangs off the single Policy (when unambiguous).
    if (sourceType === 'provider') {
      const policies = l.nodes.filter((n) => n.type === 'policy');
      if (policies.length !== 1) return null;
      return canConnect(sourceType, policies[0].id, 'provider', l, sourceId)
        ? { hostId: policies[0].id, slot: 'provider' }
        : null;
    }
    // Sub-components hang off a Provider whose owning Pipeline matches the
    // required kind. When multiple Providers exist (graph case), prefer the
    // first compatible one that doesn't already host a sub-component.
    if (sourceType in SUB_REQUIRES_KIND) {
      const required = SUB_REQUIRES_KIND[sourceType]!;
      const candidate = l.nodes.find((n) => {
        if (n.type !== 'provider') return false;
        const pid = ownerPipelineId(n.id, l);
        if (pid === null || pipelineKinds[pid] !== required) return false;
        return canConnect(sourceType, n.id, 'subcomponent', l, sourceId);
      });
      if (!candidate) return null;
      return { hostId: candidate.id, slot: 'subcomponent' };
    }
    return null;
  }

  // --- Drag-to-connect -------------------------------------------------------
  type Connecting = {
    sourceNodeId: string;
    sourceType: PipelineNodeType;
    x: number;
    y: number;
  };
  let connecting = $state<Connecting | null>(null);

  function nodeOutPoint(node: PipelineNode): { x: number; y: number } {
    // Source-side connector sits on the *left* edge centred (because the
    // graph flows right→left visually: every component points back to its
    // host). It's a small departure from agentbuilder (which has it on
    // the right). Right edge would clash with where target slots live.
    return { x: node.x, y: node.y + heightOf(node) / 2 };
  }

  /** Compute the screen-space position of one slot port on a host node.
   *  Ports on the same edge are evenly spread; ports on different edges
   *  are independent. */
  function slotPoint(host: PipelineNode, slot: SlotConfig): { x: number; y: number } {
    const edge: SlotEdge = slot.edge ?? 'right';
    const siblings = (SLOTS_BY_HOST[host.type] ?? []).filter(
      (s) => (s.edge ?? 'right') === edge
    );
    const idx = siblings.findIndex((s) => s.key === slot.key);
    const count = siblings.length;
    const t = (idx + 1) / (count + 1);
    if (edge === 'top') {
      return {
        x: host.x + t * widthOf(host),
        y: host.y
      };
    }
    if (edge === 'bottom') {
      return {
        x: host.x + t * widthOf(host),
        y: host.y + heightOf(host)
      };
    }
    return {
      x: host.x + widthOf(host),
      y: host.y + t * heightOf(host)
    };
  }

  function findSlot(
    host: PipelineNode,
    slotKey: PipelineSlot
  ): SlotConfig | null {
    return (SLOTS_BY_HOST[host.type] ?? []).find((s) => s.key === slotKey) ?? null;
  }

  function findSlotPosition(
    host: PipelineNode,
    slotKey: PipelineSlot
  ): { x: number; y: number } | null {
    const slot = findSlot(host, slotKey);
    if (!slot) return null;
    return slotPoint(host, slot);
  }

  function edgeTargetPoint(edge: PipelineEdge): { x: number; y: number } | null {
    const host = layout.nodes.find((n) => n.id === edge.target_node_id);
    if (!host) return null;
    return findSlotPosition(host, edge.target_slot);
  }

  /** Unit vector pointing *into* the slot port from outside the host
   *  (i.e. the direction a wire approaches the port). Used to bend the
   *  bezier handle so the wire enters perpendicular to the edge. */
  function targetTangent(edge: PipelineEdge): { dx: number; dy: number } {
    const host = layout.nodes.find((n) => n.id === edge.target_node_id);
    const slot = host ? findSlot(host, edge.target_slot) : null;
    const slotEdge: SlotEdge = slot?.edge ?? 'right';
    if (slotEdge === 'bottom') return { dx: 0, dy: 1 };
    if (slotEdge === 'top') return { dx: 0, dy: -1 };
    return { dx: 1, dy: 0 };
  }

  /** Cubic-bezier control points for the wire from ``from`` (left-edge
   *  source connector) to ``to`` (a target slot whose approach direction
   *  is ``tangent``). The same formula drives the SVG path and the
   *  midpoint position of the × disconnect button. */
  function edgeControlPoints(
    from: { x: number; y: number },
    to: { x: number; y: number },
    tangent: { dx: number; dy: number }
  ): { c1x: number; c1y: number; c2x: number; c2y: number } {
    const dist = Math.max(40, Math.hypot(from.x - to.x, from.y - to.y) / 2);
    return {
      c1x: from.x - dist,
      c1y: from.y,
      c2x: to.x + tangent.dx * dist,
      c2y: to.y + tangent.dy * dist
    };
  }

  /** Position on the cubic-bezier curve at parameter t. Used to anchor
   *  the × button to the middle of the actual wire instead of the
   *  straight-line midpoint between endpoints (which would drift off the
   *  curve as soon as the wire arcs to a non-right-edge port). */
  function edgeMidpoint(
    from: { x: number; y: number },
    to: { x: number; y: number },
    tangent: { dx: number; dy: number }
  ): { x: number; y: number } {
    const { c1x, c1y, c2x, c2y } = edgeControlPoints(from, to, tangent);
    // B(0.5) of a cubic bezier:
    //   B(0.5) = 0.125·P0 + 0.375·P1 + 0.375·P2 + 0.125·P3
    return {
      x: 0.125 * from.x + 0.375 * c1x + 0.375 * c2x + 0.125 * to.x,
      y: 0.125 * from.y + 0.375 * c1y + 0.375 * c2y + 0.125 * to.y
    };
  }

  function onConnectorPointerDown(event: PointerEvent, node: PipelineNode) {
    if (!canvasEl) return;
    if (event.button !== 0) return;
    event.stopPropagation();
    const rect = canvasEl.getBoundingClientRect();
    connecting = {
      sourceNodeId: node.id,
      sourceType: node.type,
      x: (event.clientX - rect.left) / zoom,
      y: (event.clientY - rect.top) / zoom
    };
    (event.currentTarget as HTMLElement).setPointerCapture(event.pointerId);
    event.preventDefault();
  }

  function onConnectorPointerMove(event: PointerEvent) {
    if (!connecting || !canvasEl) return;
    const rect = canvasEl.getBoundingClientRect();
    connecting = {
      ...connecting,
      x: (event.clientX - rect.left) / zoom,
      y: (event.clientY - rect.top) / zoom
    };
  }

  function onConnectorPointerUp(event: PointerEvent) {
    if (!connecting) return;
    const target = document.elementFromPoint(event.clientX, event.clientY);
    const slotEl = target?.closest('[data-host-id][data-slot]') as HTMLElement | null;
    if (slotEl) {
      const hostId = slotEl.dataset.hostId ?? '';
      const slot = slotEl.dataset.slot as PipelineSlot | undefined;
      if (hostId && slot && hostId !== connecting.sourceNodeId) {
        maybeAddEdge(connecting.sourceNodeId, connecting.sourceType, hostId, slot);
      }
    }
    connecting = null;
  }

  // --- Edge validity --------------------------------------------------------
  function canConnect(
    sourceType: PipelineNodeType,
    hostId: string,
    slot: PipelineSlot,
    currentLayout: PipelineLayout,
    sourceId: string
  ): boolean {
    const host = currentLayout.nodes.find((n) => n.id === hostId);
    if (!host) return false;
    const slots = SLOTS_BY_HOST[host.type] ?? [];
    const slotCfg = slots.find((s) => s.key === slot);
    if (!slotCfg) return false;
    if (!slotCfg.accepts.includes(sourceType)) return false;

    // Sub-component compatibility: chunker→rag, semantic→graph,
    // table_mapper→tabular. The immediate host is now a Provider (or a
    // Pipeline in legacy layouts), so walk back to the Pipeline before
    // comparing kinds.
    if (sourceType in SUB_REQUIRES_KIND) {
      const required = SUB_REQUIRES_KIND[sourceType]!;
      const pid =
        host.type === 'pipeline' ? hostId : ownerPipelineId(hostId, currentLayout);
      if (!pid) return false;
      if (pipelineKinds[pid] !== required) return false;
    }

    // Slot cardinality.
    const cap = slotCfg.max ?? (slotCfg.single ? 1 : Infinity);
    const occupants = currentLayout.edges.filter(
      (e) => e.target_node_id === hostId && e.target_slot === slot && e.source !== sourceId
    );
    if (occupants.length >= cap) return false;

    return true;
  }

  function maybeAddEdge(
    sourceId: string,
    sourceType: PipelineNodeType,
    hostId: string,
    slot: PipelineSlot
  ) {
    if (!canConnect(sourceType, hostId, slot, layout, sourceId)) return;
    const edges = [
      ...layout.edges.filter((e) => e.source !== sourceId), // replace this node's prior wiring
      {
        id: `e_${Math.random().toString(36).slice(2, 10)}`,
        source: sourceId,
        target_node_id: hostId,
        target_slot: slot
      }
    ];
    onChange({ ...layout, edges });
  }

  function removeEdge(edgeId: string) {
    onChange({ ...layout, edges: layout.edges.filter((e) => e.id !== edgeId) });
  }

  /** Hard cap on the title length so the cog + × actions on the right of
   *  the node header don't get pushed off the node by a long display name.
   *  CSS ellipsis on `.node-title` handles the visual side, but on narrow
   *  nodes (e.g. NODE_W=176px) a 30+ char title can still overflow before
   *  the title gets a chance to truncate. We clip at 20 chars to be safe. */
  const TITLE_MAX = 20;
  const SUBTITLE_MAX = 25;
  function truncateTitle(title: string): string {
    if (title.length <= TITLE_MAX) return title;
    return title.slice(0, TITLE_MAX - 1) + '…';
  }

  function truncateSubTitle(subtitle: string): string {
    if (subtitle.length <= SUBTITLE_MAX) return subtitle;
    return subtitle.slice(0, SUBTITLE_MAX - 1) + '…';
  }

  function labelFor(node: PipelineNode): NodeLabel {
    const raw = labels[node.id] ?? {
      title: node.type.replaceAll('_', ' '),
      subtitle: ''
    };
    return { ...raw, title: truncateTitle(raw.title) };
  }
</script>

<div
  class="canvas"
  bind:this={canvasEl}
  role="application"
  aria-label="Pipeline canvas"
  ondragover={onCanvasDragOver}
  ondrop={onCanvasDrop}
  onwheel={onCanvasWheel}
  onpointermove={onConnectorPointerMove}
>
  <div class="zoom-controls" aria-label="Canvas zoom controls">
    <button
      type="button" class="zoom-button" aria-label="Zoom in"
      title="Zoom in (Ctrl/⌘ + scroll up)"
      disabled={zoom >= ZOOM_MAX} onclick={zoomIn}
    >
      <svg width="14" height="14" viewBox="0 0 24 24" fill="none" aria-hidden="true">
        <path d="M12 5v14M5 12h14" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" />
      </svg>
    </button>
    <button
      type="button" class="zoom-button" aria-label="Zoom out"
      title="Zoom out (Ctrl/⌘ + scroll down)"
      disabled={zoom <= ZOOM_MIN} onclick={zoomOut}
    >
      <svg width="14" height="14" viewBox="0 0 24 24" fill="none" aria-hidden="true">
        <path d="M5 12h14" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" />
      </svg>
    </button>
    <button
      type="button" class="zoom-button zoom-reset" aria-label="Reset zoom to 100%"
      title="Reset zoom (100%)"
      disabled={zoom === 1} onclick={zoomReset}
    >{Math.round(zoom * 100)}%</button>
  </div>

  <div class="canvas-stage" style:transform={`scale(${zoom})`}>
    <!-- Edges -->
    <svg class="edges" width={canvasW} height={canvasH} aria-hidden="true">
      {#each layout.edges as edge (edge.id)}
        {@const sourceNode = layout.nodes.find((n) => n.id === edge.source)}
        {@const to = edgeTargetPoint(edge)}
        {#if sourceNode && to}
          {@const from = nodeOutPoint(sourceNode)}
          {@const t = targetTangent(edge)}
          {@const cp = edgeControlPoints(from, to, t)}
          <path
            d={`M ${from.x} ${from.y} C ${cp.c1x} ${cp.c1y}, ${cp.c2x} ${cp.c2y}, ${to.x} ${to.y}`}
            class="edge-path"
            stroke={nodeColor(sourceNode.type)}
          />
        {/if}
      {/each}
      {#if connecting}
        {@const node = layout.nodes.find((n) => n.id === connecting!.sourceNodeId)}
        {#if node}
          {@const from = nodeOutPoint(node)}
          <path
            d={`M ${from.x} ${from.y} L ${connecting.x} ${connecting.y}`}
            class="edge-path edge-rubber"
            stroke={nodeColor(node.type)}
          />
        {/if}
      {/if}
    </svg>

    <!-- Edge × buttons. Anchored to the bezier midpoint so they track the
         curve regardless of which edge the wire enters. -->
    {#each layout.edges as edge (edge.id)}
      {@const sourceNode = layout.nodes.find((n) => n.id === edge.source)}
      {@const to = edgeTargetPoint(edge)}
      {#if sourceNode && to}
        {@const from = nodeOutPoint(sourceNode)}
        {@const mid = edgeMidpoint(from, to, targetTangent(edge))}
        <button
          class="edge-remove"
          type="button"
          style:left={`${mid.x - 8}px`}
          style:top={`${mid.y - 8}px`}
          title="Disconnect"
          aria-label="Disconnect edge"
          onclick={() => removeEdge(edge.id)}
        >×</button>
      {/if}
    {/each}

    <!-- Nodes (Ingestion + everything else) -->
    {#each layout.nodes as node (node.id)}
      {@const lbl = labelFor(node)}
      {@const slots = SLOTS_BY_HOST[node.type] ?? []}
      <div
        class="node"
        class:node-readonly={lbl.readOnly}
        role="group"
        aria-label={lbl.title}
        data-node-id={node.id}
        data-node-type={node.type}
        style:left={`${node.x}px`}
        style:top={`${node.y}px`}
        style:width={`${widthOf(node)}px`}
        style:height={`${heightOf(node)}px`}
        style:--accent={nodeColor(node.type)}
        onpointerdown={(e) => onNodePointerDown(e, node)}
        onpointermove={onNodePointerMove}
        onpointerup={onNodePointerUp}
      >
        <!-- Source connector on the LEFT edge: drag to a host node's slot. -->
        {#if node.type !== 'datasource'}
          <span
            class="connector connector-out"
            role="button"
            tabindex="-1"
            aria-label="Drag to connect"
            title="Drag to connect"
            onpointerdown={(e) => onConnectorPointerDown(e, node)}
            onpointerup={onConnectorPointerUp}
          ></span>
        {/if}

        <!-- Per-host slot ports. Each slot declares which edge it lives on
             ('right' default, 'bottom' for Pipeline sub-ports). -->
        {#each slots as slot (slot.key)}
          {@const sp = slotPoint(node, slot)}
          <div
            class="slot-port"
            data-host-id={node.id}
            data-slot={slot.key}
            data-edge={slot.edge ?? 'right'}
            title={slot.label}
            aria-label={`${lbl.title} slot: ${slot.label}`}
            style:left={`${sp.x - node.x - 5.2}px`}
            style:top={`${sp.y - node.y - 5.2}px`}
            style:--slot-color={nodeColor(slot.accepts[0])}
          ></div>
        {/each}

        <div class="node-header">
          <span class="node-dot" aria-hidden="true"></span>
          <span class="node-title">{lbl.title}</span>
          {#if !lbl.readOnly}
            <button
              class="node-action"
              type="button"
              aria-label={`Configure ${lbl.title}`}
              title="Configure"
              onpointerdown={(e) => e.stopPropagation()}
              onclick={() => onNodeSettings(node)}
            >
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" aria-hidden="true">
                <circle cx="12" cy="12" r="3" stroke="currentColor" stroke-width="1.5" />
                <path
                  d="M19.4 15a1.7 1.7 0 0 0 .34 1.87l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.7 1.7 0 0 0-1.87-.34 1.7 1.7 0 0 0-1.03 1.56V21a2 2 0 0 1-4 0v-.09a1.7 1.7 0 0 0-1.11-1.56 1.7 1.7 0 0 0-1.87.34l-.06.06A2 2 0 1 1 4.13 16.92l.06-.06a1.7 1.7 0 0 0 .34-1.87 1.7 1.7 0 0 0-1.56-1.03H3a2 2 0 0 1 0-4h.09a1.7 1.7 0 0 0 1.56-1.11 1.7 1.7 0 0 0-.34-1.87l-.06-.06A2 2 0 1 1 7.08 4.13l.06.06a1.7 1.7 0 0 0 1.87.34H9a1.7 1.7 0 0 0 1.03-1.56V3a2 2 0 0 1 4 0v.09c0 .68.4 1.3 1.03 1.56a1.7 1.7 0 0 0 1.87-.34l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.7 1.7 0 0 0-.34 1.87V9c.26.63.88 1.03 1.56 1.03H21a2 2 0 0 1 0 4h-.09a1.7 1.7 0 0 0-1.51 1z"
                  stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"
                />
              </svg>
            </button>
            {#if node.type !== 'datasource'}
              <button
                class="node-action node-remove"
                type="button"
                aria-label={`Remove ${lbl.title}`}
                title="Remove"
                onpointerdown={(e) => e.stopPropagation()}
                onclick={() => removeNode(node.id)}
              >×</button>
            {/if}
          {/if}
        </div>
        <div class="node-body">
          <span class="node-subtitle">{truncateSubTitle(lbl.subtitle)}</span>
        </div>
      </div>
    {/each}
  </div>
</div>

<style>
  .canvas {
    position: relative;
    width: 100%;
    height: 100%;
    min-height: 560px;
    border: 1px solid var(--color-border);
    border-radius: var(--radius-md);
    overflow: hidden;
    background-color: color-mix(in srgb, var(--color-text-primary) 4%, var(--color-surface));
    background-image: radial-gradient(
      circle,
      color-mix(in srgb, var(--color-text-secondary) 35%, transparent) 1px,
      transparent 1.5px
    );
    background-size: 20px 20px;
    background-position: 10px 10px;
  }

  .canvas-stage {
    position: absolute;
    inset: 0;
    transform-origin: 0 0;
    will-change: transform;
  }

  .zoom-controls {
    position: absolute;
    top: 8px;
    left: 8px;
    z-index: 30;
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
  .zoom-button:hover:not(:disabled) { background: var(--color-surface-hover); }
  .zoom-button:disabled { opacity: 0.4; cursor: not-allowed; }
  .zoom-reset {
    min-width: 48px;
    color: var(--color-text-secondary);
    font-variant-numeric: tabular-nums;
  }

  /* Edges */
  .edges {
    position: absolute;
    inset: 0;
    pointer-events: none;
  }
  .edge-path {
    fill: none;
    /* Match the agent-builder canvas — see
       lib/components/agentbuilder/Canvas.svelte's .edge-path. */
    stroke-width: 1;
    stroke-linecap: round;
  }
  .edge-rubber {
    stroke-dasharray: 3 4;
  }
  .edge-remove {
    position: absolute;
    width: 16px;
    height: 16px;
    border: 1px solid var(--color-border);
    border-radius: var(--radius-pill);
    background: var(--color-surface);
    color: var(--color-text-secondary);
    font-size: 11px;
    line-height: 1;
    padding: 0;
    cursor: pointer;
    box-shadow: var(--shadow-sm);
  }
  .edge-remove:hover { color: var(--color-danger); }

  /* Nodes */
  .node {
    position: absolute;
    display: grid;
    grid-template-rows: auto 1fr;
    border: 1px solid var(--accent, var(--color-border));
    border-left-width: 3px;
    border-radius: var(--radius-md);
    background: var(--color-surface);
    color: var(--color-text-primary);
    box-shadow: var(--shadow-sm);
    user-select: none;
    cursor: grab;
  }
  .node-readonly { cursor: default; opacity: 0.95; }
  .node:active { cursor: grabbing; }
  .node-header {
    display: flex;
    align-items: center;
    gap: 6px;
    padding: 10px 12px;
    border-bottom: 1px solid var(--color-border);
  }
  .node-dot {
    width: 8px;
    height: 8px;
    border-radius: var(--radius-pill);
    background: var(--accent, var(--color-text-secondary));
  }
  .node-title {
    flex: 1;
    min-width: 0;
    font-size: 11px;
    font-weight: 700;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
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
    border-radius: var(--radius-sm);
    cursor: pointer;
  }
  .node-action:hover { background: var(--color-surface-hover); color: var(--color-text-primary); }
  .node-remove { font-size: 16px; line-height: 1; }
  .node-body {
    padding: 8px 12px 12px;
    display: flex;
    align-items: center;
  }
  .node-subtitle {
    font-size: 11px;
    color: var(--color-text-secondary);
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  /* Source connector on the LEFT edge of every node except Datasource. */
  .connector-out {
    position: absolute;
    top: 50%;
    left: -4.6px;
    transform: translateY(-50%);
    width: 9.2px;
    height: 9.2px;
    border-radius: var(--radius-pill);
    background: var(--accent, var(--color-text-secondary));
    border: 1.5px solid var(--color-surface);
    cursor: crosshair;
    z-index: 3;
  }
  .connector-out:hover { transform: translateY(-50%) scale(1.2); }

  /* Slot ports on the RIGHT edge of host nodes. The port absorbs pointer
     events so elementFromPoint can detect it; it sits *inside* the node
     using top/left relative to the node's box. */
  .slot-port {
    position: absolute;
    width: 10.4px;
    height: 10.4px;
    border-radius: var(--radius-pill);
    background: var(--slot-color, var(--color-text-secondary));
    border: 1.5px solid var(--color-surface);
    box-shadow: 0 0 0 1px color-mix(in srgb, var(--slot-color, var(--color-text-secondary)) 30%, transparent);
    cursor: cell;
  }
</style>
