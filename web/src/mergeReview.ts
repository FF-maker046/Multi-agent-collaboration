import type { CollabDiffResponse, CollabRunItem } from "./types";

export function mergeBlockReason(run: CollabRunItem, diff: CollabDiffResponse | null): string {
  if (run.status !== "awaiting_merge") return "";
  if (run.verify_command?.trim() && (run.verify_exit_code !== 0 || !run.verify_commit_sha))
    return "当前版本尚未通过验收，请驳回返工。";
  if (!diff || diff.run_id !== run.id || !diff.head_sha || !diff.base_sha)
    return "请先查看最新 Diff。";
  if (diff.dirty_status) return "隔离目录有未提交文件，请处理后重新查看 Diff。";
  if (run.verify_command?.trim() && run.verify_commit_sha !== diff.head_sha)
    return "协作分支已变化，请重新验收。";
  return "";
}
