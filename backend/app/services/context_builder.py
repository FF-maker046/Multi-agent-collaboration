from __future__ import annotations

from app.config import PartnerSettings
from app.schemas import ChatMessage, MemoryItem
from app.services import memory_service, persona_service


def _format_memory_lines(items: list[MemoryItem]) -> str:
    if not items:
        return "（无）"
    lines = []
    for item in items:
        tags = f" [{'/'.join(item.tags)}]" if item.tags else ""
        lines.append(f"- {item.title}{tags}: {item.content}")
    return "\n".join(lines)


def build_chat_prompt(
    user_message: str,
    recent_messages: list[ChatMessage],
    settings: PartnerSettings,
) -> str:
    """Build a compact, token-efficient prompt from white-box memory layers."""
    persona = persona_service.load_persona().strip()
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
        speaker = "用户" if msg.role == "user" else "Partner"
        history_lines.append(f"{speaker}: {msg.content}")
    history_block = "\n".join(history_lines) if history_lines else "（新对话）"

    ops_instruction = ""
    if settings.auto_extract_memory:
        ops_instruction = f"""
## 结构化沉淀协议（仅在确有必要时附带）
如果本轮对话中出现：
1) 值得长期保留的用户偏好/习惯（layer="profile"）、新待办/进行中项目（layer="active"）或值得记住的经验/想法（layer="knowledge"）；
2) 或用户明确要求你在本机代码目录执行具体编程/调试任务（默认工作目录为 `{settings.default_workdir}`，可用执行器 `{settings.default_task_engine}`）；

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
  }}
}}
</partner_ops>
注意：`memories` 可为空数组，`suggested_task` 不需要派发代码任务时可省略或设为 null；绝对不要编造用户没提过的偏好或任务。
"""

    prompt = f"""{persona}

## 长期画像与偏好
{_format_memory_lines(profile_items)}

## 当前活跃事务与待办
{_format_memory_lines(active_items)}

## 与当前话题相关的知识碎片
{_format_memory_lines(relevant_knowledge)}

## 最近对话上下文
{history_block}
{ops_instruction}
## 用户最新输入
{user_message}

请直接以 Partner 身份用中文回复用户："""
    return prompt.strip()
