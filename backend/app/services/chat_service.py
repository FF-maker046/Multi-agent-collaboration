from __future__ import annotations

import json
import re
import sqlite3
import uuid
from datetime import datetime
from typing import Any

from app.config import load_settings
from app.db import db_session
from app.engines.registry import create_brain_engine
from app.schemas import (
    ChatMessage,
    ChatSendRequest,
    ChatSendResponse,
    ConversationSummary,
    MemoryCreateRequest,
    MemoryItem,
    TaskCreateRequest,
    TaskItem,
)
from app.services import context_builder, memory_service, task_service

_OPS_BLOCK_RE = re.compile(r"<partner_ops>\s*([\s\S]*?)\s*</partner_ops>", re.IGNORECASE)


def _now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _row_to_conv(row: sqlite3.Row) -> ConversationSummary:
    return ConversationSummary(
        id=row["id"],
        title=row["title"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _row_to_message(row: sqlite3.Row) -> ChatMessage:
    try:
        meta = json.loads(row["meta_json"] or "{}")
        if not isinstance(meta, dict):
            meta = {}
    except json.JSONDecodeError:
        meta = {}
    return ChatMessage(
        id=row["id"],
        conversation_id=row["conversation_id"],
        role=row["role"],
        content=row["content"],
        meta=meta,
        created_at=row["created_at"],
    )


def list_conversations(limit: int = 50) -> list[ConversationSummary]:
    with db_session() as conn:
        rows = conn.execute(
            "SELECT * FROM conversations ORDER BY updated_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [_row_to_conv(r) for r in rows]


def create_conversation(title: str = "新对话") -> ConversationSummary:
    conv_id = f"conv_{uuid.uuid4().hex[:10]}"
    now = _now_iso()
    clean_title = title.strip()[:40] or "新对话"
    with db_session() as conn:
        conn.execute(
            "INSERT INTO conversations (id, title, created_at, updated_at) VALUES (?, ?, ?, ?)",
            (conv_id, clean_title, now, now),
        )
        row = conn.execute("SELECT * FROM conversations WHERE id = ?", (conv_id,)).fetchone()
    assert row is not None
    return _row_to_conv(row)


def get_conversation(conversation_id: str) -> ConversationSummary | None:
    with db_session() as conn:
        row = conn.execute("SELECT * FROM conversations WHERE id = ?", (conversation_id,)).fetchone()
    return _row_to_conv(row) if row else None


def delete_conversation(conversation_id: str) -> bool:
    with db_session() as conn:
        cur = conn.execute("DELETE FROM conversations WHERE id = ?", (conversation_id,))
        return cur.rowcount > 0


def get_messages(conversation_id: str, limit: int = 100) -> list[ChatMessage]:
    with db_session() as conn:
        rows = conn.execute(
            """
            SELECT * FROM messages
            WHERE conversation_id = ?
            ORDER BY created_at ASC, rowid ASC
            LIMIT ?
            """,
            (conversation_id, limit),
        ).fetchall()
    return [_row_to_message(r) for r in rows]


def _save_message(
    conversation_id: str,
    role: str,
    content: str,
    meta: dict[str, Any] | None = None,
) -> ChatMessage:
    msg_id = f"msg_{uuid.uuid4().hex[:12]}"
    now = _now_iso()
    meta_json = json.dumps(meta or {}, ensure_ascii=False)
    with db_session() as conn:
        conn.execute(
            """
            INSERT INTO messages (id, conversation_id, role, content, meta_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (msg_id, conversation_id, role, content, meta_json, now),
        )
        conn.execute(
            "UPDATE conversations SET updated_at = ? WHERE id = ?",
            (now, conversation_id),
        )
        row = conn.execute("SELECT * FROM messages WHERE id = ?", (msg_id,)).fetchone()
    assert row is not None
    return _row_to_message(row)


def _extract_ops(raw_text: str) -> tuple[str, dict[str, Any]]:
    match = _OPS_BLOCK_RE.search(raw_text)
    if not match:
        return raw_text.strip(), {}

    clean_text = _OPS_BLOCK_RE.sub("", raw_text).strip()
    json_str = match.group(1).strip()
    try:
        parsed = json.loads(json_str)
        if isinstance(parsed, dict):
            return clean_text, parsed
    except json.JSONDecodeError:
        pass
    return clean_text, {}


async def send_chat(req: ChatSendRequest) -> ChatSendResponse:
    settings = load_settings()
    user_text = req.message.strip()

    conv = get_conversation(req.conversation_id) if req.conversation_id else None
    if conv is None:
        conv = create_conversation(title=user_text[:24])

    recent_before = get_messages(conv.id, limit=20)
    user_msg = _save_message(conv.id, "user", user_text)

    prompt = context_builder.build_chat_prompt(
        user_message=user_text,
        recent_messages=recent_before,
        settings=settings,
    )
    engine, model = create_brain_engine(settings)
    result = await engine.generate(prompt=prompt, model=model)

    clean_reply, ops = _extract_ops(result.text)
    if not clean_reply:
        clean_reply = result.text.strip()

    created_memories: list[MemoryItem] = []
    raw_memories = ops.get("memories")
    if isinstance(raw_memories, list):
        for entry in raw_memories[:5]:
            if not isinstance(entry, dict):
                continue
            layer = str(entry.get("layer", "knowledge"))
            if layer not in ("profile", "active", "knowledge"):
                layer = "knowledge"
            title = str(entry.get("title", "")).strip()
            content = str(entry.get("content", "")).strip()
            if not title or not content:
                continue
            raw_tags = entry.get("tags")
            tags = [str(t) for t in raw_tags] if isinstance(raw_tags, list) else []
            try:
                importance = int(entry.get("importance", 3))
            except (TypeError, ValueError):
                importance = 3
            importance = max(1, min(5, importance))

            saved_mem = memory_service.upsert_extracted_memory(
                MemoryCreateRequest(
                    layer=layer,  # type: ignore[arg-type]
                    title=title[:200],
                    content=content,
                    tags=tags,
                    importance=importance,
                    source_conversation_id=conv.id,
                    source_message_id=user_msg.id,
                )
            )
            created_memories.append(saved_mem)

    suggested_task: TaskItem | None = None
    raw_task = ops.get("suggested_task")
    if isinstance(raw_task, dict):
        t_prompt = str(raw_task.get("prompt", "")).strip()
        t_title = str(raw_task.get("title", "")).strip()
        if t_prompt and t_title:
            t_engine = str(raw_task.get("engine") or settings.default_task_engine)
            if t_engine not in ("codex", "agy", "mock"):
                t_engine = settings.default_task_engine
            t_sandbox = str(raw_task.get("sandbox") or "workspace-write")
            if t_sandbox not in ("read-only", "workspace-write"):
                t_sandbox = "workspace-write"
            t_workdir = str(raw_task.get("workdir") or settings.default_workdir).strip()
            suggested_task = task_service.create_task(
                TaskCreateRequest(
                    title=t_title[:200],
                    engine=t_engine,  # type: ignore[arg-type]
                    workdir=t_workdir,
                    prompt=t_prompt,
                    sandbox=t_sandbox,  # type: ignore[arg-type]
                    conversation_id=conv.id,
                )
            )

    meta = {
        "engine": result.engine,
        "model": result.model,
        "created_memories": [m.model_dump() for m in created_memories],
        "suggested_task_id": suggested_task.id if suggested_task else None,
    }
    assistant_msg = _save_message(conv.id, "assistant", clean_reply, meta=meta)
    updated_conv = get_conversation(conv.id) or conv

    return ChatSendResponse(
        conversation=updated_conv,
        user_message=user_msg,
        assistant_message=assistant_msg,
        created_memories=created_memories,
        suggested_task=suggested_task,
        engine_used=result.engine,
        model_used=result.model,
    )
