import type { FeaturesResponse, FileResponse, ChangesResponse, SyncResponse } from "./types";
import type { KnowledgeGraph } from "./graphTypes";

async function fetchJSON<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, init);
  if (!res.ok) {
    const text = await res.text().catch(() => res.statusText);
    throw new Error(`${res.status}: ${text}`);
  }
  return res.json();
}

export const api = {
  getFeatures: () => fetchJSON<FeaturesResponse>("/api/features"),

  syncFeatures: () => fetchJSON<SyncResponse>("/api/features/sync", { method: "POST" }),

  getFeatureFile: (featureId: string, filename: string) =>
    fetchJSON<FileResponse>(
      `/api/features/${encodeURIComponent(featureId)}/${encodeURIComponent(filename)}`,
    ),

  getChanges: () => fetchJSON<ChangesResponse>("/api/changes"),

  refreshChanges: () => fetchJSON<ChangesResponse>("/api/changes/refresh", { method: "POST" }),

  getKnowledgeGraph: () => fetchJSON<KnowledgeGraph>("/api/knowledge-graph"),
};

export async function streamChat(
  message: string,
  featureId: string | null,
  history: Array<{ role: string; content: string }>,
  onDelta: (text: string) => void,
  onDone: (full: string) => void,
  onError: (msg: string) => void,
  onStatus?: (status: string) => void,
): Promise<void> {
  const response = await fetch("/api/chat", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      message,
      feature_id: featureId,
      history: history.slice(-20),
    }),
  });

  if (!response.ok || !response.body) {
    onError(`${response.status}: ${response.statusText}`);
    return;
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let accumulated = "";

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;

    buffer += decoder.decode(value, { stream: true });
    const lines = buffer.split("\n");
    buffer = lines.pop() ?? "";

    for (const line of lines) {
      if (!line.startsWith("data: ")) continue;
      try {
        const data = JSON.parse(line.slice(6));
        if (data.type === "delta") {
          accumulated += data.content;
          onDelta(accumulated);
        } else if (data.type === "error") {
          onError(data.message);
        } else if (data.type === "done") {
          onDone(data.content);
        } else if (data.type === "status" && onStatus) {
          onStatus(data.content);
        }
      } catch {
        // skip
      }
    }
  }
}
