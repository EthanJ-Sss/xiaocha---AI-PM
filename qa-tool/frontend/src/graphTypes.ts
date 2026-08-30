export interface GraphNode {
  id: string;
  type: "file" | "function" | "class" | "module" | "concept" | "config" | "document" | "service" | "table" | "endpoint" | "pipeline" | "schema" | "resource";
  name: string;
  filePath?: string;
  summary: string;
  tags: string[];
  complexity?: "simple" | "moderate" | "complex";
  languageNotes?: string;
}

export interface GraphEdge {
  source: string;
  target: string;
  type: string;
  direction?: string;
  weight?: number;
}

export interface GraphLayer {
  id: string;
  name: string;
  description: string;
  nodeIds: string[];
}

export interface TourStep {
  order: number;
  title: string;
  description: string;
  nodeIds: string[];
  languageLesson?: string;
}

export interface KnowledgeGraphProject {
  name: string;
  languages: string[];
  frameworks: string[];
  description: string;
  analyzedAt: string;
  gitCommitHash: string;
}

export interface KnowledgeGraph {
  version: string;
  project: KnowledgeGraphProject;
  nodes: GraphNode[];
  edges: GraphEdge[];
  layers: GraphLayer[];
  tour: TourStep[];
}

export type NodeCategory = "code" | "config" | "docs" | "infra" | "data";

export const NODE_TYPE_CATEGORY: Record<GraphNode["type"], NodeCategory> = {
  file: "code",
  function: "code",
  class: "code",
  module: "code",
  concept: "code",
  config: "config",
  document: "docs",
  service: "infra",
  table: "data",
  endpoint: "infra",
  pipeline: "infra",
  schema: "data",
  resource: "infra",
};

export const NODE_TYPE_COLOR: Record<GraphNode["type"], string> = {
  file: "#3b82f6",
  function: "#6366f1",
  class: "#8b5cf6",
  module: "#a855f7",
  concept: "#d946ef",
  config: "#f59e0b",
  document: "#10b981",
  service: "#ef4444",
  table: "#06b6d4",
  endpoint: "#f97316",
  pipeline: "#ec4899",
  schema: "#14b8a6",
  resource: "#64748b",
};
