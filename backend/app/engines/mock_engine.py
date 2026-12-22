from __future__ import annotations

import asyncio
import json
import re
from collections.abc import AsyncIterator
from datetime import datetime
from pathlib import Path

from app.config import REPO_ROOT, load_settings
from app.engines.base import AgentRunner, BrainEngine, BrainResult, RunnerEvent


def _extract_user_input(prompt: str) -> str:
    marker = "## 用户最新输入\n"
    if marker in prompt:
        tail = prompt.split(marker, 1)[1]
        end_marker = "\n\n请直接以 Partner"
        if end_marker in tail:
            return tail.split(end_marker, 1)[0].strip()
        return tail.strip()
    return prompt.strip()


def _extract_group_members_from_prompt(prompt: str) -> tuple[list[dict[str, str]], list[str]]:
    """从拼装后的 Prompt 中提取当前群聊成员清单与 @ 点名成员名单。"""
    m = re.search(r"## 当前群聊成员[^\n]*\n([\s\S]*?)(?:\n\n## |$)", prompt)
    if not m:
        return [], []
    block = m.group(1)
    members: list[dict[str, str]] = []
    mentioned: list[str] = []
    for raw_line in block.splitlines():
        line = raw_line.strip()
        if line.startswith("本轮 @ 点名成员："):
            names_part = line.split("：", 1)[1].split("（", 1)[0].strip()
            mentioned = [n.strip() for n in names_part.split("、") if n.strip()]
            continue
        match = re.match(
            r"^\d+\.\s+(.+?)\s*\|\s*role=([^\s|]+)\s*\|\s*engine=([^\s|]+)\s*\|\s*sandbox=([^\s|]+)",
            line,
        )
        if match:
            members.append(
                {
                    "display_name": match.group(1).strip(),
                    "role": match.group(2).strip(),
                    "engine": match.group(3).strip(),
                    "sandbox": match.group(4).strip(),
                }
            )
    return members, mentioned


class MockBrainEngine(BrainEngine):
    name = "mock"

    async def generate(self, prompt: str, model: str = "") -> BrainResult:
        user_text = _extract_user_input(prompt)
        ops: dict[str, object] = {"memories": []}
        memories: list[dict[str, object]] = []

        if any(kw in user_text for kw in ("记住", "偏好", "习惯", "以后都")):
            cleaned = re.sub(r"^(请)?(帮我)?记住[:：]?\s*", "", user_text).strip()
            memories.append(
                {
                    "layer": "profile",
                    "title": f"个人偏好: {cleaned[:18]}",
                    "content": cleaned,
                    "tags": ["偏好", "演示识别"],
                    "importance": 4,
                }
            )
            reply = f"记下了，已存入你的「长期画像」白盒记忆：{cleaned}"
        elif any(kw in user_text for kw in ("待办", "提醒", "这周", "记得")):
            cleaned = user_text.strip()
            memories.append(
                {
                    "layer": "active",
                    "title": f"待办事项: {cleaned[:20]}",
                    "content": cleaned,
                    "tags": ["待办"],
                    "importance": 4,
                }
            )
            reply = f"好的，已记录到「活跃事务与待办」里，随时可在右侧或记忆面板勾选完成。"
        elif any(
            kw in user_text.lower()
            for kw in ("协作", "多agent", "多智能体", "并行", "隔离分支", "开发功能", "重构")
        ):
            settings = load_settings()
            prompt_members, mentioned_names = _extract_group_members_from_prompt(prompt)
            active_members = (
                [m for m in prompt_members if m["display_name"] in mentioned_names]
                if mentioned_names
                else prompt_members
            )
            if not active_members:
                active_members = [
                    {"display_name": "架构规划师", "role": "planner", "engine": "mock", "sandbox": "read-only"},
                    {"display_name": "核心开发工程师", "role": "coder", "engine": "mock", "sandbox": "workspace-write"},
                    {"display_name": "测试与代码审查员", "role": "reviewer", "engine": "mock", "sandbox": "read-only"},
                ]

            steps_payload: list[dict[str, object]] = []
            for idx, m in enumerate(active_members, start=1):
                eng = (
                    m["engine"]
                    if m["engine"] in ("codex", "agy", "claude", "deepseek", "openai", "custom", "mock")
                    else "mock"
                )
                steps_payload.append(
                    {
                        "role": m["role"],
                        "title": m["display_name"],
                        "engine": eng,
                        "sandbox": m["sandbox"] if m["sandbox"] in ("read-only", "workspace-write") else "read-only",
                        "wave": idx,
                        "depends_on": [idx - 1] if idx > 1 else [],
                        "prompt": f"由群成员「{m['display_name']}」执行：{user_text}",
                    }
                )

            ops["collaboration_plan"] = {
                "title": f"多智能体协作: {user_text[:20]}",
                "goal": user_text,
                "repo_dir": settings.default_workdir or str(REPO_ROOT),
                "steps": steps_payload,
            }
            roster_text = " → ".join(m["display_name"] for m in active_members)
            if settings.default_collab_mode == "auto":
                reply = (
                    f"已按当前群聊成员（{len(active_members)} 个 Agent：{roster_text}）拆解协作流水线，"
                    "将在独立 Git Worktree 隔离分支中执行，完成后可在右侧审阅 Diff 并决定合并或丢弃。"
                )
            else:
                reply = (
                    f"已按当前群聊成员（{len(active_members)} 个 Agent：{roster_text}）起草好分工计划，"
                    "请先在下方卡片确认分工与目标仓库，点击「批准开跑」后将在隔离分支执行。"
                )
        elif any(kw in user_text for kw in ("改代码", "修", "检查仓库", "codex", "antigravity")):
            ops["suggested_task"] = {
                "title": f"代码任务: {user_text[:22]}",
                "engine": "codex",
                "workdir": str(REPO_ROOT),
                "sandbox": "read-only",
                "prompt": user_text,
            }
            reply = "我已为你起草好编程任务单。确认引擎、目标目录和沙箱模式无误后，点击下方「批准执行」即可启动。"
        else:
            reply = (
                f"（离线演示模式）收到你的消息：「{user_text}」。\n"
                "当前使用的是离线演示大脑；你可以在「设置」中随时切换到本机 Antigravity (`agy`)、"
                "Codex (`codex`) 或通用 API 接口，所有白盒记忆和审批流都会真实生效。"
            )

        if memories:
            ops["memories"] = memories

        if memories or "suggested_task" in ops or "collaboration_plan" in ops:
            reply = f"{reply}\n\n<partner_ops>\n{json.dumps(ops, ensure_ascii=False)}\n</partner_ops>"

        return BrainResult(text=reply, engine=self.name, model="mock-local")


class MockAgentRunner(AgentRunner):
    name = "mock"

    def __init__(self) -> None:
        self._cancelled = False

    async def run(
        self,
        prompt: str,
        workdir: str,
        sandbox: str = "workspace-write",
        model: str = "",
    ) -> AsyncIterator[RunnerEvent]:
        steps = [
            ("status", f"[Mock Runner] 已接入目录 {workdir} (沙箱: {sandbox})"),
            ("thought", f"分析任务要求: {prompt[:100]}"),
            ("tool", "扫描工作区目录结构并读取关键文件"),
        ]
        for ev_type, content in steps:
            if self._cancelled:
                yield RunnerEvent(event_type="status", content="任务已被用户中止")
                return
            await asyncio.sleep(0.08)
            yield RunnerEvent(event_type=ev_type, content=content)

        # 在写入沙箱且位于 Git 隔离工作树内时，安全写入演示变更文件以打通 Diff / 合并闭环
        out_msg = "模拟执行完成：只读分析通过，未修改代码文件。"
        target_dir = Path(workdir)
        if sandbox == "workspace-write" and target_dir.exists() and (target_dir / ".git").exists():
            is_worktree_file = (target_dir / ".git").is_file()
            if is_worktree_file:
                notes_file = target_dir / "collab_notes.md"
                stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                snippet = " ".join(prompt.strip().splitlines())[:160]
                entry = f"\n## 协作记录 ({stamp})\n- 摘要: {snippet}\n"
                if notes_file.exists():
                    existing = notes_file.read_text(encoding="utf-8", errors="replace")
                    notes_file.write_text(existing + entry, encoding="utf-8")
                else:
                    notes_file.write_text("# 多智能体协作演练记录\n" + entry, encoding="utf-8")
                yield RunnerEvent(event_type="tool", content="已写入隔离分支演练文件: collab_notes.md")
                out_msg = "隔离分支实现完成：已更新 `collab_notes.md`，等待检查点提交与审查。"
            else:
                out_msg = "模拟执行完成：已保护主工作区，未对真实代码文件做破坏性修改。"

        if self._cancelled:
            yield RunnerEvent(event_type="status", content="任务已被用户中止")
            return
        await asyncio.sleep(0.08)
        yield RunnerEvent(event_type="output", content=out_msg)

    async def cancel(self) -> None:
        self._cancelled = True
