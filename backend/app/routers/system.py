from __future__ import annotations

import os
from dataclasses import asdict

from fastapi import APIRouter, HTTPException

from app.config import (
    APP_NAME,
    APP_VERSION,
    PartnerSettings,
    get_data_dir,
    get_lan_ips,
    load_settings,
    mask_api_key,
    save_settings,
)
from app.engines.agy_engine import list_agy_models
from app.engines.registry import detect_all_binaries, detect_binaries, require_task_engine
from app.schemas import (
    AgentCatalogItem,
    AgentInstallResponse,
    AgentOpenLoginResponse,
    CustomAgentCreateRequest,
    CustomAgentUpdateRequest,
    ModelCatalogResponse,
    PersonaResponse,
    PersonaUpdateRequest,
    SettingsPublic,
    SettingsUpdateRequest,
    SystemStatusResponse,
    WebhookTestResponse,
)
from app.services import agent_service, notify_service, persona_service

router = APIRouter(prefix="/api/system", tags=["system"])


def _to_public_settings(settings: PartnerSettings) -> SettingsPublic:
    return SettingsPublic(
        brain_engine=settings.brain_engine,
        agy_model=settings.agy_model,
        codex_model=settings.codex_model,
        claude_model=settings.claude_model,
        codex_path=settings.codex_path,
        agy_path=settings.agy_path,
        claude_path=settings.claude_path,
        deepseek_base_url=settings.deepseek_base_url,
        deepseek_api_key_configured=bool(settings.deepseek_api_key),
        deepseek_api_key_masked=mask_api_key(settings.deepseek_api_key),
        deepseek_model=settings.deepseek_model,
        openai_base_url=settings.openai_base_url,
        openai_api_key_configured=bool(settings.openai_api_key),
        openai_api_key_masked=mask_api_key(settings.openai_api_key),
        openai_model=settings.openai_model,
        auto_extract_memory=settings.auto_extract_memory,
        default_task_engine=settings.default_task_engine,
        default_workdir=settings.default_workdir,
        require_task_approval=settings.require_task_approval,
        default_collab_mode=settings.default_collab_mode,
        worktree_auto_cleanup=settings.worktree_auto_cleanup,
        max_concurrent_agents=settings.max_concurrent_agents,
        default_verify_command=settings.default_verify_command,
        webhook_url=settings.webhook_url,
        webhook_enabled=settings.webhook_enabled,
        user_avatar=settings.user_avatar,
    )


@router.get("/status", response_model=SystemStatusResponse)
async def get_system_status() -> SystemStatusResponse:
    data_dir = get_data_dir()
    codex_status, agy_status, claude_status = detect_all_binaries()
    settings = load_settings()
    port = int(os.environ.get("PARTNER_PORT", "8765"))
    lan_urls = [f"http://{ip}:{port}" for ip in get_lan_ips()]
    return SystemStatusResponse(
        app_name=APP_NAME,
        app_version=APP_VERSION,
        data_dir=str(data_dir),
        memory_dir=str(data_dir / "memory"),
        lan_urls=lan_urls,
        codex=codex_status,
        agy=agy_status,
        claude=claude_status,
        settings=_to_public_settings(settings),
    )


@router.get("/agents", response_model=list[AgentCatalogItem])
async def list_agent_catalog() -> list[AgentCatalogItem]:
    """返回左侧微信式通讯录的全部 Agent 好友（内置 + 自定义）。"""
    return agent_service.list_all_agents()


@router.post("/agents", response_model=AgentCatalogItem)
async def create_custom_agent(req: CustomAgentCreateRequest) -> AgentCatalogItem:
    return agent_service.create_custom_agent(req)


@router.put("/agents/{agent_id}", response_model=AgentCatalogItem)
async def update_custom_agent(agent_id: str, req: CustomAgentUpdateRequest) -> AgentCatalogItem:
    try:
        return agent_service.update_custom_agent(agent_id, req)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.delete("/agents/{agent_id}")
async def delete_custom_agent(agent_id: str) -> dict[str, bool]:
    deleted = agent_service.delete_custom_agent(agent_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="自定义 Agent 不存在")
    return {"deleted": True}


@router.post("/agents/{agent_id}/install", response_model=AgentInstallResponse)
async def install_builtin_agent(agent_id: str) -> AgentInstallResponse:
    """执行白名单内的内置 CLI 官方一键安装命令。"""
    try:
        return await agent_service.install_builtin_agent(agent_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/agents/{agent_id}/open-login", response_model=AgentOpenLoginResponse)
async def open_agent_login(agent_id: str) -> AgentOpenLoginResponse:
    """拉起独立终端窗口进行内置 CLI 的 OAuth / 账号登录。"""
    try:
        return agent_service.open_agent_login_terminal(agent_id)
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/settings", response_model=SettingsPublic)
async def get_settings() -> SettingsPublic:
    return _to_public_settings(load_settings())


@router.put("/settings", response_model=SettingsPublic)
async def update_settings(req: SettingsUpdateRequest) -> SettingsPublic:
    if req.default_task_engine is not None:
        try:
            require_task_engine(req.default_task_engine)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    current = load_settings()
    data = asdict(current)

    for field in (
        "brain_engine",
        "agy_model",
        "codex_model",
        "claude_model",
        "codex_path",
        "agy_path",
        "claude_path",
        "deepseek_base_url",
        "deepseek_model",
        "openai_base_url",
        "openai_model",
        "auto_extract_memory",
        "default_task_engine",
        "default_workdir",
        "require_task_approval",
        "default_collab_mode",
        "worktree_auto_cleanup",
        "max_concurrent_agents",
        "default_verify_command",
        "webhook_url",
        "webhook_enabled",
        "user_avatar",
    ):
        val = getattr(req, field)
        if val is not None:
            if field == "user_avatar" and isinstance(val, str):
                cleaned_avatar = val.strip()
                if cleaned_avatar and not cleaned_avatar.startswith("data:image/"):
                    raise HTTPException(status_code=400, detail="头像须为有效的图片 Data URL")
                data[field] = cleaned_avatar
            elif (field.endswith("_path") or field in ("default_verify_command", "webhook_url")) and isinstance(val, str):
                data[field] = val.strip()
            else:
                data[field] = val

    if req.clear_openai_api_key:
        data["openai_api_key"] = ""
    elif req.openai_api_key is not None and req.openai_api_key.strip():
        data["openai_api_key"] = req.openai_api_key.strip()

    if req.clear_deepseek_api_key:
        data["deepseek_api_key"] = ""
    elif req.deepseek_api_key is not None and req.deepseek_api_key.strip():
        data["deepseek_api_key"] = req.deepseek_api_key.strip()

    saved = save_settings(PartnerSettings(**data))
    agent_service.invalidate_model_catalog_cache()
    return _to_public_settings(saved)


@router.get("/persona", response_model=PersonaResponse)
async def get_persona() -> PersonaResponse:
    return PersonaResponse(
        content=persona_service.load_persona(),
        path=str(persona_service.get_persona_path()),
    )


@router.put("/persona", response_model=PersonaResponse)
async def update_persona(req: PersonaUpdateRequest) -> PersonaResponse:
    content = persona_service.save_persona(req.content)
    return PersonaResponse(
        content=content,
        path=str(persona_service.get_persona_path()),
    )


@router.get("/agy/models")
async def get_agy_models() -> dict[str, object]:
    _, agy_status = detect_binaries()
    if not agy_status.installed:
        return {"installed": False, "models": []}
    models = await list_agy_models()
    return {"installed": True, "models": models}


@router.get("/models", response_model=ModelCatalogResponse)
async def get_model_catalog(refresh: bool = False) -> ModelCatalogResponse:
    """返回各引擎动态聚合的「基础模型 + 思考强度」目录（默认命中内存缓存，传 refresh=true 强制刷新）。"""
    return await agent_service.get_model_catalog(force_refresh=refresh)


@router.post("/webhook/test", response_model=WebhookTestResponse)
async def test_webhook() -> WebhookTestResponse:
    """发送一条测试通知以验证飞书 / 钉钉 / 企业微信 / 通用 Webhook。"""
    ok, code, msg = await notify_service.send_webhook_notification(
        title="[测试通知] 多智能体自主协作开发平台",
        body="如果你收到这条消息，说明远程审批 Webhook 配置已生效。",
    )
    return WebhookTestResponse(ok=ok, status_code=code, message=msg)
