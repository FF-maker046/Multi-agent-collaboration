# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path
from PyInstaller.utils.hooks import collect_all, collect_submodules

REPO_ROOT = Path(SPECPATH).resolve().parent
BACKEND_DIR = REPO_ROOT / "backend"
WEB_DIST_DIR = REPO_ROOT / "web" / "dist"
ICON_PATH = REPO_ROOT / "desktop" / "app.ico"

if not WEB_DIST_DIR.exists():
    raise RuntimeError(f"前端构建产物不存在: {WEB_DIST_DIR}，请先运行 npm run build")

webview_datas, webview_binaries, webview_hidden = collect_all("webview")

datas = [
    (str(WEB_DIST_DIR), "web_dist"),
    (str(ICON_PATH), "."),
    *webview_datas,
]

hiddenimports = [
    *webview_hidden,
    *collect_submodules("app"),
    *collect_submodules("uvicorn"),
    *collect_submodules("fastapi"),
    *collect_submodules("starlette"),
    "pydantic",
    "httpx",
    "anyio",
    "anyio._backends._asyncio",
    "websockets",
    "multipart",
    "tomllib",
    "sqlite3",
]

a = Analysis(
    [str(REPO_ROOT / "desktop" / "launcher.py")],
    pathex=[str(REPO_ROOT), str(BACKEND_DIR)],
    binaries=webview_binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "numpy", "pandas", "scipy", "pytest"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="MultiAgentCollab",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    icon=str(ICON_PATH),
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="MultiAgentCollab",
)
