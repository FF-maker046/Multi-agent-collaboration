"""原创多智能体编排内核包。

借鉴 AutoGen 0.4 AgentChat 的分层理念（角色注册、结构化交接消息、
可组合非阻塞终止条件与波次团队调度），全部模块均由本项目独立原创实现。
"""

from app.orchestration.messages import (
    AgentTurnMessage,
    CollabPlanSpec,
    CollabStepSpec,
    HandoffDirective,
    parse_collaboration_plan,
)
from app.orchestration.roles import (
    AgentRoleProfile,
    build_step_prompt,
    get_role_profile,
    list_role_profiles,
)
from app.orchestration.team import (
    CollabTeamOrchestrator,
    compute_execution_waves,
    split_wave_by_sandbox,
)
from app.orchestration.termination import (
    AllStepsResolvedTermination,
    ExternalCancelTermination,
    HandoffToUserTermination,
    MaxStepsTermination,
    TerminationCondition,
    TerminationDecision,
)

__all__ = [
    "AgentRoleProfile",
    "AgentTurnMessage",
    "AllStepsResolvedTermination",
    "CollabPlanSpec",
    "CollabStepSpec",
    "CollabTeamOrchestrator",
    "ExternalCancelTermination",
    "HandoffDirective",
    "HandoffToUserTermination",
    "MaxStepsTermination",
    "TerminationCondition",
    "TerminationDecision",
    "build_step_prompt",
    "compute_execution_waves",
    "get_role_profile",
    "list_role_profiles",
    "parse_collaboration_plan",
    "split_wave_by_sandbox",
]
