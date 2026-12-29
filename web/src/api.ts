import { openLiveSocket, type LiveOptions } from "./liveSocket";
import type {
  AgentCatalogItem,
  AgentInstallResponse,
  AgentOpenLoginResponse,
  AgentRoleSpec,
  ChatMessage,
  ChatSendResponse,
  CollabDiffResponse,
  CollabMergeResult,
  CollabMode,
  CollabReportResponse,
  CollabRunDetail,
  CollabRunItem,
  ConversationMemberCreate,
  ConversationSummary,
  CustomAgentPayload,
  MemoryItem,
  MemoryLayer,
  MemoryStatus,
  ModelCatalogResponse,
  ReplyMode,
  SettingsPublic,
  SystemStatus,
  TaskEventItem,
  TaskItem,
  WebhookTestResponse,
  WorkflowPreview,
  WorkflowStepSpec,
  WorkflowTemplateItem,
} from "./types";

export class ApiError extends Error {
  status: number;

  constructor(status: number, detail: string) {
    super(detail);
    this.status = status;
  }
}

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
    throw new ApiError(res.status, detail);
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

  getModelCatalog: (refresh = false) =>
    request<ModelCatalogResponse>(refresh ? "/api/system/models?refresh=true" : "/api/system/models"),

  listAgents: () => request<AgentCatalogItem[]>("/api/system/agents"),

  createAgent: (payload: CustomAgentPayload) =>
    request<AgentCatalogItem>("/api/system/agents", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  updateAgent: (agentId: string, payload: Partial<CustomAgentPayload>) =>
    request<AgentCatalogItem>(`/api/system/agents/${agentId}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),

  deleteAgent: (agentId: string) =>
    request<{ deleted: boolean }>(`/api/system/agents/${agentId}`, {
      method: "DELETE",
    }),

  installAgent: (agentId: string) =>
    request<AgentInstallResponse>(`/api/system/agents/${agentId}/install`, {
      method: "POST",
    }),

  openAgentLogin: (agentId: string) =>
    request<AgentOpenLoginResponse>(`/api/system/agents/${agentId}/open-login`, {
      method: "POST",
    }),

  listCollabRoles: () => request<AgentRoleSpec[]>("/api/collab/roles"),

  listConversations: () => request<ConversationSummary[]>("/api/conversations"),

  createConversation: (title = "新群聊", members?: ConversationMemberCreate[]) =>
    request<ConversationSummary>("/api/conversations", {
      method: "POST",
      body: JSON.stringify({ title, members: members ?? null }),
    }),

  renameConversation: (convId: string, title: string) =>
    request<ConversationSummary>(`/api/conversations/${convId}`, {
      method: "PATCH",
      body: JSON.stringify({ title }),
    }),

  updateConversationMembers: (
    convId: string,
    payload: { title?: string; members: ConversationMemberCreate[]; silent?: boolean }
  ) =>
    request<ConversationSummary>(`/api/conversations/${convId}/members`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),

  getMessages: (convId: string) =>
    request<ChatMessage[]>(`/api/conversations/${convId}/messages`),

  deleteConversation: (convId: string) =>
    request<{ deleted: boolean }>(`/api/conversations/${convId}`, {
      method: "DELETE",
    }),

  sendChat: (
    message: string,
    conversationId?: string | null,
    options?: {
      collab_mode?: CollabMode | null;
      reply_mode?: ReplyMode | null;
      workdir?: string | null;
      members?: ConversationMemberCreate[] | null;
    }
  ) =>
    request<ChatSendResponse>("/api/chat", {
      method: "POST",
      body: JSON.stringify({
        message,
        conversation_id: conversationId ?? null,
        collab_mode: options?.collab_mode ?? null,
        reply_mode: options?.reply_mode ?? "parallel",
        workdir: options?.workdir ?? null,
        members: options?.members ?? null,
      }),
    }),

  sendChatStream: async (
    message: string,
    conversationId: string | null | undefined,
    options: {
      collab_mode?: CollabMode | null;
      reply_mode?: ReplyMode | null;
      workdir?: string | null;
      members?: ConversationMemberCreate[] | null;
      signal?: AbortSignal;
    },
    onEvent: (
      evt:
        | {
            event: "user_saved";
            conversation: ConversationSummary;
            user_message: ChatMessage;
            pending_members: string[];
          }
        | {
            event: "assistant_message";
            message: ChatMessage;
            pending_members: string[];
            created_memories?: MemoryItem[];
            suggested_task?: TaskItem | null;
            collab_run?: CollabRunDetail | null;
          }
        | { event: "error"; detail: string }
        | { event: "done"; conversation: ConversationSummary }
    ) => void
  ): Promise<void> => {
    const res = await fetch("/api/chat/stream", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      signal: options?.signal,
      body: JSON.stringify({
        message,
        conversation_id: conversationId ?? null,
        collab_mode: options?.collab_mode ?? null,
        reply_mode: options?.reply_mode ?? "parallel",
        workdir: options?.workdir ?? null,
        members: options?.members ?? null,
      }),
    });
    if (!res.ok || !res.body) {
      let detail = `请求失败 (${res.status})`;
      try {
        const data = await res.json();
        if (data?.detail) detail = String(data.detail);
      } catch {
        // ignore
      }
      throw new Error(detail);
    }

    const reader = res.body.getReader();
    const decoder = new TextDecoder("utf-8");
    let buffer = "";

    const flushFrame = (frame: string) => {
      const lines = frame.split(/\r?\n/);
      for (const line of lines) {
        if (!line.startsWith("data:")) continue;
        const rawJson = line.slice(5).trim();
        if (!rawJson) continue;
        try {
          const parsed = JSON.parse(rawJson);
          if (parsed && typeof parsed.event === "string") {
            onEvent(parsed);
          }
        } catch {
          // ignore malformed chunk
        }
      }
    };

    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const parts = buffer.split(/\r?\n\r?\n/);
      buffer = parts.pop() ?? "";
      for (const part of parts) {
        flushFrame(part);
      }
    }
    if (buffer.trim()) {
      flushFrame(buffer);
    }
  },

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

  listTasks: (signal?: AbortSignal) => request<TaskItem[]>("/api/tasks?include_open=true", { signal }),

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

  getTaskDetail: (taskId: string, signal?: AbortSignal) =>
    request<{ task: TaskItem; events: TaskEventItem[] }>(`/api/tasks/${taskId}`, { signal }),

  approveTask: (taskId: string) =>
    request<TaskItem>(`/api/tasks/${taskId}/approve`, { method: "POST" }),

  rejectTask: (taskId: string) =>
    request<TaskItem>(`/api/tasks/${taskId}/reject`, { method: "POST" }),

  cancelTask: (taskId: string) =>
    request<TaskItem>(`/api/tasks/${taskId}/cancel`, { method: "POST" }),

  listCollabRuns: (conversationId?: string, signal?: AbortSignal) => {
    const qs = new URLSearchParams({ include_open: "true" });
    if (conversationId) qs.set("conversation_id", conversationId);
    return request<CollabRunItem[]>(`/api/collab/runs?${qs}`, { signal });
  },

  getCollabRun: (runId: string, signal?: AbortSignal) => request<CollabRunDetail>(`/api/collab/runs/${runId}`, { signal }),

  startCollabRun: (runId: string) =>
    request<CollabRunDetail>(`/api/collab/runs/${runId}/start`, { method: "POST" }),

  followupCollabRun: (runId: string, feedback: string, includeReview = true) =>
    request<CollabRunDetail>(`/api/collab/runs/${runId}/followup`, {
      method: "POST",
      body: JSON.stringify({ feedback, include_review: includeReview }),
    }),

  cancelCollabRun: (runId: string) =>
    request<CollabRunDetail>(`/api/collab/runs/${runId}/cancel`, { method: "POST" }),

  getCollabDiff: (runId: string) =>
    request<CollabDiffResponse>(`/api/collab/runs/${runId}/diff`),

  mergeCollabRun: (runId: string, review: CollabDiffResponse, strategy: "no-ff" | "squash" = "no-ff") =>
    request<CollabMergeResult>(`/api/collab/runs/${runId}/merge`, {
      method: "POST",
      body: JSON.stringify({ strategy, head_sha: review.head_sha, base_sha: review.base_sha }),
    }),

  discardCollabRun: (runId: string) =>
    request<CollabRunDetail>(`/api/collab/runs/${runId}/discard`, { method: "POST" }),

  sendBackCollabRun: (
    runId: string,
    payload: { target_step_order: number; feedback: string; rerun_verify?: boolean }
  ) =>
    request<CollabRunDetail>(`/api/collab/runs/${runId}/send-back`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getCollabReport: (runId: string) =>
    request<CollabReportResponse>(`/api/collab/runs/${runId}/report`),

  testWebhook: () =>
    request<WebhookTestResponse>("/api/system/webhook/test", { method: "POST" }),

  listWorkflows: () => request<WorkflowTemplateItem[]>("/api/workflows"),

  createWorkflow: (payload: {
    name: string;
    description?: string;
    category?: string;
    verify_command?: string;
    steps: WorkflowStepSpec[];
  }) =>
    request<WorkflowTemplateItem>("/api/workflows", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  deleteWorkflow: (wfId: string) =>
    request<{ deleted: boolean }>(`/api/workflows/${wfId}`, { method: "DELETE" }),

  exportWorkflowYaml: (wfId: string) =>
    request<{ id: string; yaml_text: string }>(`/api/workflows/${wfId}/yaml`),

  importWorkflowYaml: (yamlText: string) =>
    request<WorkflowTemplateItem>("/api/workflows/import-yaml", {
      method: "POST",
      body: JSON.stringify({ yaml_text: yamlText }),
    }),

  previewWorkflow: (wfId: string, conversationId: string | null, useMembers: boolean) => {
    const params = new URLSearchParams({ use_members: String(useMembers) });
    if (conversationId) params.set("conversation_id", conversationId);
    return request<WorkflowPreview>(`/api/workflows/${wfId}/preview?${params}`);
  },

  runWorkflow: (
    wfId: string,
    payload: {
      goal: string;
      use_members?: boolean;
      expected_preview?: WorkflowPreview;
      conversation_id?: string | null;
      repo_dir?: string | null;
      mode?: CollabMode | null;
      verify_command?: string | null;
    }
  ) =>
    request<CollabRunDetail>(`/api/workflows/${wfId}/run`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
};

export function createCollabSocket(
  runId: string,
  onPayload: (data: {
    kind: string;
    run_id: string;
    detail?: CollabRunDetail;
    step_id?: string;
    role?: string;
    event_type?: string;
    content?: string;
  }) => void,
  options: LiveOptions,
) {
  const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
  return openLiveSocket(`${proto}//${window.location.host}/ws/collab/${runId}`, onPayload, options);
}

export function createTaskSocket(
  taskId: string,
  onPayload: (data: { kind: string; task_id: string; event?: TaskEventItem; task?: TaskItem }) => void,
  options: LiveOptions,
) {
  const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
  return openLiveSocket(`${proto}//${window.location.host}/ws/tasks/${taskId}`, onPayload, options);
}
