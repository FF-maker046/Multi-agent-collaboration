from __future__ import annotations

import subprocess

from app.config import PartnerSettings, find_agy_binary, find_codex_binary
from app.engines.agy_engine import AgyAgentRunner, AgyBrainEngine
from app.engines.base import AgentRunner, BrainEngine
from app.engines.codex_engine import CodexAgentRunner, CodexBrainEngine
from app.engines.mock_engine import MockAgentRunner, MockBrainEngine
from app.engines.openai_engine import OpenAICompatBrainEngine
from app.schemas import BinaryStatus


def _probe_version(binary_path: str | None) -> str | None:
    if not binary_path:
        return None
    try:
        proc = subprocess.run(
            [binary_path, "--version"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=5,
        )
        out = (proc.stdout or proc.stderr or "").strip().splitlines()
        return out[0].strip() if out else "installed"
    except Exception:
        return "installed"


def detect_binaries() -> tuple[BinaryStatus, BinaryStatus]:
    codex_path = find_codex_binary()
    agy_path = find_agy_binary()
    codex_status = BinaryStatus(
        installed=codex_path is not None,
        path=codex_path,
        version=_probe_version(codex_path),
    )
    agy_status = BinaryStatus(
        installed=agy_path is not None,
        path=agy_path,
        version=_probe_version(agy_path),
    )
    return codex_status, agy_status


def create_brain_engine(settings: PartnerSettings) -> tuple[BrainEngine, str]:
    engine_name = settings.brain_engine
    if engine_name == "agy":
        return AgyBrainEngine(), settings.agy_model
    if engine_name == "codex":
        return CodexBrainEngine(), settings.codex_model
    if engine_name == "openai":
        return (
            OpenAICompatBrainEngine(
                base_url=settings.openai_base_url,
                api_key=settings.openai_api_key,
                default_model=settings.openai_model,
            ),
            settings.openai_model,
        )
    return MockBrainEngine(), "mock-local"


def create_agent_runner(engine_name: str) -> AgentRunner:
    if engine_name == "codex":
        return CodexAgentRunner()
    if engine_name == "agy":
        return AgyAgentRunner()
    if engine_name == "mock":
        return MockAgentRunner()
    raise ValueError(f"不支持的任务执行引擎: {engine_name}")
