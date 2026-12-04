# Partner (`Personal-Partner`)

> 开源、白盒记忆、克制务实的个人第二大脑与 AI 工程总控台（面向 Windows 与 Android）。
>
> *An open-source, white-box personal second brain & AI agent orchestrator (Codex / Antigravity) for Windows & Android.*

---

## 核心特性

1. **白盒三层记忆（White-box Memory）**
   - 记忆拆分为**长期画像**、**活跃项目与待办**、**知识碎片**三层，完全可见、可修改、可锁定、可溯源。
   - 默认基于本地 SQLite 存储，并自动双向同步为纯文本 Markdown 文件，拒绝黑盒锁死。

2. **灵活的大脑引擎（BYO Brain）**
   - 可**免额外 API Key** 直接复用本机已登录的 **Antigravity CLI（`agy`）**（含账号内 Claude / Gemini 额度）或 **Codex CLI（`codex`）**。
   - 同时原生支持任意兼容 OpenAI 协议的云端 API 与本地模型（如 Ollama），按需切换。

3. **AI 编程总控台（Agent Orchestrator）**
   - 统一调度本机 **Codex** 与 **Antigravity**，将你记忆中的项目习惯自动补充为上下文。
   - 异步后台执行并流式回传进度；涉及关键文件修改或高风险命令时，需经人工批准后方可执行。

4. **轻量私有、双端协同**
   - 平时待机仅占百兆级内存，纯文字对话多年也仅占数十 MB 硬盘；所有个人数据仅保留在本地 `data/`（默认被 Git 忽略）。
   - 架构天然支持从“本机运行”无缝迁移到“自托管服务器 + 本地执行节点”。

---

## 路线图概览

- **Phase 1：可用内核与总控台** — 搭建 Python FastAPI 大脑、白盒记忆引擎、双端 Web/PWA 界面，并接入 Codex 与 Antigravity 引擎。
- **Phase 2：原生双端体验** — 基于 React Native (Expo) 打造 Android 原生端（语音速记、推送通知），配合 Windows 桌面常驻端（全局快捷键呼出）。
- **Phase 3：工作流与开源生态** — 接入本地笔记（如 Obsidian）/ MCP 工具协议，完善一键部署与开源贡献文档。

完整设计与阶段拆解请参阅 [docs/ROADMAP.md](docs/ROADMAP.md)。

---

## 开源协议

本项目基于 [MIT License](LICENSE) 开源。
