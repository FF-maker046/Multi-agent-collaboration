import { CheckCircle2, Circle, Edit3, FolderOpen, Pin, Plus, Search, Trash2 } from "lucide-react";
import { useState } from "react";
import type { MemoryItem, MemoryLayer } from "../types";

interface Props {
  memories: MemoryItem[];
  memoryDir: string;
  query: string;
  layerFilter: MemoryLayer | "all";
  onQueryChange: (q: string) => void;
  onLayerChange: (layer: MemoryLayer | "all") => void;
  onCreate: (payload: { layer: MemoryLayer; title: string; content: string; tags: string[] }) => Promise<void>;
  onUpdate: (id: string, payload: Partial<MemoryItem>) => Promise<void>;
  onDelete: (id: string) => Promise<void>;
}

const LAYER_LABELS: Record<MemoryLayer, string> = {
  profile: "长期画像",
  active: "活跃待办",
  knowledge: "知识碎片",
};

export function MemoryPanel({
  memories,
  memoryDir,
  query,
  layerFilter,
  onQueryChange,
  onLayerChange,
  onCreate,
  onUpdate,
  onDelete,
}: Props) {
  const [showAdd, setShowAdd] = useState(false);
  const [newLayer, setNewLayer] = useState<MemoryLayer>("active");
  const [newTitle, setNewTitle] = useState("");
  const [newContent, setNewContent] = useState("");
  const [newTags, setNewTags] = useState("");

  const [editingId, setEditingId] = useState<string | null>(null);
  const [editTitle, setEditTitle] = useState("");
  const [editContent, setEditContent] = useState("");

  const handleAdd = async () => {
    if (!newTitle.trim() || !newContent.trim()) return;
    await onCreate({
      layer: newLayer,
      title: newTitle.trim(),
      content: newContent.trim(),
      tags: newTags
        .split(/[,，\s]+/)
        .map((t) => t.trim())
        .filter(Boolean),
    });
    setNewTitle("");
    setNewContent("");
    setNewTags("");
    setShowAdd(false);
  };

  const startEdit = (m: MemoryItem) => {
    setEditingId(m.id);
    setEditTitle(m.title);
    setEditContent(m.content);
  };

  const saveEdit = async (id: string) => {
    if (!editTitle.trim() || !editContent.trim()) return;
    await onUpdate(id, { title: editTitle.trim(), content: editContent.trim() });
    setEditingId(null);
  };

  return (
    <div style={{ display: "flex", flexDirection: "column", height: "100%", minHeight: 0 }}>
      <div className="mem-header">
        <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 8 }}>
          <strong style={{ fontSize: 14 }}>白盒记忆库（{memories.length}）</strong>
          <button
            type="button"
            className="btn btn-sm"
            onClick={() => setShowAdd((v) => !v)}
          >
            <Plus size={13} /> {showAdd ? "收起" : "手动记录"}
          </button>
        </div>

        <div style={{ position: "relative" }}>
          <Search
            size={14}
            style={{ position: "absolute", left: 10, top: 10, color: "var(--text-muted)" }}
          />
          <input
            className="input"
            style={{ paddingLeft: 30 }}
            placeholder="搜索中文/英文记忆关键词..."
            value={query}
            onChange={(e) => onQueryChange(e.target.value)}
          />
        </div>

        <div className="seg-tabs">
          {(
            [
              ["all", "全部"],
              ["profile", "画像"],
              ["active", "待办"],
              ["knowledge", "碎片"],
            ] as const
          ).map(([key, label]) => (
            <button
              key={key}
              type="button"
              className={`seg-tab ${layerFilter === key ? "active" : ""}`}
              onClick={() => onLayerChange(key)}
            >
              {label}
            </button>
          ))}
        </div>

        {memoryDir && (
          <div
            style={{
              fontSize: 11,
              color: "var(--text-muted)",
              display: "flex",
              alignItems: "center",
              gap: 5,
              overflow: "hidden",
              textOverflow: "ellipsis",
              whiteSpace: "nowrap",
            }}
            title={memoryDir}
          >
            <FolderOpen size={12} /> Markdown 镜像: {memoryDir}
          </div>
        )}
      </div>

      <div className="mem-list">
        {showAdd && (
          <div className="card" style={{ padding: 12 }}>
            <div className="field">
              <label>记忆层级</label>
              <select
                className="select"
                value={newLayer}
                onChange={(e) => setNewLayer(e.target.value as MemoryLayer)}
              >
                <option value="profile">长期画像（每次对话必带）</option>
                <option value="active">活跃待办 / 进行中项目</option>
                <option value="knowledge">知识碎片（按需检索）</option>
              </select>
            </div>
            <div className="field">
              <label>标题</label>
              <input
                className="input"
                placeholder="简短概括"
                value={newTitle}
                onChange={(e) => setNewTitle(e.target.value)}
              />
            </div>
            <div className="field">
              <label>内容</label>
              <textarea
                className="textarea"
                rows={3}
                placeholder="具体内容..."
                value={newContent}
                onChange={(e) => setNewContent(e.target.value)}
              />
            </div>
            <div className="field">
              <label>标签（空格或逗号分隔）</label>
              <input
                className="input"
                placeholder="例如: 工作流 Android"
                value={newTags}
                onChange={(e) => setNewTags(e.target.value)}
              />
            </div>
            <button type="button" className="btn btn-primary btn-sm" onClick={() => void handleAdd()}>
              保存到白盒记忆
            </button>
          </div>
        )}

        {memories.length === 0 ? (
          <div style={{ textAlign: "center", color: "var(--text-muted)", padding: "28px 12px" }}>
            暂无符合条件的记忆。你可以在对话中直接让 Partner 记住偏好或待办，或点右上角手动添加。
          </div>
        ) : (
          memories.map((m) => (
            <div key={m.id} className="mem-card" style={{ opacity: m.status === "done" ? 0.68 : 1 }}>
              {editingId === m.id ? (
                <>
                  <input
                    className="input"
                    value={editTitle}
                    onChange={(e) => setEditTitle(e.target.value)}
                  />
                  <textarea
                    className="textarea"
                    rows={3}
                    value={editContent}
                    onChange={(e) => setEditContent(e.target.value)}
                  />
                  <div style={{ display: "flex", gap: 6 }}>
                    <button
                      type="button"
                      className="btn btn-primary btn-sm"
                      onClick={() => void saveEdit(m.id)}
                    >
                      保存
                    </button>
                    <button
                      type="button"
                      className="btn btn-sm"
                      onClick={() => setEditingId(null)}
                    >
                      取消
                    </button>
                  </div>
                </>
              ) : (
                <>
                  <div className="mem-card-top">
                    <div style={{ display: "flex", alignItems: "center", gap: 6, flex: 1 }}>
                      {m.layer === "active" && (
                        <button
                          type="button"
                          className="icon-btn-ghost"
                          title={m.status === "done" ? "标为进行中" : "标为已完成"}
                          onClick={() =>
                            void onUpdate(m.id, {
                              status: m.status === "done" ? "active" : "done",
                            })
                          }
                        >
                          {m.status === "done" ? (
                            <CheckCircle2 size={15} color="var(--success)" />
                          ) : (
                            <Circle size={15} />
                          )}
                        </button>
                      )}
                      <span
                        className="mem-card-title"
                        style={{
                          textDecoration: m.status === "done" ? "line-through" : "none",
                        }}
                      >
                        {m.title}
                      </span>
                    </div>
                    <span className="pill">{LAYER_LABELS[m.layer]}</span>
                  </div>

                  <div className="mem-card-body">{m.content}</div>

                  {m.tags.length > 0 && (
                    <div className="tag-row">
                      {m.tags.map((t) => (
                        <span key={t} className="tag-chip">
                          #{t}
                        </span>
                      ))}
                    </div>
                  )}

                  <div className="mem-card-foot">
                    <span>{m.updated_at.slice(0, 16).replace("T", " ")}</span>
                    <div style={{ display: "flex", gap: 4 }}>
                      <button
                        type="button"
                        className="icon-btn-ghost"
                        title={m.pinned ? "取消置顶" : "置顶"}
                        onClick={() => void onUpdate(m.id, { pinned: !m.pinned })}
                      >
                        <Pin size={13} color={m.pinned ? "var(--accent)" : undefined} />
                      </button>
                      <button
                        type="button"
                        className="icon-btn-ghost"
                        title="编辑"
                        onClick={() => startEdit(m)}
                      >
                        <Edit3 size={13} />
                      </button>
                      <button
                        type="button"
                        className="icon-btn-ghost"
                        title="删除"
                        onClick={() => void onDelete(m.id)}
                      >
                        <Trash2 size={13} />
                      </button>
                    </div>
                  </div>
                </>
              )}
            </div>
          ))
        )}
      </div>
    </div>
  );
}
