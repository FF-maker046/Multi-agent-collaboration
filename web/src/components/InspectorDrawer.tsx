import {
  Activity,
  Brain,
  CheckCircle2,
  CornerUpLeft,
  Download,
  GitBranch,
  GitCommit,
  GitMerge,
  MessageSquarePlus,
  Play,
  RefreshCw,
  Square,
  Trash2,
  X,
  XCircle,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { mergeBlockReason, verificationState } from "../mergeReview";
import { api } from "../api";
import type {
  CollabDiffResponse,
  CollabRunDetail,
  CollabRunItem,
  MemoryItem,
  MemoryLayer,
} from "../types";
import { AgentIcon } from "./AgentIcon";
import { MemoryPanel } from "./MemoryPanel";

export type InspectorTab = "diff" | "team" | "memory";

interface Props {
  activeTab: InspectorTab;
  onTabChange: (tab: InspectorTab) => void;
  runs: CollabRunItem[];
  activeDetail: CollabRunDetail | null;
  onSelectRun: (runId: string) => void;
  onDetailChange: (detail: CollabRunDetail) => void;
  memories: MemoryItem[];
  memoryDir: string;
  memQuery: string;
  memLayer: MemoryLayer | "all";
  onMemQueryChange: (q: string) => void;
  onMemLayerChange: (layer: MemoryLayer | "all") => void;
  onCreateMemory: (p: {
    layer: MemoryLayer;
    title: string;
    content: string;
    tags?: string[];
    pinned?: boolean;
    importance?: number;
  }) => Promise<void>;
  onUpdateMemory: (id: string, p: Partial<MemoryItem>) => Promise<void>;
  onDeleteMemory: (id: string) => Promise<void>;
}

const ROLE_LABEL: Record<string, string> = {
  coordinator: "协调中枢",
  planner: "架构规划师",
  coder: "核心开发",
  reviewer: "测试审查",
  integrator: "交付汇总",
  system: "系统引擎",
  user: "用户指令",
};

const RUN_STATUS_META: Record<string, { label: string; cls: string }> = {
  planned: { label: "待批准开跑", cls: "warn" },
  running: { label: "隔离执行中", cls: "accent" },
  awaiting_merge: { label: "待审阅合并", cls: "success" },
  merged: { label: "已合并交付", cls: "success" },
  discarded: { label: "已丢弃分支", cls: "" },
  failed: { label: "执行失败", cls: "danger" },
  cancelled: { label: "已中止", cls: "" },
};

const MSG_TYPE_LABEL: Record<string, string> = {
  plan: "计划",
  handoff: "交接",
  result: "结果",
  feedback: "反馈",
  system: "系统",
};

function sliceDiffByFile(diff: string, filePath: string | null): string {
  if (!filePath || !diff) return diff;
  const sections = diff.split(/(?=^diff --git )/m);
  const matched = sections.filter((sec) => {
    const firstLine = sec.split("\n", 1)[0] ?? "";
    return firstLine.includes(` b/${filePath}`) || sec.includes(`+++ b/${filePath}`);
  });
  return matched.join("\n").trim() || diff;
}

function renderDiffRows(diff: string) {
  return diff.split("\n").map((line, idx) => {
    let cls = "diff-row";
    if (line.startsWith("+++") || line.startsWith("---") || line.startsWith("diff --git") || line.startsWith("index ")) {
      cls += " meta";
    } else if (line.startsWith("@@")) {
      cls += " hunk";
    } else if (line.startsWith("+")) {
      cls += " add";
    } else if (line.startsWith("-")) {
      cls += " del";
    }
    return (
      <div key={idx} className={cls}>
        <span className="diff-ln">{idx + 1}</span>
        <span className="diff-text">{line || " "}</span>
      </div>
    );
  });
}

export function InspectorDrawer({
  activeTab,
  onTabChange,
  runs,
  activeDetail,
  onSelectRun,
  onDetailChange,
  memories,
  memoryDir,
  memQuery,
  memLayer,
  onMemQueryChange,
  onMemLayerChange,
  onCreateMemory,
  onUpdateMemory,
  onDeleteMemory,
}: Props) {
  const [diffData, setDiffData] = useState<CollabDiffResponse | null>(null);
  const [diffLoading, setDiffLoading] = useState(false);
  const [selectedFile, setSelectedFile] = useState<string | null>(null);
  const [selectedStepId, setSelectedStepId] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [errorMsg, setErrorMsg] = useState("");
  const [feedback, setFeedback] = useState("");
  const [showFeedback, setShowFeedback] = useState(false);
  const [showSendBack, setShowSendBack] = useState(false);
  const [sendBackTarget, setSendBackTarget] = useState<number>(1);
  const [sendBackFeedback, setSendBackFeedback] = useState("");

  const run = activeDetail?.run ?? null;
  const verification = run ? verificationState(run, diffData) : "pending";

  useEffect(() => {
    setSelectedFile(null);
    setSelectedStepId(null);
    setShowSendBack(false);
    setShowFeedback(false);
    if (activeDetail && activeDetail.steps.length > 0) {
      setSendBackTarget(activeDetail.steps[0].step_order);
    }
  }, [run?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  const loadDiff = useCallback(async (runId: string) => {
    setDiffData(null);
    setDiffLoading(true);
    setErrorMsg("");
    try {
      const res = await api.getCollabDiff(runId);
      setDiffData(res);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "加载 Diff 失败");
    } finally {
      setDiffLoading(false);
    }
  }, []);

  useEffect(() => {
    if (activeTab === "diff" && run?.id && run.worktree_branch) {
      void loadDiff(run.id);
    } else {
      setDiffData(null);
    }
  }, [activeTab, run?.id, run?.status, run?.worktree_branch, loadDiff]);

  const filteredDiff = useMemo(
    () => (diffData?.diff ? sliceDiffByFile(diffData.diff, selectedFile) : ""),
    [diffData?.diff, selectedFile]
  );

  const filteredMessages = useMemo(() => {
    if (!activeDetail) return [];
    if (!selectedStepId) return activeDetail.messages;
    return activeDetail.messages.filter((m) => m.step_id === selectedStepId);
  }, [activeDetail, selectedStepId]);

  const handleAction = async (fn: () => Promise<CollabRunDetail>) => {
    setBusy(true);
    setErrorMsg("");
    try {
      const updated = await fn();
      onDetailChange(updated);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "操作失败");
    } finally {
      setBusy(false);
    }
  };

  const mergeBlock = run ? mergeBlockReason(run, diffData) : "";

  const handleMerge = async () => {
    if (!diffData || mergeBlock) return;
    if (!run) return;
    setBusy(true);
    setErrorMsg("");
    try {
      await api.mergeCollabRun(run.id, diffData);
      const updated = await api.getCollabRun(run.id);
      onDetailChange(updated);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "合并失败");
    } finally {
      setBusy(false);
    }
  };

  const handleFollowUp = async () => {
    if (!run || !feedback.trim()) return;
    setBusy(true);
    setErrorMsg("");
    try {
      const updated = await api.followupCollabRun(run.id, feedback.trim(), true);
      onDetailChange(updated);
      setFeedback("");
      setShowFeedback(false);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "追加修改失败");
    } finally {
      setBusy(false);
    }
  };

  const handleSendBack = async () => {
    if (!run || !sendBackFeedback.trim()) return;
    setBusy(true);
    setErrorMsg("");
    try {
      const updated = await api.sendBackCollabRun(run.id, {
        target_step_order: sendBackTarget,
        feedback: sendBackFeedback.trim(),
        rerun_verify: true,
      });
      onDetailChange(updated);
      setSendBackFeedback("");
      setShowSendBack(false);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "驳回返工失败");
    } finally {
      setBusy(false);
    }
  };

  const handleExportReport = async () => {
    if (!run) return;
    try {
      const report = await api.getCollabReport(run.id);
      const blob = new Blob([report.markdown], { type: "text/markdown;charset=utf-8" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = report.filename;
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "导出报告失败");
    }
  };

  return (
    <aside className="inspector-drawer">
      <div className="inspector-tabs">
        <button
          type="button"
          className={`inspector-tab ${activeTab === "diff" ? "active" : ""}`}
          onClick={() => onTabChange("diff")}
        >
          <GitBranch size={13} /> Diff 审阅
        </button>
        <button
          type="button"
          className={`inspector-tab ${activeTab === "team" ? "active" : ""}`}
          onClick={() => onTabChange("team")}
        >
          <Activity size={13} /> 团队流
        </button>
        <button
          type="button"
          className={`inspector-tab ${activeTab === "memory" ? "active" : ""}`}
          onClick={() => onTabChange("memory")}
        >
          <Brain size={13} /> 白盒记忆
        </button>
      </div>

      <div className="inspector-body">
        {activeTab === "memory" && (
          <MemoryPanel
            memories={memories}
            memoryDir={memoryDir}
            query={memQuery}
            layerFilter={memLayer}
            onQueryChange={onMemQueryChange}
            onLayerChange={onMemLayerChange}
            onCreate={onCreateMemory}
            onUpdate={onUpdateMemory}
            onDelete={onDeleteMemory}
          />
        )}

        {activeTab === "diff" && (
          <div className="inspector-scroll">
            {!activeDetail || !run ? (
              <div className="inspector-empty">
                <div className="inspector-empty-icon">
                  <GitBranch size={20} />
                </div>
                <h4>隔离分支 Diff 审阅台</h4>
                <p>
                  发起多智能体协作或运行 SOP 模板后，所有改动都会在独立 Git Worktree 分支产出。支持硬性脚本验收、按文件筛选 Diff、驳回返工与一键合并。
                </p>
                {runs.length > 0 && (
                  <div style={{ width: "100%", display: "flex", flexDirection: "column", gap: 6, marginTop: 8 }}>
                    {runs.slice(0, 4).map((r) => (
                      <button
                        key={r.id}
                        type="button"
                        className="ws-item"
                        style={{ borderColor: "var(--border)", background: "var(--surface-2)" }}
                        onClick={() => onSelectRun(r.id)}
                      >
                        <div className="ws-item-top">
                          <span className={`status-dot ${r.status}`} />
                          <span className="ws-item-title">{r.title}</span>
                        </div>
                        <div className="ws-item-meta">
                          <span>{r.worktree_branch || "未创建分支"}</span>
                          <span>{r.changed_files.length} 文件</span>
                        </div>
                      </button>
                    ))}
                  </div>
                )}
              </div>
            ) : (
              <>
                <div className="inspector-meta-card">
                  <div className="inspector-meta-title">
                    <span style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                      {run.title}
                    </span>
                    <span className={`pill ${(RUN_STATUS_META[run.status] ?? {}).cls ?? ""}`}>
                      {(RUN_STATUS_META[run.status] ?? {}).label ?? run.status}
                    </span>
                  </div>
                  <div className="inspector-branch-line">
                    <GitBranch size={12} />
                    <span>{run.worktree_branch || "等待创建隔离分支"}</span>
                    {run.base_branch && <span>→ {run.base_branch}</span>}
                  </div>
                  {run.summary && (
                    <div style={{ fontSize: 12, color: "var(--text-muted)" }}>{run.summary}</div>
                  )}

                  {/* 硬性脚本验收门禁条 */}
                  {run.verify_command && (
                    <details
                      className={`verify-gate-bar ${
                        verification === "verified"
                          ? "ok"
                          : verification !== "pending"
                            ? "err"
                            : ""
                      }`}
                    >
                      <summary>
                        <span style={{ display: "inline-flex", alignItems: "center", gap: 6, minWidth: 0 }}>
                          {verification === "verified" ? (
                            <CheckCircle2 size={13} />
                          ) : verification !== "pending" ? (
                            <XCircle size={13} />
                          ) : (
                            <Activity size={13} />
                          )}
                          <code className="verify-cmd-inline">{run.verify_command}</code>
                        </span>
                        <span className="modal-mono-muted" style={{ flexShrink: 0 }}>
                          {verification === "pending" ? "待验收"
                            : verification === "stale" ? "需重新验收"
                            : `exit ${run.verify_exit_code} · ${((run.verify_duration_ms || 0) / 1000).toFixed(1)}s`}
                        </span>
                      </summary>
                      {run.verify_commit_sha && <div>验收提交　<code>{run.verify_commit_sha.slice(0, 12)}</code></div>}
                      {run.verify_output && (
                        <pre className="verify-output-pre">{run.verify_output}</pre>
                      )}
                    </details>
                  )}

                  <div className="collab-actions">
                    {run.status === "planned" && (
                      <>
                        <button
                          type="button"
                          className="btn btn-primary btn-sm"
                          disabled={busy}
                          onClick={() => void handleAction(() => api.startCollabRun(run.id))}
                        >
                          <Play size={12} /> 批准开跑
                        </button>
                        <button
                          type="button"
                          className="btn btn-danger btn-sm"
                          disabled={busy}
                          onClick={() => void handleAction(() => api.cancelCollabRun(run.id))}
                        >
                          <X size={12} /> 取消
                        </button>
                      </>
                    )}
                    {run.status === "running" && (
                      <button
                        type="button"
                        className="btn btn-danger btn-sm"
                        disabled={busy}
                        onClick={() => void handleAction(() => api.cancelCollabRun(run.id))}
                      >
                        <Square size={12} /> 中止
                      </button>
                    )}
                    {run.error && <div className="collab-step-error">{run.error}</div>}
                    {mergeBlock && !diffLoading && <small>{mergeBlock}</small>}
                    {(run.status === "awaiting_merge" || run.status === "failed") && (
                      <>
                        {run.worktree_branch && (
                          <button
                            type="button"
                            className="btn btn-sm"
                            disabled={diffLoading}
                            onClick={() => void loadDiff(run.id)}
                          >
                            <RefreshCw size={12} /> 刷新
                          </button>
                        )}
                        <button
                          type="button"
                          className="btn btn-sm"
                          disabled={busy}
                          onClick={() => {
                            setShowFeedback((v) => !v);
                            setShowSendBack(false);
                          }}
                        >
                          <MessageSquarePlus size={12} /> 追改
                        </button>
                        {activeDetail.steps.length > 0 && (
                          <button
                            type="button"
                            className="btn btn-sm"
                            disabled={busy}
                            onClick={() => {
                              setShowSendBack((v) => !v);
                              setShowFeedback(false);
                            }}
                          >
                            <CornerUpLeft size={12} /> 驳回返工
                          </button>
                        )}
                        {run.status === "awaiting_merge" && (
                          <button
                            type="button"
                            className="btn btn-success btn-sm"
                            disabled={busy || diffLoading || !!mergeBlock}
                            onClick={() => void handleMerge()}
                          >
                            <GitMerge size={12} /> 合并主分支
                          </button>
                        )}
                        <button
                          type="button"
                          className="btn btn-danger btn-sm"
                          disabled={busy}
                          onClick={() => void handleAction(() => api.discardCollabRun(run.id))}
                        >
                          <Trash2 size={12} /> 丢弃
                        </button>
                      </>
                    )}
                  </div>

                  {showFeedback && (
                    <div className="collab-followup-box">
                      <textarea
                        className="textarea"
                        rows={2}
                        placeholder="在原隔离分支追加修改意见…"
                        value={feedback}
                        onChange={(e) => setFeedback(e.target.value)}
                      />
                      <div style={{ display: "flex", justifyContent: "flex-end", gap: 6 }}>
                        <button type="button" className="btn btn-sm" onClick={() => setShowFeedback(false)}>
                          取消
                        </button>
                        <button
                          type="button"
                          className="btn btn-primary btn-sm"
                          disabled={busy || !feedback.trim()}
                          onClick={() => void handleFollowUp()}
                        >
                          继续迭代
                        </button>
                      </div>
                    </div>
                  )}

                  {showSendBack && (
                    <div className="collab-followup-box">
                      <div className="field">
                        <label>打回重跑起始步骤</label>
                        <select
                          className="select"
                          value={sendBackTarget}
                          onChange={(e) => setSendBackTarget(Number(e.target.value))}
                        >
                          {activeDetail.steps.map((s) => (
                            <option key={s.id} value={s.step_order}>
                              #{s.step_order} · {s.title} ({s.role})
                            </option>
                          ))}
                        </select>
                      </div>
                      <textarea
                        className="textarea"
                        rows={2}
                        placeholder="填写驳回原因与返工要求…"
                        value={sendBackFeedback}
                        onChange={(e) => setSendBackFeedback(e.target.value)}
                      />
                      <div style={{ display: "flex", justifyContent: "flex-end", gap: 6 }}>
                        <button type="button" className="btn btn-sm" onClick={() => setShowSendBack(false)}>
                          取消
                        </button>
                        <button
                          type="button"
                          className="btn btn-primary btn-sm"
                          disabled={busy || !sendBackFeedback.trim()}
                          onClick={() => void handleSendBack()}
                        >
                          打回重跑
                        </button>
                      </div>
                    </div>
                  )}
                </div>

                {errorMsg && <div className="collab-step-error">{errorMsg}</div>}

                {run.worktree_branch && (
                  <>
                    <div className="card" style={{ padding: 12 }}>
                      <div className="card-title" style={{ fontSize: 12.5 }}>
                        <span>检查点与变更文件</span>
                        <span className="pill">{diffData?.changed_files.length ?? run.changed_files.length} 个文件</span>
                      </div>
                      {diffLoading ? (
                        <div style={{ fontSize: 12, color: "var(--text-muted)" }}>正在读取 Git Diff…</div>
                      ) : (
                        <>
                          {diffData && diffData.commits.length > 0 && (
                            <div className="diff-commits">
                              {diffData.commits.map((c) => (
                                <div key={c.sha} className="diff-commit-line">
                                  <GitCommit size={12} />
                                  <code>{c.short_sha}</code>
                                  <span style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                                    {c.message}
                                  </span>
                                </div>
                              ))}
                            </div>
                          )}
                          {diffData && diffData.changed_files.length > 0 ? (
                            <div className="collab-files-bar">
                              <button
                                type="button"
                                className={`file-chip file-chip-btn ${selectedFile === null ? "active" : ""}`}
                                onClick={() => setSelectedFile(null)}
                              >
                                全部
                              </button>
                              {diffData.changed_files.map((f) => (
                                <button
                                  key={f.path}
                                  type="button"
                                  className={`file-chip file-chip-btn ${selectedFile === f.path ? "active" : ""}`}
                                  onClick={() => setSelectedFile((prev) => (prev === f.path ? null : f.path))}
                                >
                                  {f.status} {f.path}
                                </button>
                              ))}
                            </div>
                          ) : (
                            <div style={{ fontSize: 12, color: "var(--text-dim)" }}>暂无文件变更记录</div>
                          )}
                        </>
                      )}
                    </div>

                    {diffData?.diff_stat && !selectedFile && (
                      <pre className="diff-stat">{diffData.diff_stat}</pre>
                    )}

                    {filteredDiff ? (
                      <div className="diff-viewer">{renderDiffRows(filteredDiff)}</div>
                    ) : !diffLoading ? (
                      <div className="sidebar-empty">当前分支暂无可展示的文本 Diff。</div>
                    ) : null}
                  </>
                )}
              </>
            )}
          </div>
        )}

        {activeTab === "team" && (
          <div className="inspector-scroll">
            {!activeDetail ? (
              <div className="inspector-empty">
                <div className="inspector-empty-icon">
                  <Activity size={20} />
                </div>
                <h4>SOP 流水线与团队日志</h4>
                <p>选择任意一次协作运行，即可查看节点执行拓扑、单步耗时、交接消息时间线并一键导出 Markdown 实验报告。</p>
              </div>
            ) : (
              <>
                <div className="inspector-meta-card">
                  <div className="inspector-meta-title">
                    <span style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                      {activeDetail.run.title}
                    </span>
                    <button
                      type="button"
                      className="btn btn-sm"
                      style={{ flexShrink: 0 }}
                      onClick={() => void handleExportReport()}
                    >
                      <Download size={11} /> 导出报告
                    </button>
                  </div>
                  <div style={{ fontSize: 12, color: "var(--text-muted)" }}>{activeDetail.run.goal}</div>
                </div>

                {/* SOP 流水线节点图（Loop Graph） */}
                <div className="loop-graph">
                  {activeDetail.steps.map((s) => {
                    const active = selectedStepId === s.id;
                    return (
                      <button
                        key={s.id}
                        type="button"
                        className={`loop-node ${active ? "active" : ""}`}
                        onClick={() => setSelectedStepId((prev) => (prev === s.id ? null : s.id))}
                        title="点击筛选该节点的交接日志"
                      >
                        <div className="loop-node-top">
                          <span className={`status-dot ${s.status}`} />
                          <span className="loop-node-order">#{s.step_order} W{s.wave}</span>
                          <AgentIcon agent={s.engine} size={12} />
                          <span className="loop-node-title">{s.title}</span>
                          {s.duration_ms ? (
                            <span className="modal-mono-muted">{(s.duration_ms / 1000).toFixed(1)}s</span>
                          ) : null}
                        </div>
                        <div className="loop-node-meta">
                          <span>{s.engine}{s.model ? ` / ${s.model}` : ""}</span>
                          <span>{s.sandbox === "workspace-write" ? "RW" : "RO"}</span>
                        </div>
                      </button>
                    );
                  })}
                </div>

                {selectedStepId && (
                  <button
                    type="button"
                    className="btn btn-sm"
                    style={{ alignSelf: "flex-start" }}
                    onClick={() => setSelectedStepId(null)}
                  >
                    显示全部消息（当前仅看所选节点）
                  </button>
                )}

                <div className="timeline">
                  {filteredMessages.map((m) => (
                    <div key={m.id} className="timeline-item">
                      <div className="timeline-head">
                        <span className="role-chip">
                          {ROLE_LABEL[m.sender_role] ?? m.sender_role} → {ROLE_LABEL[m.receiver_role] ?? m.receiver_role}
                        </span>
                        <span className="pill">{MSG_TYPE_LABEL[m.msg_type] ?? m.msg_type}</span>
                      </div>
                      <div className="timeline-content">{m.content}</div>
                      <div style={{ fontSize: 10.5, color: "var(--text-dim)" }}>
                        {m.created_at.slice(11, 19)}
                      </div>
                    </div>
                  ))}
                </div>
              </>
            )}
          </div>
        )}
      </div>
    </aside>
  );
}
