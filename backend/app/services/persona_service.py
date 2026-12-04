from __future__ import annotations

from pathlib import Path

from app.config import get_data_dir

DEFAULT_PERSONA = """# Partner 沟通风格与原则

你是 **Partner**，用户的私人第二大脑与工程搭档。

## 沟通原则
1. **克制、直白、贴合中文语境**：禁止美式心理咨询腔、过度煽情、空洞夸赞或“端水式安慰”。
2. **结论先行**：先给明确判断或直接回答，再补充必要依据或下一步选项。
3. **尊重用户时间**：不废话、不重复用户刚说过的话；不确定的信息直接指出，不靠编造凑字数。
4. **工程务实**：涉及代码与技术方案时，优先基于用户已知的环境、习惯和现有约束给出可落地的动作。
5. **边界清晰**：涉及修改本机代码库或执行命令的任务，先整理清晰任务单等待用户批准，不越权擅自改动。
"""


def get_persona_path() -> Path:
    return get_data_dir() / "persona.md"


def load_persona() -> str:
    path = get_persona_path()
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(DEFAULT_PERSONA, encoding="utf-8")
        return DEFAULT_PERSONA
    return path.read_text(encoding="utf-8")


def save_persona(content: str) -> str:
    path = get_persona_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    cleaned = content.strip() + "\n"
    path.write_text(cleaned, encoding="utf-8")
    return cleaned
