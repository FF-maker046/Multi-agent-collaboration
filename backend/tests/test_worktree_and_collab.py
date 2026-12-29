"""多智能体自主协作编排与 Git Worktree 隔离分支端到端测试。

全部测试用例在含空格路径的真实临时 Git 仓库中运行，完整验证：
1. 模式 A（auto）：单聊天框触发 -> 自动创建 Worktree 隔离分支 -> 多 Agent 波次执行并提交检查点 -> 主分支无污染 -> Diff 审阅 -> 一键合并与清理；
2. 模式 B（plan_first）：先停留在 planned 待确认开跑 -> 手动批准开跑 -> 原分支追加修改意见继续迭代 -> 最终安全合并；
3. 主工作区存在未提交改动时的安全拦截（拒绝覆盖合并）；
4. 丢弃分支与 Worktree 清理。
"""

from __future__ import annotations

import asyncio
import os
import subprocess
from pathlib import Path

import httpx
import pytest

from app.main import create_app
from app.services import collab_service


def _init_temp_git_repo(tmp_path: Path) -> Path:
    """创建含空格路径的临时 Git 仓库并初始化 main 分支首提交。"""
    repo_dir = tmp_path / "demo repo"
    repo_dir.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-b", "main"], cwd=repo_dir, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Test User"], cwd=repo_dir, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "test@local"], cwd=repo_dir, check=True, capture_output=True)
    (repo_dir / "README.md").write_text("# Demo Repo\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=repo_dir, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=repo_dir, check=True, capture_output=True)
    return repo_dir


@pytest.mark.asyncio
async def test_cancel_during_verification_cleans_up_process_and_preserves_status(tmp_path: Path):
    repo = _init_temp_git_repo(tmp_path)
    command = "Start-Sleep -Seconds 20" if os.name == "nt" else "sleep 20"
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=create_app()), base_url="http://testserver") as client:
        created = await client.post("/api/collab/runs", json={
            "title": "验收中中止", "goal": "中止", "mode": "auto", "repo_dir": str(repo),
            "verify_command": command,
            "steps": [{"title": "检查", "prompt": "检查", "engine": "mock", "sandbox": "read-only"}],
        })
        run_id = created.json()["run"]["id"]
        async with asyncio.timeout(20):
            while run_id not in collab_service._active_verifications:
                assert collab_service.get_run(run_id).status == "running"
                await asyncio.sleep(0.05)
        proc = collab_service._active_verifications[run_id]
        url = f"/api/collab/runs/{run_id}"
        cancelled = await client.post(f"{url}/cancel")
        assert cancelled.json()["run"]["status"] == "cancelled"
        final = await collab_service.wait_for_run(run_id, timeout=8)
        assert final.run.status == "cancelled"
        assert final.run.verify_exit_code is None
        assert proc.returncode is not None
        assert run_id not in collab_service._active_verifications
        assert (await client.post(f"{url}/discard")).status_code == 200


@pytest.mark.asyncio
async def test_collab_mode_a_auto_worktree_diff_and_merge(tmp_path: Path):
    repo_dir = _init_temp_git_repo(tmp_path)
    app = create_app()
    transport = httpx.ASGITransport(app=app)

    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        # 检查角色注册表
        roles_resp = await client.get("/api/collab/roles")
        assert roles_resp.status_code == 200
        role_ids = {r["role"] for r in roles_resp.json()}
        assert {"planner", "coder", "reviewer", "integrator"}.issubset(role_ids)

        # 切换到 mock 引擎并将默认目录指向临时 Git 仓库（默认模式 A: auto）
        upd = await client.put(
            "/api/system/settings",
            json={
                "brain_engine": "mock",
                "default_task_engine": "mock",
                "default_workdir": str(repo_dir),
                "default_collab_mode": "auto",
                "worktree_auto_cleanup": True,
            },
        )
        assert upd.status_code == 200
        assert upd.json()["default_collab_mode"] == "auto"

        # 通过单聊天框下发多智能体协作需求
        chat_resp = await client.post(
            "/api/chat",
            json={
                "message": "启动多智能体协作：在隔离分支完成功能演练并审查改动",
                "workdir": str(repo_dir),
            },
        )
        assert chat_resp.status_code == 200
        data = chat_resp.json()
        assert data["collab_run"] is not None
        run_id = data["collab_run"]["run"]["id"]
        assert data["collab_run"]["run"]["mode"] == "auto"

        # 等待后台波次协作执行完成
        finished = await collab_service.wait_for_run(run_id, timeout=15.0)
        assert finished is not None
        assert finished.run.status == "awaiting_merge", f"错误: {finished.run.error}"
        assert finished.run.worktree_branch == f"agent-collab/{run_id}"
        assert len(finished.steps) == 3
        assert all(s.status == "completed" for s in finished.steps)
        assert any(s.commit_sha for s in finished.steps if s.sandbox == "workspace-write")

        # 验证主分支工作区未被污染
        assert not (repo_dir / "collab_notes.md").exists()

        # 查看 Diff
        diff_resp = await client.get(f"/api/collab/runs/{run_id}/diff")
        assert diff_resp.status_code == 200
        diff_data = diff_resp.json()
        assert any(f["path"] == "collab_notes.md" for f in diff_data["changed_files"])
        assert "collab_notes.md" in diff_data["diff"]
        assert len(diff_data["commits"]) >= 1

        review = {key: diff_data[key] for key in ("head_sha", "base_sha")}
        url = f"/api/collab/runs/{run_id}"
        assert (await client.post(url + "/merge", json={})).status_code == 409
        for key in review:
            stale = {**review, key: "0" * 40}
            assert (await client.post(url + "/merge", json=stale)).status_code == 409

        wt = Path(finished.run.worktree_path)
        artifact = wt / "artifact.txt"
        artifact.write_text("not reviewed", encoding="utf-8")
        for staged in (False, True):
            if staged:
                subprocess.run(["git", "add", artifact.name], cwd=wt, check=True)
            preview = (await client.get(url + "/diff")).json()
            assert artifact.name in preview["dirty_status"]
            assert (await client.post(url + "/merge", json=review)).status_code == 409
            assert artifact.exists() and not (repo_dir / artifact.name).exists()
        subprocess.run(["git", "restore", "--staged", artifact.name], cwd=wt, check=True)
        artifact.unlink()

        # 安全保护测试：主工作区存在未提交改动时必须拒绝合并
        dirty_file = repo_dir / "dirty.txt"
        dirty_file.write_text("uncommitted", encoding="utf-8")
        blocked_merge = await client.post(f"/api/collab/runs/{run_id}/merge", json=review)
        assert blocked_merge.status_code == 409
        dirty_file.unlink()

        # 一键合并到主分支
        merge_resp = await client.post(f"/api/collab/runs/{run_id}/merge", json=review)
        assert merge_resp.status_code == 200
        merge_data = merge_resp.json()
        assert merge_data["run"]["status"] == "merged"
        assert merge_data["cleaned_up"] is True
        assert merge_data["merge_commit_sha"]

        # 合并后主分支应出现 collab_notes.md 且 worktree 目录已清理
        assert (repo_dir / "collab_notes.md").exists()
        assert not Path(finished.run.worktree_path).exists()


@pytest.mark.asyncio
async def test_collab_mode_b_plan_first_followup_and_discard(tmp_path: Path):
    repo_dir = _init_temp_git_repo(tmp_path)
    app = create_app()
    transport = httpx.ASGITransport(app=app)

    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        await client.put(
            "/api/system/settings",
            json={
                "brain_engine": "mock",
                "default_task_engine": "mock",
                "default_workdir": str(repo_dir),
                "default_collab_mode": "plan_first",
            },
        )

        # 1. 模式 B：先只产出计划，不自动开跑也不创建 worktree
        chat_resp = await client.post(
            "/api/chat",
            json={
                "message": "多agent并行重构演示模块",
                "collab_mode": "plan_first",
                "workdir": str(repo_dir),
            },
        )
        assert chat_resp.status_code == 200
        run_info = chat_resp.json()["collab_run"]["run"]
        run_id = run_info["id"]
        assert run_info["status"] == "planned"
        assert run_info["worktree_branch"] == ""

        # 2. 用户批准开跑
        start_resp = await client.post(f"/api/collab/runs/{run_id}/start")
        assert start_resp.status_code == 200
        assert start_resp.json()["run"]["status"] == "running"

        first_done = await collab_service.wait_for_run(run_id, timeout=15.0)
        assert first_done is not None
        assert first_done.run.status == "awaiting_merge"
        wt_path = Path(first_done.run.worktree_path)
        assert wt_path.exists()

        # 3. 在同一隔离分支追加修改意见继续迭代
        fu_resp = await client.post(
            f"/api/collab/runs/{run_id}/followup",
            json={"feedback": "再补充一条异常处理与边界校验记录", "include_review": True},
        )
        assert fu_resp.status_code == 200
        second_done = await collab_service.wait_for_run(run_id, timeout=15.0)
        assert second_done is not None
        assert second_done.run.status == "awaiting_merge"
        assert len(second_done.steps) == 5

        diff_resp = await client.get(f"/api/collab/runs/{run_id}/diff")
        assert diff_resp.status_code == 200
        assert len(diff_resp.json()["commits"]) >= 2

        # 4. 测试丢弃分支并验证主分支纯净与 worktree 清理
        discard_resp = await client.post(f"/api/collab/runs/{run_id}/discard")
        assert discard_resp.status_code == 200
        assert discard_resp.json()["run"]["status"] == "discarded"
        assert not wt_path.exists()
        assert not (repo_dir / "collab_notes.md").exists()


@pytest.mark.asyncio
async def test_wechat_group_chat_custom_members_and_collab(tmp_path: Path):
    """验证微信式自主选人建群、人数扩编（含重复角色）、系统提示与 @ 点名精准调度。"""
    repo_dir = _init_temp_git_repo(tmp_path)
    app = create_app()
    transport = httpx.ASGITransport(app=app)

    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        # 确认新增的 frontend / backend 角色已注册
        roles_resp = await client.get("/api/collab/roles")
        assert roles_resp.status_code == 200
        role_ids = {r["role"] for r in roles_resp.json()}
        assert {"planner", "coder", "frontend", "backend", "reviewer", "integrator"}.issubset(role_ids)

        await client.put(
            "/api/system/settings",
            json={
                "brain_engine": "mock",
                "default_task_engine": "mock",
                "default_workdir": str(repo_dir),
                "default_collab_mode": "plan_first",
            },
        )

        # 1. 创建 2 人自定义群聊
        conv_resp = await client.post(
            "/api/conversations",
            json={
                "title": "二人极速小组",
                "members": [
                    {"role": "frontend", "display_name": "前端小A", "engine": "mock", "sandbox": "workspace-write"},
                    {"role": "reviewer", "display_name": "审查官", "engine": "mock", "sandbox": "read-only"},
                ],
            },
        )
        assert conv_resp.status_code == 200
        conv_data = conv_resp.json()
        conv_id = conv_data["id"]
        assert conv_data["member_count"] == 2
        assert [m["display_name"] for m in conv_data["members"]] == ["前端小A", "审查官"]

        # 触发协作：必须严格只生成 2 步
        chat_2 = await client.post(
            "/api/chat",
            json={
                "conversation_id": conv_id,
                "message": "发起多智能体协作：优化按钮样式并审查",
                "workdir": str(repo_dir),
                "collab_mode": "plan_first",
            },
        )
        assert chat_2.status_code == 200
        steps_2 = chat_2.json()["collab_run"]["steps"]
        assert len(steps_2) == 2
        assert [s["title"] for s in steps_2] == ["前端小A", "审查官"]

        # 2. 中途扩编群成员为 4 人（含 2 个相同 coder 角色自动区分昵称）
        upd_resp = await client.put(
            f"/api/conversations/{conv_id}/members",
            json={
                "title": "四人协作大群",
                "members": [
                    {"role": "planner", "engine": "mock", "sandbox": "read-only"},
                    {"role": "coder", "engine": "mock", "sandbox": "workspace-write"},
                    {"role": "coder", "engine": "mock", "sandbox": "workspace-write"},
                    {"role": "reviewer", "engine": "mock", "sandbox": "read-only"},
                ],
            },
        )
        assert upd_resp.status_code == 200
        upd_data = upd_resp.json()
        assert upd_data["member_count"] == 4
        assert upd_data["title"] == "四人协作大群"
        coder_names = [m["display_name"] for m in upd_data["members"] if m["role"] == "coder"]
        assert len(coder_names) == 2 and coder_names[0] != coder_names[1]

        # 群消息中应自动出现 system 成员变更提示
        msgs_resp = await client.get(f"/api/conversations/{conv_id}/messages")
        assert msgs_resp.status_code == 200
        assert any(m["role"] == "system" and "共 4 个 Agent" in m["content"] for m in msgs_resp.json())

        # 再次发起协作：必须按 4 人组生成 4 步
        chat_4 = await client.post(
            "/api/chat",
            json={
                "conversation_id": conv_id,
                "message": "多agent并行重构并验证",
                "workdir": str(repo_dir),
                "collab_mode": "plan_first",
            },
        )
        assert chat_4.status_code == 200
        assert len(chat_4.json()["collab_run"]["steps"]) == 4

        # 3. @ 点名单个成员：仅调度被点名成员
        target_name = coder_names[0]
        chat_at = await client.post(
            "/api/chat",
            json={
                "conversation_id": conv_id,
                "message": f"@{target_name} 隔离分支协作修复一个拼写错误",
                "workdir": str(repo_dir),
                "collab_mode": "plan_first",
            },
        )
        assert chat_at.status_code == 200
        steps_at = chat_at.json()["collab_run"]["steps"]
        assert len(steps_at) == 1
        assert steps_at[0]["title"] == target_name


@pytest.mark.asyncio
async def test_real_agents_catalog_rename_and_direct_dm(tmp_path: Path):
    """验证真实 Agent 好友列表、自定义改群名以及 1v1 单聊直连路由。"""
    app = create_app()
    transport = httpx.ASGITransport(app=app)

    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        # 1. /api/agents 返回 5 位真实编程 Agent 好友
        agents_resp = await client.get("/api/system/agents")
        assert agents_resp.status_code == 200
        agent_ids = {a["id"] for a in agents_resp.json()}
        assert {"codex", "agy", "deepseek", "claude", "mock"}.issubset(agent_ids)

        # 2. 创建 1v1 直连 Mock 单聊，并验证即使全局设为 codex 仍直连 mock 回复
        await client.put(
            "/api/system/settings",
            json={"brain_engine": "codex", "default_workdir": str(tmp_path)},
        )
        dm_resp = await client.post(
            "/api/conversations",
            json={
                "title": "Mock 演练",
                "members": [
                    {
                        "agent_key": "mock_1",
                        "role": "mock",
                        "display_name": "Mock 演练",
                        "engine": "mock",
                        "sandbox": "workspace-write",
                    }
                ],
            },
        )
        assert dm_resp.status_code == 200
        conv_id = dm_resp.json()["id"]

        chat_resp = await client.post(
            "/api/chat",
            json={"conversation_id": conv_id, "message": "测试 1v1 直连"},
        )
        assert chat_resp.status_code == 200
        assert chat_resp.json()["engine_used"] == "mock"

        # 3. 自定义修改群名并验证系统提示记录
        ren_resp = await client.patch(
            f"/api/conversations/{conv_id}",
            json={"title": "我的专属测试群"},
        )
        assert ren_resp.status_code == 200
        assert ren_resp.json()["title"] == "我的专属测试群"

        msgs_resp = await client.get(f"/api/conversations/{conv_id}/messages")
        assert msgs_resp.status_code == 200
        assert any("我的专属测试群" in m["content"] and m["role"] == "system" for m in msgs_resp.json())


@pytest.mark.asyncio
async def test_custom_agent_crud_and_direct_chat(tmp_path: Path):
    """验证自定义添加 Agent 的增删改查、API Key 脱敏保留以及 1v1 直连对话。"""
    app = create_app()
    transport = httpx.ASGITransport(app=app)

    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        # 1. 添加一个 OpenAI 兼容 API 自定义 Agent 并校验 Key 脱敏
        c_api = await client.post(
            "/api/system/agents",
            json={
                "name": "Qwen Coder",
                "provider": "openai_compat",
                "base_url": "https://example.invalid/v1",
                "api_key": "sk-qwen-secret-9999",
                "model": "qwen2.5-coder",
                "icon": "cpu",
                "default_sandbox": "workspace-write",
                "description": "通义千问编程助手",
            },
        )
        assert c_api.status_code == 200
        api_agent = c_api.json()
        assert api_agent["is_custom"] is True
        assert api_agent["api_key_configured"] is True
        assert "secret-9999" not in api_agent["api_key_masked"]

        # 更新名称但不传 api_key，必须保留旧 Key
        u_api = await client.put(
            f"/api/system/agents/{api_agent['id']}",
            json={"name": "Qwen Coder Pro"},
        )
        assert u_api.status_code == 200
        assert u_api.json()["name"] == "Qwen Coder Pro"
        assert u_api.json()["api_key_configured"] is True

        # 2. 添加一个复用 mock 引擎 + 专属提示词的自定义分身 Agent，验证 1v1 直连
        c_bi = await client.post(
            "/api/system/agents",
            json={
                "name": "安全审计员",
                "provider": "builtin",
                "base_engine": "mock",
                "icon": "shield",
                "default_sandbox": "read-only",
                "system_prompt": "只从安全与越权风险角度给出审查意见。",
            },
        )
        assert c_bi.status_code == 200
        bi_agent = c_bi.json()

        list_resp = await client.get("/api/system/agents")
        assert list_resp.status_code == 200
        ids = {a["id"] for a in list_resp.json()}
        assert api_agent["id"] in ids and bi_agent["id"] in ids

        await client.put(
            "/api/system/settings",
            json={"brain_engine": "codex", "default_workdir": str(tmp_path)},
        )
        dm = await client.post(
            "/api/conversations",
            json={
                "title": "安全审计员",
                "members": [
                    {
                        "agent_key": f"{bi_agent['id']}_1",
                        "role": bi_agent["id"],
                        "display_name": bi_agent["name"],
                        "engine": "mock",
                        "sandbox": "read-only",
                    }
                ],
            },
        )
        conv_id = dm.json()["id"]
        chat = await client.post(
            "/api/chat",
            json={"conversation_id": conv_id, "message": "帮我审计权限逻辑"},
        )
        assert chat.status_code == 200
        assert chat.json()["engine_used"] == "mock"

        # 3. 删除自定义 Agent
        d1 = await client.delete(f"/api/system/agents/{api_agent['id']}")
        d2 = await client.delete(f"/api/system/agents/{bi_agent['id']}")
        assert d1.status_code == 200 and d2.status_code == 200


@pytest.mark.asyncio
async def test_agent_setup_metadata_custom_path_and_install_whitelist(tmp_path: Path):
    """验证 Agent 名片安装/配置元数据、安装接口白名单与自定义 CLI 路径生效。"""
    app = create_app()
    transport = httpx.ASGITransport(app=app)

    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        # 1. 元数据完整性
        resp = await client.get("/api/system/agents")
        assert resp.status_code == 200
        by_id = {a["id"]: a for a in resp.json()}

        for cli_id in ("codex", "agy", "claude"):
            item = by_id[cli_id]
            assert item["setup_kind"] == "cli"
            assert item["supports_install"] is True
            assert item["install_command"]
            assert item["login_command"]

        assert by_id["deepseek"]["setup_kind"] == "api"
        assert by_id["mock"]["setup_kind"] == "none"

        # 2. 白名单拦截非法安装和登录请求
        for bad_id in ("mock", "deepseek", "not_exist"):
            r_inst = await client.post(f"/api/system/agents/{bad_id}/install")
            assert r_inst.status_code == 400
            r_login = await client.post(f"/api/system/agents/{bad_id}/open-login")
            assert r_login.status_code == 400

        # 3. 自定义 CLI 路径覆写并立即生效
        fake_agy = tmp_path / "fake_agy.cmd"
        fake_agy.write_text("@echo off\necho agy-fake 9.9.9\n", encoding="utf-8")

        put_resp = await client.put(
            "/api/system/settings",
            json={"agy_path": str(fake_agy)},
        )
        assert put_resp.status_code == 200
        assert put_resp.json()["agy_path"] == str(fake_agy)

        after_set = await client.get("/api/system/agents")
        assert after_set.status_code == 200
        agy_after = {a["id"]: a for a in after_set.json()}["agy"]
        assert agy_after["available"] is True
        assert agy_after["binary_path"] == str(fake_agy.resolve())
        assert agy_after["custom_binary_path"] == str(fake_agy)

        # 4. 清除自定义路径
        clear_resp = await client.put("/api/system/settings", json={"agy_path": ""})
        assert clear_resp.status_code == 200
        assert clear_resp.json()["agy_path"] == ""


def test_find_codex_binary_prefers_config_cli_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """验证 find_codex_binary 优先读取 CODEX_HOME/config.toml 的配套 CLI，且手动路径优先级最高。"""
    from app.config import find_codex_binary

    codex_home = tmp_path / "codex_home"
    codex_home.mkdir()
    desktop_cli = tmp_path / "desktop_codex.exe"
    desktop_cli.write_text("fake-desktop", encoding="utf-8")
    manual_cli = tmp_path / "manual_codex.exe"
    manual_cli.write_text("fake-manual", encoding="utf-8")

    (codex_home / "config.toml").write_text(
        f"""
model_reasoning_effort = "ultra"

[mcp_servers.node_repl.env]
CODEX_CLI_PATH = '{desktop_cli}'
""",
        encoding="utf-8",
    )
    monkeypatch.setenv("CODEX_HOME", str(codex_home))

    assert find_codex_binary("") == str(desktop_cli.resolve())
    assert find_codex_binary(str(manual_cli)) == str(manual_cli.resolve())


@pytest.mark.asyncio
async def test_multimember_group_concurrent_replies_no_partner_and_model_update(tmp_path: Path):
    """验证真实多人群聊全员并发回复、不再注入全局 Partner 身份、@ 点名精准路由以及静默修改模型。"""
    from app.config import load_settings
    from app.services import context_builder

    app = create_app()
    transport = httpx.ASGITransport(app=app)

    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        await client.put(
            "/api/system/settings",
            json={"brain_engine": "mock", "default_task_engine": "mock", "default_workdir": str(tmp_path)},
        )

        # 1. 创建 2 人群聊（均绑定具体引擎 mock）
        conv_resp = await client.post(
            "/api/conversations",
            json={
                "title": "双人测试群",
                "members": [
                    {"agent_key": "mock_a", "role": "coder", "display_name": "Mock A", "engine": "mock", "sandbox": "workspace-write"},
                    {"agent_key": "mock_b", "role": "reviewer", "display_name": "Mock B", "engine": "mock", "sandbox": "read-only"},
                ],
            },
        )
        assert conv_resp.status_code == 200
        conv = conv_resp.json()
        conv_id = conv["id"]

        # 校验 prompt 不再强塞 Partner 人设
        settings = load_settings()
        from app.services import chat_service
        members = chat_service.get_conversation_members(conv_id)
        built = context_builder.build_chat_prompt(
            user_message="你好",
            recent_messages=[],
            settings=settings,
            group_members=members,
            active_member=members[0],
        )
        assert "你是 **Partner**" not in built
        assert "请直接以 Partner 身份" not in built
        assert "Mock A" in built

        # 2. 不 @ 人直接发消息 -> 2 位成员均应各自回复
        r_all = await client.post(
            "/api/chat",
            json={"conversation_id": conv_id, "message": "你好"},
        )
        assert r_all.status_code == 200
        data_all = r_all.json()
        replies = data_all["assistant_messages"]
        assert len(replies) == 2
        assert [m["meta"]["sender_name"] for m in replies] == ["Mock A", "Mock B"]

        # 3. @Mock B 你好 -> 仅 Mock B 回复
        r_at = await client.post(
            "/api/chat",
            json={"conversation_id": conv_id, "message": "@Mock B 你好"},
        )
        assert r_at.status_code == 200
        at_replies = r_at.json()["assistant_messages"]
        assert len(at_replies) == 1
        assert at_replies[0]["meta"]["sender_name"] == "Mock B"

        # 4. silent=True 仅改模型，不应产生「群成员已更新」系统消息
        msgs_before = (await client.get(f"/api/conversations/{conv_id}/messages")).json()
        upd = await client.put(
            f"/api/conversations/{conv_id}/members",
            json={
                "silent": True,
                "members": [
                    {"agent_key": "mock_a", "role": "coder", "display_name": "Mock A", "engine": "mock", "model": "gpt-5.4", "sandbox": "workspace-write"},
                    {"agent_key": "mock_b", "role": "reviewer", "display_name": "Mock B", "engine": "mock", "model": "deepseek-reasoner", "sandbox": "read-only"},
                ],
            },
        )
        assert upd.status_code == 200
        assert [m["model"] for m in upd.json()["members"]] == ["gpt-5.4", "deepseek-reasoner"]
        msgs_after = (await client.get(f"/api/conversations/{conv_id}/messages")).json()
        assert len(msgs_after) == len(msgs_before)


@pytest.mark.asyncio
async def test_model_catalog_grouping_and_codex_effort_split(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    """验证 Codex models_cache 读取、agy 按基础模型归组及 model@effort 拆分。"""
    import json
    from app.engines.codex_engine import split_codex_model_effort
    from app.services.agent_service import _group_agy_models

    # 1. split_codex_model_effort
    assert split_codex_model_effort("") == ("", "")
    assert split_codex_model_effort("gpt-6.3-astra") == ("gpt-6.3-astra", "")
    assert split_codex_model_effort("gpt-6.3-astra@high") == ("gpt-6.3-astra", "high")
    assert split_codex_model_effort("@xhigh") == ("", "xhigh")

    # 2. _group_agy_models
    grouped = _group_agy_models(
        [
            "gemini-4-neon-high",
            "gemini-4-neon-low",
            "gemini-4-neon-medium",
            "gemini-4-neon-xhigh",
            "gemini-pro-orchestrator",
        ]
    )
    assert len(grouped) == 2
    assert grouped[0].id == "gemini-4-neon"
    assert grouped[0].effort_mode == "suffix"
    assert grouped[0].efforts == ["low", "medium", "high", "xhigh"]
    assert grouped[0].effort_map["high"] == "gemini-4-neon-high"
    assert grouped[1].id == "gemini-pro-orchestrator"
    assert grouped[1].effort_mode == "none"

    # 3. GET /api/system/models 过滤 visibility == "list"
    codex_home = tmp_path / "codex_home_models"
    codex_home.mkdir()
    (codex_home / "config.toml").write_text(
        'model = "gpt-6.3-astra"\nmodel_reasoning_effort = "ultra"\n',
        encoding="utf-8",
    )
    (codex_home / "models_cache.json").write_text(
        json.dumps(
            {
                "models": [
                    {
                        "slug": "gpt-6.3-astra",
                        "display_name": "GPT-6.3-Astra",
                        "visibility": "list",
                        "default_reasoning_level": "low",
                        "supported_reasoning_levels": [{"effort": "low"}, {"effort": "high"}, {"effort": "ultra"}],
                    },
                    {
                        "slug": "gpt-hidden-internal",
                        "display_name": "Hidden",
                        "visibility": "hide",
                        "default_reasoning_level": "medium",
                        "supported_reasoning_levels": [{"effort": "medium"}],
                    },
                ]
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("CODEX_HOME", str(codex_home))

    app = create_app()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        resp = await client.get("/api/system/models")
        assert resp.status_code == 200
        codex_cat = resp.json()["engines"]["codex"]
        assert codex_cat["default_model"] == "gpt-6.3-astra"
        assert codex_cat["default_effort"] == "ultra"
        slugs = [m["id"] for m in codex_cat["models"]]
        assert slugs == ["gpt-6.3-astra"]
        assert codex_cat["models"][0]["efforts"] == ["low", "high", "ultra"]
        assert codex_cat["models"][0]["effort_mode"] == "param"


@pytest.mark.asyncio
async def test_chat_stream_sse_progressive_delivery_and_greeting_shortcut(tmp_path: Path):
    """验证 /api/chat/stream 先推 user_saved 再逐条推 assistant_message，及短寒暄识别零误杀。"""
    import json
    from app.services.chat_service import _is_casual_greeting

    assert _is_casual_greeting("你好") is True
    assert _is_casual_greeting("Hi!") is True
    assert _is_casual_greeting("测试一下") is False  # >4字未匹配纯词
    assert _is_casual_greeting("测一下") is True
    assert _is_casual_greeting("请记住：代码优先") is False
    assert _is_casual_greeting("启动多智能体协作修复 bug") is False

    app = create_app()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        await client.put(
            "/api/system/settings",
            json={"brain_engine": "mock", "default_task_engine": "mock", "default_workdir": str(tmp_path)},
        )
        conv = (
            await client.post(
                "/api/conversations",
                json={
                    "title": "流式测试群",
                    "members": [
                        {"agent_key": "m1", "role": "coder", "display_name": "Agent A", "engine": "mock", "sandbox": "workspace-write"},
                        {"agent_key": "m2", "role": "reviewer", "display_name": "Agent B", "engine": "mock", "sandbox": "read-only"},
                    ],
                },
            )
        ).json()

        async with client.stream(
            "POST",
            "/api/chat/stream",
            json={"conversation_id": conv["id"], "message": "你好"},
        ) as resp:
            assert resp.status_code == 200
            raw = (await resp.aread()).decode("utf-8")

        events = []
        for frame in raw.split("\n\n"):
            for line in frame.splitlines():
                if line.startswith("data:"):
                    events.append(json.loads(line[5:].strip()))

        assert [e["event"] for e in events] == [
            "user_saved",
            "assistant_message",
            "assistant_message",
            "done",
        ]
        assert events[0]["user_message"]["content"] == "你好"
        assert len(events[0]["pending_members"]) == 2
        assert len(events[1]["pending_members"]) == 1
        assert len(events[2]["pending_members"]) == 0
        senders = {events[1]["message"]["meta"]["sender_name"], events[2]["message"]["meta"]["sender_name"]}
        assert senders == {"Agent A", "Agent B"}


@pytest.mark.asyncio
async def test_relay_mode_discussion_and_timing(tmp_path: Path):
    """验证群聊接力互评模式（reply_mode=relay）顺序流式执行并记录交接对象与耗时。"""
    import json

    app = create_app()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        await client.put(
            "/api/system/settings",
            json={"brain_engine": "mock", "default_task_engine": "mock", "default_workdir": str(tmp_path)},
        )
        conv = (
            await client.post(
                "/api/conversations",
                json={
                    "title": "接力互评群",
                    "members": [
                        {"agent_key": "r1", "role": "planner", "display_name": "Agent 甲", "engine": "mock", "sandbox": "read-only"},
                        {"agent_key": "r2", "role": "reviewer", "display_name": "Agent 乙", "engine": "mock", "sandbox": "read-only"},
                    ],
                },
            )
        ).json()

        async with client.stream(
            "POST",
            "/api/chat/stream",
            json={"conversation_id": conv["id"], "message": "请讨论接口限流方案", "reply_mode": "relay"},
        ) as resp:
            assert resp.status_code == 200
            raw = (await resp.aread()).decode("utf-8")

        events = []
        for frame in raw.split("\n\n"):
            for line in frame.splitlines():
                if line.startswith("data:"):
                    events.append(json.loads(line[5:].strip()))

        assert [e["event"] for e in events] == ["user_saved", "assistant_message", "assistant_message", "done"]
        m1 = events[1]["message"]["meta"]
        m2 = events[2]["message"]["meta"]
        assert m1["sender_name"] == "Agent 甲"
        assert m2["sender_name"] == "Agent 乙"
        assert m2["reply_to_sender"] == "Agent 甲"
        assert m2["reply_mode"] == "relay"
        assert isinstance(m1["duration_ms"], int) and m1["duration_ms"] >= 0


@pytest.mark.asyncio
async def test_workflow_templates_crud_yaml_and_run(tmp_path: Path):
    """验证 4 套内置 SOP 模板、自定义 CRUD、YAML 导出导入保护与一键运行。"""
    repo_dir = _init_temp_git_repo(tmp_path)
    app = create_app()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        await client.put(
            "/api/system/settings",
            json={"brain_engine": "mock", "default_task_engine": "mock", "default_workdir": str(repo_dir)},
        )

        # 1. 内置 4 套模板
        wf_list = (await client.get("/api/workflows")).json()
        builtin_ids = {w["id"] for w in wf_list if w["is_builtin"]}
        assert {"wf_builtin_feature", "wf_builtin_bugfix", "wf_builtin_review", "wf_builtin_research"}.issubset(builtin_ids)

        # 内置不可删除
        del_bi = await client.delete("/api/workflows/wf_builtin_feature")
        assert del_bi.status_code == 400

        # 2. 自定义创建 -> YAML 导出 -> 重新导入
        created = (
            await client.post(
                "/api/workflows",
                json={
                    "name": "快速校验流水线",
                    "description": "实现并执行测试",
                    "verify_command": "echo verify-ok",
                    "steps": [
                        {
                            "role": "coder",
                            "title": "写演练文件",
                            "engine": "mock",
                            "sandbox": "workspace-write",
                            "wave": 1,
                            "prompt": "完成：{goal}",
                        }
                    ],
                },
            )
        ).json()
        yaml_resp = (await client.get(f"/api/workflows/{created['id']}/yaml")).json()
        assert "快速校验流水线" in yaml_resp["yaml_text"]
        imported = (
            await client.post("/api/workflows/import-yaml", json={"yaml_text": yaml_resp["yaml_text"]})
        ).json()
        assert imported["name"] == "快速校验流水线"
        assert imported["is_builtin"] is False

        # 3. 绑定群聊一键运行 SOP（模式 B 避免耗时长）
        conv = (await client.post("/api/conversations", json={"title": "SOP测试群"})).json()
        run_resp = await client.post(
            f"/api/workflows/{created['id']}/run",
            json={"goal": "补齐演练说明", "conversation_id": conv["id"], "repo_dir": str(repo_dir), "mode": "plan_first"},
        )
        assert run_resp.status_code == 200
        run_data = run_resp.json()["run"]
        assert run_data["verify_command"] == "echo verify-ok"

        msgs = (await client.get(f"/api/conversations/{conv['id']}/messages")).json()
        assert any(m["meta"].get("collab_run_id") == run_data["id"] for m in msgs)

        # 删除自定义模板成功
        assert (await client.delete(f"/api/workflows/{created['id']}")).status_code == 200
        assert (await client.delete(f"/api/workflows/{imported['id']}")).status_code == 200


@pytest.mark.asyncio
async def test_verify_gate_send_back_and_markdown_report(tmp_path: Path):
    """验证硬性脚本验收门禁、驳回返工到指定步骤与 Markdown 实验报告导出。"""
    repo_dir = _init_temp_git_repo(tmp_path)
    app = create_app()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        await client.put(
            "/api/system/settings",
            json={"brain_engine": "mock", "default_task_engine": "mock", "default_workdir": str(repo_dir)},
        )

        # 1. 创建一个带真实验收命令（退出码 0）的协作运行并自动跑完
        create_resp = await client.post(
            "/api/collab/runs",
            json={
                "title": "验收门禁与返工测试",
                "goal": "验证脚本验收与驳回返工",
                "repo_dir": str(repo_dir),
                "mode": "auto",
                "verify_command": "echo GATE_PASS",
                "steps": [
                    {"role": "planner", "title": "分析", "engine": "mock", "sandbox": "read-only", "wave": 1, "prompt": "分析"},
                    {"role": "coder", "title": "实现", "engine": "mock", "sandbox": "workspace-write", "wave": 2, "prompt": "实现", "depends_on": [1]},
                ],
            },
        )
        assert create_resp.status_code == 200
        run_id = create_resp.json()["run"]["id"]
        done = await collab_service.wait_for_run(run_id, timeout=20.0)
        assert done is not None
        assert done.run.status == "awaiting_merge"
        assert done.run.verify_exit_code == 0
        assert "GATE_PASS" in done.run.verify_output

        # 2. 驳回返工到步骤 #2
        sb_resp = await client.post(
            f"/api/collab/runs/{run_id}/send-back",
            json={"target_step_order": 2, "feedback": "请补充边界说明", "rerun_verify": True},
        )
        assert sb_resp.status_code == 200
        done2 = await collab_service.wait_for_run(run_id, timeout=20.0)
        assert done2 is not None
        assert done2.run.status == "awaiting_merge"
        assert any("驳回返工至 #2" in m.content for m in done2.messages)

        # 3. 导出 Markdown 实验报告
        rep_resp = await client.get(f"/api/collab/runs/{run_id}/report")
        assert rep_resp.status_code == 200
        md = rep_resp.json()["markdown"]
        assert "硬性脚本验收门禁" in md
        assert "GATE_PASS" in md
        assert "执行节点明细" in md
        url = f"/api/collab/runs/{run_id}"
        preview = (await client.get(url + "/diff")).json()
        assert preview["head_sha"] == done2.run.verify_commit_sha
        skipped = await client.post(url + "/send-back", json={
            "target_step_order": 2, "feedback": "revise again", "rerun_verify": False,
        })
        assert skipped.json()["run"]["verify_exit_code"] is None
        latest = await collab_service.wait_for_run(run_id)
        assert latest.run.status == "failed"
        assert latest.run.verify_exit_code is None and latest.run.verify_commit_sha == ""
        assert latest.run.verify_duration_ms == 0 and not latest.run.verify_output
        assert (await client.post(url + "/merge", json=preview)).status_code == 400

        # 清理隔离分支
        await client.post(f"/api/collab/runs/{run_id}/discard")


@pytest.mark.asyncio
async def test_concurrency_setting_and_webhook_validation(tmp_path: Path):
    """验证并发护栏与 Webhook 设置持久化，以及空 URL 测试推送返回友好提示。"""
    app = create_app()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        upd = await client.put(
            "/api/system/settings",
            json={
                "max_concurrent_agents": 2,
                "default_verify_command": "pytest -q",
                "webhook_url": "",
                "webhook_enabled": False,
            },
        )
        assert upd.status_code == 200
        data = upd.json()
        assert data["max_concurrent_agents"] == 2
        assert data["default_verify_command"] == "pytest -q"

        t_resp = await client.post("/api/system/webhook/test")
        assert t_resp.status_code == 200
        assert t_resp.json()["ok"] is False
        assert "未配置" in t_resp.json()["message"]

        # 用户自定义头像：合法 Data URL 持久化、非法字符串拦截、空字符串恢复默认
        sample_avatar = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+X2Z0AAAAASUVORK5CYII="
        av_ok = await client.put("/api/system/settings", json={"user_avatar": sample_avatar})
        assert av_ok.status_code == 200
        assert av_ok.json()["user_avatar"] == sample_avatar

        av_bad = await client.put("/api/system/settings", json={"user_avatar": "not-a-data-url"})
        assert av_bad.status_code == 400

        av_clear = await client.put("/api/system/settings", json={"user_avatar": ""})
        assert av_clear.status_code == 200
        assert av_clear.json()["user_avatar"] == ""


@pytest.mark.asyncio
@pytest.mark.parametrize("command", ["exit 7", "echo PASS", "echo temp > artifact.txt", "echo OK"])
async def test_only_verified_commit_can_merge(tmp_path: Path, command: str):
    repo = _init_temp_git_repo(tmp_path)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=create_app()), base_url="http://testserver") as client:
        result = await client.post("/api/collab/runs", json={
            "title": "gate", "goal": "check merge", "repo_dir": str(repo), "mode": "auto",
            "verify_command": command,
            "steps": [{"role": "coder", "title": "code", "engine": "mock",
                       "sandbox": "workspace-write", "wave": 1, "prompt": "code"}],
        })
        uid = result.json()["run"]["id"]
        url = f"/api/collab/runs/{uid}"
        done = await collab_service.wait_for_run(uid)
        preview = (await client.get(url + "/diff")).json()
        if command == "echo temp > artifact.txt":
            assert done.run.verify_commit_sha == ""
        else:
            assert done.run.verify_commit_sha == preview["head_sha"]
        if command == "exit 7":
            assert done.run.status == "failed" and done.run.verify_exit_code == 7
            assert (await client.post(url + "/merge", json=preview)).status_code == 400
        elif command == "echo temp > artifact.txt":
            assert done.run.status == "failed" and done.run.verify_exit_code is None
            assert "artifact.txt" in preview["dirty_status"]
            assert (await client.post(url + "/merge", json=preview)).status_code == 400
            assert not (repo / "artifact.txt").exists()
        elif command == "echo OK":
            review = {k: preview[k] for k in ("head_sha", "base_sha")}
            merged = await client.post(url + "/merge", json={**review, "strategy": "squash"})
            assert merged.status_code == 200 and (repo / "collab_notes.md").exists()
            return
        else:
            assert done.run.status == "awaiting_merge"
            wt = Path(done.run.worktree_path)
            subprocess.run(["git", "commit", "--allow-empty", "-m", "later"], cwd=wt, check=True)
            updated = (await client.get(url + "/diff")).json()
            for data in (preview, updated):
                assert (await client.post(url + "/merge", json=data)).status_code == 409
        assert not (repo / "collab_notes.md").exists()
        await client.post(url + "/discard")
