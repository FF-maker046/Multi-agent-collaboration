export type MemoryLayer = "profile" | "active" | "knowledge";
export type MemoryStatus = "active" | "done" | "archived";
export type BrainEngineName = "agy" | "codex" | "openai" | "mock";
export type TaskEngineName = "codex" | "agy" | "mock";
export type SandboxMode = "read-only" | "workspace-write";
export type TaskStatus =
  | "pending_approval"
  | "running"
  | "completed"
  | "failed"
  | "rejected"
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
  openai_base_url: string;
  openai_api_key_configured: boolean;
  openai_api_key_masked: string;
  openai_model: string;
  auto_extract_memory: boolean;
  default_task_engine: TaskEngineName;
  default_workdir: string;
  require_task_approval: boolean;
}

export interface SystemStatus {
  app_name: string;
  data_dir: string;
  memory_dir: string;
  lan_urls: string[];
  codex: BinaryStatus;
  agy: BinaryStatus;
  settings: SettingsPublic;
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

export interface ConversationSummary {
  id: string;
  title: string;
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
    created_memories?: MemoryItem[];
    suggested_task_id?: string | null;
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

export interface ChatSendResponse {
  conversation: ConversationSummary;
  user_message: ChatMessage;
  assistant_message: ChatMessage;
  created_memories: MemoryItem[];
  suggested_task: TaskItem | null;
  engine_used: string;
  model_used: string;
}
