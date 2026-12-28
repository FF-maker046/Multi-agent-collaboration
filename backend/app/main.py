from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.config import APP_NAME, APP_VERSION, get_web_dist_dir, load_settings
from app.db import init_db
from app.routers import chat, collab, memory, system, tasks, workflows
from app.services import memory_service, persona_service, workflow_service

WEB_DIST_DIR = get_web_dist_dir()


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    load_settings()
    persona_service.load_persona()
    memory_service.sync_markdown()
    workflow_service.ensure_builtin_workflows()
    yield


def create_app() -> FastAPI:
    app = FastAPI(
        title=APP_NAME,
        description=f"基于白盒记忆与 Git Worktree 隔离分支的多智能体自主协作开发平台（V{APP_VERSION}）。",
        version=APP_VERSION,
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(system.router)
    app.include_router(chat.router)
    app.include_router(memory.router)
    app.include_router(tasks.router)
    app.include_router(collab.router)
    app.include_router(workflows.router)

    @app.get("/api/health")
    async def health() -> dict[str, str]:
        return {"status": "ok", "app": "multi-agent-collab", "version": APP_VERSION}

    if WEB_DIST_DIR.exists() and (WEB_DIST_DIR / "index.html").exists():
        assets_dir = WEB_DIST_DIR / "assets"
        if assets_dir.exists():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

        @app.get("/{full_path:path}")
        async def spa_fallback(full_path: str):
            if full_path.startswith(("api/", "ws/")):
                raise HTTPException(status_code=404, detail="Not Found")
            candidate = (WEB_DIST_DIR / full_path).resolve()
            try:
                candidate.relative_to(WEB_DIST_DIR.resolve())
            except ValueError as exc:
                raise HTTPException(status_code=403, detail="Forbidden") from exc
            if full_path and candidate.is_file():
                return FileResponse(str(candidate))
            return FileResponse(str(WEB_DIST_DIR / "index.html"))

    return app


app = create_app()
