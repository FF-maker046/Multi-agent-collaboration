"""Regression coverage for SOP dispatch, approvals and cancellation."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import httpx
import pytest
import pytest_asyncio

from app.config import load_settings
from app.db import db_session
from app.main import create_app
from app.orchestration.messages import parse_collaboration_plan
from app.services import collab_service, task_service


@pytest_asyncio.fixture
async def client():
    transport = httpx.ASGITransport(app=create_app())
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as http:
        yield http


def step(**changes):
    return {"title": "检查代码", "prompt": "检查 {goal}", "role": "coder", **changes}


def plan(**changes):
    return {
        "title": "演练", "goal": "预览", "mode": "plan_first",
        "steps": [step(engine="mock")], **changes,
    }


@pytest.mark.parametrize("steps", [
    [step(depends_on=[2]), step(depends_on=[1])],
    [step(depends_on=[0])],
    [step(depends_on=["invalid"])],
    [step(prompt=""), step(depends_on=[1])],
    [step()] * 25,
])
def test_generated_plans_do_not_silently_drop_steps_or_dependencies(steps):
    with pytest.raises(ValueError):
        parse_collaboration_plan(plan(steps=steps), default_engine="mock", default_workdir=".")


@pytest.mark.asyncio
@pytest.mark.parametrize("engine", ["openai", "custom"])
async def test_chat_only_engines_blocked_before_writes_and_approval(client, engine):
    original = load_settings().default_task_engine
    for url, body in [
        ("/api/system/settings", {"default_task_engine": engine}),
        ("/api/tasks", step(engine=engine)),
        ("/api/collab/runs", plan(steps=[step(engine="mock"), step(engine=engine)])),
    ]:
        resp = await client.request("PUT" if "settings" in url else "POST", url, json=body)
        assert resp.status_code == 400
        assert engine in resp.json()["detail"]
    assert load_settings().default_task_engine == original
    assert not task_service.list_tasks()
    assert not collab_service.list_runs()

    # Simulate a pending task and plan created by a previous version.
    task_id = (await client.post("/api/tasks", json=step(engine="mock"))).json()["id"]
    run_id = (await client.post("/api/collab/runs", json=plan())).json()["run"]["id"]
    with db_session() as conn:
        conn.execute("UPDATE tasks SET engine=? WHERE id=?", (engine, task_id))
        conn.execute("UPDATE collab_steps SET engine=? WHERE run_id=?", (engine, run_id))
    assert (await client.post(f"/api/tasks/{task_id}/approve")).status_code == 400
    assert (await client.post(f"/api/collab/runs/{run_id}/start")).status_code == 400
    assert task_service.get_task(task_id).status == "pending_approval"
    assert collab_service.get_run(run_id).status == "planned"


@pytest.mark.asyncio
@pytest.mark.parametrize(("steps", "expected"), [
    ([step(depends_on=[2]), step(depends_on=[1])], "循环依赖"),
    ([step(depends_on=[1])], "循环依赖"),
    ([step(depends_on=[3])], "不存在"),
    ([step()] * 25, "24"),
])
async def test_invalid_dependencies_never_create_or_replace_a_plan(client, steps, expected):
    wf = (await client.post("/api/workflows", json={"name": "原模板", "steps": [step()]})).json()
    for resp in [
        await client.post("/api/workflows", json={"name": "无效计划", "steps": steps}),
        await client.put(f"/api/workflows/{wf['id']}", json={"steps": steps}),
        await client.post("/api/collab/runs", json=plan(steps=steps)),
    ]:
        assert resp.status_code == 400
        assert expected in resp.json()["detail"]
    preview = (await client.get(f"/api/workflows/{wf['id']}/preview")).json()
    assert preview["steps"] == wf["steps"]
    assert not collab_service.list_runs()


@pytest.mark.asyncio
@pytest.mark.parametrize(("engine", "reason"), [("openai", "不支持"), ("mock", "只读成员")])
async def test_preview_respects_member_permissions_and_explicit_fallback(client, engine, reason):
    await client.put("/api/system/settings", json={
        "default_task_engine": "mock", "default_verify_command": "echo default",
    })
    conv = (await client.post("/api/conversations", json={"members": [{
        "role": "coder", "display_name": "审阅员", "sandbox": "read-only",
        "engine": engine, "model": "member-model",
    }]})).json()
    wf = (await client.post("/api/workflows", json={
        "name": "成员测试", "verify_command": "echo template",
        "steps": [step(), step(engine="claude", model="fixed", sandbox="read-only", depends_on=[1])],
    })).json()
    url = f"/api/workflows/{wf['id']}"
    body = {"goal": "变更", "mode": "plan_first", "conversation_id": conv["id"]}
    query = {"conversation_id": conv["id"]}
    preview = (await client.get(f"{url}/preview", params=query)).json()
    first, pinned = preview["assignments"]
    assert (first["engine"], first["source"], first["model"]) == (engine, "审阅员", "member-model")
    assert reason in first["issue"]
    assert pinned == {"source": "模板", "engine": "claude", "model": "fixed", "issue": ""}
    assert preview["verify_command"] == "echo template"
    assert preview["default_verify_command"] == "echo default"
    assert (await client.post(f"{url}/run", json=body)).status_code == 400
    assert not collab_service.list_runs()
    assert not (await client.get(f"/api/conversations/{conv['id']}/messages")).json()
    fallback = (await client.get(f"{url}/preview", params={**query, "use_members": False})).json()
    assert fallback["assignments"][0] == {
        "source": "默认引擎", "engine": "mock", "model": "", "issue": "",
    }
    resp = await client.post(f"{url}/run", json={
        **body, "use_members": False, "expected_preview": fallback, "verify_command": "",
    })
    assert resp.status_code == 200
    run = resp.json()
    assert run["run"]["verify_command"] == "echo default"
    assert run["run"]["status"] == "planned"
    assert [s["engine"] for s in run["steps"]] == ["mock", "claude"]
    assert run["steps"][0]["prompt"] == "检查 变更"


@pytest.mark.asyncio
@pytest.mark.parametrize("change", ["engine", "verification", "prompt"])
async def test_stale_preview_refuses_dispatch(client, change):
    await client.put("/api/system/settings", json={"default_task_engine": "mock"})
    wf = (await client.post("/api/workflows", json={"name": "预览", "steps": [step()]})).json()
    url = f"/api/workflows/{wf['id']}"
    preview = (await client.get(f"{url}/preview")).json()
    if change == "prompt":
        await client.put(url, json={"steps": [step(prompt="新提示词")]})
    else:
        update = {"default_task_engine": "claude"} if change == "engine" else {"default_verify_command": "echo changed"}
        await client.put("/api/system/settings", json=update)
    resp = await client.post(f"{url}/run", json={"goal": "核对", "mode": "plan_first", "expected_preview": preview})
    assert resp.status_code == 400
    assert "已变更" in resp.json()["detail"]
    assert not collab_service.list_runs()


@pytest.mark.asyncio
async def test_runner_init_failure_is_reported_and_cancel_before_dispatch_skips_runner(client, monkeypatch):
    factory = Mock(side_effect=RuntimeError("runner unavailable"))
    monkeypatch.setattr(task_service, "create_agent_runner", factory)
    task_id = (await client.post("/api/tasks", json=step(engine="mock"))).json()["id"]
    await task_service.approve_task(task_id)
    task = await task_service.wait_for_task(task_id)
    assert task.status == "failed" and task.error == "runner unavailable"
    assert task_service.get_task_events(task_id)[-1].event_type == "error"
    assert task_id not in task_service._active_runners

    task_id = (await client.post("/api/tasks", json=step(engine="mock"))).json()["id"]
    await task_service.approve_task(task_id)
    await task_service.cancel_task(task_id)
    assert (await task_service.wait_for_task(task_id)).status == "cancelled"
    factory.assert_called_once_with("mock")


@pytest.mark.asyncio
async def test_live_updates_and_preservation_of_older_unresolved_items(client, monkeypatch):
    tasks = AsyncMock()
    runs = AsyncMock()
    monkeypatch.setattr(task_service, "_subscribers", {"*": {tasks}})
    monkeypatch.setattr(collab_service, "_collab_subscribers", {"*": {runs}})
    conv = (await client.post("/api/conversations", json={"title": "测试"})).json()["id"]
    old = (await client.post("/api/collab/runs", json=plan(conversation_id=conv))).json()
    pending = (await client.post("/api/tasks", json=step(engine="mock"))).json()
    runs.send_json.assert_awaited_once_with({"kind": "update", "run_id": old["run"]["id"], "detail": old})
    tasks.send_json.assert_awaited_once_with({"kind": "status", "task_id": pending["id"], "task": pending})
    new = (await client.post("/api/collab/runs", json=plan())).json()
    other = (await client.post("/api/tasks", json=step(engine="mock"))).json()
    await collab_service.cancel_collab_run(new["run"]["id"])
    await task_service.reject_task(other["id"])
    assert len(collab_service.list_runs(limit=1)) == len(task_service.list_tasks(limit=1)) == 1
    assert [r.id for r in collab_service.list_runs(limit=1, include_open=True)] == [new["run"]["id"], old["run"]["id"]]
    assert [t.id for t in task_service.list_tasks(limit=1, include_open=True)] == [other["id"], pending["id"]]
    assert [r.id for r in collab_service.list_runs(conv, include_open=True)] == [old["run"]["id"]]
    await collab_service.cancel_collab_run(old["run"]["id"])
    assert len(collab_service.list_runs(limit=1, include_open=True)) == 1


@pytest.mark.asyncio
async def test_cancel_wakes_queued_step_without_launching_runner(client, tmp_path, monkeypatch):
    queued = asyncio.Event()

    class TrackedCondition(asyncio.Condition):
        async def wait(self):
            queued.set()
            return await super().wait()

    factory = Mock(side_effect=AssertionError("cancelled runner was launched"))
    worktree = SimpleNamespace(repo_root=str(tmp_path), base_branch="main", branch_name="demo", worktree_path=str(tmp_path))
    monkeypatch.setattr(collab_service.worktree_service, "create_isolated_worktree", AsyncMock(return_value=worktree))
    monkeypatch.setattr(collab_service, "_slot_condition", TrackedCondition())
    capacity = load_settings().max_concurrent_agents
    monkeypatch.setattr(collab_service, "_running_slots", capacity)
    monkeypatch.setattr(collab_service, "create_agent_runner", factory)

    resp = await client.post("/api/collab/runs", json=plan(
        mode="auto", steps=[step(engine="mock"), step(engine="mock", depends_on=[1])],
    ))
    run_id = resp.json()["run"]["id"]
    await asyncio.wait_for(queued.wait(), timeout=3)
    await collab_service.cancel_collab_run(run_id)
    final = await collab_service.wait_for_run(run_id, timeout=3)
    assert final.run.status == "cancelled"
    assert [s.status for s in final.steps] == ["cancelled", "cancelled"]
    assert collab_service._running_slots == capacity
    assert run_id not in collab_service._cancelled_runs
    factory.assert_not_called()
