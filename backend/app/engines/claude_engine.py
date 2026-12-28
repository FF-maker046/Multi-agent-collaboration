"""Claude Code CLI (`claude`) 适配器。

封装本机安装的 Anthropic Claude Code CLI，提供单轮对话与流式任务执行。
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from pathlib import Path

from app.config import REPO_ROOT, find_claude_binary
from app.engines.base import AgentRunner, BrainEngine, BrainResult, RunnerEvent, terminate_process_tree


def _require_claude() -> str:
    binary = find_claude_binary()
    if not binary:
        raise RuntimeError(
            "未检测到本机 Claude Code CLI (`claude`)。请先安装 `@anthropic-ai/claude-code` 并完成登录。"
        )
    return binary


def _extract_claude_text(raw: str) -> str:
    text = raw.strip()
    if not text:
        return ""
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return text
    if isinstance(data, dict):
        for key in ("result", "text", "response", "content", "message"):
            val = data.get(key)
            if isinstance(val, str) and val.strip():
                return val.strip()
    return text


def _parse_claude_stream_line(line: str) -> RunnerEvent | None:
    text = line.strip()
    if not text:
        return None
    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        return RunnerEvent(event_type="output", content=text)
    if not isinstance(payload, dict):
        return RunnerEvent(event_type="output", content=text)

    ev_type = str(payload.get("type", "")).lower()
    if ev_type == "system":
        return RunnerEvent(event_type="status", content="Claude Code 会话已启动", raw_json=text)
    if ev_type == "result":
        res = payload.get("result") or ""
        if isinstance(res, str) and res.strip():
            return RunnerEvent(event_type="output", content=res.strip(), raw_json=text)
    if ev_type == "assistant":
        msg = payload.get("message")
        if isinstance(msg, dict):
            content_list = msg.get("content")
            if isinstance(content_list, list):
                texts = [
                    str(item.get("text", ""))
                    for item in content_list
                    if isinstance(item, dict) and item.get("type") == "text"
                ]
                joined = "\n".join(t for t in texts if t.strip()).strip()
                if joined:
                    return RunnerEvent(event_type="output", content=joined, raw_json=text)
    if "error" in ev_type:
        return RunnerEvent(event_type="error", content=str(payload.get("error") or text), raw_json=text)
    return None


class ClaudeBrainEngine(BrainEngine):
    name = "claude"

    async def generate(self, prompt: str, model: str = "") -> BrainResult:
        claude_bin = _require_claude()
        cmd = [claude_bin, "-p", prompt, "--output-format", "json"]
        if model.strip():
            cmd.extend(["--model", model.strip()])

        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=str(REPO_ROOT),
        )
        try:
            stdout_b, stderr_b = await asyncio.wait_for(proc.communicate(), timeout=180.0)
        except asyncio.TimeoutError as exc:
            await terminate_process_tree(proc)
            raise RuntimeError("Claude Code 响应超时（超过 180 秒）。") from exc
        except asyncio.CancelledError:
            await terminate_process_tree(proc)
            raise

        stdout_text = stdout_b.decode("utf-8", errors="replace").strip()
        stderr_text = stderr_b.decode("utf-8", errors="replace").strip()
        if proc.returncode != 0 and not stdout_text:
            raise RuntimeError(f"Claude Code 执行失败 (exit={proc.returncode}): {stderr_text or '未知错误'}")

        reply = _extract_claude_text(stdout_text)
        if not reply:
            raise RuntimeError(stderr_text or "Claude Code 未返回有效输出。")
        return BrainResult(text=reply, engine=self.name, model=model.strip())


class ClaudeAgentRunner(AgentRunner):
    name = "claude"

    def __init__(self) -> None:
        self._proc: asyncio.subprocess.Process | None = None
        self._cancelled = False

    async def run(
        self,
        prompt: str,
        workdir: str,
        sandbox: str = "workspace-write",
        model: str = "",
    ) -> AsyncIterator[RunnerEvent]:
        claude_bin = _require_claude()
        target_dir = Path(workdir).resolve()
        if not target_dir.exists() or not target_dir.is_dir():
            raise RuntimeError(f"工作目录不存在: {workdir}")

        cmd = [claude_bin, "-p", prompt, "--output-format", "stream-json", "--verbose"]
        if sandbox == "read-only":
            cmd.extend(["--permission-mode", "plan"])
        if model.strip():
            cmd.extend(["--model", model.strip()])

        yield RunnerEvent(
            event_type="status",
            content=f"正在启动 Claude Code (目录: {target_dir}, 沙箱: {sandbox})",
        )

        self._proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=str(target_dir),
        )
        assert self._proc.stdout is not None
        assert self._proc.stderr is not None

        while True:
            raw_line = await self._proc.stdout.readline()
            if not raw_line:
                break
            event = _parse_claude_stream_line(raw_line.decode("utf-8", errors="replace"))
            if event is not None:
                yield event

        stderr_data = (await self._proc.stderr.read()).decode("utf-8", errors="replace").strip()
        returncode = await self._proc.wait()

        if self._cancelled:
            yield RunnerEvent(event_type="status", content="任务已被用户中止")
            return
        if returncode != 0:
            raise RuntimeError(stderr_data or f"Claude Code 退出码非零 ({returncode})")

    async def cancel(self) -> None:
        self._cancelled = True
        await terminate_process_tree(self._proc)
