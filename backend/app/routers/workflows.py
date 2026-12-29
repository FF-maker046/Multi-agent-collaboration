"""可复用 SOP 工作流模板 REST API 路由。"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from app.schemas import (
    CollabRunDetail,
    WorkflowPreview,
    WorkflowRunRequest,
    WorkflowTemplateCreateRequest,
    WorkflowTemplateItem,
    WorkflowTemplateUpdateRequest,
    WorkflowYamlPayload,
)
from app.services import workflow_service
from app.services.worktree_service import WorktreeError

router = APIRouter(prefix="/api/workflows", tags=["workflows"])


@router.get("", response_model=list[WorkflowTemplateItem])
async def list_workflows() -> list[WorkflowTemplateItem]:
    return workflow_service.list_workflows()


@router.post("", response_model=WorkflowTemplateItem)
async def create_workflow(req: WorkflowTemplateCreateRequest) -> WorkflowTemplateItem:
    try:
        return workflow_service.create_workflow(req)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/import-yaml", response_model=WorkflowTemplateItem)
async def import_workflow_yaml(payload: WorkflowYamlPayload) -> WorkflowTemplateItem:
    try:
        return workflow_service.import_workflow_yaml(payload.yaml_text)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"YAML 解析失败：{exc}") from exc


@router.get("/{wf_id}/yaml")
async def export_workflow_yaml(wf_id: str) -> dict[str, str]:
    try:
        return {"id": wf_id, "yaml_text": workflow_service.export_workflow_yaml(wf_id)}
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.put("/{wf_id}", response_model=WorkflowTemplateItem)
async def update_workflow(wf_id: str, req: WorkflowTemplateUpdateRequest) -> WorkflowTemplateItem:
    try:
        return workflow_service.update_workflow(wf_id, req)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.delete("/{wf_id}")
async def delete_workflow(wf_id: str) -> dict[str, bool]:
    try:
        deleted = workflow_service.delete_workflow(wf_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not deleted:
        raise HTTPException(status_code=404, detail="SOP 工作流模板不存在")
    return {"deleted": True}


@router.get("/{wf_id}/preview", response_model=WorkflowPreview)
async def preview_workflow(
    wf_id: str, conversation_id: str | None = None, use_members: bool = True
) -> WorkflowPreview:
    try:
        return workflow_service.preview_workflow(wf_id, conversation_id, use_members)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/{wf_id}/run", response_model=CollabRunDetail)
async def run_workflow(wf_id: str, req: WorkflowRunRequest) -> CollabRunDetail:
    try:
        return await workflow_service.run_workflow_template(wf_id, req)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (WorktreeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
