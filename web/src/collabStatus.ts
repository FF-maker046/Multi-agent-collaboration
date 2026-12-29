import type { CollabRunItem } from "./types";

// Archived runs retain their historical verification results.
export function needsAttention({ status }: Pick<CollabRunItem, "status">): boolean {
  return status === "planned" || status === "failed" || status === "awaiting_merge";
}
