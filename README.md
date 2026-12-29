<div align="center">

<img src="web/public/icon.svg" alt="Multi-Agent Collaboration Logo" width="76" />

# Multi-Agent Collaboration

### 多智能体自主协作开发平台（V1.1.1）

<p>微信式多 Agent 群聊 × 可复用 SOP 工作流 × Git Worktree 隔离交付 · 原生支持 Windows 免 WSL2</p>

<p>
  <a href="https://github.com/FF-maker046/Multi-agent-collaboration/releases/latest">
    <img src="https://img.shields.io/badge/Download-Windows%20Desktop%20(x64)-18181b?style=for-the-badge&logo=windows&logoColor=white" alt="Download for Windows" />
  </a>
</p>

<p>
  <img src="https://img.shields.io/badge/Version-V1.1.1-18181b?style=flat-square" alt="Version V1.1.1" />
  <img src="https://img.shields.io/badge/Python-3.12%2B-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python 3.12+" />
  <img src="https://img.shields.io/badge/FastAPI-Backend-009688?style=flat-square&logo=fastapi&logoColor=white" alt="FastAPI" />
  <img src="https://img.shields.io/badge/React-19-149eca?style=flat-square&logo=react&logoColor=white" alt="React 19" />
  <img src="https://img.shields.io/badge/TypeScript-5-3178c6?style=flat-square&logo=typescript&logoColor=white" alt="TypeScript" />
  <img src="https://img.shields.io/badge/Vite-6-646cff?style=flat-square&logo=vite&logoColor=white" alt="Vite 6" />
  <br />
  <img src="https://img.shields.io/badge/Isolation-Git%20Worktree-f05032?style=flat-square&logo=git&logoColor=white" alt="Git Worktree" />
  <img src="https://img.shields.io/badge/Platform-Windows%20%7C%20LAN%20PWA-27272a?style=flat-square" alt="Windows Native and LAN PWA" />
  <img src="https://img.shields.io/badge/Tests-19%20Passed-16a34a?style=flat-square" alt="19 Passed" />
  <img src="https://img.shields.io/badge/License-MIT-52525b?style=flat-square" alt="MIT License" />
</p>

<p>
  <a href="#-界面预览">界面预览</a> ·
  <a href="#-核心能力">核心能力</a> ·
  <a href="#-系统架构">系统架构</a> ·
  <a href="#-支持的-agent-引擎">支持引擎</a> ·
  <a href="#-快速启动">快速启动</a> ·
  <a href="#-项目结构">项目结构</a> ·
  <a href="#-测试与验证">测试验证</a> ·
  <a href="#-开源协议">开源协议</a>
</p>

</div>

---

**Multi-Agent Collaboration** 是一款面向本地研发场景的开源多智能体自主协作开发平台。它将 **Codex**、**Antigravity (`agy`)**、**DeepSeek Harness**、**Claude Code** 以及任意自定义 OpenAI 兼容 API / 本地 CLI 统一拉进同一个 **PC 微信式极简工作台**：支持自由拉群、并发/接力互评、动态模型与思考强度切换、可复用 SOP 工作流编排，并让每次工程改动都在独立 **Git Worktree** 隔离分支中运行与脚本验收，审阅 Diff 后由你一键合并、驳回返工或丢弃。

---

## V1.1.1 更新

启动 SOP 前可以核对分工和权限。看板可集中处理失败、待批准和待合并的协作。实时连接中断后会重新同步任务日志和协作状态。详见 [更新说明和升级提示](docs/releases/v1.1.1.md)。

## ✨ 界面预览

以下为较早版本的界面示例，当前版本的工作流弹窗和协作看板已有调整。

<table>
  <tr>
    <td width="50%" align="center">
      <strong>☀️ 多 Agent 群聊工作台（浅色主题）</strong><br /><br />
      <img src="docs/screenshots/01-group-chat-light.png" alt="多 Agent 群聊工作台浅色模式" width="100%" />
    </td>
    <td width="50%" align="center">
      <strong>🌙 暗色主题 · 模型与思考强度两段式选择器</strong><br /><br />
      <img src="docs/screenshots/02-dark-models.png" alt="暗色主题与两段式模型思考强度选择器" width="100%" />
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <strong>📋 可复用 SOP 工作流模板弹窗</strong><br /><br />
      <img src="docs/screenshots/03-sop-workflow.png" alt="SOP 工作流模板弹窗" width="100%" />
    </td>
    <td width="50%" align="center">
      <strong>🧩 Agent 通讯录 · 一键安装 CLI 与就地配置</strong><br /><br />
      <img src="docs/screenshots/04-contacts-setup.png" alt="Agent 通讯录与 CLI 一键安装" width="100%" />
    </td>
  </tr>
</table>

---

## 🚀 核心能力

### 1. 微信式多 Agent 群聊与 1v1 单聊
- **自由拉群与点名**：从通讯录一键开启 1v1 直连，或自由选择成员与数量组建协作群（支持行内改群名、点击成员芯片插入 `@` 点名）。
- **用户消息秒上屏 + SSE 逐条流式回复**：发送瞬间气泡立即上屏并实时显示等待名单，群内多个 Agent 谁先回完谁先出来。
- **并发回复 / 接力互评双模式**：支持全员并发独立作答，或切换为「接力互评」模式，让后一位 Agent 看到前一位刚说的话做补充、纠偏与交叉审查（气泡标注 `↪ 接力自 XXX` 与耗时）。
- **纯净身份与自定义头像**：去除全局固定人设注入，每个 Agent 仅以自身真实身份发言；支持点击右侧或侧栏底部头像上传本地图片，自动居中裁剪为正方形并持久化保存。

### 2. 动态模型目录与「先选模型、再选思考强度」
- **自动读取本机真实可用模型**：
  - **Codex**：直接读取 `~/.codex/models_cache.json` 中全部正式可见模型与支持的思考强度档位（并自动匹配 `~/.codex/config.toml` 的配套 `CODEX_CLI_PATH` 与默认值）。
  - **Antigravity (`agy`)**：实时调用 `agy models` 并按「基础模型 + 思考强度后缀」智能归组。
- **两段式精简交互**：浮层内先下拉选基础模型，再通过紧凑档位按钮选择当前模型真实支持的思考强度（`low / medium / high / xhigh / max / ultra / persistent`），切换后静默保存即时生效。

### 3. 可复用 SOP 工作流模板（YAML 即代码）
- 内置 4 套开箱即用研发 SOP 模板：**标准功能研发**、**Bug 定位与修复**、**双模型交叉 Code Review**、**只读架构调研报告**。
- 支持自定义模板及 YAML 导入导出。新计划支持 1 至 24 步，`depends_on` 从 1 开始编号。保存和启动时检查循环依赖及不存在的步骤。
- 打开 **SOP**，逐步核对执行来源、模型、提示词和权限。未指定引擎时优先匹配会话角色，找不到同角色成员时按成员顺序轮选。取消沿用会话成员后，这些步骤改用默认任务引擎，模板明确指定的引擎保持不变。
- 任务支持 Codex、Antigravity、Claude Code、DeepSeek 和 Mock。DeepSeek 仅输出文本方案。Mock 用于离线演练，在可写的隔离分支中可能生成 `collab_notes.md`。仅支持对话的引擎或只读成员无法承担需要写入的 SOP 步骤。
- 在运行外部模板前核对验收命令。清空本次命令会使用设置中的默认命令。需要人工确认时选择 **模式 B** 创建待审计划。

### 4. Git Worktree 隔离交付、脚本验收与驳回返工
- **模式 A / 模式 B 自由切换**：默认模式 A 自动在独立 Git Worktree 分支（`agent-collab/<run_id>`）跑完所有步骤待合并；模式 B 先生成分工计划经批准后再开跑。
- **硬性脚本验收门禁**：支持绑定 `pytest` / `npm run build` 等真实校验命令，在隔离分支内执行并记录提交号、退出码、耗时与终端日志。已配置验收命令时，只有当前提交通过验收才能合并。追改或返工会清空旧结果，升级前没有验收提交号的任务需重新验收。
- **合并前审阅**：先查看 Diff，再合并。主分支或协作分支变化后须刷新 Diff。隔离目录中的未提交文件会阻止合并，请检查并处理验收脚本生成的文件。直接调用 API 时，请将最新 `GET /api/collab/runs/{run_id}/diff` 返回的 `base_sha` 和 `head_sha` 一并传给 `POST /api/collab/runs/{run_id}/merge`。
- **Diff 文件筛选 + 驳回返工（Send Back）+ 一键合并**：检视台支持按变更文件筛选 Diff、将不满意的节点打回给指定步骤重跑、冲突自动 `git merge --abort` 回滚保护，并支持导出 **Markdown 实验报告**。
- **待我处理** 汇总需排查、待批准、待审阅合并三类任务，侧栏角标使用相同计数。看板加载最近 50 条记录，并保留更早的未处理和执行中任务。
- **连接恢复** 后自动同步协作卡片、任务列表与当前任务日志。重连期间请先核对状态，避免重复操作。

### 5. 白盒三层记忆、并发护栏与远程通知
- **白盒记忆**：拆分为「长期画像 / 活跃待办 / 知识碎片」三层，支持中英文混合检索、置顶与撤销，自动镜像为纯文本 Markdown。
- **CLI 并发护栏**：可配置最大并发本地 CLI 进程数（`1~8`），超额任务自动排队，避免打满本机内存与 CPU。
- **远程审批 Webhook**：兼容飞书、钉钉、企业微信与通用 JSON，任务进入「待合并」或失败时自动推送局域网审批提醒到手机。

---

## 🏗️ 系统架构

```mermaid
flowchart LR
    U["用户工作台 (Web / 手机 PWA)"] --> C["群聊 · 1v1 · SOP 模板"]
    C --> SSE["SSE 流式路由 & 编排内核"]
    SSE --> SLOT["并发槽位护栏 (1~8)"]
    SLOT --> E1["Codex CLI"]
    SLOT --> E2["Antigravity CLI (agy)"]
    SLOT --> E3["Claude Code / DeepSeek / 自定义 API & CLI"]
    E1 & E2 & E3 --> WT["Git Worktree 隔离分支"]
    WT --> GATE["硬性脚本验收门禁 (退出码 + 日志)"]
    GATE --> REV["Diff 审阅 / 节点图 / 报告导出"]
    REV -->|通过| MERGE["安全合并主分支"]
    REV -->|驳回| BACK["打回指定步骤返工"]
    BACK --> WT
    GATE -.-> WH["Webhook 手机通知"]
```

---

## 🤖 支持的 Agent 引擎

| 引擎 | 接入方式 | 特点与就地配置 |
| :--- | :--- | :--- |
| **Codex** | 本地 CLI | 自动优先匹配 `~/.codex/config.toml` 的 `CODEX_CLI_PATH` 与 `models_cache.json`，支持 `-c model_reasoning_effort` |
| **Antigravity (`agy`)** | 本地 CLI | 复用账号额度，自动归组基础模型与强度档位；未安装时名片页支持一键安装 / 复制命令 / 指定路径 |
| **DeepSeek Harness** | 独立 API | 名片页就地填写 Base URL / API Key / 模型，保存即生效 |
| **Claude Code** | 本地 CLI | 名片页支持一键安装官方脚本、终端登录、手动路径或一键切换 API 替代 |
| **自定义 Agent** | API / CLI / 分身 | 通讯录右上角添加任意 OpenAI 兼容接口（如 Qwen、GLM、本地 Ollama / 中转站）或本地 CLI 命令 |
| **Mock 演练** | 本地沙箱 | 零额度离线测试隔离分支、审批门禁与合并流程（自动化测试与演练专用） |

---

## ⚡ 快速启动

### 方式 0：直接下载 Windows 桌面应用（推荐，免装 Python / Node.js）

前往 **[GitHub Releases 最新版本](https://github.com/FF-maker046/Multi-agent-collaboration/releases/latest)** 下载：
- [安装版 MultiAgentCollab-Setup-v1.1.1-win64.exe](https://github.com/FF-maker046/Multi-agent-collaboration/releases/download/v1.1.1/MultiAgentCollab-Setup-v1.1.1-win64.exe) 支持免管理员权限安装、桌面快捷方式与卸载。数据存放在 `%LOCALAPPDATA%\MultiAgentCollab\data`。
- [便携版 MultiAgentCollab-Portable-v1.1.1-win64.zip](https://github.com/FF-maker046/Multi-agent-collaboration/releases/download/v1.1.1/MultiAgentCollab-Portable-v1.1.1-win64.zip) 解压后双击 `MultiAgentCollab.exe`。数据保存在程序同级 `data/` 目录。
- 安装包未进行代码签名。可用 `Get-FileHash -Algorithm SHA256 .\MultiAgentCollab-Setup-v1.1.1-win64.exe` 与同一版本的 [SHA256SUMS.txt](https://github.com/FF-maker046/Multi-agent-collaboration/releases/download/v1.1.1/SHA256SUMS.txt) 核对。

> 桌面版内置独立后端并复用 Windows 自带 Edge WebView2 内核打开原生窗口（无地址栏）；如无 WebView2 会自动回退默认浏览器。

### 方式 1：Windows 源码一键启动
双击运行 [scripts/start.bat](scripts/start.bat)（或在 PowerShell 执行 `./scripts/start.ps1`），自动检测环境、构建前端并监听 `8765` 端口：
- **电脑端**：打开 `http://127.0.0.1:8765`
- **手机端 PWA**：连接同一 Wi-Fi 后用浏览器打开终端打印的 `http://<电脑IP>:8765`，选择 **「添加到主屏幕」** 即可全屏使用。

### 方式 2：手动开发启动

```powershell
# 1. 启动后端（推荐 Python 3.12 虚拟环境）
cd backend
..\.venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8765

# 2. 构建前端
cd ..\web
npm.cmd install
npm.cmd run build
```

> 首次打开若某内置 CLI 显示「未安装 CLI」，直接进入左侧 **通讯录 → 点击对应 Agent 名片页**，即可一键安装、复制命令、指定本地路径、打开终端登录或改用兼容 API。

---

## 📂 项目结构

```text
Multi-agent-collaboration/
├── backend/                     # Python 3.12 + FastAPI + SQLite 后端
│   ├── app/
│   │   ├── orchestration/       # 原创多智能体波次编排内核（角色 / 交接 / 终止 / 调度）
│   │   ├── engines/             # codex / agy / claude / deepseek / openai / custom_cli / mock
│   │   ├── routers/             # chat(含 SSE) / collab / workflows / memory / tasks / system
│   │   └── services/            # 协作服务、Git Worktree 隔离、SOP 引擎、Webhook 通知、Agent 目录
│   └── tests/                   # 19 项 pytest 端到端自动化测试
├── web/                         # React 19 + TypeScript + Vite 6 前端（纯中性 Zinc 规范）
│   ├── public/                  # 原创协同徽标 icon.svg 与官方 Agent 矢量图标
│   └── src/components/          # 微信式侧栏、群聊视图、SOP 弹窗、Diff 检视台、看板、名片页、头像弹窗
├── docs/
│   ├── screenshots/             # README 高清实景截图
│   └── ROADMAP.md               # 架构演进与路线图
├── scripts/                     # Windows 一键启动脚本 (start.bat / start.ps1)
├── DESIGN.md                    # 极简中性 Zinc 视觉规范（去 AI 味设计铁律）
└── data/                        # 本地 SQLite 数据库、设置与隔离工作树（已忽略，不入库）
```

---

## 🧪 测试与验证

```powershell
# 运行全部 19 项后端端到端测试
cd backend
..\.venv\Scripts\pytest.exe -v

# 前端类型检查与生产构建
cd ..\web
npm.cmd run build
```

---

## 📄 开源协议

本项目基于 [MIT License](LICENSE) 开源。
