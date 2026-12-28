"""V1.1 专项优化单元测试：健康检查标识、模型目录 TTL 缓存与 CLI 取消清理。"""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock

import httpx
import pytest

from app.engines import agy_engine, claude_engine, codex_engine, custom_cli_engine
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
        assert data["version"] == "1.1.0"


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
