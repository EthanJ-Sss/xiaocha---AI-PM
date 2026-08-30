import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  BookOpen,
  ChevronDown,
  Clock,
  FileText,
  MessageSquare,
  Network,
  Plus,
  RefreshCw,
  Search,
  Send,
  Trash2,
  X,
  Code,
} from "lucide-react";
import { api, streamChat } from "./api";
import type { Feature, Changelist, ChatMessage, ChatSession } from "./types";
import type { KnowledgeGraph } from "./graphTypes";
import { Markdown } from "./Markdown";
import { lazy, Suspense } from "react";

const KnowledgeGraphView = lazy(() => import("./KnowledgeGraph"));

type Tab = "features" | "chat" | "changes" | "graph" | "report";

const STORAGE_KEY = "qa-tool-sessions";
const ACTIVE_SESSION_KEY = "qa-tool-active-session";

function loadSessions(): ChatSession[] {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    return raw ? JSON.parse(raw) : [];
  } catch {
    return [];
  }
}

function saveSessions(sessions: ChatSession[]) {
  localStorage.setItem(STORAGE_KEY, JSON.stringify(sessions));
}

function createSession(featureId: string | null): ChatSession {
  return {
    id: crypto.randomUUID?.() ?? `s-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
    title: "新对话",
    featureId,
    messages: [],
    createdAt: Date.now(),
    updatedAt: Date.now(),
  };
}

function deriveTitle(messages: ChatMessage[]): string {
  const first = messages.find((m) => m.role === "user");
  if (!first) return "新对话";
  const text = first.content.slice(0, 30);
  return text.length < first.content.length ? text + "..." : text;
}

function formatTime(ts: number): string {
  const d = new Date(ts);
  const now = new Date();
  const isToday = d.toDateString() === now.toDateString();
  if (isToday) return d.toLocaleTimeString("zh-CN", { hour: "2-digit", minute: "2-digit" });
  return d.toLocaleDateString("zh-CN", { month: "short", day: "numeric" });
}

export default function App() {
  const [tab, setTab] = useState<Tab>("features");
  const [features, setFeatures] = useState<Feature[]>([]);
  const [featuresLoading, setFeaturesLoading] = useState(false);
  const [featuresError, setFeaturesError] = useState("");
  const [syncing, setSyncing] = useState(false);
  const [searchQuery, setSearchQuery] = useState("");
  const [ownerFilter, setOwnerFilter] = useState<string | null>(null);
  const [selectedFeature, setSelectedFeature] = useState<Feature | null>(null);
  const [fileContent, setFileContent] = useState<string | null>(null);
  const [fileLoading, setFileLoading] = useState(false);
  const [selectedFile, setSelectedFile] = useState("");

  const [sessions, setSessions] = useState<ChatSession[]>(() => loadSessions());
  const [activeSessionId, setActiveSessionId] = useState<string | null>(
    () => localStorage.getItem(ACTIVE_SESSION_KEY),
  );
  const [chatInput, setChatInput] = useState("");
  const [chatLoading, setChatLoading] = useState(false);
  const [chatStatus, setChatStatus] = useState("");
  const chatEndRef = useRef<HTMLDivElement>(null);

  const activeSession = useMemo(
    () => sessions.find((s) => s.id === activeSessionId) ?? null,
    [sessions, activeSessionId],
  );
  const chatMessages = activeSession?.messages ?? [];
  const chatContext = activeSession?.featureId ?? null;

  const [dailySummary, setDailySummary] = useState("");
  const [dailyChangelists, setDailyChangelists] = useState<Changelist[]>([]);
  const [dailyDate, setDailyDate] = useState("");
  const [changesLoading, setChangesLoading] = useState(false);
  const [showRawCLs, setShowRawCLs] = useState(false);

  const [knowledgeGraph, setKnowledgeGraph] = useState<KnowledgeGraph | null>(null);
  const [graphLoading, setGraphLoading] = useState(false);
  const [graphError, setGraphError] = useState("");

  useEffect(() => { saveSessions(sessions); }, [sessions]);
  useEffect(() => {
    if (activeSessionId) localStorage.setItem(ACTIVE_SESSION_KEY, activeSessionId);
    else localStorage.removeItem(ACTIVE_SESSION_KEY);
  }, [activeSessionId]);

  const updateSession = useCallback((id: string, patch: Partial<ChatSession>) => {
    setSessions((prev) =>
      prev.map((s) => (s.id === id ? { ...s, ...patch, updatedAt: Date.now() } : s)),
    );
  }, []);

  const startNewSession = useCallback((featureId: string | null = null) => {
    const s = createSession(featureId);
    setSessions((prev) => [s, ...prev]);
    setActiveSessionId(s.id);
    return s;
  }, []);

  const deleteSession = useCallback((id: string) => {
    setSessions((prev) => prev.filter((s) => s.id !== id));
    if (activeSessionId === id) {
      setSessions((prev) => {
        setActiveSessionId(prev.length > 0 ? prev[0].id : null);
        return prev;
      });
    }
  }, [activeSessionId]);

  const setChatContext = useCallback((featureId: string | null) => {
    if (activeSession) {
      updateSession(activeSession.id, { featureId });
    }
  }, [activeSession, updateSession]);

  const loadFeatures = useCallback(async () => {
    setFeaturesLoading(true);
    setFeaturesError("");
    try {
      const res = await api.getFeatures();
      setFeatures(res.features);
      if (res.error) setFeaturesError(res.error);
    } catch (err) {
      setFeaturesError(err instanceof Error ? err.message : "Failed to load");
    } finally {
      setFeaturesLoading(false);
    }
  }, []);

  const syncAndLoad = useCallback(async () => {
    setSyncing(true);
    try { await api.syncFeatures(); } catch {}
    setSyncing(false);
    await loadFeatures();
  }, [loadFeatures]);

  const loadChanges = useCallback(async (refresh = false) => {
    setChangesLoading(true);
    try {
      const res = refresh ? await api.refreshChanges() : await api.getChanges();
      setDailySummary(res.summary);
      setDailyChangelists(res.changelists);
      setDailyDate(res.date);
    } catch { setDailySummary("Failed to load changes"); }
    setChangesLoading(false);
  }, []);

  const graphLoadAttempted = useRef(false);

  const loadGraph = useCallback(async () => {
    if (graphLoadAttempted.current) return;
    graphLoadAttempted.current = true;
    setGraphLoading(true);
    setGraphError("");
    try {
      const data = await api.getKnowledgeGraph();
      if ("error" in data) {
        setGraphError((data as { error: string }).error);
      } else {
        setKnowledgeGraph(data);
      }
    } catch (err) {
      setGraphError(err instanceof Error ? err.message : "Failed to load knowledge graph");
    }
    setGraphLoading(false);
  }, []);

  useEffect(() => { syncAndLoad(); }, [syncAndLoad]);
  useEffect(() => { if (tab === "changes") loadChanges(); }, [tab, loadChanges]);
  useEffect(() => { if (tab === "graph") loadGraph(); }, [tab, loadGraph]);
  useEffect(() => { chatEndRef.current?.scrollIntoView({ behavior: "smooth" }); }, [chatMessages]);

  const openFile = useCallback(async (featureId: string, filename: string) => {
    setSelectedFile(filename);
    setFileLoading(true);
    try {
      const res = await api.getFeatureFile(featureId, filename);
      setFileContent(res.content);
    } catch { setFileContent("Failed to load file"); }
    setFileLoading(false);
  }, []);

  const askAboutFeature = useCallback((feature: Feature) => {
    const s = startNewSession(feature.id);
    setActiveSessionId(s.id);
    setTab("chat");
  }, [startNewSession]);

  const askAboutNode = useCallback((nodeName: string, summary: string) => {
    const s = startNewSession(null);
    setActiveSessionId(s.id);
    setChatInput(`关于 ${nodeName}，${summary}`);
    setTab("chat");
  }, [startNewSession]);

  const sendMessage = useCallback(async () => {
    const text = chatInput.trim();
    if (!text || chatLoading) return;

    let sid = activeSessionId;
    if (!sid) {
      const s = startNewSession(null);
      sid = s.id;
    }

    const userMsg: ChatMessage = { role: "user", content: text };
    const placeholderMsg: ChatMessage = { role: "assistant", content: "" };

    setSessions((prev) =>
      prev.map((s) => {
        if (s.id !== sid) return s;
        const newMsgs = [...s.messages, userMsg, placeholderMsg];
        return { ...s, messages: newMsgs, title: s.messages.length === 0 ? deriveTitle([userMsg]) : s.title, updatedAt: Date.now() };
      }),
    );
    setChatInput("");
    setChatLoading(true);

    const featureId = sessions.find((s) => s.id === sid)?.featureId ?? null;
    const history = (sessions.find((s) => s.id === sid)?.messages ?? []).map((m) => ({ role: m.role, content: m.content }));

    const currentSid = sid;
    await streamChat(
      text,
      featureId,
      history,
      (accumulated) => {
        setChatStatus("");
        setSessions((prev) =>
          prev.map((s) => {
            if (s.id !== currentSid) return s;
            const msgs = [...s.messages];
            msgs[msgs.length - 1] = { role: "assistant", content: accumulated };
            return { ...s, messages: msgs, updatedAt: Date.now() };
          }),
        );
      },
      () => { setChatStatus(""); },
      (msg) => {
        setChatStatus("");
        setSessions((prev) =>
          prev.map((s) => {
            if (s.id !== currentSid) return s;
            const msgs = [...s.messages];
            msgs[msgs.length - 1] = { role: "assistant", content: `Error: ${msg}` };
            return { ...s, messages: msgs, updatedAt: Date.now() };
          }),
        );
      },
      (status) => { setChatStatus(status); },
    );
    setChatLoading(false);
  }, [chatInput, chatLoading, activeSessionId, sessions, startNewSession]);

  const owners = useMemo(() => {
    const map = new Map<string, number>();
    for (const f of features) {
      if (f.owner) map.set(f.owner, (map.get(f.owner) ?? 0) + 1);
    }
    return [...map.entries()].sort((a, b) => b[1] - a[1]);
  }, [features]);

  const filteredFeatures = useMemo(() => {
    let list = features;
    if (ownerFilter) list = list.filter((f) => f.owner === ownerFilter);
    if (searchQuery) {
      const q = searchQuery.toLowerCase();
      list = list.filter((f) =>
        f.id.toLowerCase().includes(q) || f.title.toLowerCase().includes(q) || f.owner.toLowerCase().includes(q),
      );
    }
    return list;
  }, [features, ownerFilter, searchQuery]);

  const tabs: Array<{ key: Tab; label: string; icon: typeof BookOpen }> = [
    { key: "features", label: "功能浏览", icon: BookOpen },
    { key: "chat", label: "问小码", icon: Code },
    { key: "graph", label: "架构图谱", icon: Network },
    { key: "changes", label: "每日变更", icon: RefreshCw },
    { key: "report", label: "新增功能", icon: FileText },
  ];

  return (
    <div className="flex h-screen flex-col bg-warm-white">
      <header className="flex items-center justify-between border-b border-warm-border bg-white px-6 py-3">
        <div className="flex items-center gap-2">
          <Code className="h-5 w-5 text-tea" />
          <h1 className="text-lg font-bold text-tea">QA Tool</h1>
          <span className="text-sm text-text-muted">DayDream</span>
        </div>
        <div className="flex gap-1">
          {tabs.map(({ key, label, icon: Icon }) => (
            <button
              key={key}
              onClick={() => setTab(key)}
              className={`flex items-center gap-1.5 rounded-lg px-4 py-2 text-sm font-medium transition-colors ${
                tab === key ? "bg-tea text-white shadow-sm" : "text-text-secondary hover:bg-tea-bg hover:text-tea"
              }`}
            >
              <Icon className="h-4 w-4" />
              {label}
            </button>
          ))}
        </div>
      </header>

      <div className="flex min-h-0 flex-1">
        {/* Sidebar: Features when not in chat, Sessions when in chat */}
        <aside className="flex w-72 shrink-0 flex-col border-r border-warm-border bg-white">
          {tab === "chat" ? (
            <>
              {/* Session list sidebar */}
              <div className="flex items-center justify-between border-b border-warm-border px-3 py-2">
                <span className="text-xs font-medium text-text-secondary">历史对话</span>
                <button
                  onClick={() => startNewSession(null)}
                  className="flex items-center gap-1 rounded px-2 py-1 text-[10px] font-medium text-tea transition-colors hover:bg-tea-bg"
                >
                  <Plus className="h-3 w-3" />
                  新对话
                </button>
              </div>
              <div className="min-h-0 flex-1 overflow-y-auto">
                {sessions.length === 0 ? (
                  <div className="px-4 py-8 text-center text-xs text-text-muted">
                    暂无历史对话
                  </div>
                ) : (
                  sessions.map((s) => (
                    <div
                      key={s.id}
                      className={`group flex items-start gap-2 border-b border-warm-border/50 px-3 py-2.5 cursor-pointer transition-colors ${
                        activeSessionId === s.id ? "bg-tea-bg border-l-2 border-l-tea" : "hover:bg-warm-white"
                      }`}
                      onClick={() => setActiveSessionId(s.id)}
                    >
                      <MessageSquare className="mt-0.5 h-3.5 w-3.5 shrink-0 text-text-muted" />
                      <div className="min-w-0 flex-1">
                        <div className="truncate text-xs font-medium text-text-primary">
                          {s.title}
                        </div>
                        <div className="mt-0.5 flex items-center gap-2 text-[10px] text-text-muted">
                          <span>{s.messages.length} 条消息</span>
                          {s.featureId && (
                            <span className="rounded bg-tea-bg px-1 text-tea">{s.featureId}</span>
                          )}
                        </div>
                        <div className="mt-0.5 flex items-center gap-1 text-[10px] text-text-muted">
                          <Clock className="h-2.5 w-2.5" />
                          {formatTime(s.updatedAt)}
                        </div>
                      </div>
                      <button
                        onClick={(e) => { e.stopPropagation(); deleteSession(s.id); }}
                        className="shrink-0 rounded p-1 text-text-muted opacity-0 transition-opacity hover:bg-red-50 hover:text-red-500 group-hover:opacity-100"
                        title="删除"
                      >
                        <Trash2 className="h-3 w-3" />
                      </button>
                    </div>
                  ))
                )}
              </div>
              <div className="border-t border-warm-border px-4 py-2 text-xs text-text-muted">
                {sessions.length} 个对话
              </div>
            </>
          ) : (
            <>
              {/* Feature list sidebar */}
              <div className="flex items-center justify-between border-b border-warm-border px-3 py-2">
                <span className="text-xs font-medium text-text-secondary">Features</span>
                <button
                  onClick={syncAndLoad}
                  disabled={syncing}
                  className="flex items-center gap-1 rounded px-2 py-1 text-[10px] font-medium text-tea transition-colors hover:bg-tea-bg disabled:opacity-40"
                >
                  <RefreshCw className={`h-3 w-3 ${syncing ? "animate-spin" : ""}`} />
                  {syncing ? "同步中..." : "P4 Sync"}
                </button>
              </div>

              <div className="border-b border-warm-border p-3">
                <div className="relative">
                  <Search className="absolute left-2.5 top-2.5 h-4 w-4 text-text-muted" />
                  <input
                    type="text"
                    value={searchQuery}
                    onChange={(e) => setSearchQuery(e.target.value)}
                    placeholder="搜索功能..."
                    className="w-full rounded-lg border border-warm-border bg-warm-white py-2 pr-3 pl-9 text-sm text-text-primary placeholder:text-text-muted outline-none focus:border-tea-light focus:ring-1 focus:ring-tea-light"
                  />
                </div>
              </div>

              {owners.length > 0 && (
                <div className="flex flex-wrap gap-1 border-b border-warm-border px-3 py-2">
                  <button
                    onClick={() => setOwnerFilter(null)}
                    className={`rounded-full px-2.5 py-0.5 text-xs font-medium transition-colors ${
                      ownerFilter === null ? "bg-tea text-white" : "bg-warm-white text-text-secondary hover:bg-tea-bg"
                    }`}
                  >
                    全部
                  </button>
                  {owners.map(([owner, count]) => (
                    <button
                      key={owner}
                      onClick={() => setOwnerFilter(ownerFilter === owner ? null : owner)}
                      className={`rounded-full px-2.5 py-0.5 text-xs font-medium transition-colors ${
                        ownerFilter === owner ? "bg-tea text-white" : "bg-warm-white text-text-secondary hover:bg-tea-bg"
                      }`}
                    >
                      {owner} ({count})
                    </button>
                  ))}
                </div>
              )}

              <div className="min-h-0 flex-1 overflow-y-auto">
                {featuresLoading ? (
                  <div className="flex items-center justify-center py-12">
                    <div className="h-6 w-6 animate-spin rounded-full border-2 border-tea border-t-transparent" />
                  </div>
                ) : featuresError ? (
                  <p className="px-4 py-6 text-center text-sm text-red-500">{featuresError}</p>
                ) : (
                  filteredFeatures.map((feature) => (
                    <button
                      key={feature.id}
                      onClick={() => {
                        setSelectedFeature(feature);
                        setFileContent(null);
                        setSelectedFile("");
                        if (tab !== "features") setTab("features");
                      }}
                      className={`flex w-full flex-col gap-1 border-b border-warm-border/50 px-4 py-3 text-left transition-colors ${
                        selectedFeature?.id === feature.id ? "bg-tea-bg border-l-2 border-l-tea" : "hover:bg-warm-white"
                      }`}
                    >
                      <span className="text-xs font-bold text-tea">{feature.id}</span>
                      {feature.title && (
                        <span className="line-clamp-2 text-xs leading-relaxed text-text-secondary">{feature.title}</span>
                      )}
                      <div className="flex flex-wrap gap-1 mt-0.5">
                        {feature.owner && <span className="rounded-full bg-tea-bg px-2 py-px text-[10px] font-medium text-tea">{feature.owner}</span>}
                        {feature.priority && <span className="rounded-full bg-amber-50 px-2 py-px text-[10px] font-medium text-amber-700">{feature.priority}</span>}
                      </div>
                    </button>
                  ))
                )}
              </div>

              <div className="border-t border-warm-border px-4 py-2 text-xs text-text-muted">
                {filteredFeatures.length} / {features.length} 功能
              </div>
            </>
          )}
        </aside>

        <main className="flex min-h-0 min-w-0 flex-1 flex-col">
          {/* Features view */}
          {tab === "features" && (
            <div className="flex min-h-0 flex-1 flex-col">
              {selectedFeature ? (
                <>
                  <div className="flex items-center justify-between border-b border-warm-border bg-white px-6 py-3">
                    <div>
                      <h2 className="text-sm font-bold text-text-primary">{selectedFeature.id}</h2>
                      {selectedFeature.title && <p className="mt-0.5 text-xs text-text-secondary">{selectedFeature.title}</p>}
                    </div>
                    <button
                      onClick={() => askAboutFeature(selectedFeature)}
                      className="flex items-center gap-1.5 rounded-lg bg-tea px-3 py-1.5 text-xs font-medium text-white shadow-sm transition-colors hover:bg-tea/90"
                    >
                      <Code className="h-3.5 w-3.5" />
                      问小码
                    </button>
                  </div>
                  <div className="flex min-h-0 flex-1">
                    <div className="w-48 shrink-0 overflow-y-auto border-r border-warm-border bg-white py-2">
                      {selectedFeature.files.map((file) => (
                        <button
                          key={file}
                          onClick={() => openFile(selectedFeature.id, file)}
                          className={`flex w-full items-center gap-2 px-4 py-2 text-left text-xs transition-colors ${
                            selectedFile === file ? "bg-tea-bg text-tea font-medium" : "text-text-secondary hover:bg-warm-white hover:text-text-primary"
                          }`}
                        >
                          <FileText className="h-3.5 w-3.5 shrink-0" />
                          <span className="truncate">{file}</span>
                        </button>
                      ))}
                    </div>
                    <div className="min-w-0 flex-1 overflow-y-auto bg-warm-white p-6">
                      {fileLoading ? (
                        <div className="flex items-center justify-center py-12">
                          <div className="h-6 w-6 animate-spin rounded-full border-2 border-tea border-t-transparent" />
                        </div>
                      ) : fileContent ? (
                        <div className="mx-auto max-w-3xl rounded-xl bg-white p-6 shadow-sm">
                          <Markdown content={fileContent} />
                        </div>
                      ) : (
                        <div className="flex items-center justify-center py-20 text-sm text-text-muted">点击左侧文件查看内容</div>
                      )}
                    </div>
                  </div>
                </>
              ) : (
                <div className="flex flex-1 flex-col items-center justify-center gap-3 text-text-muted">
                  <BookOpen className="h-12 w-12 opacity-30" />
                  <p className="text-sm">选择一个功能查看文档</p>
                </div>
              )}
            </div>
          )}

          {/* Chat view */}
          {tab === "chat" && (
            <div className="flex min-h-0 flex-1 flex-col">
              {chatContext && (
                <div className="flex items-center gap-2 border-b border-warm-border bg-tea-bg px-6 py-2">
                  <Code className="h-3.5 w-3.5 text-tea" />
                  <span className="text-xs font-medium text-tea">已加载上下文: {chatContext}</span>
                  <button onClick={() => setChatContext(null)} className="rounded p-0.5 text-tea hover:bg-tea/10">
                    <X className="h-3.5 w-3.5" />
                  </button>
                </div>
              )}

              <div className="min-h-0 flex-1 overflow-y-auto bg-warm-white px-6 py-4">
                {chatMessages.length === 0 ? (
                  <div className="flex h-full flex-col items-center justify-center gap-3 text-text-muted">
                    <Code className="h-12 w-12 opacity-30" />
                    <p className="text-sm">问小码关于代码和功能的问题...</p>
                  </div>
                ) : (
                  <div className="mx-auto max-w-3xl space-y-4">
                    {chatMessages.map((msg, i) => (
                      <div key={i} className={`flex ${msg.role === "user" ? "justify-end" : "justify-start"}`}>
                        <div className={`max-w-[80%] rounded-2xl px-4 py-3 ${
                          msg.role === "user" ? "bg-tea text-white rounded-br-md" : "bg-white shadow-sm rounded-bl-md"
                        }`}>
                          {msg.role === "assistant" ? (
                            msg.content ? (
                              <Markdown content={msg.content} streaming={chatLoading && i === chatMessages.length - 1} />
                            ) : (
                              <div className="flex items-center gap-2 text-sm text-text-muted">
                                <div className="h-4 w-4 animate-spin rounded-full border-2 border-tea border-t-transparent" />
                                {chatStatus || "小码分析中..."}
                              </div>
                            )
                          ) : (
                            <p className="text-sm">{msg.content}</p>
                          )}
                        </div>
                      </div>
                    ))}
                    <div ref={chatEndRef} />
                  </div>
                )}
              </div>

              <div className="border-t border-warm-border bg-white px-6 py-3">
                <div className="mx-auto flex max-w-3xl items-center gap-2">
                  <button
                    onClick={() => startNewSession(null)}
                    className="shrink-0 rounded-lg p-2 text-text-muted transition-colors hover:bg-warm-white hover:text-text-secondary"
                    title="新对话"
                  >
                    <Plus className="h-4 w-4" />
                  </button>
                  <input
                    type="text"
                    value={chatInput}
                    onChange={(e) => setChatInput(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); sendMessage(); }
                    }}
                    placeholder="问小码关于代码和功能的问题..."
                    disabled={chatLoading}
                    className="flex-1 rounded-xl border border-warm-border bg-warm-white px-4 py-2.5 text-sm text-text-primary placeholder:text-text-muted outline-none focus:border-tea-light focus:ring-1 focus:ring-tea-light disabled:opacity-50"
                  />
                  <button
                    onClick={sendMessage}
                    disabled={chatLoading || !chatInput.trim()}
                    className="shrink-0 rounded-xl bg-tea p-2.5 text-white shadow-sm transition-colors hover:bg-tea/90 disabled:opacity-40"
                  >
                    <Send className="h-4 w-4" />
                  </button>
                </div>
              </div>
            </div>
          )}

          {/* Changes view */}
          {tab === "changes" && (
            <div className="flex min-h-0 flex-1 flex-col">
              <div className="flex items-center justify-between border-b border-warm-border bg-white px-6 py-3">
                <div className="flex items-center gap-2">
                  <h2 className="text-sm font-bold text-text-primary">昨日提交汇总</h2>
                  {dailyDate && <span className="rounded-full bg-tea-bg px-2.5 py-0.5 text-[10px] font-medium text-tea">{dailyDate}</span>}
                  {dailyChangelists.length > 0 && <span className="text-xs text-text-muted">{dailyChangelists.length} 个提交</span>}
                </div>
                <span className="text-[10px] text-text-muted">每日 10:00 自动更新</span>
              </div>

              <div className="min-h-0 flex-1 overflow-y-auto bg-warm-white p-6">
                {changesLoading ? (
                  <div className="flex items-center justify-center py-12">
                    <div className="h-6 w-6 animate-spin rounded-full border-2 border-tea border-t-transparent" />
                  </div>
                ) : (
                  <div className="mx-auto max-w-3xl space-y-4">
                    <div className="rounded-xl bg-white p-6 shadow-sm">
                      <Markdown content={dailySummary} />
                    </div>
                    {dailyChangelists.length > 0 && (
                      <div className="rounded-xl bg-white shadow-sm">
                        <button onClick={() => setShowRawCLs(!showRawCLs)} className="flex w-full items-center justify-between px-6 py-3 text-left">
                          <span className="text-xs font-medium text-text-secondary">原始提交记录 ({dailyChangelists.length})</span>
                          <ChevronDown className={`h-4 w-4 text-text-muted transition-transform ${showRawCLs ? "rotate-180" : ""}`} />
                        </button>
                        {showRawCLs && (
                          <div className="border-t border-warm-border px-6 py-3 space-y-3">
                            {dailyChangelists.map((cl) => (
                              <div key={cl.cl} className="text-xs">
                                <div className="flex items-center gap-2">
                                  <span className="font-bold text-tea">CL#{cl.cl}</span>
                                  <span className="text-text-muted">{cl.user}</span>
                                  <span className="text-text-muted">{cl.date}</span>
                                </div>
                                <p className="mt-1 whitespace-pre-line text-text-secondary">{cl.description}</p>
                                {cl.files && cl.files.length > 0 && (
                                  <div className="mt-1 text-text-muted">
                                    {cl.files.slice(0, 5).map((f) => (<div key={f} className="truncate">{f}</div>))}
                                    {cl.files.length > 5 && <div>... and {cl.files.length - 5} more files</div>}
                                  </div>
                                )}
                              </div>
                            ))}
                          </div>
                        )}
                      </div>
                    )}
                  </div>
                )}
              </div>
            </div>
          )}

          {/* Graph view */}
          {tab === "graph" && (
            <div className="flex min-h-0 flex-1 flex-col">
              {graphLoading ? (
                <div className="flex flex-1 items-center justify-center">
                  <div className="flex flex-col items-center gap-3">
                    <div className="h-6 w-6 animate-spin rounded-full border-2 border-tea border-t-transparent" />
                    <span className="text-sm text-text-muted">加载知识图谱...</span>
                  </div>
                </div>
              ) : graphError ? (
                <div className="flex flex-1 flex-col items-center justify-center gap-3 text-text-muted">
                  <Network className="h-12 w-12 opacity-30" />
                  <p className="text-sm">{graphError}</p>
                  <p className="text-xs">运行 generate_knowledge_graph.py 生成知识图谱</p>
                </div>
              ) : knowledgeGraph ? (
                <Suspense
                  fallback={
                    <div className="flex flex-1 items-center justify-center">
                      <div className="h-6 w-6 animate-spin rounded-full border-2 border-tea border-t-transparent" />
                    </div>
                  }
                >
                  <KnowledgeGraphView graph={knowledgeGraph} onAskAboutNode={askAboutNode} />
                </Suspense>
              ) : (
                <div className="flex flex-1 flex-col items-center justify-center gap-3 text-text-muted">
                  <Network className="h-12 w-12 opacity-30" />
                  <p className="text-sm">暂无知识图谱数据</p>
                </div>
              )}
            </div>
          )}
          {/* Report view */}
          {tab === "report" && (
            <div className="flex min-h-0 flex-1 flex-col">
              <iframe
                src="/reports/dd_qa_report_jun.html"
                className="flex-1 border-none"
                title="新增功能报告"
              />
            </div>
          )}
        </main>
      </div>
    </div>
  );
}
