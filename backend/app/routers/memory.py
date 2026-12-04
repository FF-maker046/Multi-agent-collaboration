from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query

from app.schemas import MemoryCreateRequest, MemoryItem, MemoryLayer, MemoryStatus, MemoryUpdateRequest
from app.services import memory_service

router = APIRouter(prefix="/api/memories", tags=["memories"])


@router.get("", response_model=list[MemoryItem])
async def list_memories(
    layer: MemoryLayer | None = None,
    status: MemoryStatus | None = None,
    query: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
) -> list[MemoryItem]:
    return memory_service.list_memories(layer=layer, status=status, query=query, limit=limit)


@router.post("", response_model=MemoryItem)
async def create_memory(req: MemoryCreateRequest) -> MemoryItem:
    return memory_service.create_memory(req)


@router.patch("/{memory_id}", response_model=MemoryItem)
async def update_memory(memory_id: str, req: MemoryUpdateRequest) -> MemoryItem:
    updated = memory_service.update_memory(memory_id, req)
    if not updated:
        raise HTTPException(status_code=404, detail="记忆不存在")
    return updated


@router.delete("/{memory_id}")
async def delete_memory(memory_id: str) -> dict[str, bool]:
    deleted = memory_service.delete_memory(memory_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="记忆不存在")
    return {"deleted": True}


@router.post("/sync-markdown")
async def sync_markdown() -> dict[str, str]:
    path = memory_service.sync_markdown()
    return {"memory_dir": str(path)}
