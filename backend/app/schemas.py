from __future__ import annotations

from typing import Any, Literal
from pydantic import BaseModel, Field

from app.config import APP_NAME, APP_VERSION


MemoryLayer = Literal["profile", "active", "knowledge"]
MemoryStatus = Literal["active", "done", "archived"]
BrainEngineName = Literal["agy", "codex", "claude", "deepseek", "openai", "mock"]
TaskEngineName = Literal["codex", "agy", "claude", "deepseek", "openai", "custom", "mock"]
MemberEngineOption = Literal["default", "codex", "agy", "claude", "deepseek", "openai", "custom", "mock"]
CustomAgentProvider = Literal["openai_compat", "cli", "builtin"]
SandboxMode = Literal["read-only", "workspace-write"]
TaskStatus = Literal["pending_approval", "running", "completed", "failed", "rejected", "cancelled"]
CollabMode = Literal["auto", "plan_first"]
CollabRunStatus = Literal[
    "planned", "running", "awaiting_merge", "merged", "discarded", "failed", "cancelled"
]
CollabStepStatus = Literal["pending", "running", "completed", "failed", "skipped", "cancelled"]
AgentRoleName = Literal["planner", "coder", "reviewer", "integrator"]


class BinaryStatus(BaseModel):
    installed: bool
    path: str | None = None
    version: str | None = None


class SystemStatusResponse(BaseModel):
    app_name: str = APP_NAME
    app_version: str = APP_VERSION
    data_dir: str
    memory_dir: str
    lan_urls: list[str]
    codex: BinaryStatus
    agy: BinaryStatus
    claude: BinaryStatus
    settings: "SettingsPublic"


class SettingsPublic(BaseModel):
    brain_engine: BrainEngineName
    agy_model: str
    codex_model: str
    claude_model: str = ""
    codex_path: str = ""
    agy_path: str = ""
    claude_path: str = ""
    deepseek_base_url: str = "https://api.deepseek.com/v1"
    deepseek_api_key_configured: bool = False
    deepseek_api_key_masked: str = ""
    deepseek_model: str = "deepseek-chat"
    openai_base_url: str
    openai_api_key_configured: bool
    openai_api_key_masked: str
    openai_model: str
    auto_extract_memory: bool
    default_task_engine: TaskEngineName
    default_workdir: str
    require_task_approval: bool
    default_collab_mode: CollabMode = "auto"
    worktree_auto_cleanup: bool = True
    max_concurrent_agents: int = 3
    default_verify_command: str = ""
    webhook_url: str = ""
    webhook_enabled: bool = False
    user_avatar: str = ""


class SettingsUpdateRequest(BaseModel):
    brain_engine: BrainEngineName | None = None
    agy_model: str | None = None
    codex_model: str | None = None
    claude_model: str | None = None
    codex_path: str | None = None
    agy_path: str | None = None
    claude_path: str | None = None
    deepseek_base_url: str | None = None
    deepseek_api_key: str | None = None
    clear_deepseek_api_key: bool = False
    deepseek_model: str | None = None
    openai_base_url: str | None = None
    openai_api_key: str | None = None
    clear_openai_api_key: bool = False
    openai_model: str | None = None
    auto_extract_memory: bool | None = None
    default_task_engine: TaskEngineName | None = None
    default_workdir: str | None = None
    require_task_approval: bool | None = None
    default_collab_mode: CollabMode | None = None
    worktree_auto_cleanup: bool | None = None
    max_concurrent_agents: int | None = Field(default=None, ge=1, le=8)
    default_verify_command: str | None = None
    webhook_url: str | None = None
    webhook_enabled: bool | None = None
    user_avatar: str | None = Field(default=None, max_length=300_000)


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


class ConversationMemberCreate(BaseModel):
    """微信式群聊成员创建/更新输入。"""

    agent_key: str = ""
    display_name: str = ""
    role: str = Field(min_length=1, max_length=60)
    engine: MemberEngineOption = "default"
    model: str = ""
    sandbox: SandboxMode | None = None
    system_prompt: str = ""


class ConversationMemberItem(BaseModel):
    """持久化后的群聊成员条目。"""

    id: str
    conversation_id: str
    agent_key: str
    display_name: str
    role: str
    engine: MemberEngineOption = "default"
    model: str = ""
    sandbox: SandboxMode
    system_prompt: str = ""
    sort_order: int = 0
    created_at: str


class ConversationCreateRequest(BaseModel):
    title: str = "新群聊"
    members: list[ConversationMemberCreate] | None = None


class ConversationMembersUpdateRequest(BaseModel):
    title: str | None = None
    members: list[ConversationMemberCreate] = Field(min_length=1, max_length=12)
    silent: bool = False


class ConversationRenameRequest(BaseModel):
    title: str = Field(min_length=1, max_length=40)


class AgentCatalogItem(BaseModel):
    """左侧微信式通讯录展示的 Agent 好友条目（含内置与自定义）。"""

    id: str
    name: str
    engine: TaskEngineName
    role: str
    default_sandbox: SandboxMode
    description: str
    available: bool
    status_label: str
    version: str | None = None
    is_custom: bool = False
    provider: str = "builtin"
    icon: str = ""
    base_engine: str = ""
    base_url: str = ""
    api_key_configured: bool = False
    api_key_masked: str = ""
    model: str = ""
    cli_command: str = ""
    cli_args_template: str = "{prompt}"
    system_prompt: str = ""
    setup_kind: Literal["cli", "api", "none"] = "none"
    binary_path: str | None = None
    custom_binary_path: str = ""
    install_command: str = ""
    login_command: str = ""
    supports_install: bool = False


class AgentInstallResponse(BaseModel):
    agent_id: str
    success: bool
    command: str
    exit_code: int
    output: str
    agent: AgentCatalogItem


class AgentOpenLoginResponse(BaseModel):
    agent_id: str
    launched: bool
    command: str
    message: str


class ModelOptionItem(BaseModel):
    id: str
    label: str
    efforts: list[str] = Field(default_factory=list)
    default_effort: str = ""
    effort_mode: Literal["none", "suffix", "param"] = "none"
    effort_map: dict[str, str] = Field(default_factory=dict)


class EngineModelCatalog(BaseModel):
    engine: str
    default_model: str = ""
    default_effort: str = ""
    models: list[ModelOptionItem] = Field(default_factory=list)


class ModelCatalogResponse(BaseModel):
    engines: dict[str, EngineModelCatalog] = Field(default_factory=dict)


class CustomAgentCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    provider: CustomAgentProvider = "openai_compat"
    base_engine: str = "mock"
    base_url: str = ""
    api_key: str = ""
    model: str = ""
    cli_command: str = ""
    cli_args_template: str = "{prompt}"
    icon: str = "bot"
    default_sandbox: SandboxMode = "read-only"
    description: str = ""
    system_prompt: str = ""


class CustomAgentUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=40)
    provider: CustomAgentProvider | None = None
    base_engine: str | None = None
    base_url: str | None = None
    api_key: str | None = None
    clear_api_key: bool = False
    model: str | None = None
    cli_command: str | None = None
    cli_args_template: str | None = None
    icon: str | None = None
    default_sandbox: SandboxMode | None = None
    description: str | None = None
    system_prompt: str | None = None


class ConversationSummary(BaseModel):
    id: str
    title: str
    member_count: int = 0
    members: list[ConversationMemberItem] = Field(default_factory=list)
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
    collab_mode: CollabMode | None = None
    reply_mode: Literal["parallel", "relay"] = "parallel"
    workdir: str | None = None
    members: list[ConversationMemberCreate] | None = None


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


class AgentRoleSpec(BaseModel):
    """内置智能体角色定义（用于角色注册表与前端展示）。"""

    role: str
    display_name: str
    description: str
    default_sandbox: SandboxMode


class CollabStepCreate(BaseModel):
    role: str = "coder"
    title: str = Field(min_length=1, max_length=200)
    engine: TaskEngineName | None = None
    model: str = ""
    sandbox: SandboxMode | None = None
    wave: int = Field(default=1, ge=1)
    prompt: str = Field(min_length=1)
    depends_on: list[int] = Field(default_factory=list)


class CollabStepItem(BaseModel):
    id: str
    run_id: str
    step_order: int
    wave: int
    role: str
    title: str
    engine: TaskEngineName
    model: str = ""
    sandbox: SandboxMode
    prompt: str
    depends_on: list[int] = Field(default_factory=list)
    status: CollabStepStatus
    output_summary: str = ""
    error: str = ""
    commit_sha: str = ""
    task_id: str | None = None
    duration_ms: int = 0
    created_at: str
    started_at: str | None = None
    finished_at: str | None = None


class CollabMessageItem(BaseModel):
    id: str
    run_id: str
    step_id: str | None = None
    sender_role: str
    receiver_role: str
    msg_type: Literal["plan", "handoff", "result", "feedback", "system"]
    content: str
    meta: dict[str, Any] = Field(default_factory=dict)
    created_at: str


class CollabRunCreateRequest(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    goal: str = Field(min_length=1)
    repo_dir: str | None = None
    mode: CollabMode | None = None
    conversation_id: str | None = None
    verify_command: str = ""
    steps: list[CollabStepCreate] = Field(min_length=1)


class CollabRunItem(BaseModel):
    id: str
    conversation_id: str | None = None
    title: str
    goal: str
    repo_dir: str
    base_branch: str = ""
    worktree_branch: str = ""
    worktree_path: str = ""
    mode: CollabMode
    status: CollabRunStatus
    summary: str = ""
    error: str = ""
    diff_stat: str = ""
    changed_files: list[str] = Field(default_factory=list)
    merge_commit_sha: str = ""
    verify_command: str = ""
    verify_commit_sha: str = ""
    verify_exit_code: int | None = None
    verify_duration_ms: int = 0
    verify_output: str = ""
    created_at: str
    started_at: str | None = None
    finished_at: str | None = None


class CollabRunDetail(BaseModel):
    run: CollabRunItem
    steps: list[CollabStepItem] = Field(default_factory=list)
    messages: list[CollabMessageItem] = Field(default_factory=list)


class CollabChangedFile(BaseModel):
    status: str
    path: str


class CollabCommitItem(BaseModel):
    sha: str
    short_sha: str
    message: str


class CollabDiffResponse(BaseModel):
    head_sha: str = ""
    base_sha: str = ""
    dirty_status: str = ""
    run_id: str
    base_branch: str
    worktree_branch: str
    diff_stat: str
    changed_files: list[CollabChangedFile] = Field(default_factory=list)
    commits: list[CollabCommitItem] = Field(default_factory=list)
    diff: str = ""
    truncated: bool = False


class CollabFollowUpRequest(BaseModel):
    feedback: str = Field(min_length=1)
    engine: TaskEngineName | None = None
    include_review: bool = True


class CollabMergeRequest(BaseModel):
    head_sha: str = ""
    base_sha: str = ""
    strategy: Literal["no-ff", "squash"] = "no-ff"
    cleanup: bool | None = None


class CollabMergeResult(BaseModel):
    run: CollabRunItem
    merge_commit_sha: str = ""
    cleaned_up: bool = False


class ChatSendResponse(BaseModel):
    conversation: ConversationSummary
    user_message: ChatMessage
    assistant_message: ChatMessage
    assistant_messages: list[ChatMessage] = Field(default_factory=list)
    created_memories: list[MemoryItem] = Field(default_factory=list)
    suggested_task: TaskItem | None = None
    collab_run: CollabRunDetail | None = None
    engine_used: str
    model_used: str = ""


class CollabSendBackRequest(BaseModel):
    target_step_order: int = Field(ge=1)
    feedback: str = Field(min_length=1)
    rerun_verify: bool = True


class CollabReportResponse(BaseModel):
    run_id: str
    filename: str
    markdown: str


class WorkflowStepSpec(BaseModel):
    role: str = "coder"
    title: str = Field(min_length=1, max_length=120)
    engine: MemberEngineOption = "default"
    model: str = ""
    sandbox: SandboxMode = "workspace-write"
    wave: int = Field(default=1, ge=1)
    prompt: str = Field(min_length=1)
    depends_on: list[int] = Field(default_factory=list)


class WorkflowTemplateItem(BaseModel):
    id: str
    name: str
    description: str = ""
    category: str = "dev"
    verify_command: str = ""
    steps: list[WorkflowStepSpec] = Field(default_factory=list)
    is_builtin: bool = False
    created_at: str
    updated_at: str


class WorkflowTemplateCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    description: str = ""
    category: str = "dev"
    verify_command: str = ""
    steps: list[WorkflowStepSpec] = Field(min_length=1)


class WorkflowTemplateUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    description: str | None = None
    category: str | None = None
    verify_command: str | None = None
    steps: list[WorkflowStepSpec] | None = None


class WorkflowAssignment(BaseModel):
    engine: TaskEngineName
    model: str
    source: str
    issue: str = ""


class WorkflowPreview(BaseModel):
    steps: list[WorkflowStepSpec]
    assignments: list[WorkflowAssignment]
    verify_command: str
    default_verify_command: str


class WorkflowRunRequest(BaseModel):
    goal: str = Field(min_length=1)
    use_members: bool = True
    expected_preview: WorkflowPreview | None = None
    conversation_id: str | None = None
    repo_dir: str | None = None
    mode: CollabMode | None = None
    verify_command: str | None = None


class WorkflowYamlPayload(BaseModel):
    yaml_text: str = Field(min_length=1)


class WebhookTestResponse(BaseModel):
    ok: bool
    status_code: int | None = None
    message: str
