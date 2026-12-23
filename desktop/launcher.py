"""多智能体自主协作开发平台 Windows 原生桌面启动器。

支持两种运行方式：
1. 正常桌面模式：后台线程启动内置 FastAPI/Uvicorn 服务，前台用 Edge WebView2（pywebview）打开原生窗口；
   若系统缺失 WebView2 运行时则自动回退至默认浏览器。
2. 冒烟自检模式（--smoke-test）：验证内置服务可成功启动并响应核心接口后自动优雅退出。
"""

from __future__ import annotations

import logging
import multiprocessing
import os
import socket
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path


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


def _run_smoke_test(port: int) -> int:
    checks = ["/api/health", "/", "/api/system/status", "/api/workflows"]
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
    multiprocessing.freeze_support()
    _ensure_backend_on_path()

    import uvicorn
    from app.config import APP_NAME, APP_VERSION
    from app.main import app

    _setup_logging()
    smoke_mode = "--smoke-test" in sys.argv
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

    try:
        if smoke_mode:
            return _run_smoke_test(port)

        app_url = f"http://127.0.0.1:{port}"
        try:
            import webview

            webview.create_window(
                title=f"{APP_NAME} V{APP_VERSION}",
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
            while server_thread.is_alive():
                time.sleep(0.5)
            return 0
    finally:
        server.should_exit = True
        server_thread.join(timeout=3.0)
        logging.info("Application exited cleanly.")


if __name__ == "__main__":
    raise SystemExit(main())
