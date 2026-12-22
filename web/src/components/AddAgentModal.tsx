import { X } from "lucide-react";
import { useEffect, useState } from "react";
import type {
  AgentCatalogItem,
  CustomAgentPayload,
  CustomAgentProvider,
  SandboxMode,
} from "../types";
import { AgentIcon, CUSTOM_ICON_OPTIONS } from "./AgentIcon";

interface Props {
  open: boolean;
  editingAgent: AgentCatalogItem | null;
  preset?: Partial<CustomAgentPayload> | null;
  onClose: () => void;
  onSave: (payload: CustomAgentPayload, editingId?: string) => Promise<void>;
}

export function AddAgentModal({ open, editingAgent, preset, onClose, onSave }: Props) {
  const [name, setName] = useState("");
  const [provider, setProvider] = useState<CustomAgentProvider>("openai_compat");
  const [baseEngine, setBaseEngine] = useState("mock");
  const [baseUrl, setBaseUrl] = useState("https://api.openai.com/v1");
  const [apiKey, setApiKey] = useState("");
  const [model, setModel] = useState("");
  const [cliCommand, setCliCommand] = useState("");
  const [cliArgs, setCliArgs] = useState("{prompt}");
  const [icon, setIcon] = useState("bot");
  const [sandbox, setSandbox] = useState<SandboxMode>("read-only");
  const [description, setDescription] = useState("");
  const [systemPrompt, setSystemPrompt] = useState("");
  const [busy, setBusy] = useState(false);
  const [errorMsg, setErrorMsg] = useState("");

  useEffect(() => {
    if (!open) return;
    setErrorMsg("");
    if (editingAgent) {
      setName(editingAgent.name);
      setProvider((editingAgent.provider as CustomAgentProvider) || "openai_compat");
      setBaseEngine(editingAgent.base_engine || "mock");
      setBaseUrl(editingAgent.base_url || "https://api.openai.com/v1");
      setApiKey("");
      setModel(editingAgent.model || "");
      setCliCommand(editingAgent.cli_command || "");
      setCliArgs(editingAgent.cli_args_template || "{prompt}");
      setIcon(editingAgent.icon || "bot");
      setSandbox(editingAgent.default_sandbox || "read-only");
      setDescription(editingAgent.description || "");
      setSystemPrompt(editingAgent.system_prompt || "");
    } else {
      setName(preset?.name ?? "");
      setProvider(preset?.provider ?? "openai_compat");
      setBaseEngine(preset?.base_engine ?? "mock");
      setBaseUrl(preset?.base_url ?? "https://api.openai.com/v1");
      setApiKey("");
      setModel(preset?.model ?? "");
      setCliCommand(preset?.cli_command ?? "");
      setCliArgs(preset?.cli_args_template ?? "{prompt}");
      setIcon(preset?.icon ?? "bot");
      setSandbox(preset?.default_sandbox ?? "read-only");
      setDescription(preset?.description ?? "");
      setSystemPrompt(preset?.system_prompt ?? "");
    }
  }, [open, editingAgent, preset]);

  if (!open) return null;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!name.trim()) {
      setErrorMsg("请填写 Agent 名称");
      return;
    }
    if (provider === "openai_compat" && !baseUrl.trim()) {
      setErrorMsg("请填写兼容 API 的 Base URL");
      return;
    }
    if (provider === "cli" && !cliCommand.trim()) {
      setErrorMsg("请填写本地 CLI 命令名称或路径");
      return;
    }

    setBusy(true);
    setErrorMsg("");
    try {
      await onSave(
        {
          name: name.trim(),
          provider,
          base_engine: baseEngine,
          base_url: baseUrl.trim(),
          api_key: apiKey.trim() || undefined,
          model: model.trim(),
          cli_command: cliCommand.trim(),
          cli_args_template: cliArgs.trim() || "{prompt}",
          icon,
          default_sandbox: sandbox,
          description: description.trim(),
          system_prompt: systemPrompt.trim(),
        },
        editingAgent?.id
      );
      onClose();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "保存失败");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <form
        className="modal-dialog"
        style={{ width: "min(540px, 95vw)" }}
        onClick={(e) => e.stopPropagation()}
        onSubmit={(e) => void handleSubmit(e)}
      >
        <div className="modal-head">
          <div>
            <div className="modal-title">
              {editingAgent ? "编辑自定义 Agent" : "添加自定义 Agent"}
            </div>
            <div className="modal-subtitle">
              添加后会永久出现在「通讯录」，支持 1v1 单独直连对话和自由拉群
            </div>
          </div>
          <button type="button" className="icon-btn-ghost" onClick={onClose}>
            <X size={16} />
          </button>
        </div>

        <div className="modal-form-body">
          <div style={{ display: "grid", gridTemplateColumns: "1fr 140px", gap: 10 }}>
            <div className="field">
              <label>Agent 名称 *</label>
              <input
                className="input"
                placeholder="例如：Qwen Coder、Gemini CLI、安全审计员"
                value={name}
                onChange={(e) => setName(e.target.value)}
                maxLength={40}
              />
            </div>
            <div className="field">
              <label>默认权限</label>
              <select
                className="select"
                value={sandbox}
                onChange={(e) => setSandbox(e.target.value as SandboxMode)}
              >
                <option value="read-only">RO 只读</option>
                <option value="workspace-write">RW 可写</option>
              </select>
            </div>
          </div>

          <div className="field">
            <label>图标样式</label>
            <div className="icon-picker-row">
              {CUSTOM_ICON_OPTIONS.map((opt) => (
                <button
                  key={opt.key}
                  type="button"
                  className={`icon-picker-btn ${icon === opt.key ? "active" : ""}`}
                  onClick={() => setIcon(opt.key)}
                >
                  <AgentIcon agent={opt.key} size={15} />
                  <span>{opt.label}</span>
                </button>
              ))}
            </div>
          </div>

          <div className="field">
            <label>接入方式</label>
            <div className="segmented" style={{ width: "fit-content" }}>
              <button
                type="button"
                className={`mode-chip ${provider === "openai_compat" ? "active" : ""}`}
                onClick={() => setProvider("openai_compat")}
              >
                OpenAI 兼容 API
              </button>
              <button
                type="button"
                className={`mode-chip ${provider === "cli" ? "active" : ""}`}
                onClick={() => setProvider("cli")}
              >
                本地 CLI 命令
              </button>
              <button
                type="button"
                className={`mode-chip ${provider === "builtin" ? "active" : ""}`}
                onClick={() => setProvider("builtin")}
              >
                复用内置引擎
              </button>
            </div>
          </div>

          {provider === "openai_compat" && (
            <>
              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10 }}>
                <div className="field">
                  <label>Base URL *</label>
                  <input
                    className="input"
                    placeholder="https://api.openai.com/v1 或 http://localhost:11434/v1"
                    value={baseUrl}
                    onChange={(e) => setBaseUrl(e.target.value)}
                  />
                </div>
                <div className="field">
                  <label>模型名称</label>
                  <input
                    className="input"
                    placeholder="如 qwen2.5-coder、gpt-4.1"
                    value={model}
                    onChange={(e) => setModel(e.target.value)}
                  />
                </div>
              </div>
              <div className="field">
                <label>
                  API Key{" "}
                  {editingAgent?.api_key_configured
                    ? `（已保存: ${editingAgent.api_key_masked}，留空保留）`
                    : "（本地 Ollama 可留空）"}
                </label>
                <input
                  className="input"
                  type="password"
                  placeholder={editingAgent?.api_key_configured ? "留空则保留原 Key" : "sk-..."}
                  value={apiKey}
                  onChange={(e) => setApiKey(e.target.value)}
                />
              </div>
            </>
          )}

          {provider === "cli" && (
            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10 }}>
              <div className="field">
                <label>CLI 命令 *</label>
                <input
                  className="input"
                  placeholder="例如 gemini、qwen、aider"
                  value={cliCommand}
                  onChange={(e) => setCliCommand(e.target.value)}
                />
              </div>
              <div className="field">
                <label>参数模板（支持 {"{prompt}"}）</label>
                <input
                  className="input"
                  placeholder="-p {prompt}"
                  value={cliArgs}
                  onChange={(e) => setCliArgs(e.target.value)}
                />
              </div>
            </div>
          )}

          {provider === "builtin" && (
            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10 }}>
              <div className="field">
                <label>底层内置引擎</label>
                <select
                  className="select"
                  value={baseEngine}
                  onChange={(e) => setBaseEngine(e.target.value)}
                >
                  <option value="codex">Codex</option>
                  <option value="agy">Antigravity</option>
                  <option value="deepseek">DeepSeek Harness</option>
                  <option value="claude">Claude Code</option>
                  <option value="mock">Mock 演练</option>
                </select>
              </div>
              <div className="field">
                <label>指定模型（可选）</label>
                <input
                  className="input"
                  placeholder="留空跟随默认"
                  value={model}
                  onChange={(e) => setModel(e.target.value)}
                />
              </div>
            </div>
          )}

          <div className="field">
            <label>简介（可选）</label>
            <input
              className="input"
              placeholder="一句话说明这个 Agent 擅长什么"
              value={description}
              onChange={(e) => setDescription(e.target.value)}
            />
          </div>

          <div className="field">
            <label>专属系统提示词 / 人设（可选）</label>
            <textarea
              className="textarea"
              rows={2}
              placeholder="例如：只从安全漏洞与越权风险角度审查改动，先给风险等级再给修复建议。"
              value={systemPrompt}
              onChange={(e) => setSystemPrompt(e.target.value)}
            />
          </div>

          {errorMsg && <div className="collab-step-error">{errorMsg}</div>}
        </div>

        <div className="modal-foot">
          <span className="modal-mono-muted">保存后立即同步至 Agent 通讯录</span>
          <div style={{ display: "flex", gap: 8 }}>
            <button type="button" className="btn btn-sm" onClick={onClose}>
              取消
            </button>
            <button type="submit" className="btn btn-primary btn-sm" disabled={busy}>
              {busy ? "保存中…" : editingAgent ? "保存修改" : "添加到通讯录"}
            </button>
          </div>
        </div>
      </form>
    </div>
  );
}
