from __future__ import annotations

import asyncio
import os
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


async def terminate_process_tree(proc: asyncio.subprocess.Process | None) -> None:
    """Terminate a subprocess and its children reliably on Windows and POSIX."""
    if proc is None or proc.returncode is not None:
        return
    if os.name == "nt":
        killer = await asyncio.create_subprocess_exec(
            "taskkill",
            "/F",
            "/T",
            "/PID",
            str(proc.pid),
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
        await killer.wait()
    else:
        proc.terminate()
        try:
            await asyncio.wait_for(proc.wait(), timeout=3.0)
        except asyncio.TimeoutError:
            proc.kill()
