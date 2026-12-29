import { Copy, Check, FileCode2, Play, Plus, Trash2, Upload, X } from "lucide-react";
import { useEffect, useState } from "react";
import { api } from "../api";
import type { CollabMode, CollabRunDetail, WorkflowPreview, WorkflowStepSpec, WorkflowTemplateItem } from "../types";

interface Props {
  open: boolean;
  conversationId: string | null;
  defaultMode: CollabMode;
  defaultWorkdir: string;
  onClose: () => void;
  onRunCreated: (detail: CollabRunDetail) => Promise<void>;
}

const DEFAULT_NEW_STEPS: WorkflowStepSpec[] = [
  {
    role: "planner",
    title: "方案拆解",
    engine: "default",
    model: "",
    sandbox: "read-only",
    wave: 1,
    prompt: "分析目标并给出最小可行方案：{goal}",
    depends_on: [],
  },
  {
    role: "coder",
    title: "代码实现",
    engine: "default",
    model: "",
    sandbox: "workspace-write",
    wave: 2,
    prompt: "按方案在隔离分支实现：{goal}",
    depends_on: [1],
  },
];

export function WorkflowModal({
  open,
  conversationId,
  defaultMode,
  defaultWorkdir,
  onClose,
  onRunCreated,
}: Props) {
  const [items, setItems] = useState<WorkflowTemplateItem[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [viewMode, setViewMode] = useState<"run" | "create" | "import">("run");
  const [goal, setGoal] = useState("");
  const [verifyCmd, setVerifyCmd] = useState("");
  const [useMembers, setUseMembers] = useState(true);
  const [preview, setPreview] = useState<WorkflowPreview | null>(null);
  const [previewError, setPreviewError] = useState("");
  const [mode, setMode] = useState<CollabMode>(defaultMode);
  const [newName, setNewName] = useState("");
  const [newDesc, setNewDesc] = useState("");
  const [newVerify, setNewVerify] = useState("");
  const [newSteps, setNewSteps] = useState<WorkflowStepSpec[]>(DEFAULT_NEW_STEPS);
  const [yamlText, setYamlText] = useState("");
  const [copied, setCopied] = useState(false);
  const [busy, setBusy] = useState(false);
  const [errMsg, setErrMsg] = useState("");

  const loadList = async (preferId?: string) => {
    const list = await api.listWorkflows();
    setItems(list);
    if (preferId && list.some((w) => w.id === preferId)) {
      setSelectedId(preferId);
    } else if (list.length > 0 && (!selectedId || !list.some((w) => w.id === selectedId))) {
      setSelectedId(list[0].id);
    }
  };

  useEffect(() => {
    if (!open) return;
    setErrMsg("");
    setMode(defaultMode);
    setUseMembers(true);
    setViewMode("run");
    void loadList().catch((e) => setErrMsg(e instanceof Error ? e.message : "加载模板失败"));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, defaultMode]);

  const selected = items.find((w) => w.id === selectedId) ?? null;

  useEffect(() => {
    setPreview(null);
    setPreviewError("");
    if (!open || !selected || viewMode !== "run") return;
    let current = true;
    void api.previewWorkflow(selected.id, conversationId, useMembers).then(
      (result) => {
        if (!current) return;
        if (JSON.stringify(result.steps) !== JSON.stringify(selected.steps) ||
            result.verify_command !== (selected.verify_command || result.default_verify_command)) {
          setPreviewError("模板已更新，请重新载入。");
          return;
        }
        setPreview(result);
      },
      (err) => {
        if (current) setPreviewError(err instanceof Error ? err.message : "读取分工失败");
      }
    );
    return () => { current = false; };
  }, [open, selected, viewMode, conversationId, useMembers]);

  useEffect(() => {
    setVerifyCmd(selected?.verify_command ?? "");
  }, [open, selected]);

  const blocked = !preview || preview.assignments.some((item) => item.issue);
  const effectiveCommand = verifyCmd.trim() || preview?.default_verify_command || "";

  if (!open) return null;

  const handleRun = async () => {
    if (!selected || blocked || !preview) return;
    if (!goal.trim()) {
      setErrMsg("请输入本次任务目标");
      return;
    }
    setBusy(true);
    setErrMsg("");
    try {
      const detail = await api.runWorkflow(selected.id, {
        goal: goal.trim(),
        conversation_id: conversationId,
        use_members: useMembers,
        expected_preview: preview,
        repo_dir: defaultWorkdir || undefined,
        mode,
        verify_command: verifyCmd.trim(),
      });
      await onRunCreated(detail);
      setGoal("");
      onClose();
    } catch (err) {
      setErrMsg(err instanceof Error ? err.message : "启动 SOP 失败");
    } finally {
      setBusy(false);
    }
  };

  const handleCreate = async () => {
    if (!newName.trim()) {
      setErrMsg("请填写模板名称");
      return;
    }
    const empty = newSteps.findIndex((step) => !step.title.trim() || !step.prompt.trim());
    if (empty >= 0) {
      setErrMsg(`请补全步骤 #${empty + 1} 的标题和提示词`);
      return;
    }
    setBusy(true);
    setErrMsg("");
    try {
      const created = await api.createWorkflow({
        name: newName.trim(),
        description: newDesc.trim(),
        category: "custom",
        verify_command: newVerify.trim(),
        steps: newSteps,
      });
      await loadList(created.id);
      setNewName("");
      setNewDesc("");
      setNewVerify("");
      setNewSteps(DEFAULT_NEW_STEPS);
      setViewMode("run");
    } catch (err) {
      setErrMsg(err instanceof Error ? err.message : "创建失败");
    } finally {
      setBusy(false);
    }
  };

  const handleImportYaml = async () => {
    if (!yamlText.trim()) {
      setErrMsg("请粘贴 YAML 或 JSON 内容");
      return;
    }
    setBusy(true);
    setErrMsg("");
    try {
      const created = await api.importWorkflowYaml(yamlText);
      await loadList(created.id);
      setYamlText("");
      setViewMode("run");
    } catch (err) {
      setErrMsg(err instanceof Error ? err.message : "导入失败");
    } finally {
      setBusy(false);
    }
  };

  const handleCopyYaml = async () => {
    if (!selected) return;
    try {
      const res = await api.exportWorkflowYaml(selected.id);
      await navigator.clipboard.writeText(res.yaml_text);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1800);
    } catch {
      setErrMsg("导出 YAML 失败");
    }
  };

  const handleDelete = async () => {
    if (!selected || selected.is_builtin) return;
    setBusy(true);
    setErrMsg("");
    try {
      await api.deleteWorkflow(selected.id);
      await loadList();
    } catch (err) {
      setErrMsg(err instanceof Error ? err.message : "删除失败");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div
        className="modal-dialog workflow-modal"
        role="dialog"
        aria-modal="true"
        aria-label="SOP 工作流模板"
        style={{ width: "min(860px, 95vw)" }}
        onClick={(e) => e.stopPropagation()}
      >
        <div className="modal-head">
          <div>
            <div className="modal-title">SOP 工作流模板</div>
            <div className="modal-subtitle">
              运行前核对每一步的执行引擎、模型与工作区权限
            </div>
          </div>
          <button type="button" className="icon-btn-ghost" onClick={onClose} title="关闭">
            <X size={16} />
          </button>
        </div>

        <div className="modal-body-split">
          <div className="modal-pane">
            <div className="modal-pane-head">
              <span>模板列表</span>
              <span className="modal-mono-muted">{items.length} 套</span>
            </div>
            <div className="wf-list">
              {items.map((wf) => (
                <button
                  key={wf.id}
                  type="button"
                  className={`wf-list-item ${selectedId === wf.id && viewMode === "run" ? "active" : ""}`}
                  onClick={() => {
                    setSelectedId(wf.id);
                    setViewMode("run");
                    setErrMsg("");
                  }}
                >
                  <div className="wf-list-top">
                    <span className="wf-list-name">{wf.name}</span>
                    <span className="pill" style={{ fontSize: 10, padding: "0 5px" }}>
                      {wf.is_builtin ? "内置" : "自定义"}
                    </span>
                  </div>
                  <div className="wf-list-meta">
                    {wf.steps.length} 步{wf.verify_command ? " · 含验收" : ""}
                  </div>
                </button>
              ))}
            </div>
            <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
              <button
                type="button"
                className={`btn btn-sm ${viewMode === "create" ? "btn-primary" : ""}`}
                onClick={() => {
                  setViewMode("create");
                  setErrMsg("");
                }}
              >
                <Plus size={12} /> 新建
              </button>
              <button
                type="button"
                className={`btn btn-sm ${viewMode === "import" ? "btn-primary" : ""}`}
                onClick={() => {
                  setViewMode("import");
                  setErrMsg("");
                }}
              >
                <Upload size={12} /> 导入 YAML
              </button>
            </div>
          </div>

          <div className="modal-pane">
            {viewMode === "run" && selected && (
              <>
                <div className="modal-pane-head">
                  <span>{selected.name}</span>
                  <div style={{ display: "flex", gap: 6 }}>
                    <button type="button" className="btn btn-sm" onClick={() => void handleCopyYaml()}>
                      {copied ? <Check size={11} /> : <Copy size={11} />}
                      {copied ? "已复制" : "YAML"}
                    </button>
                    {!selected.is_builtin && (
                      <button type="button" className="btn btn-danger btn-sm" onClick={() => void handleDelete()}>
                        <Trash2 size={11} /> 删除
                      </button>
                    )}
                  </div>
                </div>
                <div style={{ fontSize: 12, color: "var(--text-muted)" }}>{selected.description}</div>

                {conversationId && (
                  <label className="wf-binding">
                    <input type="checkbox" checked={useMembers} disabled={busy}
                      onChange={(event) => { setUseMembers(event.target.checked); setErrMsg(""); }} />
                    未指定引擎时沿用会话成员，取消后使用默认任务引擎
                  </label>
                )}
                <div className="wf-steps-preview" aria-live="polite">
                  {previewError ? (
                    <div role="alert" className="collab-step-error">
                      {previewError} <button className="btn btn-sm" type="button" onClick={() => {
                        void loadList(selected.id).catch(() => setPreviewError("载入模板失败"));
                      }}>重新载入</button>
                    </div>
                  ) : !preview ? "正在核对执行分工…" : preview.steps.map((s, idx) => {
                    const binding = preview.assignments[idx];
                    return (
                      <div key={idx} className="wf-step-pill">
                        <span className="modal-mono-muted">#{idx + 1}</span>
                        <div className="wf-assignment">
                          <strong>{s.title}</strong>
                          <span>{binding.source} · {binding.engine} · {binding.model || "默认模型"}</span>
                          <details><summary>查看提示词</summary>{s.prompt}</details>
                          {binding.issue && <span role="alert" className="wf-blocked">{binding.issue}</span>}
                          {binding.engine === "deepseek" && <span>仅分析并输出方案，不会直接写入文件</span>}
                          {binding.engine === "mock" && <span>离线演练，使用模拟输出</span>}
                        </div>
                        <span className="sandbox-chip">{s.sandbox === "workspace-write" ? "可写" : "只读"}</span>
                      </div>
                    );
                  })}
                </div>

                <div className="field">
                  <label>本次任务目标（必填）</label>
                  <textarea
                    className="textarea"
                    rows={3}
                    placeholder="例如：为登录接口补充限流保护和单元测试…"
                    value={goal}
                    onChange={(e) => setGoal(e.target.value)}
                  />
                </div>

                <div className="wf-launch-fields">
                  <div className="field">
                    <label title="在隔离 Worktree 内自动执行，退出码为 0 才进入待审阅合并">
                      硬性验收命令（可选）
                    </label>
                    <input
                      className="input mono-input"
                      style={{ height: 32 }}
                      placeholder={preview?.default_verify_command || "未设置验收命令"}
                      value={verifyCmd}
                      onChange={(e) => setVerifyCmd(e.target.value)}
                    />
                  </div>
                  <div className="field">
                    <label>启动模式</label>
                    <select
                      className="select"
                      style={{ height: 32 }}
                      value={mode}
                      onChange={(e) => setMode(e.target.value as CollabMode)}
                    >
                      <option value="auto">模式 A · 直接跑</option>
                      <option value="plan_first">模式 B · 先审计划</option>
                    </select>
                  </div>
                </div>
              </>
            )}

            {viewMode === "create" && (
              <>
                <div className="modal-pane-head">
                  <span>新建自定义 SOP 模板</span>
                  <span className="modal-mono-muted">支持 {'{goal}'} 占位符</span>
                </div>
                <div className="field">
                  <label>模板名称</label>
                  <input className="input" value={newName} onChange={(e) => setNewName(e.target.value)} placeholder="例如：前端组件重构 SOP" />
                </div>
                <div className="field">
                  <label>说明</label>
                  <input className="input" value={newDesc} onChange={(e) => setNewDesc(e.target.value)} placeholder="一句话说明适用场景" />
                </div>
                <div className="field">
                  <label>默认硬性验收命令（可选）</label>
                  <input className="input mono-input" value={newVerify} onChange={(e) => setNewVerify(e.target.value)} placeholder="例如：npm run build" />
                </div>
                <div style={{ display: "flex", flexDirection: "column", gap: 6, maxHeight: 165, overflowY: "auto" }}>
                  {newSteps.map((st, idx) => (
                    <div key={idx} className="wf-edit-step">
                      <span className="modal-mono-muted">#{idx + 1}</span>
                      <input
                        className="input"
                        value={st.title}
                        placeholder="步骤标题"
                        onChange={(e) =>
                          setNewSteps((prev) => prev.map((x, i) => (i === idx ? { ...x, title: e.target.value } : x)))
                        }
                      />
                      <select
                        className="select mini-select"
                        value={st.sandbox}
                        onChange={(e) =>
                          setNewSteps((prev) =>
                            prev.map((x, i) => (i === idx ? { ...x, sandbox: e.target.value as "read-only" | "workspace-write" } : x))
                          )
                        }
                      >
                        <option value="read-only">RO</option>
                        <option value="workspace-write">RW</option>
                      </select>
                      <input
                        className="input"
                        value={st.prompt}
                        placeholder="提示词（可用 {goal}）"
                        onChange={(e) =>
                          setNewSteps((prev) => prev.map((x, i) => (i === idx ? { ...x, prompt: e.target.value } : x)))
                        }
                      />
                    </div>
                  ))}
                </div>
                <button
                  type="button"
                  className="btn btn-sm"
                  style={{ alignSelf: "flex-start" }}
                  disabled={newSteps.length >= 24}
                  onClick={() =>
                    setNewSteps((prev) => [
                      ...prev,
                      {
                        role: "reviewer",
                        title: `步骤 #${prev.length + 1}`,
                        engine: "default",
                        model: "",
                        sandbox: "read-only",
                        wave: prev.length + 1,
                        prompt: "审查并验收：{goal}",
                        depends_on: [prev.length],
                      },
                    ])
                  }
                >
                  <Plus size={12} /> 加一步
                </button>
              </>
            )}

            {viewMode === "import" && (
              <>
                <div className="modal-pane-head">
                  <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
                    <FileCode2 size={13} /> 导入 YAML / JSON
                  </span>
                </div>
                <textarea
                  className="textarea textarea-mono"
                  rows={10}
                  placeholder={`name: 快速修复并测试\ndescription: 定位 -> 修复 -> pytest\nverify_command: pytest\nsteps:\n  - role: coder\n    title: 定向修复\n    sandbox: workspace-write\n    wave: 1\n    prompt: "修复：{goal}"`}
                  value={yamlText}
                  onChange={(e) => setYamlText(e.target.value)}
                />
              </>
            )}
          </div>
        </div>

        {errMsg && (
          <div style={{ padding: "0 16px 10px" }}>
            <div className="collab-step-error">{errMsg}</div>
          </div>
        )}

        <div className="modal-foot">
          <div className="wf-summary">
            <span className="modal-mono-muted" title={defaultWorkdir}>工作目录　{defaultWorkdir || "默认仓库"}</span>
            {viewMode === "run" && preview && effectiveCommand && (
              <span>将在本机验收　<code>{effectiveCommand}</code></span>
            )}
          </div>
          <div style={{ display: "flex", gap: 8 }}>
            <button type="button" className="btn btn-sm" onClick={onClose}>
              取消
            </button>
            {viewMode === "run" && (
              <button
                type="button"
                className="btn btn-primary btn-sm"
                disabled={busy || !selected || blocked}
                onClick={() => void handleRun()}
              >
                <Play size={12} /> {busy ? "创建中…" : mode === "plan_first" ? "创建待审计划" : "立即运行 SOP"}
              </button>
            )}
            {viewMode === "create" && (
              <button
                type="button"
                className="btn btn-primary btn-sm"
                disabled={busy}
                onClick={() => void handleCreate()}
              >
                保存模板
              </button>
            )}
            {viewMode === "import" && (
              <button
                type="button"
                className="btn btn-primary btn-sm"
                disabled={busy}
                onClick={() => void handleImportYaml()}
              >
                解析并导入
              </button>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
