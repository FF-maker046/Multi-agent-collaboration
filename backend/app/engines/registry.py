from __future__ import annotations

import subprocess

from app.config import (
    PartnerSettings,
    find_agy_binary,
    find_claude_binary,
    find_codex_binary,
    load_settings,
)
from app.engines.agy_engine import AgyAgentRunner, AgyBrainEngine
from app.engines.base import AgentRunner, BrainEngine
from app.engines.claude_engine import ClaudeAgentRunner, ClaudeBrainEngine
from app.engines.codex_engine import CodexAgentRunner, CodexBrainEngine
from app.engines.deepseek_engine import DeepSeekBrainEngine, DeepSeekHarnessRunner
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


def detect_all_binaries() -> tuple[BinaryStatus, BinaryStatus, BinaryStatus]:
    """检测本机 Codex / Antigravity / Claude Code 三大 CLI 安装状态。"""
    codex_status, agy_status = detect_binaries()
    claude_path = find_claude_binary()
    claude_status = BinaryStatus(
        installed=claude_path is not None,
        path=claude_path,
        version=_probe_version(claude_path),
    )
    return codex_status, agy_status, claude_status


def create_brain_engine_by_name(
    engine_name: str,
    settings: PartnerSettings,
    model_override: str = "",
) -> tuple[BrainEngine, str]:
    """按指定引擎名称构造对话大脑，用于 1v1 Agent 直连与 @ 点名路由。"""
    name = (engine_name or "").strip().lower()
    if name == "agy":
        return AgyBrainEngine(), model_override or settings.agy_model
    if name == "codex":
        return CodexBrainEngine(), model_override or settings.codex_model
    if name == "claude":
        return ClaudeBrainEngine(), model_override or settings.claude_model
    if name == "deepseek":
        return (
            DeepSeekBrainEngine(
                base_url=settings.deepseek_base_url,
                api_key=settings.deepseek_api_key,
                default_model=settings.deepseek_model,
            ),
            model_override or settings.deepseek_model,
        )
    if name == "openai":
        return (
            OpenAICompatBrainEngine(
                base_url=settings.openai_base_url,
                api_key=settings.openai_api_key,
                default_model=settings.openai_model,
            ),
            model_override or settings.openai_model,
        )
    return MockBrainEngine(), "mock-local"


def create_brain_engine(settings: PartnerSettings) -> tuple[BrainEngine, str]:
    return create_brain_engine_by_name(settings.brain_engine, settings)


def _deepseek_runner() -> AgentRunner:
    settings = load_settings()
    return DeepSeekHarnessRunner(
        base_url=settings.deepseek_base_url,
        api_key=settings.deepseek_api_key,
        default_model=settings.deepseek_model,
    )


# Chat providers and runnable tasks have different capabilities. Keep
# validation and dispatch on the same registry without launching a CLI.
_RUNNERS = {
    "codex": CodexAgentRunner,
    "agy": AgyAgentRunner,
    "claude": ClaudeAgentRunner,
    "deepseek": _deepseek_runner,
    "mock": MockAgentRunner,
}


def require_task_engine(engine_name: str, context: str = "任务") -> None:
    if engine_name not in _RUNNERS:
        raise ValueError(
            f"{context}使用的 {engine_name} 不支持任务执行，请更换执行引擎（{', '.join(_RUNNERS)}）。"
        )


def create_agent_runner(engine_name: str) -> AgentRunner:
    require_task_engine(engine_name)
    return _RUNNERS[engine_name]()
