"""多智能体自主协作开发平台 Windows 原生桌面启动器。

支持两种运行方式：
1. 正常桌面模式：后台线程启动内置 FastAPI/Uvicorn 服务，前台用 Edge WebView2（pywebview）打开原生窗口；
   内置单实例检测（Windows Mutex + /api/health 探针），重复双击时直接复用已有实例；
   若系统缺失 WebView2 运行时则自动回退至默认浏览器。
2. 冒烟自检模式（--smoke-test）：验证内置服务可成功启动并响应核心接口后自动优雅退出。
"""

from __future__ import annotations

import ctypes
import json
import logging
import multiprocessing
import os
import socket
import sys
import threading
import time
import urllib.parse
import urllib.request
import webbrowser
from pathlib import Path

_MUTEX_NAME = "Local\\MultiAgentCollabDesktop_v1"
_MUTEX_HANDLE: object | None = None
_ERROR_ALREADY_EXISTS = 183


def _ensure_backend_on_path() -> None:
    if getattr(sys, "frozen", False):
        return
    repo_root = Path(__file__).resolve().parents[1]
    backend_dir = repo_root / "backend"
    if str(backend_dir) not in sys.path:
        sys.path.insert(0, str(backend_dir))


def _pick_port(preferred: int = 8765) -> int:
    if preferred > 0:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", preferred))
                return int(s.getsockname()[1])
            except OSError:
                pass
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _probe_existing_instance(port: int) -> bool:
    """探测指定本地端口是否已运行本平台后端实例。"""
    if port <= 0 or port > 65535:
        return False
    url = f"http://127.0.0.1:{port}/api/health"
    try:
        with urllib.request.urlopen(url, timeout=0.8) as resp:
            if resp.status != 200:
                return False
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
            return (
                isinstance(data, dict)
                and data.get("status") == "ok"
                and data.get("app") == "multi-agent-collab"
            )
    except Exception:
        return False


def _find_existing_instance_url(instance_file: Path) -> str | None:
    """优先从 instance.url 文件探测已运行实例，再回退探测默认 8765 端口。"""
    candidates: list[int] = []
    if instance_file.exists():
        try:
            raw_url = instance_file.read_text(encoding="utf-8").strip()
            parsed = urllib.parse.urlparse(raw_url)
            if parsed.port:
                candidates.append(int(parsed.port))
        except Exception:
            pass
    if 8765 not in candidates:
        candidates.append(8765)
    for port in candidates:
        if _probe_existing_instance(port):
            return f"http://127.0.0.1:{port}"
    return None


def _acquire_windows_mutex() -> tuple[object | None, bool]:
    """在 Windows 下创建命名互斥量以检测是否已有主实例在运行。"""
    if os.name != "nt":
        return None, False
    try:
        kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
        handle = kernel32.CreateMutexW(None, False, _MUTEX_NAME)
        if not handle:
            return None, False
        already_exists = kernel32.GetLastError() == _ERROR_ALREADY_EXISTS
        return handle, already_exists
    except Exception:
        return None, False


def _wait_for_server(port: int, timeout: float = 25.0) -> bool:
    deadline = time.monotonic() + timeout
    url = f"http://127.0.0.1:{port}/api/health"
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=1.5) as resp:
                if resp.status == 200:
                    return True
        except Exception:
            time.sleep(0.15)
    return False


def _setup_logging() -> Path:
    from app.config import get_data_dir

    log_path = get_data_dir() / "desktop.log"
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        handlers=[logging.FileHandler(log_path, encoding="utf-8")],
        force=True,
    )
    return log_path


def _open_ui_window(app_url: str, title: str, server_thread: threading.Thread | None) -> int:
    try:
        import webview

        webview.create_window(
            title=title,
            url=app_url,
            width=1360,
            height=860,
            min_size=(960, 640),
            text_select=True,
        )
        webview.start(gui="edgechromium")
        return 0
    except Exception as exc:
        logging.warning("Edge WebView2 unavailable (%s), falling back to system browser", exc)
        webbrowser.open(app_url)
        if server_thread is not None:
            while server_thread.is_alive():
                time.sleep(0.5)
        return 0


def _run_smoke_test(port: int) -> int:
    from app.config import APP_VERSION

    checks = [
        "/api/health", "/", "/api/system/status", "/api/workflows",
        "/api/workflows/wf_builtin_feature/preview?use_members=false",
        "/api/collab/runs?include_open=true", "/api/tasks?include_open=true",
    ]
    for route in checks:
        url = f"http://127.0.0.1:{port}{route}"
        with urllib.request.urlopen(url, timeout=5.0) as resp:
            if resp.status != 200:
                logging.error("Smoke test failed for %s: HTTP %s", route, resp.status)
                return 1
            body = resp.read()
            if not body:
                logging.error("Smoke test failed for %s: empty body", route)
                return 1
            if route == "/" and f" V{APP_VERSION}</title>" not in body.decode("utf-8"):
                logging.error("Packaged frontend does not match V%s", APP_VERSION)
                return 1
            if route == "/api/health" and json.loads(body).get("version") != APP_VERSION:
                logging.error("Backend health check does not match V%s", APP_VERSION)
                return 1
            if "/preview?" in route:
                preview = json.loads(body)
                if not preview["steps"] or len(preview["assignments"]) != len(preview["steps"]):
                    logging.error("Workflow preview has incomplete assignments")
                    return 1
            logging.info("Smoke check OK: %s (%d bytes)", route, len(body))
    logging.info("SMOKE_TEST_OK")
    try:
        if sys.stdout is not None:
            sys.stdout.write("SMOKE_TEST_OK\n")
            sys.stdout.flush()
    except Exception:
        pass
    return 0


def main() -> int:
    global _MUTEX_HANDLE
    multiprocessing.freeze_support()
    _ensure_backend_on_path()

    import uvicorn
    from app.config import APP_NAME, APP_VERSION, get_data_dir
    from app.main import app

    _setup_logging()
    smoke_mode = "--smoke-test" in sys.argv
    window_title = f"{APP_NAME} V{APP_VERSION}"
    instance_file = get_data_dir() / "instance.url"

    if not smoke_mode:
        handle, already_exists = _acquire_windows_mutex()
        _MUTEX_HANDLE = handle
        existing_url = _find_existing_instance_url(instance_file)
        if existing_url:
            logging.info("Detected running instance at %s (mutex_exists=%s), reusing UI", existing_url, already_exists)
            return _open_ui_window(existing_url, window_title, server_thread=None)
        if already_exists:
            # 互斥量已存在但探针暂未响应，短暂等待后重试一次
            time.sleep(0.8)
            existing_url = _find_existing_instance_url(instance_file)
            if existing_url:
                logging.info("Reusing instance at %s after short wait", existing_url)
                return _open_ui_window(existing_url, window_title, server_thread=None)

    port = _pick_port(8765 if not smoke_mode else 0)
    os.environ["PARTNER_PORT"] = str(port)
    logging.info("Starting %s V%s on port %d (smoke=%s)", APP_NAME, APP_VERSION, port, smoke_mode)

    # log_config=None 避免 console=False 无终端模式下 Uvicorn 调用 isatty() 崩溃
    config = uvicorn.Config(
        app,
        host="127.0.0.1" if smoke_mode else "0.0.0.0",
        port=port,
        log_config=None,
        access_log=False,
    )
    server = uvicorn.Server(config)
    server_thread = threading.Thread(target=server.run, daemon=True)
    server_thread.start()

    if not _wait_for_server(port):
        logging.error("Backend server failed to start within timeout on port %d", port)
        server.should_exit = True
        return 1

    app_url = f"http://127.0.0.1:{port}"
    wrote_instance = False
    if not smoke_mode:
        try:
            instance_file.write_text(app_url, encoding="utf-8")
            wrote_instance = True
        except Exception as exc:
            logging.warning("Failed to write instance.url: %s", exc)

    try:
        if smoke_mode:
            return _run_smoke_test(port)
        return _open_ui_window(app_url, window_title, server_thread=server_thread)
    finally:
        if wrote_instance:
            try:
                instance_file.unlink(missing_ok=True)
            except Exception:
                pass
        server.should_exit = True
        server_thread.join(timeout=3.0)
        logging.info("Application exited cleanly.")


if __name__ == "__main__":
    raise SystemExit(main())
