"""多智能体协作 REST 与 WebSocket API 路由。"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, WebSocket, WebSocketDisconnect

from app.orchestration.roles import list_role_profiles
from app.schemas import (
    AgentRoleSpec,
    CollabDiffResponse,
    CollabFollowUpRequest,
    CollabMergeRequest,
    CollabMergeResult,
    CollabReportResponse,
    CollabRunCreateRequest,
    CollabRunDetail,
    CollabRunItem,
    CollabSendBackRequest,
)
from app.services import collab_service
from app.services.worktree_service import WorktreeError

router = APIRouter(tags=["collab"])


@router.get("/api/collab/roles", response_model=list[AgentRoleSpec])
async def list_collab_roles() -> list[AgentRoleSpec]:
    return [profile.to_spec() for profile in list_role_profiles()]


@router.get("/api/collab/runs", response_model=list[CollabRunItem])
async def list_collab_runs(
    conversation_id: str | None = Query(default=None),
    include_open: bool = False,
) -> list[CollabRunItem]:
    return collab_service.list_runs(conversation_id=conversation_id, include_open=include_open)


@router.post("/api/collab/runs", response_model=CollabRunDetail)
async def create_collab_run(req: CollabRunCreateRequest) -> CollabRunDetail:
    try:
        return await collab_service.create_collab_run(req)
    except (WorktreeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/api/collab/runs/{run_id}", response_model=CollabRunDetail)
async def get_collab_run(run_id: str) -> CollabRunDetail:
    detail = collab_service.get_run_detail(run_id)
    if not detail:
        raise HTTPException(status_code=404, detail="协作运行不存在")
    return detail


@router.post("/api/collab/runs/{run_id}/start", response_model=CollabRunDetail)
async def start_collab_run(run_id: str) -> CollabRunDetail:
    try:
        return await collab_service.start_collab_run(run_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/api/collab/runs/{run_id}/followup", response_model=CollabRunDetail)
async def followup_collab_run(run_id: str, req: CollabFollowUpRequest) -> CollabRunDetail:
    try:
        return await collab_service.followup_collab_run(run_id, req)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/api/collab/runs/{run_id}/cancel", response_model=CollabRunDetail)
async def cancel_collab_run(run_id: str) -> CollabRunDetail:
    try:
        return await collab_service.cancel_collab_run(run_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/api/collab/runs/{run_id}/diff", response_model=CollabDiffResponse)
async def get_collab_diff(run_id: str) -> CollabDiffResponse:
    try:
        return await collab_service.get_collab_diff(run_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except WorktreeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/api/collab/runs/{run_id}/merge", response_model=CollabMergeResult)
async def merge_collab_run(run_id: str, req: CollabMergeRequest | None = None) -> CollabMergeResult:
    try:
        return await collab_service.merge_collab_run(run_id, req or CollabMergeRequest())
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except WorktreeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/api/collab/runs/{run_id}/discard", response_model=CollabRunDetail)
async def discard_collab_run(run_id: str) -> CollabRunDetail:
    try:
        return await collab_service.discard_collab_run(run_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except WorktreeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/api/collab/runs/{run_id}/send-back", response_model=CollabRunDetail)
async def send_back_collab_run(run_id: str, req: CollabSendBackRequest) -> CollabRunDetail:
    try:
        return await collab_service.send_back_collab_run(run_id, req)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/api/collab/runs/{run_id}/report", response_model=CollabReportResponse)
async def get_collab_report(run_id: str) -> CollabReportResponse:
    try:
        return collab_service.build_collab_report(run_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.websocket("/ws/collab/{run_id}")
async def ws_collab_events(websocket: WebSocket, run_id: str) -> None:
    channel = "*" if run_id == "all" else run_id
    await collab_service.subscribe_ws(channel, websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        collab_service.unsubscribe_ws(channel, websocket)
    except Exception:
        collab_service.unsubscribe_ws(channel, websocket)
