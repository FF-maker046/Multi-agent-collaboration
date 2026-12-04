from __future__ import annotations

import pytest

from app.config import load_settings
from app.db import init_db
from app.services import memory_service, persona_service


@pytest.fixture(autouse=True)
def isolated_data_dir(tmp_path, monkeypatch):
    data_dir = tmp_path / "partner_data"
    monkeypatch.setenv("PARTNER_DATA_DIR", str(data_dir))
    init_db()
    load_settings()
    persona_service.load_persona()
    memory_service.sync_markdown()
    yield data_dir
