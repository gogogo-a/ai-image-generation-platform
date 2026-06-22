from __future__ import annotations

import asyncio
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .controllers import admin_controller, auth_controller, config_controller, image_controller, title_controller
from .database import connect, init_db, now_iso
from .services.image_retention import retention_loop
from .storage import ensure_storage


app = FastAPI(title="产品图优化后台", version="2.0.0")
BACKEND_ROOT = Path(__file__).resolve().parents[1]
FRONTEND_DIST = BACKEND_ROOT / "public"

app.add_middleware(
    CORSMiddleware,
    allow_origins=[f"http://127.0.0.1:{port}" for port in range(9000, 10001)]
    + [f"http://localhost:{port}" for port in range(9000, 10001)],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_controller.router)
app.include_router(admin_controller.router)
app.include_router(config_controller.router)
app.include_router(image_controller.router)
app.include_router(title_controller.router)


@app.on_event("startup")
def startup() -> None:
    ensure_storage()
    init_db()
    asyncio.create_task(retention_loop())
    interrupted_at = now_iso()
    with connect() as conn:
        conn.execute(
            """
            UPDATE generations
            SET status = 'failed',
                error_message = '任务已中断，请点击重试。',
                completed_at = ?
            WHERE status IN ('queued', 'processing')
            """,
            (interrupted_at,),
        )
        conn.execute(
            """
            UPDATE tasks
            SET status = 'failed',
                error_message = '任务已中断，请点击重试。',
                active_workers = 0,
                completed_at = ?,
                updated_at = ?
            WHERE status IN ('queued', 'running', 'stopping')
            """,
            (interrupted_at, interrupted_at),
        )
        conn.execute(
            """
            UPDATE task_run_items
            SET status = 'failed',
                active_slot = NULL,
                error_message = '任务已中断，请点击重试。',
                completed_at = COALESCE(completed_at, ?),
                updated_at = ?
            WHERE status IN ('queued', 'processing', 'retrying')
            """,
            (interrupted_at, interrupted_at),
        )


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok"}


if (FRONTEND_DIST / "assets").exists():
    app.mount("/assets", StaticFiles(directory=FRONTEND_DIST / "assets"), name="frontend-assets")


@app.get("/")
def serve_frontend_root():
    index_path = FRONTEND_DIST / "index.html"
    if not index_path.exists():
        raise HTTPException(status_code=404, detail="页面不存在，请先完成打包。")
    return FileResponse(index_path)


@app.get("/{path:path}")
def serve_frontend_path(path: str):
    if path.startswith("api/"):
        raise HTTPException(status_code=404, detail="接口不存在。")
    index_path = FRONTEND_DIST / "index.html"
    if not index_path.exists():
        raise HTTPException(status_code=404, detail="页面不存在，请先完成打包。")
    return FileResponse(index_path)
