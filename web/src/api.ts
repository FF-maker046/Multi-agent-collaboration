import type {
  ChatMessage,
  ChatSendResponse,
  ConversationSummary,
  MemoryItem,
  MemoryLayer,
  MemoryStatus,
  SettingsPublic,
  SystemStatus,
  TaskEventItem,
  TaskItem,
} from "./types";

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
    ...init,
  });
  if (!res.ok) {
    let detail = `请求失败 (${res.status})`;
    try {
      const data = await res.json();
      if (data?.detail) detail = String(data.detail);
    } catch {
      // ignore non-json errors
    }
    throw new Error(detail);
  }
  return res.json() as Promise<T>;
}

export const api = {
  getStatus: () => request<SystemStatus>("/api/system/status"),

  updateSettings: (payload: Record<string, unknown>) =>
    request<SettingsPublic>("/api/system/settings", {
      method: "PUT",
      body: JSON.stringify(payload),
    }),

  getPersona: () => request<{ content: string; path: string }>("/api/system/persona"),

  updatePersona: (content: string) =>
    request<{ content: string; path: string }>("/api/system/persona", {
      method: "PUT",
      body: JSON.stringify({ content }),
    }),

  getAgyModels: () =>
    request<{ installed: boolean; models: string[] }>("/api/system/agy/models"),

  listConversations: () => request<ConversationSummary[]>("/api/conversations"),

  createConversation: (title = "新对话") =>
    request<ConversationSummary>(`/api/conversations?title=${encodeURIComponent(title)}`, {
      method: "POST",
    }),

  getMessages: (convId: string) =>
    request<ChatMessage[]>(`/api/conversations/${convId}/messages`),

  deleteConversation: (convId: string) =>
    request<{ deleted: boolean }>(`/api/conversations/${convId}`, {
      method: "DELETE",
    }),

  sendChat: (message: string, conversationId?: string | null) =>
    request<ChatSendResponse>("/api/chat", {
      method: "POST",
      body: JSON.stringify({
        message,
        conversation_id: conversationId ?? null,
      }),
    }),

  listMemories: (params?: { layer?: MemoryLayer; status?: MemoryStatus; query?: string }) => {
    const sp = new URLSearchParams();
    if (params?.layer) sp.set("layer", params.layer);
    if (params?.status) sp.set("status", params.status);
    if (params?.query) sp.set("query", params.query);
    const qs = sp.toString();
    return request<MemoryItem[]>(`/api/memories${qs ? `?${qs}` : ""}`);
  },

  createMemory: (payload: {
    layer: MemoryLayer;
    title: string;
    content: string;
    tags?: string[];
    pinned?: boolean;
    importance?: number;
  }) =>
    request<MemoryItem>("/api/memories", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  updateMemory: (id: string, payload: Partial<MemoryItem>) =>
    request<MemoryItem>(`/api/memories/${id}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),

  deleteMemory: (id: string) =>
    request<{ deleted: boolean }>(`/api/memories/${id}`, {
      method: "DELETE",
    }),

  listTasks: () => request<TaskItem[]>("/api/tasks"),

  createTask: (payload: {
    title: string;
    engine?: string;
    workdir?: string;
    prompt: string;
    sandbox?: string;
    model?: string;
  }) =>
    request<TaskItem>("/api/tasks", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getTaskDetail: (taskId: string) =>
    request<{ task: TaskItem; events: TaskEventItem[] }>(`/api/tasks/${taskId}`),

  approveTask: (taskId: string) =>
    request<TaskItem>(`/api/tasks/${taskId}/approve`, { method: "POST" }),

  rejectTask: (taskId: string) =>
    request<TaskItem>(`/api/tasks/${taskId}/reject`, { method: "POST" }),

  cancelTask: (taskId: string) =>
    request<TaskItem>(`/api/tasks/${taskId}/cancel`, { method: "POST" }),
};

export function createTaskSocket(
  taskId: string,
  onPayload: (data: { kind: string; task_id: string; event?: TaskEventItem; task?: TaskItem }) => void
): WebSocket {
  const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
  const ws = new WebSocket(`${proto}//${window.location.host}/ws/tasks/${taskId}`);
  ws.onmessage = (ev) => {
    try {
      const parsed = JSON.parse(ev.data);
      onPayload(parsed);
    } catch {
      // ignore malformed ws frame
    }
  };
  return ws;
}
