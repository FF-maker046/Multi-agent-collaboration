# 多智能体自主协作开发平台 V1.0 (`Multi-agent-collaboration`)

> 基于白盒记忆与 Git Worktree 隔离分支的单聊天框多智能体自主协作开发平台（面向 Windows 与 Android）。
>
> *An open-source, white-box multi-agent autonomous coding collaboration platform with Git Worktree isolation (V1.0).*

---

## 核心特性

1. **单聊天框多智能体自主协作（V1.0 新增）**
   - 内置原创轻量多智能体编排内核（`backend/app/orchestration/`）：角色注册表（`planner` 架构规划师、`coder` 核心开发工程师、`reviewer` 测试与审查员、`integrator` 交付汇总员）、结构化交接协议、可组合非阻塞终止条件与波次调度状态机。
   - **默认模式 A（全自动隔离执行待合并）**：主大脑拆解分工后自动在 Git Worktree 隔离分支完成全部协作步骤并提交检查点，完成后在聊天框展示 Diff 与提交记录，由你一键合并或丢弃。
   - **模式 B（先看分工计划再开跑）**：先在聊天框渲染分工计划卡片，经你点击「批准开跑」后再创建隔离分支并执行；支持在原隔离分支「继续修改」追加反馈迭代。

2. **Git Worktree 隔离分支与安全合并闭环（V1.0 新增）**
   - 1 次协作对应 1 个独立 Worktree 目录（`data/worktrees/<run_id>`）与 1 条临时分支（`agent-collab/<run_id>`），主工作区零污染，完整兼容含空格路径。
   - 一键合并前自动校验主工作区是否干净；遇冲突自动执行 `git merge --abort` 回滚保护并保留隔离分支。

3. **白盒三层记忆（White-box Memory）**
   - 记忆拆分为**长期画像**、**活跃项目与待办**、**知识碎片**三层，支持中英文混合检索，完全可见、可修改、可置顶、可撤销，自动同步导出为纯文本 Markdown。

4. **三合一灵活大脑引擎（BYO Brain）**
   - 支持 **Antigravity CLI（`agy`）**、**Codex CLI（`codex`）**、**通用 OpenAI 兼容接口** 与 **离线演示模式（`mock`）**，沟通风格外置在 `data/persona.md`。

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
