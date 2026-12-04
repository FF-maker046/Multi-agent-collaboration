from __future__ import annotations

import os
from dataclasses import asdict

from fastapi import APIRouter

from app.config import (
    PartnerSettings,
    get_data_dir,
    get_lan_ips,
    load_settings,
    mask_api_key,
    save_settings,
)
from app.engines.agy_engine import list_agy_models
from app.engines.registry import detect_binaries
from app.schemas import (
    PersonaResponse,
    PersonaUpdateRequest,
    SettingsPublic,
    SettingsUpdateRequest,
    SystemStatusResponse,
)
from app.services import persona_service

router = APIRouter(prefix="/api/system", tags=["system"])


def _to_public_settings(settings: PartnerSettings) -> SettingsPublic:
    return SettingsPublic(
        brain_engine=settings.brain_engine,
        agy_model=settings.agy_model,
        codex_model=settings.codex_model,
        openai_base_url=settings.openai_base_url,
        openai_api_key_configured=bool(settings.openai_api_key),
        openai_api_key_masked=mask_api_key(settings.openai_api_key),
        openai_model=settings.openai_model,
        auto_extract_memory=settings.auto_extract_memory,
        default_task_engine=settings.default_task_engine,
        default_workdir=settings.default_workdir,
        require_task_approval=settings.require_task_approval,
    )


@router.get("/status", response_model=SystemStatusResponse)
async def get_system_status() -> SystemStatusResponse:
    data_dir = get_data_dir()
    codex_status, agy_status = detect_binaries()
    settings = load_settings()
    port = int(os.environ.get("PARTNER_PORT", "8765"))
    lan_urls = [f"http://{ip}:{port}" for ip in get_lan_ips()]
    return SystemStatusResponse(
        data_dir=str(data_dir),
        memory_dir=str(data_dir / "memory"),
        lan_urls=lan_urls,
        codex=codex_status,
        agy=agy_status,
        settings=_to_public_settings(settings),
    )


@router.get("/settings", response_model=SettingsPublic)
async def get_settings() -> SettingsPublic:
    return _to_public_settings(load_settings())


@router.put("/settings", response_model=SettingsPublic)
async def update_settings(req: SettingsUpdateRequest) -> SettingsPublic:
    current = load_settings()
    data = asdict(current)

    for field in (
        "brain_engine",
        "agy_model",
        "codex_model",
        "openai_base_url",
        "openai_model",
        "auto_extract_memory",
        "default_task_engine",
        "default_workdir",
        "require_task_approval",
    ):
        val = getattr(req, field)
        if val is not None:
            data[field] = val

    if req.clear_openai_api_key:
        data["openai_api_key"] = ""
    elif req.openai_api_key is not None and req.openai_api_key.strip():
        data["openai_api_key"] = req.openai_api_key.strip()

    saved = save_settings(PartnerSettings(**data))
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
