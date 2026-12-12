import { memo, useEffect, useMemo } from "react";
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
  ScanLine,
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
const SymbolNode = memo(function SymbolNode({ data }: NodeProps<MapNode>) {
  const { concept, active, root } = data;
  return (
    <div
      className={
        "symbol " +
        (root ? "root " : "") +
        (active ? "active " : "") +
        "symbol-" +
        concept.id
      }
    >
      <Handle type="target" position={Position.Left} />
      <Handle type="source" position={Position.Right} />
      <div className="glyph">
        <ConceptIcon id={concept.id} size={root ? 32 : 23} />
      </div>
      <div className="symbol-name">{concept.label}</div>
    </div>
  );
});
const types = { concept: SymbolNode };
const sample: Record<string, [number, number]> = {
  webb: [0, 0],
  mirrors: [-240, -130],
  orbit: [-240, 112],
  sunshield: [15, 186],
  nircam: [203, -140],
  cliffs: [260, 70],
};
function layout(graph: Graph): MapNode[] {
  const sampleLayout =
    graph.mode === "Field collection" && graph.nodes.length <= 6;
  const children = graph.nodes.slice(1);
  return graph.nodes.map((concept, i) => {
    const angle =
      (Math.PI * 2 * (i - 1)) / Math.max(1, children.length) - Math.PI / 2;
    const radius = Math.max(240, children.length * 36);
    const pos = sampleLayout
      ? sample[concept.id]
      : i
        ? [radius * Math.cos(angle), radius * 0.78 * Math.sin(angle)]
        : [0, 0];
    return {
      id: concept.id,
      type: "concept",
      position: { x: pos[0], y: pos[1] },
      data: { concept, active: false, root: i === 0 },
      ariaLabel: concept.label,
    };
  });
}
function MapInner({
  graph,
  selected,
  select,
}: {
  graph: Graph;
  selected: string;
  select: (id: string) => void;
}) {
  const { fitView, zoomIn, zoomOut } = useReactFlow();
  const ready = useNodesInitialized();
  const arranged = useMemo(() => layout(graph), [graph]);
  const nodes = useMemo(
    () =>
      arranged.map((n) => ({
        ...n,
        data: { ...n.data, active: n.id === selected },
      })),
    [arranged, selected],
  );
  const edges = useMemo(
    () =>
      graph.edges.map((e) => ({
        id: e.source + "-" + e.target,
        source: e.source,
        target: e.target,
        type: "straight",
        style: { stroke: "#82958b", strokeWidth: 1.3 },
        ariaLabel: e.relation,
      })),
    [graph],
  );
  useEffect(() => {
    if (ready) void fitView({ padding: 0.16, maxZoom: 1.36 });
  }, [ready, arranged, fitView]);
  return (
    <ReactFlow<MapNode>
      nodes={nodes}
      edges={edges}
      nodeTypes={types}
      fitView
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
      <Background gap={20} size={1} color="#c5cec6" />
      <div className="legend">
        <span className="legend-root" />
        Topic <span className="legend-node" />
        Concept
      </div>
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
          onClick={() => void fitView({ padding: 0.16, maxZoom: 1.36 })}
        >
          <Focus />
        </button>
      </div>
    </ReactFlow>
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
export const MapViewIcon = ScanLine;
