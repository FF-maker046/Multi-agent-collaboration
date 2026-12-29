import { CheckCircle2, GitBranch, MessageSquare, Play, XCircle } from "lucide-react";
import { useState } from "react";
import { needsAttention } from "../collabStatus";
import { verificationState } from "../mergeReview";
import type { CollabRunItem } from "../types";

interface Props {
  runs: CollabRunItem[];
  activeRunId: string | null;
  onSelectRun: (runId: string) => void;
  onStartRun: (runId: string) => Promise<void>;
  onOpenChat: (conversationId: string | null) => void;
}

const COLUMNS: { key: string; title: string; statuses: string[]; dotClass: string }[] = [
  { key: "planned", title: "待确认开跑", statuses: ["planned"], dotClass: "planned" },
  { key: "running", title: "隔离分支执行中", statuses: ["running"], dotClass: "running" },
  { key: "review", title: "待排查 / 审阅", statuses: ["failed", "awaiting_merge"], dotClass: "awaiting_merge" },
  {
    key: "done",
    title: "已交付 / 归档",
    statuses: ["merged", "discarded", "cancelled"],
    dotClass: "merged",
  },
];

const INBOX_COLUMNS = [
  { key: "failed", title: "需排查", statuses: ["failed"], dotClass: "failed" },
  { key: "planned", title: "待批准", statuses: ["planned"], dotClass: "planned" },
  { key: "review", title: "待审阅合并", statuses: ["awaiting_merge"], dotClass: "awaiting_merge" },
];

const STATUS_BADGE: Record<string, { label: string; cls: string }> = {
  planned: { label: "待批准", cls: "warn" },
  running: { label: "执行中", cls: "accent" },
  awaiting_merge: { label: "待合并", cls: "success" },
  merged: { label: "已合并", cls: "success" },
  discarded: { label: "已丢弃", cls: "" },
  failed: { label: "失败", cls: "danger" },
  cancelled: { label: "已中止", cls: "" },
};

export function CollabKanban({
  runs,
  activeRunId,
  onSelectRun,
  onStartRun,
  onOpenChat,
}: Props) {
  const [filterMode, setFilterMode] = useState<"all" | "needs_review">("all");
  const [startError, setStartError] = useState("");

  const runningCount = runs.filter((r) => r.status === "running").length;
  const reviewCount = runs.filter((r) => r.status === "awaiting_merge").length;
  const mergedCount = runs.filter((r) => r.status === "merged").length;
  const inboxCount = runs.filter(needsAttention).length;
  const inbox = filterMode === "needs_review";
  const columns = inbox ? INBOX_COLUMNS : COLUMNS;

  return (
    <div className="panel-scroll">
      <div className="kanban-stats">
        <div className="stat-card">
          <span className="stat-label">看板任务</span>
          <span className="stat-value">{runs.length}</span>
        </div>
        <div className="stat-card">
          <span className="stat-label">隔离分支执行中</span>
          <span className="stat-value" style={{ color: runningCount > 0 ? "var(--info)" : "var(--text)" }}>{runningCount}</span>
        </div>
        <div className="stat-card">
          <span className="stat-label">待审阅合并</span>
          <span className="stat-value" style={{ color: reviewCount > 0 ? "var(--success)" : "var(--text)" }}>{reviewCount}</span>
        </div>
        <div className="stat-card">
          <span className="stat-label">已安全合并</span>
          <span className="stat-value">{mergedCount}</span>
        </div>
      </div>

      <div className="kanban-filter-bar">
        <div className="segmented">
          <button
            type="button"
            className={`mode-chip ${filterMode === "all" ? "active" : ""}`}
            onClick={() => setFilterMode("all")}
          >
            看板全部 ({runs.length})
          </button>
          <button
            type="button"
            className={`mode-chip ${filterMode === "needs_review" ? "active" : ""}`}
            onClick={() => setFilterMode("needs_review")}
          >
            待我处理 ({inboxCount})
          </button>
        </div>
      </div>

      {startError && <div role="alert" className="action-error">{startError}</div>}
      <div className={`kanban-board${inbox ? " kanban-inbox" : ""}`}>
        {columns.map((col) => {
          const items = runs.filter((r) => col.statuses.includes(r.status));
          return (
            <div key={col.key} className="kanban-col">
              <div className="kanban-col-head">
                <span style={{ display: "inline-flex", alignItems: "center", gap: 7 }}>
                  <span className={`status-dot ${col.dotClass}`} />
                  {col.title}
                </span>
                <span className="pill">{items.length}</span>
              </div>
              <div className="kanban-col-body">
                {items.length === 0 ? (
                  <div className="kanban-empty">暂无卡片</div>
                ) : (
                  items.map((r) => {
                    const badge = STATUS_BADGE[r.status] ?? { label: r.status, cls: "" };
                    const verification = verificationState(r);
                    return (
                      <div
                        key={r.id}
                        className={`kanban-card ${activeRunId === r.id ? "active" : ""}`}
                        onClick={() => onSelectRun(r.id)}
                      >
                        <div style={{ display: "flex", alignItems: "flex-start", justifyContent: "space-between", gap: 6 }}>
                          <span className="kanban-card-title">{r.title}</span>
                          <span className={`pill ${badge.cls}`}>{badge.label}</span>
                        </div>
                        <div className="kanban-card-goal">{r.goal}</div>
                        {r.status === "failed" && (
                          <div className="kanban-card-goal action-error" title={r.error || r.summary}>
                            {r.error || r.summary || "打开检视台查看失败步骤"}
                          </div>
                        )}
                        <div style={{ display: "flex", flexWrap: "wrap", gap: 5 }}>
                          <span className="sandbox-chip">
                            {r.mode === "auto" ? "模式 A" : "模式 B"}
                          </span>
                          {verification !== "pending" && (
                            <span className={`pill ${verification === "verified" ? "success" : "danger"}`} style={{ fontSize: 10, padding: "0 5px" }}>
                              {verification === "verified" ? <CheckCircle2 size={10} /> : <XCircle size={10} />}
                              {verification === "verified" ? `已验收 ${r.verify_commit_sha.slice(0, 7)}`
                                : verification === "stale" ? "需重新验收" : `exit ${r.verify_exit_code}`}
                            </span>
                          )}
                          {r.worktree_branch && (
                            <span className="commit-chip">
                              <GitBranch size={10} /> {r.worktree_branch.replace("agent-collab/", "")}
                            </span>
                          )}
                        </div>
                        <div className="kanban-card-foot">
                          <span>{r.changed_files.length} 个变更文件</span>
                          <div style={{ display: "flex", gap: 5 }}>
                            {r.status === "planned" && (
                              <button
                                type="button"
                                className="btn btn-primary btn-sm"
                                style={{ padding: "2px 7px", fontSize: 11 }}
                                onClick={(e) => {
                                  e.stopPropagation();
                                  setStartError("");
                                  void onStartRun(r.id).catch((err) =>
                                    setStartError(err instanceof Error ? err.message : "启动协作失败")
                                  );
                                }}
                              >
                                <Play size={10} /> 开跑
                              </button>
                            )}
                            {r.conversation_id && (
                              <button
                                type="button"
                                className="btn btn-sm"
                                style={{ padding: "2px 7px", fontSize: 11 }}
                                title="回到对应对话"
                                onClick={(e) => {
                                  e.stopPropagation();
                                  onOpenChat(r.conversation_id);
                                }}
                              >
                                <MessageSquare size={10} /> 对话
                              </button>
                            )}
                          </div>
                        </div>
                      </div>
                    );
                  })
                )}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
