export interface Feature {
  id: string;
  owner: string;
  title: string;
  priority: string;
  risk: string;
  files: string[];
  mtime: number;
}

export interface FeaturesResponse {
  features: Feature[];
  error?: string;
}

export interface FileResponse {
  feature_id: string;
  filename: string;
  content: string;
}

export interface Changelist {
  cl: string;
  date: string;
  user: string;
  description: string;
  files?: string[];
}

export interface ChangesResponse {
  date: string;
  summary: string;
  changelists: Changelist[];
  generated_at: string;
}

export interface SyncResponse {
  ok: boolean;
  updated_files?: number;
  output?: string;
  error?: string;
}

export interface ChatMessage {
  role: "user" | "assistant";
  content: string;
}

export interface ChatSession {
  id: string;
  title: string;
  featureId: string | null;
  messages: ChatMessage[];
  createdAt: number;
  updatedAt: number;
}
