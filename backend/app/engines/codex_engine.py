from __future__ import annotations

import asyncio
import json
import tempfile
from collections.abc import AsyncIterator
from pathlib import Path

from app.config import REPO_ROOT, find_codex_binary
from app.engines.base import AgentRunner, BrainEngine, BrainResult, RunnerEvent, terminate_process_tree


def _require_codex() -> str:
    binary = find_codex_binary()
    if not binary:
        raise RuntimeError("未检测到本机 Codex CLI，请先安装并完成 `codex login` 登录。")
    return binary


def split_codex_model_effort(model_spec: str) -> tuple[str, str]:
    """将 'gpt-6.3-astra@high' 或 '@xhigh' 拆分为 (base_model, reasoning_effort)。"""
    spec = (model_spec or "").strip()
    if not spec:
        return "", ""
    if "@" in spec:
        base, effort = spec.rsplit("@", 1)
        return base.strip(), effort.strip()
    return spec, ""


def _parse_codex_json_line(line: str) -> RunnerEvent | None:
    text = line.strip()
    if not text:
        return None
    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        return RunnerEvent(event_type="output", content=text)

    ev_type = str(payload.get("type", ""))
    if ev_type == "thread.started":
        return RunnerEvent(event_type="status", content="Codex 会话已建立", raw_json=text)
    if ev_type == "turn.started":
        return RunnerEvent(event_type="status", content="Codex 开始分析并执行任务", raw_json=text)
    if ev_type == "turn.completed":
        return RunnerEvent(event_type="status", content="本轮执行完成", raw_json=text)
    if ev_type == "error":
        msg = payload.get("message") or payload.get("error") or text
        return RunnerEvent(event_type="error", content=str(msg), raw_json=text)

    item = payload.get("item")
    if isinstance(item, dict):
        item_type = str(item.get("type", ""))
        if item_type == "reasoning":
            thought = item.get("text") or ""
            if thought:
                return RunnerEvent(event_type="thought", content=str(thought), raw_json=text)
        elif item_type == "command_execution":
            cmd = item.get("command") or ""
            status = item.get("status") or ""
            exit_code = item.get("exit_code")
            if ev_type == "item.started":
                return RunnerEvent(event_type="tool", content=f"执行命令: {cmd}", raw_json=text)
            detail = f"命令完成 (exit={exit_code}): {cmd}"
            output_preview = (item.get("aggregated_output") or "").strip()
            if output_preview:
                detail += f"\n{output_preview[:800]}"
            return RunnerEvent(event_type="tool", content=detail if status else str(cmd), raw_json=text)
        elif item_type == "file_change":
            changes = item.get("changes") or []
            paths = ", ".join(str(c.get("path", "")) for c in changes if isinstance(c, dict))
            return RunnerEvent(event_type="tool", content=f"文件变更: {paths or text}", raw_json=text)
        elif item_type == "agent_message":
            msg = item.get("text") or ""
            if msg:
                return RunnerEvent(event_type="output", content=str(msg), raw_json=text)

    msg = payload.get("message") or payload.get("text")
    if msg:
        return RunnerEvent(event_type="output", content=str(msg), raw_json=text)
    return None


class CodexBrainEngine(BrainEngine):
    name = "codex"

    async def generate(self, prompt: str, model: str = "") -> BrainResult:
        codex_bin = _require_codex()
        with tempfile.NamedTemporaryFile(delete=False, suffix=".txt") as tmp:
            output_path = Path(tmp.name)

        cmd = [
            codex_bin,
            "exec",
            "--sandbox",
            "read-only",
            "--ephemeral",
            "--skip-git-repo-check",
            "--output-last-message",
            str(output_path),
        ]
        base_model, effort = split_codex_model_effort(model)
        if base_model:
            cmd.extend(["--model", base_model])
        if effort:
            cmd.extend(["-c", f"model_reasoning_effort={effort}"])
        cmd.append("-")

        proc: asyncio.subprocess.Process | None = None
        try:
            proc = await asyncio.create_subprocess_exec(
                *cmd,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=str(REPO_ROOT),
            )
            stdout_b, stderr_b = await asyncio.wait_for(
                proc.communicate(prompt.encode("utf-8")),
                timeout=180.0,
            )
            file_text = output_path.read_text(encoding="utf-8", errors="replace").strip() if output_path.exists() else ""
            if proc.returncode != 0 and not file_text:
                err_msg = stderr_b.decode("utf-8", errors="replace").strip() or stdout_b.decode(
                    "utf-8", errors="replace"
                ).strip()
                raise RuntimeError(f"Codex 执行失败 (exit={proc.returncode}): {err_msg or '未知错误'}")

            reply = file_text or stdout_b.decode("utf-8", errors="replace").strip()
            if not reply:
                raise RuntimeError("Codex 未返回有效文本输出。")
            return BrainResult(text=reply, engine=self.name, model=model.strip())
        except asyncio.TimeoutError as exc:
            await terminate_process_tree(proc)
            raise RuntimeError("Codex 响应超时（超过 180 秒）。") from exc
        except asyncio.CancelledError:
            await terminate_process_tree(proc)
            raise
        finally:
            if output_path.exists():
                output_path.unlink(missing_ok=True)


class CodexAgentRunner(AgentRunner):
    name = "codex"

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
        codex_bin = _require_codex()
        target_dir = Path(workdir).resolve()
        if not target_dir.exists() or not target_dir.is_dir():
            raise RuntimeError(f"工作目录不存在: {workdir}")

        cmd = [
            codex_bin,
            "exec",
            "--cd",
            str(target_dir),
            "--sandbox",
            sandbox,
            "--skip-git-repo-check",
            "--json",
        ]
        if sandbox == "workspace-write":
            cmd.append("--full-auto")
        base_model, effort = split_codex_model_effort(model)
        if base_model:
            cmd.extend(["--model", base_model])
        if effort:
            cmd.extend(["-c", f"model_reasoning_effort={effort}"])
        cmd.append("-")

        yield RunnerEvent(event_type="status", content=f"正在启动 Codex (目录: {target_dir}, 沙箱: {sandbox})")

        self._proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=str(target_dir),
        )
        assert self._proc.stdin is not None
        assert self._proc.stdout is not None
        assert self._proc.stderr is not None

        self._proc.stdin.write(prompt.encode("utf-8"))
        await self._proc.stdin.drain()
        self._proc.stdin.close()

        while True:
            raw_line = await self._proc.stdout.readline()
            if not raw_line:
                break
            line = raw_line.decode("utf-8", errors="replace")
            event = _parse_codex_json_line(line)
            if event is not None:
                yield event

        stderr_data = (await self._proc.stderr.read()).decode("utf-8", errors="replace").strip()
        returncode = await self._proc.wait()

        if self._cancelled:
            yield RunnerEvent(event_type="status", content="任务已被用户中止")
            return
        if returncode != 0:
            raise RuntimeError(stderr_data or f"Codex 退出码非零 ({returncode})")

    async def cancel(self) -> None:
        self._cancelled = True
        await terminate_process_tree(self._proc)
