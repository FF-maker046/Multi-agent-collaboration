"""多智能体协作业务服务。

串联编排内核（orchestration）、Git Worktree 隔离分支引擎（worktree_service）、
SQLite 状态持久化与 WebSocket 实时事件流，支撑：
- 模式 A（auto）：自动创建隔离分支并跑完全部步骤，进入待合并审阅态；
- 模式 B（plan_first）：先保存分工计划，等待用户点击批准开跑；
- 原分支追加反馈（followup）：不丢弃上下文，在同一 Worktree 上继续迭代；
- 一键安全合并 / 丢弃清理 / 中止运行。
"""

from __future__ import annotations

import asyncio
import json
import os
import signal
import sqlite3
import time
import uuid
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, AsyncIterator

from fastapi import WebSocket

from app.config import get_lan_ips, load_settings
from app.db import db_session
from app.engines.base import AgentRunner, terminate_process_tree
from app.engines.registry import create_agent_runner, require_task_engine
from app.orchestration.messages import CollabPlanSpec
from app.orchestration.roles import build_step_prompt, get_role_profile
from app.orchestration.team import CollabTeamOrchestrator, validate_plan
from app.schemas import (
    CollabChangedFile,
    CollabCommitItem,
    CollabDiffResponse,
    CollabFollowUpRequest,
    CollabMergeRequest,
    CollabMergeResult,
    CollabMessageItem,
    CollabMode,
    CollabReportResponse,
    CollabRunCreateRequest,
    CollabRunDetail,
    CollabRunItem,
    CollabSendBackRequest,
    CollabStepItem,
    TaskEngineName,
)
from app.services import notify_service, worktree_service

_active_run_tasks: dict[str, asyncio.Task[None]] = {}
_active_run_runners: dict[str, dict[str, AgentRunner]] = {}
_active_verifications: dict[str, asyncio.subprocess.Process] = {}
_cancelled_runs: set[str] = set()
_collab_subscribers: dict[str, set[WebSocket]] = {}

_slot_condition: asyncio.Condition | None = None
_running_slots: int = 0


def _get_slot_condition() -> asyncio.Condition:
    global _slot_condition
    if _slot_condition is None:
        _slot_condition = asyncio.Condition()
    return _slot_condition


@asynccontextmanager
async def _acquire_agent_slot(run_id: str) -> AsyncIterator[bool]:
    """动态并发护栏：按设置中的 max_concurrent_agents 限制同时执行的 CLI 子进程数。"""
    global _running_slots
    cond = _get_slot_condition()
    async with cond:
        while run_id not in _cancelled_runs and _running_slots >= max(1, int(load_settings().max_concurrent_agents or 3)):
            await cond.wait()
        acquired = run_id not in _cancelled_runs
        if acquired:
            _running_slots += 1
    try:
        yield acquired
    finally:
        if acquired:
            async with cond:
                _running_slots -= 1
                cond.notify_all()


async def _stop_verification(proc: asyncio.subprocess.Process) -> None:
    # Only POSIX verification commands are started in a dedicated process group.
    try:
        if os.name == "nt":
            await terminate_process_tree(proc)
        else:
            os.killpg(proc.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass


async def _run_verify_command(
    workdir: str,
    command: str,
    timeout_sec: int = 180,
    *,
    run_id: str,
) -> tuple[int, int, str]:
    """在隔离 Worktree 内真实执行硬性脚本验收命令，返回 (exit_code, duration_ms, output)。"""
    cmd_str = (command or "").strip()
    if not cmd_str:
        return 0, 0, ""

    if os.name == "nt":
        argv = ["powershell", "-NoProfile", "-Command", cmd_str]
    else:
        argv = ["sh", "-c", cmd_str]

    t0 = time.perf_counter()
    try:
        proc = await asyncio.create_subprocess_exec(
            *argv,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
            cwd=workdir,
            start_new_session=os.name != "nt",
        )
        _active_verifications[run_id] = proc
        try:
            if run_id in _cancelled_runs:
                await _stop_verification(proc)
            stdout_b, _ = await asyncio.wait_for(proc.communicate(), timeout=timeout_sec)
            exit_code = proc.returncode if proc.returncode is not None else -1
            output = stdout_b.decode("utf-8", errors="replace").strip()
        except asyncio.TimeoutError:
            await _stop_verification(proc)
            try:
                await asyncio.wait_for(proc.communicate(), timeout=3)
            except asyncio.TimeoutError:
                return -1, int((time.perf_counter() - t0) * 1000), "验收超时，未能确认进程已退出。"
            exit_code = -1
            output = f"验收命令超时（>{timeout_sec}s）"
        except asyncio.CancelledError:
            await _stop_verification(proc)
            raise
        finally:
            _active_verifications.pop(run_id, None)
    except Exception as exc:
        exit_code = -1
        output = f"验收命令启动失败：{exc}"

    duration_ms = int((time.perf_counter() - t0) * 1000)
    if len(output) > 12000:
        output = "...(已截断前部输出)\n" + output[-12000:]
    return exit_code, duration_ms, output


def _now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _row_to_run(row: sqlite3.Row) -> CollabRunItem:
    try:
        changed_files = json.loads(row["changed_files_json"] or "[]")
        if not isinstance(changed_files, list):
            changed_files = []
    except json.JSONDecodeError:
        changed_files = []
    return CollabRunItem(
        id=row["id"],
        conversation_id=row["conversation_id"],
        title=row["title"],
        goal=row["goal"],
        repo_dir=row["repo_dir"],
        base_branch=row["base_branch"] or "",
        worktree_branch=row["worktree_branch"] or "",
        worktree_path=row["worktree_path"] or "",
        mode=row["mode"],
        status=row["status"],
        summary=row["summary"] or "",
        error=row["error"] or "",
        diff_stat=row["diff_stat"] or "",
        changed_files=[str(x) for x in changed_files],
        merge_commit_sha=row["merge_commit_sha"] or "",
        verify_command=row["verify_command"] if "verify_command" in row.keys() and row["verify_command"] else "",
        verify_commit_sha=row["verify_commit_sha"],
        verify_exit_code=row["verify_exit_code"] if "verify_exit_code" in row.keys() else None,
        verify_duration_ms=int(row["verify_duration_ms"] or 0) if "verify_duration_ms" in row.keys() else 0,
        verify_output=row["verify_output"] if "verify_output" in row.keys() and row["verify_output"] else "",
        created_at=row["created_at"],
        started_at=row["started_at"],
        finished_at=row["finished_at"],
    )


def _row_to_step(row: sqlite3.Row) -> CollabStepItem:
    try:
        depends_on = json.loads(row["depends_on_json"] or "[]")
        if not isinstance(depends_on, list):
            depends_on = []
    except json.JSONDecodeError:
        depends_on = []
    return CollabStepItem(
        id=row["id"],
        run_id=row["run_id"],
        step_order=int(row["step_order"]),
        wave=int(row["wave"]),
        role=row["role"],
        title=row["title"],
        engine=row["engine"],
        model=row["model"] or "",
        sandbox=row["sandbox"],
        prompt=row["prompt"],
        depends_on=[int(x) for x in depends_on],
        status=row["status"],
        output_summary=row["output_summary"] or "",
        error=row["error"] or "",
        commit_sha=row["commit_sha"] or "",
        task_id=row["task_id"],
        duration_ms=int(row["duration_ms"] or 0) if "duration_ms" in row.keys() else 0,
        created_at=row["created_at"],
        started_at=row["started_at"],
        finished_at=row["finished_at"],
    )


def _row_to_message(row: sqlite3.Row) -> CollabMessageItem:
    try:
        meta = json.loads(row["meta_json"] or "{}")
        if not isinstance(meta, dict):
            meta = {}
    except json.JSONDecodeError:
        meta = {}
    return CollabMessageItem(
        id=row["id"],
        run_id=row["run_id"],
        step_id=row["step_id"],
        sender_role=row["sender_role"],
        receiver_role=row["receiver_role"],
        msg_type=row["msg_type"],
        content=row["content"],
        meta=meta,
        created_at=row["created_at"],
    )


async def subscribe_ws(channel: str, ws: WebSocket) -> None:
    await ws.accept()
    _collab_subscribers.setdefault(channel, set()).add(ws)


def unsubscribe_ws(channel: str, ws: WebSocket) -> None:
    peers = _collab_subscribers.get(channel)
    if peers and ws in peers:
        peers.remove(ws)


async def _broadcast(run_id: str, payload: dict[str, Any]) -> None:
    targets = list(_collab_subscribers.get(run_id, set())) + list(_collab_subscribers.get("*", set()))
    for ws in targets:
        try:
            await ws.send_json(payload)
        except Exception:
            unsubscribe_ws(run_id, ws)
            unsubscribe_ws("*", ws)


def _append_message(
    run_id: str,
    *,
    sender_role: str,
    receiver_role: str,
    msg_type: str,
    content: str,
    step_id: str | None = None,
    meta: dict[str, Any] | None = None,
) -> CollabMessageItem:
    msg_id = f"cmsg_{uuid.uuid4().hex[:10]}"
    now = _now_iso()
    with db_session() as conn:
        conn.execute(
            """
            INSERT INTO collab_messages (
                id, run_id, step_id, sender_role, receiver_role, msg_type, content, meta_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                msg_id,
                run_id,
                step_id,
                sender_role,
                receiver_role,
                msg_type,
                content,
                json.dumps(meta or {}, ensure_ascii=False),
                now,
            ),
        )
        row = conn.execute("SELECT * FROM collab_messages WHERE id = ?", (msg_id,)).fetchone()
    assert row is not None
    return _row_to_message(row)


def list_runs(
    conversation_id: str | None = None, limit: int = 50, *, include_open: bool = False
) -> list[CollabRunItem]:
    """Optionally retain unresolved runs older than the board's recent history."""
    with db_session() as conn:
        rows = conn.execute(
            """SELECT * FROM collab_runs
               WHERE (? IS NULL OR conversation_id = ?)
                 AND ((? AND status IN ('planned', 'running', 'failed', 'awaiting_merge'))
                      OR id IN (SELECT id FROM collab_runs WHERE ? IS NULL OR conversation_id = ?
                                ORDER BY created_at DESC, rowid DESC LIMIT ?))
               ORDER BY created_at DESC, rowid DESC""",
            (conversation_id, conversation_id, include_open, conversation_id, conversation_id, limit),
        ).fetchall()
    return [_row_to_run(r) for r in rows]


def get_run(run_id: str) -> CollabRunItem | None:
    with db_session() as conn:
        row = conn.execute("SELECT * FROM collab_runs WHERE id = ?", (run_id,)).fetchone()
    return _row_to_run(row) if row else None


def get_run_steps(run_id: str) -> list[CollabStepItem]:
    with db_session() as conn:
        rows = conn.execute(
            "SELECT * FROM collab_steps WHERE run_id = ? ORDER BY step_order ASC",
            (run_id,),
        ).fetchall()
    return [_row_to_step(r) for r in rows]


def get_run_messages(run_id: str) -> list[CollabMessageItem]:
    with db_session() as conn:
        rows = conn.execute(
            "SELECT * FROM collab_messages WHERE run_id = ? ORDER BY created_at ASC, rowid ASC",
            (run_id,),
        ).fetchall()
    return [_row_to_message(r) for r in rows]


def get_run_detail(run_id: str) -> CollabRunDetail | None:
    run = get_run(run_id)
    if not run:
        return None
    return CollabRunDetail(
        run=run,
        steps=get_run_steps(run_id),
        messages=get_run_messages(run_id),
    )


def _insert_run_and_steps(
    *,
    title: str,
    goal: str,
    repo_dir: str,
    mode: CollabMode,
    conversation_id: str | None,
    steps_data: list[dict[str, Any]],
    verify_command: str = "",
) -> CollabRunDetail:
    validate_plan({s["step_order"]: s["depends_on"] for s in steps_data})
    for step in steps_data:
        require_task_engine(step["engine"], f"步骤 #{step['step_order']}「{step['title']}」")
    run_id = f"run_{uuid.uuid4().hex[:10]}"
    now = _now_iso()
    with db_session() as conn:
        conn.execute(
            """
            INSERT INTO collab_runs (
                id, conversation_id, title, goal, repo_dir, mode, status, verify_command, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, 'planned', ?, ?)
            """,
            (
                run_id,
                conversation_id,
                title.strip()[:200],
                goal.strip(),
                repo_dir.strip(),
                mode,
                verify_command.strip(),
                now,
            ),
        )
        for sd in steps_data:
            step_id = f"step_{uuid.uuid4().hex[:10]}"
            conn.execute(
                """
                INSERT INTO collab_steps (
                    id, run_id, step_order, wave, role, title, engine, model,
                    sandbox, prompt, depends_on_json, status, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?)
                """,
                (
                    step_id,
                    run_id,
                    int(sd["step_order"]),
                    int(sd["wave"]),
                    str(sd["role"]),
                    str(sd["title"]),
                    str(sd["engine"]),
                    str(sd.get("model") or ""),
                    str(sd["sandbox"]),
                    str(sd["prompt"]),
                    json.dumps(sd.get("depends_on") or [], ensure_ascii=False),
                    now,
                ),
            )

    mode_label = "模式 A（自动隔离执行待合并）" if mode == "auto" else "模式 B（先看计划再开跑）"
    _append_message(
        run_id,
        sender_role="coordinator",
        receiver_role="team",
        msg_type="plan",
        content=f"已生成多智能体分工计划（共 {len(steps_data)} 步，{mode_label}）。",
    )
    detail = get_run_detail(run_id)
    assert detail is not None
    return detail


async def _publish_plan(detail: CollabRunDetail) -> CollabRunDetail:
    run_id = detail.run.id
    if detail.run.mode == "auto":
        return await start_collab_run(run_id)
    await _broadcast(run_id, {"kind": "update", "run_id": run_id, "detail": detail.model_dump()})
    return detail


async def create_collab_run(req: CollabRunCreateRequest) -> CollabRunDetail:
    settings = load_settings()
    mode: CollabMode = req.mode or settings.default_collab_mode
    repo_dir = (req.repo_dir or settings.default_workdir).strip()

    steps_data: list[dict[str, Any]] = []
    for idx, s in enumerate(req.steps, start=1):
        profile = get_role_profile(s.role)
        steps_data.append(
            {
                "step_order": idx,
                "wave": s.wave,
                "role": profile.role,
                "title": s.title.strip(),
                "engine": s.engine or settings.default_task_engine,
                "model": s.model.strip(),
                "sandbox": s.sandbox or profile.default_sandbox,
                "prompt": s.prompt.strip(),
                "depends_on": s.depends_on,
            }
        )

    verify_cmd = (req.verify_command or settings.default_verify_command or "").strip()
    detail = _insert_run_and_steps(
        title=req.title,
        goal=req.goal,
        repo_dir=repo_dir,
        mode=mode,
        conversation_id=req.conversation_id,
        steps_data=steps_data,
        verify_command=verify_cmd,
    )
    return await _publish_plan(detail)


async def create_collab_run_from_plan(
    plan: CollabPlanSpec,
    *,
    mode: CollabMode,
    conversation_id: str | None = None,
    verify_command: str = "",
) -> CollabRunDetail:
    settings = load_settings()
    steps_data = [
        {
            "step_order": s.step_order,
            "wave": s.wave,
            "role": s.role,
            "title": s.title,
            "engine": s.engine,
            "model": s.model,
            "sandbox": s.sandbox,
            "prompt": s.prompt,
            "depends_on": s.depends_on,
        }
        for s in plan.steps
    ]
    detail = _insert_run_and_steps(
        title=plan.title,
        goal=plan.goal,
        repo_dir=plan.repo_dir,
        mode=mode,
        conversation_id=conversation_id,
        steps_data=steps_data,
        verify_command=(verify_command or settings.default_verify_command or "").strip(),
    )
    return await _publish_plan(detail)


async def _refresh_run_diff_snapshot(run_id: str) -> tuple[str, list[str]]:
    run = get_run(run_id)
    if not run or not run.worktree_branch or not run.base_branch:
        return "", []
    diff_sum = await worktree_service.get_worktree_diff(
        run.repo_dir,
        run.base_branch,
        run.worktree_branch,
        run.worktree_path,
    )
    changed_paths = [item["path"] for item in diff_sum.changed_files]
    with db_session() as conn:
        conn.execute(
            "UPDATE collab_runs SET diff_stat = ?, changed_files_json = ? WHERE id = ?",
            (diff_sum.diff_stat, json.dumps(changed_paths, ensure_ascii=False), run_id),
        )
    return diff_sum.diff_stat, changed_paths


async def _execute_collab_run(
    run_id: str,
    *,
    steps_to_run: list[CollabStepItem] | None = None,
    user_feedback: str = "",
    run_verify: bool = True,
) -> None:
    run = get_run(run_id)
    if not run:
        return

    try:
        if run_id in _cancelled_runs or run.status != "running":
            return
        # 1) 确保已创建 Git Worktree 隔离分支
        if not run.worktree_branch or not run.worktree_path or not Path(run.worktree_path).exists():
            wt = await worktree_service.create_isolated_worktree(
                run.repo_dir,
                run_id,
                base_branch=run.base_branch or None,
            )
            with db_session() as conn:
                conn.execute(
                    """
                    UPDATE collab_runs
                    SET repo_dir = ?, base_branch = ?, worktree_branch = ?, worktree_path = ?
                    WHERE id = ?
                    """,
                    (wt.repo_root, wt.base_branch, wt.branch_name, wt.worktree_path, run_id),
                )
            sys_msg = _append_message(
                run_id,
                sender_role="system",
                receiver_role="team",
                msg_type="system",
                content=f"已创建 Git 隔离分支 `{wt.branch_name}`（基线 `{wt.base_branch}`），主工作区保持纯净。",
            )
            await _broadcast(
                run_id,
                {"kind": "message", "run_id": run_id, "message": sys_msg.model_dump()},
            )
            run = get_run(run_id)
            assert run is not None

        all_steps = get_run_steps(run_id)
        pending_steps = steps_to_run if steps_to_run is not None else [s for s in all_steps if s.status == "pending"]

        # 收集已完成步骤的历史交接摘要
        prior_handoffs: list[tuple[str, str, str]] = [
            (s.role, s.title, s.output_summary)
            for s in all_steps
            if s.status == "completed" and s.output_summary
        ]
        handoff_lock = asyncio.Lock()
        _active_run_runners[run_id] = {}

        async def run_one_step(step: CollabStepItem) -> bool:
            if run_id in _cancelled_runs:
                return False

            started_at = _now_iso()
            with db_session() as conn:
                conn.execute(
                    "UPDATE collab_steps SET status = 'running', started_at = ? WHERE id = ?",
                    (started_at, step.id),
                )
            detail_now = get_run_detail(run_id)
            if detail_now:
                await _broadcast(
                    run_id,
                    {"kind": "update", "run_id": run_id, "detail": detail_now.model_dump()},
                )

            profile = get_role_profile(step.role)
            async with handoff_lock:
                handoff_snapshot = list(prior_handoffs)

            full_prompt = build_step_prompt(
                role_profile=profile,
                goal=run.goal,
                step_title=step.title,
                step_prompt=step.prompt,
                base_branch=run.base_branch,
                worktree_branch=run.worktree_branch,
                prior_handoffs=handoff_snapshot,
                user_feedback=user_feedback,
            )

            outputs: list[str] = []
            step_t0 = time.perf_counter()

            try:
                async with _acquire_agent_slot(run_id) as acquired:
                    # The run may have been stopped while this step waited for a slot.
                    if not acquired:
                        return False
                    runner = create_agent_runner(step.engine)
                    _active_run_runners.setdefault(run_id, {})[step.id] = runner
                    async for ev in runner.run(
                        prompt=full_prompt,
                        workdir=run.worktree_path,
                        sandbox=step.sandbox,
                        model=step.model,
                    ):
                        if run_id in _cancelled_runs:
                            break
                        if ev.event_type == "output" and ev.content.strip():
                            outputs.append(ev.content.strip())
                        await _broadcast(
                            run_id,
                            {
                                "kind": "step_event",
                                "run_id": run_id,
                                "step_id": step.id,
                                "role": step.role,
                                "event_type": ev.event_type,
                                "content": ev.content,
                            },
                        )

                step_dur_ms = int((time.perf_counter() - step_t0) * 1000)
                if run_id in _cancelled_runs:
                    with db_session() as conn:
                        conn.execute(
                            "UPDATE collab_steps SET status = 'cancelled', duration_ms = ?, finished_at = ? WHERE id = ?",
                            (step_dur_ms, _now_iso(), step.id),
                        )
                    return False

                summary = outputs[-1][:1500] if outputs else f"{profile.display_name}执行完成"
                commit_sha = ""
                if step.sandbox == "workspace-write":
                    sha = await worktree_service.commit_checkpoint(
                        run.worktree_path,
                        f"collab({step.role}): {step.title}",
                    )
                    if sha:
                        commit_sha = sha

                if run_id in _cancelled_runs:
                    return False
                finished_at = _now_iso()
                with db_session() as conn:
                    conn.execute(
                        """
                        UPDATE collab_steps
                        SET status = 'completed', output_summary = ?, commit_sha = ?, duration_ms = ?, finished_at = ?
                        WHERE id = ?
                        """,
                        (summary, commit_sha, step_dur_ms, finished_at, step.id),
                    )

                handoff_note = summary
                if commit_sha:
                    handoff_note = f"{summary}\n（已自动提交检查点: `{commit_sha[:7]}`）"
                msg = _append_message(
                    run_id,
                    sender_role=step.role,
                    receiver_role="team",
                    msg_type="handoff",
                    content=handoff_note,
                    step_id=step.id,
                    meta={"commit_sha": commit_sha},
                )
                async with handoff_lock:
                    prior_handoffs.append((profile.display_name, step.title, summary))

                detail_after = get_run_detail(run_id)
                await _broadcast(
                    run_id,
                    {"kind": "message", "run_id": run_id, "message": msg.model_dump()},
                )
                if detail_after:
                    await _broadcast(
                        run_id,
                        {"kind": "update", "run_id": run_id, "detail": detail_after.model_dump()},
                    )
                return True
            except Exception as exc:
                if run_id in _cancelled_runs:
                    return False
                err_text = str(exc) or "子智能体执行异常"
                with db_session() as conn:
                    conn.execute(
                        """
                        UPDATE collab_steps
                        SET status = 'failed', error = ?, finished_at = ?
                        WHERE id = ?
                        """,
                        (err_text, _now_iso(), step.id),
                    )
                err_msg = _append_message(
                    run_id,
                    sender_role=step.role,
                    receiver_role="user",
                    msg_type="system",
                    content=f"步骤「{step.title}」执行失败：{err_text}",
                    step_id=step.id,
                )
                await _broadcast(
                    run_id,
                    {"kind": "message", "run_id": run_id, "message": err_msg.model_dump()},
                )
                return False
            finally:
                _active_run_runners.get(run_id, {}).pop(step.id, None)

        orchestrator = CollabTeamOrchestrator()
        decision = await orchestrator.execute_waves(
            pending_steps,
            run_step=run_one_step,
            is_cancelled=lambda: run_id in _cancelled_runs,
        )

        if run_id in _cancelled_runs:
            return
        # 刷新 diff 统计
        diff_stat, changed_files = await _refresh_run_diff_snapshot(run_id)
        verify_note = ""
        gate_error = ""

        # 硬性脚本验收门禁（仅当全部波次完成且配置了 verify_command）
        run_now = get_run(run_id)
        if (
            decision.target not in ("cancelled", "failed")
            and run_id not in _cancelled_runs
            and run_verify
            and run_now is not None
            and run_now.verify_command.strip()
            and run_now.worktree_path
            and Path(run_now.worktree_path).exists()
        ):
            verified_sha = await worktree_service.clean_head(run_now.worktree_path)
            if run_id in _cancelled_runs:
                return
            v_code, v_ms, v_out = await _run_verify_command(
                run_now.worktree_path, run_now.verify_command, run_id=run_id
            )
            if run_id in _cancelled_runs:
                return
            if v_code != 0:
                gate_error = f"验收失败（exit={v_code}），请查看日志并驳回返工。"
            else:
                try:
                    if await worktree_service.clean_head(run_now.worktree_path) != verified_sha:
                        gate_error = "验收期间提交发生变化，请重新验收。"
                except worktree_service.WorktreeError as exc:
                    gate_error = str(exc)
                if gate_error:
                    # 脚本成功但代码已变化，保留日志，不能将其视为当前版本的通过记录。
                    v_out = f"{v_out}\n[exit=0，验收已失效] {gate_error}"
                    verified_sha = ""
            if run_id in _cancelled_runs:
                return
            with db_session() as conn:
                conn.execute(
                    """
                    UPDATE collab_runs
                    SET verify_commit_sha = ?, verify_exit_code = ?, verify_duration_ms = ?, verify_output = ?
                    WHERE id = ?
                    """,
                    (verified_sha, v_code if verified_sha else None, v_ms, v_out, run_id),
                )
            v_status = "未通过" if gate_error else "通过"
            v_msg = _append_message(
                run_id,
                sender_role="system",
                receiver_role="user",
                msg_type="system",
                content=f"硬性脚本验收{v_status}：`{run_now.verify_command}`（exit={v_code}，耗时 {v_ms / 1000:.1f}s）",
                meta={"verify_exit_code": v_code, "verify_duration_ms": v_ms},
            )
            await _broadcast(run_id, {"kind": "message", "run_id": run_id, "message": v_msg.model_dump()})
            if not gate_error:
                verify_note = "；脚本验收通过 (exit=0)"
        elif run_now and run_now.verify_command.strip():
            gate_error = "当前版本尚未验收，请驳回返工并重新验收。"

        finished_at = _now_iso()
        notify_title = ""
        notify_body = ""
        if run_id in _cancelled_runs:
            return
        if decision.target == "cancelled":
            with db_session() as conn:
                conn.execute(
                    "UPDATE collab_runs SET status = 'cancelled', summary = ?, finished_at = ? WHERE id = ?",
                    (decision.reason or "已中止", finished_at, run_id),
                )
        elif decision.target == "failed" or gate_error:
            failure = decision.reason if decision.target == "failed" else gate_error
            with db_session() as conn:
                conn.execute(
                    "UPDATE collab_runs SET status = 'failed', error = ?, finished_at = ? WHERE id = ?",
                    (failure, finished_at, run_id),
                )
            notify_title = f"[协作失败] {run.title}"
            notify_body = failure
        else:
            file_count = len(changed_files)
            summary_text = (
                f"{decision.reason}{verify_note}。共变更 {file_count} 个文件，请查看 Diff 后选择「合并主分支」、「驳回返工」或「丢弃」。"
                if file_count > 0
                else f"{decision.reason}{verify_note}（本次隔离分支未产生文件改动）。"
            )
            with db_session() as conn:
                conn.execute(
                    "UPDATE collab_runs SET status = 'awaiting_merge', summary = ?, error = '', finished_at = ? WHERE id = ?",
                    (summary_text, finished_at, run_id),
                )
            _append_message(
                run_id,
                sender_role="coordinator",
                receiver_role="user",
                msg_type="result",
                content=summary_text,
                meta={"changed_files": changed_files, "diff_stat": diff_stat},
            )
            notify_title = f"[待审阅合并] {run.title}"
            notify_body = summary_text

        final_detail = get_run_detail(run_id)
        if final_detail:
            await _broadcast(
                run_id,
                {"kind": "update", "run_id": run_id, "detail": final_detail.model_dump()},
            )

        if notify_title:
            settings = load_settings()
            if settings.webhook_enabled and settings.webhook_url.strip():
                lan_ips = get_lan_ips()
                port = int(os.environ.get("PARTNER_PORT", "8765"))
                url_hint = f"\n局域网审阅地址：http://{lan_ips[0]}:{port}" if lan_ips else ""
                asyncio.create_task(
                    notify_service.send_webhook_notification(notify_title, notify_body + url_hint)
                )
    except Exception as exc:
        if run_id in _cancelled_runs:
            return
        err_text = str(exc) or "协作编排发生未知异常"
        with db_session() as conn:
            conn.execute(
                "UPDATE collab_runs SET status = 'failed', error = ?, finished_at = ? WHERE id = ?",
                (err_text, _now_iso(), run_id),
            )
        _append_message(
            run_id,
            sender_role="system",
            receiver_role="user",
            msg_type="system",
            content=f"协作启动失败：{err_text}",
        )
        final_detail = get_run_detail(run_id)
        if final_detail:
            await _broadcast(
                run_id,
                {"kind": "update", "run_id": run_id, "detail": final_detail.model_dump()},
            )
    finally:
        _cancelled_runs.discard(run_id)
        _active_run_runners.pop(run_id, None)
        _active_run_tasks.pop(run_id, None)


async def start_collab_run(run_id: str) -> CollabRunDetail:
    """启动或批准运行指定的协作计划。"""
    run = get_run(run_id)
    if not run:
        raise KeyError("协作运行不存在")
    if run.status not in ("planned",):
        raise ValueError(f"当前状态 ({run.status}) 不允许启动执行")
    steps = get_run_steps(run_id)
    validate_plan({step.step_order: step.depends_on for step in steps})
    for step in steps:
        require_task_engine(step.engine, f"步骤 #{step.step_order}「{step.title}」")

    started_at = _now_iso()
    with db_session() as conn:
        conn.execute(
            "UPDATE collab_runs SET status = 'running', started_at = ?, error = '' WHERE id = ?",
            (started_at, run_id),
        )
    detail = get_run_detail(run_id)
    assert detail is not None
    await _broadcast(run_id, {"kind": "update", "run_id": run_id, "detail": detail.model_dump()})

    bg = asyncio.create_task(_execute_collab_run(run_id))
    _active_run_tasks[run_id] = bg
    return detail


async def followup_collab_run(run_id: str, req: CollabFollowUpRequest) -> CollabRunDetail:
    """在原隔离分支上追加修改意见并继续执行新一轮迭代步骤。"""
    run = get_run(run_id)
    if not run:
        raise KeyError("协作运行不存在")
    if run.status not in ("awaiting_merge", "failed"):
        raise ValueError(f"只有待合并或失败的协作运行可追加修改意见（当前: {run.status}）")

    settings = load_settings()
    engine: TaskEngineName = req.engine or settings.default_task_engine
    require_task_engine(engine, "追改任务")
    existing_steps = get_run_steps(run_id)
    next_order = (max((s.step_order for s in existing_steps), default=0)) + 1
    next_wave = (max((s.wave for s in existing_steps), default=0)) + 1
    now = _now_iso()
    new_step_ids: list[str] = []

    with db_session() as conn:
        coder_id = f"step_{uuid.uuid4().hex[:10]}"
        conn.execute(
            """
            INSERT INTO collab_steps (
                id, run_id, step_order, wave, role, title, engine, model,
                sandbox, prompt, depends_on_json, status, created_at
            ) VALUES (?, ?, ?, ?, 'coder', ?, ?, '', 'workspace-write', ?, '[]', 'pending', ?)
            """,
            (
                coder_id,
                run_id,
                next_order,
                next_wave,
                f"追加迭代修改 (#{next_order})",
                engine,
                f"根据用户最新审阅意见在当前隔离分支继续修改：{req.feedback.strip()}",
                now,
            ),
        )
        new_step_ids.append(coder_id)

        if req.include_review:
            rev_id = f"step_{uuid.uuid4().hex[:10]}"
            conn.execute(
                """
                INSERT INTO collab_steps (
                    id, run_id, step_order, wave, role, title, engine, model,
                    sandbox, prompt, depends_on_json, status, created_at
                ) VALUES (?, ?, ?, ?, 'reviewer', ?, ?, '', 'read-only', ?, ?, 'pending', ?)
                """,
                (
                    rev_id,
                    run_id,
                    next_order + 1,
                    next_wave + 1,
                    f"迭代复核 (#{next_order + 1})",
                    engine,
                    f"复核针对用户意见的改动是否到位：{req.feedback.strip()}",
                    json.dumps([next_order], ensure_ascii=False),
                    now,
                ),
            )
            new_step_ids.append(rev_id)

        conn.execute(
            """UPDATE collab_runs SET status = 'running', error = '', summary = '', verify_exit_code = NULL, verify_commit_sha = '', verify_duration_ms = 0,
                verify_output = '', finished_at = NULL WHERE id = ?""",
            (run_id,),
        )

    _append_message(
        run_id,
        sender_role="user",
        receiver_role="coder",
        msg_type="feedback",
        content=req.feedback.strip(),
    )
    detail = get_run_detail(run_id)
    assert detail is not None
    steps_to_run = [s for s in detail.steps if s.id in new_step_ids]
    await _broadcast(run_id, {"kind": "update", "run_id": run_id, "detail": detail.model_dump()})

    bg = asyncio.create_task(
        _execute_collab_run(run_id, steps_to_run=steps_to_run, user_feedback=req.feedback.strip())
    )
    _active_run_tasks[run_id] = bg
    return detail


async def cancel_collab_run(run_id: str) -> CollabRunDetail:
    """中止运行中或尚未开跑的协作任务。"""
    run = get_run(run_id)
    if not run:
        raise KeyError("协作运行不存在")
    if run.status not in ("running", "planned"):
        raise ValueError(f"当前状态 ({run.status}) 无法中止")

    if run.status == "running":
        _cancelled_runs.add(run_id)
        cond = _get_slot_condition()
        async with cond:
            cond.notify_all()
    verification = _active_verifications.get(run_id)
    if verification is not None:
        await _stop_verification(verification)
    runners = list(_active_run_runners.get(run_id, {}).values())
    for runner in runners:
        await runner.cancel()

    with db_session() as conn:
        conn.execute(
            "UPDATE collab_steps SET status = 'cancelled', finished_at = ? "
            "WHERE run_id = ? AND status IN ('running', 'pending')",
            (_now_iso(), run_id),
        )
        conn.execute(
            "UPDATE collab_runs SET status = 'cancelled', summary = '用户已手动中止', finished_at = ? WHERE id = ?",
            (_now_iso(), run_id),
        )
    _append_message(
        run_id,
        sender_role="user",
        receiver_role="team",
        msg_type="system",
        content="协作运行已被用户中止。",
    )
    detail = get_run_detail(run_id)
    assert detail is not None
    await _broadcast(run_id, {"kind": "update", "run_id": run_id, "detail": detail.model_dump()})
    return detail


async def get_collab_diff(run_id: str) -> CollabDiffResponse:
    run = get_run(run_id)
    if not run:
        raise KeyError("协作运行不存在")
    if not run.worktree_branch or not run.base_branch:
        return CollabDiffResponse(
            run_id=run.id,
            base_branch=run.base_branch,
            worktree_branch=run.worktree_branch,
            diff_stat="",
        )
    diff_sum = await worktree_service.get_worktree_diff(
        run.repo_dir,
        run.base_branch,
        run.worktree_branch,
        run.worktree_path,
    )
    return CollabDiffResponse(
        run_id=run.id,
        base_branch=diff_sum.base_branch,
        worktree_branch=diff_sum.worktree_branch,
        diff_stat=diff_sum.diff_stat,
        changed_files=[CollabChangedFile(**f) for f in diff_sum.changed_files],
        commits=[CollabCommitItem(**c) for c in diff_sum.commits],
        diff=diff_sum.diff,
        head_sha=diff_sum.head_sha,
        base_sha=diff_sum.base_sha,
        dirty_status=diff_sum.dirty_status,
        truncated=diff_sum.truncated,
    )


async def merge_collab_run(run_id: str, req: CollabMergeRequest) -> CollabMergeResult:
    run = get_run(run_id)
    if not run:
        raise KeyError("协作运行不存在")
    if run.status != "awaiting_merge":
        raise ValueError(f"当前状态 ({run.status}) 不允许合并")

    settings = load_settings()
    if run.verify_command.strip() and (
        run.verify_exit_code != 0 or not run.verify_commit_sha or run.verify_commit_sha != req.head_sha
    ):
        raise worktree_service.WorktreeError("当前提交没有通过验收，请驳回返工并重新验收。")
    if not req.head_sha or not req.base_sha:
        raise worktree_service.WorktreeError("请先查看最新 Diff 再合并。")
    do_cleanup = settings.worktree_auto_cleanup if req.cleanup is None else req.cleanup

    merge_sha, cleaned = await worktree_service.merge_worktree_branch(
        run.repo_dir,
        run.base_branch,
        run.worktree_branch,
        run.worktree_path,
        head_sha=req.head_sha,
        base_sha=req.base_sha,
        strategy=req.strategy,
        auto_cleanup=do_cleanup,
        commit_message=f"merge(collab): {run.title} [{run.id}]",
    )

    finished_at = _now_iso()
    with db_session() as conn:
        conn.execute(
            """
            UPDATE collab_runs
            SET status = 'merged', merge_commit_sha = ?, summary = ?, finished_at = ?
            WHERE id = ?
            """,
            (
                merge_sha,
                f"已安全合并到主分支 `{run.base_branch}`（提交: `{merge_sha[:7]}`）"
                + ("，隔离 Worktree 已自动清理。" if cleaned else "。"),
                finished_at,
                run_id,
            ),
        )
    _append_message(
        run_id,
        sender_role="system",
        receiver_role="user",
        msg_type="result",
        content=f"已合并到 `{run.base_branch}`，合并提交 `{merge_sha[:7]}`。",
    )
    detail = get_run_detail(run_id)
    assert detail is not None
    await _broadcast(run_id, {"kind": "update", "run_id": run_id, "detail": detail.model_dump()})
    return CollabMergeResult(run=detail.run, merge_commit_sha=merge_sha, cleaned_up=cleaned)


async def discard_collab_run(run_id: str) -> CollabRunDetail:
    run = get_run(run_id)
    if not run:
        raise KeyError("协作运行不存在")
    if run.status == "running":
        raise ValueError("协作正在运行中，请先中止后再丢弃分支")
    if run.status == "merged":
        raise ValueError("该分支已合并到主分支，无法丢弃")

    if run.worktree_branch or run.worktree_path:
        await worktree_service.discard_worktree(run.repo_dir, run.worktree_branch, run.worktree_path)

    with db_session() as conn:
        conn.execute(
            """
            UPDATE collab_runs
            SET status = 'discarded', summary = '已丢弃隔离分支并清理工作树。', finished_at = ?
            WHERE id = ?
            """,
            (_now_iso(), run_id),
        )
    _append_message(
        run_id,
        sender_role="user",
        receiver_role="system",
        msg_type="system",
        content="已丢弃隔离分支并完成 Worktree 清理，主分支未受任何影响。",
    )
    detail = get_run_detail(run_id)
    assert detail is not None
    await _broadcast(run_id, {"kind": "update", "run_id": run_id, "detail": detail.model_dump()})
    return detail


async def send_back_collab_run(run_id: str, req: CollabSendBackRequest) -> CollabRunDetail:
    """驳回返工：将指定步骤及其后续步骤重置为 pending，携带修改意见在原隔离分支定向重跑。"""
    run = get_run(run_id)
    if not run:
        raise KeyError("协作运行不存在")
    if run.status not in ("awaiting_merge", "failed"):
        raise ValueError(f"只有待合并或失败的协作运行可驳回返工（当前: {run.status}）")

    all_steps = get_run_steps(run_id)
    target_exists = any(s.step_order == req.target_step_order for s in all_steps)
    if not target_exists:
        raise ValueError(f"未找到序号为 #{req.target_step_order} 的步骤")

    reset_ids = [s.id for s in all_steps if s.step_order >= req.target_step_order]
    for step in all_steps:
        if step.step_order >= req.target_step_order:
            require_task_engine(step.engine, f"步骤 #{step.step_order}「{step.title}」")
    with db_session() as conn:
        for sid in reset_ids:
            conn.execute(
                """
                UPDATE collab_steps
                SET status = 'pending', output_summary = '', error = '', commit_sha = '', duration_ms = 0,
                    started_at = NULL, finished_at = NULL
                WHERE id = ?
                """,
                (sid,),
            )
        conn.execute(
            """UPDATE collab_runs SET status = 'running', error = '', summary = ?, verify_exit_code = NULL, verify_commit_sha = '', verify_duration_ms = 0,
                verify_output = '', finished_at = NULL WHERE id = ?""",
            (f"已驳回至步骤 #{req.target_step_order} 返工中…", run_id),
        )

    target_step = next(s for s in all_steps if s.step_order == req.target_step_order)
    _append_message(
        run_id,
        sender_role="user",
        receiver_role=target_step.role,
        msg_type="feedback",
        content=f"驳回返工至 #{target_step.step_order}「{target_step.title}」：{req.feedback.strip()}",
        step_id=target_step.id,
        meta={"send_back_to": req.target_step_order},
    )
    detail = get_run_detail(run_id)
    assert detail is not None
    steps_to_run = [s for s in detail.steps if s.id in reset_ids]
    await _broadcast(run_id, {"kind": "update", "run_id": run_id, "detail": detail.model_dump()})

    bg = asyncio.create_task(
        _execute_collab_run(
            run_id,
            steps_to_run=steps_to_run,
            user_feedback=req.feedback.strip(),
            run_verify=req.rerun_verify,
        )
    )
    _active_run_tasks[run_id] = bg
    return detail


def build_collab_report(run_id: str) -> CollabReportResponse:
    """生成本次多智能体协作的规范 Markdown 实验与审计报告。"""
    detail = get_run_detail(run_id)
    if not detail:
        raise KeyError("协作运行不存在")
    run = detail.run
    lines = [
        f"# 协作实验报告：{run.title}",
        "",
        f"- **运行 ID**：`{run.id}`",
        f"- **当前状态**：`{run.status}`",
        f"- **协作模式**：{'模式 A（自动隔离待合并）' if run.mode == 'auto' else '模式 B（先看计划再开跑）'}",
        f"- **工作仓库**：`{run.repo_dir}`",
        f"- **基线 / 隔离分支**：`{run.base_branch or '-'}` → `{run.worktree_branch or '-'}`",
        f"- **创建时间**：{run.created_at}",
        f"- **完成时间**：{run.finished_at or '-'}",
        "",
        "## 任务目标",
        "",
        run.goal,
        "",
        "## 执行节点明细",
        "",
        "| 序号 | 波次 | 角色 | 标题 | 引擎 / 模型 | 权限 | 状态 | 耗时 | 提交 |",
        "| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |",
    ]
    for s in detail.steps:
        eng_model = f"{s.engine}" + (f" / {s.model}" if s.model else "")
        dur = f"{s.duration_ms / 1000:.1f}s" if s.duration_ms else "-"
        sha = f"`{s.commit_sha[:7]}`" if s.commit_sha else "-"
        lines.append(
            f"| #{s.step_order} | W{s.wave} | {s.role} | {s.title} | {eng_model} | {s.sandbox} | {s.status} | {dur} | {sha} |"
        )

    lines.append("")
    if run.verify_command:
        lines.extend(
            [
                "## 硬性脚本验收门禁",
                "",
                f"- **验收命令**：`{run.verify_command}`",
                f"- **验收提交**：`{run.verify_commit_sha or '无有效记录'}`",
                f"- **退出码**：`{run.verify_exit_code if run.verify_exit_code is not None else '未执行'}`",
                f"- **耗时**：{run.verify_duration_ms / 1000:.1f}s",
                "",
            ]
        )
        if run.verify_output:
            lines.extend(["```text", run.verify_output[:4000], "```", ""])

    lines.extend(["## 变更文件", ""])
    if run.changed_files:
        for f in run.changed_files:
            lines.append(f"- `{f}`")
    else:
        lines.append("- （无文件变更）")

    lines.extend(["", "## 团队交接与审阅日志", ""])
    for m in detail.messages:
        lines.append(f"- **[{m.created_at}] {m.sender_role} → {m.receiver_role} ({m.msg_type})**：{m.content}")

    return CollabReportResponse(
        run_id=run.id,
        filename=f"collab-report-{run.id}.md",
        markdown="\n".join(lines).strip() + "\n",
    )


async def wait_for_run(run_id: str, timeout: float = 20.0) -> CollabRunDetail | None:
    """测试辅助方法：等待后台协作任务执行结束。"""
    bg = _active_run_tasks.get(run_id)
    if bg is not None:
        await asyncio.wait_for(bg, timeout=timeout)
    return get_run_detail(run_id)
