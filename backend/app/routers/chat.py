from __future__ import annotations

from fastapi import APIRouter, HTTPException

from app.schemas import ChatMessage, ChatSendRequest, ChatSendResponse, ConversationSummary
from app.services import chat_service

router = APIRouter(prefix="/api", tags=["chat"])


@router.get("/conversations", response_model=list[ConversationSummary])
async def list_conversations() -> list[ConversationSummary]:
    return chat_service.list_conversations()


@router.post("/conversations", response_model=ConversationSummary)
async def create_conversation(title: str = "新对话") -> ConversationSummary:
    return chat_service.create_conversation(title=title)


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
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
