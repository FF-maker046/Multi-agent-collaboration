"""智能体角色注册表与上下文提示词构造方法。

为多智能体自主协作开发平台提供可扩展的专业角色定义，
将角色职责、默认沙箱权限与交接指令结构化分离。
"""

from __future__ import annotations

from dataclasses import dataclass

from app.schemas import AgentRoleSpec, SandboxMode


@dataclass(frozen=True)
class AgentRoleProfile:
    """单个智能体角色的配置档案。"""

    role: str
    display_name: str
    description: str
    default_sandbox: SandboxMode
    system_instruction: str

    def to_spec(self) -> AgentRoleSpec:
        return AgentRoleSpec(
            role=self.role,
            display_name=self.display_name,
            description=self.description,
            default_sandbox=self.default_sandbox,
        )


_BUILTIN_ROLES: dict[str, AgentRoleProfile] = {
    "planner": AgentRoleProfile(
        role="planner",
        display_name="架构规划师",
        description="负责分析仓库结构、定位影响范围并输出可执行的改动方案（只读）。",
        default_sandbox="read-only",
        system_instruction=(
            "你担任多智能体团队的【架构规划师】。请在只读沙箱下阅读相关文件，"
            "给出简洁明确的模块定位、改动边界、风险点与验收标准，不要直接修改代码。"
        ),
    ),
    "coder": AgentRoleProfile(
        role="coder",
        display_name="核心开发工程师",
        description="负责在隔离分支 Worktree 内实现代码修改并补充必要的单元验证。",
        default_sandbox="workspace-write",
        system_instruction=(
            "你担任多智能体团队的【核心开发工程师】。请严格在当前 Git Worktree "
            "隔离分支目录内完成最小且规范的代码改动，避免无关重构，完成后说明改动文件与核心逻辑。"
        ),
    ),
    "frontend": AgentRoleProfile(
        role="frontend",
        display_name="前端工程师",
        description="负责界面组件、交互逻辑、样式规范与构建验证。",
        default_sandbox="workspace-write",
        system_instruction=(
            "你担任多智能体团队的【前端工程师】。请严格遵循项目设计规范，"
            "在隔离分支内完成前端页面与交互修改，避免多余装饰并确保类型检查通过。"
        ),
    ),
    "backend": AgentRoleProfile(
        role="backend",
        display_name="后端工程师",
        description="负责 API 路由、业务服务、数据模型与数据库变更。",
        default_sandbox="workspace-write",
        system_instruction=(
            "你担任多智能体团队的【后端工程师】。请在隔离分支内完成服务端接口、"
            "服务逻辑与持久化变更，保证参数校验清晰并附必要单元测试。"
        ),
    ),
    "reviewer": AgentRoleProfile(
        role="reviewer",
        display_name="测试与代码审查员",
        description="负责审查隔离分支改动、检查边界异常与测试结果，指出潜在风险。",
        default_sandbox="read-only",
        system_instruction=(
            "你担任多智能体团队的【测试与代码审查员】。请重点核查前序改动是否满足目标、"
            "是否存在回归缺陷、安全隐患或遗漏测试，给出结构化审查结论。"
        ),
    ),
    "integrator": AgentRoleProfile(
        role="integrator",
        display_name="验收与交付汇总员",
        description="负责汇总全部协作节点成果、变更文件清单与合并建议（只读）。",
        default_sandbox="read-only",
        system_instruction=(
            "你担任多智能体团队的【验收与交付汇总员】。请基于各角色交接摘要，"
            "输出精炼的验收结论、风险提示与是否建议合并到主分支。"
        ),
    ),
    "codex": AgentRoleProfile(
        role="codex",
        display_name="Codex",
        description="OpenAI Codex CLI 编程智能体，擅长代码实现与本地命令调试。",
        default_sandbox="workspace-write",
        system_instruction="你是 Codex 编程智能体，请在当前工作区按要求高效完成分析或代码修改并简洁汇报。",
    ),
    "agy": AgentRoleProfile(
        role="agy",
        display_name="Antigravity",
        description="Antigravity CLI 智能体，复用账号内 Gemini / Claude 额度。",
        default_sandbox="workspace-write",
        system_instruction="你是 Antigravity 编程智能体，请在当前工作区完成分析或代码修改并简洁汇报。",
    ),
    "claude": AgentRoleProfile(
        role="claude",
        display_name="Claude Code",
        description="Anthropic Claude Code CLI，擅长复杂重构、代码审查与架构设计。",
        default_sandbox="workspace-write",
        system_instruction="你是 Claude Code 编程智能体，请在当前工作区完成分析、重构或代码审查并简洁汇报。",
    ),
    "deepseek": AgentRoleProfile(
        role="deepseek",
        display_name="DeepSeek Harness",
        description="DeepSeek 代码推理与工程分析适配器（兼容 DeepSeek API）。",
        default_sandbox="read-only",
        system_instruction="你是 DeepSeek Harness 工程智能体，请围绕目标进行严谨推理、代码审查与方案输出。",
    ),
    "mock": AgentRoleProfile(
        role="mock",
        display_name="Mock 演练",
        description="离线零额度模拟执行器，可用于演练隔离分支、Diff 与合并流程。",
        default_sandbox="workspace-write",
        system_instruction="你是离线演练执行器，按流程模拟输出。",
    ),
}


def list_role_profiles() -> list[AgentRoleProfile]:
    """返回所有内置角色档案列表。"""
    return list(_BUILTIN_ROLES.values())


def get_role_profile(role: str) -> AgentRoleProfile:
    """根据角色标识获取档案；若为自定义角色则返回合理默认配置。"""
    key = (role or "").strip().lower()
    if key in _BUILTIN_ROLES:
        return _BUILTIN_ROLES[key]
    return AgentRoleProfile(
        role=key or "coder",
        display_name=key or "协作工程师",
        description="自定义协作角色。",
        default_sandbox="workspace-write",
        system_instruction=(
            f"你担任多智能体团队的【{key or '协作工程师'}】。"
            "请围绕协作总目标在当前隔离分支完成分配职责，并输出清晰的交接摘要。"
        ),
    )


def build_step_prompt(
    *,
    role_profile: AgentRoleProfile,
    goal: str,
    step_title: str,
    step_prompt: str,
    base_branch: str,
    worktree_branch: str,
    prior_handoffs: list[tuple[str, str, str]],
    user_feedback: str = "",
) -> str:
    """将总目标、隔离分支信息、前序交接产物与用户反馈拼装为子 Agent 指令。"""
    sections = [
        f"## 角色职责\n{role_profile.system_instruction}",
        f"## 协作总目标\n{goal.strip()}",
        (
            "## Git 隔离分支上下文\n"
            f"- 基线分支: `{base_branch or 'main'}`\n"
            f"- 当前隔离分支: `{worktree_branch}`\n"
            f"- 当前子任务: {step_title.strip()}"
        ),
    ]

    if prior_handoffs:
        handoff_lines = []
        for sender_role, sender_title, summary in prior_handoffs[-6:]:
            compact = summary.strip()[:1200] or "（无文本摘要）"
            handoff_lines.append(f"### 来自 {sender_role}（{sender_title}）\n{compact}")
        sections.append("## 前序智能体交接信息\n" + "\n\n".join(handoff_lines))

    if user_feedback.strip():
        sections.append(f"## 用户追加修改意见\n{user_feedback.strip()}")

    sections.append(f"## 本步骤具体指令\n{step_prompt.strip()}")
    sections.append("请用简洁中文输出本步骤结果摘要，方便后续智能体与人工审阅。")
    return "\n\n".join(sections)
