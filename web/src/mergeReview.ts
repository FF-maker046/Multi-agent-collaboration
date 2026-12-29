import type { CollabDiffResponse, CollabRunItem } from "./types";

export function verificationState(run: CollabRunItem, diff?: CollabDiffResponse | null) {
  if (run.verify_exit_code == null) return "pending";
  if (run.verify_exit_code !== 0) return "failed";
  if (!run.verify_commit_sha || (diff?.run_id === run.id && diff.head_sha !== run.verify_commit_sha))
    return "stale";
  return "verified";
}

export function mergeBlockReason(run: CollabRunItem, diff: CollabDiffResponse | null): string {
  if (run.status !== "awaiting_merge") return "";
  if (run.verify_command?.trim() && verificationState(run, diff) !== "verified")
    return "当前提交没有有效的验收记录，请驳回返工并重新验收。";
  if (!diff || diff.run_id !== run.id || !diff.head_sha || !diff.base_sha)
    return "请先查看最新 Diff。";
  if (diff.dirty_status) return "隔离目录有未提交文件，请处理后重新查看 Diff。";
  return "";
}
