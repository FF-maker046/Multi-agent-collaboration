from __future__ import annotations

from typing import Any, Literal
from pydantic import BaseModel, Field


MemoryLayer = Literal["profile", "active", "knowledge"]
MemoryStatus = Literal["active", "done", "archived"]
BrainEngineName = Literal["agy", "codex", "openai", "mock"]
TaskEngineName = Literal["codex", "agy", "mock"]
SandboxMode = Literal["read-only", "workspace-write"]
TaskStatus = Literal["pending_approval", "running", "completed", "failed", "rejected", "cancelled"]


class BinaryStatus(BaseModel):
    installed: bool
    path: str | None = None
    version: str | None = None


class SystemStatusResponse(BaseModel):
    app_name: str = "Partner"
    data_dir: str
    memory_dir: str
    lan_urls: list[str]
    codex: BinaryStatus
    agy: BinaryStatus
    settings: "SettingsPublic"


class SettingsPublic(BaseModel):
    brain_engine: BrainEngineName
    agy_model: str
    codex_model: str
    openai_base_url: str
    openai_api_key_configured: bool
    openai_api_key_masked: str
    openai_model: str
    auto_extract_memory: bool
    default_task_engine: TaskEngineName
    default_workdir: str
    require_task_approval: bool


class SettingsUpdateRequest(BaseModel):
    brain_engine: BrainEngineName | None = None
    agy_model: str | None = None
    codex_model: str | None = None
    openai_base_url: str | None = None
    openai_api_key: str | None = None
    clear_openai_api_key: bool = False
    openai_model: str | None = None
    auto_extract_memory: bool | None = None
    default_task_engine: TaskEngineName | None = None
    default_workdir: str | None = None
    require_task_approval: bool | None = None


class PersonaResponse(BaseModel):
    content: str
    path: str


class PersonaUpdateRequest(BaseModel):
    content: str


class MemoryCreateRequest(BaseModel):
    layer: MemoryLayer
    title: str = Field(min_length=1, max_length=200)
    content: str = Field(min_length=1)
    tags: list[str] = Field(default_factory=list)
    status: MemoryStatus = "active"
    pinned: bool = False
    importance: int = Field(default=3, ge=1, le=5)
    source_conversation_id: str | None = None
    source_message_id: str | None = None


class MemoryUpdateRequest(BaseModel):
    layer: MemoryLayer | None = None
    title: str | None = Field(default=None, min_length=1, max_length=200)
    content: str | None = Field(default=None, min_length=1)
    tags: list[str] | None = None
    status: MemoryStatus | None = None
    pinned: bool | None = None
    importance: int | None = Field(default=None, ge=1, le=5)


class MemoryItem(BaseModel):
    id: str
    layer: MemoryLayer
    title: str
    content: str
    tags: list[str]
    status: MemoryStatus
    pinned: bool
    importance: int
    source_conversation_id: str | None = None
    source_message_id: str | None = None
    created_at: str
    updated_at: str


class ConversationSummary(BaseModel):
    id: str
    title: str
    created_at: str
    updated_at: str


class ChatMessage(BaseModel):
    id: str
    conversation_id: str
    role: Literal["user", "assistant", "system"]
    content: str
    meta: dict[str, Any] = Field(default_factory=dict)
    created_at: str


class ChatSendRequest(BaseModel):
    conversation_id: str | None = None
    message: str = Field(min_length=1)


class TaskCreateRequest(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    engine: TaskEngineName | None = None
    workdir: str | None = None
    prompt: str = Field(min_length=1)
    sandbox: SandboxMode = "workspace-write"
    model: str = ""
    conversation_id: str | None = None


class TaskEventItem(BaseModel):
    id: int
    task_id: str
    event_type: str
    content: str
    raw_json: str = ""
    created_at: str


class TaskItem(BaseModel):
    id: str
    title: str
    engine: TaskEngineName
    workdir: str
    prompt: str
    sandbox: SandboxMode
    model: str
    status: TaskStatus
    conversation_id: str | None = None
    summary: str
    error: str
    exit_code: int | None = None
    created_at: str
    started_at: str | None = None
    finished_at: str | None = None


class ChatSendResponse(BaseModel):
    conversation: ConversationSummary
    user_message: ChatMessage
    assistant_message: ChatMessage
    created_memories: list[MemoryItem] = Field(default_factory=list)
    suggested_task: TaskItem | None = None
    engine_used: str
    model_used: str = ""
