export type MemoryLayer = "profile" | "active" | "knowledge";
export type MemoryStatus = "active" | "done" | "archived";
export type BrainEngineName = "agy" | "codex" | "claude" | "deepseek" | "openai" | "mock";
export type TaskEngineName = "codex" | "agy" | "claude" | "deepseek" | "openai" | "custom" | "mock";
export type MemberEngineOption = "default" | "codex" | "agy" | "claude" | "deepseek" | "openai" | "custom" | "mock";
export type CustomAgentProvider = "openai_compat" | "cli" | "builtin";
export type SandboxMode = "read-only" | "workspace-write";
export type TaskStatus =
  | "pending_approval"
  | "running"
  | "completed"
  | "failed"
  | "rejected"
  | "cancelled";
export type CollabMode = "auto" | "plan_first";
export type ReplyMode = "parallel" | "relay";
export type CollabRunStatus =
  | "planned"
  | "running"
  | "awaiting_merge"
  | "merged"
  | "discarded"
  | "failed"
  | "cancelled";
export type CollabStepStatus =
  | "pending"
  | "running"
  | "completed"
  | "failed"
  | "skipped"
  | "cancelled";

export interface BinaryStatus {
  installed: boolean;
  path: string | null;
  version: string | null;
}

export interface SettingsPublic {
  brain_engine: BrainEngineName;
  agy_model: string;
  codex_model: string;
  claude_model: string;
  codex_path: string;
  agy_path: string;
  claude_path: string;
  deepseek_base_url: string;
  deepseek_api_key_configured: boolean;
  deepseek_api_key_masked: string;
  deepseek_model: string;
  openai_base_url: string;
  openai_api_key_configured: boolean;
  openai_api_key_masked: string;
  openai_model: string;
  auto_extract_memory: boolean;
  default_task_engine: TaskEngineName;
  default_workdir: string;
  require_task_approval: boolean;
  default_collab_mode: CollabMode;
  worktree_auto_cleanup: boolean;
  max_concurrent_agents: number;
  default_verify_command: string;
  webhook_url: string;
  webhook_enabled: boolean;
  user_avatar: string;
}

export interface SystemStatus {
  app_name: string;
  app_version: string;
  data_dir: string;
  memory_dir: string;
  lan_urls: string[];
  codex: BinaryStatus;
  agy: BinaryStatus;
  claude: BinaryStatus;
  settings: SettingsPublic;
}

export interface AgentCatalogItem {
  id: string;
  name: string;
  engine: TaskEngineName;
  role: string;
  default_sandbox: SandboxMode;
  description: string;
  available: boolean;
  status_label: string;
  version: string | null;
  is_custom?: boolean;
  provider?: string;
  icon?: string;
  base_engine?: string;
  base_url?: string;
  api_key_configured?: boolean;
  api_key_masked?: string;
  model?: string;
  cli_command?: string;
  cli_args_template?: string;
  system_prompt?: string;
  setup_kind?: "cli" | "api" | "none";
  binary_path?: string | null;
  custom_binary_path?: string;
  install_command?: string;
  login_command?: string;
  supports_install?: boolean;
}

export interface AgentInstallResponse {
  agent_id: string;
  success: boolean;
  command: string;
  exit_code: number;
  output: string;
  agent: AgentCatalogItem;
}

export interface AgentOpenLoginResponse {
  agent_id: string;
  launched: boolean;
  command: string;
  message: string;
}

export interface ModelOptionItem {
  id: string;
  label: string;
  efforts: string[];
  default_effort: string;
  effort_mode: "none" | "suffix" | "param";
  effort_map: Record<string, string>;
}

export interface EngineModelCatalog {
  engine: string;
  default_model: string;
  default_effort: string;
  models: ModelOptionItem[];
}

export interface ModelCatalogResponse {
  engines: Record<string, EngineModelCatalog>;
}

export interface CustomAgentPayload {
  name: string;
  provider: CustomAgentProvider;
  base_engine?: string;
  base_url?: string;
  api_key?: string;
  clear_api_key?: boolean;
  model?: string;
  cli_command?: string;
  cli_args_template?: string;
  icon?: string;
  default_sandbox?: SandboxMode;
  description?: string;
  system_prompt?: string;
}

export interface MemoryItem {
  id: string;
  layer: MemoryLayer;
  title: string;
  content: string;
  tags: string[];
  status: MemoryStatus;
  pinned: boolean;
  importance: number;
  source_conversation_id?: string | null;
  source_message_id?: string | null;
  created_at: string;
  updated_at: string;
}

export interface AgentRoleSpec {
  role: string;
  display_name: string;
  description: string;
  default_sandbox: SandboxMode;
}

export interface ConversationMemberCreate {
  agent_key?: string;
  display_name?: string;
  role: string;
  engine?: MemberEngineOption;
  model?: string;
  sandbox?: SandboxMode;
  system_prompt?: string;
}

export interface ConversationMemberItem {
  id: string;
  conversation_id: string;
  agent_key: string;
  display_name: string;
  role: string;
  engine: MemberEngineOption;
  model: string;
  sandbox: SandboxMode;
  system_prompt: string;
  sort_order: number;
  created_at: string;
}

export interface ConversationSummary {
  id: string;
  title: string;
  member_count: number;
  members: ConversationMemberItem[];
  created_at: string;
  updated_at: string;
}

export interface ChatMessage {
  id: string;
  conversation_id: string;
  role: "user" | "assistant" | "system";
  content: string;
  meta: {
    engine?: string;
    model?: string;
    sender_name?: string;
    sender_role?: string;
    sender_key?: string;
    sender_icon?: string;
    is_error?: boolean;
    duration_ms?: number;
    reply_mode?: ReplyMode;
    reply_to_sender?: string;
    created_memories?: MemoryItem[];
    suggested_task_id?: string | null;
    collab_run_id?: string | null;
  };
  created_at: string;
}

export interface TaskItem {
  id: string;
  title: string;
  engine: TaskEngineName;
  workdir: string;
  prompt: string;
  sandbox: SandboxMode;
  model: string;
  status: TaskStatus;
  conversation_id: string | null;
  summary: string;
  error: string;
  exit_code: number | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
}

export interface TaskEventItem {
  id: number;
  task_id: string;
  event_type: string;
  content: string;
  raw_json: string;
  created_at: string;
}

export interface CollabStepItem {
  id: string;
  run_id: string;
  step_order: number;
  wave: number;
  role: string;
  title: string;
  engine: TaskEngineName;
  model: string;
  sandbox: SandboxMode;
  prompt: string;
  depends_on: number[];
  status: CollabStepStatus;
  output_summary: string;
  error: string;
  commit_sha: string;
  task_id: string | null;
  duration_ms?: number;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
}

export interface CollabMessageItem {
  id: string;
  run_id: string;
  step_id: string | null;
  sender_role: string;
  receiver_role: string;
  msg_type: "plan" | "handoff" | "result" | "feedback" | "system";
  content: string;
  meta: Record<string, unknown>;
  created_at: string;
}

export interface CollabRunItem {
  id: string;
  conversation_id: string | null;
  title: string;
  goal: string;
  repo_dir: string;
  base_branch: string;
  worktree_branch: string;
  worktree_path: string;
  mode: CollabMode;
  status: CollabRunStatus;
  summary: string;
  error: string;
  diff_stat: string;
  changed_files: string[];
  merge_commit_sha: string;
  verify_command?: string;
  verify_commit_sha: string;
  verify_exit_code?: number | null;
  verify_duration_ms?: number;
  verify_output?: string;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
}

export interface CollabRunDetail {
  run: CollabRunItem;
  steps: CollabStepItem[];
  messages: CollabMessageItem[];
}

export interface CollabDiffResponse {
  head_sha: string;
  base_sha: string;
  dirty_status: string;
  run_id: string;
  base_branch: string;
  worktree_branch: string;
  diff_stat: string;
  changed_files: { status: string; path: string }[];
  commits: { sha: string; short_sha: string; message: string }[];
  diff: string;
  truncated: boolean;
}

export interface CollabMergeResult {
  run: CollabRunItem;
  merge_commit_sha: string;
  cleaned_up: boolean;
}

export interface CollabReportResponse {
  run_id: string;
  filename: string;
  markdown: string;
}

export interface WorkflowStepSpec {
  role: string;
  title: string;
  engine: MemberEngineOption;
  model: string;
  sandbox: SandboxMode;
  wave: number;
  prompt: string;
  depends_on: number[];
}

export interface WorkflowPreview {
  steps: WorkflowStepSpec[];
  assignments: { engine: TaskEngineName; model: string; source: string; issue: string }[];
  verify_command: string;
  default_verify_command: string;
}

export interface WorkflowTemplateItem {
  id: string;
  name: string;
  description: string;
  category: string;
  verify_command: string;
  steps: WorkflowStepSpec[];
  is_builtin: boolean;
  created_at: string;
  updated_at: string;
}

export interface WebhookTestResponse {
  ok: boolean;
  status_code: number | null;
  message: string;
}

export interface ChatSendResponse {
  conversation: ConversationSummary;
  user_message: ChatMessage;
  assistant_message: ChatMessage;
  assistant_messages?: ChatMessage[];
  created_memories: MemoryItem[];
  suggested_task: TaskItem | null;
  collab_run: CollabRunDetail | null;
  engine_used: string;
  model_used: string;
}
