"""可组合的协作终止与非阻塞人工交接条件。

借鉴事件驱动多智能体团队的终止判定思路：将“继续执行”“人工暂停等待”
和“异常/中止退出”统一抽象为可组合的判定对象，适配 FastAPI + WebSocket
的无阻塞交互场景。
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class TerminationDecision:
    """单次终止条件评估结果。"""

    should_stop: bool
    reason: str = ""
    target: str = "done"  # done | user | cancelled | failed


@dataclass
class TerminationState:
    """供终止条件读取的团队执行快照。"""

    executed_steps: int = 0
    total_steps: int = 0
    pending_steps: int = 0
    failed_steps: int = 0
    cancelled: bool = False
    handoff_target: str = ""
    handoff_reason: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)


class TerminationCondition(ABC):
    """终止条件抽象基类，支持使用 `|` 运算符进行逻辑或组合。"""

    @abstractmethod
    def evaluate(self, state: TerminationState) -> TerminationDecision:
        """根据当前团队状态返回是否需要停止或暂停。"""

    def __or__(self, other: "TerminationCondition") -> "OrTermination":
        return OrTermination(self, other)


class OrTermination(TerminationCondition):
    """多个终止条件的“逻辑或”组合器。"""

    def __init__(self, left: TerminationCondition, right: TerminationCondition) -> None:
        self._left = left
        self._right = right

    def evaluate(self, state: TerminationState) -> TerminationDecision:
        decision = self._left.evaluate(state)
        if decision.should_stop:
            return decision
        return self._right.evaluate(state)


class ExternalCancelTermination(TerminationCondition):
    """响应用户手动中止协作信号。"""

    def evaluate(self, state: TerminationState) -> TerminationDecision:
        if state.cancelled:
            return TerminationDecision(
                should_stop=True,
                reason="用户已手动中止协作运行",
                target="cancelled",
            )
        return TerminationDecision(should_stop=False)


class HandoffToUserTermination(TerminationCondition):
    """非阻塞人工交接条件：当团队需用户审批或审阅合并时优雅暂停。"""

    def evaluate(self, state: TerminationState) -> TerminationDecision:
        if state.handoff_target.lower() == "user":
            return TerminationDecision(
                should_stop=True,
                reason=state.handoff_reason or "等待用户审阅与决策",
                target="user",
            )
        return TerminationDecision(should_stop=False)


class MaxStepsTermination(TerminationCondition):
    """防止协作循环失控的最大步骤数上限条件。"""

    def __init__(self, max_steps: int = 24) -> None:
        self.max_steps = max(1, max_steps)

    def evaluate(self, state: TerminationState) -> TerminationDecision:
        if state.executed_steps >= self.max_steps:
            return TerminationDecision(
                should_stop=True,
                reason=f"已达到最大协作步骤上限 ({self.max_steps})",
                target="user",
            )
        return TerminationDecision(should_stop=False)


class AllStepsResolvedTermination(TerminationCondition):
    """所有计划步骤均已执行完毕时的正常收束条件。"""

    def evaluate(self, state: TerminationState) -> TerminationDecision:
        if state.total_steps > 0 and state.pending_steps == 0:
            if state.failed_steps > 0:
                return TerminationDecision(
                    should_stop=True,
                    reason=f"协作结束，其中 {state.failed_steps} 个步骤执行失败",
                    target="failed",
                )
            return TerminationDecision(
                should_stop=True,
                reason="全部协作步骤执行完成，隔离分支已就绪待审阅合并",
                target="user",
            )
        return TerminationDecision(should_stop=False)
