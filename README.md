# Partner (`Multi-agent-collaboration`)

> 开源、白盒记忆、克制务实的个人第二大脑与 AI 工程总控台（面向 Windows 与 Android）。
>
> *An open-source, white-box personal second brain & AI agent orchestrator (Codex / Antigravity) for Windows & Android.*

---

## 核心特性

1. **白盒三层记忆（White-box Memory）**
   - 记忆拆分为**长期画像**、**活跃项目与待办**、**知识碎片**三层，支持中英文混合检索，完全可见、可修改、可置顶、可撤销。
   - 默认基于本地 SQLite 存储，并自动同步导出为纯文本 Markdown 文件（`data/memory/profile.md`、`active_tasks.md`、`knowledge.md`），可直接用 Obsidian 或记事本打开。

2. **三合一灵活大脑引擎（BYO Brain）**
   - **Antigravity CLI（`agy`）**：免额外 API Key，直接复用你 Antigravity 账号里的 Claude / Gemini 额度。
   - **Codex CLI（`codex`）**：免额外 API Key，直接复用本机已登录的 Codex。
   - **通用 OpenAI 兼容接口 / 离线演示模式**：兼容 OpenAI、DeepSeek、本地 Ollama 等，可在设置页随时切换。
   - 沟通风格全部外置在 `data/persona.md`，默认克制直白，可在界面直接编辑保存。

3. **AI 编程总控台（Codex & Antigravity）**
   - 统一调度本机 **Codex** 与 **Antigravity** 执行仓库任务，采用 **“生成任务单 → 人工批准 → 后台异步流式执行 → 一键中止”** 的安全工作流。
   - 实时通过 WebSocket 回传思考、命令执行与输出结果。

4. **轻量私有、双端协同**
   - 平时待机仅占百兆级内存，所有个人数据保留在本地 `data/`（默认被 `.gitignore` 忽略，不会上传仓库）。
   - Windows 电脑端与 Android 手机端（局域网 PWA 添加到主屏幕）共享同一套轻量服务端。

---

## 快速启动（Windows）

1. 双击运行 [scripts/start.bat](scripts/start.bat)（或在 PowerShell 执行 `./scripts/start.ps1`）。
2. 启动脚本会自动检查 Python 环境、构建前端并监听 `8765` 端口：
   - **Windows 电脑**：浏览器打开 `http://127.0.0.1:8765`
   - **Android 手机**：确保与电脑处于同一 Wi-Fi，用 Chrome/Edge 打开终端打印的局域网地址（`http://<电脑IP>:8765`），点击浏览器菜单 **「添加到主屏幕」** 即可全屏使用。

### 启用 Antigravity（复用 Claude / Gemini 额度）

若尚未安装 Antigravity CLI（`agy`），在 PowerShell 运行官方安装脚本并执行 `agy` 完成一次登录即可：

```powershell
irm https://antigravity.google/cli/install.ps1 | iex
agy
```

登录完成后，在 Partner「设置」页面点击重新检测并选择 `Antigravity CLI (agy)` 即可使用。

---

## 目录结构

```text
Multi-agent collaboration/
├── backend/              # Python 3.12 + FastAPI + SQLite 大脑与引擎适配器
│   ├── app/
│   │   ├── engines/      # agy / codex / openai / mock 适配器
│   │   ├── routers/      # REST API & WebSocket 实时事件
│   │   └── services/     # 白盒记忆、上下文精简、对话、任务总控
│   └── tests/            # pytest 自动化测试
├── web/                  # React + TypeScript + Vite 双端响应式 PWA
├── scripts/              # Windows 一键启动脚本 (start.bat / start.ps1)
├── docs/ROADMAP.md       # 架构设计与三阶段路线图
└── data/                 # 运行时本地数据（已忽略，不入库）
```

---

## 路线图

- **Phase 1（已完成）**：Python FastAPI 内核、白盒三层记忆 + Markdown 同步、三合一引擎切换、双端 Web/PWA 工作台、Codex & Antigravity 任务总控台与人工审批。
- **Phase 2**：React Native (Expo) Android 原生端（语音速记、系统推送）+ Windows 桌面常驻端（全局快捷键）。
- **Phase 3**：MCP 工具协议与本地笔记（Obsidian）深度联动、多模型成本分层与开源容器部署。

详见 [docs/ROADMAP.md](docs/ROADMAP.md)。

---

## 开源协议

本项目基于 [MIT License](LICENSE) 开源。
