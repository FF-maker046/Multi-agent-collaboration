from __future__ import annotations

import asyncio
import json
import re
from collections.abc import AsyncIterator

from app.config import REPO_ROOT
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

        if memories or "suggested_task" in ops:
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
            ("thought", f"分析任务要求: {prompt[:80]}"),
            ("tool", "扫描工作区目录结构并读取关键文件"),
            ("output", "模拟执行完成：所有检查通过，未对真实代码文件做破坏性修改。"),
        ]
        for ev_type, content in steps:
            if self._cancelled:
                yield RunnerEvent(event_type="status", content="任务已被用户中止")
                return
            await asyncio.sleep(0.15)
            yield RunnerEvent(event_type=ev_type, content=content)

    async def cancel(self) -> None:
        self._cancelled = True
