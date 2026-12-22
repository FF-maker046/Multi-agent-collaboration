import { Bell, CheckCircle2, RefreshCw, Save, Smartphone, Terminal, XCircle } from "lucide-react";
import { useEffect, useState } from "react";
import { api } from "../api";
import type { BrainEngineName, SystemStatus, TaskEngineName } from "../types";

interface Props {
  status: SystemStatus;
  onUpdated: () => Promise<void>;
}

/**
 * 精简设置页：
 * - 2 张核心卡片（工作区偏好 + 本机 CLI 与 DeepSeek 凭据）
 * - 1 个低频折叠项（手机局域网 PWA 与数据目录）
 * 协作模式 A/B 与各成员模型直接在聊天输入框上方切换；自定义 OpenAI 兼容接口统一由通讯录「+ 添加自定义 Agent」管理。
 */
export function SettingsPanel({ status, onUpdated }: Props) {
  const s = status.settings;
  const [defaultEngine, setDefaultEngine] = useState<BrainEngineName>(s.brain_engine);
  const [agyModel, setAgyModel] = useState(s.agy_model);
  const [codexModel, setCodexModel] = useState(s.codex_model);
  const [deepseekBaseUrl, setDeepseekBaseUrl] = useState(s.deepseek_base_url ?? "https://api.deepseek.com/v1");
  const [deepseekApiKey, setDeepseekApiKey] = useState("");
  const [deepseekModel, setDeepseekModel] = useState(s.deepseek_model ?? "deepseek-chat");
  const [defaultWorkdir, setDefaultWorkdir] = useState(s.default_workdir);
  const [autoExtract, setAutoExtract] = useState(s.auto_extract_memory);
  const [worktreeAutoCleanup, setWorktreeAutoCleanup] = useState<boolean>(s.worktree_auto_cleanup ?? true);
  const [maxConcurrent, setMaxConcurrent] = useState<number>(s.max_concurrent_agents ?? 3);
  const [defaultVerifyCmd, setDefaultVerifyCmd] = useState(s.default_verify_command ?? "");
  const [webhookEnabled, setWebhookEnabled] = useState<boolean>(s.webhook_enabled ?? false);
  const [webhookUrl, setWebhookUrl] = useState(s.webhook_url ?? "");
  const [testingWebhook, setTestingWebhook] = useState(false);

  const [agyModels, setAgyModels] = useState<string[]>([]);
  const [agyLoading, setAgyLoading] = useState(false);
  const [notice, setNotice] = useState("");

  useEffect(() => {
    setDefaultEngine(s.brain_engine);
    setAgyModel(s.agy_model);
    setCodexModel(s.codex_model);
    setDeepseekBaseUrl(s.deepseek_base_url ?? "https://api.deepseek.com/v1");
    setDeepseekModel(s.deepseek_model ?? "deepseek-chat");
    setDefaultWorkdir(s.default_workdir);
    setAutoExtract(s.auto_extract_memory);
    setWorktreeAutoCleanup(s.worktree_auto_cleanup ?? true);
    setMaxConcurrent(s.max_concurrent_agents ?? 3);
    setDefaultVerifyCmd(s.default_verify_command ?? "");
    setWebhookEnabled(s.webhook_enabled ?? false);
    setWebhookUrl(s.webhook_url ?? "");
  }, [s]);

  const flashNotice = (msg: string) => {
    setNotice(msg);
    setTimeout(() => setNotice(""), 2800);
  };

  const saveWorkspaceSettings = async () => {
    const taskEngine: TaskEngineName =
      defaultEngine === "codex" ||
      defaultEngine === "agy" ||
      defaultEngine === "claude" ||
      defaultEngine === "deepseek" ||
      defaultEngine === "mock"
        ? defaultEngine
        : s.default_task_engine;

    await api.updateSettings({
      brain_engine: defaultEngine,
      default_task_engine: taskEngine,
      agy_model: agyModel,
      codex_model: codexModel,
      deepseek_base_url: deepseekBaseUrl,
      deepseek_api_key: deepseekApiKey || undefined,
      deepseek_model: deepseekModel,
      default_workdir: defaultWorkdir,
      auto_extract_memory: autoExtract,
      worktree_auto_cleanup: worktreeAutoCleanup,
      max_concurrent_agents: maxConcurrent,
      default_verify_command: defaultVerifyCmd,
      webhook_url: webhookUrl,
      webhook_enabled: webhookEnabled,
    });
    setDeepseekApiKey("");
    await onUpdated();
    flashNotice("设置已保存");
  };

  const handleTestWebhook = async () => {
    setTestingWebhook(true);
    try {
      await api.updateSettings({ webhook_url: webhookUrl, webhook_enabled: webhookEnabled });
      const res = await api.testWebhook();
      flashNotice(res.message);
    } catch (err) {
      flashNotice(err instanceof Error ? err.message : "测试推送失败");
    } finally {
      setTestingWebhook(false);
    }
  };

  const fetchAgyModels = async () => {
    setAgyLoading(true);
    try {
      const res = await api.getAgyModels();
      setAgyModels(res.models);
      if (res.models.length === 0) {
        flashNotice("未获取到模型列表，请先安装并登录 agy");
      }
    } finally {
      setAgyLoading(false);
    }
  };

  return (
    <div className="panel-scroll" style={{ maxWidth: 820 }}>
      {notice && (
        <div className="pill success" style={{ alignSelf: "flex-start", padding: "4px 10px" }}>
          {notice}
        </div>
      )}

      {/* 核心卡片 1：工作区与默认协调偏好 */}
      <div className="card">
        <div className="card-title">
          <span>工作区与默认偏好</span>
          <span className="modal-mono-muted">
            {status.app_name} V{status.app_version}
          </span>
        </div>

        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))", gap: 10 }}>
          <div className="field">
            <label>默认代码仓库目录</label>
            <input
              className="input"
              value={defaultWorkdir}
              onChange={(e) => setDefaultWorkdir(e.target.value)}
            />
          </div>
          <div className="field">
            <label>群聊默认协调引擎（1v1 单聊不受此项限制）</label>
            <select
              className="select"
              value={defaultEngine}
              onChange={(e) => setDefaultEngine(e.target.value as BrainEngineName)}
            >
              <option value="codex">Codex CLI</option>
              <option value="agy">Antigravity CLI</option>
              <option value="claude">Claude Code CLI</option>
              <option value="deepseek">DeepSeek Harness</option>
              <option value="mock">Mock 离线演练</option>
            </select>
          </div>
        </div>

        {defaultEngine === "codex" && (
          <div className="field">
            <label>Codex 指定模型（留空使用本机默认）</label>
            <input
              className="input"
              placeholder="留空即可"
              value={codexModel}
              onChange={(e) => setCodexModel(e.target.value)}
            />
          </div>
        )}

        {defaultEngine === "agy" && (
          <div className="field">
            <label>Antigravity 指定模型（留空使用账号默认）</label>
            <div style={{ display: "flex", gap: 8 }}>
              <input
                className="input"
                placeholder="留空或点击读取"
                value={agyModel}
                onChange={(e) => setAgyModel(e.target.value)}
              />
              <button
                type="button"
                className="btn btn-sm"
                disabled={agyLoading}
                onClick={() => void fetchAgyModels()}
              >
                {agyLoading ? "读取中…" : "读取模型"}
              </button>
            </div>
            {agyModels.length > 0 && (
              <div style={{ display: "flex", flexWrap: "wrap", gap: 6, marginTop: 4 }}>
                {agyModels.map((m) => (
                  <button
                    key={m}
                    type="button"
                    className="btn btn-sm"
                    onClick={() => setAgyModel(m)}
                  >
                    {m}
                  </button>
                ))}
              </div>
            )}
          </div>
        )}

        <div style={{ display: "grid", gridTemplateColumns: "1fr 160px", gap: 8 }}>
          <div className="field">
            <label>默认硬性脚本验收命令（可选，留空不自动跑）</label>
            <input
              className="input mono-input"
              placeholder="例如：pytest 或 npm run build"
              value={defaultVerifyCmd}
              onChange={(e) => setDefaultVerifyCmd(e.target.value)}
            />
          </div>
          <div className="field">
            <label>最大并发 CLI 数（1~8）</label>
            <input
              className="input"
              type="number"
              min={1}
              max={8}
              value={maxConcurrent}
              onChange={(e) => setMaxConcurrent(Math.max(1, Math.min(8, Number(e.target.value) || 3)))}
            />
          </div>
        </div>

        <div style={{ display: "flex", flexDirection: "column", gap: 7, paddingTop: 2 }}>
          <label style={{ display: "flex", alignItems: "center", gap: 8, fontSize: 12.5 }}>
            <input
              type="checkbox"
              checked={worktreeAutoCleanup}
              onChange={(e) => setWorktreeAutoCleanup(e.target.checked)}
            />
            合并成功后自动清理隔离 Worktree 与临时分支
          </label>
          <label style={{ display: "flex", alignItems: "center", gap: 8, fontSize: 12.5 }}>
            <input
              type="checkbox"
              checked={autoExtract}
              onChange={(e) => setAutoExtract(e.target.checked)}
            />
            对话时自动提炼白盒记忆与待办（同轮完成，不额外耗额度）
          </label>
        </div>

        <div className="modal-mono-muted">
          提示：模式 A / B 切换直接在聊天输入框上方操作，会自动记住；其他兼容 API 或 CLI 请在「通讯录 → 右上角添加」中管理。
        </div>

        <div>
          <button
            type="button"
            className="btn btn-primary btn-sm"
            onClick={() => void saveWorkspaceSettings()}
          >
            <Save size={13} /> 保存设置
          </button>
        </div>
      </div>

      {/* 核心卡片 2：本机 CLI 环境检测与 DeepSeek 凭据 */}
      <div className="card">
        <div className="card-title">
          <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
            <Terminal size={14} /> 内置 Agent 环境与凭据
          </span>
          <button type="button" className="btn btn-sm" onClick={() => void onUpdated()}>
            <RefreshCw size={12} /> 重新检测
          </button>
        </div>

        <div className="profile-meta-table">
          <div className="profile-meta-row">
            <span className="profile-meta-key">Codex</span>
            <span style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
              <span className="profile-meta-val">{status.codex.installed ? status.codex.path : "未检测到"}</span>
              <span className={`pill ${status.codex.installed ? "success" : ""}`}>
                {status.codex.installed ? <CheckCircle2 size={11} /> : <XCircle size={11} />}
                {status.codex.installed ? status.codex.version ?? "就绪" : "未安装"}
              </span>
            </span>
          </div>
          <div className="profile-meta-row">
            <span className="profile-meta-key">Antigravity</span>
            <span style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
              <span className="profile-meta-val">{status.agy.installed ? status.agy.path : "未检测到"}</span>
              <span className={`pill ${status.agy.installed ? "success" : ""}`}>
                {status.agy.installed ? <CheckCircle2 size={11} /> : <XCircle size={11} />}
                {status.agy.installed ? status.agy.version ?? "就绪" : "未安装"}
              </span>
            </span>
          </div>
          <div className="profile-meta-row">
            <span className="profile-meta-key">Claude Code</span>
            <span style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
              <span className="profile-meta-val">{status.claude?.installed ? status.claude.path : "未检测到"}</span>
              <span className={`pill ${status.claude?.installed ? "success" : ""}`}>
                {status.claude?.installed ? <CheckCircle2 size={11} /> : <XCircle size={11} />}
                {status.claude?.installed ? status.claude.version ?? "就绪" : "未安装"}
              </span>
            </span>
          </div>
        </div>

        <div style={{ display: "grid", gridTemplateColumns: "1.2fr 1.2fr 0.9fr", gap: 8, paddingTop: 4 }}>
          <div className="field">
            <label>DeepSeek Base URL</label>
            <input
              className="input"
              value={deepseekBaseUrl}
              onChange={(e) => setDeepseekBaseUrl(e.target.value)}
            />
          </div>
          <div className="field">
            <label>
              DeepSeek Key {s.deepseek_api_key_configured ? `(${s.deepseek_api_key_masked})` : ""}
            </label>
            <input
              className="input"
              type="password"
              placeholder={s.deepseek_api_key_configured ? "留空保留原 Key" : "sk-..."}
              value={deepseekApiKey}
              onChange={(e) => setDeepseekApiKey(e.target.value)}
            />
          </div>
          <div className="field">
            <label>模型</label>
            <input
              className="input"
              value={deepseekModel}
              onChange={(e) => setDeepseekModel(e.target.value)}
            />
          </div>
        </div>

        <div>
          <button
            type="button"
            className="btn btn-sm"
            onClick={() => void saveWorkspaceSettings()}
          >
            <Save size={12} /> 保存 DeepSeek 配置
          </button>
        </div>
      </div>

      {/* 折叠高级项：远程审批 Webhook 通知 */}
      <details className="collapsible-card">
        <summary>
          <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
            <Bell size={13} /> 远程审批 Webhook 通知（飞书 / 钉钉 / 企业微信）
          </span>
          <span className="modal-mono-muted">{webhookEnabled ? "已启用" : "未启用"}</span>
        </summary>
        <div className="collapsible-body">
          <label style={{ display: "flex", alignItems: "center", gap: 8, fontSize: 12.5 }}>
            <input
              type="checkbox"
              checked={webhookEnabled}
              onChange={(e) => setWebhookEnabled(e.target.checked)}
            />
            协作运行进入「待合并」或失败时自动推送提醒到手机
          </label>
          <div className="field">
            <label>Webhook URL</label>
            <input
              className="input mono-input"
              placeholder="https://open.feishu.cn/open-apis/bot/v2/hook/..."
              value={webhookUrl}
              onChange={(e) => setWebhookUrl(e.target.value)}
            />
          </div>
          <div style={{ display: "flex", gap: 8 }}>
            <button
              type="button"
              className="btn btn-primary btn-sm"
              onClick={() => void saveWorkspaceSettings()}
            >
              <Save size={12} /> 保存通知设置
            </button>
            <button
              type="button"
              className="btn btn-sm"
              disabled={testingWebhook || !webhookUrl.trim()}
              onClick={() => void handleTestWebhook()}
            >
              {testingWebhook ? "发送中…" : "发送测试通知"}
            </button>
          </div>
        </div>
      </details>

      {/* 折叠高级项：手机局域网 PWA */}
      <details className="collapsible-card">
        <summary>
          <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
            <Smartphone size={13} /> 手机局域网访问（PWA）与数据目录
          </span>
          <span className="modal-mono-muted">点击查看</span>
        </summary>
        <div className="collapsible-body">
          <div style={{ fontSize: 12, color: "var(--text-muted)" }}>
            手机与电脑连同一 Wi-Fi 后，用浏览器打开下方地址并「添加到主屏幕」：
          </div>
          {status.lan_urls.map((url) => (
            <div key={url} className="code-block">
              {url}
            </div>
          ))}
          <div className="modal-mono-muted">本地数据目录：{status.data_dir}</div>
        </div>
      </details>
    </div>
  );
}
