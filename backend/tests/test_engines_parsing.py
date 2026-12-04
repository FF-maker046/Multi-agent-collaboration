from __future__ import annotations

from app.engines.agy_engine import _extract_agy_json_text, _parse_agy_stream_line
from app.engines.codex_engine import _parse_codex_json_line


def test_parse_codex_jsonl_events():
    ev1 = _parse_codex_json_line('{"type": "turn.started"}')
    assert ev1 is not None and ev1.event_type == "status"

    ev2 = _parse_codex_json_line(
        '{"type": "item.completed", "item": {"type": "command_execution", "command": "pytest", "status": "completed", "exit_code": 0, "aggregated_output": "4 passed"}}'
    )
    assert ev2 is not None and ev2.event_type == "tool"
    assert "pytest" in ev2.content

    ev3 = _parse_codex_json_line(
        '{"type": "item.completed", "item": {"type": "agent_message", "text": "已完成检查"}}'
    )
    assert ev3 is not None and ev3.event_type == "output"
    assert ev3.content == "已完成检查"


def test_parse_agy_outputs():
    assert _extract_agy_json_text('{"result": "你好，我是 Partner"}') == "你好，我是 Partner"
    assert _extract_agy_json_text("普通文本输出") == "普通文本输出"

    ev_thought = _parse_agy_stream_line('{"type": "thought", "delta": "分析目录结构"}')
    assert ev_thought is not None and ev_thought.event_type == "thought"

    ev_tool = _parse_agy_stream_line('{"type": "tool_call", "name": "read_file", "args": "README.md"}')
    assert ev_tool is not None and ev_tool.event_type == "tool"
