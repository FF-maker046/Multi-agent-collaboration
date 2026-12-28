"""通用自定义本地 CLI Agent 适配器。

允许用户在通讯录中注册任意本机 CLI 编程工具（如 `gemini`、`qwen`、`aider` 等），
通过参数数组安全调用，并支持 `{prompt}` 占位符或 stdin 传参。
"""

from __future__ import annotations

import asyncio
import shlex
import shutil
from collections.abc import AsyncIterator
from pathlib import Path

from app.config import REPO_ROOT
from app.engines.base import AgentRunner, BrainEngine, BrainResult, RunnerEvent, terminate_process_tree


def resolve_cli_executable(command: str) -> str | None:
    raw = (command or "").strip()
    if not raw:
        return None
    direct = Path(raw)
    if direct.exists() and direct.is_file():
        return str(direct)
    for candidate in (raw, f"{raw}.cmd", f"{raw}.exe"):
        found = shutil.which(candidate)
        if found:
            return found
    return None


def _build_cli_args(exe: str, args_template: str, prompt: str) -> tuple[list[str], bool]:
    """构建安全参数数组，返回 (cmd, pass_via_stdin)。"""
    tpl = (args_template or "").strip()
    if not tpl:
        return [exe], True
    parts = shlex.split(tpl, posix=False)
    has_placeholder = any("{prompt}" in p for p in parts)
    cmd = [exe] + [p.replace("{prompt}", prompt) for p in parts]
    return cmd, not has_placeholder


class CustomCliBrainEngine(BrainEngine):
    name = "custom"

    def __init__(self, command: str, args_template: str = "{prompt}", label: str = "custom") -> None:
        self.command = command.strip()
        self.args_template = args_template
        self.label = label

    async def generate(self, prompt: str, model: str = "") -> BrainResult:
        exe = resolve_cli_executable(self.command)
        if not exe:
            raise RuntimeError(f"未检测到自定义 CLI 命令 `{self.command}`，请确认已安装并加入 PATH。")

        cmd, use_stdin = _build_cli_args(exe, self.args_template, prompt)
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdin=asyncio.subprocess.PIPE if use_stdin else None,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=str(REPO_ROOT),
        )
        try:
            stdout_b, stderr_b = await asyncio.wait_for(
                proc.communicate(prompt.encode("utf-8") if use_stdin else None),
                timeout=180.0,
            )
        except asyncio.TimeoutError as exc:
            await terminate_process_tree(proc)
            raise RuntimeError(f"自定义 Agent `{self.label}` 响应超时（超过 180 秒）。") from exc
        except asyncio.CancelledError:
            await terminate_process_tree(proc)
            raise

        stdout_text = stdout_b.decode("utf-8", errors="replace").strip()
        stderr_text = stderr_b.decode("utf-8", errors="replace").strip()
        if proc.returncode != 0 and not stdout_text:
            raise RuntimeError(
                f"自定义 Agent `{self.label}` 执行失败 (exit={proc.returncode}): {stderr_text or '未知错误'}"
            )
        reply = stdout_text or stderr_text
        if not reply:
            raise RuntimeError(f"自定义 Agent `{self.label}` 未返回有效输出。")
        return BrainResult(text=reply, engine=self.name, model=self.command)


class CustomCliAgentRunner(AgentRunner):
    name = "custom"

    def __init__(self, command: str, args_template: str = "{prompt}", label: str = "custom") -> None:
        self.command = command.strip()
        self.args_template = args_template
        self.label = label
        self._proc: asyncio.subprocess.Process | None = None
        self._cancelled = False

    async def run(
        self,
        prompt: str,
        workdir: str,
        sandbox: str = "read-only",
        model: str = "",
    ) -> AsyncIterator[RunnerEvent]:
        exe = resolve_cli_executable(self.command)
        if not exe:
            raise RuntimeError(f"未检测到自定义 CLI 命令 `{self.command}`。")
        target_dir = Path(workdir).resolve()
        cmd, use_stdin = _build_cli_args(exe, self.args_template, prompt)
        yield RunnerEvent(event_type="status", content=f"正在启动自定义 Agent `{self.label}` ({self.command})")

        self._proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdin=asyncio.subprocess.PIPE if use_stdin else None,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=str(target_dir),
        )
        if use_stdin and self._proc.stdin is not None:
            self._proc.stdin.write(prompt.encode("utf-8"))
            await self._proc.stdin.drain()
            self._proc.stdin.close()

        assert self._proc.stdout is not None
        assert self._proc.stderr is not None
        while True:
            raw_line = await self._proc.stdout.readline()
            if not raw_line:
                break
            line = raw_line.decode("utf-8", errors="replace").strip()
            if line:
                yield RunnerEvent(event_type="output", content=line)

        stderr_data = (await self._proc.stderr.read()).decode("utf-8", errors="replace").strip()
        rc = await self._proc.wait()
        if self._cancelled:
            yield RunnerEvent(event_type="status", content="任务已被用户中止")
            return
        if rc != 0:
            raise RuntimeError(stderr_data or f"自定义 CLI 退出码非零 ({rc})")

    async def cancel(self) -> None:
        self._cancelled = True
        await terminate_process_tree(self._proc)
