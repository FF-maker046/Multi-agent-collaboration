from __future__ import annotations

from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect

from app.schemas import TaskCreateRequest, TaskEventItem, TaskItem
from app.services import task_service

router = APIRouter(tags=["tasks"])


@router.get("/api/tasks", response_model=list[TaskItem])
async def list_tasks(include_open: bool = False) -> list[TaskItem]:
    return task_service.list_tasks(include_open=include_open)


@router.post("/api/tasks", response_model=TaskItem)
async def create_task(req: TaskCreateRequest) -> TaskItem:
    try:
        return await task_service.create_task(req)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/api/tasks/{task_id}")
async def get_task_detail(task_id: str) -> dict[str, object]:
    task = task_service.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="任务不存在")
    events: list[TaskEventItem] = task_service.get_task_events(task_id)
    return {"task": task, "events": events}


@router.post("/api/tasks/{task_id}/approve", response_model=TaskItem)
async def approve_task(task_id: str) -> TaskItem:
    try:
        return await task_service.approve_task(task_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/api/tasks/{task_id}/reject", response_model=TaskItem)
async def reject_task(task_id: str) -> TaskItem:
    try:
        return await task_service.reject_task(task_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/api/tasks/{task_id}/cancel", response_model=TaskItem)
async def cancel_task(task_id: str) -> TaskItem:
    try:
        return await task_service.cancel_task(task_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.websocket("/ws/tasks/{task_id}")
async def ws_task_events(websocket: WebSocket, task_id: str) -> None:
    channel = "*" if task_id == "all" else task_id
    await task_service.subscribe_ws(channel, websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        task_service.unsubscribe_ws(channel, websocket)
    except Exception:
        task_service.unsubscribe_ws(channel, websocket)
