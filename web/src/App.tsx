import { Brain, Cpu, MessageSquare, Plus, Settings, Trash2 } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { api, createTaskSocket } from "./api";
import { ChatView } from "./components/ChatView";
import { MemoryPanel } from "./components/MemoryPanel";
import { SettingsPanel } from "./components/SettingsPanel";
import { TaskConsole } from "./components/TaskConsole";
import type {
  ChatMessage,
  ConversationSummary,
  MemoryItem,
  MemoryLayer,
  SystemStatus,
  TaskItem,
} from "./types";

type ActiveTab = "chat" | "memory" | "tasks" | "settings";

export default function App() {
  const [tab, setTab] = useState<ActiveTab>("chat");
  const [status, setStatus] = useState<SystemStatus | null>(null);
  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [activeConvId, setActiveConvId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [memories, setMemories] = useState<MemoryItem[]>([]);
  const [memQuery, setMemQuery] = useState("");
  const [memLayer, setMemLayer] = useState<MemoryLayer | "all">("all");
  const [tasks, setTasks] = useState<TaskItem[]>([]);
  const [selectedTaskId, setSelectedTaskId] = useState<string | null>(null);

  const [sending, setSending] = useState(false);
  const [chatError, setChatError] = useState("");

  const loadStatus = useCallback(async () => {
    const s = await api.getStatus();
    setStatus(s);
  }, []);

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

  const loadTasks = useCallback(async () => {
    const list = await api.listTasks();
    setTasks(list);
    setSelectedTaskId((prev) => prev ?? (list[0]?.id ?? null));
  }, []);

  useEffect(() => {
    void loadStatus();
    void loadTasks();
    void loadConversations().then((list) => {
      if (list.length > 0) {
        setActiveConvId(list[0].id);
      }
    });
  }, [loadStatus, loadTasks, loadConversations]);

  useEffect(() => {
    void loadMemories();
  }, [loadMemories]);

  useEffect(() => {
    if (!activeConvId) {
      setMessages([]);
      return;
    }
    void api.getMessages(activeConvId).then(setMessages);
  }, [activeConvId]);

  useEffect(() => {
    const ws = createTaskSocket("all", (payload) => {
      if (payload.kind === "status" && payload.task) {
        void loadTasks();
      }
    });
    return () => ws.close();
  }, [loadTasks]);

  const handleSend = async (text: string) => {
    setChatError("");
    setSending(true);
    try {
      const res = await api.sendChat(text, activeConvId);
      setActiveConvId(res.conversation.id);
      setMessages((prev) => [...prev, res.user_message, res.assistant_message]);
      await loadConversations();
      if (res.created_memories.length > 0) {
        await loadMemories();
      }
      if (res.suggested_task) {
        await loadTasks();
      }
    } catch (err) {
      setChatError(err instanceof Error ? err.message : "发送失败");
    } finally {
      setSending(false);
    }
  };

  const handleNewChat = () => {
    setActiveConvId(null);
    setMessages([]);
    setChatError("");
    setTab("chat");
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
    await api.approveTask(taskId);
    await loadTasks();
    setSelectedTaskId(taskId);
  };

  const handleRejectTask = async (taskId: string) => {
    await api.rejectTask(taskId);
    await loadTasks();
  };

  const handleOpenTask = (taskId: string) => {
    setSelectedTaskId(taskId);
    setTab("tasks");
  };

  const pendingTaskCount = tasks.filter((t) => t.status === "pending_approval" || t.status === "running").length;

  return (
    <div className="app-shell">
      {/* Desktop Left Sidebar */}
      <aside className="sidebar">
        <div className="brand-header">
          <div className="brand-title">
            <span className="brand-badge">P</span>
            <span>Partner</span>
          </div>
          <button type="button" className="icon-btn" onClick={handleNewChat} title="新对话">
            <Plus size={14} /> 新建
          </button>
        </div>

        <nav className="nav-tabs-desktop">
          <button
            type="button"
            className={`nav-btn ${tab === "chat" ? "active" : ""}`}
            onClick={() => setTab("chat")}
          >
            <MessageSquare size={16} /> 对话与捕捉
          </button>
          <button
            type="button"
            className={`nav-btn ${tab === "tasks" ? "active" : ""}`}
            onClick={() => setTab("tasks")}
          >
            <Cpu size={16} /> 编程总控台
            {pendingTaskCount > 0 && <span className="pill accent">{pendingTaskCount}</span>}
          </button>
          <button
            type="button"
            className={`nav-btn ${tab === "settings" ? "active" : ""}`}
            onClick={() => setTab("settings")}
          >
            <Settings size={16} /> 引擎与双端设置
          </button>
        </nav>

        <div className="conv-section">
          <div className="conv-header">
            <span>最近对话</span>
            <span>{conversations.length}</span>
          </div>
          <div className="conv-list">
            {conversations.map((c) => (
              <div
                key={c.id}
                className={`conv-item ${activeConvId === c.id && tab === "chat" ? "active" : ""}`}
              >
                <button
                  type="button"
                  style={{
                    border: "none",
                    background: "transparent",
                    flex: 1,
                    minWidth: 0,
                    textAlign: "left",
                    padding: 0,
                  }}
                  className="conv-item-title"
                  onClick={() => {
                    setActiveConvId(c.id);
                    setTab("chat");
                  }}
                >
                  {c.title}
                </button>
                <button
                  type="button"
                  className="icon-btn-ghost"
                  title="删除对话"
                  onClick={() => void handleDeleteConv(c.id)}
                >
                  <Trash2 size={12} />
                </button>
              </div>
            ))}
          </div>
        </div>
      </aside>

      {/* Center Workspace */}
      <main className="workspace">
        <header className="topbar">
          <div className="topbar-left">
            <span className="topbar-title">
              {tab === "chat" && "Partner · 第二大脑"}
              {tab === "memory" && "白盒三层记忆"}
              {tab === "tasks" && "Codex / Antigravity 任务流"}
              {tab === "settings" && "系统与个人设置"}
            </span>
            {tab === "chat" && conversations.length > 0 && (
              <select
                className="select mobile-only"
                style={{ width: "auto", maxWidth: 150, padding: "4px 8px", fontSize: 12 }}
                value={activeConvId ?? ""}
                onChange={(e) => setActiveConvId(e.target.value || null)}
              >
                <option value="">+ 新对话</option>
                {conversations.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.title}
                  </option>
                ))}
              </select>
            )}
          </div>
          <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
            {status && (
              <span className="pill accent">
                大脑: {status.settings.brain_engine}
              </span>
            )}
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
            messages={messages}
            tasks={tasks}
            sending={sending}
            errorMsg={chatError}
            onSend={handleSend}
            onDeleteMemory={async (id) => {
              await api.deleteMemory(id);
              await loadMemories();
            }}
            onApproveTask={handleApproveTask}
            onRejectTask={handleRejectTask}
            onOpenTask={handleOpenTask}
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

      {/* Desktop Right White-box Memory Drawer */}
      <aside className="memory-drawer">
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
      </aside>

      {/* Mobile Bottom Navigation */}
      <nav className="mobile-nav">
        <button
          type="button"
          className={`mobile-nav-btn ${tab === "chat" ? "active" : ""}`}
          onClick={() => setTab("chat")}
        >
          <MessageSquare size={18} />
          <span>对话</span>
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
          className={`mobile-nav-btn ${tab === "tasks" ? "active" : ""}`}
          onClick={() => setTab("tasks")}
        >
          <Cpu size={18} />
          <span>任务{pendingTaskCount > 0 ? `(${pendingTaskCount})` : ""}</span>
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
    </div>
  );
}
