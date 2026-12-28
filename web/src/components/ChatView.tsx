import { Check, ChevronDown, CornerDownLeft, Cpu, ListTree, Loader2, Pencil, Send, SlidersHorizontal, Square, User, Users, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type {
  ChatMessage,
  CollabMode,
  CollabRunDetail,
  ConversationMemberCreate,
  EngineModelCatalog,
  MemoryItem,
  ModelOptionItem,
  ReplyMode,
  TaskItem,
} from "../types";
import { AgentIcon } from "./AgentIcon";
import { CollabRunCard } from "./CollabRunCard";
import { MarkdownContent } from "./MarkdownContent";

interface Props {
  conversationId: string | null;
  conversationTitle: string;
  messages: ChatMessage[];
  tasks: TaskItem[];
  groupMembers: ConversationMemberCreate[];
  collabDetails: Record<string, CollabRunDetail>;
  collabMode: CollabMode;
  replyMode: ReplyMode;
  workdir: string;
  brainEngine: string;
  activeBranchCount: number;
  sending: boolean;
  pendingResponders: string[];
  errorMsg: string;
  modelCatalog: Record<string, EngineModelCatalog>;
  userAvatar: string;
  onEditUserAvatar: () => void;
  onCollabModeChange: (mode: CollabMode) => void;
  onReplyModeChange: (mode: ReplyMode) => void;
  onOpenWorkflowModal: () => void;
  onCollabDetailChange: (detail: CollabRunDetail) => void;
  onInspectCollab: (runId: string, tab?: "diff" | "team") => void;
  onOpenGroupModal: () => void;
  onRenameConversation: (newTitle: string) => Promise<void>;
  onUpdateMemberModels: (updatedMembers: ConversationMemberCreate[]) => Promise<void>;
  onSend: (text: string) => Promise<void>;
  onStop: () => void;
  onDeleteMemory: (memId: string) => Promise<void>;
  onApproveTask: (taskId: string) => Promise<void>;
  onRejectTask: (taskId: string) => Promise<void>;
  onOpenTask: (taskId: string) => void;
}

const QUICK_COMMANDS = [
  {
    code: "COLLAB",
    label: "启动多智能体协作：在隔离分支分析仓库结构、补写演练记录并审查改动。",
  },
  {
    code: "MEMORY",
    label: "请记住：以后回答问题先给结论和改动清单，不要多余寒暄。",
  },
  {
    code: "TODO",
    label: "待办：整理多智能体自主协作开发平台 V1.1 的软著操作说明书截图。",
  },
];

const TASK_STATUS_LABEL: Record<string, string> = {
  pending_approval: "待批准",
  running: "执行中",
  completed: "已完成",
  failed: "失败",
  rejected: "已拒绝",
  cancelled: "已中止",
};

interface ParsedModelSelection {
  baseId: string;
  effort: string;
  isCustom: boolean;
  raw: string;
}

function formatModelBadge(raw: string): string {
  const clean = (raw || "").trim();
  if (!clean) return "";
  if (clean.includes("@")) {
    const [base, ef] = clean.split("@");
    if (!base && ef) return `默认 · ${ef}`;
    if (base && ef) return `${base} · ${ef}`;
  }
  return clean;
}

function parseMemberModel(raw: string, catalog?: EngineModelCatalog): ParsedModelSelection {
  const clean = (raw || "").trim();
  if (!clean) return { baseId: "", effort: "", isCustom: false, raw: "" };
  const models = catalog?.models ?? [];

  if (catalog?.engine === "codex") {
    const hasAt = clean.includes("@");
    const lastIdx = clean.lastIndexOf("@");
    const base = hasAt ? clean.slice(0, lastIdx).trim() : clean;
    const effort = hasAt ? clean.slice(lastIdx + 1).trim() : "";
    if (!base || models.some((m) => m.id === base)) {
      return { baseId: base, effort, isCustom: false, raw: clean };
    }
    return { baseId: base, effort, isCustom: true, raw: clean };
  }

  for (const m of models) {
    if (m.effort_mode === "suffix") {
      for (const [ef, mapped] of Object.entries(m.effort_map || {})) {
        if (mapped === clean) {
          return { baseId: m.id, effort: ef, isCustom: false, raw: clean };
        }
      }
    }
    if (m.id === clean) {
      return { baseId: m.id, effort: "", isCustom: false, raw: clean };
    }
  }
  return { baseId: clean, effort: "", isCustom: true, raw: clean };
}

function findEffectiveModelOption(
  parsed: ParsedModelSelection,
  catalog?: EngineModelCatalog
): ModelOptionItem | undefined {
  if (!catalog) return undefined;
  if (parsed.isCustom) return undefined;
  if (parsed.baseId) {
    return catalog.models.find((m) => m.id === parsed.baseId);
  }
  if (catalog.engine === "codex" && catalog.default_model) {
    return catalog.models.find((m) => m.id === catalog.default_model);
  }
  return undefined;
}

export function ChatView({
  conversationId,
  conversationTitle,
  messages,
  tasks,
  groupMembers,
  collabDetails,
  collabMode,
  replyMode,
  workdir,
  activeBranchCount,
  sending,
  pendingResponders,
  errorMsg,
  modelCatalog,
  userAvatar,
  onEditUserAvatar,
  onCollabModeChange,
  onReplyModeChange,
  onOpenWorkflowModal,
  onCollabDetailChange,
  onInspectCollab,
  onOpenGroupModal,
  onRenameConversation,
  onUpdateMemberModels,
  onSend,
  onStop,
  onDeleteMemory,
  onApproveTask,
  onRejectTask,
  onOpenTask,
}: Props) {
  const [input, setInput] = useState("");
  const [editingTitle, setEditingTitle] = useState(false);
  const [draftTitle, setDraftTitle] = useState(conversationTitle);
  const [modelPopoverOpen, setModelPopoverOpen] = useState(false);
  const [popoverAlignRight, setPopoverAlignRight] = useState(false);
  const [customModeIdx, setCustomModeIdx] = useState<Record<number, boolean>>({});
  const [customDraft, setCustomDraft] = useState<Record<number, string>>({});
  const [savingModels, setSavingModels] = useState(false);
  const endRef = useRef<HTMLDivElement | null>(null);
  const inputRef = useRef<HTMLTextAreaElement | null>(null);
  const modelPickerRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    setDraftTitle(conversationTitle);
    setEditingTitle(false);
    setModelPopoverOpen(false);
    setCustomModeIdx({});
  }, [conversationId, conversationTitle]);

  useEffect(() => {
    if (!modelPopoverOpen) return;
    const handleOutside = (ev: MouseEvent) => {
      if (modelPickerRef.current && !modelPickerRef.current.contains(ev.target as Node)) {
        setModelPopoverOpen(false);
      }
    };
    document.addEventListener("mousedown", handleOutside);
    return () => document.removeEventListener("mousedown", handleOutside);
  }, [modelPopoverOpen]);

  const customModelCount = groupMembers.filter((m) => (m.model || "").trim().length > 0).length;

  const commitModelValue = async (idx: number, rawVal: string) => {
    const clean = rawVal.trim();
    const current = (groupMembers[idx]?.model || "").trim();
    if (clean === current) return;
    const updated = groupMembers.map((m, i) => (i === idx ? { ...m, model: clean } : m));
    setSavingModels(true);
    try {
      await onUpdateMemberModels(updated);
    } finally {
      setSavingModels(false);
    }
  };

  const handleSelectBaseModel = async (idx: number, value: string, catalog?: EngineModelCatalog) => {
    if (value === "__custom__") {
      setCustomModeIdx((prev) => ({ ...prev, [idx]: true }));
      setCustomDraft((prev) => ({ ...prev, [idx]: groupMembers[idx]?.model || "" }));
      return;
    }
    setCustomModeIdx((prev) => ({ ...prev, [idx]: false }));
    if (!value) {
      await commitModelValue(idx, "");
      return;
    }

    const opt = catalog?.models.find((m) => m.id === value);
    if (!opt) {
      await commitModelValue(idx, value);
      return;
    }

    if (opt.effort_mode === "suffix") {
      const prevParsed = parseMemberModel(groupMembers[idx]?.model || "", catalog);
      const keepEffort =
        prevParsed.effort && opt.effort_map[prevParsed.effort]
          ? prevParsed.effort
          : opt.default_effort || opt.efforts[0] || "";
      const mapped = keepEffort ? opt.effort_map[keepEffort] || opt.id : opt.id;
      await commitModelValue(idx, mapped);
      return;
    }

    if (opt.effort_mode === "param") {
      const prevParsed = parseMemberModel(groupMembers[idx]?.model || "", catalog);
      const keepEffort =
        prevParsed.effort && opt.efforts.includes(prevParsed.effort) ? prevParsed.effort : "";
      await commitModelValue(idx, keepEffort ? `${opt.id}@${keepEffort}` : opt.id);
      return;
    }

    await commitModelValue(idx, opt.id);
  };

  const handleSelectEffort = async (
    idx: number,
    effort: string,
    parsed: ParsedModelSelection,
    effOpt: ModelOptionItem
  ) => {
    if (effOpt.effort_mode === "suffix") {
      const target = effOpt.effort_map[effort] || effOpt.id;
      await commitModelValue(idx, target);
      return;
    }
    if (effOpt.effort_mode === "param") {
      const base = parsed.baseId;
      if (!base) {
        await commitModelValue(idx, effort ? `@${effort}` : "");
      } else {
        await commitModelValue(idx, effort ? `${base}@${effort}` : base);
      }
    }
  };

  const submitRename = async () => {
    const clean = draftTitle.trim();
    setEditingTitle(false);
    if (!clean || clean === conversationTitle || !conversationId) {
      setDraftTitle(conversationTitle);
      return;
    }
    await onRenameConversation(clean);
  };

  const insertMention = (name: string) => {
    const token = `@${name} `;
    setInput((prev) => (prev.includes(token) ? prev : `${prev}${prev && !prev.endsWith(" ") ? " " : ""}${token}`));
    inputRef.current?.focus();
  };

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
      {/* 群名编辑 + 成员芯片（带专属图标，点击 @ 点名）+ 管理成员 */}
      <div className="group-roster-bar">
        <div className="group-roster-list">
          {conversationId ? (
            editingTitle ? (
              <form
                className="group-rename-form"
                onSubmit={(e) => {
                  e.preventDefault();
                  void submitRename();
                }}
              >
                <input
                  className="input group-rename-input"
                  value={draftTitle}
                  autoFocus
                  maxLength={40}
                  onChange={(e) => setDraftTitle(e.target.value)}
                  onBlur={() => void submitRename()}
                  onKeyDown={(e) => {
                    if (e.key === "Escape") {
                      setDraftTitle(conversationTitle);
                      setEditingTitle(false);
                    }
                  }}
                />
              </form>
            ) : (
              <button
                type="button"
                className="group-title-btn"
                title="点击修改群名"
                onClick={() => {
                  setDraftTitle(conversationTitle);
                  setEditingTitle(true);
                }}
              >
                <span className="group-title-text">{conversationTitle || "未命名群聊"}</span>
                <Pencil size={11} className="group-title-pencil" />
              </button>
            )
          ) : (
            <span className="roster-label">
              <Users size={12} /> {groupMembers.length} 个 Agent
            </span>
          )}

          {groupMembers.length === 1 && (
            <span className="pill accent">1v1 直连</span>
          )}

          {groupMembers.map((m, idx) => {
            const label = m.display_name || m.role;
            const iconKey = m.engine && m.engine !== "default" ? m.engine : m.role;
            const badge = formatModelBadge(m.model || "");
            return (
              <button
                key={`${m.role}_${idx}_${label}`}
                type="button"
                className="roster-member-chip"
                title={badge ? `点击插入 @${label}（模型：${badge}）` : `点击插入 @${label}`}
                onClick={() => insertMention(label)}
              >
                <AgentIcon agent={iconKey} size={12} />
                <span>{label}</span>
                {badge && <span className="chip-model-tag">{badge}</span>}
              </button>
            );
          })}
        </div>
        <button type="button" className="btn btn-sm" onClick={onOpenGroupModal}>
          <Users size={12} /> 管理群成员
        </button>
      </div>

      <div className="chat-scroll">
        {messages.length === 0 ? (
          <div className="workbench-empty">
            <div className="workbench-header">
              <h2 className="workbench-title">会话控制台</h2>
              <p className="workbench-desc">
                输入开发需求或直接开聊。群内所有 Agent 会各自以真实身份回复（也可 @ 指定某几个）。复杂任务自动在独立 Git Worktree 分支运行，审阅 Diff 后再合并或丢弃。
              </p>
            </div>

            <div className="env-strip">
              <div className="env-cell" style={{ flex: 2 }}>
                <span className="env-key">REPOSITORY</span>
                <span className="env-val" title={workdir}>{workdir || "—"}</span>
              </div>
              <div className="env-cell">
                <span className="env-key">MODE</span>
                <span className="env-val">{collabMode === "auto" ? "A / auto" : "B / plan_first"}</span>
              </div>
              <div className="env-cell">
                <span className="env-key">WORKTREES</span>
                <span className="env-val">{activeBranchCount} active</span>
              </div>
            </div>

            <div className="section-block">
              <span className="section-label">QUICK COMMANDS</span>
              <div className="cmd-table">
                {QUICK_COMMANDS.map((cmd) => (
                  <button
                    key={cmd.code}
                    type="button"
                    className="cmd-row"
                    onClick={() => setInput(cmd.label)}
                  >
                    <span className="cmd-row-left">
                      <span className="cmd-code">{cmd.code}</span>
                      <span className="cmd-text">{cmd.label}</span>
                    </span>
                    <span className="cmd-enter">
                      <CornerDownLeft size={12} />
                    </span>
                  </button>
                ))}
              </div>
            </div>
          </div>
        ) : (
          messages.map((msg) => {
            if (msg.role === "system") {
              return (
                <div key={msg.id} className="msg-system-notice">
                  {msg.content}
                </div>
              );
            }
            const memories: MemoryItem[] = msg.meta?.created_memories ?? [];
            const linkedTask = msg.meta?.suggested_task_id
              ? taskById.get(msg.meta.suggested_task_id)
              : undefined;
            const linkedCollab = msg.meta?.collab_run_id
              ? collabDetails[msg.meta.collab_run_id]
              : undefined;
            const senderName = msg.meta?.sender_name || msg.meta?.engine || "Agent";
            const senderIcon = msg.meta?.sender_icon || msg.meta?.engine || "bot";
            const modelBadge = formatModelBadge(msg.meta?.model || "");
            const isError = Boolean(msg.meta?.is_error);

            return (
              <div key={msg.id} className={`msg-row ${msg.role}`}>
                {msg.role === "assistant" && (
                  <div className="msg-sender-head">
                    <AgentIcon agent={senderIcon} size={13} />
                    <span className="msg-sender-name">{senderName}</span>
                    {modelBadge && (
                      <span className="msg-sender-model">{modelBadge}</span>
                    )}
                    {msg.meta?.reply_to_sender && (
                      <span className="msg-relay-badge">↪ 接力自 {msg.meta.reply_to_sender}</span>
                    )}
                  </div>
                )}

                {msg.role === "user" ? (
                  <div className="msg-user-line">
                    <div className={`msg-bubble ${isError ? "is-error" : ""}`}>
                      {isError ? msg.content : <MarkdownContent content={msg.content} />}
                    </div>
                    <button
                      type="button"
                      className="msg-user-avatar"
                      onClick={onEditUserAvatar}
                      title="点击更换头像"
                      aria-label="更换用户头像"
                    >
                      {userAvatar ? (
                        <img src={userAvatar} alt="我" />
                      ) : (
                        <User size={15} strokeWidth={1.8} />
                      )}
                    </button>
                  </div>
                ) : (
                  <div className={`msg-bubble ${isError ? "is-error" : ""}`}>
                    {isError ? msg.content : <MarkdownContent content={msg.content} />}
                  </div>
                )}

                {msg.role === "assistant" && (
                  <div className="msg-meta">
                    {msg.meta?.engine && <span>{msg.meta.engine}</span>}
                    {msg.meta?.duration_ms ? (
                      <span>{(msg.meta.duration_ms / 1000).toFixed(1)}s</span>
                    ) : null}
                    <span>{msg.created_at.slice(11, 16)}</span>
                  </div>
                )}

                {memories.length > 0 && (
                  <div className="extracted-list">
                    {memories.map((m) => (
                      <span key={m.id} className="memory-pill">
                        mem: {m.title}
                        <button
                          type="button"
                          className="icon-btn-ghost"
                          title="撤销这条记忆"
                          onClick={() => onDeleteMemory(m.id)}
                        >
                          <X size={11} />
                        </button>
                      </span>
                    ))}
                  </div>
                )}

                {linkedTask && (
                  <div className="task-card-inline">
                    <div className="task-card-inline-header">
                      <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
                        <Cpu size={13} />
                        {linkedTask.title}
                      </span>
                      <span className="pill">
                        {TASK_STATUS_LABEL[linkedTask.status] ?? linkedTask.status}
                      </span>
                    </div>
                    <div style={{ fontSize: 11.5, color: "var(--text-muted)", fontFamily: "var(--font-mono)" }}>
                      {linkedTask.engine} · {linkedTask.sandbox} · {linkedTask.workdir}
                    </div>
                    <div style={{ fontSize: 12.5 }}>{linkedTask.prompt}</div>
                    <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                      {linkedTask.status === "pending_approval" && (
                        <>
                          <button
                            type="button"
                            className="btn btn-primary btn-sm"
                            onClick={() => onApproveTask(linkedTask.id)}
                          >
                            <Check size={12} /> 批准执行
                          </button>
                          <button
                            type="button"
                            className="btn btn-danger btn-sm"
                            onClick={() => onRejectTask(linkedTask.id)}
                          >
                            <X size={12} /> 拒绝
                          </button>
                        </>
                      )}
                      <button
                        type="button"
                        className="btn btn-sm"
                        onClick={() => onOpenTask(linkedTask.id)}
                      >
                        详情
                      </button>
                    </div>
                  </div>
                )}

                {linkedCollab && (
                  <CollabRunCard
                    detail={linkedCollab}
                    onDetailChange={onCollabDetailChange}
                    onInspect={onInspectCollab}
                  />
                )}
              </div>
            );
          })
        )}

        {sending && (
          <div className="msg-row assistant">
            <div
              className="msg-bubble"
              style={{ color: "var(--text-muted)", display: "inline-flex", alignItems: "center", gap: 7 }}
            >
              <Loader2 size={13} className="spin" />
              <span>
                {pendingResponders.length > 0
                  ? `${pendingResponders.join("、")} 正在回复…`
                  : "正在处理请求…"}
              </span>
            </div>
          </div>
        )}

        {errorMsg && (
          <div className="msg-row assistant">
            <div className="msg-bubble is-error">{errorMsg}</div>
          </div>
        )}
        <div ref={endRef} />
      </div>

      <div className="chat-composer">
        <div className="composer-shell">
          <div className="composer-mode-bar">
            <div className="composer-mode-left">
              <div className="segmented">
                <button
                  type="button"
                  className={`mode-chip ${collabMode === "auto" ? "active" : ""}`}
                  onClick={() => onCollabModeChange("auto")}
                >
                  模式 A · 自动隔离
                </button>
                <button
                  type="button"
                  className={`mode-chip ${collabMode === "plan_first" ? "active" : ""}`}
                  onClick={() => onCollabModeChange("plan_first")}
                >
                  模式 B · 先审计划
                </button>
              </div>

              {groupMembers.length > 1 && (
                <div className="segmented" title="并发各回各的，或顺序接力互相评审">
                  <button
                    type="button"
                    className={`mode-chip ${replyMode === "parallel" ? "active" : ""}`}
                    onClick={() => onReplyModeChange("parallel")}
                  >
                    并发
                  </button>
                  <button
                    type="button"
                    className={`mode-chip ${replyMode === "relay" ? "active" : ""}`}
                    onClick={() => onReplyModeChange("relay")}
                  >
                    接力互评
                  </button>
                </div>
              )}

              <button
                type="button"
                className="model-trigger-btn"
                onClick={onOpenWorkflowModal}
                title="一键运行可复用 SOP 工作流模板"
              >
                <ListTree size={11} />
                <span>SOP</span>
              </button>

              {/* 群聊内「先选模型、再选思考强度」选择器 */}
              {groupMembers.length > 0 && (
                <div className="model-picker-wrap" ref={modelPickerRef}>
                  <button
                    type="button"
                    className={`model-trigger-btn ${modelPopoverOpen ? "active" : ""}`}
                    onClick={() => {
                      if (!modelPopoverOpen && modelPickerRef.current) {
                        const btnRect = modelPickerRef.current.getBoundingClientRect();
                        const shell = modelPickerRef.current.closest(".composer-shell");
                        const rightLimit = shell
                          ? shell.getBoundingClientRect().right
                          : window.innerWidth;
                        setPopoverAlignRight(btnRect.left + 364 > rightLimit - 4);
                      }
                      setModelPopoverOpen((v) => !v);
                    }}
                    title="先选模型，再选思考强度"
                  >
                    <SlidersHorizontal size={11} />
                    <span>
                      {groupMembers.length === 1
                        ? formatModelBadge(groupMembers[0].model || "") || "模型 / 强度"
                        : customModelCount > 0
                          ? `模型 (${customModelCount})`
                          : "模型"}
                    </span>
                    <ChevronDown size={11} />
                  </button>

                  {modelPopoverOpen && (
                    <div className={`model-popover ${popoverAlignRight ? "align-right" : ""}`}>
                      <div className="model-popover-head">
                        <span>模型与思考强度</span>
                        <span className="modal-mono-muted">
                          {savingModels ? "保存中…" : "即时生效"}
                        </span>
                      </div>
                      <div className="model-popover-list">
                        {groupMembers.map((m, idx) => {
                          const label = m.display_name || m.role;
                          const engineKey = m.engine && m.engine !== "default" ? m.engine : m.role;
                          const catalog = modelCatalog[engineKey];
                          const parsed = parseMemberModel(m.model || "", catalog);
                          const isCustom = customModeIdx[idx] ?? parsed.isCustom;
                          const effOpt = isCustom ? undefined : findEffectiveModelOption(parsed, catalog);
                          const efforts = effOpt?.efforts ?? [];
                          const defaultLabel = catalog?.default_model
                            ? `跟随默认 (${catalog.default_model})`
                            : "跟随默认";

                          return (
                            <div key={`${m.role}_${idx}_${label}`} className="model-member-card">
                              <div className="model-member-top">
                                <div className="model-popover-member">
                                  <AgentIcon agent={engineKey} size={13} />
                                  <span className="model-popover-name">{label}</span>
                                </div>
                                <select
                                  className="select model-select"
                                  value={isCustom ? "__custom__" : parsed.baseId}
                                  onChange={(e) =>
                                    void handleSelectBaseModel(idx, e.target.value, catalog)
                                  }
                                >
                                  <option value="">{defaultLabel}</option>
                                  {(catalog?.models ?? []).map((opt) => (
                                    <option key={opt.id} value={opt.id}>
                                      {opt.label}
                                    </option>
                                  ))}
                                  <option value="__custom__">自定义模型…</option>
                                </select>
                              </div>

                              {isCustom && (
                                <input
                                  className="input mono-input model-popover-input"
                                  value={customDraft[idx] ?? parsed.raw}
                                  placeholder="输入模型名（Codex 可用 model@effort）"
                                  onChange={(e) => {
                                    const val = e.target.value;
                                    setCustomDraft((prev) => ({ ...prev, [idx]: val }));
                                  }}
                                  onBlur={(e) => void commitModelValue(idx, e.target.value)}
                                  onKeyDown={(e) => {
                                    if (e.key === "Enter") {
                                      e.preventDefault();
                                      void commitModelValue(idx, (e.target as HTMLInputElement).value);
                                      (e.target as HTMLInputElement).blur();
                                    }
                                  }}
                                />
                              )}

                              {effOpt && efforts.length > 0 && (
                                <div className="effort-row">
                                  <span className="effort-label">思考强度</span>
                                  <div className="effort-strip">
                                    {effOpt.effort_mode === "param" && (
                                      <button
                                        type="button"
                                        className={`effort-btn ${!parsed.effort ? "active" : ""}`}
                                        onClick={() => void handleSelectEffort(idx, "", parsed, effOpt)}
                                        title={
                                          catalog?.default_effort
                                            ? `跟随默认 (${catalog.default_effort})`
                                            : "跟随默认强度"
                                        }
                                      >
                                        默认
                                      </button>
                                    )}
                                    {efforts.map((ef) => (
                                      <button
                                        key={ef}
                                        type="button"
                                        className={`effort-btn ${parsed.effort === ef ? "active" : ""}`}
                                        onClick={() => void handleSelectEffort(idx, ef, parsed, effOpt)}
                                      >
                                        {ef}
                                      </button>
                                    ))}
                                  </div>
                                </div>
                              )}
                            </div>
                          );
                        })}
                      </div>
                    </div>
                  )}
                </div>
              )}
            </div>
            <span className="composer-hint composer-hint-desktop">Enter 发送</span>
          </div>

          <div className="composer-input-row">
            <textarea
              ref={inputRef}
              rows={1}
              placeholder="输入开发任务或点上方成员 @ 指定某几个 Agent…"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey) {
                  e.preventDefault();
                  void submit();
                }
              }}
            />
            {sending ? (
              <button
                type="button"
                className="btn btn-danger btn-sm"
                onClick={onStop}
                title="停止当前回复"
              >
                <Square size={11} /> 停止
              </button>
            ) : (
              <button
                type="button"
                className="btn btn-primary btn-sm"
                disabled={!input.trim()}
                onClick={() => void submit()}
              >
                <Send size={12} /> 发送
              </button>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
