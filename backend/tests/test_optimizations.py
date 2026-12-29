"""V1.1 专项优化单元测试：健康检查标识、模型目录 TTL 缓存与 CLI 取消清理。"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import httpx
import pytest

from app.config import APP_VERSION
from app.engines import agy_engine, base, claude_engine, codex_engine, custom_cli_engine
from app.main import create_app
from app.services import agent_service


@pytest.mark.asyncio
async def test_health_endpoint_contains_app_identifier():
    app = create_app()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        resp = await client.get("/api/health")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "ok"
        assert data["app"] == "multi-agent-collab"
        assert data["version"] == APP_VERSION


def test_desktop_and_web_versions_match_backend():
    root = Path(__file__).resolve().parents[2]
    web = root / "web"
    manifest = json.loads((web / "package.json").read_text(encoding="utf-8"))
    lock = json.loads((web / "package-lock.json").read_text(encoding="utf-8"))
    assert manifest["version"] == lock["version"] == lock["packages"][""]["version"] == APP_VERSION
    assert manifest["name"] == lock["name"] == lock["packages"][""]["name"]
    assert f" V{APP_VERSION}</title>" in (web / "index.html").read_text(encoding="utf-8")
    assert f'#define AppVersion "{APP_VERSION}"' in (root / "desktop/installer.iss").read_text(encoding="utf-8")


@pytest.mark.asyncio
async def test_model_catalog_ttl_cache_and_invalidation(monkeypatch: pytest.MonkeyPatch):
    agent_service.invalidate_model_catalog_cache()
    calls = {"count": 0}

    async def fake_list_agy_models() -> list[str]:
        calls["count"] += 1
        return ["gemini-2.5-pro-low", "gemini-2.5-pro-high"]

    monkeypatch.setattr(agent_service, "find_agy_binary", lambda: "agy")
    monkeypatch.setattr(agent_service, "list_agy_models", fake_list_agy_models)

    first = await agent_service.get_model_catalog()
    second = await agent_service.get_model_catalog()
    assert calls["count"] == 1
    assert first.engines["agy"].models[0].id == "gemini-2.5-pro"
    assert second.engines["agy"].models[0].efforts == ["low", "high"]

    # force_refresh=True 强制穿透缓存
    await agent_service.get_model_catalog(force_refresh=True)
    assert calls["count"] == 2

    # 通过 PUT /api/system/settings 自动触发缓存失效
    app = create_app()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        resp = await client.put("/api/system/settings", json={"max_concurrent_agents": 3})
        assert resp.status_code == 200
        r_models = await client.get("/api/system/models")
        assert r_models.status_code == 200
    assert calls["count"] == 3


class _HangingProc:
    def __init__(self) -> None:
        self.pid = 99999
        self.returncode = None

    async def communicate(self, input: bytes | None = None):
        await asyncio.sleep(10)
        return b"", b""


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("module", "engine_factory", "finder_name"),
    [
        (codex_engine, codex_engine.CodexBrainEngine, "_require_codex"),
        (agy_engine, agy_engine.AgyBrainEngine, "_require_agy"),
        (claude_engine, claude_engine.ClaudeBrainEngine, "_require_claude"),
        (
            custom_cli_engine,
            lambda: custom_cli_engine.CustomCliBrainEngine(command="demo-cli"),
            "resolve_cli_executable",
        ),
    ],
)
async def test_cli_brain_engine_terminates_process_tree_on_cancel(
    monkeypatch: pytest.MonkeyPatch,
    module,
    engine_factory,
    finder_name: str,
):
    fake_proc = _HangingProc()
    killed = AsyncMock()

    monkeypatch.setattr(module, finder_name, lambda *args, **kwargs: "fake-bin")
    monkeypatch.setattr(
        asyncio,
        "create_subprocess_exec",
        AsyncMock(return_value=fake_proc),
    )
    monkeypatch.setattr(module, "terminate_process_tree", killed)

    engine = engine_factory()
    task = asyncio.create_task(engine.generate("hello"))
    await asyncio.sleep(0.05)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task

    killed.assert_awaited_once_with(fake_proc)


@pytest.mark.asyncio
@pytest.mark.parametrize("taskkill_result", [1, FileNotFoundError("taskkill")])
async def test_windows_cancel_falls_back_to_owned_process_handle(monkeypatch, taskkill_result):
    proc = Mock(pid=42, returncode=None)
    killer = SimpleNamespace(wait=AsyncMock(return_value=taskkill_result))
    spawn = AsyncMock(return_value=killer)
    if isinstance(taskkill_result, Exception):
        spawn.side_effect = taskkill_result
    monkeypatch.setattr(base, "os", SimpleNamespace(name="nt"))
    monkeypatch.setattr(asyncio, "create_subprocess_exec", spawn)
    await base.terminate_process_tree(proc)
    proc.kill.assert_called_once_with()


@pytest.mark.asyncio
@pytest.mark.parametrize("cancel_during_spawn", [False, True])
async def test_cli_runner_cannot_start_late_after_cancel(tmp_path, monkeypatch, cancel_during_spawn):
    runner = codex_engine.CodexAgentRunner()
    proc = Mock(returncode=None)
    killed = AsyncMock()

    async def spawn(*args, **kwargs):
        await runner.cancel()
        return proc

    create = AsyncMock(side_effect=spawn)
    monkeypatch.setattr(codex_engine, "_require_codex", lambda: "fake")
    monkeypatch.setattr(asyncio, "create_subprocess_exec", create)
    monkeypatch.setattr(base, "terminate_process_tree", killed)
    events = runner.run(prompt="test", workdir=str(tmp_path))
    assert (await anext(events)).event_type == "status"
    if not cancel_during_spawn:
        await runner.cancel()
    assert [event async for event in events] == []
    if cancel_during_spawn:
        killed.assert_awaited_with(proc)
        proc.stdin.write.assert_not_called()
    else:
        create.assert_not_awaited()
