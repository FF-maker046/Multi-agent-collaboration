from __future__ import annotations

from app.schemas import MemoryCreateRequest, MemoryUpdateRequest
from app.services import memory_service


def test_memory_crud_and_markdown_mirror(isolated_data_dir):
    created = memory_service.create_memory(
        MemoryCreateRequest(
            layer="profile",
            title="沟通偏好",
            content="直接给结论，不要美式安慰腔。",
            tags=["风格", "核心"],
            pinned=True,
            importance=5,
        )
    )
    assert created.id.startswith("mem_")
    assert created.pinned is True

    todo = memory_service.create_memory(
        MemoryCreateRequest(
            layer="active",
            title="接入安卓 PWA",
            content="本周测试手机局域网添加到主屏幕效果。",
            tags=["Android"],
        )
    )

    profile_md = (isolated_data_dir / "memory" / "profile.md").read_text(encoding="utf-8")
    active_md = (isolated_data_dir / "memory" / "active_tasks.md").read_text(encoding="utf-8")
    assert "沟通偏好" in profile_md
    assert "[置顶]" in profile_md
    assert "[ ] 接入安卓 PWA" in active_md

    updated = memory_service.update_memory(todo.id, MemoryUpdateRequest(status="done"))
    assert updated is not None
    assert updated.status == "done"

    active_md_after = (isolated_data_dir / "memory" / "active_tasks.md").read_text(encoding="utf-8")
    assert "[x] 接入安卓 PWA" in active_md_after

    assert memory_service.delete_memory(created.id) is True
    assert memory_service.get_memory(created.id) is None


def test_chinese_hybrid_search_and_deduplication():
    memory_service.create_memory(
        MemoryCreateRequest(
            layer="knowledge",
            title="安卓端离线录音方案",
            content="使用 MediaRecorder 压缩输出 AAC，每分钟约 200KB，节省硬盘。",
            tags=["Android", "语音"],
        )
    )
    memory_service.create_memory(
        MemoryCreateRequest(
            layer="knowledge",
            title="Codex CLI 调用要点",
            content="Windows 上调用 codex.cmd 时通过 stdin 传递多行 prompt。",
            tags=["Codex", "Windows"],
        )
    )

    hits_cn = memory_service.search_relevant("手机语音录音占多少空间", layer="knowledge", limit=3)
    assert len(hits_cn) >= 1
    assert hits_cn[0].title == "安卓端离线录音方案"

    hits_en = memory_service.search_relevant("Codex Windows stdin", layer="knowledge", limit=3)
    assert len(hits_en) >= 1
    assert hits_en[0].title == "Codex CLI 调用要点"

    # Deduplication test
    first = memory_service.upsert_extracted_memory(
        MemoryCreateRequest(
            layer="profile",
            title="常用设备",
            content="Windows 电脑 + 安卓手机",
            tags=["设备"],
        )
    )
    second = memory_service.upsert_extracted_memory(
        MemoryCreateRequest(
            layer="profile",
            title="常用设备",
            content="Windows 11 + Android 手机",
            tags=["日常"],
        )
    )
    assert first.id == second.id
    assert "设备" in second.tags and "日常" in second.tags
    assert second.content == "Windows 11 + Android 手机"
