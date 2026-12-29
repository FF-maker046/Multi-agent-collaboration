from __future__ import annotations

import asyncio
import json
import re
import sqlite3
import time
import uuid
from collections.abc import AsyncIterator
from datetime import datetime
from typing import Any

from app.config import PartnerSettings, load_settings
from app.db import db_session
from app.engines.registry import create_brain_engine, create_brain_engine_by_name
from app.orchestration.messages import parse_collaboration_plan
from app.orchestration.roles import get_role_profile
from app.schemas import (
    ChatMessage,
    ChatSendRequest,
    ChatSendResponse,
    CollabMode,
    CollabRunDetail,
    ConversationMemberCreate,
    ConversationMemberItem,
    ConversationSummary,
    MemoryCreateRequest,
    MemoryItem,
    TaskCreateRequest,
    TaskItem,
)
from app.services import agent_service, collab_service, context_builder, memory_service, task_service

_OPS_BLOCK_RE = re.compile(r"<partner_ops>\s*([\s\S]*?)\s*</partner_ops>", re.IGNORECASE)


def _now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _row_to_member(row: sqlite3.Row) -> ConversationMemberItem:
    return ConversationMemberItem(
        id=row["id"],
        conversation_id=row["conversation_id"],
        agent_key=row["agent_key"],
        display_name=row["display_name"],
        role=row["role"],
        engine=row["engine"],
        model=row["model"] or "",
        sandbox=row["sandbox"],
        system_prompt=row["system_prompt"] or "",
        sort_order=int(row["sort_order"]),
        created_at=row["created_at"],
    )


def default_group_members() -> list[ConversationMemberCreate]:
    """新建普通会话时的默认 3 人协作小组。"""
    return [
        ConversationMemberCreate(role="planner", display_name="架构规划师", sandbox="read-only"),
        ConversationMemberCreate(role="coder", display_name="核心开发工程师", sandbox="workspace-write"),
        ConversationMemberCreate(role="reviewer", display_name="测试与代码审查员", sandbox="read-only"),
    ]


def _normalize_member_inputs(
    members: list[ConversationMemberCreate] | None,
) -> list[dict[str, Any]]:
    raw_list = members if members else default_group_members()
    if len(raw_list) > 12:
        raw_list = raw_list[:12]

    # 统计每个角色出现次数，用于自动给重复角色编号（如 核心开发 #1 / #2）
    role_counts: dict[str, int] = {}
    for m in raw_list:
        role_key = (m.role or "coder").strip().lower()
        role_counts[role_key] = role_counts.get(role_key, 0) + 1

    role_seen: dict[str, int] = {}
    normalized: list[dict[str, Any]] = []
    for idx, m in enumerate(raw_list, start=1):
        role_key = (m.role or "coder").strip().lower()
        profile = get_role_profile(role_key)
        role_seen[role_key] = role_seen.get(role_key, 0) + 1

        display_name = (m.display_name or "").strip()
        if not display_name:
            if role_counts[role_key] > 1:
                display_name = f"{profile.display_name} #{role_seen[role_key]}"
            else:
                display_name = profile.display_name

        engine = m.engine if m.engine in ("default", "codex", "agy", "claude", "deepseek", "openai", "custom", "mock") else "default"
        sandbox = m.sandbox if m.sandbox in ("read-only", "workspace-write") else profile.default_sandbox
        agent_key = (m.agent_key or f"{profile.role}_{role_seen[role_key]}").strip()

        normalized.append(
            {
                "agent_key": agent_key,
                "display_name": display_name[:40],
                "role": profile.role,
                "engine": engine,
                "model": (m.model or "").strip(),
                "sandbox": sandbox,
                "system_prompt": (m.system_prompt or "").strip(),
                "sort_order": idx,
            }
        )
    return normalized


def _insert_members(
    conn: sqlite3.Connection,
    conversation_id: str,
    normalized_members: list[dict[str, Any]],
    now: str,
) -> None:
    for m in normalized_members:
        member_id = f"mem_{uuid.uuid4().hex[:10]}"
        conn.execute(
            """
            INSERT INTO conversation_members (
                id, conversation_id, agent_key, display_name, role,
                engine, model, sandbox, system_prompt, sort_order, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                member_id,
                conversation_id,
                m["agent_key"],
                m["display_name"],
                m["role"],
                m["engine"],
                m["model"],
                m["sandbox"],
                m["system_prompt"],
                m["sort_order"],
                now,
            ),
        )


def get_conversation_members(conversation_id: str) -> list[ConversationMemberItem]:
    with db_session() as conn:
        rows = conn.execute(
            "SELECT * FROM conversation_members WHERE conversation_id = ? ORDER BY sort_order ASC, rowid ASC",
            (conversation_id,),
        ).fetchall()
    return [_row_to_member(r) for r in rows]


def _row_to_conv(row: sqlite3.Row, members: list[ConversationMemberItem] | None = None) -> ConversationSummary:
    mem_list = members if members is not None else []
    return ConversationSummary(
        id=row["id"],
        title=row["title"],
        member_count=len(mem_list),
        members=mem_list,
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
        if not rows:
            return []
        conv_ids = [r["id"] for r in rows]
        placeholders = ",".join("?" for _ in conv_ids)
        mem_rows = conn.execute(
            f"""
            SELECT * FROM conversation_members
            WHERE conversation_id IN ({placeholders})
            ORDER BY sort_order ASC, rowid ASC
            """,
            conv_ids,
        ).fetchall()
    grouped: dict[str, list[ConversationMemberItem]] = {}
    for mr in mem_rows:
        item = _row_to_member(mr)
        grouped.setdefault(item.conversation_id, []).append(item)
    return [_row_to_conv(r, grouped.get(r["id"], [])) for r in rows]


def create_conversation(
    title: str = "新对话",
    members: list[ConversationMemberCreate] | None = None,
) -> ConversationSummary:
    conv_id = f"conv_{uuid.uuid4().hex[:10]}"
    now = _now_iso()
    clean_title = title.strip()[:40] or "新对话"
    normalized = _normalize_member_inputs(members)
    with db_session() as conn:
        conn.execute(
            "INSERT INTO conversations (id, title, created_at, updated_at) VALUES (?, ?, ?, ?)",
            (conv_id, clean_title, now, now),
        )
        _insert_members(conn, conv_id, normalized, now)
        row = conn.execute("SELECT * FROM conversations WHERE id = ?", (conv_id,)).fetchone()
        mem_rows = conn.execute(
            "SELECT * FROM conversation_members WHERE conversation_id = ? ORDER BY sort_order ASC, rowid ASC",
            (conv_id,),
        ).fetchall()
    assert row is not None
    return _row_to_conv(row, [_row_to_member(mr) for mr in mem_rows])


def set_conversation_members(
    conversation_id: str,
    members: list[ConversationMemberCreate],
    title: str | None = None,
    silent: bool = False,
) -> ConversationSummary:
    if not members:
        raise ValueError("群聊至少需要保留 1 个 Agent")
    existing = get_conversation(conversation_id)
    if not existing:
        raise KeyError("对话不存在")

    now = _now_iso()
    normalized = _normalize_member_inputs(members)
    with db_session() as conn:
        conn.execute("DELETE FROM conversation_members WHERE conversation_id = ?", (conversation_id,))
        _insert_members(conn, conversation_id, normalized, now)
        if title and title.strip():
            conn.execute(
                "UPDATE conversations SET title = ?, updated_at = ? WHERE id = ?",
                (title.strip()[:40], now, conversation_id),
            )
        else:
            conn.execute(
                "UPDATE conversations SET updated_at = ? WHERE id = ?",
                (now, conversation_id),
            )

    if not silent:
        names = "、".join(m["display_name"] for m in normalized)
        _save_message(
            conversation_id,
            "system",
            f"群成员已更新（共 {len(normalized)} 个 Agent）：{names}",
            meta={"event": "members_updated", "member_count": len(normalized)},
        )
    updated = get_conversation(conversation_id)
    assert updated is not None
    return updated


def rename_conversation(conversation_id: str, new_title: str) -> ConversationSummary:
    """修改群聊或私聊名称，并记录一条群名称变更系统提示。"""
    clean_title = new_title.strip()[:40]
    if not clean_title:
        raise ValueError("群名称不能为空")
    existing = get_conversation(conversation_id)
    if not existing:
        raise KeyError("对话不存在")
    now = _now_iso()
    with db_session() as conn:
        conn.execute(
            "UPDATE conversations SET title = ?, updated_at = ? WHERE id = ?",
            (clean_title, now, conversation_id),
        )
    if clean_title != existing.title:
        _save_message(
            conversation_id,
            "system",
            f"群聊名称已修改为「{clean_title}」",
            meta={"event": "renamed", "title": clean_title},
        )
    updated = get_conversation(conversation_id)
    assert updated is not None
    return updated


def get_conversation(conversation_id: str) -> ConversationSummary | None:
    with db_session() as conn:
        row = conn.execute("SELECT * FROM conversations WHERE id = ?", (conversation_id,)).fetchone()
        if not row:
            return None
        mem_rows = conn.execute(
            "SELECT * FROM conversation_members WHERE conversation_id = ? ORDER BY sort_order ASC, rowid ASC",
            (conversation_id,),
        ).fetchall()
    return _row_to_conv(row, [_row_to_member(mr) for mr in mem_rows])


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


def _extract_mentions(
    text: str,
    members: list[ConversationMemberItem],
) -> list[ConversationMemberItem]:
    if "@" not in text or not members:
        return []
    matched: list[ConversationMemberItem] = []
    lowered = text.lower()
    for m in members:
        name_token = f"@{m.display_name.lower()}"
        role_token = f"@{m.role.lower()}"
        key_token = f"@{m.agent_key.lower()}"
        if name_token in lowered or key_token in lowered or (
            re.search(rf"{re.escape(role_token)}(?![a-z0-9_])", lowered) is not None
        ):
            matched.append(m)
    return matched


_CASUAL_GREETING_RE = re.compile(
    r"^(你好|您好|哈喽|嗨|在吗|在不在|早上好|下午好|晚上好|早安|晚安|谢谢|多谢|感谢|好的|收到|测试|测一下|hi|hello|hey|ok|thanks|test)[呀啊呢吗嘛哈吧哦啦!！。.?？~～]*$",
    re.IGNORECASE,
)


def _is_casual_greeting(text: str) -> bool:
    """识别纯短问候，避免在简单寒暄时附带冗长的协作调度 JSON 协议。"""
    cleaned = re.sub(r"\s+", "", (text or "").strip())
    if not cleaned or len(cleaned) > 16:
        return False
    return _CASUAL_GREETING_RE.match(cleaned) is not None


def _resolve_target_members(
    group_members: list[ConversationMemberItem],
    mentioned_members: list[ConversationMemberItem],
) -> list[ConversationMemberItem]:
    has_concrete_agents = any(
        m.engine != "default" or m.role.startswith("cag_") for m in group_members
    )
    if mentioned_members:
        return list(mentioned_members)
    if len(group_members) == 1:
        return [group_members[0]]
    if has_concrete_agents:
        return list(group_members)
    return []


async def _invoke_single_member(
    member: ConversationMemberItem | None,
    user_text: str,
    recent_before: list[ChatMessage],
    settings: PartnerSettings,
    group_members: list[ConversationMemberItem],
    mentioned_members: list[ConversationMemberItem],
    allow_ops: bool,
    isolate_error: bool,
    relay_context: list[tuple[str, str]] | None = None,
) -> tuple[ConversationMemberItem | None, str, str, str, dict[str, Any], bool, int, str]:
    prompt = context_builder.build_chat_prompt(
        user_message=user_text,
        recent_messages=recent_before,
        settings=settings,
        group_members=group_members,
        mentioned_members=mentioned_members,
        active_member=member,
        allow_ops=allow_ops,
        relay_context=relay_context,
    )
    reply_to_sender = relay_context[-1][0] if relay_context else ""
    resolved_brain = agent_service.resolve_member_brain(member, settings) if member is not None else None
    if resolved_brain is not None:
        engine, model, _ = resolved_brain
        if member is not None and member.model.strip():
            model = member.model.strip()
    else:
        engine, model = create_brain_engine(settings)
        if member is not None and member.model.strip():
            model = member.model.strip()

    t0 = time.perf_counter()
    try:
        result = await engine.generate(prompt=prompt, model=model)
        duration_ms = int((time.perf_counter() - t0) * 1000)
        clean_reply, ops = _extract_ops(result.text)
        if not clean_reply:
            clean_reply = result.text.strip()
        return member, clean_reply, result.engine, result.model or model, ops if allow_ops else {}, False, duration_ms, reply_to_sender
    except Exception as exc:
        duration_ms = int((time.perf_counter() - t0) * 1000)
        if isolate_error:
            label = member.display_name if member else engine.name
            return member, f"[{label} 暂无法回复] {exc}", engine.name, model, {}, True, duration_ms, reply_to_sender
        raise


async def _process_ops(
    ops: dict[str, Any],
    conv: ConversationSummary,
    user_msg: ChatMessage,
    req: ChatSendRequest,
    settings: PartnerSettings,
    group_members: list[ConversationMemberItem],
    mentioned_members: list[ConversationMemberItem],
) -> tuple[list[MemoryItem], TaskItem | None, CollabRunDetail | None]:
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

    collab_run: CollabRunDetail | None = None
    raw_collab = ops.get("collaboration_plan")
    if isinstance(raw_collab, dict):
        target_workdir = (req.workdir or settings.default_workdir).strip()
        plan_spec = parse_collaboration_plan(
            raw_collab,
            default_workdir=target_workdir,
            default_engine=settings.default_task_engine,
        )
        if plan_spec is not None:
            if req.workdir and req.workdir.strip():
                plan_spec.repo_dir = req.workdir.strip()
            pool = list(mentioned_members) if mentioned_members else list(group_members)
            if pool:
                for step in plan_spec.steps:
                    matched_member = next((m for m in pool if m.display_name == step.title), None)
                    if matched_member is None:
                        matched_member = next((m for m in pool if m.role == step.role), None)
                    if matched_member is not None:
                        if matched_member.sandbox == "read-only" and step.sandbox == "workspace-write":
                            raise ValueError(f"「{matched_member.display_name}」是只读成员，无法执行可写步骤「{step.title}」。")
                        if matched_member.engine != "default":
                            step.engine = matched_member.engine  # type: ignore[assignment]
                        if matched_member.model:
                            step.model = matched_member.model
            collab_mode: CollabMode = req.collab_mode or settings.default_collab_mode
            collab_run = await collab_service.create_collab_run_from_plan(
                plan_spec,
                mode=collab_mode,
                conversation_id=conv.id,
            )

    suggested_task: TaskItem | None = None
    raw_task = ops.get("suggested_task")
    if collab_run is None and isinstance(raw_task, dict):
        t_prompt = str(raw_task.get("prompt", "")).strip()
        t_title = str(raw_task.get("title", "")).strip()
        if t_prompt and t_title:
            t_engine = str(raw_task.get("engine") or settings.default_task_engine)
            if t_engine not in ("codex", "agy", "claude", "deepseek", "openai", "custom", "mock"):
                t_engine = settings.default_task_engine
            t_sandbox = str(raw_task.get("sandbox") or "workspace-write")
            if t_sandbox not in ("read-only", "workspace-write"):
                t_sandbox = "workspace-write"
            t_workdir = str(req.workdir or raw_task.get("workdir") or settings.default_workdir).strip()
            suggested_task = await task_service.create_task(
                TaskCreateRequest(
                    title=t_title[:200],
                    engine=t_engine,  # type: ignore[arg-type]
                    workdir=t_workdir,
                    prompt=t_prompt,
                    sandbox=t_sandbox,  # type: ignore[arg-type]
                    conversation_id=conv.id,
                )
            )
    return created_memories, suggested_task, collab_run


def _build_assistant_meta(
    member: ConversationMemberItem | None,
    engine_name: str,
    model_used: str,
    is_err: bool,
    created_memories: list[MemoryItem],
    suggested_task: TaskItem | None,
    collab_run: CollabRunDetail | None,
    duration_ms: int = 0,
    reply_mode: str = "parallel",
    reply_to_sender: str = "",
) -> dict[str, Any]:
    meta: dict[str, Any] = {
        "engine": engine_name,
        "model": model_used,
        "is_error": is_err,
        "duration_ms": duration_ms,
        "reply_mode": reply_mode,
        "created_memories": [m.model_dump() for m in created_memories],
        "suggested_task_id": suggested_task.id if suggested_task else None,
        "collab_run_id": collab_run.run.id if collab_run else None,
    }
    if reply_to_sender:
        meta["reply_to_sender"] = reply_to_sender
    if member is not None:
        meta["sender_name"] = member.display_name
        meta["sender_role"] = member.role
        meta["sender_key"] = member.agent_key
        meta["sender_icon"] = member.engine if member.engine != "default" else member.role
    return meta


async def send_chat(req: ChatSendRequest) -> ChatSendResponse:
    settings = load_settings()
    user_text = req.message.strip()

    conv = get_conversation(req.conversation_id) if req.conversation_id else None
    if conv is None:
        conv = create_conversation(title=user_text[:24], members=req.members)

    group_members = conv.members
    if not group_members:
        conv = set_conversation_members(conv.id, default_group_members())
        group_members = conv.members

    mentioned_members = _extract_mentions(user_text, group_members)
    recent_before = get_messages(conv.id, limit=20)
    user_msg = _save_message(conv.id, "user", user_text)
    target_members = _resolve_target_members(group_members, mentioned_members)
    is_greeting = _is_casual_greeting(user_text)
    reply_mode = req.reply_mode if req.reply_mode in ("parallel", "relay") else "parallel"

    if target_members:
        isolate_errors = len(target_members) > 1
        if reply_mode == "relay" and len(target_members) > 1:
            outcomes = []
            relay_history: list[tuple[str, str]] = []
            for idx, member in enumerate(target_members):
                out = await _invoke_single_member(
                    member=member,
                    user_text=user_text,
                    recent_before=recent_before,
                    settings=settings,
                    group_members=group_members,
                    mentioned_members=mentioned_members,
                    allow_ops=(idx == 0 and not is_greeting),
                    isolate_error=isolate_errors,
                    relay_context=list(relay_history) if relay_history else None,
                )
                outcomes.append(out)
                if not out[5] and out[1].strip():
                    relay_history.append((member.display_name, out[1][:1000]))
        else:
            outcomes = list(
                await asyncio.gather(
                    *[
                        _invoke_single_member(
                            member=member,
                            user_text=user_text,
                            recent_before=recent_before,
                            settings=settings,
                            group_members=group_members,
                            mentioned_members=mentioned_members,
                            allow_ops=(idx == 0 and not is_greeting),
                            isolate_error=isolate_errors,
                        )
                        for idx, member in enumerate(target_members)
                    ]
                )
            )
    else:
        outcomes = [
            await _invoke_single_member(
                member=None,
                user_text=user_text,
                recent_before=recent_before,
                settings=settings,
                group_members=group_members,
                mentioned_members=mentioned_members,
                allow_ops=(not is_greeting),
                isolate_error=False,
            )
        ]

    ops: dict[str, Any] = {}
    ops_owner_idx = 0
    for i, item in enumerate(outcomes):
        item_ops, is_err = item[4], item[5]
        if not is_err and item_ops:
            ops = item_ops
            ops_owner_idx = i
            break

    created_memories, suggested_task, collab_run = await _process_ops(
        ops, conv, user_msg, req, settings, group_members, mentioned_members
    )

    saved_messages: list[ChatMessage] = []
    for i, (member, clean_reply, engine_name, model_used, _, is_err, duration_ms, reply_to_sender) in enumerate(outcomes):
        meta = _build_assistant_meta(
            member=member,
            engine_name=engine_name,
            model_used=model_used,
            is_err=is_err,
            created_memories=created_memories if i == ops_owner_idx else [],
            suggested_task=suggested_task if i == ops_owner_idx else None,
            collab_run=collab_run if i == ops_owner_idx else None,
            duration_ms=duration_ms,
            reply_mode=reply_mode,
            reply_to_sender=reply_to_sender,
        )
        saved_messages.append(_save_message(conv.id, "assistant", clean_reply, meta=meta))

    updated_conv = get_conversation(conv.id) or conv
    return ChatSendResponse(
        conversation=updated_conv,
        user_message=user_msg,
        assistant_message=saved_messages[0],
        assistant_messages=saved_messages,
        created_memories=created_memories,
        suggested_task=suggested_task,
        collab_run=collab_run,
        engine_used=str(outcomes[0][2]),
        model_used=str(outcomes[0][3]),
    )


async def send_chat_stream(req: ChatSendRequest) -> AsyncIterator[dict[str, Any]]:
    """SSE 流式对话：先推送 user_saved，再按完成先后（或接力顺序）逐条推送 assistant_message。"""
    settings = load_settings()
    user_text = req.message.strip()

    conv = get_conversation(req.conversation_id) if req.conversation_id else None
    if conv is None:
        conv = create_conversation(title=user_text[:24], members=req.members)

    group_members = conv.members
    if not group_members:
        conv = set_conversation_members(conv.id, default_group_members())
        group_members = conv.members

    mentioned_members = _extract_mentions(user_text, group_members)
    recent_before = get_messages(conv.id, limit=20)
    user_msg = _save_message(conv.id, "user", user_text)
    target_members = _resolve_target_members(group_members, mentioned_members)
    is_greeting = _is_casual_greeting(user_text)
    reply_mode = req.reply_mode if req.reply_mode in ("parallel", "relay") else "parallel"

    pending_names = [m.display_name for m in target_members] if target_members else ["助手"]
    yield {
        "event": "user_saved",
        "conversation": conv.model_dump(),
        "user_message": user_msg.model_dump(),
        "pending_members": list(pending_names),
        "reply_mode": reply_mode,
    }

    ops_consumed = False
    if target_members:
        isolate_errors = len(target_members) > 1
        if reply_mode == "relay" and len(target_members) > 1:
            relay_history: list[tuple[str, str]] = []
            for idx, member in enumerate(target_members):
                try:
                    m_obj, clean_reply, engine_name, model_used, item_ops, is_err, duration_ms, reply_to_sender = (
                        await _invoke_single_member(
                            member=member,
                            user_text=user_text,
                            recent_before=recent_before,
                            settings=settings,
                            group_members=group_members,
                            mentioned_members=mentioned_members,
                            allow_ops=(idx == 0 and not is_greeting),
                            isolate_error=isolate_errors,
                            relay_context=list(relay_history) if relay_history else None,
                        )
                    )
                except Exception as exc:
                    yield {"event": "error", "detail": str(exc)}
                    return

                if not is_err and clean_reply.strip():
                    relay_history.append((member.display_name, clean_reply[:1000]))

                created_memories: list[MemoryItem] = []
                suggested_task: TaskItem | None = None
                collab_run: CollabRunDetail | None = None
                if not ops_consumed and not is_err and item_ops:
                    ops_consumed = True
                    created_memories, suggested_task, collab_run = await _process_ops(
                        item_ops, conv, user_msg, req, settings, group_members, mentioned_members
                    )

                meta = _build_assistant_meta(
                    member=m_obj,
                    engine_name=engine_name,
                    model_used=model_used,
                    is_err=is_err,
                    created_memories=created_memories,
                    suggested_task=suggested_task,
                    collab_run=collab_run,
                    duration_ms=duration_ms,
                    reply_mode=reply_mode,
                    reply_to_sender=reply_to_sender,
                )
                saved_msg = _save_message(conv.id, "assistant", clean_reply, meta=meta)
                if member.display_name in pending_names:
                    pending_names.remove(member.display_name)
                yield {
                    "event": "assistant_message",
                    "message": saved_msg.model_dump(),
                    "pending_members": list(pending_names),
                    "created_memories": [m.model_dump() for m in created_memories],
                    "suggested_task": suggested_task.model_dump() if suggested_task else None,
                    "collab_run": collab_run.model_dump() if collab_run else None,
                }
        else:
            tasks = [
                asyncio.create_task(
                    _invoke_single_member(
                        member=member,
                        user_text=user_text,
                        recent_before=recent_before,
                        settings=settings,
                        group_members=group_members,
                        mentioned_members=mentioned_members,
                        allow_ops=(idx == 0 and not is_greeting),
                        isolate_error=isolate_errors,
                    )
                )
                for idx, member in enumerate(target_members)
            ]
            try:
                for fut in asyncio.as_completed(tasks):
                    try:
                        m_obj, clean_reply, engine_name, model_used, item_ops, is_err, duration_ms, reply_to_sender = await fut
                    except Exception as exc:
                        yield {"event": "error", "detail": str(exc)}
                        return

                    created_memories = []
                    suggested_task = None
                    collab_run = None
                    if not ops_consumed and not is_err and item_ops:
                        ops_consumed = True
                        created_memories, suggested_task, collab_run = await _process_ops(
                            item_ops, conv, user_msg, req, settings, group_members, mentioned_members
                        )

                    meta = _build_assistant_meta(
                        member=m_obj,
                        engine_name=engine_name,
                        model_used=model_used,
                        is_err=is_err,
                        created_memories=created_memories,
                        suggested_task=suggested_task,
                        collab_run=collab_run,
                        duration_ms=duration_ms,
                        reply_mode=reply_mode,
                        reply_to_sender=reply_to_sender,
                    )
                    saved_msg = _save_message(conv.id, "assistant", clean_reply, meta=meta)
                    done_name = m_obj.display_name if m_obj else "助手"
                    if done_name in pending_names:
                        pending_names.remove(done_name)

                    yield {
                        "event": "assistant_message",
                        "message": saved_msg.model_dump(),
                        "pending_members": list(pending_names),
                        "created_memories": [m.model_dump() for m in created_memories],
                        "suggested_task": suggested_task.model_dump() if suggested_task else None,
                        "collab_run": collab_run.model_dump() if collab_run else None,
                    }
            finally:
                pending_tasks = [t for t in tasks if not t.done()]
                for t in pending_tasks:
                    t.cancel()
                if pending_tasks:
                    asyncio.ensure_future(asyncio.gather(*pending_tasks, return_exceptions=True))
    else:
        try:
            m_obj, clean_reply, engine_name, model_used, item_ops, is_err, duration_ms, reply_to_sender = await _invoke_single_member(
                member=None,
                user_text=user_text,
                recent_before=recent_before,
                settings=settings,
                group_members=group_members,
                mentioned_members=mentioned_members,
                allow_ops=(not is_greeting),
                isolate_error=False,
            )
        except Exception as exc:
            yield {"event": "error", "detail": str(exc)}
            return

        created_memories, suggested_task, collab_run = await _process_ops(
            item_ops, conv, user_msg, req, settings, group_members, mentioned_members
        )
        meta = _build_assistant_meta(
            member=m_obj,
            engine_name=engine_name,
            model_used=model_used,
            is_err=is_err,
            created_memories=created_memories,
            suggested_task=suggested_task,
            collab_run=collab_run,
            duration_ms=duration_ms,
            reply_mode=reply_mode,
            reply_to_sender=reply_to_sender,
        )
        saved_msg = _save_message(conv.id, "assistant", clean_reply, meta=meta)
        yield {
            "event": "assistant_message",
            "message": saved_msg.model_dump(),
            "pending_members": [],
            "created_memories": [m.model_dump() for m in created_memories],
            "suggested_task": suggested_task.model_dump() if suggested_task else None,
            "collab_run": collab_run.model_dump() if collab_run else None,
        }

    updated_conv = get_conversation(conv.id) or conv
    yield {"event": "done", "conversation": updated_conv.model_dump()}
