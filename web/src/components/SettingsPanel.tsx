import { CheckCircle2, RefreshCw, Save, Smartphone, Terminal, XCircle } from "lucide-react";
import { useEffect, useState } from "react";
import { api } from "../api";
import type { BrainEngineName, SystemStatus, TaskEngineName } from "../types";

interface Props {
  status: SystemStatus;
  onUpdated: () => Promise<void>;
}

export function SettingsPanel({ status, onUpdated }: Props) {
  const s = status.settings;
  const [brainEngine, setBrainEngine] = useState<BrainEngineName>(s.brain_engine);
  const [agyModel, setAgyModel] = useState(s.agy_model);
  const [codexModel, setCodexModel] = useState(s.codex_model);
  const [openaiBaseUrl, setOpenaiBaseUrl] = useState(s.openai_base_url);
  const [openaiApiKey, setOpenaiApiKey] = useState("");
  const [openaiModel, setOpenaiModel] = useState(s.openai_model);
  const [autoExtract, setAutoExtract] = useState(s.auto_extract_memory);
  const [defaultTaskEngine, setDefaultTaskEngine] = useState<TaskEngineName>(s.default_task_engine);
  const [defaultWorkdir, setDefaultWorkdir] = useState(s.default_workdir);

  const [persona, setPersona] = useState("");
  const [personaPath, setPersonaPath] = useState("");
  const [agyModels, setAgyModels] = useState<string[]>([]);
  const [agyLoading, setAgyLoading] = useState(false);
  const [notice, setNotice] = useState("");

  useEffect(() => {
    setBrainEngine(s.brain_engine);
    setAgyModel(s.agy_model);
    setCodexModel(s.codex_model);
    setOpenaiBaseUrl(s.openai_base_url);
    setOpenaiModel(s.openai_model);
    setAutoExtract(s.auto_extract_memory);
    setDefaultTaskEngine(s.default_task_engine);
    setDefaultWorkdir(s.default_workdir);
  }, [s]);

  useEffect(() => {
    void api.getPersona().then((res) => {
      setPersona(res.content);
      setPersonaPath(res.path);
    });
  }, []);

  const flashNotice = (msg: string) => {
    setNotice(msg);
    setTimeout(() => setNotice(""), 3000);
  };

  const saveAllSettings = async () => {
    await api.updateSettings({
      brain_engine: brainEngine,
      agy_model: agyModel,
      codex_model: codexModel,
      openai_base_url: openaiBaseUrl,
      openai_api_key: openaiApiKey || undefined,
      openai_model: openaiModel,
      auto_extract_memory: autoExtract,
      default_task_engine: defaultTaskEngine,
      default_workdir: defaultWorkdir,
    });
    setOpenaiApiKey("");
    await onUpdated();
    flashNotice("引擎与偏好设置已保存");
  };

  const savePersonaText = async () => {
    await api.updatePersona(persona);
    flashNotice("沟通风格规则 (persona.md) 已保存");
  };

  const fetchAgyModels = async () => {
    setAgyLoading(true);
    try {
      const res = await api.getAgyModels();
      setAgyModels(res.models);
      if (res.models.length === 0) {
        flashNotice("未获取到模型列表，请先确认已安装并登录 agy");
      }
    } finally {
      setAgyLoading(false);
    }
  };

  return (
    <div className="panel-scroll">
      {notice && (
        <div className="pill success" style={{ alignSelf: "flex-start", padding: "6px 12px" }}>
          {notice}
        </div>
      )}

      <div className="card">
        <div className="card-title">
          <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
            <Terminal size={15} /> 本机 AI 工具状态
          </span>
          <button type="button" className="btn btn-sm" onClick={() => void onUpdated()}>
            <RefreshCw size={13} /> 重新检测
          </button>
        </div>

        <div style={{ display: "grid", gap: 8 }}>
          <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 8 }}>
            <div>
              <strong>Codex CLI (`codex`)</strong>
              <div style={{ fontSize: 12, color: "var(--text-muted)" }}>
                {status.codex.installed ? status.codex.path : "未检测到"}
              </div>
            </div>
            {status.codex.installed ? (
              <span className="pill success">
                <CheckCircle2 size={12} /> {status.codex.version ?? "已就绪"}
              </span>
            ) : (
              <span className="pill danger">
                <XCircle size={12} /> 未安装
              </span>
            )}
          </div>

          <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 8 }}>
            <div>
              <strong>Antigravity CLI (`agy`)</strong>
              <div style={{ fontSize: 12, color: "var(--text-muted)" }}>
                {status.agy.installed
                  ? status.agy.path
                  : "未检测到，安装并登录即可直接复用账号内 Claude / Gemini 额度"}
              </div>
            </div>
            {status.agy.installed ? (
              <span className="pill success">
                <CheckCircle2 size={12} /> {status.agy.version ?? "已就绪"}
              </span>
            ) : (
              <span className="pill warn">
                <XCircle size={12} /> 未安装
              </span>
            )}
          </div>

          {!status.agy.installed && (
            <div style={{ fontSize: 12, color: "var(--text-muted)" }}>
              <div>Windows PowerShell 一行安装命令（装完后运行 <code>agy</code> 登录一次即可）：</div>
              <div className="code-block" style={{ marginTop: 4 }}>
                irm https://antigravity.google/cli/install.ps1 | iex
              </div>
            </div>
          )}
        </div>
      </div>

      <div className="card">
        <div className="card-title">大脑与执行引擎设置</div>

        <div className="field">
          <label>主对话大脑来源</label>
          <select
            className="select"
            value={brainEngine}
            onChange={(e) => setBrainEngine(e.target.value as BrainEngineName)}
          >
            <option value="agy">Antigravity CLI (`agy`) — 免额外 API，复用账号 Claude / Gemini 额度</option>
            <option value="codex">Codex CLI (`codex`) — 免额外 API，复用本机 Codex 登录</option>
            <option value="openai">通用 OpenAI 兼容 API（OpenAI / DeepSeek / Ollama 等）</option>
            <option value="mock">离线演示模式（不消耗任何额度，用于试用流程）</option>
          </select>
        </div>

        {brainEngine === "agy" && (
          <div className="field">
            <label>Antigravity 指定模型（留空使用账号默认；填写如 Claude 模型名可直接调用）</label>
            <div style={{ display: "flex", gap: 8 }}>
              <input
                className="input"
                placeholder="例如留空，或填写 agy models 查到的模型名"
                value={agyModel}
                onChange={(e) => setAgyModel(e.target.value)}
              />
              <button
                type="button"
                className="btn btn-sm"
                disabled={agyLoading}
                onClick={() => void fetchAgyModels()}
              >
                {agyLoading ? "读取中..." : "读取模型"}
              </button>
            </div>
            {agyModels.length > 0 && (
              <div style={{ display: "flex", flexWrap: "wrap", gap: 6, marginTop: 6 }}>
                {agyModels.map((m) => (
                  <button
                    key={m}
                    type="button"
                    className="quick-chip"
                    onClick={() => setAgyModel(m)}
                  >
                    {m}
                  </button>
                ))}
              </div>
            )}
          </div>
        )}

        {brainEngine === "codex" && (
          <div className="field">
            <label>Codex 指定模型（留空使用 ~/.codex/config.toml 默认）</label>
            <input
              className="input"
              placeholder="留空即可"
              value={codexModel}
              onChange={(e) => setCodexModel(e.target.value)}
            />
          </div>
        )}

        {brainEngine === "openai" && (
          <>
            <div className="field">
              <label>Base URL</label>
              <input
                className="input"
                value={openaiBaseUrl}
                onChange={(e) => setOpenaiBaseUrl(e.target.value)}
              />
            </div>
            <div className="field">
              <label>
                API Key {s.openai_api_key_configured ? `(已配置: ${s.openai_api_key_masked}，留空则保留原 Key)` : ""}
              </label>
              <input
                className="input"
                type="password"
                placeholder={s.openai_api_key_configured ? "已加密保留，如需更换再输入" : "输入 sk-..."}
                value={openaiApiKey}
                onChange={(e) => setOpenaiApiKey(e.target.value)}
              />
            </div>
            <div className="field">
              <label>模型名称</label>
              <input
                className="input"
                value={openaiModel}
                onChange={(e) => setOpenaiModel(e.target.value)}
              />
            </div>
          </>
        )}

        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(200px, 1fr))", gap: 10 }}>
          <div className="field">
            <label>默认代码执行器</label>
            <select
              className="select"
              value={defaultTaskEngine}
              onChange={(e) => setDefaultTaskEngine(e.target.value as TaskEngineName)}
            >
              <option value="codex">Codex CLI</option>
              <option value="agy">Antigravity CLI</option>
              <option value="mock">Mock 演练模式</option>
            </select>
          </div>
          <div className="field">
            <label>默认工作目录</label>
            <input
              className="input"
              value={defaultWorkdir}
              onChange={(e) => setDefaultWorkdir(e.target.value)}
            />
          </div>
        </div>

        <label style={{ display: "flex", alignItems: "center", gap: 8, fontSize: 13 }}>
          <input
            type="checkbox"
            checked={autoExtract}
            onChange={(e) => setAutoExtract(e.target.checked)}
          />
          单轮对话自动提炼白盒记忆与待办（已合并进同一轮请求，不额外耗额度）
        </label>

        <div>
          <button type="button" className="btn btn-primary btn-sm" onClick={() => void saveAllSettings()}>
            <Save size={13} /> 保存设置
          </button>
        </div>
      </div>

      <div className="card">
        <div className="card-title">
          <span>沟通风格规则 (`persona.md`)</span>
          <span style={{ fontSize: 11, color: "var(--text-muted)", fontWeight: 400 }}>{personaPath}</span>
        </div>
        <textarea
          className="textarea textarea-mono"
          rows={8}
          value={persona}
          onChange={(e) => setPersona(e.target.value)}
        />
        <div>
          <button type="button" className="btn btn-primary btn-sm" onClick={() => void savePersonaText()}>
            <Save size={13} /> 保存风格规则
          </button>
        </div>
      </div>

      <div className="card">
        <div className="card-title">
          <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
            <Smartphone size={15} /> 安卓手机端接入（局域网 PWA）
          </span>
        </div>
        <div style={{ fontSize: 13, color: "var(--text-muted)" }}>
          确保手机和 Windows 电脑连在同一个 Wi-Fi（或组网如 Tailscale）下，在手机 Chrome / Edge 打开下方地址，点击浏览器菜单「添加到主屏幕」，即可像原生 App 一样全屏使用：
        </div>
        {status.lan_urls.length > 0 ? (
          status.lan_urls.map((url) => (
            <div key={url} className="code-block">
              {url}
            </div>
          ))
        ) : (
          <div className="code-block">http://&lt;你的电脑局域网IP&gt;:8765</div>
        )}
        <div style={{ fontSize: 12, color: "var(--text-muted)" }}>
          本地数据目录：<code>{status.data_dir}</code>
        </div>
      </div>
    </div>
  );
}
