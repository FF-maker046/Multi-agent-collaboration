from __future__ import annotations

import json
import os
import shutil
import socket
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Literal

REPO_ROOT = Path(__file__).resolve().parents[2]

BrainEngineType = Literal["agy", "codex", "openai", "mock"]
TaskEngineType = Literal["codex", "agy", "mock"]


def get_data_dir() -> Path:
    """Resolve runtime data directory, honoring PARTNER_DATA_DIR override."""
    override = os.environ.get("PARTNER_DATA_DIR", "").strip()
    data_dir = Path(override) if override else (REPO_ROOT / "data")
    data_dir.mkdir(parents=True, exist_ok=True)
    (data_dir / "memory").mkdir(parents=True, exist_ok=True)
    return data_dir


def find_codex_binary() -> str | None:
    """Locate Codex CLI executable on Windows/POSIX."""
    for name in ("codex.cmd", "codex.exe", "codex"):
        found = shutil.which(name)
        if found:
            return found
    appdata = os.environ.get("APPDATA", "")
    if appdata:
        npm_codex = Path(appdata) / "npm" / "codex.cmd"
        if npm_codex.exists():
            return str(npm_codex)
    return None


def find_agy_binary() -> str | None:
    """Locate Antigravity CLI (agy) executable on Windows/POSIX."""
    for name in ("agy.exe", "agy.cmd", "agy"):
        found = shutil.which(name)
        if found:
            return found
    local_appdata = os.environ.get("LOCALAPPDATA", "")
    if local_appdata:
        default_agy = Path(local_appdata) / "agy" / "bin" / "agy.exe"
        if default_agy.exists():
            return str(default_agy)
    return None


def get_lan_ips() -> list[str]:
    """Best-effort collection of local IPv4 addresses for LAN mobile access."""
    ips: list[str] = []
    try:
        hostname = socket.gethostname()
        for info in socket.getaddrinfo(hostname, None, family=socket.AF_INET):
            ip = info[4][0]
            if not ip.startswith("127.") and ip not in ips:
                ips.append(ip)
    except OSError:
        pass
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            primary_ip = s.getsockname()[0]
            if not primary_ip.startswith("127.") and primary_ip not in ips:
                ips.insert(0, primary_ip)
    except OSError:
        pass
    return ips


@dataclass
class PartnerSettings:
    brain_engine: BrainEngineType = "mock"
    agy_model: str = ""
    codex_model: str = ""
    openai_base_url: str = "https://api.openai.com/v1"
    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"
    auto_extract_memory: bool = True
    default_task_engine: TaskEngineType = "codex"
    default_workdir: str = str(REPO_ROOT)
    require_task_approval: bool = True


def _default_settings() -> PartnerSettings:
    has_agy = find_agy_binary() is not None
    has_codex = find_codex_binary() is not None
    if has_agy:
        brain: BrainEngineType = "agy"
    elif has_codex:
        brain = "codex"
    else:
        brain = "mock"

    task_engine: TaskEngineType = "codex" if has_codex else ("agy" if has_agy else "mock")
    return PartnerSettings(
        brain_engine=brain,
        default_task_engine=task_engine,
        default_workdir=str(REPO_ROOT),
    )


def get_settings_path() -> Path:
    return get_data_dir() / "settings.json"


def load_settings() -> PartnerSettings:
    """Load persisted settings, creating sensible defaults on first run."""
    path = get_settings_path()
    defaults = _default_settings()
    if not path.exists():
        save_settings(defaults)
        return defaults
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        merged = asdict(defaults)
        for key in merged:
            if key in raw and raw[key] is not None:
                merged[key] = raw[key]
        return PartnerSettings(**merged)
    except (json.JSONDecodeError, TypeError, ValueError):
        save_settings(defaults)
        return defaults


def save_settings(settings: PartnerSettings) -> PartnerSettings:
    """Persist settings cleanly to settings.json."""
    path = get_settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(asdict(settings), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return settings


def mask_api_key(key: str) -> str:
    if not key:
        return ""
    if len(key) <= 8:
        return "****"
    return f"{key[:3]}****{key[-4:]}"
