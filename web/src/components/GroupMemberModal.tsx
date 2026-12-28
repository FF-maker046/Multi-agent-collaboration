import { Minus, Plus, UserPlus, X } from "lucide-react";
import { useEffect, useState } from "react";
import type {
  AgentCatalogItem,
  ConversationMemberCreate,
  EngineModelCatalog,
  MemberEngineOption,
  SandboxMode,
} from "../types";
import { AgentIcon } from "./AgentIcon";

interface Props {
  open: boolean;
  mode: "create" | "edit";
  initialTitle: string;
  initialMembers: ConversationMemberCreate[];
  agents: AgentCatalogItem[];
  modelCatalog?: Record<string, EngineModelCatalog>;
  onClose: () => void;
  onConfirm: (title: string, members: ConversationMemberCreate[]) => Promise<void>;
  onOpenAddAgent: () => void;
}

const MAX_GROUP_MEMBERS = 8;

interface DraftEntry extends ConversationMemberCreate {
  _uid: string;
}

let uidSeq = 1;
function nextUid() {
  uidSeq += 1;
  return `m_${Date.now()}_${uidSeq}`;
}

export function GroupMemberModal({
  open,
  mode,
  initialTitle,
  initialMembers,
  agents,
  modelCatalog,
  onClose,
  onConfirm,
  onOpenAddAgent,
}: Props) {
  const [title, setTitle] = useState(initialTitle);
  const [draft, setDraft] = useState<DraftEntry[]>([]);
  const [busy, setBusy] = useState(false);
  const [errorMsg, setErrorMsg] = useState("");
  const [customModelUids, setCustomModelUids] = useState<Record<string, boolean>>({});

  const realAgents = agents.filter((a) => a.id !== "mock");

  useEffect(() => {
    if (!open) return;
    setTitle(initialTitle || "多智能体协作群");
    setErrorMsg("");
    setCustomModelUids({});
    setDraft(
      initialMembers.map((m) => ({
        ...m,
        engine: m.engine ?? "default",
        sandbox: m.sandbox ?? "workspace-write",
        _uid: nextUid(),
      }))
    );
  }, [open, initialTitle, initialMembers]);

  if (!open) return null;

  const countByAgent = (agent: AgentCatalogItem) =>
    draft.filter(
      (d) =>
        (agent.is_custom && (d.role === agent.id || d.agent_key?.startsWith(`${agent.id}_`))) ||
        (!agent.is_custom && d.engine === agent.engine)
    ).length;

  const addAgentMember = (agent: AgentCatalogItem) => {
    if (draft.length >= MAX_GROUP_MEMBERS) {
      setErrorMsg(`单个群聊最多支持 ${MAX_GROUP_MEMBERS} 个 Agent`);
      return;
    }
    setErrorMsg("");
    const existingCount = countByAgent(agent);
    const displayName = existingCount > 0 ? `${agent.name} #${existingCount + 1}` : agent.name;
    setDraft((prev) => [
      ...prev,
      {
        _uid: nextUid(),
        agent_key: `${agent.id}_${existingCount + 1}`,
        role: agent.is_custom ? agent.id : agent.role,
        display_name: displayName,
        engine: agent.engine,
        model: agent.model || "",
        sandbox: agent.default_sandbox,
        system_prompt: agent.system_prompt || "",
      },
    ]);
  };

  const removeLastOfAgent = (agent: AgentCatalogItem) => {
    setErrorMsg("");
    setDraft((prev) => {
      const idx = [...prev]
        .reverse()
        .findIndex(
          (item) =>
            (agent.is_custom &&
              (item.role === agent.id || item.agent_key?.startsWith(`${agent.id}_`))) ||
            (!agent.is_custom && item.engine === agent.engine)
        );
      if (idx === -1) return prev;
      const realIdx = prev.length - 1 - idx;
      return prev.filter((_, i) => i !== realIdx);
    });
  };

  const updateDraft = (uid: string, patch: Partial<DraftEntry>) => {
    setDraft((prev) => prev.map((item) => (item._uid === uid ? { ...item, ...patch } : item)));
  };

  const removeDraft = (uid: string) => {
    setDraft((prev) => prev.filter((item) => item._uid !== uid));
  };

  const handleConfirm = async () => {
    if (draft.length === 0) {
      setErrorMsg("请至少选择 1 个 Agent 加入群聊");
      return;
    }
    setBusy(true);
    setErrorMsg("");
    try {
      const members: ConversationMemberCreate[] = draft.map(
        ({ agent_key, role, display_name, engine, sandbox, model, system_prompt }) => ({
          agent_key: agent_key ?? "",
          role,
          display_name: (display_name || "").trim(),
          engine: engine ?? "default",
          sandbox,
          model: model ?? "",
          system_prompt: system_prompt ?? "",
        })
      );
      await onConfirm(title.trim() || "多智能体协作群", members);
      onClose();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "保存群成员失败");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal-dialog" onClick={(e) => e.stopPropagation()}>
        <div className="modal-head">
          <div>
            <div className="modal-title">
              {mode === "create" ? "发起多 Agent 群聊" : "群设置与成员管理"}
            </div>
            <div className="modal-subtitle">
              自由选择加入的 Agent 与数量（1 ~ {MAX_GROUP_MEMBERS} 个），并可随时修改群名
            </div>
          </div>
          <button type="button" className="icon-btn-ghost" onClick={onClose} title="关闭">
            <X size={16} />
          </button>
        </div>

        <div className="modal-body-split">
          <div className="modal-pane">
            <div className="modal-pane-head">
              <span>可选 Agent</span>
              <span className="modal-mono-muted">{realAgents.length} 个</span>
            </div>

            <div className="roster-select-list">
              {realAgents.map((agent) => {
                const cnt = countByAgent(agent);
                return (
                  <div key={agent.id} className={`roster-select-row ${cnt > 0 ? "selected" : ""}`}>
                    <div className="roster-select-info">
                      <span className="agent-avatar-code icon-avatar">
                        <AgentIcon agent={agent.is_custom ? agent.icon || "bot" : agent.engine} size={15} />
                        <span className={`wx-online-dot ${agent.available ? "on" : ""}`} />
                      </span>
                      <div style={{ minWidth: 0 }}>
                        <div className="roster-select-name">
                          <span>{agent.name}</span>
                          <span className="pill" style={{ fontSize: 10, padding: "0 5px" }}>
                            {agent.status_label}
                          </span>
                        </div>
                        <div className="roster-select-desc">{agent.description}</div>
                      </div>
                    </div>

                    <div className="stepper">
                      <button
                        type="button"
                        className="stepper-btn"
                        disabled={cnt === 0}
                        onClick={() => removeLastOfAgent(agent)}
                      >
                        <Minus size={11} />
                      </button>
                      <span className="stepper-val">{cnt}</span>
                      <button
                        type="button"
                        className="stepper-btn"
                        disabled={draft.length >= MAX_GROUP_MEMBERS}
                        onClick={() => addAgentMember(agent)}
                      >
                        <Plus size={11} />
                      </button>
                    </div>
                  </div>
                );
              })}
            </div>

            <button type="button" className="btn btn-sm" onClick={onOpenAddAgent}>
              <UserPlus size={13} /> 需要其他模型或 CLI？前往添加自定义 Agent
            </button>
          </div>

          <div className="modal-pane">
            <div className="modal-pane-head">
              <span>群名与已选成员</span>
              <span className="modal-mono-muted">
                {draft.length} / {MAX_GROUP_MEMBERS}
              </span>
            </div>

            <div className="field">
              <label>自定义群名</label>
              <input
                className="input"
                placeholder="例如：后端重构冲刺群"
                value={title}
                onChange={(e) => setTitle(e.target.value)}
              />
            </div>

            <div className="selected-members-list">
              {draft.length === 0 ? (
                <div className="sidebar-empty">请从左侧点击 + 添加 Agent。</div>
              ) : (
                draft.map((m, idx) => (
                  <div key={m._uid} className="selected-member-row">
                    <div className="selected-member-top">
                      <span className="modal-mono-muted">#{idx + 1}</span>
                      <AgentIcon agent={m.engine !== "default" ? m.engine || m.role : m.role} size={14} />
                      <input
                        className="input selected-name-input"
                        value={m.display_name ?? ""}
                        onChange={(e) => updateDraft(m._uid, { display_name: e.target.value })}
                        placeholder="群昵称"
                      />
                      <button
                        type="button"
                        className="icon-btn-ghost"
                        onClick={() => removeDraft(m._uid)}
                        title="移出群聊"
                      >
                        <X size={13} />
                      </button>
                    </div>
                    <div className="selected-member-opts">
                      <select
                        className="select mini-select"
                        value={m.engine ?? "default"}
                        onChange={(e) =>
                          updateDraft(m._uid, { engine: e.target.value as MemberEngineOption })
                        }
                      >
                        <option value="default">跟随默认</option>
                        <option value="codex">Codex</option>
                        <option value="agy">Antigravity</option>
                        <option value="deepseek">DeepSeek Harness</option>
                        <option value="claude">Claude Code</option>
                        <option value="openai">OpenAI 兼容</option>
                        <option value="custom">自定义 CLI</option>
                      </select>
                      <select
                        className="select mini-select"
                        value={m.sandbox ?? "read-only"}
                        onChange={(e) =>
                          updateDraft(m._uid, { sandbox: e.target.value as SandboxMode })
                        }
                      >
                        <option value="read-only">RO 只读</option>
                        <option value="workspace-write">RW 可写</option>
                      </select>
                      {(() => {
                        const engKey = m.engine && m.engine !== "default" ? m.engine : m.role;
                        const options = modelCatalog?.[engKey]?.models ?? [];
                        const currentModel = (m.model ?? "").trim();
                        const knownMatch = options.some((opt) => {
                          if (opt.id === currentModel) return true;
                          if (engKey === "codex" && currentModel.includes("@")) {
                            return opt.id === currentModel.split("@")[0];
                          }
                          if (opt.effort_mode === "suffix") {
                            return Object.values(opt.effort_map || {}).includes(currentModel);
                          }
                          return false;
                        });
                        const showCustom =
                          options.length === 0 ||
                          Boolean(customModelUids[m._uid]) ||
                          (currentModel.length > 0 && !knownMatch);

                        if (showCustom) {
                          return (
                            <div style={{ display: "flex", alignItems: "center", gap: 4, flex: 1, minWidth: 96 }}>
                              <input
                                className="input mono-input selected-model-input"
                                value={m.model ?? ""}
                                onChange={(e) => updateDraft(m._uid, { model: e.target.value })}
                                placeholder="模型（留空默认）"
                              />
                              {options.length > 0 && (
                                <button
                                  type="button"
                                  className="icon-btn-ghost"
                                  title="切回候选模型下拉列表"
                                  onClick={() => {
                                    setCustomModelUids((prev) => ({ ...prev, [m._uid]: false }));
                                    updateDraft(m._uid, { model: "" });
                                  }}
                                >
                                  <X size={12} />
                                </button>
                              )}
                            </div>
                          );
                        }

                        return (
                          <select
                            className="select mini-select selected-model-input"
                            value={currentModel}
                            onChange={(e) => {
                              const val = e.target.value;
                              if (val === "__custom__") {
                                setCustomModelUids((prev) => ({ ...prev, [m._uid]: true }));
                              } else {
                                updateDraft(m._uid, { model: val });
                              }
                            }}
                          >
                            <option value="">默认模型</option>
                            {options.map((opt) => (
                              <option key={opt.id} value={opt.id}>
                                {opt.label}
                              </option>
                            ))}
                            <option value="__custom__">自定义模型…</option>
                          </select>
                        );
                      })()}
                    </div>
                  </div>
                ))
              )}
            </div>
          </div>
        </div>

        {errorMsg && (
          <div style={{ padding: "0 16px 10px" }}>
            <div className="collab-step-error">{errorMsg}</div>
          </div>
        )}

        <div className="modal-foot">
          <span className="modal-mono-muted">
            已选 {draft.length} 个 Agent · 单人自动 1v1 直连，多人可 @ 点名
          </span>
          <div style={{ display: "flex", gap: 8 }}>
            <button type="button" className="btn btn-sm" onClick={onClose}>
              取消
            </button>
            <button
              type="button"
              className="btn btn-primary btn-sm"
              disabled={busy || draft.length === 0}
              onClick={() => void handleConfirm()}
            >
              {mode === "create" ? `创建群聊（${draft.length} 人）` : `保存设置（${draft.length} 人）`}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
