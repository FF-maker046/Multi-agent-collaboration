from __future__ import annotations

import asyncio
import json
import re
from collections.abc import AsyncIterator
from pathlib import Path

from app.config import REPO_ROOT, find_agy_binary
from app.engines.base import AgentRunner, BrainEngine, BrainResult, RunnerEvent, terminate_process_tree


def _require_agy() -> str:
    binary = find_agy_binary()
    if not binary:
        raise RuntimeError(
            "未检测到 Antigravity CLI (`agy`)。请在 PowerShell 运行 "
            "`irm https://antigravity.google/cli/install.ps1 | iex` 安装后执行 `agy` 登录。"
        )
    return binary


def _extract_agy_json_text(raw: str) -> str:
    text = raw.strip()
    if not text:
        return ""
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return text

    if isinstance(data, dict):
        for key in ("result", "response", "text", "output", "content", "message"):
            val = data.get(key)
            if isinstance(val, str) and val.strip():
                return val.strip()
        # Handle nested assistant payload shapes
        candidates = data.get("candidates")
        if isinstance(candidates, list) and candidates:
            return json.dumps(candidates[0], ensure_ascii=False)
    return text


def _parse_agy_stream_line(line: str) -> RunnerEvent | None:
    text = line.strip()
    if not text:
        return None
    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        return RunnerEvent(event_type="output", content=text)

    if not isinstance(payload, dict):
        return RunnerEvent(event_type="output", content=text)

    ev_type = str(payload.get("type", payload.get("event", ""))).lower()
    if "thought" in ev_type or "reason" in ev_type:
        content = payload.get("text") or payload.get("delta") or payload.get("content") or ""
        if content:
            return RunnerEvent(event_type="thought", content=str(content), raw_json=text)
    if "tool" in ev_type:
        tool_name = payload.get("name") or payload.get("tool") or "tool"
        args = payload.get("args") or payload.get("input") or ""
        return RunnerEvent(event_type="tool", content=f"调用工具 {tool_name}: {args}", raw_json=text)
    if "error" in ev_type:
        err = payload.get("error") or payload.get("message") or text
        return RunnerEvent(event_type="error", content=str(err), raw_json=text)

    for key in ("text", "delta", "result", "response", "content", "message"):
        val = payload.get(key)
        if isinstance(val, str) and val.strip():
            return RunnerEvent(event_type="output", content=val.strip(), raw_json=text)
    return None


async def list_agy_models() -> list[str]:
    """Query available models from local `agy models` command."""
    agy_bin = find_agy_binary()
    if not agy_bin:
        return []
    proc = await asyncio.create_subprocess_exec(
        agy_bin,
        "models",
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        stdout_b, _ = await asyncio.wait_for(proc.communicate(), timeout=20.0)
    except asyncio.TimeoutError:
        await terminate_process_tree(proc)
        return []
    if proc.returncode != 0:
        return []
    lines = stdout_b.decode("utf-8", errors="replace").splitlines()
    models: list[str] = []
    for line in lines:
        cleaned = re.sub(r"^[-*\s]+", "", line).strip()
        if not cleaned or cleaned.lower().startswith(("available", "model", "name", "---")):
            continue
        token = cleaned.split()[0]
        if token and token not in models:
            models.append(token)
    return models


class AgyBrainEngine(BrainEngine):
    name = "agy"

    async def generate(self, prompt: str, model: str = "") -> BrainResult:
        agy_bin = _require_agy()
        cmd = [
            agy_bin,
            "--print",
            prompt,
            "--output-format",
            "json",
            "--disable-slash-commands",
        ]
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
            raise RuntimeError("Antigravity CLI 响应超时（超过 180 秒）。") from exc
        except asyncio.CancelledError:
            await terminate_process_tree(proc)
            raise

        stdout_text = stdout_b.decode("utf-8", errors="replace").strip()
        stderr_text = stderr_b.decode("utf-8", errors="replace").strip()
        if proc.returncode != 0 and not stdout_text:
            raise RuntimeError(f"Antigravity CLI 执行失败 (exit={proc.returncode}): {stderr_text or '未知错误'}")

        reply = _extract_agy_json_text(stdout_text)
        if not reply:
            raise RuntimeError(stderr_text or "Antigravity CLI 未返回有效输出。")
        return BrainResult(text=reply, engine=self.name, model=model.strip())


class AgyAgentRunner(AgentRunner):
    name = "agy"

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
        agy_bin = _require_agy()
        target_dir = Path(workdir).resolve()
        if not target_dir.exists() or not target_dir.is_dir():
            raise RuntimeError(f"工作目录不存在: {workdir}")

        mode = "plan" if sandbox == "read-only" else "accept-edits"
        cmd = [
            agy_bin,
            "--print",
            prompt,
            "--output-format",
            "stream-json",
            "--mode",
            mode,
        ]
        if model.strip():
            cmd.extend(["--model", model.strip()])

        yield RunnerEvent(
            event_type="status",
            content=f"正在启动 Antigravity CLI (目录: {target_dir}, 模式: {mode})",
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
            event = _parse_agy_stream_line(raw_line.decode("utf-8", errors="replace"))
            if event is not None:
                yield event

        stderr_data = (await self._proc.stderr.read()).decode("utf-8", errors="replace").strip()
        returncode = await self._proc.wait()

        if self._cancelled:
            yield RunnerEvent(event_type="status", content="任务已被用户中止")
            return
        if returncode != 0:
            raise RuntimeError(stderr_data or f"Antigravity CLI 退出码非零 ({returncode})")

    async def cancel(self) -> None:
        self._cancelled = True
        await terminate_process_tree(self._proc)
