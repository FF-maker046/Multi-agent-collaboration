from __future__ import annotations

import httpx
import pytest

from app.config import APP_VERSION
from app.main import create_app
from app.services import task_service


@pytest.mark.asyncio
async def test_api_end_to_end_chat_memory_and_tasks(tmp_path):
    app = create_app()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        # 1. Health & status
        r = await client.get("/api/health")
        assert r.status_code == 200
        assert r.json()["status"] == "ok"
        assert r.json()["app"] == "multi-agent-collab"

        status_resp = await client.get("/api/system/status")
        assert status_resp.status_code == 200
        status_data = status_resp.json()
        assert status_data["app_name"] == "多智能体自主协作开发平台"
        assert status_data["app_version"] == APP_VERSION
        assert status_data["settings"]["default_collab_mode"] == "auto"

        # 2. Switch brain engine to mock and protect API key masking
        upd = await client.put(
            "/api/system/settings",
            json={
                "brain_engine": "mock",
                "default_task_engine": "mock",
                "openai_api_key": "sk-secret1234567890",
            },
        )
        assert upd.status_code == 200
        upd_data = upd.json()
        assert upd_data["brain_engine"] == "mock"
        assert upd_data["openai_api_key_configured"] is True
        assert "secret1234567890" not in upd_data["openai_api_key_masked"]

        # Updating another field without sending key must preserve the existing key
        upd2 = await client.put("/api/system/settings", json={"openai_model": "gpt-4.1-mini"})
        assert upd2.status_code == 200
        assert upd2.json()["openai_api_key_configured"] is True

        # 3. Persona read/write
        p_resp = await client.put("/api/system/persona", json={"content": "# 测试人设\n言简意赅。"})
        assert p_resp.status_code == 200
        assert "言简意赅" in p_resp.json()["content"]

        # 4. Chat triggers white-box memory extraction
        chat1 = await client.post(
            "/api/chat",
            json={"message": "请记住：以后技术讨论先给代码目录结构再解释原理。"},
        )
        assert chat1.status_code == 200
        c1 = chat1.json()
        conv_id = c1["conversation"]["id"]
        assert "<partner_ops>" not in c1["assistant_message"]["content"]
        assert len(c1["created_memories"]) == 1
        assert c1["created_memories"][0]["layer"] == "profile"

        # 5. Chat triggers pending_approval coding task card
        chat2 = await client.post(
            "/api/chat",
            json={
                "conversation_id": conv_id,
                "message": "帮我检查仓库里的登录接口，准备让 codex 修一下",
            },
        )
        assert chat2.status_code == 200
        c2 = chat2.json()
        assert c2["suggested_task"] is not None
        assert c2["suggested_task"]["status"] == "pending_approval"

        # Verify messages persisted
        msgs = await client.get(f"/api/conversations/{conv_id}/messages")
        assert msgs.status_code == 200
        assert len(msgs.json()) == 4

        # 6. Approve mock task and verify async execution + events
        task_create = await client.post(
            "/api/tasks",
            json={
                "title": "模拟代码巡检",
                "engine": "mock",
                "workdir": str(tmp_path),
                "prompt": "检查核心目录结构",
                "sandbox": "read-only",
            },
        )
        assert task_create.status_code == 200
        task_id = task_create.json()["id"]
        assert task_create.json()["status"] == "pending_approval"

        approve_resp = await client.post(f"/api/tasks/{task_id}/approve")
        assert approve_resp.status_code == 200
        assert approve_resp.json()["status"] == "running"

        finished = await task_service.wait_for_task(task_id, timeout=5.0)
        assert finished is not None
        assert finished.status == "completed"
        assert finished.exit_code == 0

        detail = await client.get(f"/api/tasks/{task_id}")
        assert detail.status_code == 200
        events = detail.json()["events"]
        assert any(ev["event_type"] == "output" for ev in events)

        # 7. Reject a task
        task_reject_src = await client.post(
            "/api/tasks",
            json={
                "title": "待拒绝任务",
                "engine": "mock",
                "workdir": str(tmp_path),
                "prompt": "测试拒绝",
            },
        )
        reject_id = task_reject_src.json()["id"]
        rej = await client.post(f"/api/tasks/{reject_id}/reject")
        assert rej.status_code == 200
        assert rej.json()["status"] == "rejected"
