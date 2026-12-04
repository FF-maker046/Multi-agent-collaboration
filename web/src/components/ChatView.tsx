import { Check, Cpu, Send, Sparkles, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { ChatMessage, MemoryItem, TaskItem } from "../types";

interface Props {
  messages: ChatMessage[];
  tasks: TaskItem[];
  sending: boolean;
  errorMsg: string;
  onSend: (text: string) => Promise<void>;
  onDeleteMemory: (memId: string) => Promise<void>;
  onApproveTask: (taskId: string) => Promise<void>;
  onRejectTask: (taskId: string) => Promise<void>;
  onOpenTask: (taskId: string) => void;
}

const QUICK_PROMPTS = [
  "请记住：以后回答问题先给结论，不要多余寒暄。",
  "待办：这周在安卓手机浏览器测试把 Partner 添加到主屏幕。",
  "帮我检查当前仓库结构，看看下一步还能优化什么。",
];

const TASK_STATUS_LABEL: Record<string, string> = {
  pending_approval: "待批准",
  running: "执行中",
  completed: "已完成",
  failed: "失败",
  rejected: "已拒绝",
  cancelled: "已中止",
};

export function ChatView({
  messages,
  tasks,
  sending,
  errorMsg,
  onSend,
  onDeleteMemory,
  onApproveTask,
  onRejectTask,
  onOpenTask,
}: Props) {
  const [input, setInput] = useState("");
  const endRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages.length, sending]);

  const submit = async () => {
    const text = input.trim();
    if (!text || sending) return;
    setInput("");
    await onSend(text);
  };

  const taskById = new Map(tasks.map((t) => [t.id, t]));

  return (
    <div className="chat-wrap">
      <div className="chat-scroll">
        {messages.length === 0 ? (
          <div className="empty-state">
            <h3>随手丢给我一个想法、待办或代码任务</h3>
            <p>
              我会结合你的白盒记忆来理解上下文；整理出的偏好与待办会透明列在气泡下方和记忆面板中，你可以随时查看、修改或删除。
            </p>
            <div className="quick-prompts">
              {QUICK_PROMPTS.map((q) => (
                <button
                  key={q}
                  type="button"
                  className="quick-chip"
                  onClick={() => setInput(q)}
                >
                  {q}
                </button>
              ))}
            </div>
          </div>
        ) : (
          messages.map((msg) => {
            const memories: MemoryItem[] = msg.meta?.created_memories ?? [];
            const linkedTask = msg.meta?.suggested_task_id
              ? taskById.get(msg.meta.suggested_task_id)
              : undefined;

            return (
              <div key={msg.id} className={`msg-row ${msg.role}`}>
                <div className="msg-bubble">{msg.content}</div>

                {msg.role === "assistant" && (
                  <div className="msg-meta">
                    {msg.meta?.engine && (
                      <span>
                        引擎: {msg.meta.engine}
                        {msg.meta.model ? ` (${msg.meta.model})` : ""}
                      </span>
                    )}
                    <span>{msg.created_at.slice(11, 16)}</span>
                  </div>
                )}

                {memories.length > 0 && (
                  <div className="extracted-list">
                    {memories.map((m) => (
                      <span key={m.id} className="memory-pill">
                        <Sparkles size={12} />
                        已记住 · {m.title}
                        <button
                          type="button"
                          className="icon-btn-ghost"
                          title="撤销这条记忆"
                          onClick={() => onDeleteMemory(m.id)}
                        >
                          <X size={12} />
                        </button>
                      </span>
                    ))}
                  </div>
                )}

                {linkedTask && (
                  <div className="task-card-inline">
                    <div className="task-card-inline-header">
                      <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
                        <Cpu size={14} />
                        {linkedTask.title}
                      </span>
                      <span className="pill accent">
                        {TASK_STATUS_LABEL[linkedTask.status] ?? linkedTask.status}
                      </span>
                    </div>
                    <div style={{ fontSize: 12, color: "var(--text-muted)" }}>
                      引擎: <strong>{linkedTask.engine}</strong> · 沙箱: {linkedTask.sandbox} · 目录:{" "}
                      <code>{linkedTask.workdir}</code>
                    </div>
                    <div style={{ fontSize: 13 }}>{linkedTask.prompt}</div>
                    <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                      {linkedTask.status === "pending_approval" && (
                        <>
                          <button
                            type="button"
                            className="btn btn-primary btn-sm"
                            onClick={() => onApproveTask(linkedTask.id)}
                          >
                            <Check size={13} /> 批准执行
                          </button>
                          <button
                            type="button"
                            className="btn btn-danger btn-sm"
                            onClick={() => onRejectTask(linkedTask.id)}
                          >
                            <X size={13} /> 拒绝
                          </button>
                        </>
                      )}
                      <button
                        type="button"
                        className="btn btn-sm"
                        onClick={() => onOpenTask(linkedTask.id)}
                      >
                        查看执行详情
                      </button>
                    </div>
                  </div>
                )}
              </div>
            );
          })
        )}

        {sending && (
          <div className="msg-row assistant">
            <div className="msg-bubble" style={{ color: "var(--text-muted)" }}>
              正在结合白盒记忆思考并回复…
            </div>
          </div>
        )}

        {errorMsg && (
          <div
            className="msg-row assistant"
            style={{ color: "var(--danger)", fontSize: 13 }}
          >
            <div className="msg-bubble" style={{ borderColor: "var(--danger)" }}>
              出错了：{errorMsg}
            </div>
          </div>
        )}
        <div ref={endRef} />
      </div>

      <div className="chat-composer">
        <div className="composer-box">
          <textarea
            rows={1}
            placeholder="输入想法、待办或要交给 Codex / Antigravity 的需求（Enter 发送，Shift+Enter 换行）"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                void submit();
              }
            }}
          />
          <button
            type="button"
            className="btn btn-primary btn-sm"
            disabled={!input.trim() || sending}
            onClick={() => void submit()}
          >
            <Send size={14} /> 发送
          </button>
        </div>
      </div>
    </div>
  );
}
