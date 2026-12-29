"""可复用 SOP 工作流模板引擎。

原创借鉴 Cezar（YAML 工作流即代码）与 LoopForge（可重复执行的多角色 SOP 流水线）：
- 内置 4 套开箱即用的研发 SOP 模板；
- 支持用户自定义增删改查、零依赖 YAML 导出/导入；
- 预览模板分工，可选择沿用当前会话成员的引擎与模型，并将协作卡片写回聊天区。
"""

from __future__ import annotations

import json
import re
import sqlite3
import uuid
from datetime import datetime
from typing import Any

from app.config import PartnerSettings, load_settings
from app.db import db_session
from app.engines.registry import require_task_engine
from app.orchestration.team import validate_plan
from app.schemas import (
    CollabMode,
    CollabRunCreateRequest,
    CollabRunDetail,
    CollabStepCreate,
    WorkflowAssignment,
    WorkflowPreview,
    WorkflowRunRequest,
    WorkflowStepSpec,
    WorkflowTemplateCreateRequest,
    WorkflowTemplateItem,
    WorkflowTemplateUpdateRequest,
)
from app.services import chat_service, collab_service


def _now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


BUILTIN_WORKFLOWS: list[dict[str, Any]] = [
    {
        "id": "wf_builtin_feature",
        "name": "标准功能研发",
        "description": "架构拆解 (RO) → 隔离分支编码实现 (RW) → 审查与回归检查 (RO)",
        "category": "dev",
        "verify_command": "",
        "steps": [
            {
                "role": "planner",
                "title": "需求拆解与方案设计",
                "engine": "default",
                "model": "",
                "sandbox": "read-only",
                "wave": 1,
                "prompt": "请分析目标并输出最小可行改动清单与接口设计：{goal}",
                "depends_on": [],
            },
            {
                "role": "coder",
                "title": "隔离分支代码实现",
                "engine": "default",
                "model": "",
                "sandbox": "workspace-write",
                "wave": 2,
                "prompt": "按上一步设计方案在当前隔离分支完成代码实现与必要测试：{goal}",
                "depends_on": [1],
            },
            {
                "role": "reviewer",
                "title": "代码审查与风险核验",
                "engine": "default",
                "model": "",
                "sandbox": "read-only",
                "wave": 3,
                "prompt": "审查本分支新增/修改的代码，指出边界风险、遗漏测试或改进建议：{goal}",
                "depends_on": [2],
            },
        ],
    },
    {
        "id": "wf_builtin_bugfix",
        "name": "Bug 定位与修复",
        "description": "根因排查 (RO) → 定向修复 (RW) → 回归验证 (RO)",
        "category": "bugfix",
        "verify_command": "",
        "steps": [
            {
                "role": "planner",
                "title": "根因定位与复现分析",
                "engine": "default",
                "model": "",
                "sandbox": "read-only",
                "wave": 1,
                "prompt": "定位以下问题的根因并给出最小修复策略：{goal}",
                "depends_on": [],
            },
            {
                "role": "coder",
                "title": "隔离分支定向修复",
                "engine": "default",
                "model": "",
                "sandbox": "workspace-write",
                "wave": 2,
                "prompt": "在当前隔离分支执行最小修复并补充回归用例：{goal}",
                "depends_on": [1],
            },
            {
                "role": "reviewer",
                "title": "修复复核与副作用检查",
                "engine": "default",
                "model": "",
                "sandbox": "read-only",
                "wave": 3,
                "prompt": "复核本次修复是否彻底解决根因且未引入回归风险：{goal}",
                "depends_on": [2],
            },
        ],
    },
    {
        "id": "wf_builtin_review",
        "name": "双模型交叉 Code Review",
        "description": "独立初审 (RO) → 交叉复核质疑 (RO) → 汇总缺陷清单 (RO)",
        "category": "review",
        "verify_command": "",
        "steps": [
            {
                "role": "reviewer",
                "title": "独立初审（功能与安全）",
                "engine": "default",
                "model": "",
                "sandbox": "read-only",
                "wave": 1,
                "prompt": "请从功能正确性、异常处理与安全边界角度审查：{goal}",
                "depends_on": [],
            },
            {
                "role": "reviewer",
                "title": "交叉复核（性能与可维护性）",
                "engine": "default",
                "model": "",
                "sandbox": "read-only",
                "wave": 1,
                "prompt": "请独立从性能、可读性与架构一致性角度审查，并指出潜在隐患：{goal}",
                "depends_on": [],
            },
            {
                "role": "integrator",
                "title": "汇总缺陷与修改优先级",
                "engine": "default",
                "model": "",
                "sandbox": "read-only",
                "wave": 2,
                "prompt": "汇总两位审查员意见，按严重程度输出可执行缺陷清单：{goal}",
                "depends_on": [1, 2],
            },
        ],
    },
    {
        "id": "wf_builtin_research",
        "name": "只读架构调研报告",
        "description": "并行模块调研 (RO) → 综合输出升级方案 (RO)",
        "category": "research",
        "verify_command": "",
        "steps": [
            {
                "role": "planner",
                "title": "现状结构与依赖梳理",
                "engine": "default",
                "model": "",
                "sandbox": "read-only",
                "wave": 1,
                "prompt": "只读分析仓库与调研目标相关的目录、接口与核心依赖：{goal}",
                "depends_on": [],
            },
            {
                "role": "reviewer",
                "title": "瓶颈与风险评估",
                "engine": "default",
                "model": "",
                "sandbox": "read-only",
                "wave": 1,
                "prompt": "只读评估当前实现的可扩展性瓶颈、耦合点与安全风险：{goal}",
                "depends_on": [],
            },
            {
                "role": "integrator",
                "title": "综合方案与改造路线",
                "engine": "default",
                "model": "",
                "sandbox": "read-only",
                "wave": 2,
                "prompt": "整合调研结论，给出分阶段可落地的技术方案：{goal}",
                "depends_on": [1, 2],
            },
        ],
    },
]


def _row_to_item(row: sqlite3.Row) -> WorkflowTemplateItem:
    try:
        raw_steps = json.loads(row["steps_json"] or "[]")
        steps = [WorkflowStepSpec(**s) for s in raw_steps if isinstance(s, dict)]
    except Exception:
        steps = []
    return WorkflowTemplateItem(
        id=row["id"],
        name=row["name"],
        description=row["description"] or "",
        category=row["category"] or "dev",
        verify_command=row["verify_command"] or "",
        steps=steps,
        is_builtin=bool(row["is_builtin"]),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def ensure_builtin_workflows() -> None:
    """幂等初始化内置 SOP 工作流模板。"""
    now = _now_iso()
    with db_session() as conn:
        for wf in BUILTIN_WORKFLOWS:
            exists = conn.execute(
                "SELECT id FROM workflow_templates WHERE id = ?",
                (wf["id"],),
            ).fetchone()
            if exists:
                continue
            conn.execute(
                """
                INSERT INTO workflow_templates (
                    id, name, description, category, verify_command, steps_json, is_builtin, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, 1, ?, ?)
                """,
                (
                    wf["id"],
                    wf["name"],
                    wf["description"],
                    wf["category"],
                    wf["verify_command"],
                    json.dumps(wf["steps"], ensure_ascii=False),
                    now,
                    now,
                ),
            )


def list_workflows() -> list[WorkflowTemplateItem]:
    ensure_builtin_workflows()
    with db_session() as conn:
        rows = conn.execute(
            "SELECT * FROM workflow_templates ORDER BY is_builtin DESC, created_at ASC"
        ).fetchall()
    return [_row_to_item(r) for r in rows]


def get_workflow(wf_id: str) -> WorkflowTemplateItem | None:
    ensure_builtin_workflows()
    with db_session() as conn:
        row = conn.execute(
            "SELECT * FROM workflow_templates WHERE id = ?",
            (wf_id,),
        ).fetchone()
    return _row_to_item(row) if row else None


def create_workflow(req: WorkflowTemplateCreateRequest) -> WorkflowTemplateItem:
    validate_plan({idx: s.depends_on for idx, s in enumerate(req.steps, 1)})
    ensure_builtin_workflows()
    wf_id = f"wf_{uuid.uuid4().hex[:8]}"
    now = _now_iso()
    steps_json = json.dumps([s.model_dump() for s in req.steps], ensure_ascii=False)
    with db_session() as conn:
        conn.execute(
            """
            INSERT INTO workflow_templates (
                id, name, description, category, verify_command, steps_json, is_builtin, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, 0, ?, ?)
            """,
            (
                wf_id,
                req.name.strip(),
                req.description.strip(),
                req.category.strip() or "dev",
                req.verify_command.strip(),
                steps_json,
                now,
                now,
            ),
        )
        row = conn.execute("SELECT * FROM workflow_templates WHERE id = ?", (wf_id,)).fetchone()
    assert row is not None
    return _row_to_item(row)


def update_workflow(wf_id: str, req: WorkflowTemplateUpdateRequest) -> WorkflowTemplateItem:
    existing = get_workflow(wf_id)
    if not existing:
        raise KeyError("SOP 工作流模板不存在")
    name = req.name.strip() if req.name is not None else existing.name
    desc = req.description.strip() if req.description is not None else existing.description
    cat = req.category.strip() if req.category is not None else existing.category
    verify_cmd = req.verify_command.strip() if req.verify_command is not None else existing.verify_command
    steps = req.steps if req.steps is not None else existing.steps
    validate_plan({idx: s.depends_on for idx, s in enumerate(steps, 1)})
    steps_data = [s.model_dump() for s in steps]
    now = _now_iso()
    with db_session() as conn:
        conn.execute(
            """
            UPDATE workflow_templates
            SET name=?, description=?, category=?, verify_command=?, steps_json=?, updated_at=?
            WHERE id=?
            """,
            (name, desc, cat, verify_cmd, json.dumps(steps_data, ensure_ascii=False), now, wf_id),
        )
        row = conn.execute("SELECT * FROM workflow_templates WHERE id = ?", (wf_id,)).fetchone()
    assert row is not None
    return _row_to_item(row)


def delete_workflow(wf_id: str) -> bool:
    existing = get_workflow(wf_id)
    if not existing:
        return False
    if existing.is_builtin:
        raise ValueError("内置 SOP 模板不可删除")
    with db_session() as conn:
        cur = conn.execute("DELETE FROM workflow_templates WHERE id = ?", (wf_id,))
        return cur.rowcount > 0


def _yaml_scalar(val: str) -> str:
    if any(ch in val for ch in (":", "#", '"', "'", "\n", "{", "}", "[", "]")) or not val:
        return json.dumps(val, ensure_ascii=False)
    return val


def export_workflow_yaml(wf_id: str) -> str:
    wf = get_workflow(wf_id)
    if not wf:
        raise KeyError("SOP 工作流模板不存在")
    lines = [
        f"name: {_yaml_scalar(wf.name)}",
        f"description: {_yaml_scalar(wf.description)}",
        f"category: {_yaml_scalar(wf.category)}",
        f"verify_command: {_yaml_scalar(wf.verify_command)}",
        "steps:",
    ]
    for s in wf.steps:
        deps = "[" + ", ".join(str(d) for d in s.depends_on) + "]"
        lines.extend(
            [
                f"  - role: {_yaml_scalar(s.role)}",
                f"    title: {_yaml_scalar(s.title)}",
                f"    engine: {_yaml_scalar(s.engine)}",
                f"    model: {_yaml_scalar(s.model)}",
                f"    sandbox: {_yaml_scalar(s.sandbox)}",
                f"    wave: {s.wave}",
                f"    depends_on: {deps}",
                f"    prompt: {_yaml_scalar(s.prompt)}",
            ]
        )
    return "\n".join(lines) + "\n"


def _unquote_yaml(raw: str) -> str:
    s = raw.strip()
    if len(s) >= 2 and s[0] == '"' and s[-1] == '"':
        try:
            return str(json.loads(s))
        except json.JSONDecodeError:
            return s[1:-1]
    if len(s) >= 2 and s[0] == "'" and s[-1] == "'":
        return s[1:-1]
    return s


def import_workflow_yaml(yaml_text: str) -> WorkflowTemplateItem:
    """零依赖解析简单 SOP YAML（同时兼容 JSON 格式），并入库创建自定义模板。"""
    text = (yaml_text or "").strip()
    if not text:
        raise ValueError("YAML 内容不能为空")

    data: dict[str, Any]
    if text.startswith("{"):
        parsed = json.loads(text)
        if not isinstance(parsed, dict):
            raise ValueError("JSON 格式须为对象")
        data = parsed
    else:
        data = {"steps": []}
        in_steps = False
        current_step: dict[str, Any] | None = None
        for raw_line in text.splitlines():
            if not raw_line.strip() or raw_line.strip().startswith("#"):
                continue
            stripped = raw_line.strip()
            if stripped == "steps:":
                in_steps = True
                continue
            if in_steps and stripped.startswith("- "):
                if current_step:
                    data["steps"].append(current_step)
                current_step = {}
                rest = stripped[2:].strip()
                if ":" in rest:
                    k, v = rest.split(":", 1)
                    current_step[k.strip()] = _unquote_yaml(v)
                continue
            if ":" not in stripped:
                continue
            k, v = stripped.split(":", 1)
            key = k.strip()
            val = v.strip()
            if in_steps and current_step is not None:
                if key == "wave":
                    current_step[key] = int(val) if val.isdigit() else 1
                elif key == "depends_on":
                    nums = re.findall(r"\d+", val)
                    current_step[key] = [int(n) for n in nums]
                else:
                    current_step[key] = _unquote_yaml(val)
            else:
                data[key] = _unquote_yaml(val)
        if current_step:
            data["steps"].append(current_step)

    if not data.get("name"):
        raise ValueError("缺少必填字段 name")
    raw_steps = data.get("steps") or []
    if not isinstance(raw_steps, list) or not raw_steps:
        raise ValueError("steps 至少需要包含 1 个步骤")

    steps = [WorkflowStepSpec(**s) for s in raw_steps]
    return create_workflow(
        WorkflowTemplateCreateRequest(
            name=str(data["name"]),
            description=str(data.get("description") or ""),
            category=str(data.get("category") or "custom"),
            verify_command=str(data.get("verify_command") or ""),
            steps=steps,
        )
    )


def _resolve_assignments(
    wf: WorkflowTemplateItem, settings: PartnerSettings, conversation_id: str | None, use_members: bool
) -> WorkflowPreview:
    """Shared by preview and dispatch. Never silently substitute a chat-only provider."""
    validate_plan({idx: s.depends_on for idx, s in enumerate(wf.steps, 1)})
    if conversation_id and not chat_service.get_conversation(conversation_id):
        raise KeyError("会话不存在，请刷新后重新选择。")
    members = chat_service.get_conversation_members(conversation_id) if conversation_id and use_members else []
    assignments = []
    for idx, step in enumerate(wf.steps):
        engine, model, source = step.engine, step.model, "模板"
        matched = None
        if engine == "default":
            source = "默认引擎"
            if members:
                matched = next((m for m in members if m.role == step.role), None) or members[idx % len(members)]
                engine, model = matched.engine, model or matched.model
                source = matched.display_name
            if engine == "default":
                engine = settings.default_task_engine
        issue = ""
        try:
            require_task_engine(engine, f"步骤 #{idx + 1}「{step.title}」")
        except ValueError as exc:
            issue = str(exc)
        if not issue and matched and matched.sandbox == "read-only" and step.sandbox == "workspace-write":
            issue = f"步骤 #{idx + 1} 需要可写权限，但「{source}」是只读成员。请调整成员或取消沿用会话成员。"
        assignments.append(WorkflowAssignment(engine=engine, model=model, source=source, issue=issue))
    return WorkflowPreview(
        steps=wf.steps,
        assignments=assignments,
        verify_command=(wf.verify_command or settings.default_verify_command).strip(),
        default_verify_command=settings.default_verify_command.strip(),
    )


def preview_workflow(wf_id: str, conversation_id: str | None, use_members: bool) -> WorkflowPreview:
    wf = get_workflow(wf_id)
    if not wf:
        raise KeyError("SOP 工作流模板不存在")
    return _resolve_assignments(wf, load_settings(), conversation_id, use_members)


async def run_workflow_template(wf_id: str, req: WorkflowRunRequest) -> CollabRunDetail:
    """用指定 SOP 模板一键发起隔离分支多智能体协作。"""
    wf = get_workflow(wf_id)
    if not wf:
        raise KeyError("SOP 工作流模板不存在")

    settings = load_settings()
    goal = req.goal.strip()
    mode: CollabMode = req.mode or settings.default_collab_mode
    repo_dir = (req.repo_dir or settings.default_workdir).strip()
    preview = _resolve_assignments(wf, settings, req.conversation_id, req.use_members)
    if req.expected_preview is not None and req.expected_preview != preview:
        raise ValueError("模板、执行分工或验收配置已变更，请重新打开 SOP 核对。")
    verify_cmd = preview.verify_command if req.verify_command is None else (
        req.verify_command.strip() or preview.default_verify_command
    )
    steps_create: list[CollabStepCreate] = []
    for s, assignment in zip(wf.steps, preview.assignments, strict=True):
        if assignment.issue:
            raise ValueError(assignment.issue)
        steps_create.append(
            CollabStepCreate(
                role=s.role,
                title=s.title,
                engine=assignment.engine,
                model=assignment.model,
                sandbox=s.sandbox,
                wave=s.wave,
                prompt=s.prompt.replace("{goal}", goal),
                depends_on=s.depends_on,
            )
        )

    detail = await collab_service.create_collab_run(
        CollabRunCreateRequest(
            title=f"[{wf.name}] {goal[:48]}",
            goal=goal,
            repo_dir=repo_dir,
            mode=mode,
            conversation_id=req.conversation_id,
            verify_command=verify_cmd,
            steps=steps_create,
        )
    )

    # 若关联了当前群聊，将 SOP 启动记录写入对话消息流以便直接在聊天区看卡片
    if req.conversation_id and chat_service.get_conversation(req.conversation_id):
        chat_service._save_message(
            req.conversation_id,
            "user",
            f"运行 SOP「{wf.name}」：{goal}",
        )
        chat_service._save_message(
            req.conversation_id,
            "assistant",
            f"已按 SOP 模板「{wf.name}」创建隔离分支协作（共 {len(steps_create)} 步"
            + (f"，验收命令：`{verify_cmd}`" if verify_cmd else "")
            + "）。请在下方卡片或右侧检视台查看实时进度与 Diff。",
            meta={
                "engine": "coordinator",
                "sender_name": "SOP 编排器",
                "sender_icon": "bot",
                "collab_run_id": detail.run.id,
                "created_memories": [],
            },
        )
    return detail
