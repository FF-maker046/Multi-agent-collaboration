import { CheckCircle2, GitBranch, MessageSquare, Play, XCircle } from "lucide-react";
import { useState } from "react";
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
  { key: "review", title: "待审阅合并", statuses: ["awaiting_merge"], dotClass: "awaiting_merge" },
  {
    key: "done",
    title: "已交付 / 归档",
    statuses: ["merged", "discarded", "failed", "cancelled"],
    dotClass: "merged",
  },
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

function needsReview(r: CollabRunItem): boolean {
  return (
    r.status === "awaiting_merge" ||
    r.status === "planned" ||
    (r.verify_exit_code !== null && r.verify_exit_code !== undefined && r.verify_exit_code !== 0)
  );
}

export function CollabKanban({
  runs,
  activeRunId,
  onSelectRun,
  onStartRun,
  onOpenChat,
}: Props) {
  const [filterMode, setFilterMode] = useState<"all" | "needs_review">("all");

  const runningCount = runs.filter((r) => r.status === "running").length;
  const reviewCount = runs.filter((r) => r.status === "awaiting_merge").length;
  const mergedCount = runs.filter((r) => r.status === "merged").length;
  const inboxCount = runs.filter(needsReview).length;

  const visibleRuns = filterMode === "needs_review" ? runs.filter(needsReview) : runs;

  return (
    <div className="panel-scroll">
      <div className="kanban-stats">
        <div className="stat-card">
          <span className="stat-label">协作运行总数</span>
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

      {/* 收件箱式「待我审阅」筛选条 */}
      <div className="kanban-filter-bar">
        <div className="segmented">
          <button
            type="button"
            className={`mode-chip ${filterMode === "all" ? "active" : ""}`}
            onClick={() => setFilterMode("all")}
          >
            全部运行 ({runs.length})
          </button>
          <button
            type="button"
            className={`mode-chip ${filterMode === "needs_review" ? "active" : ""}`}
            onClick={() => setFilterMode("needs_review")}
          >
            待我审阅 ({inboxCount})
          </button>
        </div>
      </div>

      <div className="kanban-board">
        {COLUMNS.map((col) => {
          const items = visibleRuns.filter((r) => col.statuses.includes(r.status));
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
                        <div style={{ display: "flex", flexWrap: "wrap", gap: 5 }}>
                          <span className="sandbox-chip">
                            {r.mode === "auto" ? "模式 A" : "模式 B"}
                          </span>
                          {r.verify_exit_code !== null && r.verify_exit_code !== undefined && (
                            <span className={`pill ${r.verify_exit_code === 0 ? "success" : "danger"}`} style={{ fontSize: 10, padding: "0 5px" }}>
                              {r.verify_exit_code === 0 ? <CheckCircle2 size={10} /> : <XCircle size={10} />}
                              {r.verify_exit_code === 0 ? "验收通过" : `exit ${r.verify_exit_code}`}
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
                                  void onStartRun(r.id);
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
