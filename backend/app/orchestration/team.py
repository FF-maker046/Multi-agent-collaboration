"""多智能体波次调度与团队编排器。

核心设计：
1. 基于 `depends_on` 或显式 `wave` 计算无环执行波次；
2. 同一波次内，只读角色（如架构规划、代码审查）可并发执行以提升效率；
   写入角色（`workspace-write`）按顺序串行执行，彻底避免并发修改同一 Worktree 文件的竞态。
3. 执行过程中持续评估可组合终止条件，支持优雅暂停等待人工决策。
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Sequence
from graphlib import CycleError, TopologicalSorter
from typing import Protocol, TypeVar

from app.orchestration.termination import (
    AllStepsResolvedTermination,
    ExternalCancelTermination,
    HandoffToUserTermination,
    MaxStepsTermination,
    TerminationCondition,
    TerminationDecision,
    TerminationState,
)


class SchedulableStep(Protocol):
    step_order: int
    wave: int
    sandbox: str
    depends_on: list[int]


T = TypeVar("T", bound=SchedulableStep)
MAX_PLAN_STEPS = 24


def validate_plan(dependencies: dict[int, list[int]]) -> None:
    """Validate the full plan, not a partial retry whose predecessors may already be done."""
    if not 1 <= len(dependencies) <= MAX_PLAN_STEPS:
        raise ValueError(f"每次协作需要 1 至 {MAX_PLAN_STEPS} 个步骤。")
    for order, deps in dependencies.items():
        for dep in deps:
            if dep not in dependencies:
                raise ValueError(f"步骤 #{order} 引用了不存在的步骤 #{dep}。")
    try:
        TopologicalSorter(dependencies).prepare()
    except CycleError as exc:
        path = " → ".join(f"#{n}" for n in exc.args[1])
        raise ValueError(f"步骤存在循环依赖：{path}，请调整后再运行。") from exc


def compute_execution_waves(steps: Sequence[T]) -> list[list[T]]:
    """根据步骤依赖与显式波次将任务划分为有序执行波次。

    全量计划已在创建时校验。返工时只调度本轮步骤，外部依赖属于先前轮次。
    """
    if not steps:
        return []

    ordered = sorted(steps, key=lambda s: (s.wave, s.step_order))
    has_explicit_deps = any(bool(s.depends_on) for s in ordered)

    if not has_explicit_deps:
        grouped: dict[int, list[T]] = {}
        for step in ordered:
            grouped.setdefault(step.wave, []).append(step)
        return [grouped[w] for w in sorted(grouped)]

    by_order = {s.step_order: s for s in ordered}
    remaining = {s.step_order for s in ordered}
    done: set[int] = set()
    waves: list[list[T]] = []

    while remaining:
        ready_orders = [
            order
            for order in sorted(remaining)
            if all(dep not in by_order or dep in done for dep in by_order[order].depends_on)
        ]
        if not ready_orders:
            raise ValueError("协作步骤存在循环依赖，已停止调度。")

        wave_items = [by_order[o] for o in ready_orders]
        waves.append(wave_items)
        for o in ready_orders:
            remaining.discard(o)
            done.add(o)

    return waves


def split_wave_by_sandbox(wave_steps: Sequence[T]) -> tuple[list[T], list[T]]:
    """将同一波次内的步骤拆分为（只读可并行列表, 写入须串行列表）。"""
    read_only = [s for s in wave_steps if s.sandbox == "read-only"]
    writers = [s for s in wave_steps if s.sandbox != "read-only"]
    return read_only, writers


class CollabTeamOrchestrator:
    """面向异步协作流水线的轻量团队编排状态机。"""

    def __init__(
        self,
        termination: TerminationCondition | None = None,
        max_steps: int = MAX_PLAN_STEPS,
    ) -> None:
        self.termination: TerminationCondition = termination or (
            ExternalCancelTermination()
            | HandoffToUserTermination()
            | MaxStepsTermination(max_steps=max_steps)
            | AllStepsResolvedTermination()
        )

    async def execute_waves(
        self,
        steps: Sequence[T],
        *,
        run_step: Callable[[T], Awaitable[bool]],
        is_cancelled: Callable[[], bool],
    ) -> TerminationDecision:
        """按波次执行协作步骤，并在每波前后评估终止条件。

        `run_step(step)` 返回 True 表示成功，False 表示失败。
        """
        waves = compute_execution_waves(steps)
        state = TerminationState(
            executed_steps=0,
            total_steps=len(steps),
            pending_steps=len(steps),
            failed_steps=0,
        )

        for wave in waves:
            state.cancelled = is_cancelled()
            pre_decision = self.termination.evaluate(state)
            if pre_decision.should_stop:
                return pre_decision

            read_only_steps, writer_steps = split_wave_by_sandbox(wave)

            # 1) 同波次只读步骤并发运行
            if read_only_steps:
                if len(read_only_steps) == 1:
                    ok = await run_step(read_only_steps[0])
                    results = [ok]
                else:
                    results = list(
                        await asyncio.gather(*(run_step(s) for s in read_only_steps))
                    )
                for ok in results:
                    state.executed_steps += 1
                    state.pending_steps = max(0, state.pending_steps - 1)
                    if not ok:
                        state.failed_steps += 1

                if is_cancelled():
                    state.cancelled = True
                    return self.termination.evaluate(state)
                if state.failed_steps > 0:
                    return TerminationDecision(
                        should_stop=True,
                        reason="前置只读分析/审查步骤失败，已停止后续波次执行",
                        target="failed",
                    )

            # 2) 同波次写权限步骤严格串行落盘，防止冲突
            for step in writer_steps:
                if is_cancelled():
                    state.cancelled = True
                    return self.termination.evaluate(state)
                ok = await run_step(step)
                state.executed_steps += 1
                state.pending_steps = max(0, state.pending_steps - 1)
                if not ok:
                    state.failed_steps += 1
                    return TerminationDecision(
                        should_stop=True,
                        reason=f"写入步骤失败（step={step.step_order}），已停止后续执行",
                        target="failed",
                    )

        state.cancelled = is_cancelled()
        return self.termination.evaluate(state)
