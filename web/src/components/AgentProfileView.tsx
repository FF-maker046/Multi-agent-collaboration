import {
  Check,
  Copy,
  Download,
  KeyRound,
  Loader2,
  MessageSquare,
  Pencil,
  RefreshCw,
  Terminal,
  Trash2,
  UserPlus,
} from "lucide-react";
import { useEffect, useState } from "react";
import { api } from "../api";
import type { AgentCatalogItem, AgentInstallResponse } from "../types";
import { AgentIcon } from "./AgentIcon";

interface Props {
  agent: AgentCatalogItem;
  onStartDirectChat: (agent: AgentCatalogItem) => Promise<void>;
  onPullIntoGroup: (agent: AgentCatalogItem) => void;
  onEdit?: (agent: AgentCatalogItem) => void;
  onDelete?: (agent: AgentCatalogItem) => Promise<void>;
  onRefreshAgents: () => Promise<void>;
  onOpenApiFallback: (agent: AgentCatalogItem) => void;
}

const PROVIDER_LABEL: Record<string, string> = {
  builtin: "内置引擎",
  openai_compat: "OpenAI 兼容 API",
  cli: "本地 CLI 命令",
};

/**
 * 仿 PC 微信通讯录右侧「好友名片页」。
 * 针对未就绪的 CLI / API Agent，就地提供一键安装、复制命令、指定路径、终端登录、改用 API 或直接填 Key。
 */
export function AgentProfileView({
  agent,
  onStartDirectChat,
  onPullIntoGroup,
  onEdit,
  onDelete,
  onRefreshAgents,
  onOpenApiFallback,
}: Props) {
  const iconKey = agent.is_custom ? agent.icon || "bot" : agent.engine;

  // CLI 就地安装 / 路径 / 登录状态
  const [installing, setInstalling] = useState(false);
  const [rechecking, setRechecking] = useState(false);
  const [copiedCmd, setCopiedCmd] = useState(false);
  const [installResult, setInstallResult] = useState<AgentInstallResponse | null>(null);
  const [customPath, setCustomPath] = useState(agent.custom_binary_path || "");
  const [savingPath, setSavingPath] = useState(false);
  const [openingLogin, setOpeningLogin] = useState(false);
  const [notice, setNotice] = useState<{ type: "ok" | "err"; text: string } | null>(null);

  // 内置 API Agent（DeepSeek Harness）就地配置表单
  const [apiBaseUrl, setApiBaseUrl] = useState(agent.base_url || "https://api.deepseek.com/v1");
  const [apiKey, setApiKey] = useState("");
  const [apiModel, setApiModel] = useState(agent.model || "deepseek-chat");
  const [savingApi, setSavingApi] = useState(false);

  useEffect(() => {
    setInstalling(false);
    setRechecking(false);
    setCopiedCmd(false);
    setInstallResult(null);
    setCustomPath(agent.custom_binary_path || "");
    setSavingPath(false);
    setOpeningLogin(false);
    setNotice(null);
    setApiBaseUrl(agent.base_url || "https://api.deepseek.com/v1");
    setApiKey("");
    setApiModel(agent.model || "deepseek-chat");
    setSavingApi(false);
  }, [agent.id, agent.custom_binary_path, agent.base_url, agent.model]);

  const handleCopyCommand = async () => {
    if (!agent.install_command) return;
    try {
      await navigator.clipboard.writeText(agent.install_command);
      setCopiedCmd(true);
      window.setTimeout(() => setCopiedCmd(false), 1800);
    } catch {
      setNotice({ type: "err", text: "复制失败，请手动选中命令复制。" });
    }
  };

  const handleInstallCli = async () => {
    setInstalling(true);
    setNotice(null);
    setInstallResult(null);
    try {
      const res = await api.installAgent(agent.id);
      setInstallResult(res);
      await onRefreshAgents();
      if (res.success) {
        setNotice({ type: "ok", text: "CLI 安装完成并已识别，可点「终端登录」完成账号授权。" });
      }
    } catch (err) {
      setNotice({ type: "err", text: err instanceof Error ? err.message : "一键安装请求失败" });
    } finally {
      setInstalling(false);
    }
  };

  const handleRecheck = async () => {
    setRechecking(true);
    setNotice(null);
    try {
      await onRefreshAgents();
      setNotice({ type: "ok", text: "已重新检测本地环境。" });
    } catch (err) {
      setNotice({ type: "err", text: err instanceof Error ? err.message : "检测失败" });
    } finally {
      setRechecking(false);
    }
  };

  const handleSaveCustomPath = async (e: React.FormEvent) => {
    e.preventDefault();
    const fieldMap: Record<string, string> = {
      codex: "codex_path",
      agy: "agy_path",
      claude: "claude_path",
    };
    const key = fieldMap[agent.id];
    if (!key) return;
    setSavingPath(true);
    setNotice(null);
    try {
      await api.updateSettings({ [key]: customPath.trim() });
      await onRefreshAgents();
      setNotice({
        type: "ok",
        text: customPath.trim() ? "已保存自定义路径并重新检测。" : "已清除自定义路径，恢复自动探测。",
      });
    } catch (err) {
      setNotice({ type: "err", text: err instanceof Error ? err.message : "保存路径失败" });
    } finally {
      setSavingPath(false);
    }
  };

  const handleOpenLogin = async () => {
    setOpeningLogin(true);
    setNotice(null);
    try {
      const res = await api.openAgentLogin(agent.id);
      setNotice({ type: res.launched ? "ok" : "err", text: res.message });
    } catch (err) {
      setNotice({ type: "err", text: err instanceof Error ? err.message : "打开登录终端失败" });
    } finally {
      setOpeningLogin(false);
    }
  };

  const handleSaveBuiltinApi = async (e: React.FormEvent) => {
    e.preventDefault();
    if (agent.id !== "deepseek") return;
    setSavingApi(true);
    setNotice(null);
    try {
      const payload: Record<string, unknown> = {
        deepseek_base_url: apiBaseUrl.trim() || "https://api.deepseek.com/v1",
        deepseek_model: apiModel.trim() || "deepseek-chat",
      };
      if (apiKey.trim()) {
        payload.deepseek_api_key = apiKey.trim();
      }
      await api.updateSettings(payload);
      setApiKey("");
      await onRefreshAgents();
      setNotice({ type: "ok", text: "DeepSeek API 配置已保存。" });
    } catch (err) {
      setNotice({ type: "err", text: err instanceof Error ? err.message : "保存 API 配置失败" });
    } finally {
      setSavingApi(false);
    }
  };

  const handleClearBuiltinApiKey = async () => {
    if (agent.id !== "deepseek") return;
    setSavingApi(true);
    setNotice(null);
    try {
      await api.updateSettings({ clear_deepseek_api_key: true });
      await onRefreshAgents();
      setNotice({ type: "ok", text: "已清空 DeepSeek API Key。" });
    } catch (err) {
      setNotice({ type: "err", text: err instanceof Error ? err.message : "清空失败" });
    } finally {
      setSavingApi(false);
    }
  };

  const renderApiForm = () => (
    <form className="profile-inline-form" onSubmit={(e) => void handleSaveBuiltinApi(e)}>
      <div className="field">
        <label className="field-label">Base URL</label>
        <input
          className="input"
          value={apiBaseUrl}
          onChange={(e) => setApiBaseUrl(e.target.value)}
          placeholder="https://api.deepseek.com/v1"
        />
      </div>
      <div className="field">
        <label className="field-label">
          API Key {agent.api_key_configured ? `（已保存：${agent.api_key_masked}，留空保留）` : "（必填）"}
        </label>
        <input
          className="input"
          type="password"
          value={apiKey}
          onChange={(e) => setApiKey(e.target.value)}
          placeholder={agent.api_key_configured ? "留空则不覆盖当前 Key" : "sk-..."}
        />
      </div>
      <div className="field">
        <label className="field-label">默认模型</label>
        <input
          className="input"
          value={apiModel}
          onChange={(e) => setApiModel(e.target.value)}
          placeholder="deepseek-chat"
        />
      </div>
      <div className="profile-actions">
        <button type="submit" className="btn btn-primary" disabled={savingApi}>
          {savingApi ? <Loader2 size={13} className="spin" /> : <KeyRound size={13} />}
          {savingApi ? "保存中..." : "保存配置"}
        </button>
        {agent.api_key_configured && (
          <button
            type="button"
            className="btn"
            disabled={savingApi}
            onClick={() => void handleClearBuiltinApiKey()}
          >
            清空 Key
          </button>
        )}
      </div>
    </form>
  );

  const renderPathOverride = () => (
    <form className="profile-inline-form" onSubmit={(e) => void handleSaveCustomPath(e)}>
      <div className="field">
        <label className="field-label">可执行文件绝对路径（留空恢复自动探测）</label>
        <input
          className="input mono-input"
          value={customPath}
          onChange={(e) => setCustomPath(e.target.value)}
          placeholder={`例如 C:\\Users\\...\\${agent.id}.exe`}
        />
      </div>
      <div className="profile-actions">
        <button type="submit" className="btn" disabled={savingPath}>
          {savingPath ? "保存中..." : "保存并检测"}
        </button>
      </div>
    </form>
  );

  return (
    <div className="panel-scroll">
      <div className="profile-card">
        <div className="profile-head">
          <div className="profile-avatar">
            <AgentIcon agent={iconKey} size={28} />
            <span className={`wx-online-dot ${agent.available ? "on" : ""}`} />
          </div>
          <div style={{ minWidth: 0, flex: 1 }}>
            <div className="profile-name-row">
              <h2 className="profile-name">{agent.name}</h2>
              <span className={`pill ${agent.available ? "success" : ""}`}>
                {agent.status_label}
              </span>
              {agent.is_custom && <span className="pill">自定义</span>}
            </div>
            <div className="profile-id">
              id: {agent.id} · engine: {agent.engine}
            </div>
          </div>
        </div>

        <div className="profile-desc">{agent.description}</div>

        <div className="profile-meta-table">
          <div className="profile-meta-row">
            <span className="profile-meta-key">接入方式</span>
            <span className="profile-meta-val">
              {agent.is_custom
                ? PROVIDER_LABEL[agent.provider || "builtin"] ?? agent.provider
                : "平台内置适配器"}
            </span>
          </div>
          <div className="profile-meta-row">
            <span className="profile-meta-key">默认权限</span>
            <span className="profile-meta-val">
              {agent.default_sandbox === "workspace-write" ? "RW（允许写入隔离分支）" : "RO（只读分析审查）"}
            </span>
          </div>
          {agent.version && (
            <div className="profile-meta-row">
              <span className="profile-meta-key">版本 / 模型</span>
              <span className="profile-meta-val">{agent.version}</span>
            </div>
          )}
          {agent.binary_path && (
            <div className="profile-meta-row">
              <span className="profile-meta-key">CLI 路径</span>
              <span className="profile-meta-val">{agent.binary_path}</span>
            </div>
          )}
          {agent.base_url && (
            <div className="profile-meta-row">
              <span className="profile-meta-key">接口地址</span>
              <span className="profile-meta-val">{agent.base_url}</span>
            </div>
          )}
          {agent.cli_command && (
            <div className="profile-meta-row">
              <span className="profile-meta-key">CLI 命令</span>
              <span className="profile-meta-val">
                {agent.cli_command} {agent.cli_args_template || "{prompt}"}
              </span>
            </div>
          )}
          {agent.system_prompt && (
            <div className="profile-meta-row">
              <span className="profile-meta-key">专属提示词</span>
              <span className="profile-meta-val" style={{ whiteSpace: "pre-wrap" }}>
                {agent.system_prompt}
              </span>
            </div>
          )}
        </div>

        {/* 未安装 CLI：就地快速启用区 */}
        {agent.setup_kind === "cli" && !agent.available && (
          <div className="profile-setup-box">
            <div className="profile-setup-head">
              <span className="profile-setup-title">快速启用</span>
              <span className="profile-setup-hint">装好后自动识别，无需重启平台</span>
            </div>

            {agent.install_command && (
              <div className="profile-cmd-row">
                <code className="profile-cmd-code">{agent.install_command}</code>
                <button
                  type="button"
                  className="btn"
                  style={{ padding: "4px 8px", flexShrink: 0 }}
                  onClick={() => void handleCopyCommand()}
                  title="复制官方安装命令"
                >
                  {copiedCmd ? <Check size={13} /> : <Copy size={13} />}
                  {copiedCmd ? "已复制" : "复制"}
                </button>
              </div>
            )}

            <div className="profile-actions">
              {agent.supports_install && (
                <button
                  type="button"
                  className="btn btn-primary"
                  disabled={installing}
                  onClick={() => void handleInstallCli()}
                >
                  {installing ? <Loader2 size={14} className="spin" /> : <Download size={14} />}
                  {installing ? "正在安装..." : "一键安装 CLI"}
                </button>
              )}
              <button
                type="button"
                className="btn"
                disabled={rechecking || installing}
                onClick={() => void handleRecheck()}
              >
                <RefreshCw size={13} className={rechecking ? "spin" : undefined} />
                重新检测
              </button>
              <button
                type="button"
                className="btn"
                disabled={installing}
                onClick={() => onOpenApiFallback(agent)}
              >
                <KeyRound size={13} /> 改用 API 接入
              </button>
            </div>

            {installResult && (
              <div className={`profile-install-log ${installResult.success ? "ok" : "err"}`}>
                <div className="profile-install-log-head">
                  <span>{installResult.success ? "安装成功" : `安装未完成（退出码 ${installResult.exit_code}）`}</span>
                </div>
                <pre>{installResult.output}</pre>
              </div>
            )}

            <details className="profile-details">
              <summary>已有 CLI？手动指定可执行文件路径</summary>
              <div className="profile-details-body">{renderPathOverride()}</div>
            </details>
          </div>
        )}

        {/* 内置 API 类 Agent（DeepSeek Harness）：就地配置 Key */}
        {agent.setup_kind === "api" && !agent.available && (
          <div className="profile-setup-box">
            <div className="profile-setup-head">
              <span className="profile-setup-title">配置 API 密钥</span>
              <span className="profile-setup-hint">保存后立即生效</span>
            </div>
            {renderApiForm()}
          </div>
        )}

        {agent.setup_kind === "api" && agent.available && (
          <details className="profile-details standalone">
            <summary>修改 API 配置</summary>
            <div className="profile-details-body">{renderApiForm()}</div>
          </details>
        )}

        {notice && (
          <div className={`profile-notice ${notice.type}`}>
            {notice.text}
          </div>
        )}

        <div className="profile-actions">
          <button
            type="button"
            className={agent.available ? "btn btn-primary" : "btn"}
            onClick={() => void onStartDirectChat(agent)}
          >
            <MessageSquare size={14} /> 发消息（1v1 单聊）
          </button>
          <button
            type="button"
            className="btn"
            onClick={() => onPullIntoGroup(agent)}
          >
            <UserPlus size={14} /> 拉入群聊
          </button>
          {agent.setup_kind === "cli" && agent.available && (
            <button
              type="button"
              className="btn"
              disabled={openingLogin}
              onClick={() => void handleOpenLogin()}
            >
              <Terminal size={13} /> {openingLogin ? "正在打开..." : "终端登录"}
            </button>
          )}
          {agent.is_custom && onEdit && (
            <button type="button" className="btn" onClick={() => onEdit(agent)}>
              <Pencil size={13} /> 编辑
            </button>
          )}
          {agent.is_custom && onDelete && (
            <button
              type="button"
              className="btn btn-danger"
              onClick={() => void onDelete(agent)}
            >
              <Trash2 size={13} /> 删除
            </button>
          )}
        </div>

        {/* 已就绪 CLI 也保留极简路径覆写折叠块，方便切换版本 */}
        {agent.setup_kind === "cli" && agent.available && (
          <details className="profile-details standalone">
            <summary>修改 CLI 路径</summary>
            <div className="profile-details-body">{renderPathOverride()}</div>
          </details>
        )}
      </div>
    </div>
  );
}
