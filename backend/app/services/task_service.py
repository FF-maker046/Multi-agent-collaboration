from __future__ import annotations

import asyncio
import sqlite3
import uuid
from datetime import datetime
from typing import Any

from fastapi import WebSocket

from app.config import load_settings
from app.db import db_session
from app.engines.base import AgentRunner
from app.engines.registry import create_agent_runner, require_task_engine
from app.schemas import TaskCreateRequest, TaskEventItem, TaskItem

_active_runners: dict[str, AgentRunner] = {}
_background_tasks: dict[str, asyncio.Task[None]] = {}
_subscribers: dict[str, set[WebSocket]] = {}


def _now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _row_to_task(row: sqlite3.Row) -> TaskItem:
    return TaskItem(
        id=row["id"],
        title=row["title"],
        engine=row["engine"],
        workdir=row["workdir"],
        prompt=row["prompt"],
        sandbox=row["sandbox"],
        model=row["model"] or "",
        status=row["status"],
        conversation_id=row["conversation_id"],
        summary=row["summary"] or "",
        error=row["error"] or "",
        exit_code=row["exit_code"],
        created_at=row["created_at"],
        started_at=row["started_at"],
        finished_at=row["finished_at"],
    )


def _row_to_event(row: sqlite3.Row) -> TaskEventItem:
    return TaskEventItem(
        id=int(row["id"]),
        task_id=row["task_id"],
        event_type=row["event_type"],
        content=row["content"],
        raw_json=row["raw_json"] or "",
        created_at=row["created_at"],
    )


async def subscribe_ws(channel: str, ws: WebSocket) -> None:
    await ws.accept()
    _subscribers.setdefault(channel, set()).add(ws)


def unsubscribe_ws(channel: str, ws: WebSocket) -> None:
    peers = _subscribers.get(channel)
    if peers and ws in peers:
        peers.remove(ws)


async def _broadcast(task_id: str, payload: dict[str, Any]) -> None:
    targets = list(_subscribers.get(task_id, set())) + list(_subscribers.get("*", set()))
    for ws in targets:
        try:
            await ws.send_json(payload)
        except Exception:
            unsubscribe_ws(task_id, ws)
            unsubscribe_ws("*", ws)


def _append_event(task_id: str, event_type: str, content: str, raw_json: str = "") -> TaskEventItem:
    now = _now_iso()
    with db_session() as conn:
        cur = conn.execute(
            """
            INSERT INTO task_events (task_id, event_type, content, raw_json, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (task_id, event_type, content, raw_json, now),
        )
        row = conn.execute("SELECT * FROM task_events WHERE id = ?", (cur.lastrowid,)).fetchone()
    assert row is not None
    return _row_to_event(row)


def list_tasks(limit: int = 50, *, include_open: bool = False) -> list[TaskItem]:
    with db_session() as conn:
        rows = conn.execute(
            """SELECT * FROM tasks
               WHERE (? AND status IN ('pending_approval', 'running'))
                  OR id IN (SELECT id FROM tasks ORDER BY created_at DESC, rowid DESC LIMIT ?)
               ORDER BY created_at DESC, rowid DESC""",
            (include_open, limit),
        ).fetchall()
    return [_row_to_task(r) for r in rows]


def get_task(task_id: str) -> TaskItem | None:
    with db_session() as conn:
        row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
    return _row_to_task(row) if row else None


def get_task_events(task_id: str) -> list[TaskEventItem]:
    with db_session() as conn:
        rows = conn.execute(
            "SELECT * FROM task_events WHERE task_id = ? ORDER BY id ASC",
            (task_id,),
        ).fetchall()
    return [_row_to_event(r) for r in rows]


async def create_task(req: TaskCreateRequest) -> TaskItem:
    settings = load_settings()
    engine = req.engine or settings.default_task_engine
    require_task_engine(engine)
    workdir = (req.workdir or settings.default_workdir).strip()
    task_id = f"task_{uuid.uuid4().hex[:10]}"
    now = _now_iso()

    with db_session() as conn:
        conn.execute(
            """
            INSERT INTO tasks (
                id, title, engine, workdir, prompt, sandbox, model, status,
                conversation_id, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, 'pending_approval', ?, ?)
            """,
            (
                task_id,
                req.title.strip(),
                engine,
                workdir,
                req.prompt.strip(),
                req.sandbox,
                req.model.strip(),
                req.conversation_id,
                now,
            ),
        )
        row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
    _append_event(task_id, "status", f"任务已创建，等待人工批准 ({engine} @ {workdir})")
    assert row is not None
    task = _row_to_task(row)
    await _broadcast(task.id, {"kind": "status", "task_id": task.id, "task": task.model_dump()})
    return task


async def _execute_task(task_id: str) -> None:
    task = get_task(task_id)
    if not task or task.status != "running":
        _background_tasks.pop(task_id, None)
        return

    outputs: list[str] = []

    try:
        runner = create_agent_runner(task.engine)
        _active_runners[task_id] = runner
        async for ev in runner.run(
            prompt=task.prompt,
            workdir=task.workdir,
            sandbox=task.sandbox,
            model=task.model,
        ):
            saved_ev = _append_event(task_id, ev.event_type, ev.content, ev.raw_json)
            if ev.event_type == "output" and ev.content.strip():
                outputs.append(ev.content.strip())
            await _broadcast(
                task_id,
                {"kind": "event", "task_id": task_id, "event": saved_ev.model_dump()},
            )

        current = get_task(task_id)
        if current and current.status == "cancelled":
            return

        summary = outputs[-1][:1200] if outputs else "任务执行完成"
        finished_at = _now_iso()
        with db_session() as conn:
            conn.execute(
                """
                UPDATE tasks
                SET status = 'completed', summary = ?, exit_code = 0, finished_at = ?
                WHERE id = ?
                """,
                (summary, finished_at, task_id),
            )
        updated = get_task(task_id)
        await _broadcast(
            task_id,
            {"kind": "status", "task_id": task_id, "task": updated.model_dump() if updated else None},
        )
    except Exception as exc:
        current = get_task(task_id)
        if current and current.status == "cancelled":
            return
        err_msg = str(exc) or "执行过程中发生异常"
        err_ev = _append_event(task_id, "error", err_msg)
        finished_at = _now_iso()
        with db_session() as conn:
            conn.execute(
                """
                UPDATE tasks
                SET status = 'failed', error = ?, exit_code = 1, finished_at = ?
                WHERE id = ?
                """,
                (err_msg, finished_at, task_id),
            )
        updated = get_task(task_id)
        await _broadcast(
            task_id,
            {"kind": "event", "task_id": task_id, "event": err_ev.model_dump()},
        )
        await _broadcast(
            task_id,
            {"kind": "status", "task_id": task_id, "task": updated.model_dump() if updated else None},
        )
    finally:
        _active_runners.pop(task_id, None)
        _background_tasks.pop(task_id, None)


async def approve_task(task_id: str) -> TaskItem:
    task = get_task(task_id)
    if not task:
        raise KeyError("任务不存在")
    if task.status != "pending_approval":
        raise ValueError(f"当前状态 ({task.status}) 不允许批准执行")
    require_task_engine(task.engine)

    started_at = _now_iso()
    with db_session() as conn:
        conn.execute(
            "UPDATE tasks SET status = 'running', started_at = ? WHERE id = ?",
            (started_at, task_id),
        )
    ev = _append_event(task_id, "status", "用户已批准执行，准备调度本地引擎")
    updated = get_task(task_id)
    assert updated is not None
    await _broadcast(task_id, {"kind": "event", "task_id": task_id, "event": ev.model_dump()})
    await _broadcast(task_id, {"kind": "status", "task_id": task_id, "task": updated.model_dump()})

    bg = asyncio.create_task(_execute_task(task_id))
    _background_tasks[task_id] = bg
    return updated


async def reject_task(task_id: str) -> TaskItem:
    task = get_task(task_id)
    if not task:
        raise KeyError("任务不存在")
    if task.status != "pending_approval":
        raise ValueError(f"当前状态 ({task.status}) 无法拒绝")

    finished_at = _now_iso()
    with db_session() as conn:
        conn.execute(
            "UPDATE tasks SET status = 'rejected', finished_at = ? WHERE id = ?",
            (finished_at, task_id),
        )
    ev = _append_event(task_id, "status", "用户已拒绝执行该任务")
    updated = get_task(task_id)
    assert updated is not None
    await _broadcast(task_id, {"kind": "event", "task_id": task_id, "event": ev.model_dump()})
    await _broadcast(task_id, {"kind": "status", "task_id": task_id, "task": updated.model_dump()})
    return updated


async def cancel_task(task_id: str) -> TaskItem:
    task = get_task(task_id)
    if not task:
        raise KeyError("任务不存在")
    if task.status != "running":
        raise ValueError(f"只有运行中的任务可以中止 (当前: {task.status})")

    finished_at = _now_iso()
    with db_session() as conn:
        conn.execute(
            "UPDATE tasks SET status = 'cancelled', finished_at = ? WHERE id = ?",
            (finished_at, task_id),
        )
    runner = _active_runners.get(task_id)
    if runner is not None:
        await runner.cancel()

    ev = _append_event(task_id, "status", "任务已被用户手动中止")
    updated = get_task(task_id)
    assert updated is not None
    await _broadcast(task_id, {"kind": "event", "task_id": task_id, "event": ev.model_dump()})
    await _broadcast(task_id, {"kind": "status", "task_id": task_id, "task": updated.model_dump()})
    return updated


async def wait_for_task(task_id: str, timeout: float = 10.0) -> TaskItem | None:
    """Test helper: await background task completion if running."""
    bg = _background_tasks.get(task_id)
    if bg is not None:
        await asyncio.wait_for(bg, timeout=timeout)
    return get_task(task_id)
