import { Check, Play, Plus, Square, Terminal, X } from "lucide-react";
import { useEffect, useState } from "react";
import { api, createTaskSocket } from "../api";
import type { SandboxMode, TaskEngineName, TaskEventItem, TaskItem } from "../types";

interface Props {
  tasks: TaskItem[];
  selectedTaskId: string | null;
  defaultEngine: TaskEngineName;
  defaultWorkdir: string;
  onSelectTask: (taskId: string) => void;
  onTasksChange: () => Promise<void>;
}

const STATUS_META: Record<string, { label: string; cls: string }> = {
  pending_approval: { label: "待批准", cls: "warn" },
  running: { label: "执行中", cls: "accent" },
  completed: { label: "已完成", cls: "success" },
  failed: { label: "执行失败", cls: "danger" },
  rejected: { label: "已拒绝", cls: "danger" },
  cancelled: { label: "已中止", cls: "" },
};

export function TaskConsole({
  tasks,
  selectedTaskId,
  defaultEngine,
  defaultWorkdir,
  onSelectTask,
  onTasksChange,
}: Props) {
  const [showCreate, setShowCreate] = useState(false);
  const [title, setTitle] = useState("");
  const [engine, setEngine] = useState<TaskEngineName>(defaultEngine);
  const [workdir, setWorkdir] = useState(defaultWorkdir);
  const [sandbox, setSandbox] = useState<SandboxMode>("read-only");
  const [model, setModel] = useState("");
  const [prompt, setPrompt] = useState("");

  const [detailTask, setDetailTask] = useState<TaskItem | null>(null);
  const [events, setEvents] = useState<TaskEventItem[]>([]);
  const [busy, setBusy] = useState(false);
  const [offline, setOffline] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    setEngine(defaultEngine);
    if (defaultWorkdir) setWorkdir(defaultWorkdir);
  }, [defaultEngine, defaultWorkdir]);

  useEffect(() => {
    setDetailTask(null);
    setEvents([]);
    setError("");
    setOffline(false);
    if (!selectedTaskId) return;

    const ws = createTaskSocket(selectedTaskId, (payload) => {
      if (payload.kind === "event" && payload.event) {
        const ev = payload.event;
        setEvents((prev) => (prev.some((x) => x.id === ev.id) ? prev : [...prev, ev]));
      }
      if (payload.kind === "status" && payload.task) {
        setDetailTask(payload.task);
      }
    }, {
      refresh: async (signal) => {
        const res = await api.getTaskDetail(selectedTaskId, signal);
        if (signal.aborted) return;
        setDetailTask(res.task);
        setEvents(res.events);
      },
      onOffline: setOffline,
    });

    return () => ws.close();
  }, [selectedTaskId]);

  const activeTask = detailTask && detailTask.id === selectedTaskId
    ? detailTask : tasks.find((t) => t.id === selectedTaskId) ?? null;

  const handleCreate = async () => {
    if (!title.trim() || !prompt.trim()) return;
    setBusy(true);
    setError("");
    try {
      const created = await api.createTask({
        title: title.trim(),
        engine,
        workdir: workdir.trim() || defaultWorkdir,
        sandbox,
        model: model.trim(),
        prompt: prompt.trim(),
      });
      setTitle("");
      setPrompt("");
      setShowCreate(false);
      onSelectTask(created.id);
      await onTasksChange();
    } catch (err) {
      setError(err instanceof Error ? err.message : "无法创建任务或刷新任务列表");
    } finally {
      setBusy(false);
    }
  };

  const runAction = async (fn: () => Promise<TaskItem>) => {
    setBusy(true);
    setError("");
    try {
      const updated = await fn();
      setDetailTask(updated);
      await onTasksChange();
    } catch (err) {
      setError(err instanceof Error ? err.message : "任务操作失败");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="panel-scroll">
      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 10 }}>
        <div>
          <strong style={{ fontSize: 15 }}>单任务审批与执行</strong>
          <div style={{ fontSize: 12, color: "var(--text-muted)" }}>
            所有任务默认先创建为“待批准”，由你确认后才在本地代码目录启动执行。
          </div>
        </div>
        <button
          type="button"
          className="btn btn-primary btn-sm"
          onClick={() => setShowCreate((v) => !v)}
        >
          <Plus size={14} /> {showCreate ? "收起表单" : "派发新任务"}
        </button>
      </div>

      {offline && <div role="status" className="pill warn">日志连接中断，正在重新同步…</div>}
      {error && <div role="alert" className="action-error">{error}</div>}
      {showCreate && (
        <div className="card">
          <div className="card-title">创建编程执行任务单</div>
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(180px, 1fr))", gap: 10 }}>
            <div className="field">
              <label>任务标题</label>
              <input
                className="input"
                placeholder="例如：排查登录接口 500 报错"
                value={title}
                onChange={(e) => setTitle(e.target.value)}
              />
            </div>
            <div className="field">
              <label>执行引擎</label>
              <select
                className="select"
                value={engine}
                onChange={(e) => setEngine(e.target.value as TaskEngineName)}
              >
                <option value="codex">Codex CLI (codex)</option>
                <option value="agy">Antigravity CLI (agy)</option>
                <option value="claude">Claude Code CLI (claude)</option>
                <option value="deepseek">DeepSeek（仅文本分析）</option>
                <option value="mock">模拟执行器 (mock 演练)</option>
              </select>
            </div>
            <div className="field">
              <label>权限沙箱</label>
              <select
                className="select"
                value={sandbox}
                onChange={(e) => setSandbox(e.target.value as SandboxMode)}
              >
                <option value="read-only">只读分析 (read-only)</option>
                <option value="workspace-write">允许修改工作区 (workspace-write)</option>
              </select>
            </div>
            <div className="field">
              <label>指定模型（可选）</label>
              <input
                className="input"
                placeholder="留空走 CLI 默认"
                value={model}
                onChange={(e) => setModel(e.target.value)}
              />
            </div>
          </div>
          <div className="field">
            <label>目标代码目录</label>
            <input
              className="input"
              value={workdir}
              onChange={(e) => setWorkdir(e.target.value)}
            />
          </div>
          <div className="field">
            <label>具体任务指令</label>
            <textarea
              className="textarea"
              rows={3}
              placeholder="说明要检查的内容或要完成的修改…"
              value={prompt}
              onChange={(e) => setPrompt(e.target.value)}
            />
          </div>
          <div style={{ display: "flex", justifyContent: "flex-end", gap: 8 }}>
            <button type="button" className="btn btn-sm" onClick={() => setShowCreate(false)}>
              取消
            </button>
            <button
              type="button"
              className="btn btn-primary btn-sm"
              disabled={busy || !title.trim() || !prompt.trim()}
              onClick={() => void handleCreate()}
            >
              <Play size={13} /> 生成待批准任务
            </button>
          </div>
        </div>
      )}

      <div className="task-grid">
        <div className="task-list-col">
          {tasks.length === 0 ? (
            <div className="card" style={{ color: "var(--text-muted)", textAlign: "center" }}>
              暂无编程任务。可以在对话里让 Partner 派活，或点右上角新建。
            </div>
          ) : (
            tasks.map((t) => {
              const meta = STATUS_META[t.status] ?? { label: t.status, cls: "" };
              return (
                <button
                  key={t.id}
                  type="button"
                  className={`task-item-card ${selectedTaskId === t.id ? "active" : ""}`}
                  onClick={() => onSelectTask(t.id)}
                >
                  <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 6 }}>
                    <strong style={{ fontSize: 13 }}>{t.title}</strong>
                    <span className={`pill ${meta.cls}`}>{meta.label}</span>
                  </div>
                  <div style={{ fontSize: 12, color: "var(--text-muted)" }}>
                    {t.engine} · {t.sandbox}
                  </div>
                  <div style={{ fontSize: 11, color: "var(--text-muted)" }}>
                    {t.created_at.slice(0, 16).replace("T", " ")}
                  </div>
                </button>
              );
            })
          )}
        </div>

        <div className="card" style={{ minHeight: 340 }}>
          {!activeTask ? (
            <div style={{ margin: "auto", color: "var(--text-muted)", textAlign: "center" }}>
              <Terminal size={28} style={{ opacity: 0.4, marginBottom: 8 }} />
              <div>点击左侧任务查看指令、审批状态与实时执行日志</div>
            </div>
          ) : (
            <>
              <div className="card-title">
                <span>{activeTask.title}</span>
                <span className={`pill ${(STATUS_META[activeTask.status] ?? {}).cls ?? ""}`}>
                  {(STATUS_META[activeTask.status] ?? {}).label ?? activeTask.status}
                </span>
              </div>
              <div style={{ fontSize: 12, color: "var(--text-muted)" }}>
                引擎: <strong>{activeTask.engine}</strong>
                {activeTask.model ? ` (${activeTask.model})` : ""} · 沙箱:{" "}
                <strong>{activeTask.sandbox}</strong> · 目录: <code>{activeTask.workdir}</code>
              </div>
              <div className="code-block" style={{ whiteSpace: "pre-wrap" }}>
                {activeTask.prompt}
              </div>

              <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                {activeTask.status === "pending_approval" && (
                  <>
                    <button
                      type="button"
                      className="btn btn-primary btn-sm"
                      disabled={busy}
                      onClick={() => void runAction(() => api.approveTask(activeTask.id))}
                    >
                      <Check size={13} /> 批准执行
                    </button>
                    <button
                      type="button"
                      className="btn btn-danger btn-sm"
                      disabled={busy}
                      onClick={() => void runAction(() => api.rejectTask(activeTask.id))}
                    >
                      <X size={13} /> 拒绝任务
                    </button>
                  </>
                )}
                {activeTask.status === "running" && (
                  <button
                    type="button"
                    className="btn btn-danger btn-sm"
                    disabled={busy}
                    onClick={() => void runAction(() => api.cancelTask(activeTask.id))}
                  >
                    <Square size={13} /> 中止执行
                  </button>
                )}
              </div>

              {activeTask.summary && (
                <div
                  style={{
                    background: "var(--success-bg)",
                    color: "var(--success)",
                    padding: "8px 10px",
                    borderRadius: 8,
                    fontSize: 13,
                    whiteSpace: "pre-wrap",
                  }}
                >
                  结果摘要：{activeTask.summary}
                </div>
              )}

              {activeTask.error && (
                <div
                  style={{
                    background: "var(--danger-bg)",
                    color: "var(--danger)",
                    padding: "8px 10px",
                    borderRadius: 8,
                    fontSize: 13,
                    whiteSpace: "pre-wrap",
                  }}
                >
                  错误信息：{activeTask.error}
                </div>
              )}

              <div className="log-box">
                {events.length === 0 ? (
                  <div style={{ opacity: 0.6 }}>暂无执行日志…</div>
                ) : (
                  events.map((ev) => (
                    <div key={ev.id} className="log-line">
                      <span className={`log-type ${ev.event_type}`}>[{ev.event_type}]</span>
                      <span>{ev.content}</span>
                    </div>
                  ))
                )}
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
