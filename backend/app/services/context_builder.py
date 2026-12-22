from __future__ import annotations

from app.config import PartnerSettings
from app.schemas import ChatMessage, ConversationMemberItem, MemoryItem
from app.services import memory_service


def _format_memory_lines(items: list[MemoryItem]) -> str:
    if not items:
        return "（无）"
    lines = []
    for item in items:
        tags = f" [{'/'.join(item.tags)}]" if item.tags else ""
        lines.append(f"- {item.title}{tags}: {item.content}")
    return "\n".join(lines)


def _format_group_members(
    members: list[ConversationMemberItem] | None,
    mentioned: list[ConversationMemberItem] | None = None,
) -> str:
    if not members:
        return "（默认 3 人协作小组：planner / coder / reviewer）"
    lines = []
    for idx, m in enumerate(members, start=1):
        model_tag = f" | model={m.model}" if m.model else ""
        lines.append(
            f"{idx}. {m.display_name} | role={m.role} | engine={m.engine}{model_tag} | sandbox={m.sandbox}"
        )
    block = "\n".join(lines)
    if mentioned:
        names = "、".join(m.display_name for m in mentioned)
        block += f"\n本轮 @ 点名成员：{names}（优先由被点名成员执行或发言）"
    return block


def build_chat_prompt(
    user_message: str,
    recent_messages: list[ChatMessage],
    settings: PartnerSettings,
    group_members: list[ConversationMemberItem] | None = None,
    mentioned_members: list[ConversationMemberItem] | None = None,
    active_member: ConversationMemberItem | None = None,
    allow_ops: bool = True,
    relay_context: list[tuple[str, str]] | None = None,
) -> str:
    """Build a compact, identity-accurate prompt from white-box memory layers."""
    profile_items = memory_service.list_memories(layer="profile", status="active", limit=20)
    active_items = memory_service.list_memories(layer="active", status="active", limit=12)
    relevant_knowledge = memory_service.search_relevant(
        query=user_message,
        layer="knowledge",
        status="active",
        limit=5,
    )

    history_slice = recent_messages[-8:]
    history_lines = []
    for msg in history_slice:
        if msg.role == "user":
            speaker = "用户"
        elif msg.role == "system":
            speaker = "系统"
        else:
            speaker = str(msg.meta.get("sender_name") or msg.meta.get("engine") or "助手")
        history_lines.append(f"{speaker}: {msg.content}")
    history_block = "\n".join(history_lines) if history_lines else "（新对话）"

    if active_member is not None:
        identity_block = (
            f"## 你的身份\n"
            f"你是当前会话中的成员「{active_member.display_name}」（引擎：{active_member.engine}）。\n"
            f"请直接以你自身的真实身份用中文简明务实地回复，不要自称 Partner 或其他未指定的名字。"
        )
        if active_member.system_prompt.strip():
            identity_block += f"\n\n## 专属角色说明\n{active_member.system_prompt.strip()}"
        ending_line = f"请直接以「{active_member.display_name}」身份回复："
    else:
        identity_block = (
            "## 沟通要求\n"
            "请直接用中文简明务实地回复用户，结论先行，不要多余寒暄。"
        )
        ending_line = "请直接回复："

    ops_instruction = ""
    if allow_ops and settings.auto_extract_memory:
        ops_instruction = f"""
## 结构化沉淀与多智能体调度协议（仅在确有必要时附带）
如果本轮对话中出现以下任一情况：
1) 值得长期保留的用户偏好/习惯（layer="profile"）、新待办/进行中项目（layer="active"）或值得记住的经验/想法（layer="knowledge"）；
2) 用户要求执行**单个简单**仓库检查或命令（使用 `suggested_task`）；
3) 用户要求**多步骤开发、重构、修复并审查/测试、并行分析**等复杂工程任务（优先使用 `collaboration_plan`，在 Git Worktree 隔离分支上调度多智能体协作完成，默认工作目录 `{settings.default_workdir}`，可用引擎 `{settings.default_task_engine}`）。

请先给出完整、干净的中文回复正文，然后在回复**最末尾**单独附加如下 JSON 块（无新信息或纯闲聊时不要附加）：
<partner_ops>
{{
  "memories": [
    {{"layer": "profile|active|knowledge", "title": "简短标题", "content": "精炼内容", "tags": ["标签"], "importance": 3}}
  ],
  "suggested_task": {{
    "title": "简短任务标题",
    "engine": "{settings.default_task_engine}",
    "workdir": "{settings.default_workdir}",
    "sandbox": "read-only|workspace-write",
    "prompt": "交给编程助手执行的具体指令"
  }},
  "collaboration_plan": {{
    "title": "多智能体协作标题",
    "goal": "本次协作需要达成的总目标",
    "repo_dir": "{settings.default_workdir}",
    "steps": [
      {{"role": "planner", "title": "架构分析与分工", "engine": "{settings.default_task_engine}", "sandbox": "read-only", "wave": 1, "prompt": "具体分析指令", "depends_on": []}},
      {{"role": "coder", "title": "隔离分支代码实现", "engine": "{settings.default_task_engine}", "sandbox": "workspace-write", "wave": 2, "prompt": "具体实现指令", "depends_on": [1]}},
      {{"role": "reviewer", "title": "审查与测试验证", "engine": "{settings.default_task_engine}", "sandbox": "read-only", "wave": 3, "prompt": "具体审查指令", "depends_on": [2]}}
    ]
  }}
}}
</partner_ops>
注意：`memories` 可为空数组；`suggested_task` 与 `collaboration_plan` 通常只输出其中一种（或均省略）；绝对不要编造用户没提过的偏好或任务。
"""

    relay_block = ""
    if relay_context:
        relay_lines = [f"- **{speaker}**：{text}" for speaker, text in relay_context]
        relay_block = (
            "\n## 本轮群内前面成员刚发表的观点（接力互评模式）\n"
            + "\n".join(relay_lines)
            + "\n请结合上述成员刚说的内容进行补充、纠偏、交叉审查或推进结论，避免机械重复，直接给出有价值的回应。\n"
        )

    prompt = f"""{identity_block}

## 当前群聊成员（共 {len(group_members) if group_members else 3} 个 Agent）
{_format_group_members(group_members, mentioned_members)}

## 长期画像与偏好
{_format_memory_lines(profile_items)}

## 当前活跃事务与待办
{_format_memory_lines(active_items)}

## 与当前话题相关的知识碎片
{_format_memory_lines(relevant_knowledge)}

## 最近对话上下文
{history_block}
{ops_instruction}{relay_block}
## 用户最新输入
{user_message}

{ending_line}"""
    return prompt.strip()
