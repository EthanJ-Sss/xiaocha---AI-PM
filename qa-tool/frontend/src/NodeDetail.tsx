import { ArrowDownLeft, ArrowUpRight, Code, FileText, Tag, X } from "lucide-react";
import type { GraphNode, GraphEdge, GraphLayer } from "./graphTypes";
import { NODE_TYPE_COLOR } from "./graphTypes";

interface NodeDetailProps {
  node: GraphNode;
  layer: GraphLayer | null;
  incoming: GraphEdge[];
  outgoing: GraphEdge[];
  allNodes: GraphNode[];
  onClose: () => void;
  onSelectNode: (id: string) => void;
  onAskAboutNode?: (name: string, summary: string) => void;
}

function findNodeName(nodes: GraphNode[], id: string): string {
  return nodes.find((n) => n.id === id)?.name ?? id.split(":").pop() ?? id;
}

const COMPLEXITY_LABELS: Record<string, { label: string; color: string }> = {
  simple: { label: "简单", color: "text-green-600 bg-green-50" },
  moderate: { label: "中等", color: "text-amber-600 bg-amber-50" },
  complex: { label: "复杂", color: "text-red-600 bg-red-50" },
};

export function NodeDetail({
  node,
  layer,
  incoming,
  outgoing,
  allNodes,
  onClose,
  onSelectNode,
  onAskAboutNode,
}: NodeDetailProps) {
  const color = NODE_TYPE_COLOR[node.type] ?? "#64748b";
  const complexityInfo = node.complexity ? COMPLEXITY_LABELS[node.complexity] : null;

  return (
    <aside className="flex w-72 shrink-0 flex-col border-l border-warm-border bg-white overflow-y-auto">
      <div className="flex items-start justify-between border-b border-warm-border p-4">
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2">
            <span
              className="h-2.5 w-2.5 shrink-0 rounded-full"
              style={{ backgroundColor: color }}
            />
            <span className="text-[10px] font-medium uppercase tracking-wider" style={{ color }}>
              {node.type}
            </span>
            {complexityInfo && (
              <span className={`rounded-full px-1.5 py-px text-[10px] font-medium ${complexityInfo.color}`}>
                {complexityInfo.label}
              </span>
            )}
          </div>
          <h3 className="mt-1 text-sm font-bold text-text-primary break-all">{node.name}</h3>
        </div>
        <button
          onClick={onClose}
          className="shrink-0 rounded p-1 text-text-muted hover:bg-warm-white"
        >
          <X className="h-4 w-4" />
        </button>
      </div>

      <div className="space-y-3 p-4">
        {node.summary && (
          <div>
            <div className="mb-1 text-[10px] font-medium text-text-secondary">
              <FileText className="mr-1 inline h-3 w-3" />
              摘要
            </div>
            <p className="text-xs leading-relaxed text-text-primary">{node.summary}</p>
          </div>
        )}

        {node.filePath && (
          <div>
            <div className="mb-1 text-[10px] font-medium text-text-secondary">
              <Code className="mr-1 inline h-3 w-3" />
              路径
            </div>
            <p className="break-all text-xs font-mono text-text-muted">{node.filePath}</p>
          </div>
        )}

        {node.tags && node.tags.length > 0 && (
          <div>
            <div className="mb-1 text-[10px] font-medium text-text-secondary">
              <Tag className="mr-1 inline h-3 w-3" />
              标签
            </div>
            <div className="flex flex-wrap gap-1">
              {node.tags.map((tag) => (
                <span
                  key={tag}
                  className="rounded-full bg-tea-bg px-2 py-0.5 text-[10px] font-medium text-tea"
                >
                  {tag}
                </span>
              ))}
            </div>
          </div>
        )}

        {layer && (
          <div>
            <div className="mb-1 text-[10px] font-medium text-text-secondary">
              架构层级
            </div>
            <div className="rounded bg-warm-white px-2 py-1.5">
              <div className="text-xs font-medium text-text-primary">{layer.name}</div>
              <div className="mt-0.5 text-[10px] text-text-muted">{layer.description}</div>
            </div>
          </div>
        )}

        {outgoing.length > 0 && (
          <div>
            <div className="mb-1 flex items-center gap-1 text-[10px] font-medium text-text-secondary">
              <ArrowUpRight className="h-3 w-3" />
              出边 ({outgoing.length})
            </div>
            <div className="space-y-0.5">
              {outgoing.slice(0, 15).map((edge, i) => (
                <button
                  key={i}
                  onClick={() => onSelectNode(edge.target)}
                  className="flex w-full items-center gap-2 rounded px-2 py-1 text-left text-xs transition-colors hover:bg-warm-white"
                >
                  <span className="shrink-0 rounded bg-slate-100 px-1 py-px text-[9px] text-text-muted">
                    {edge.type}
                  </span>
                  <span className="truncate text-text-primary">
                    {findNodeName(allNodes, edge.target)}
                  </span>
                </button>
              ))}
              {outgoing.length > 15 && (
                <div className="px-2 text-[10px] text-text-muted">
                  ...还有 {outgoing.length - 15} 条
                </div>
              )}
            </div>
          </div>
        )}

        {incoming.length > 0 && (
          <div>
            <div className="mb-1 flex items-center gap-1 text-[10px] font-medium text-text-secondary">
              <ArrowDownLeft className="h-3 w-3" />
              入边 ({incoming.length})
            </div>
            <div className="space-y-0.5">
              {incoming.slice(0, 15).map((edge, i) => (
                <button
                  key={i}
                  onClick={() => onSelectNode(edge.source)}
                  className="flex w-full items-center gap-2 rounded px-2 py-1 text-left text-xs transition-colors hover:bg-warm-white"
                >
                  <span className="shrink-0 rounded bg-slate-100 px-1 py-px text-[9px] text-text-muted">
                    {edge.type}
                  </span>
                  <span className="truncate text-text-primary">
                    {findNodeName(allNodes, edge.source)}
                  </span>
                </button>
              ))}
              {incoming.length > 15 && (
                <div className="px-2 text-[10px] text-text-muted">
                  ...还有 {incoming.length - 15} 条
                </div>
              )}
            </div>
          </div>
        )}

        {onAskAboutNode && (
          <button
            onClick={() => onAskAboutNode(node.name, node.summary)}
            className="mt-2 flex w-full items-center justify-center gap-1.5 rounded-lg bg-tea px-3 py-2 text-xs font-medium text-white shadow-sm transition-colors hover:bg-tea/90"
          >
            <Code className="h-3.5 w-3.5" />
            问小码
          </button>
        )}
      </div>
    </aside>
  );
}
