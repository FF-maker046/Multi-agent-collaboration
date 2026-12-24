import {
  Activity,
  ChevronDown,
  ChevronRight,
  GitBranch,
  GitCommit,
  GitMerge,
  MessageSquarePlus,
  PanelRightOpen,
  Play,
  Square,
  Trash2,
  X,
} from "lucide-react";
import { useState } from "react";
import { mergeBlockReason } from "../mergeReview";
import { api } from "../api";
import type { CollabDiffResponse, CollabRunDetail } from "../types";

interface Props {
  detail: CollabRunDetail;
  onDetailChange: (detail: CollabRunDetail) => void;
  onInspect?: (runId: string, tab?: "diff" | "team") => void;
}

const ROLE_LABEL: Record<string, string> = {
  planner: "架构规划师",
  coder: "核心开发工程师",
  reviewer: "测试与审查员",
  integrator: "交付汇总员",
};

const RUN_STATUS_META: Record<string, { label: string; cls: string }> = {
  planned: { label: "待确认开跑", cls: "warn" },
  running: { label: "隔离分支执行中", cls: "accent" },
  awaiting_merge: { label: "待审阅合并", cls: "success" },
  merged: { label: "已合并到主分支", cls: "success" },
  discarded: { label: "已丢弃分支", cls: "" },
  failed: { label: "执行失败", cls: "danger" },
  cancelled: { label: "已中止", cls: "" },
};

const STEP_STATUS_META: Record<string, { label: string; cls: string }> = {
  pending: { label: "等待中", cls: "" },
  running: { label: "运行中", cls: "accent" },
  completed: { label: "已完成", cls: "success" },
  failed: { label: "失败", cls: "danger" },
  skipped: { label: "已跳过", cls: "" },
  cancelled: { label: "已中止", cls: "" },
};

export function CollabRunCard({ detail, onDetailChange, onInspect }: Props) {
  const { run, steps } = detail;
  const [busy, setBusy] = useState(false);
  const [actionErr, setActionErr] = useState("");
  const [showDiff, setShowDiff] = useState(false);
  const [diffData, setDiffData] = useState<CollabDiffResponse | null>(null);
  const [diffLoading, setDiffLoading] = useState(false);
  const [showFollowUp, setShowFollowUp] = useState(false);
  const [feedback, setFeedback] = useState("");
  const [expandedSteps, setExpandedSteps] = useState<Record<string, boolean>>({});

  const statusMeta = RUN_STATUS_META[run.status] ?? { label: run.status, cls: "" };
  const doneCount = steps.filter((s) => s.status === "completed").length;
  const progressPct = steps.length > 0 ? Math.round((doneCount / steps.length) * 100) : 0;

  const toggleStep = (stepId: string) => {
    setExpandedSteps((prev) => ({ ...prev, [stepId]: !prev[stepId] }));
  };

  const runAction = async (fn: () => Promise<CollabRunDetail>) => {
    setBusy(true);
    setActionErr("");
    try {
      const updated = await fn();
      onDetailChange(updated);
    } catch (err) {
      setActionErr(err instanceof Error ? err.message : "操作失败");
    } finally {
      setBusy(false);
    }
  };

  const handleToggleDiff = async () => {
    if (showDiff) {
      setShowDiff(false);
      return;
    }
    setShowDiff(true);
    setDiffData(null);
    setDiffLoading(true);
    setActionErr("");
    try {
      const res = await api.getCollabDiff(run.id);
      setDiffData(res);
    } catch (err) {
      setActionErr(err instanceof Error ? err.message : "读取 Diff 失败");
    } finally {
      setDiffLoading(false);
    }
  };

  const mergeBlock = run ? mergeBlockReason(run, showDiff ? diffData : null) : "";

  const handleMerge = async () => {
    if (!diffData || mergeBlock) return;
    setBusy(true);
    setActionErr("");
    try {
      await api.mergeCollabRun(run.id, diffData);
      const updated = await api.getCollabRun(run.id);
      onDetailChange(updated);
      setShowDiff(false);
    } catch (err) {
      setActionErr(err instanceof Error ? err.message : "合并失败");
    } finally {
      setBusy(false);
    }
  };

  const handleFollowUp = async () => {
    const text = feedback.trim();
    if (!text) return;
    setBusy(true);
    setActionErr("");
    try {
      const updated = await api.followupCollabRun(run.id, text, true);
      onDetailChange(updated);
      setFeedback("");
      setShowFollowUp(false);
      setDiffData(null);
    } catch (err) {
      setActionErr(err instanceof Error ? err.message : "追加修改失败");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="collab-card">
      <div className="collab-header">
        <div className="collab-title-row">
          <span className="collab-title">{run.title}</span>
          <span className={`pill ${statusMeta.cls}`}>{statusMeta.label}</span>
        </div>
        <div className="collab-meta">
          <span className="pill">
            {run.mode === "auto" ? "模式 A · 全自动隔离" : "模式 B · 先看计划"}
          </span>
          {run.worktree_branch && (
            <span className="pill accent" title={run.worktree_path}>
              <GitBranch size={11} /> {run.worktree_branch}
            </span>
          )}
          <span style={{ fontSize: 11, color: "var(--text-muted)" }}>
            进度 {doneCount}/{steps.length}
          </span>
        </div>
      </div>

      <div className="collab-progress-track">
        <div className="collab-progress-fill" style={{ width: `${progressPct}%` }} />
      </div>

      <div className="collab-steps">
        {steps.map((step) => {
          const sMeta = STEP_STATUS_META[step.status] ?? { label: step.status, cls: "" };
          const isOpen = !!expandedSteps[step.id];
          return (
            <div key={step.id} className={`collab-step ${step.status}`}>
              <button
                type="button"
                className="collab-step-head"
                onClick={() => toggleStep(step.id)}
              >
                <span className="collab-step-left">
                  {isOpen ? <ChevronDown size={13} /> : <ChevronRight size={13} />}
                  <span className="role-chip">{ROLE_LABEL[step.role] ?? step.role}</span>
                  <span className="collab-step-title">{step.title}</span>
                </span>
                <span className="collab-step-right">
                  {step.commit_sha && (
                    <span className="commit-chip">
                      <GitCommit size={11} /> {step.commit_sha.slice(0, 7)}
                    </span>
                  )}
                  <span className="sandbox-chip">{step.sandbox === "read-only" ? "只读" : "可写"}</span>
                  <span className={`pill ${sMeta.cls}`}>{sMeta.label}</span>
                </span>
              </button>

              {isOpen && (
                <div className="collab-step-body">
                  <div className="collab-step-prompt">
                    <strong>引擎：</strong>{step.engine} · <strong>指令：</strong>{step.prompt}
                  </div>
                  {step.output_summary && (
                    <div className="collab-step-summary">{step.output_summary}</div>
                  )}
                  {step.error && (
                    <div className="collab-step-error">错误：{step.error}</div>
                  )}
                </div>
              )}
            </div>
          );
        })}
      </div>

      {run.summary && (
        <div className={`collab-summary ${run.status === "merged" ? "success" : ""}`}>
          {run.summary}
        </div>
      )}
      {mergeBlock && !diffLoading && <small>{mergeBlock}</small>}
      {run.error && <div className="collab-step-error">{run.error}</div>}
      {actionErr && <div className="collab-step-error">{actionErr}</div>}

      {run.changed_files.length > 0 && (
        <div className="collab-files-bar">
          变更文件（{run.changed_files.length}）：
          {run.changed_files.slice(0, 6).map((f) => (
            <code key={f} className="file-chip">{f}</code>
          ))}
          {run.changed_files.length > 6 && (
            <span style={{ fontSize: 11, color: "var(--text-muted)" }}>
              等 {run.changed_files.length} 个文件
            </span>
          )}
        </div>
      )}

      <div className="collab-actions">
        {onInspect && (
          <>
            <button
              type="button"
              className="btn btn-sm"
              onClick={() => onInspect(run.id, "diff")}
            >
              <PanelRightOpen size={13} /> 右侧审阅 Diff
            </button>
            <button
              type="button"
              className="btn btn-sm"
              onClick={() => onInspect(run.id, "team")}
            >
              <Activity size={13} /> 团队消息流
            </button>
          </>
        )}
        {run.status === "planned" && (
          <>
            <button
              type="button"
              className="btn btn-primary btn-sm"
              disabled={busy}
              onClick={() => void runAction(() => api.startCollabRun(run.id))}
            >
              <Play size={13} /> 批准开跑
            </button>
            <button
              type="button"
              className="btn btn-danger btn-sm"
              disabled={busy}
              onClick={() => void runAction(() => api.cancelCollabRun(run.id))}
            >
              <X size={13} /> 取消计划
            </button>
          </>
        )}

        {run.status === "running" && (
          <button
            type="button"
            className="btn btn-danger btn-sm"
            disabled={busy}
            onClick={() => void runAction(() => api.cancelCollabRun(run.id))}
          >
            <Square size={13} /> 中止协作
          </button>
        )}

        {(run.status === "awaiting_merge" || run.status === "failed") && (
          <>
            {run.worktree_branch && (
              <button
                type="button"
                className="btn btn-sm"
                disabled={busy}
                onClick={() => void handleToggleDiff()}
              >
                <GitBranch size={13} /> {showDiff ? "收起 Diff" : "查看 Diff"}
              </button>
            )}
            <button
              type="button"
              className="btn btn-sm"
              disabled={busy}
              onClick={() => setShowFollowUp((v) => !v)}
            >
              <MessageSquarePlus size={13} /> 继续修改
            </button>
            {run.status === "awaiting_merge" && (
              <button
                type="button"
                className="btn btn-success btn-sm"
                disabled={busy || diffLoading || !!mergeBlock}
                onClick={() => void handleMerge()}
              >
                <GitMerge size={13} /> 一键合并到 {run.base_branch || "main"}
              </button>
            )}
            <button
              type="button"
              className="btn btn-danger btn-sm"
              disabled={busy}
              onClick={() => void runAction(() => api.discardCollabRun(run.id))}
            >
              <Trash2 size={13} /> 丢弃分支
            </button>
          </>
        )}
      </div>

      {showFollowUp && (
        <div className="collab-followup-box">
          <textarea
            className="textarea"
            rows={2}
            placeholder="输入追加修改意见，智能体会在同一隔离分支继续迭代并生成新检查点…"
            value={feedback}
            onChange={(e) => setFeedback(e.target.value)}
          />
          <div style={{ display: "flex", justifyContent: "flex-end", gap: 8 }}>
            <button type="button" className="btn btn-sm" onClick={() => setShowFollowUp(false)}>
              取消
            </button>
            <button
              type="button"
              className="btn btn-primary btn-sm"
              disabled={busy || !feedback.trim()}
              onClick={() => void handleFollowUp()}
            >
              提交并继续迭代
            </button>
          </div>
        </div>
      )}

      {showDiff && (
        <div className="diff-panel">
          {diffLoading ? (
            <div style={{ fontSize: 12, color: "var(--text-muted)" }}>正在读取 Git Diff…</div>
          ) : !diffData ? (
            <div style={{ fontSize: 12, color: "var(--text-muted)" }}>暂无 Diff 数据</div>
          ) : (
            <>
              {diffData.commits.length > 0 && (
                <div className="diff-commits">
                  {diffData.commits.map((c) => (
                    <div key={c.sha} className="diff-commit-line">
                      <code>{c.short_sha}</code>
                      <span>{c.message}</span>
                    </div>
                  ))}
                </div>
              )}
              {diffData.diff_stat && (
                <pre className="diff-stat">{diffData.diff_stat}</pre>
              )}
              {diffData.diff ? (
                <div className="diff-viewer">
                  {diffData.diff.split("\n").map((line, idx) => {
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
                  })}
                </div>
              ) : (
                <div style={{ fontSize: 12, color: "var(--text-muted)" }}>当前隔离分支暂无代码文本差异。</div>
              )}
            </>
          )}
        </div>
      )}
    </div>
  );
}
