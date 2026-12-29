import {
  Brain,
  Kanban,
  MessageSquare,
  PanelRightClose,
  PanelRightOpen,
  Plus,
  Settings,
} from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { api, ApiError, createCollabSocket, createTaskSocket } from "./api";
import { needsAttention } from "./collabStatus";
import { AddAgentModal } from "./components/AddAgentModal";
import { AgentProfileView } from "./components/AgentProfileView";
import { ChatView } from "./components/ChatView";
import { CollabKanban } from "./components/CollabKanban";
import { GroupMemberModal } from "./components/GroupMemberModal";
import { InspectorDrawer, type InspectorTab } from "./components/InspectorDrawer";
import { MemoryPanel } from "./components/MemoryPanel";
import { SettingsPanel } from "./components/SettingsPanel";
import { TaskConsole } from "./components/TaskConsole";
import { UserAvatarModal } from "./components/UserAvatarModal";
import { WeChatSidebar } from "./components/WeChatSidebar";
import { WorkflowModal } from "./components/WorkflowModal";
import type {
  AgentCatalogItem,
  ChatMessage,
  CollabMode,
  CollabRunDetail,
  CollabRunItem,
  ConversationMemberCreate,
  ConversationSummary,
  CustomAgentPayload,
  EngineModelCatalog,
  MemoryItem,
  MemoryLayer,
  ReplyMode,
  SystemStatus,
  TaskItem,
} from "./types";

const DEFAULT_DRAFT_MEMBERS: ConversationMemberCreate[] = [
  { agent_key: "codex_1", role: "codex", display_name: "Codex", engine: "codex", sandbox: "workspace-write" },
  { agent_key: "agy_1", role: "agy", display_name: "Antigravity", engine: "agy", sandbox: "workspace-write" },
  { agent_key: "deepseek_1", role: "deepseek", display_name: "DeepSeek Harness", engine: "deepseek", sandbox: "read-only" },
];

type ActiveTab = "chat" | "contacts" | "kanban" | "memory" | "tasks" | "settings";
type ThemeMode = "dark" | "light";

export default function App() {
  const [theme, setTheme] = useState<ThemeMode>(() => {
    const saved = window.localStorage.getItem("macp_theme");
    return saved === "light" ? "light" : "dark";
  });
  const [tab, setTab] = useState<ActiveTab>("chat");
  const [inspectorOpen, setInspectorOpen] = useState(true);
  const [inspectorTab, setInspectorTab] = useState<InspectorTab>("diff");

  const [status, setStatus] = useState<SystemStatus | null>(null);
  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [activeConvId, setActiveConvId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [memories, setMemories] = useState<MemoryItem[]>([]);
  const [memQuery, setMemQuery] = useState("");
  const [memLayer, setMemLayer] = useState<MemoryLayer | "all">("all");
  const [tasks, setTasks] = useState<TaskItem[]>([]);
  const [selectedTaskId, setSelectedTaskId] = useState<string | null>(null);
  const [tasksOffline, setTasksOffline] = useState(false);
  const [collabOffline, setCollabOffline] = useState(false);
  const visibleRunIds = useRef<string[]>([]);

  const [collabRuns, setCollabRuns] = useState<CollabRunItem[]>([]);
  const [collabDetails, setCollabDetails] = useState<Record<string, CollabRunDetail>>({});
  const [activeRunId, setActiveRunId] = useState<string | null>(null);
  const [collabMode, setCollabMode] = useState<CollabMode>("auto");
  const [replyMode, setReplyMode] = useState<ReplyMode>("parallel");
  const [workflowModalOpen, setWorkflowModalOpen] = useState(false);
  const [avatarModalOpen, setAvatarModalOpen] = useState(false);

  const [agents, setAgents] = useState<AgentCatalogItem[]>([]);
  const [selectedAgentId, setSelectedAgentId] = useState<string | null>(null);
  const [addAgentOpen, setAddAgentOpen] = useState(false);
  const [editingAgent, setEditingAgent] = useState<AgentCatalogItem | null>(null);
  const [addAgentPreset, setAddAgentPreset] = useState<Partial<CustomAgentPayload> | null>(null);
  const [draftMembers, setDraftMembers] = useState<ConversationMemberCreate[]>(DEFAULT_DRAFT_MEMBERS);
  const [groupModalOpen, setGroupModalOpen] = useState(false);
  const [groupModalMode, setGroupModalMode] = useState<"create" | "edit">("create");

  const [sending, setSending] = useState(false);
  const [pendingResponders, setPendingResponders] = useState<string[]>([]);
  const [chatError, setChatError] = useState("");
  const [modelCatalog, setModelCatalog] = useState<Record<string, EngineModelCatalog>>({});
  const skipFetchConvIdRef = useRef<string | null>(null);
  const chatAbortRef = useRef<AbortController | null>(null);

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    window.localStorage.setItem("macp_theme", theme);
  }, [theme]);

  const loadAgents = useCallback(async () => {
    const list = await api.listAgents();
    setAgents(list);
    setSelectedAgentId((prev) => {
      if (prev && prev !== "mock" && list.some((a) => a.id === prev)) return prev;
      return list.find((a) => a.id !== "mock")?.id ?? null;
    });
  }, []);

  const loadStatus = useCallback(async () => {
    const s = await api.getStatus();
    setStatus(s);
    setCollabMode(s.settings.default_collab_mode ?? "auto");
    void api
      .getModelCatalog()
      .then((res) => setModelCatalog(res.engines || {}))
      .catch(() => undefined);
    void loadAgents();
  }, [loadAgents]);

  const loadConversations = useCallback(async () => {
    const list = await api.listConversations();
    setConversations(list);
    return list;
  }, []);

  const loadMemories = useCallback(async () => {
    const list = await api.listMemories({
      layer: memLayer === "all" ? undefined : memLayer,
      query: memQuery.trim() || undefined,
    });
    setMemories(list);
  }, [memLayer, memQuery]);

  const loadTasks = useCallback(async (signal?: AbortSignal) => {
    const list = await api.listTasks(signal);
    if (signal?.aborted) return;
    setTasks(list);
    setSelectedTaskId((prev) => prev ?? (list[0]?.id ?? null));
  }, []);

  useEffect(() => {
    const ids = new Set<string>();
    if (activeRunId) ids.add(activeRunId);
    for (const msg of messages) {
      const id = msg.meta?.collab_run_id;
      if (typeof id === "string" && id) ids.add(id);
    }
    visibleRunIds.current = [...ids];
  }, [activeRunId, messages]);

  const loadCollabRuns = useCallback(async (signal: AbortSignal) => {
    const list = await api.listCollabRuns(undefined, signal);
    if (signal.aborted) return;
    const details = await Promise.all(visibleRunIds.current.map(async (id) => {
      try {
        return await api.getCollabRun(id, signal);
      } catch (err) {
        // An old chat card with a missing record must not block the live board.
        if (err instanceof ApiError && err.status === 404) return null;
        throw err;
      }
    }));
    if (signal.aborted) return;
    setCollabRuns(list);
    setCollabDetails((prev) => {
      const next = { ...prev };
      for (const detail of details) if (detail) next[detail.run.id] = detail;
      return next;
    });
    setActiveRunId((prev) => prev ?? (list[0]?.id ?? null));
  }, []);

  const ensureRunDetail = useCallback(async (runId: string) => {
    const d = await api.getCollabRun(runId);
    setCollabDetails((prev) => ({ ...prev, [d.run.id]: d }));
    return d;
  }, []);

  useEffect(() => {
    void loadStatus();
    void loadAgents().catch(() => undefined);
    void loadConversations().then((list) => {
      if (list.length > 0) {
        setActiveConvId(list[0].id);
      }
    });
  }, [loadStatus, loadAgents, loadConversations]);

  useEffect(() => {
    void loadMemories();
  }, [loadMemories]);

  useEffect(() => {
    if (activeRunId && !collabDetails[activeRunId]) {
      void ensureRunDetail(activeRunId).catch(() => undefined);
    }
  }, [activeRunId, collabDetails, ensureRunDetail]);

  useEffect(() => {
    if (!activeConvId) {
      setMessages([]);
      return;
    }
    if (skipFetchConvIdRef.current === activeConvId) {
      skipFetchConvIdRef.current = null;
      return;
    }
    void api.getMessages(activeConvId).then(async (msgs) => {
      setMessages(msgs);
      const runIds = Array.from(
        new Set(
          msgs
            .map((m) => m.meta?.collab_run_id)
            .filter((id): id is string => typeof id === "string" && id.length > 0)
        )
      );
      if (runIds.length > 0) {
        const loaded = await Promise.all(
          runIds.map((id) => api.getCollabRun(id).catch(() => null))
        );
        setCollabDetails((prev) => {
          const next = { ...prev };
          for (const d of loaded) {
            if (d) next[d.run.id] = d;
          }
          return next;
        });
      }
    });
  }, [activeConvId]);

  const handleCollabDetailChange = useCallback((d: CollabRunDetail) => {
    setCollabDetails((prev) => ({ ...prev, [d.run.id]: d }));
    setCollabRuns((prev) => {
      const exists = prev.some((x) => x.id === d.run.id);
      return exists ? prev.map((x) => (x.id === d.run.id ? d.run : x)) : [d.run, ...prev];
    });
  }, []);

  useEffect(() => {
    const ws = createTaskSocket("all", (payload) => {
      if (payload.kind === "status" && payload.task) {
        const task = payload.task;
        setTasks((prev) => prev.some((t) => t.id === task.id)
          ? prev.map((t) => t.id === task.id ? task : t)
          : [task, ...prev]);
      }
    }, { refresh: loadTasks, onOffline: setTasksOffline });
    const collabWs = createCollabSocket("all", (payload) => {
      if (payload.kind === "update" && payload.detail) {
        handleCollabDetailChange(payload.detail);
      }
    }, { refresh: loadCollabRuns, onOffline: setCollabOffline });
    return () => {
      ws.close();
      collabWs.close();
    };
  }, [loadTasks, loadCollabRuns, handleCollabDetailChange]);

  const handleInspectRun = useCallback(
    (runId: string, nextTab: InspectorTab = "diff") => {
      setActiveRunId(runId);
      setInspectorTab(nextTab);
      setInspectorOpen(true);
      void ensureRunDetail(runId).catch(() => undefined);
    },
    [ensureRunDetail]
  );

  const activeConversation = conversations.find((c) => c.id === activeConvId) ?? null;
  const activeGroupMembers: ConversationMemberCreate[] =
    activeConversation && activeConversation.members?.length > 0
      ? activeConversation.members.map((m) => ({
          agent_key: m.agent_key,
          display_name: m.display_name,
          role: m.role,
          engine: m.engine,
          model: m.model,
          sandbox: m.sandbox,
          system_prompt: m.system_prompt,
        }))
      : draftMembers;

  const handleSend = async (text: string) => {
    setChatError("");
    setSending(true);

    // 1. 立即乐观上屏用户消息（不再等 AI 回复一起出现）
    const tempId = `temp_${Date.now()}`;
    const optimisticMsg: ChatMessage = {
      id: tempId,
      conversation_id: activeConvId ?? "pending",
      role: "user",
      content: text,
      meta: {},
      created_at: new Date().toISOString(),
    };
    setMessages((prev) => [...prev, optimisticMsg]);

    // 预先估算等待名单，发送瞬间给出反馈
    const lowerText = text.toLowerCase();
    const guessedTargets = activeGroupMembers.filter((m) => {
      const n = (m.display_name || m.role).toLowerCase();
      return lowerText.includes(`@${n}`);
    });
    const initialPending = (guessedTargets.length > 0 ? guessedTargets : activeGroupMembers).map(
      (m) => m.display_name || m.role
    );
    setPendingResponders(initialPending);

    const controller = new AbortController();
    chatAbortRef.current = controller;

    let needRefreshMemories = false;
    let needRefreshTasks = false;

    try {
      await api.sendChatStream(
        text,
        activeConvId,
        {
          collab_mode: collabMode,
          reply_mode: replyMode,
          members: activeConvId ? undefined : draftMembers,
          signal: controller.signal,
        },
        (evt) => {
          if (evt.event === "user_saved") {
            setMessages((prev) =>
              prev.map((m) => (m.id === tempId ? evt.user_message : m))
            );
            setPendingResponders(evt.pending_members || []);
            if (activeConvId !== evt.conversation.id) {
              skipFetchConvIdRef.current = evt.conversation.id;
              setActiveConvId(evt.conversation.id);
            }
            void loadConversations();
            return;
          }
          if (evt.event === "assistant_message") {
            setMessages((prev) => [...prev, evt.message]);
            setPendingResponders(evt.pending_members || []);
            if (evt.collab_run) {
              handleCollabDetailChange(evt.collab_run);
              setActiveRunId(evt.collab_run.run.id);
              setInspectorTab("diff");
              setInspectorOpen(true);
            }
            if (evt.created_memories && evt.created_memories.length > 0) {
              needRefreshMemories = true;
              void loadMemories();
            }
            if (evt.suggested_task) {
              needRefreshTasks = true;
              void loadTasks();
            }
            return;
          }
          if (evt.event === "error") {
            setChatError(evt.detail || "回复失败");
            setPendingResponders([]);
            return;
          }
          if (evt.event === "done") {
            setPendingResponders([]);
            void loadConversations();
          }
        }
      );
      if (needRefreshMemories) await loadMemories();
      if (needRefreshTasks) await loadTasks();
    } catch (err) {
      if (!controller.signal.aborted) {
        setChatError(err instanceof Error ? err.message : "发送失败");
      }
    } finally {
      chatAbortRef.current = null;
      setSending(false);
      setPendingResponders([]);
    }
  };

  const handleStopSend = useCallback(() => {
    chatAbortRef.current?.abort();
  }, []);

  const handleNewChat = () => {
    setGroupModalMode("create");
    setGroupModalOpen(true);
  };

  const handleOpenAdvancedWithPreset = (preset?: ConversationMemberCreate[]) => {
    if (preset && preset.length > 0) {
      setDraftMembers(preset);
    }
    setGroupModalMode("create");
    setGroupModalOpen(true);
  };

  const handleQuickSingleChat = async (agent: AgentCatalogItem) => {
    // 若已有该 Agent 的 1v1 单聊则直接切换，否则新建 1v1 直连对话
    const existing = conversations.find(
      (c) =>
        (c.member_count === 1 || c.members?.length === 1) &&
        (c.members?.[0]?.role === agent.id ||
          c.members?.[0]?.agent_key?.startsWith(`${agent.id}_`) ||
          (!agent.is_custom && c.members?.[0]?.engine === agent.engine))
    );
    if (existing) {
      setActiveConvId(existing.id);
      setTab("chat");
      return;
    }
    const members: ConversationMemberCreate[] = [
      {
        agent_key: `${agent.id}_1`,
        role: agent.is_custom ? agent.id : agent.role,
        display_name: agent.name,
        engine: agent.engine,
        model: agent.model || "",
        sandbox: agent.default_sandbox,
        system_prompt: agent.system_prompt || "",
      },
    ];
    const created = await api.createConversation(agent.name, members);
    setDraftMembers(members);
    setActiveConvId(created.id);
    setMessages([]);
    setChatError("");
    setTab("chat");
    await loadConversations();
  };

  const handleSaveCustomAgent = async (payload: CustomAgentPayload, editingId?: string) => {
    const saved = editingId
      ? await api.updateAgent(editingId, payload)
      : await api.createAgent(payload);
    await loadAgents();
    setSelectedAgentId(saved.id);
    setTab("contacts");
  };

  const handleCollabModeChange = (mode: CollabMode) => {
    setCollabMode(mode);
    void api.updateSettings({ default_collab_mode: mode }).catch(() => undefined);
  };

  const handleDeleteCustomAgent = async (agent: AgentCatalogItem) => {
    await api.deleteAgent(agent.id);
    await loadAgents();
    setSelectedAgentId((prev) => (prev === agent.id ? "codex" : prev));
  };

  const handleRenameConversation = async (newTitle: string) => {
    if (!activeConvId) return;
    await api.renameConversation(activeConvId, newTitle);
    await loadConversations();
    const updatedMsgs = await api.getMessages(activeConvId);
    setMessages(updatedMsgs);
  };

  const handleUpdateMemberModels = async (updatedMembers: ConversationMemberCreate[]) => {
    setDraftMembers(updatedMembers);
    if (!activeConvId) return;
    await api.updateConversationMembers(activeConvId, {
      members: updatedMembers,
      silent: true,
    });
    await loadConversations();
  };

  const handleOpenEditMembers = () => {
    setGroupModalMode(activeConvId ? "edit" : "create");
    setGroupModalOpen(true);
  };

  const handleGroupModalConfirm = async (title: string, members: ConversationMemberCreate[]) => {
    if (groupModalMode === "edit" && activeConvId) {
      await api.updateConversationMembers(activeConvId, { title, members });
      await loadConversations();
      const updatedMsgs = await api.getMessages(activeConvId);
      setMessages(updatedMsgs);
      return;
    }
    const created = await api.createConversation(title, members);
    setDraftMembers(members);
    setActiveConvId(created.id);
    setMessages([]);
    setChatError("");
    setTab("chat");
    await loadConversations();
  };

  const handleDeleteConv = async (id: string) => {
    await api.deleteConversation(id);
    if (activeConvId === id) {
      setActiveConvId(null);
      setMessages([]);
    }
    await loadConversations();
  };

  const handleApproveTask = async (taskId: string) => {
    setChatError("");
    try {
      await api.approveTask(taskId);
      setSelectedTaskId(taskId);
      await loadTasks();
    } catch (err) {
      setChatError(err instanceof Error ? err.message : "无法批准任务或刷新状态");
    }
  };

  const handleRejectTask = async (taskId: string) => {
    setChatError("");
    try {
      await api.rejectTask(taskId);
      await loadTasks();
    } catch (err) {
      setChatError(err instanceof Error ? err.message : "无法拒绝任务或刷新状态");
    }
  };

  const handleOpenTask = (taskId: string) => {
    setSelectedTaskId(taskId);
    setTab("tasks");
  };

  const handleStartCollab = async (runId: string) => {
    const updated = await api.startCollabRun(runId);
    handleCollabDetailChange(updated);
    handleInspectRun(runId, "team");
  };

  const pendingTaskCount = tasks.filter(
    (t) => t.status === "pending_approval" || t.status === "running"
  ).length;
  const activeCollabCount = collabRuns.filter(
    (r) => r.status === "running" || r.status === "awaiting_merge" || r.status === "planned"
  ).length;

  const activeCollabDetail = activeRunId ? collabDetails[activeRunId] ?? null : null;
  const selectedAgent = agents.find((a) => a.id === selectedAgentId) ?? agents[0] ?? null;

  return (
    <div className={`app-shell ${inspectorOpen ? "" : "inspector-closed"}`}>
      {/* PC 微信 4.0 左双列：56px 图标轨 + 聊天 / 通讯录分离列表 */}
      <WeChatSidebar
        tab={tab}
        theme={theme}
        onTabChange={setTab}
        onToggleTheme={() => setTheme((prev) => (prev === "dark" ? "light" : "dark"))}
        agents={agents}
        selectedAgentId={selectedAgentId}
        onSelectAgent={(id) => {
          setSelectedAgentId(id);
          setTab("contacts");
        }}
        conversations={conversations}
        activeConvId={activeConvId}
        attentionCount={collabRuns.filter(needsAttention).length}
        pendingTaskCount={pendingTaskCount}
        onSelectConversation={(convId) => {
          setActiveConvId(convId);
          setTab("chat");
        }}
        onDeleteConversation={handleDeleteConv}
        onOpenAdvancedModal={handleOpenAdvancedWithPreset}
        onOpenAddAgent={() => {
          setEditingAgent(null);
          setAddAgentPreset(null);
          setAddAgentOpen(true);
        }}
        userAvatar={status?.settings.user_avatar ?? ""}
        onEditUserAvatar={() => setAvatarModalOpen(true)}
      />

      {/* Center Workspace */}
      <main className="workspace">
        <header className="topbar">
          <div className="topbar-left">
            <span className="topbar-title">
              {tab === "chat" && (status ? `${status.app_name} · V${status.app_version}` : "多智能体自主协作开发平台")}
              {tab === "contacts" && "Agent 通讯录"}
              {tab === "kanban" && "多智能体协作看板（Kanban）"}
              {tab === "memory" && "白盒三层记忆"}
              {tab === "tasks" && "编程任务控制台"}
              {tab === "settings" && "引擎与协作设置"}
            </span>
          </div>
          <div className="topbar-right">
            {(tasksOffline || collabOffline) && (
              <span role="status" className="pill warn" title="任务与协作状态可能有延迟，连接恢复后会自动同步">
                正在重连…
              </span>
            )}
            <button
              type="button"
              className={`icon-btn ${inspectorOpen ? "active" : ""}`}
              title={inspectorOpen ? "收起右侧检视台" : "展开右侧检视台"}
              onClick={() => setInspectorOpen((v) => !v)}
            >
              {inspectorOpen ? <PanelRightClose size={14} /> : <PanelRightOpen size={14} />}
              <span style={{ display: "inline" }}>检视台</span>
            </button>
            <button
              type="button"
              className="icon-btn mobile-only"
              onClick={handleNewChat}
              title="新对话"
            >
              <Plus size={14} />
            </button>
          </div>
        </header>

        {tab === "chat" && (
          <ChatView
            conversationId={activeConvId}
            conversationTitle={activeConversation?.title ?? ""}
            messages={messages}
            tasks={tasks}
            groupMembers={activeGroupMembers}
            collabDetails={collabDetails}
            collabMode={collabMode}
            replyMode={replyMode}
            workdir={status?.settings.default_workdir ?? ""}
            brainEngine={status?.settings.brain_engine ?? "mock"}
            activeBranchCount={activeCollabCount}
            sending={sending}
            pendingResponders={pendingResponders}
            errorMsg={chatError}
            modelCatalog={modelCatalog}
            userAvatar={status?.settings.user_avatar ?? ""}
            onEditUserAvatar={() => setAvatarModalOpen(true)}
            onCollabModeChange={handleCollabModeChange}
            onReplyModeChange={setReplyMode}
            onOpenWorkflowModal={() => setWorkflowModalOpen(true)}
            onCollabDetailChange={handleCollabDetailChange}
            onInspectCollab={handleInspectRun}
            onOpenGroupModal={handleOpenEditMembers}
            onRenameConversation={handleRenameConversation}
            onUpdateMemberModels={handleUpdateMemberModels}
            onSend={handleSend}
            onStop={handleStopSend}
            onDeleteMemory={async (id) => {
              await api.deleteMemory(id);
              await loadMemories();
            }}
            onApproveTask={handleApproveTask}
            onRejectTask={handleRejectTask}
            onOpenTask={handleOpenTask}
          />
        )}

        {tab === "contacts" && selectedAgent && (
          <AgentProfileView
            agent={selectedAgent}
            onStartDirectChat={handleQuickSingleChat}
            onPullIntoGroup={(agent) =>
              handleOpenAdvancedWithPreset([
                {
                  agent_key: `${agent.id}_1`,
                  role: agent.is_custom ? agent.id : agent.role,
                  display_name: agent.name,
                  engine: agent.engine,
                  model: agent.model || "",
                  sandbox: agent.default_sandbox,
                  system_prompt: agent.system_prompt || "",
                },
              ])
            }
            onEdit={(agent) => {
              setAddAgentPreset(null);
              setEditingAgent(agent);
              setAddAgentOpen(true);
            }}
            onDelete={handleDeleteCustomAgent}
            onRefreshAgents={async () => {
              await Promise.all([loadAgents(), loadStatus()]);
              void api
                .getModelCatalog(true)
                .then((res) => setModelCatalog(res.engines || {}))
                .catch(() => undefined);
            }}
            onOpenApiFallback={(agent) => {
              setEditingAgent(null);
              setAddAgentPreset({
                name: `${agent.name} (API)`,
                provider: "openai_compat",
                icon: agent.icon || "bot",
                default_sandbox: agent.default_sandbox,
                description: `通过 OpenAI 兼容 API 替代 ${agent.name} CLI 接入`,
              });
              setAddAgentOpen(true);
            }}
          />
        )}

        {tab === "kanban" && (
          <CollabKanban
            runs={collabRuns}
            activeRunId={activeRunId}
            onSelectRun={(id) => handleInspectRun(id, "diff")}
            onStartRun={handleStartCollab}
            onOpenChat={(convId) => {
              if (convId) setActiveConvId(convId);
              setTab("chat");
            }}
          />
        )}

        {tab === "memory" && (
          <MemoryPanel
            memories={memories}
            memoryDir={status?.memory_dir ?? ""}
            query={memQuery}
            layerFilter={memLayer}
            onQueryChange={setMemQuery}
            onLayerChange={setMemLayer}
            onCreate={async (p) => {
              await api.createMemory(p);
              await loadMemories();
            }}
            onUpdate={async (id, p) => {
              await api.updateMemory(id, p);
              await loadMemories();
            }}
            onDelete={async (id) => {
              await api.deleteMemory(id);
              await loadMemories();
            }}
          />
        )}

        {tab === "tasks" && (
          <TaskConsole
            tasks={tasks}
            selectedTaskId={selectedTaskId}
            defaultEngine={status?.settings.default_task_engine ?? "codex"}
            defaultWorkdir={status?.settings.default_workdir ?? ""}
            onSelectTask={setSelectedTaskId}
            onTasksChange={loadTasks}
          />
        )}

        {tab === "settings" && status && (
          <SettingsPanel status={status} onUpdated={loadStatus} />
        )}
      </main>

      {/* Right Multi-tab Inspector Drawer (Diff / Team / Memory) */}
      {inspectorOpen && (
        <InspectorDrawer
          activeTab={inspectorTab}
          onTabChange={setInspectorTab}
          runs={collabRuns}
          activeDetail={activeCollabDetail}
          onSelectRun={(id) => handleInspectRun(id, inspectorTab)}
          onDetailChange={handleCollabDetailChange}
          memories={memories}
          memoryDir={status?.memory_dir ?? ""}
          memQuery={memQuery}
          memLayer={memLayer}
          onMemQueryChange={setMemQuery}
          onMemLayerChange={setMemLayer}
          onCreateMemory={async (p) => {
            await api.createMemory(p);
            await loadMemories();
          }}
          onUpdateMemory={async (id, p) => {
            await api.updateMemory(id, p);
            await loadMemories();
          }}
          onDeleteMemory={async (id) => {
            await api.deleteMemory(id);
            await loadMemories();
          }}
        />
      )}

      {/* Mobile Bottom Navigation */}
      <nav className="mobile-nav">
        <button
          type="button"
          className={`mobile-nav-btn ${tab === "chat" ? "active" : ""}`}
          onClick={() => setTab("chat")}
        >
          <MessageSquare size={18} />
          <span>工作台</span>
        </button>
        <button
          type="button"
          className={`mobile-nav-btn ${tab === "kanban" ? "active" : ""}`}
          onClick={() => setTab("kanban")}
        >
          <Kanban size={18} />
          <span>看板</span>
        </button>
        <button
          type="button"
          className={`mobile-nav-btn ${tab === "memory" ? "active" : ""}`}
          onClick={() => setTab("memory")}
        >
          <Brain size={18} />
          <span>记忆</span>
        </button>
        <button
          type="button"
          className={`mobile-nav-btn ${tab === "settings" ? "active" : ""}`}
          onClick={() => setTab("settings")}
        >
          <Settings size={18} />
          <span>设置</span>
        </button>
      </nav>
      <GroupMemberModal
        open={groupModalOpen}
        mode={groupModalMode}
        initialTitle={groupModalMode === "edit" && activeConversation ? activeConversation.title : "多智能体协作群"}
        initialMembers={groupModalMode === "edit" ? activeGroupMembers : draftMembers}
        agents={agents}
        modelCatalog={modelCatalog}
        onClose={() => setGroupModalOpen(false)}
        onConfirm={handleGroupModalConfirm}
        onOpenAddAgent={() => {
          setGroupModalOpen(false);
          setEditingAgent(null);
          setAddAgentPreset(null);
          setAddAgentOpen(true);
        }}
      />

      <AddAgentModal
        open={addAgentOpen}
        editingAgent={editingAgent}
        preset={addAgentPreset}
        onClose={() => {
          setAddAgentOpen(false);
          setEditingAgent(null);
          setAddAgentPreset(null);
        }}
        onSave={handleSaveCustomAgent}
      />

      <WorkflowModal
        open={workflowModalOpen}
        conversationId={activeConvId}
        defaultMode={collabMode}
        defaultWorkdir={status?.settings.default_workdir ?? ""}
        onClose={() => setWorkflowModalOpen(false)}
        onRunCreated={async (detail) => {
          handleCollabDetailChange(detail);
          setActiveRunId(detail.run.id);
          setInspectorTab("team");
          setInspectorOpen(true);
          try {
            if (activeConvId) {
              setMessages(await api.getMessages(activeConvId));
            }
            await loadConversations();
          } catch {
            setChatError("协作已创建，聊天记录刷新失败。请到看板查看，避免重复启动。");
          }
        }}
      />

      <UserAvatarModal
        open={avatarModalOpen}
        currentAvatar={status?.settings.user_avatar ?? ""}
        onClose={() => setAvatarModalOpen(false)}
        onSave={async (dataUrl) => {
          await api.updateSettings({ user_avatar: dataUrl });
          await loadStatus();
        }}
      />
    </div>
  );
}
