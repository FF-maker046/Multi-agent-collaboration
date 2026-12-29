from __future__ import annotations

import asyncio
import json

from fastapi import APIRouter, Body, HTTPException, Request
from fastapi.responses import StreamingResponse

from app.schemas import (
    ChatMessage,
    ChatSendRequest,
    ChatSendResponse,
    ConversationCreateRequest,
    ConversationMemberItem,
    ConversationMembersUpdateRequest,
    ConversationRenameRequest,
    ConversationSummary,
)
from app.services import chat_service

router = APIRouter(prefix="/api", tags=["chat"])


@router.get("/conversations", response_model=list[ConversationSummary])
async def list_conversations() -> list[ConversationSummary]:
    return chat_service.list_conversations()


@router.post("/conversations", response_model=ConversationSummary)
async def create_conversation(
    title: str = "新对话",
    payload: ConversationCreateRequest | None = Body(default=None),
) -> ConversationSummary:
    if payload is not None:
        return chat_service.create_conversation(title=payload.title or title, members=payload.members)
    return chat_service.create_conversation(title=title)


@router.get("/conversations/{conversation_id}/members", response_model=list[ConversationMemberItem])
async def get_conversation_members(conversation_id: str) -> list[ConversationMemberItem]:
    if not chat_service.get_conversation(conversation_id):
        raise HTTPException(status_code=404, detail="对话不存在")
    return chat_service.get_conversation_members(conversation_id)


@router.put("/conversations/{conversation_id}/members", response_model=ConversationSummary)
async def update_conversation_members(
    conversation_id: str,
    payload: ConversationMembersUpdateRequest,
) -> ConversationSummary:
    try:
        return chat_service.set_conversation_members(
            conversation_id,
            payload.members,
            title=payload.title,
            silent=payload.silent,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.patch("/conversations/{conversation_id}", response_model=ConversationSummary)
async def rename_conversation(
    conversation_id: str,
    payload: ConversationRenameRequest,
) -> ConversationSummary:
    try:
        return chat_service.rename_conversation(conversation_id, payload.title)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/conversations/{conversation_id}/messages", response_model=list[ChatMessage])
async def get_conversation_messages(conversation_id: str) -> list[ChatMessage]:
    if not chat_service.get_conversation(conversation_id):
        raise HTTPException(status_code=404, detail="对话不存在")
    return chat_service.get_messages(conversation_id)


@router.delete("/conversations/{conversation_id}")
async def delete_conversation(conversation_id: str) -> dict[str, bool]:
    deleted = chat_service.delete_conversation(conversation_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="对话不存在")
    return {"deleted": True}


@router.post("/chat", response_model=ChatSendResponse)
async def send_chat(req: ChatSendRequest) -> ChatSendResponse:
    try:
        return await chat_service.send_chat(req)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.post("/chat/stream")
async def send_chat_stream(req: ChatSendRequest, request: Request) -> StreamingResponse:
    """SSE 流式发送接口：先推 user_saved，再按回复完成先后逐条推送 assistant_message。"""
    async def event_gen():
        queue: asyncio.Queue[tuple[str, object]] = asyncio.Queue()

        async def _producer() -> None:
            try:
                async for item in chat_service.send_chat_stream(req):
                    await queue.put(("data", item))
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                await queue.put(("err", exc))
            finally:
                await queue.put(("eof", None))

        producer_task = asyncio.create_task(_producer())
        try:
            while True:
                try:
                    kind, payload = await asyncio.wait_for(queue.get(), timeout=0.25)
                except asyncio.TimeoutError:
                    if await request.is_disconnected():
                        producer_task.cancel()
                        break
                    continue

                if kind == "eof":
                    break
                if kind == "err":
                    yield f"data: {json.dumps({'event': 'error', 'detail': str(payload)}, ensure_ascii=False)}\n\n"
                    break
                yield f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"
        finally:
            if not producer_task.done():
                producer_task.cancel()
            await asyncio.gather(producer_task, return_exceptions=True)

    return StreamingResponse(
        event_gen(),
        media_type="text/event-stream; charset=utf-8",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
