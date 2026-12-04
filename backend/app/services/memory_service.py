from __future__ import annotations

import json
import re
import sqlite3
import uuid
from datetime import datetime
from pathlib import Path

from app.config import get_data_dir
from app.db import db_session
from app.schemas import MemoryCreateRequest, MemoryItem, MemoryLayer, MemoryStatus, MemoryUpdateRequest

_ASCII_WORD_RE = re.compile(r"[A-Za-z0-9_./:-]{2,}")
_CJK_RUN_RE = re.compile(r"[\u4e00-\u9fff]+")


def _now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _row_to_memory(row: sqlite3.Row) -> MemoryItem:
    try:
        tags = json.loads(row["tags_json"] or "[]")
        if not isinstance(tags, list):
            tags = []
    except json.JSONDecodeError:
        tags = []
    return MemoryItem(
        id=row["id"],
        layer=row["layer"],
        title=row["title"],
        content=row["content"],
        tags=[str(t) for t in tags],
        status=row["status"],
        pinned=bool(row["pinned"]),
        importance=int(row["importance"]),
        source_conversation_id=row["source_conversation_id"],
        source_message_id=row["source_message_id"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _extract_search_tokens(query: str) -> tuple[list[str], list[str]]:
    """Return (primary_terms, cjk_bigrams) for bilingual Chinese/English search."""
    q = query.strip().lower()
    if not q:
        return [], []

    primary: list[str] = []
    bigrams: list[str] = []

    for tok in _ASCII_WORD_RE.findall(q):
        if tok not in primary:
            primary.append(tok)

    for run in _CJK_RUN_RE.findall(q):
        if len(run) >= 2 and run not in primary:
            primary.append(run)
        if len(run) == 1:
            if run not in primary:
                primary.append(run)
        else:
            for idx in range(len(run) - 1):
                bg = run[idx : idx + 2]
                if bg not in bigrams:
                    bigrams.append(bg)

    return primary, bigrams


def _score_memory(item: MemoryItem, raw_query: str, primary: list[str], bigrams: list[str], fts_hits: set[str]) -> float:
    title_l = item.title.lower()
    content_l = item.content.lower()
    tags_l = " ".join(item.tags).lower()
    q_l = raw_query.strip().lower()

    score = 0.0
    if q_l:
        if q_l in title_l:
            score += 8.0
        if q_l in tags_l:
            score += 6.0
        if q_l in content_l:
            score += 4.5

    for term in primary:
        if term in title_l:
            score += 4.0
        if term in tags_l:
            score += 3.0
        if term in content_l:
            score += 2.0

    for bg in bigrams:
        if bg in title_l:
            score += 1.5
        if bg in tags_l:
            score += 1.2
        if bg in content_l:
            score += 0.8

    if item.id in fts_hits:
        score += 3.0

    if score <= 0.0:
        return 0.0

    if item.pinned:
        score += 2.0
    score += item.importance * 0.3
    return score


def _fts_candidate_ids(conn: sqlite3.Connection, primary: list[str]) -> set[str]:
    if not primary:
        return set()
    safe_terms = []
    for term in primary[:6]:
        cleaned = term.replace('"', "").strip()
        if cleaned:
            safe_terms.append(f'"{cleaned}"')
    if not safe_terms:
        return set()
    fts_query = " OR ".join(safe_terms)
    try:
        rows = conn.execute(
            """
            SELECT m.id
            FROM memories_fts f
            JOIN memories m ON m.rowid = f.rowid
            WHERE memories_fts MATCH ?
            LIMIT 40
            """,
            (fts_query,),
        ).fetchall()
        return {str(r["id"]) for r in rows}
    except sqlite3.OperationalError:
        return set()


def list_memories(
    layer: MemoryLayer | None = None,
    status: MemoryStatus | None = None,
    query: str | None = None,
    limit: int = 100,
) -> list[MemoryItem]:
    if query and query.strip():
        return search_relevant(query=query, layer=layer, status=status, limit=limit)

    clauses: list[str] = []
    params: list[object] = []
    if layer:
        clauses.append("layer = ?")
        params.append(layer)
    if status:
        clauses.append("status = ?")
        params.append(status)

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    sql = f"""
        SELECT * FROM memories
        {where_sql}
        ORDER BY pinned DESC, importance DESC, updated_at DESC
        LIMIT ?
    """
    params.append(limit)
    with db_session() as conn:
        rows = conn.execute(sql, params).fetchall()
    return [_row_to_memory(r) for r in rows]


def search_relevant(
    query: str,
    layer: MemoryLayer | None = None,
    status: MemoryStatus | None = "active",
    limit: int = 5,
) -> list[MemoryItem]:
    raw_query = query.strip()
    if not raw_query:
        return list_memories(layer=layer, status=status, limit=limit)

    primary, bigrams = _extract_search_tokens(raw_query)

    clauses: list[str] = []
    params: list[object] = []
    if layer:
        clauses.append("layer = ?")
        params.append(layer)
    if status:
        clauses.append("status = ?")
        params.append(status)
    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""

    with db_session() as conn:
        fts_hits = _fts_candidate_ids(conn, primary)
        rows = conn.execute(
            f"SELECT * FROM memories {where_sql} ORDER BY pinned DESC, updated_at DESC LIMIT 500",
            params,
        ).fetchall()

    scored: list[tuple[float, MemoryItem]] = []
    for row in rows:
        item = _row_to_memory(row)
        score = _score_memory(item, raw_query, primary, bigrams, fts_hits)
        if score > 0.0:
            scored.append((score, item))

    scored.sort(key=lambda pair: (pair[0], pair[1].updated_at), reverse=True)
    return [item for _, item in scored[:limit]]


def get_memory(memory_id: str) -> MemoryItem | None:
    with db_session() as conn:
        row = conn.execute("SELECT * FROM memories WHERE id = ?", (memory_id,)).fetchone()
    return _row_to_memory(row) if row else None


def create_memory(req: MemoryCreateRequest) -> MemoryItem:
    now = _now_iso()
    mem_id = f"mem_{uuid.uuid4().hex[:12]}"
    clean_tags = [t.strip() for t in req.tags if t.strip()]
    with db_session() as conn:
        conn.execute(
            """
            INSERT INTO memories (
                id, layer, title, content, tags_json, status, pinned, importance,
                source_conversation_id, source_message_id, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                mem_id,
                req.layer,
                req.title.strip(),
                req.content.strip(),
                json.dumps(clean_tags, ensure_ascii=False),
                req.status,
                1 if req.pinned else 0,
                req.importance,
                req.source_conversation_id,
                req.source_message_id,
                now,
                now,
            ),
        )
        row = conn.execute("SELECT * FROM memories WHERE id = ?", (mem_id,)).fetchone()
    sync_markdown()
    assert row is not None
    return _row_to_memory(row)


def upsert_extracted_memory(req: MemoryCreateRequest) -> MemoryItem:
    """Deduplicate extracted memories with identical title/content in the same layer."""
    title_norm = req.title.strip().lower()
    content_norm = req.content.strip().lower()
    with db_session() as conn:
        existing_rows = conn.execute(
            "SELECT * FROM memories WHERE layer = ? AND status = 'active'",
            (req.layer,),
        ).fetchall()
        for row in existing_rows:
            if row["title"].strip().lower() == title_norm or row["content"].strip().lower() == content_norm:
                now = _now_iso()
                existing_tags = json.loads(row["tags_json"] or "[]")
                merged_tags = list(dict.fromkeys([*existing_tags, *[t.strip() for t in req.tags if t.strip()]]))
                conn.execute(
                    """
                    UPDATE memories
                    SET content = ?, tags_json = ?, importance = MAX(importance, ?), updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        req.content.strip(),
                        json.dumps(merged_tags, ensure_ascii=False),
                        req.importance,
                        now,
                        row["id"],
                    ),
                )
                updated = conn.execute("SELECT * FROM memories WHERE id = ?", (row["id"],)).fetchone()
                sync_markdown()
                assert updated is not None
                return _row_to_memory(updated)
    return create_memory(req)


def update_memory(memory_id: str, req: MemoryUpdateRequest) -> MemoryItem | None:
    with db_session() as conn:
        row = conn.execute("SELECT * FROM memories WHERE id = ?", (memory_id,)).fetchone()
        if not row:
            return None

        layer = req.layer if req.layer is not None else row["layer"]
        title = req.title.strip() if req.title is not None else row["title"]
        content = req.content.strip() if req.content is not None else row["content"]
        tags_json = (
            json.dumps([t.strip() for t in req.tags if t.strip()], ensure_ascii=False)
            if req.tags is not None
            else row["tags_json"]
        )
        status = req.status if req.status is not None else row["status"]
        pinned = (1 if req.pinned else 0) if req.pinned is not None else row["pinned"]
        importance = req.importance if req.importance is not None else row["importance"]
        now = _now_iso()

        conn.execute(
            """
            UPDATE memories
            SET layer = ?, title = ?, content = ?, tags_json = ?, status = ?,
                pinned = ?, importance = ?, updated_at = ?
            WHERE id = ?
            """,
            (layer, title, content, tags_json, status, pinned, importance, now, memory_id),
        )
        updated = conn.execute("SELECT * FROM memories WHERE id = ?", (memory_id,)).fetchone()
    sync_markdown()
    return _row_to_memory(updated) if updated else None


def delete_memory(memory_id: str) -> bool:
    with db_session() as conn:
        cur = conn.execute("DELETE FROM memories WHERE id = ?", (memory_id,))
        deleted = cur.rowcount > 0
    if deleted:
        sync_markdown()
    return deleted


def _render_memory_section(items: list[MemoryItem]) -> str:
    if not items:
        return "_暂无记录_\n"
    lines: list[str] = []
    for item in items:
        pin_badge = " [置顶]" if item.pinned else ""
        tags_str = f" · 标签: {', '.join(item.tags)}" if item.tags else ""
        status_mark = "[x] " if item.layer == "active" and item.status in ("done", "archived") else (
            "[ ] " if item.layer == "active" else ""
        )
        lines.append(f"### {status_mark}{item.title}{pin_badge}")
        lines.append(f"- 更新时间: `{item.updated_at}` · 重要度: `{item.importance}/5`{tags_str}")
        lines.append("")
        lines.append(item.content)
        lines.append("")
    return "\n".join(lines)


def sync_markdown() -> Path:
    """Mirror white-box memory layers into human-readable Markdown files."""
    memory_dir = get_data_dir() / "memory"
    memory_dir.mkdir(parents=True, exist_ok=True)

    all_items = list_memories(limit=1000)
    profile_items = [m for m in all_items if m.layer == "profile" and m.status != "archived"]
    active_ongoing = [m for m in all_items if m.layer == "active" and m.status == "active"]
    active_done = [m for m in all_items if m.layer == "active" and m.status in ("done", "archived")]
    knowledge_items = [m for m in all_items if m.layer == "knowledge" and m.status != "archived"]

    profile_md = "# 长期画像与偏好 (Profile)\n\n> 此文件由 Partner 白盒记忆库自动镜像，也可在界面随时编辑。\n\n"
    profile_md += _render_memory_section(profile_items)
    (memory_dir / "profile.md").write_text(profile_md, encoding="utf-8")

    active_md = "# 活跃项目与待办 (Active)\n\n## 进行中\n\n"
    active_md += _render_memory_section(active_ongoing)
    active_md += "\n## 已完成 / 已归档\n\n"
    active_md += _render_memory_section(active_done)
    (memory_dir / "active_tasks.md").write_text(active_md, encoding="utf-8")

    knowledge_md = "# 知识与碎片 (Knowledge)\n\n> 平时静默收纳，对话相关时按需检索引用。\n\n"
    knowledge_md += _render_memory_section(knowledge_items)
    (memory_dir / "knowledge.md").write_text(knowledge_md, encoding="utf-8")

    return memory_dir
