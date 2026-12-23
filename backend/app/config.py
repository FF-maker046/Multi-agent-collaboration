from __future__ import annotations

import json
import os
import re
import shutil
import socket
import sys
import tomllib
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Literal


def is_frozen_app() -> bool:
    """判断当前是否运行在 PyInstaller 打包后的独立桌面应用中。"""
    return bool(getattr(sys, "frozen", False))


def get_bundle_root() -> Path:
    """解析只读资源根目录（打包态为 _MEIPASS，开发态为仓库根目录）。"""
    if is_frozen_app():
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
    return Path(__file__).resolve().parents[2]


def get_default_workdir() -> Path:
    """解析默认项目工作目录（打包态使用用户主目录，开发态使用仓库根目录）。"""
    if is_frozen_app():
        return Path.home()
    return Path(__file__).resolve().parents[2]


def get_web_dist_dir() -> Path:
    """解析前端静态产物目录。"""
    if is_frozen_app():
        cand = get_bundle_root() / "web_dist"
        if cand.exists():
            return cand
        return Path(sys.executable).resolve().parent / "web_dist"
    return Path(__file__).resolve().parents[2] / "web" / "dist"


REPO_ROOT = get_default_workdir()

APP_NAME = "多智能体自主协作开发平台"
APP_VERSION = "1.1.0"

BrainEngineType = Literal["agy", "codex", "claude", "deepseek", "openai", "mock"]
TaskEngineType = Literal["codex", "agy", "claude", "deepseek", "mock"]
CollabModeType = Literal["auto", "plan_first"]


def get_data_dir() -> Path:
    """解析运行时数据目录：环境变量 > 便携版同级 data/ > LOCALAPPDATA > 仓库 data/。"""
    override = os.environ.get("PARTNER_DATA_DIR", "").strip()
    if override:
        data_dir = Path(override)
    elif is_frozen_app():
        exe_dir = Path(sys.executable).resolve().parent
        if (exe_dir / "portable.flag").exists():
            data_dir = exe_dir / "data"
        else:
            local_base = Path(os.environ.get("LOCALAPPDATA") or str(Path.home()))
            data_dir = local_base / "MultiAgentCollab" / "data"
    else:
        data_dir = REPO_ROOT / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    (data_dir / "memory").mkdir(parents=True, exist_ok=True)
    return data_dir


def get_worktrees_dir() -> Path:
    """解析 Git Worktree 隔离工作区根目录并确保目录存在。"""
    wt_dir = get_data_dir() / "worktrees"
    wt_dir.mkdir(parents=True, exist_ok=True)
    return wt_dir


def _read_persisted_setting_str(key: str) -> str:
    """非递归直接读取 settings.json 中的字符串配置，供二进制探测使用。"""
    path = get_settings_path()
    if not path.exists():
        return ""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        val = raw.get(key)
        return str(val).strip() if isinstance(val, str) else ""
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return ""


def _resolve_custom_binary(raw_path: str) -> str | None:
    """解析用户手动指定的 CLI 路径（支持绝对路径、相对路径或 PATH 命令名）。"""
    candidate = (raw_path or "").strip().strip('"').strip("'")
    if not candidate:
        return None
    p = Path(candidate).expanduser()
    if p.exists() and p.is_file():
        return str(p.resolve())
    return shutil.which(candidate)


def _find_key_recursive(obj: object, target_key: str) -> str | None:
    if isinstance(obj, dict):
        val = obj.get(target_key)
        if isinstance(val, str) and val.strip():
            return val.strip()
        for child in obj.values():
            found = _find_key_recursive(child, target_key)
            if found:
                return found
    return None


def _read_codex_config_cli_path(config_path: Path | None = None) -> str | None:
    """从 CODEX_HOME/config.toml 或 ~/.codex/config.toml 读取配套的 CODEX_CLI_PATH。"""
    if config_path is None:
        codex_home = os.environ.get("CODEX_HOME", "").strip()
        base_dir = Path(codex_home) if codex_home else (Path.home() / ".codex")
        config_path = base_dir / "config.toml"
    if not config_path.exists() or not config_path.is_file():
        return None
    try:
        raw_text = config_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None

    candidate: str | None = None
    try:
        parsed = tomllib.loads(raw_text)
        candidate = _find_key_recursive(parsed, "CODEX_CLI_PATH")
    except (tomllib.TOMLDecodeError, ValueError):
        match = re.search(r'CODEX_CLI_PATH\s*=\s*[\'"]([^\'"]+)[\'"]', raw_text)
        if match:
            candidate = match.group(1).strip()

    if not candidate:
        return None
    cand_path = Path(candidate).expanduser()
    if cand_path.exists() and cand_path.is_file():
        return str(cand_path.resolve())
    return None


def _get_codex_home_dir() -> Path:
    codex_home = os.environ.get("CODEX_HOME", "").strip()
    return Path(codex_home) if codex_home else (Path.home() / ".codex")


def read_codex_config_defaults(config_path: Path | None = None) -> tuple[str, str]:
    """从 CODEX_HOME/config.toml 或 ~/.codex/config.toml 读取默认 (model, model_reasoning_effort)。"""
    target = config_path if config_path is not None else (_get_codex_home_dir() / "config.toml")
    if not target.exists() or not target.is_file():
        return "", ""
    try:
        parsed = tomllib.loads(target.read_text(encoding="utf-8", errors="replace"))
    except (OSError, tomllib.TOMLDecodeError, ValueError):
        return "", ""
    model = parsed.get("model")
    effort = parsed.get("model_reasoning_effort")
    return (
        model.strip() if isinstance(model, str) else "",
        effort.strip() if isinstance(effort, str) else "",
    )


def load_codex_models_cache(cache_path: Path | None = None) -> list[dict[str, object]]:
    """读取本机 Codex models_cache.json 中的正式可见模型与支持的思考强度。"""
    target = cache_path if cache_path is not None else (_get_codex_home_dir() / "models_cache.json")
    if not target.exists() or not target.is_file():
        return []
    try:
        raw = json.loads(target.read_text(encoding="utf-8", errors="replace"))
    except (OSError, json.JSONDecodeError, ValueError):
        return []
    items = raw.get("models") if isinstance(raw, dict) else raw
    if not isinstance(items, list):
        return []

    has_visibility = any(isinstance(m, dict) and "visibility" in m for m in items)
    result: list[dict[str, object]] = []
    for m in items:
        if not isinstance(m, dict):
            continue
        if has_visibility and m.get("visibility") != "list":
            continue
        slug = str(m.get("slug") or "").strip()
        if not slug:
            continue
        display_name = str(m.get("display_name") or slug).strip()
        default_effort = str(m.get("default_reasoning_level") or "").strip()
        efforts: list[str] = []
        raw_levels = m.get("supported_reasoning_levels")
        if isinstance(raw_levels, list):
            for lv in raw_levels:
                val = lv.get("effort") if isinstance(lv, dict) else lv
                if isinstance(val, str) and val.strip() and val.strip() not in efforts:
                    efforts.append(val.strip())
        result.append(
            {
                "slug": slug,
                "display_name": display_name,
                "default_reasoning_level": default_effort,
                "supported_reasoning_levels": efforts,
            }
        )
    return result


def find_codex_binary(custom_path: str | None = None) -> str | None:
    """Locate Codex CLI executable on Windows/POSIX."""
    custom = _resolve_custom_binary(
        custom_path if custom_path is not None else _read_persisted_setting_str("codex_path")
    )
    if custom:
        return custom
    config_cli = _read_codex_config_cli_path()
    if config_cli:
        return config_cli
    for name in ("codex.cmd", "codex.exe", "codex"):
        found = shutil.which(name)
        if found:
            return found
    appdata = os.environ.get("APPDATA", "")
    if appdata:
        npm_codex = Path(appdata) / "npm" / "codex.cmd"
        if npm_codex.exists():
            return str(npm_codex)
    userprofile = os.environ.get("USERPROFILE", "")
    if userprofile:
        local_codex = Path(userprofile) / ".local" / "bin" / "codex.exe"
        if local_codex.exists():
            return str(local_codex)
    return None


def find_agy_binary(custom_path: str | None = None) -> str | None:
    """Locate Antigravity CLI (agy) executable on Windows/POSIX."""
    custom = _resolve_custom_binary(
        custom_path if custom_path is not None else _read_persisted_setting_str("agy_path")
    )
    if custom:
        return custom
    for name in ("agy.exe", "agy.cmd", "agy"):
        found = shutil.which(name)
        if found:
            return found
    local_appdata = os.environ.get("LOCALAPPDATA", "")
    if local_appdata:
        default_agy = Path(local_appdata) / "agy" / "bin" / "agy.exe"
        if default_agy.exists():
            return str(default_agy)
    userprofile = os.environ.get("USERPROFILE", "")
    if userprofile:
        for rel in (
            Path(".local") / "bin" / "agy.exe",
            Path(".agy") / "bin" / "agy.exe",
        ):
            cand = Path(userprofile) / rel
            if cand.exists():
                return str(cand)
    return None


def find_claude_binary(custom_path: str | None = None) -> str | None:
    """Locate Claude Code CLI (claude) executable on Windows/POSIX."""
    custom = _resolve_custom_binary(
        custom_path if custom_path is not None else _read_persisted_setting_str("claude_path")
    )
    if custom:
        return custom
    for name in ("claude.cmd", "claude.exe", "claude"):
        found = shutil.which(name)
        if found:
            return found
    userprofile = os.environ.get("USERPROFILE", "")
    if userprofile:
        local_claude = Path(userprofile) / ".local" / "bin" / "claude.exe"
        if local_claude.exists():
            return str(local_claude)
    local_appdata = os.environ.get("LOCALAPPDATA", "")
    if local_appdata:
        prog_claude = Path(local_appdata) / "Programs" / "claude" / "claude.exe"
        if prog_claude.exists():
            return str(prog_claude)
    appdata = os.environ.get("APPDATA", "")
    if appdata:
        npm_claude = Path(appdata) / "npm" / "claude.cmd"
        if npm_claude.exists():
            return str(npm_claude)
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
    claude_model: str = ""
    codex_path: str = ""
    agy_path: str = ""
    claude_path: str = ""
    deepseek_base_url: str = "https://api.deepseek.com/v1"
    deepseek_api_key: str = ""
    deepseek_model: str = "deepseek-chat"
    openai_base_url: str = "https://api.openai.com/v1"
    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"
    auto_extract_memory: bool = True
    default_task_engine: TaskEngineType = "codex"
    default_workdir: str = str(get_default_workdir())
    require_task_approval: bool = True
    default_collab_mode: CollabModeType = "auto"
    worktree_auto_cleanup: bool = True
    max_concurrent_agents: int = 3
    default_verify_command: str = ""
    webhook_url: str = ""
    webhook_enabled: bool = False
    user_avatar: str = ""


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
        default_workdir=str(get_default_workdir()),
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
        workdir_val = str(merged.get("default_workdir") or "").strip()
        if not workdir_val or not Path(workdir_val).exists():
            merged["default_workdir"] = str(get_default_workdir())
        if merged.get("default_collab_mode") not in ("auto", "plan_first"):
            merged["default_collab_mode"] = "auto"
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
