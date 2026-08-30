import { Filter, Layers, Search } from "lucide-react";
import type { GraphLayer } from "./graphTypes";
import { NODE_TYPE_COLOR } from "./graphTypes";

const NODE_TYPE_LABELS: Record<string, string> = {
  file: "源码文件",
  module: "模块",
  config: "配置",
  document: "文档",
  service: "服务",
  table: "数据表",
  endpoint: "接口",
  pipeline: "流水线",
  schema: "Schema",
  resource: "资源",
};

interface GraphFiltersProps {
  layers: GraphLayer[];
  activeLayerIds: Set<string>;
  onToggleLayer: (layerId: string) => void;
  activeNodeTypes: Set<string>;
  onToggleNodeType: (type: string) => void;
  searchQuery: string;
  onSearchChange: (q: string) => void;
  stats: {
    totalNodes: number;
    totalEdges: number;
    visibleNodes: number;
    typeCount: Map<string, number>;
  };
}

export function GraphFilters({
  layers,
  activeLayerIds,
  onToggleLayer,
  activeNodeTypes,
  onToggleNodeType,
  searchQuery,
  onSearchChange,
  stats,
}: GraphFiltersProps) {
  return (
    <aside className="flex w-56 shrink-0 flex-col border-r border-warm-border bg-white overflow-y-auto">
      <div className="border-b border-warm-border p-3">
        <div className="relative">
          <Search className="absolute left-2.5 top-2.5 h-3.5 w-3.5 text-text-muted" />
          <input
            type="text"
            value={searchQuery}
            onChange={(e) => onSearchChange(e.target.value)}
            placeholder="搜索节点..."
            className="w-full rounded-lg border border-warm-border bg-warm-white py-2 pr-3 pl-8 text-xs text-text-primary placeholder:text-text-muted outline-none focus:border-tea-light focus:ring-1 focus:ring-tea-light"
          />
        </div>
      </div>

      {layers.length > 0 && (
        <div className="border-b border-warm-border p-3">
          <div className="mb-2 flex items-center gap-1.5 text-[10px] font-medium text-text-secondary">
            <Layers className="h-3 w-3" />
            架构层级
          </div>
          <div className="space-y-1">
            {layers.map((layer) => (
              <label
                key={layer.id}
                className="flex items-center gap-2 rounded px-1.5 py-1 text-xs transition-colors hover:bg-warm-white cursor-pointer"
              >
                <input
                  type="checkbox"
                  checked={activeLayerIds.has(layer.id)}
                  onChange={() => onToggleLayer(layer.id)}
                  className="h-3 w-3 rounded border-warm-border text-tea focus:ring-tea"
                />
                <div className="min-w-0 flex-1">
                  <div className="truncate font-medium text-text-primary">{layer.name}</div>
                  <div className="truncate text-[10px] text-text-muted">{layer.nodeIds.length} nodes</div>
                </div>
              </label>
            ))}
          </div>
        </div>
      )}

      <div className="border-b border-warm-border p-3">
        <div className="mb-2 flex items-center gap-1.5 text-[10px] font-medium text-text-secondary">
          <Filter className="h-3 w-3" />
          节点类型
        </div>
        <div className="space-y-1">
          {Object.entries(NODE_TYPE_LABELS).map(([type, label]) => {
            const count = stats.typeCount.get(type) ?? 0;
            if (count === 0) return null;
            const color = NODE_TYPE_COLOR[type as keyof typeof NODE_TYPE_COLOR] ?? "#64748b";
            return (
              <label
                key={type}
                className="flex items-center gap-2 rounded px-1.5 py-1 text-xs transition-colors hover:bg-warm-white cursor-pointer"
              >
                <input
                  type="checkbox"
                  checked={activeNodeTypes.has(type)}
                  onChange={() => onToggleNodeType(type)}
                  className="h-3 w-3 rounded border-warm-border text-tea focus:ring-tea"
                />
                <span
                  className="h-2.5 w-2.5 shrink-0 rounded-full"
                  style={{ backgroundColor: color }}
                />
                <span className="flex-1 text-text-primary">{label}</span>
                <span className="text-[10px] text-text-muted">{count}</span>
              </label>
            );
          })}
        </div>
      </div>

      <div className="p-3 text-[10px] text-text-muted">
        <div>节点: {stats.visibleNodes} / {stats.totalNodes}</div>
        <div>边: {stats.totalEdges}</div>
      </div>
    </aside>
  );
}
