from __future__ import annotations

from io import BytesIO
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, StreamingResponse

from ..database import connect, generation_input_paths, now_iso
from ..dependencies import can_view_task, current_user
from ..storage import OUTPUT_DIR, UPLOAD_DIR, UserFacingError
from ..task_runner import start_task
from ..services.serializers import (
    generated_image_response,
    read_generation_with_images,
    run_item_response,
    task_response,
    task_response_with_runtime,
)
from ..services.task_service import create_batch_task, create_image_task


router = APIRouter(prefix="/api", tags=["images"])


def clean_error(exc: Exception) -> HTTPException:
    if isinstance(exc, UserFacingError):
        return HTTPException(status_code=400, detail=exc.message)
    if isinstance(exc, HTTPException):
        return exc
    return HTTPException(status_code=500, detail="操作失败，请稍后再试。")


def _task_filter(user: dict, alias: str = "") -> tuple[str, list]:
    prefix = f"{alias}." if alias else ""
    if user["role"] == "admin" or user.get("can_view_all"):
        return "1 = 1", []
    return f"{prefix}user_id = ?", [user["id"]]


def _refresh_task_runtime(conn, task_id: str) -> None:
    row = conn.execute(
        """
        SELECT
            COALESCE(SUM(attempt_count), 0) AS attempts,
            COALESCE(SUM(retry_count), 0) AS retries,
            COALESCE(SUM(CASE WHEN status IN ('processing', 'retrying') THEN 1 ELSE 0 END), 0) AS active
        FROM task_run_items
        WHERE task_id = ?
        """,
        (task_id,),
    ).fetchone()
    conn.execute(
        """
        UPDATE tasks
        SET active_workers = ?, attempt_count = ?, auto_retry_count = ?
        WHERE id = ?
        """,
        (row["active"], row["attempts"], row["retries"], task_id),
    )


@router.post("/generations")
async def create_generation(
    product_images: list[UploadFile] = File(...),
    template_key: str = Form(""),
    count: int = Form(...),
    quality: str = Form("auto"),
    custom_prompt: str = Form(""),
    channel_id: int | None = Form(None),
    model: str = Form(""),
    aspect_ratio: str = Form("1:1"),
    resolution: str = Form("1024"),
    user: dict = Depends(current_user),
) -> dict:
    try:
        task = await create_image_task(
            user=user,
            product_images=product_images,
            template_key=template_key,
            count=count,
            quality=quality,
            custom_prompt=custom_prompt,
            channel_id=channel_id,
            model=model,
            aspect_ratio=aspect_ratio,
            resolution=resolution,
        )
        return {"task": task}
    except Exception as exc:
        raise clean_error(exc)


@router.post("/batch-image")
async def create_batch_image(
    images: list[UploadFile] = File(...),
    mode: str = Form("optimize"),
    target_language: str = Form("中文"),
    custom_prompt: str = Form(""),
    quality: str = Form("auto"),
    channel_id: int | None = Form(None),
    model: str = Form(""),
    aspect_ratio: str = Form("1:1"),
    resolution: str = Form("1024"),
    user: dict = Depends(current_user),
) -> dict:
    try:
        task = await create_batch_task(
            user=user,
            images=images,
            mode=mode,
            target_language=target_language,
            custom_prompt=custom_prompt,
            quality=quality,
            channel_id=channel_id,
            model=model,
            aspect_ratio=aspect_ratio,
            resolution=resolution,
        )
        return {"task": task}
    except Exception as exc:
        raise clean_error(exc)


@router.get("/tasks")
def list_tasks(
    page: int = Query(1, ge=1),
    page_size: int = Query(12, ge=1, le=100),
    task_type: str = "",
    user_id: int | None = None,
    user: dict = Depends(current_user),
) -> dict:
    where, params = _task_filter(user)
    if task_type:
        where += " AND task_type = ?"
        params.append(task_type)
    if user_id and (user["role"] == "admin" or user.get("can_view_all")):
        where += " AND user_id = ?"
        params.append(user_id)
    offset = (page - 1) * page_size
    with connect() as conn:
        total = conn.execute(f"SELECT COUNT(*) AS total FROM tasks WHERE {where}", params).fetchone()["total"]
        rows = conn.execute(
            f"""
            SELECT t.*, u.username AS owner_name
            FROM tasks t
            LEFT JOIN users u ON u.id = t.user_id
            WHERE {where.replace('user_id', 't.user_id')}
            ORDER BY t.created_at DESC
            LIMIT ? OFFSET ?
            """,
            [*params, page_size, offset],
        ).fetchall()
        items = []
        for row in rows:
            image_rows = conn.execute(
                """
                SELECT gi.*
                FROM generated_images gi
                JOIN generations g ON gi.generation_id = g.id
                WHERE g.task_id = ?
                ORDER BY gi.created_at DESC
                LIMIT 4
                """,
                (row["id"],),
            ).fetchall()
            run_rows = conn.execute(
                """
                SELECT *
                FROM task_run_items
                WHERE task_id = ?
                ORDER BY
                    CASE WHEN status IN ('processing', 'retrying') THEN 0 ELSE 1 END,
                    updated_at DESC,
                    created_at ASC
                LIMIT 6
                """,
                (row["id"],),
            ).fetchall()
            items.append(
                task_response_with_runtime(
                    row,
                    preview_images=[generated_image_response(image) for image in image_rows],
                    current_items=[run_item_response(item) for item in run_rows],
                )
            )
    return {"items": items, "total": total, "page": page, "page_size": page_size}


@router.get("/tasks/{task_id}")
def get_task_detail(task_id: str, user: dict = Depends(current_user)) -> dict:
    with connect() as conn:
        task_row = conn.execute(
            """
            SELECT t.*, u.username AS owner_name
            FROM tasks t
            LEFT JOIN users u ON u.id = t.user_id
            WHERE t.id = ?
            """,
            (task_id,),
        ).fetchone()
        if not task_row:
            raise HTTPException(status_code=404, detail="任务不存在。")
        if not can_view_task(user, task_row):
            raise HTTPException(status_code=403, detail="没有权限访问。")
        generation_rows = conn.execute(
            "SELECT * FROM generations WHERE task_id = ? ORDER BY sort_order ASC, created_at ASC",
            (task_id,),
        ).fetchall()
        generations = [read_generation_with_images(conn, row) for row in generation_rows]
    return {"task": task_response(task_row, generations)}


@router.post("/tasks/{task_id}/stop")
def stop_task(task_id: str, user: dict = Depends(current_user)) -> dict:
    with connect() as conn:
        row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="任务不存在。")
        if not can_view_task(user, row):
            raise HTTPException(status_code=403, detail="没有权限访问。")
        if row["status"] in {"completed", "failed", "partial", "stopped"}:
            return {"task": task_response(row)}
        conn.execute("UPDATE tasks SET stop_requested = 1, status = 'stopping' WHERE id = ?", (task_id,))
        updated = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
    return {"task": task_response(updated)}


@router.post("/tasks/{task_id}/retry")
async def retry_task(task_id: str, user: dict = Depends(current_user)) -> dict:
    with connect() as conn:
        task_row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        if not task_row:
            raise HTTPException(status_code=404, detail="任务不存在。")
        if not can_view_task(user, task_row):
            raise HTTPException(status_code=403, detail="没有权限访问。")
        rows = conn.execute("SELECT * FROM generations WHERE task_id = ? ORDER BY sort_order ASC", (task_id,)).fetchall()
        unfinished_ids = []
        for row in rows:
            completed = conn.execute(
                "SELECT COUNT(*) AS total FROM generated_images WHERE generation_id = ?",
                (row["id"],),
            ).fetchone()["total"]
            if completed < row["requested_count"]:
                unfinished_ids.append(row["id"])
                keep_completed = max(0, completed)
                run_rows = conn.execute(
                    """
                    SELECT id
                    FROM task_run_items
                    WHERE generation_id = ?
                    ORDER BY created_at ASC
                    """,
                    (row["id"],),
                ).fetchall()
                for index, run_row in enumerate(run_rows):
                    if index < keep_completed:
                        conn.execute(
                            """
                            UPDATE task_run_items
                            SET status = 'completed',
                                active_slot = NULL,
                                error_message = NULL,
                                completed_at = COALESCE(completed_at, ?),
                                updated_at = ?
                            WHERE id = ?
                            """,
                            (now_iso(), now_iso(), run_row["id"]),
                        )
                    else:
                        conn.execute(
                            """
                            UPDATE task_run_items
                            SET status = 'queued',
                                active_slot = NULL,
                                error_message = NULL,
                                started_at = NULL,
                                completed_at = NULL,
                                updated_at = ?
                            WHERE id = ?
                            """,
                            (now_iso(), run_row["id"]),
                        )
        if not unfinished_ids:
            conn.execute("UPDATE tasks SET status = 'completed', error_message = NULL, completed_at = COALESCE(completed_at, ?) WHERE id = ?", (now_iso(), task_id))
            _refresh_task_runtime(conn, task_id)
            retry_row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
            return {"task": task_response(retry_row)}
        placeholders = ",".join("?" for _ in unfinished_ids)
        conn.execute(
            f"UPDATE generations SET status = 'queued', error_message = NULL, completed_at = NULL WHERE id IN ({placeholders})",
            unfinished_ids,
        )
        conn.execute(
            """
            UPDATE tasks
            SET status = 'queued', error_message = NULL, failed_items = 0,
                stop_requested = 0, active_workers = 0, started_at = NULL, completed_at = NULL
            WHERE id = ?
            """,
            (task_id,),
        )
        _refresh_task_runtime(conn, task_id)
        retry_row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
    start_task(task_id)
    return {"task": task_response(retry_row)}


def _assert_generation_access(conn, generation_id: str, user: dict):
    row = conn.execute(
        """
        SELECT g.*, t.user_id AS task_user_id
        FROM generations g
        JOIN tasks t ON t.id = g.task_id
        WHERE g.id = ?
        """,
        (generation_id,),
    ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="图片不存在。")
    if user["role"] != "admin" and not user.get("can_view_all") and row["task_user_id"] != user["id"]:
        raise HTTPException(status_code=403, detail="没有权限访问。")
    return row


def image_file_response(image_id: str, download: bool, user: dict) -> FileResponse:
    with connect() as conn:
        row = conn.execute(
            """
            SELECT gi.*, t.user_id AS task_user_id
            FROM generated_images gi
            JOIN generations g ON g.id = gi.generation_id
            JOIN tasks t ON t.id = g.task_id
            WHERE gi.id = ?
            """,
            (image_id,),
        ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="图片不存在。")
    if user["role"] != "admin" and not user.get("can_view_all") and row["task_user_id"] != user["id"]:
        raise HTTPException(status_code=403, detail="没有权限访问。")
    path = Path(row["storage_path"])
    if not path.exists() or OUTPUT_DIR not in path.resolve().parents:
        raise HTTPException(status_code=404, detail="图片不存在。")
    disposition = "attachment" if download else "inline"
    return FileResponse(path, filename=row["filename"], media_type="image/png", content_disposition_type=disposition)


@router.get("/generations/{generation_id}/original")
def preview_original_image(generation_id: str, user: dict = Depends(current_user)):
    with connect() as conn:
        row = _assert_generation_access(conn, generation_id, user)
    path = Path(row["product_path"])
    if not path.exists() or UPLOAD_DIR not in path.resolve().parents:
        raise HTTPException(status_code=404, detail="图片不存在。")
    return FileResponse(path, filename=row["product_original_name"], content_disposition_type="inline")


@router.get("/generations/{generation_id}/inputs/{index}")
def preview_input_image(generation_id: str, index: int, user: dict = Depends(current_user)):
    with connect() as conn:
        row = _assert_generation_access(conn, generation_id, user)
    input_paths = generation_input_paths(row)
    if index < 0 or index >= len(input_paths):
        raise HTTPException(status_code=404, detail="图片不存在。")
    path = Path(input_paths[index])
    if not path.exists() or UPLOAD_DIR not in path.resolve().parents:
        raise HTTPException(status_code=404, detail="图片不存在。")
    return FileResponse(path, filename=path.name, content_disposition_type="inline")


@router.get("/tasks/{task_id}/images/download")
def download_task_images(task_id: str, image_ids: str = "", user: dict = Depends(current_user)):
    with connect() as conn:
        task_row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        if not task_row:
            raise HTTPException(status_code=404, detail="任务不存在。")
        if not can_view_task(user, task_row):
            raise HTTPException(status_code=403, detail="没有权限访问。")
        selected_ids = [item.strip() for item in image_ids.split(",") if item.strip()]
        params: list[str] = [task_id]
        sql = """
            SELECT gi.*
            FROM generated_images gi
            JOIN generations g ON gi.generation_id = g.id
            WHERE g.task_id = ?
        """
        if selected_ids:
            placeholders = ",".join("?" for _ in selected_ids)
            sql += f" AND gi.id IN ({placeholders})"
            params.extend(selected_ids)
        sql += " ORDER BY gi.created_at ASC"
        rows = conn.execute(sql, params).fetchall()
    if not rows:
        raise HTTPException(status_code=404, detail="没有可下载的图片。")
    archive = BytesIO()
    with ZipFile(archive, "w", ZIP_DEFLATED) as zip_file:
        for index, row in enumerate(rows, start=1):
            path = Path(row["storage_path"])
            if path.exists() and OUTPUT_DIR in path.resolve().parents:
                zip_file.write(path, f"{index:02d}-{row['filename']}")
    archive.seek(0)
    return StreamingResponse(
        archive,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="task-{task_id[:8]}-images.zip"'},
    )


@router.get("/images/{image_id}")
def preview_image(image_id: str, user: dict = Depends(current_user)):
    return image_file_response(image_id, download=False, user=user)


@router.get("/images/{image_id}/download")
def download_image(image_id: str, user: dict = Depends(current_user)):
    return image_file_response(image_id, download=True, user=user)
