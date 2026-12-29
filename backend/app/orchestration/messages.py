"""多智能体结构化协作计划与交接消息协议。

定义协作计划解析、依赖环校验、交接指令与轮次消息的数据结构，
用于保证主协调大脑输出的 JSON 计划能够稳健转换为可执行 DAG/波次任务。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.orchestration.roles import get_role_profile
from app.orchestration.team import MAX_PLAN_STEPS, validate_plan
from app.schemas import SandboxMode, TaskEngineName

_VALID_ENGINES = {"codex", "agy", "claude", "deepseek", "openai", "custom", "mock"}
_VALID_SANDBOX = {"read-only", "workspace-write"}


@dataclass(frozen=True)
class HandoffDirective:
    """智能体交接指令，支持转交下一个角色或非阻塞暂停交还用户。"""

    target: str  # 目标角色标识，或 "user" 表示交还人类决策
    reason: str = ""


@dataclass(frozen=True)
class AgentTurnMessage:
    """团队内部一次标准化的轮次消息。"""

    sender_role: str
    receiver_role: str
    msg_type: str  # plan | handoff | result | feedback | system
    content: str
    handoff: HandoffDirective | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class CollabStepSpec:
    """标准化后的协作子步骤规格。"""

    step_order: int
    wave: int
    role: str
    title: str
    engine: TaskEngineName
    model: str
    sandbox: SandboxMode
    prompt: str
    depends_on: list[int] = field(default_factory=list)


@dataclass
class CollabPlanSpec:
    """标准化后的完整协作计划规格。"""

    title: str
    goal: str
    repo_dir: str
    steps: list[CollabStepSpec]


def parse_collaboration_plan(
    raw_plan: dict[str, Any],
    *,
    default_workdir: str,
    default_engine: TaskEngineName,
) -> CollabPlanSpec | None:
    """清洗并校验主大脑输出的 `collaboration_plan` 字典。

    缺少核心目标时返回 None。已提供的步骤不能因格式或依赖问题被静默跳过。
    """
    if not isinstance(raw_plan, dict):
        return None

    title = str(raw_plan.get("title") or "").strip()[:200]
    goal = str(raw_plan.get("goal") or "").strip()
    repo_dir = str(raw_plan.get("repo_dir") or raw_plan.get("workdir") or default_workdir).strip()
    raw_steps = raw_plan.get("steps")

    if not goal and title:
        goal = title
    if not title and goal:
        title = goal[:40]
    if not title or not goal:
        return None

    parsed_steps: list[CollabStepSpec] = []
    if raw_steps is not None and not isinstance(raw_steps, list):
        raise ValueError("协作步骤必须是列表。")
    if isinstance(raw_steps, list):
        if len(raw_steps) > MAX_PLAN_STEPS:
            raise ValueError(f"每次协作最多支持 {MAX_PLAN_STEPS} 个步骤。")
        for idx, item in enumerate(raw_steps, start=1):
            if not isinstance(item, dict):
                raise ValueError(f"步骤 #{idx} 格式不正确。")
            step_prompt = str(item.get("prompt") or "").strip()
            step_title = str(item.get("title") or "").strip()[:200]
            if not step_prompt:
                raise ValueError(f"步骤 #{idx} 缺少提示词。")

            role = str(item.get("role") or "coder").strip().lower() or "coder"
            profile = get_role_profile(role)
            if not step_title:
                step_title = f"{profile.display_name}执行"

            raw_engine = str(item.get("engine") or default_engine).strip().lower()
            engine: TaskEngineName = (
                raw_engine if raw_engine in _VALID_ENGINES else default_engine  # type: ignore[assignment]
            )

            raw_sandbox = str(item.get("sandbox") or profile.default_sandbox).strip().lower()
            sandbox: SandboxMode = (
                raw_sandbox if raw_sandbox in _VALID_SANDBOX else profile.default_sandbox  # type: ignore[assignment]
            )

            try:
                wave = int(item.get("wave", idx))
            except (TypeError, ValueError):
                wave = idx
            wave = max(1, wave)

            depends_on: list[int] = []
            raw_deps = item.get("depends_on")
            if raw_deps is not None and not isinstance(raw_deps, list):
                raise ValueError(f"步骤 #{idx} 的 depends_on 必须是列表。")
            for dep in raw_deps or []:
                if not str(dep).strip().isdecimal():
                    raise ValueError(f"步骤 #{idx} 的依赖序号无效。")
                dep_int = int(dep)
                if dep_int not in depends_on:
                    depends_on.append(dep_int)

            parsed_steps.append(
                CollabStepSpec(
                    step_order=idx,
                    wave=wave,
                    role=profile.role,
                    title=step_title,
                    engine=engine,
                    model=str(item.get("model") or "").strip(),
                    sandbox=sandbox,
                    prompt=step_prompt,
                    depends_on=depends_on,
                )
            )

    if not parsed_steps:
        # 若主大脑仅给出总目标而漏列 steps，则兜底生成标准三角色协作流水线
        parsed_steps = [
            CollabStepSpec(
                step_order=1,
                wave=1,
                role="planner",
                title="架构分析与改动规划",
                engine=default_engine,
                model="",
                sandbox="read-only",
                prompt=f"分析仓库结构并针对目标制定最小可行方案：{goal}",
            ),
            CollabStepSpec(
                step_order=2,
                wave=2,
                role="coder",
                title="隔离分支代码实现",
                engine=default_engine,
                model="",
                sandbox="workspace-write",
                prompt=f"根据架构规划在隔离分支完成代码修改：{goal}",
                depends_on=[1],
            ),
            CollabStepSpec(
                step_order=3,
                wave=3,
                role="reviewer",
                title="改动审查与验收验证",
                engine=default_engine,
                model="",
                sandbox="read-only",
                prompt=f"审查隔离分支改动是否满足目标并排查风险：{goal}",
                depends_on=[2],
            ),
        ]

    validate_plan({step.step_order: step.depends_on for step in parsed_steps})
    return CollabPlanSpec(
        title=title,
        goal=goal,
        repo_dir=repo_dir,
        steps=parsed_steps,
    )
