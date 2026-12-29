from __future__ import annotations

import asyncio
import os
from contextlib import suppress
from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from dataclasses import dataclass


@dataclass
class BrainResult:
    text: str
    engine: str
    model: str = ""


@dataclass
class RunnerEvent:
    event_type: str  # status | thought | tool | output | error
    content: str
    raw_json: str = ""


class BrainEngine(ABC):
    name: str

    @abstractmethod
    async def generate(self, prompt: str, model: str = "") -> BrainResult:
        """Generate a single-turn response from the given prompt."""


class AgentRunner(ABC):
    name: str

    @abstractmethod
    def run(
        self,
        prompt: str,
        workdir: str,
        sandbox: str = "workspace-write",
        model: str = "",
    ) -> AsyncIterator[RunnerEvent]:
        """Run a coding/workspace task and yield structured events."""

    @abstractmethod
    async def cancel(self) -> None:
        """Cancel the running task process if still alive."""


class CliAgentRunner(AgentRunner):
    """A cancellation may arrive during the status event or during OS process creation."""

    def __init__(self) -> None:
        self._proc: asyncio.subprocess.Process | None = None
        self._cancelled = False

    async def _start_process(self, cmd: list[str], cwd: str, *, pipe_input: bool = False) -> bool:
        if self._cancelled:
            return False
        self._proc = await asyncio.create_subprocess_exec(
            *cmd, cwd=cwd,
            stdin=asyncio.subprocess.PIPE if pipe_input else None,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        if self._cancelled:
            await terminate_process_tree(self._proc)
            return False
        return True

    async def cancel(self) -> None:
        self._cancelled = True
        await terminate_process_tree(self._proc)


async def terminate_process_tree(proc: asyncio.subprocess.Process | None) -> None:
    """Terminate a subprocess and its children reliably on Windows and POSIX."""
    if proc is None or proc.returncode is not None:
        return
    if os.name == "nt":
        # taskkill can be blocked even when the parent owns a valid process
        # handle. Do not interpret starting taskkill as successful termination.
        try:
            killer = await asyncio.create_subprocess_exec(
                "taskkill", "/F", "/T", "/PID", str(proc.pid),
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
            try:
                if await asyncio.wait_for(killer.wait(), timeout=3) == 0:
                    return
            except asyncio.TimeoutError:
                with suppress(ProcessLookupError):
                    killer.kill()
                await killer.wait()
        except OSError:
            pass
        if proc.returncode is None:
            with suppress(ProcessLookupError):
                proc.kill()
    else:
        proc.terminate()
        try:
            await asyncio.wait_for(proc.wait(), timeout=3.0)
        except asyncio.TimeoutError:
            proc.kill()
