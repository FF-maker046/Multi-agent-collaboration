"""Agent 好友目录与自定义 Agent 持久化管理服务。

统一汇总：
- 5 位内置真实编程 Agent（Codex / Antigravity / DeepSeek Harness / Claude Code / Mock 演练）
- 用户自主添加的自定义 Agent（OpenAI 兼容 API / 本地 CLI 命令 / 内置引擎分身）
并提供 1v1 直连与 @ 点名引擎解析能力。
"""

from __future__ import annotations

import asyncio
import os
import shutil
import sqlite3
import subprocess
import time
import uuid
from datetime import datetime

from app.config import (
    PartnerSettings,
    find_agy_binary,
    find_claude_binary,
    find_codex_binary,
    load_codex_models_cache,
    load_settings,
    mask_api_key,
    read_codex_config_defaults,
)
from app.db import db_session
from app.engines.agy_engine import list_agy_models
from app.engines.base import BrainEngine
from app.engines.custom_cli_engine import CustomCliBrainEngine, resolve_cli_executable
from app.engines.openai_engine import OpenAICompatBrainEngine
from app.engines.registry import create_brain_engine_by_name, detect_all_binaries
from app.schemas import (
    AgentCatalogItem,
    AgentInstallResponse,
    AgentOpenLoginResponse,
    ConversationMemberItem,
    CustomAgentCreateRequest,
    CustomAgentUpdateRequest,
    EngineModelCatalog,
    ModelCatalogResponse,
    ModelOptionItem,
    TaskEngineName,
)

EFFORT_ORDER = ["none", "minimal", "low", "medium", "high", "xhigh", "max", "ultra", "persistent"]

_MODEL_CATALOG_TTL_SEC = 120.0
_MODEL_CATALOG_CACHE: tuple[float, ModelCatalogResponse] | None = None


def invalidate_model_catalog_cache() -> None:
    """清空模型目录内存缓存，在安装 CLI、修改路径/设置或增删自定义 Agent 后调用。"""
    global _MODEL_CATALOG_CACHE
    _MODEL_CATALOG_CACHE = None


def _group_agy_models(raw_models: list[str]) -> list[ModelOptionItem]:
    """将 agy 平铺的模型 ID 按「基础模型 + 思考强度」自动归组。"""
    order: list[str] = []
    groups: dict[str, dict[str, str]] = {}
    plain_models: set[str] = set()
    seen: set[str] = set()

    for raw in raw_models:
        name = (raw or "").strip()
        if not name or name in seen:
            continue
        seen.add(name)
        matched_effort = ""
        base_name = name
        for ef in EFFORT_ORDER:
            suffix = f"-{ef}"
            if name.endswith(suffix) and len(name) > len(suffix):
                matched_effort = ef
                base_name = name[: -len(suffix)]
                break
        if matched_effort:
            if base_name not in groups:
                groups[base_name] = {}
                order.append(base_name)
            groups[base_name][matched_effort] = name
        else:
            if name not in plain_models:
                plain_models.add(name)
                if name not in groups:
                    order.append(name)

    items: list[ModelOptionItem] = []
    for base in order:
        effort_map = groups.get(base)
        if effort_map:
            sorted_efforts = [ef for ef in EFFORT_ORDER if ef in effort_map]
            default_ef = "medium" if "medium" in effort_map else ("high" if "high" in effort_map else sorted_efforts[0])
            items.append(
                ModelOptionItem(
                    id=base,
                    label=base,
                    efforts=sorted_efforts,
                    default_effort=default_ef,
                    effort_mode="suffix",
                    effort_map=effort_map,
                )
            )
        else:
            items.append(ModelOptionItem(id=base, label=base, effort_mode="none"))
    return items


async def get_model_catalog(force_refresh: bool = False) -> ModelCatalogResponse:
    """聚合本机各引擎真实可用的「基础模型 + 思考强度」目录（带 120s 内存 TTL 缓存）。"""
    global _MODEL_CATALOG_CACHE
    now = time.monotonic()
    if (
        not force_refresh
        and _MODEL_CATALOG_CACHE is not None
        and (now - _MODEL_CATALOG_CACHE[0]) < _MODEL_CATALOG_TTL_SEC
    ):
        return _MODEL_CATALOG_CACHE[1].model_copy(deep=True)

    settings = load_settings()
    codex_def_model, codex_def_effort = read_codex_config_defaults()
    cached_codex = load_codex_models_cache()

    if cached_codex:
        codex_models = [
            ModelOptionItem(
                id=str(m["slug"]),
                label=str(m["display_name"]),
                efforts=list(m["supported_reasoning_levels"]),  # type: ignore[arg-type]
                default_effort=str(m["default_reasoning_level"]),
                effort_mode="param",
            )
            for m in cached_codex
        ]
    else:
        codex_models = [
            ModelOptionItem(
                id=slug,
                label=slug,
                efforts=["low", "medium", "high", "xhigh"],
                default_effort="medium",
                effort_mode="param",
            )
            for slug in ("gpt-5.4", "gpt-5.3-codex", "gpt-5.2-codex", "o3")
        ]

    if find_agy_binary():
        raw_agy = await list_agy_models()
        agy_models = _group_agy_models(raw_agy) if raw_agy else []
    else:
        agy_models = []
    if not agy_models:
        agy_models = [
            ModelOptionItem(id="gemini-2.5-pro", label="gemini-2.5-pro", effort_mode="none"),
            ModelOptionItem(id="gemini-2.5-flash", label="gemini-2.5-flash", effort_mode="none"),
            ModelOptionItem(id="claude-sonnet-4-5", label="claude-sonnet-4-5", effort_mode="none"),
        ]

    engines: dict[str, EngineModelCatalog] = {
        "codex": EngineModelCatalog(
            engine="codex",
            default_model=settings.codex_model or codex_def_model,
            default_effort=codex_def_effort,
            models=codex_models,
        ),
        "agy": EngineModelCatalog(
            engine="agy",
            default_model=settings.agy_model,
            default_effort="",
            models=agy_models,
        ),
        "deepseek": EngineModelCatalog(
            engine="deepseek",
            default_model=settings.deepseek_model or "deepseek-chat",
            models=[
                ModelOptionItem(id="deepseek-chat", label="deepseek-chat", effort_mode="none"),
                ModelOptionItem(id="deepseek-reasoner", label="deepseek-reasoner", effort_mode="none"),
            ],
        ),
        "claude": EngineModelCatalog(
            engine="claude",
            default_model=settings.claude_model,
            models=[
                ModelOptionItem(id="claude-sonnet-4-5", label="claude-sonnet-4-5", effort_mode="none"),
                ModelOptionItem(id="claude-opus-4-1", label="claude-opus-4-1", effort_mode="none"),
                ModelOptionItem(id="claude-3-7-sonnet", label="claude-3-7-sonnet", effort_mode="none"),
            ],
        ),
        "openai": EngineModelCatalog(
            engine="openai",
            default_model=settings.openai_model or "gpt-4o-mini",
            models=[
                ModelOptionItem(id="gpt-4.1", label="gpt-4.1", effort_mode="none"),
                ModelOptionItem(id="gpt-4o-mini", label="gpt-4o-mini", effort_mode="none"),
                ModelOptionItem(id="o3-mini", label="o3-mini", effort_mode="none"),
            ],
        ),
    }
    result = ModelCatalogResponse(engines=engines)
    _MODEL_CATALOG_CACHE = (time.monotonic(), result.model_copy(deep=True))
    return result


def _cli_install_spec(agent_id: str) -> tuple[str, list[str], str] | None:
    """返回内置 CLI 的严格白名单安装命令：(display_cmd, argv, login_cmd)。"""
    is_win = os.name == "nt"
    if agent_id == "agy":
        if is_win:
            cmd = "irm https://antigravity.google/cli/install.ps1 | iex"
            argv = [
                "powershell",
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-Command",
                cmd,
            ]
        else:
            cmd = "curl -fsSL https://antigravity.google/cli/install.sh | sh"
            argv = ["sh", "-c", cmd]
        return cmd, argv, "agy"

    if agent_id == "claude":
        if is_win:
            cmd = "irm https://claude.ai/install.ps1 | iex"
            argv = [
                "powershell",
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-Command",
                cmd,
            ]
        else:
            cmd = "curl -fsSL https://claude.ai/install.sh | sh"
            argv = ["sh", "-c", cmd]
        return cmd, argv, "claude"

    if agent_id == "codex":
        cmd = "npm install -g @openai/codex"
        if is_win:
            npm_bin = shutil.which("npm.cmd") or shutil.which("npm") or "npm.cmd"
            argv = [npm_bin, "install", "-g", "@openai/codex"]
        else:
            argv = ["npm", "install", "-g", "@openai/codex"]
        return cmd, argv, "codex login"

    return None


def _now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _row_to_custom_item(row: sqlite3.Row) -> AgentCatalogItem:
    provider = row["provider"]
    base_url = row["base_url"] or ""
    api_key = row["api_key"] or ""
    model = row["model"] or ""
    cli_command = row["cli_command"] or ""
    base_engine = row["base_engine"] or "mock"

    available = False
    status_label = "未就绪"
    version_text = model or None
    mapped_engine: TaskEngineName = "custom"

    if provider == "openai_compat":
        mapped_engine = "openai"
        available = bool(base_url.strip())
        status_label = "已配置 API" if available else "待填 URL"
        version_text = model or "custom-model"
    elif provider == "cli":
        mapped_engine = "custom"
        found = resolve_cli_executable(cli_command)
        available = found is not None
        status_label = "CLI 就绪" if available else "未找到命令"
        version_text = cli_command or None
    else:
        # builtin 复用内置引擎 + 自定义人设
        mapped_engine = base_engine if base_engine in ("codex", "agy", "claude", "deepseek", "mock") else "mock"  # type: ignore[assignment]
        available = True
        status_label = f"基于 {mapped_engine}"
        version_text = model or mapped_engine

    return AgentCatalogItem(
        id=row["id"],
        name=row["name"],
        engine=mapped_engine,
        role=row["id"],
        default_sandbox=row["default_sandbox"],
        description=row["description"] or "用户自定义 Agent",
        available=available,
        status_label=status_label,
        version=version_text,
        is_custom=True,
        provider=provider,
        icon=row["icon"] or "bot",
        base_engine=base_engine,
        base_url=base_url,
        api_key_configured=bool(api_key),
        api_key_masked=mask_api_key(api_key),
        model=model,
        cli_command=cli_command,
        cli_args_template=row["cli_args_template"] or "{prompt}",
        system_prompt=row["system_prompt"] or "",
    )


def list_builtin_agents() -> list[AgentCatalogItem]:
    codex_status, agy_status, claude_status = detect_all_binaries()
    settings = load_settings()
    has_ds_key = bool(settings.deepseek_api_key.strip())
    codex_spec = _cli_install_spec("codex")
    agy_spec = _cli_install_spec("agy")
    claude_spec = _cli_install_spec("claude")
    return [
        AgentCatalogItem(
            id="codex",
            name="Codex",
            engine="codex",
            role="codex",
            default_sandbox="workspace-write",
            description="OpenAI Codex CLI，擅长代码实现与本地命令执行",
            available=codex_status.installed,
            status_label="已就绪" if codex_status.installed else "未安装 CLI",
            version=codex_status.version,
            is_custom=False,
            provider="builtin",
            icon="codex",
            setup_kind="cli",
            binary_path=codex_status.path,
            custom_binary_path=settings.codex_path,
            install_command=codex_spec[0] if codex_spec else "",
            login_command=codex_spec[2] if codex_spec else "",
            supports_install=True,
        ),
        AgentCatalogItem(
            id="agy",
            name="Antigravity",
            engine="agy",
            role="agy",
            default_sandbox="workspace-write",
            description="Antigravity CLI（agy），复用账号内 Gemini / Claude 额度",
            available=agy_status.installed,
            status_label="已就绪" if agy_status.installed else "未安装 CLI",
            version=agy_status.version,
            is_custom=False,
            provider="builtin",
            icon="agy",
            setup_kind="cli",
            binary_path=agy_status.path,
            custom_binary_path=settings.agy_path,
            install_command=agy_spec[0] if agy_spec else "",
            login_command=agy_spec[2] if agy_spec else "",
            supports_install=True,
        ),
        AgentCatalogItem(
            id="deepseek",
            name="DeepSeek Harness",
            engine="deepseek",
            role="deepseek",
            default_sandbox="read-only",
            description="DeepSeek 推理与工作区分析 Harness（独立 API 配置）",
            available=has_ds_key,
            status_label="已配置" if has_ds_key else "待填 Key",
            version=settings.deepseek_model or "deepseek-chat",
            is_custom=False,
            provider="builtin",
            icon="deepseek",
            base_url=settings.deepseek_base_url,
            api_key_configured=has_ds_key,
            api_key_masked=mask_api_key(settings.deepseek_api_key),
            model=settings.deepseek_model,
            setup_kind="api",
        ),
        AgentCatalogItem(
            id="claude",
            name="Claude Code",
            engine="claude",
            role="claude",
            default_sandbox="workspace-write",
            description="Anthropic Claude Code CLI，擅长复杂重构与代码审查",
            available=claude_status.installed,
            status_label="已就绪" if claude_status.installed else "未安装 CLI",
            version=claude_status.version,
            is_custom=False,
            provider="builtin",
            icon="claude",
            setup_kind="cli",
            binary_path=claude_status.path,
            custom_binary_path=settings.claude_path,
            install_command=claude_spec[0] if claude_spec else "",
            login_command=claude_spec[2] if claude_spec else "",
            supports_install=True,
        ),
        AgentCatalogItem(
            id="mock",
            name="Mock 演练",
            engine="mock",
            role="mock",
            default_sandbox="workspace-write",
            description="离线零额度沙箱演练，可测试隔离分支与合并流程",
            available=True,
            status_label="离线可用",
            version="local",
            is_custom=False,
            provider="builtin",
            icon="mock",
            setup_kind="none",
        ),
    ]


async def install_builtin_agent(agent_id: str, timeout_sec: int = 180) -> AgentInstallResponse:
    """按固定白名单命令执行内置 CLI 一键安装，并立即重新探测可用状态。"""
    spec = _cli_install_spec(agent_id)
    if spec is None:
        raise ValueError("仅支持安装内置 CLI Agent（codex / agy / claude）")

    display_cmd, argv, _ = spec
    output_text = ""
    exit_code = -1

    try:
        proc = await asyncio.create_subprocess_exec(
            *argv,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        try:
            stdout_bytes, _ = await asyncio.wait_for(proc.communicate(), timeout=timeout_sec)
            exit_code = proc.returncode if proc.returncode is not None else -1
            output_text = stdout_bytes.decode("utf-8", errors="replace").strip()
        except asyncio.TimeoutError:
            try:
                proc.kill()
            except ProcessLookupError:
                pass
            output_text = (
                f"安装超时（>{timeout_sec}s）。请检查网络连接或终端代理后重试，"
                "或复制命令到系统终端手动执行。"
            )
            exit_code = -1
    except FileNotFoundError as exc:
        output_text = f"未找到安装所需工具：{exc}"
        exit_code = -1
    except Exception as exc:
        output_text = f"执行安装命令失败：{exc}"
        exit_code = -1

    if len(output_text) > 6000:
        output_text = "...(已截断前部输出)\n" + output_text[-6000:]

    invalidate_model_catalog_cache()
    refreshed_list = list_builtin_agents()
    refreshed = next((a for a in refreshed_list if a.id == agent_id), refreshed_list[0])
    success = exit_code == 0 and refreshed.available

    if exit_code == 0 and not refreshed.available:
        tip = "安装命令已返回 0，若尚未识别请点重新检测或手动指定路径。"
        output_text = f"{output_text}\n\n{tip}".strip()
    elif not output_text:
        output_text = "安装完成。" if success else "未获取到安装输出，请检查网络或代理设置。"

    return AgentInstallResponse(
        agent_id=agent_id,
        success=success,
        command=display_cmd,
        exit_code=exit_code,
        output=output_text,
        agent=refreshed,
    )


def open_agent_login_terminal(agent_id: str) -> AgentOpenLoginResponse:
    """在本地拉起独立终端窗口运行对应 CLI 的登录流程。"""
    spec = _cli_install_spec(agent_id)
    if spec is None:
        raise ValueError("仅支持内置 CLI Agent（codex / agy / claude）打开登录终端")

    _, _, login_cmd = spec
    finder_map = {
        "codex": find_codex_binary,
        "agy": find_agy_binary,
        "claude": find_claude_binary,
    }
    binary_path = finder_map[agent_id]()
    if not binary_path:
        raise RuntimeError("请先安装或指定该 CLI 的路径")

    if os.name == "nt":
        escaped_path = binary_path.replace("'", "''")
        ps_cmd = f"& '{escaped_path}' login" if agent_id == "codex" else f"& '{escaped_path}'"
        subprocess.Popen(
            ["powershell", "-NoExit", "-Command", ps_cmd],
            creationflags=subprocess.CREATE_NEW_CONSOLE,
        )
        return AgentOpenLoginResponse(
            agent_id=agent_id,
            launched=True,
            command=login_cmd,
            message=f"已打开新的 PowerShell 窗口并执行 {login_cmd}，请按提示完成登录。",
        )

    return AgentOpenLoginResponse(
        agent_id=agent_id,
        launched=False,
        command=login_cmd,
        message=f"当前系统暂不支持自动拉起新终端，请在终端手动运行：{login_cmd}",
    )


def list_custom_agents() -> list[AgentCatalogItem]:
    with db_session() as conn:
        rows = conn.execute(
            "SELECT * FROM custom_agents ORDER BY created_at ASC"
        ).fetchall()
    return [_row_to_custom_item(r) for r in rows]


def list_all_agents() -> list[AgentCatalogItem]:
    return list_builtin_agents() + list_custom_agents()


def _get_custom_agent_row(agent_id: str) -> sqlite3.Row | None:
    with db_session() as conn:
        return conn.execute(
            "SELECT * FROM custom_agents WHERE id = ?",
            (agent_id,),
        ).fetchone()


def get_custom_agent(agent_id: str) -> AgentCatalogItem | None:
    row = _get_custom_agent_row(agent_id)
    return _row_to_custom_item(row) if row else None


def create_custom_agent(req: CustomAgentCreateRequest) -> AgentCatalogItem:
    agent_id = f"cag_{uuid.uuid4().hex[:8]}"
    now = _now_iso()
    with db_session() as conn:
        conn.execute(
            """
            INSERT INTO custom_agents (
                id, name, provider, base_engine, base_url, api_key, model,
                cli_command, cli_args_template, icon, default_sandbox,
                description, system_prompt, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                agent_id,
                req.name.strip(),
                req.provider,
                req.base_engine.strip() or "mock",
                req.base_url.strip(),
                req.api_key.strip(),
                req.model.strip(),
                req.cli_command.strip(),
                req.cli_args_template.strip() or "{prompt}",
                req.icon.strip() or "bot",
                req.default_sandbox,
                req.description.strip(),
                req.system_prompt.strip(),
                now,
                now,
            ),
        )
        row = conn.execute("SELECT * FROM custom_agents WHERE id = ?", (agent_id,)).fetchone()
    assert row is not None
    invalidate_model_catalog_cache()
    return _row_to_custom_item(row)


def update_custom_agent(agent_id: str, req: CustomAgentUpdateRequest) -> AgentCatalogItem:
    existing = _get_custom_agent_row(agent_id)
    if not existing:
        raise KeyError("自定义 Agent 不存在")

    data = dict(existing)
    for field in (
        "name",
        "provider",
        "base_engine",
        "base_url",
        "model",
        "cli_command",
        "cli_args_template",
        "icon",
        "default_sandbox",
        "description",
        "system_prompt",
    ):
        val = getattr(req, field)
        if val is not None:
            data[field] = val.strip() if isinstance(val, str) else val

    if req.clear_api_key:
        data["api_key"] = ""
    elif req.api_key is not None and req.api_key.strip():
        data["api_key"] = req.api_key.strip()

    now = _now_iso()
    with db_session() as conn:
        conn.execute(
            """
            UPDATE custom_agents
            SET name=?, provider=?, base_engine=?, base_url=?, api_key=?, model=?,
                cli_command=?, cli_args_template=?, icon=?, default_sandbox=?,
                description=?, system_prompt=?, updated_at=?
            WHERE id=?
            """,
            (
                data["name"],
                data["provider"],
                data["base_engine"],
                data["base_url"],
                data["api_key"],
                data["model"],
                data["cli_command"],
                data["cli_args_template"],
                data["icon"],
                data["default_sandbox"],
                data["description"],
                data["system_prompt"],
                now,
                agent_id,
            ),
        )
        row = conn.execute("SELECT * FROM custom_agents WHERE id = ?", (agent_id,)).fetchone()
    assert row is not None
    invalidate_model_catalog_cache()
    return _row_to_custom_item(row)


def delete_custom_agent(agent_id: str) -> bool:
    with db_session() as conn:
        cur = conn.execute("DELETE FROM custom_agents WHERE id = ?", (agent_id,))
        deleted = cur.rowcount > 0
    if deleted:
        invalidate_model_catalog_cache()
    return deleted


def _match_custom_agent_id(member: ConversationMemberItem) -> str | None:
    if member.role.startswith("cag_"):
        return member.role
    if member.agent_key.startswith("cag_"):
        parts = member.agent_key.split("_")
        if len(parts) >= 2:
            return f"{parts[0]}_{parts[1]}"
    return None


def resolve_member_brain(
    member: ConversationMemberItem,
    settings: PartnerSettings,
) -> tuple[BrainEngine, str, str] | None:
    """根据群成员配置解析直连大脑，返回 (engine, model, extra_system_prompt)。"""
    custom_id = _match_custom_agent_id(member)
    if custom_id:
        row = _get_custom_agent_row(custom_id)
        if row is not None:
            provider = row["provider"]
            sys_prompt = (row["system_prompt"] or "").strip()
            if provider == "openai_compat":
                engine: BrainEngine = OpenAICompatBrainEngine(
                    base_url=row["base_url"] or "",
                    api_key=row["api_key"] or "",
                    default_model=row["model"] or "gpt-4o-mini",
                )
                return engine, member.model or row["model"] or "gpt-4o-mini", sys_prompt
            if provider == "cli":
                cli_engine: BrainEngine = CustomCliBrainEngine(
                    command=row["cli_command"] or "",
                    args_template=row["cli_args_template"] or "{prompt}",
                    label=row["name"],
                )
                return cli_engine, row["cli_command"] or "cli", sys_prompt
            base_eng = row["base_engine"] or "mock"
            eng, mdl = create_brain_engine_by_name(
                base_eng,
                settings,
                model_override=member.model or row["model"] or "",
            )
            return eng, mdl, sys_prompt

    if member.engine != "default":
        eng, mdl = create_brain_engine_by_name(
            member.engine,
            settings,
            model_override=member.model,
        )
        return eng, mdl, (member.system_prompt or "").strip()
    return None
