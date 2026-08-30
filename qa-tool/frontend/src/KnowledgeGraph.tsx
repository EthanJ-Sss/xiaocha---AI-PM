import { useCallback, useEffect, useMemo, useState } from "react";
import {
  ReactFlow,
  ReactFlowProvider,
  Background,
  Controls,
  MiniMap,
  useNodesState,
  useEdgesState,
  type Node,
  type Edge,
  type NodeMouseHandler,
  MarkerType,
  Panel,
} from "@xyflow/react";
import dagre from "@dagrejs/dagre";
import "@xyflow/react/dist/style.css";
import type { KnowledgeGraph, GraphNode, GraphEdge, GraphLayer } from "./graphTypes";
import { NODE_TYPE_COLOR } from "./graphTypes";
import { GraphFilters } from "./GraphFilters";
import { NodeDetail } from "./NodeDetail";

const MAX_VISIBLE_NODES = 300;

const EDGE_STYLES: Record<string, { strokeDasharray?: string; stroke: string }> = {
  imports: { stroke: "#94a3b8" },
  calls: { strokeDasharray: "5 3", stroke: "#6366f1" },
  depends_on: { strokeDasharray: "2 2", stroke: "#f59e0b" },
  contains: { stroke: "#d1d5db" },
  inherits: { stroke: "#8b5cf6" },
  implements: { stroke: "#a855f7" },
  configures: { stroke: "#f97316" },
  documents: { stroke: "#10b981" },
  tested_by: { strokeDasharray: "4 2", stroke: "#22c55e" },
};

function getEdgeStyle(type: string) {
  return EDGE_STYLES[type] ?? { stroke: "#cbd5e1" };
}

function layoutGraph(
  graphNodes: GraphNode[],
  graphEdges: GraphEdge[],
  visibleNodeIds: Set<string>,
): { nodes: Node[]; edges: Edge[] } {
  const g = new dagre.graphlib.Graph();
  g.setDefaultEdgeLabel(() => ({}));
  g.setGraph({ rankdir: "TB", nodesep: 60, ranksep: 80 });

  const filteredNodes = graphNodes.filter((n) => visibleNodeIds.has(n.id));
  const nodeIdSet = new Set(filteredNodes.map((n) => n.id));

  for (const node of filteredNodes) {
    const label = node.name.length > 25 ? node.name.slice(0, 22) + "..." : node.name;
    g.setNode(node.id, { width: 180, height: 50, label });
  }

  const filteredEdges = graphEdges.filter(
    (e) => nodeIdSet.has(e.source) && nodeIdSet.has(e.target),
  );

  for (const edge of filteredEdges) {
    g.setEdge(edge.source, edge.target);
  }

  dagre.layout(g);

  const nodes: Node[] = filteredNodes.map((node) => {
    const pos = g.node(node.id);
    const color = NODE_TYPE_COLOR[node.type] ?? "#64748b";
    return {
      id: node.id,
      position: { x: (pos?.x ?? 0) - 90, y: (pos?.y ?? 0) - 25 },
      data: {
        label: node.name.length > 25 ? node.name.slice(0, 22) + "..." : node.name,
        fullName: node.name,
        type: node.type,
        summary: node.summary,
        tags: node.tags,
        complexity: node.complexity,
        filePath: node.filePath,
      },
      style: {
        background: `${color}15`,
        border: `2px solid ${color}`,
        borderRadius: "8px",
        padding: "8px 12px",
        fontSize: "11px",
        fontWeight: 500,
        color: "#1e293b",
        width: 180,
        cursor: "pointer",
      },
    };
  });

  const edges: Edge[] = filteredEdges.map((edge, i) => {
    const style = getEdgeStyle(edge.type);
    return {
      id: `e-${i}`,
      source: edge.source,
      target: edge.target,
      type: "smoothstep",
      animated: edge.type === "calls",
      label: edge.type,
      labelStyle: { fontSize: 9, fill: "#94a3b8" },
      labelBgStyle: { fill: "#f8fafc", fillOpacity: 0.8 },
      style: { stroke: style.stroke, strokeDasharray: style.strokeDasharray, strokeWidth: 1.5 },
      markerEnd: { type: MarkerType.ArrowClosed, width: 12, height: 12, color: style.stroke },
    };
  });

  return { nodes, edges };
}

interface KnowledgeGraphViewProps {
  graph: KnowledgeGraph;
  onAskAboutNode?: (nodeName: string, summary: string) => void;
}

export default function KnowledgeGraphView({ graph, onAskAboutNode }: KnowledgeGraphViewProps) {
  const [nodes, setNodes, onNodesChange] = useNodesState<Node>([]);
  const [edges, setEdges, onEdgesChange] = useEdgesState<Edge>([]);
  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(null);
  const [searchQuery, setSearchQuery] = useState("");
  const [activeLayerIds, setActiveLayerIds] = useState<Set<string>>(new Set());
  const [activeNodeTypes, setActiveNodeTypes] = useState<Set<string>>(
    new Set(["file", "module", "config", "document", "service", "table", "endpoint", "pipeline", "schema", "resource"]),
  );

  useEffect(() => {
    if (graph.layers.length > 0) {
      setActiveLayerIds(new Set([graph.layers[0].id]));
    }
  }, [graph.layers]);

  const nodeIdToLayer = useMemo(() => {
    const map = new Map<string, GraphLayer>();
    for (const layer of graph.layers) {
      for (const nid of layer.nodeIds) {
        map.set(nid, layer);
      }
    }
    return map;
  }, [graph.layers]);

  const visibleNodeIds = useMemo(() => {
    const ids = new Set<string>();
    const q = searchQuery.toLowerCase();

    for (const node of graph.nodes) {
      if (!activeNodeTypes.has(node.type)) continue;

      const layer = nodeIdToLayer.get(node.id);
      if (graph.layers.length > 0 && layer && !activeLayerIds.has(layer.id)) continue;
      if (graph.layers.length > 0 && !layer && activeLayerIds.size < graph.layers.length) continue;

      if (q) {
        const matchName = node.name.toLowerCase().includes(q);
        const matchSummary = node.summary?.toLowerCase().includes(q);
        const matchTags = node.tags?.some((t) => t.toLowerCase().includes(q));
        if (!matchName && !matchSummary && !matchTags) continue;
      }

      ids.add(node.id);
    }
    return ids;
  }, [graph.nodes, graph.layers, activeLayerIds, activeNodeTypes, searchQuery, nodeIdToLayer]);

  const isTruncated = visibleNodeIds.size > MAX_VISIBLE_NODES;
  const cappedNodeIds = useMemo(() => {
    if (visibleNodeIds.size <= MAX_VISIBLE_NODES) return visibleNodeIds;
    const arr = [...visibleNodeIds];
    return new Set(arr.slice(0, MAX_VISIBLE_NODES));
  }, [visibleNodeIds]);

  useEffect(() => {
    const layout = layoutGraph(graph.nodes, graph.edges, cappedNodeIds);
    setNodes(layout.nodes);
    setEdges(layout.edges);
  }, [graph.nodes, graph.edges, cappedNodeIds, setNodes, setEdges]);

  const onNodeClick: NodeMouseHandler = useCallback((_event, node) => {
    setSelectedNodeId(node.id);
  }, []);

  const selectedGraphNode = useMemo(
    () => graph.nodes.find((n) => n.id === selectedNodeId) ?? null,
    [graph.nodes, selectedNodeId],
  );

  const selectedNodeEdges = useMemo(() => {
    if (!selectedNodeId) return { incoming: [] as GraphEdge[], outgoing: [] as GraphEdge[] };
    return {
      incoming: graph.edges.filter((e) => e.target === selectedNodeId),
      outgoing: graph.edges.filter((e) => e.source === selectedNodeId),
    };
  }, [graph.edges, selectedNodeId]);

  const stats = useMemo(() => {
    const typeCount = new Map<string, number>();
    for (const n of graph.nodes) {
      typeCount.set(n.type, (typeCount.get(n.type) ?? 0) + 1);
    }
    return {
      totalNodes: graph.nodes.length,
      totalEdges: graph.edges.length,
      visibleNodes: visibleNodeIds.size,
      typeCount,
    };
  }, [graph.nodes, graph.edges, visibleNodeIds]);

  return (
    <ReactFlowProvider>
    <div className="flex h-full min-h-0">
      <GraphFilters
        layers={graph.layers}
        activeLayerIds={activeLayerIds}
        onToggleLayer={(layerId) => {
          setActiveLayerIds((prev) => {
            const next = new Set(prev);
            if (next.has(layerId)) next.delete(layerId);
            else next.add(layerId);
            return next;
          });
        }}
        activeNodeTypes={activeNodeTypes}
        onToggleNodeType={(type) => {
          setActiveNodeTypes((prev) => {
            const next = new Set(prev);
            if (next.has(type)) next.delete(type);
            else next.add(type);
            return next;
          });
        }}
        searchQuery={searchQuery}
        onSearchChange={setSearchQuery}
        stats={stats}
      />

      <div className="relative min-w-0 flex-1">
        <ReactFlow
          nodes={nodes}
          edges={edges}
          onNodesChange={onNodesChange}
          onEdgesChange={onEdgesChange}
          onNodeClick={onNodeClick}
          fitView
          fitViewOptions={{ padding: 0.2 }}
          minZoom={0.1}
          maxZoom={2}
          proOptions={{ hideAttribution: true }}
        >
          <Background color="#e2e8f0" gap={16} />
          <Controls position="bottom-left" />
          <MiniMap
            nodeColor={(node) => NODE_TYPE_COLOR[node.data?.type as keyof typeof NODE_TYPE_COLOR] ?? "#64748b"}
            maskColor="rgba(248, 250, 252, 0.7)"
            style={{ border: "1px solid #e2e8f0", borderRadius: 8 }}
          />
          <Panel position="top-left">
            <div className="rounded-lg bg-white/90 px-3 py-1.5 text-[10px] text-text-muted shadow-sm backdrop-blur">
              {cappedNodeIds.size} / {stats.totalNodes} nodes | {graph.edges.length} edges | {graph.layers.length} layers
              {isTruncated && (
                <span className="ml-2 text-amber-600">
                  (showing {MAX_VISIBLE_NODES}/{visibleNodeIds.size}, select fewer layers)
                </span>
              )}
            </div>
          </Panel>
        </ReactFlow>
      </div>

      {selectedGraphNode && (
        <NodeDetail
          node={selectedGraphNode}
          layer={nodeIdToLayer.get(selectedGraphNode.id) ?? null}
          incoming={selectedNodeEdges.incoming}
          outgoing={selectedNodeEdges.outgoing}
          allNodes={graph.nodes}
          onClose={() => setSelectedNodeId(null)}
          onSelectNode={(id) => setSelectedNodeId(id)}
          onAskAboutNode={onAskAboutNode}
        />
      )}
    </div>
    </ReactFlowProvider>
  );
}
