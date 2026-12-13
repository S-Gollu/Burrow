import { memo, useEffect, useMemo, useRef, useSyncExternalStore } from "react";
import {
  Background,
  Handle,
  Position,
  ReactFlow,
  ReactFlowProvider,
  useReactFlow,
  useNodesInitialized,
  type Node,
  type NodeProps,
  type Edge,
} from "@xyflow/react";
import {
  Aperture,
  Atom,
  CircleDot,
  Focus,
  Hexagon,
  Layers3,
  Minus,
  Orbit,
  Plus,
  Sparkles,
  Telescope,
} from "lucide-react";
import "@xyflow/react/dist/style.css";
import type { Concept, Graph } from "./types";

const icons = {
  webb: Telescope,
  mirrors: Hexagon,
  orbit: Orbit,
  sunshield: Layers3,
  nircam: Aperture,
  cliffs: Sparkles,
};
export function ConceptIcon({ id, size = 18 }: { id: string; size?: number }) {
  const Icon = icons[id as keyof typeof icons] || Atom;
  return <Icon size={size} strokeWidth={1.6} aria-hidden="true" />;
}
type MapNode = Node<
  { concept: Concept; active: boolean; root: boolean },
  "concept"
>;
const BranchNode = memo(function BranchNode({ data }: NodeProps<MapNode>) {
  const { concept, active, root } = data;
  return (
    <div
      className={`map-concept${root ? " root" : ""}${active ? " active" : ""}`}
      title={concept.label}
    >
      <Handle type="target" position={Position.Left} isConnectable={false} />
      <span className="map-concept-dot" aria-hidden="true" />
      <span className="map-concept-label">{concept.label}</span>
      <Handle type="source" position={Position.Right} isConnectable={false} />
    </div>
  );
});
const types = { concept: BranchNode };
const narrow = window.matchMedia("(max-width: 680px)");
function subscribeToWidth(update: () => void) {
  narrow.addEventListener("change", update);
  return () => narrow.removeEventListener("change", update);
}

function layout(graph: Graph, compact: boolean) {
  const root = graph.nodes[0];
  const byId = new Map(
    graph.nodes.map((node, index) => [node.id, { node, index }]),
  );
  const parent = new Map<string, Graph["edges"][number]>();
  const children = new Map(
    graph.nodes.map((node) => [node.id, [] as Concept[]]),
  );

  // A primary link connects a concept to the branch at the previous depth.
  // Other relationships remain available in the inspector.
  for (const edge of graph.edges) {
    if (edge.target === root.id) continue;
    const source = byId.get(edge.source);
    const target = byId.get(edge.target);
    const current = parent.get(edge.target);
    const currentSource = current && byId.get(current.source);
    if (
      source &&
      target &&
      source.node.depth + 1 === target.node.depth &&
      (!currentSource || source.index < currentSource.index)
    ) {
      parent.set(edge.target, edge);
    }
  }
  for (const node of graph.nodes) {
    const link = parent.get(node.id);
    if (link) children.get(link.source)?.push(node);
  }

  const positions = new Map<string, MapNode["position"]>();
  let nextRow = 0;
  function place(node: Concept, column: number): number {
    const rows = (children.get(node.id) ?? []).map((child) =>
      place(child, column + 1),
    );
    const row = rows.length ? (rows[0] + rows[rows.length - 1]) / 2 : nextRow++;
    positions.set(node.id, {
      x: column * (compact ? 134 : 222),
      y: row * (compact ? 74 : 64),
    });
    return row;
  }
  for (const node of graph.nodes) {
    if (!parent.has(node.id)) {
      place(node, 0);
      nextRow += 0.5;
    }
  }

  const nodes: MapNode[] = graph.nodes.map((concept) => ({
    id: concept.id,
    type: "concept",
    position: positions.get(concept.id)!,
    data: { concept, active: false, root: concept.id === root.id },
    ariaLabel: concept.label,
  }));
  const key = JSON.stringify([
    graph.title,
    nodes.map((node) => [node.id, node.position, parent.get(node.id)?.source]),
  ]);
  return { key, nodes, parent, children };
}

const overview = {
  padding: { x: 24, top: 24, bottom: 46 },
  maxZoom: 1.2,
};
function MapInner({
  graph,
  selected,
  select,
}: {
  graph: Graph;
  selected: string;
  select: (id: string) => void;
}) {
  const { fitView, zoomIn, zoomOut, viewportInitialized } = useReactFlow();
  const ready = useNodesInitialized();
  const compact = useSyncExternalStore(subscribeToWidth, () => narrow.matches);
  const arranged = useMemo(() => layout(graph, compact), [graph, compact]);
  const lastFit = useRef<{ key: string; topic: string; count: number } | null>(
    null,
  );
  const nodes = useMemo(
    () =>
      arranged.nodes.map((n) => ({
        ...n,
        data: { ...n.data, active: n.id === selected },
      })),
    [arranged, selected],
  );
  const edges = useMemo<Edge[]>(() => {
    const path = new Set<string>();
    for (
      let edge = arranged.parent.get(selected);
      edge;
      edge = arranged.parent.get(edge.source)
    ) {
      path.add(edge.target);
    }
    return [...arranged.parent.values()].map((e) => ({
      id: e.source + "-" + e.target,
      source: e.source,
      target: e.target,
      type: "smoothstep",
      pathOptions: { offset: 8 },
      className:
        path.has(e.target) || e.source === selected ? "active-branch" : "",
      ariaLabel: e.relation,
    }));
  }, [arranged, selected]);
  useEffect(() => {
    const previous = lastFit.current;
    if (!ready || !viewportInitialized || previous?.key === arranged.key)
      return;
    const count = arranged.nodes.length;
    lastFit.current = { key: arranged.key, topic: graph.title, count };
    const branch = arranged.children.get(selected) ?? [];
    if (
      previous?.topic === graph.title &&
      previous.count < count &&
      branch.length
    ) {
      void fitView({
        ...overview,
        nodes: [{ id: selected }, ...branch.map(({ id }) => ({ id }))],
      });
    } else {
      void fitView(overview);
    }
  }, [ready, viewportInitialized, arranged, graph.title, selected, fitView]);
  return (
    <>
      <ReactFlow<MapNode>
        nodes={nodes}
        edges={edges}
        nodeTypes={types}
        fitView
        fitViewOptions={overview}
        minZoom={0.18}
        maxZoom={2.5}
        nodeOrigin={[0.5, 0.5]}
        nodesConnectable={false}
        nodesDraggable={false}
        elementsSelectable={false}
        onNodeClick={(_, n) => select(n.id)}
        onKeyDown={(e) => {
          if (e.key === "Enter" || e.key === " ") {
            const el = (e.target as HTMLElement).closest("[data-id]");
            const id = el?.getAttribute("data-id");
            if (id && graph.nodes.some((n) => n.id === id)) {
              e.preventDefault();
              select(id);
            }
          }
        }}
        nodesFocusable
        zoomOnDoubleClick={false}
      >
        <Background gap={24} size={0.9} color="#d3dbd1" />
      </ReactFlow>
      <div className="map-controls">
        <button
          title="Zoom out"
          aria-label="Zoom out"
          onClick={() => void zoomOut()}
        >
          <Minus />
        </button>
        <button
          title="Zoom in"
          aria-label="Zoom in"
          onClick={() => void zoomIn()}
        >
          <Plus />
        </button>
        <button
          title="Fit graph"
          aria-label="Fit graph"
          onClick={() => void fitView(overview)}
        >
          <Focus />
        </button>
      </div>
    </>
  );
}
export function KnowledgeMap(props: Parameters<typeof MapInner>[0]) {
  return (
    <ReactFlowProvider>
      <MapInner {...props} />
    </ReactFlowProvider>
  );
}
export function ConceptList({
  graph,
  selected,
  select,
}: {
  graph: Graph;
  selected: string;
  select: (id: string) => void;
}) {
  return (
    <div className="concept-list">
      {graph.nodes.map((n) => (
        <button
          key={n.id}
          className={selected === n.id ? "current" : ""}
          onClick={() => select(n.id)}
        >
          <ConceptIcon id={n.id} />
          <span>
            {n.label}
            <small>{n.category}</small>
          </span>
          <CircleDot size={15} />
        </button>
      ))}
    </div>
  );
}
