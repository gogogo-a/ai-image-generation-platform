from __future__ import annotations

from io import BytesIO
import math
from pathlib import Path
from urllib.parse import quote
from zipfile import ZIP_DEFLATED, ZipFile

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from PIL import Image, ImageOps

from ..database import connect, generation_input_paths, now_iso
from ..dependencies import can_view_task, current_user
from ..schemas import TaskVisibilityUpdate
from ..storage import OUTPUT_DIR, UPLOAD_DIR, UserFacingError, ensure_thumbnail, thumbnail_path_for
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
        return f"({prefix}user_id = ? OR {prefix}admin_visible = 1)", [user["id"]]
    return f"{prefix}user_id = ?", [user["id"]]


def _refresh_task_runtime(conn, task_id: str) -> None:
    updated_at = now_iso()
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
        SET active_workers = ?, attempt_count = ?, auto_retry_count = ?, updated_at = ?
        WHERE id = ?
        """,
        (row["active"], row["attempts"], row["retries"], updated_at, task_id),
    )


def _current_cursor() -> str:
    with connect() as conn:
        row = conn.execute(
            """
            SELECT MAX(changed_at) AS cursor
            FROM (
                SELECT updated_at AS changed_at FROM tasks
                UNION ALL
                SELECT created_at AS changed_at FROM generated_images
            )
            """
        ).fetchone()
    return row["cursor"] or now_iso()


def _normalize_cursor(value: str) -> str:
    return value.strip().replace("Z", "+00:00")


@router.post("/generations")
async def create_generation(
    product_images: list[UploadFile] = File(...),
    task_name: str = Form(""),
    template_key: str = Form(""),
    count: int = Form(...),
    quality: str = Form("auto"),
    custom_prompt: str = Form(""),
    channel_id: int | None = Form(None),
    model: str = Form(""),
    aspect_ratio: str = Form("1:1"),
    resolution: str = Form("1024"),
    admin_visible: bool = Form(False),
    user: dict = Depends(current_user),
) -> dict:
    try:
        task = await create_image_task(
            user=user,
            product_images=product_images,
            task_name=task_name,
            template_key=template_key,
            count=count,
            quality=quality,
            custom_prompt=custom_prompt,
            channel_id=channel_id,
            model=model,
            aspect_ratio=aspect_ratio,
            resolution=resolution,
            admin_visible=admin_visible,
        )
        return {"task": task}
    except Exception as exc:
        raise clean_error(exc)


@router.post("/batch-image")
async def create_batch_image(
    images: list[UploadFile] = File(...),
    task_name: str = Form(""),
    mode: str = Form("optimize"),
    target_language: str = Form("中文"),
    custom_prompt: str = Form(""),
    template_key: str = Form(""),
    quality: str = Form("auto"),
    channel_id: int | None = Form(None),
    model: str = Form(""),
    aspect_ratio: str = Form("1:1"),
    resolution: str = Form("1024"),
    admin_visible: bool = Form(False),
    user: dict = Depends(current_user),
) -> dict:
    try:
        task = await create_batch_task(
            user=user,
            images=images,
            task_name=task_name,
            mode=mode,
            target_language=target_language,
            custom_prompt=custom_prompt,
            template_key=template_key,
            quality=quality,
            channel_id=channel_id,
            model=model,
            aspect_ratio=aspect_ratio,
            resolution=resolution,
            admin_visible=admin_visible,
        )
        return {"task": task}
    except Exception as exc:
        raise clean_error(exc)


@router.get("/tasks")
def list_tasks(
    page: int = Query(1, ge=1),
    page_size: int = Query(12, ge=1, le=100),
    task_type: str = "",
    keyword: str = "",
    user_id: int | None = None,
    user: dict = Depends(current_user),
) -> dict:
    response_cursor = _current_cursor()
    where, params = _task_filter(user, "t")
    if task_type:
        where += " AND t.task_type = ?"
        params.append(task_type)
    clean_keyword = keyword.strip()
    if clean_keyword:
        where += " AND t.task_name LIKE ?"
        params.append(f"%{clean_keyword}%")
    if user_id and (user["role"] == "admin" or user.get("can_view_all")):
        where += " AND t.user_id = ?"
        params.append(user_id)
    offset = (page - 1) * page_size
    with connect() as conn:
        total = conn.execute(f"SELECT COUNT(*) AS total FROM tasks t WHERE {where}", params).fetchone()["total"]
        image_total = conn.execute(
            f"""
            SELECT COUNT(gi.id) AS total
            FROM generated_images gi
            JOIN generations g ON g.id = gi.generation_id
            JOIN tasks t ON t.id = g.task_id
            WHERE {where}
            """,
            params,
        ).fetchone()["total"]
        rows = conn.execute(
            f"""
            SELECT t.*, u.email AS owner_name
            FROM tasks t
            LEFT JOIN users u ON u.id = t.user_id
            WHERE {where}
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
    return {
        "items": items,
        "total": total,
        "image_total": image_total or 0,
        "page": page,
        "page_size": page_size,
        "cursor": response_cursor,
    }


@router.put("/tasks/{task_id}/visibility")
def update_task_visibility(task_id: str, payload: TaskVisibilityUpdate, user: dict = Depends(current_user)) -> dict:
    with connect() as conn:
        row = conn.execute(
            """
            SELECT t.*, u.email AS owner_name
            FROM tasks t
            LEFT JOIN users u ON u.id = t.user_id
            WHERE t.id = ?
            """,
            (task_id,),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="任务不存在。")
        if row["user_id"] != user["id"]:
            raise HTTPException(status_code=403, detail="没有权限访问。")
        conn.execute(
            "UPDATE tasks SET admin_visible = ?, updated_at = ? WHERE id = ?",
            (1 if payload.admin_visible else 0, now_iso(), task_id),
        )
        updated = conn.execute(
            """
            SELECT t.*, u.email AS owner_name
            FROM tasks t
            LEFT JOIN users u ON u.id = t.user_id
            WHERE t.id = ?
            """,
            (task_id,),
        ).fetchone()
    return {"task": task_response(updated)}


@router.get("/tasks/changes")
def list_task_changes(
    cursor: str = "",
    page: int = Query(1, ge=1),
    page_size: int = Query(12, ge=1, le=100),
    task_type: str = "",
    keyword: str = "",
    user_id: int | None = None,
    user: dict = Depends(current_user),
) -> dict:
    next_cursor = _current_cursor()
    where, params = _task_filter(user, "t")
    if task_type:
        where += " AND t.task_type = ?"
        params.append(task_type)
    clean_keyword = keyword.strip()
    if clean_keyword:
        where += " AND t.task_name LIKE ?"
        params.append(f"%{clean_keyword}%")
    if user_id and (user["role"] == "admin" or user.get("can_view_all")):
        where += " AND t.user_id = ?"
        params.append(user_id)
    offset = (page - 1) * page_size
    cursor = _normalize_cursor(cursor)
    if cursor and next_cursor < cursor:
        next_cursor = cursor
    if not cursor:
        return {"cursor": next_cursor, "tasks": [], "new_images": []}

    with connect() as conn:
        page_rows = conn.execute(
            f"""
            SELECT t.id
            FROM tasks t
            WHERE {where}
            ORDER BY t.created_at DESC
            LIMIT ? OFFSET ?
            """,
            [*params, page_size, offset],
        ).fetchall()
        task_ids = [row["id"] for row in page_rows]
        if not task_ids:
            return {"cursor": next_cursor, "tasks": [], "new_images": []}

        placeholders = ",".join("?" for _ in task_ids)
        task_rows = conn.execute(
            f"""
            SELECT t.*, u.email AS owner_name
            FROM tasks t
            LEFT JOIN users u ON u.id = t.user_id
            WHERE t.id IN ({placeholders}) AND t.updated_at > ?
            ORDER BY t.created_at DESC
            """,
            [*task_ids, cursor],
        ).fetchall()
        changed_items = []
        for row in task_rows:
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
            changed_items.append(
                task_response_with_runtime(
                    row,
                    current_items=[run_item_response(item) for item in run_rows],
                )
            )
        image_rows = conn.execute(
            f"""
            SELECT gi.*, g.task_id
            FROM generated_images gi
            JOIN generations g ON gi.generation_id = g.id
            WHERE g.task_id IN ({placeholders}) AND gi.created_at > ?
            ORDER BY gi.created_at ASC
            """,
            [*task_ids, cursor],
        ).fetchall()

    return {
        "cursor": next_cursor,
        "tasks": changed_items,
        "new_images": [
            {"task_id": row["task_id"], "image": generated_image_response(row)}
            for row in image_rows
        ],
    }


@router.get("/tasks/{task_id}")
def get_task_detail(task_id: str, user: dict = Depends(current_user)) -> dict:
    with connect() as conn:
        task_row = conn.execute(
            """
            SELECT t.*, u.email AS owner_name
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
        conn.execute(
            "UPDATE tasks SET stop_requested = 1, status = 'stopping', updated_at = ? WHERE id = ?",
            (now_iso(), task_id),
        )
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
            updated_at = now_iso()
            conn.execute(
                """
                UPDATE tasks
                SET status = 'completed', error_message = NULL,
                    completed_at = COALESCE(completed_at, ?), updated_at = ?
                WHERE id = ?
                """,
                (updated_at, updated_at, task_id),
            )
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
                stop_requested = 0, active_workers = 0, started_at = NULL, completed_at = NULL,
                updated_at = ?
            WHERE id = ?
            """,
            (now_iso(), task_id),
        )
        _refresh_task_runtime(conn, task_id)
        retry_row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
    start_task(task_id)
    return {"task": task_response(retry_row)}


def _assert_generation_access(conn, generation_id: str, user: dict):
    row = conn.execute(
        """
        SELECT g.*, t.admin_visible AS admin_visible
        FROM generations g
        JOIN tasks t ON t.id = g.task_id
        WHERE g.id = ?
        """,
        (generation_id,),
    ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="图片不存在。")
    if not can_view_task(user, row):
        raise HTTPException(status_code=403, detail="没有权限访问。")
    return row


def _image_row_for_access(image_id: str, user: dict):
    with connect() as conn:
        row = conn.execute(
            """
            SELECT gi.*, t.user_id AS user_id, t.admin_visible AS admin_visible
            FROM generated_images gi
            JOIN generations g ON g.id = gi.generation_id
            JOIN tasks t ON t.id = g.task_id
            WHERE gi.id = ?
            """,
            (image_id,),
        ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="图片不存在。")
    if not can_view_task(user, row):
        raise HTTPException(status_code=403, detail="没有权限访问。")
    return row


def image_file_response(image_id: str, download: bool, user: dict) -> FileResponse:
    row = _image_row_for_access(image_id, user)
    path = Path(row["storage_path"])
    if OUTPUT_DIR not in path.resolve().parents:
        raise HTTPException(status_code=404, detail="图片不存在。")
    if not path.exists():
        path = thumbnail_path_for(path)
    if not path.exists():
        raise HTTPException(status_code=404, detail="图片已清理。")
    disposition = "attachment" if download else "inline"
    media_type = "image/webp" if path.suffix.lower() == ".webp" else "image/png"
    return FileResponse(path, filename=path.name if path.suffix == ".webp" else row["filename"], media_type=media_type, content_disposition_type=disposition)


def _open_rgb_image(path: Path) -> Image.Image:
    image = Image.open(path)
    image = ImageOps.exif_transpose(image)
    if image.mode not in {"RGB", "RGBA"}:
        image = image.convert("RGB")
    if image.mode == "RGBA":
        background = Image.new("RGB", image.size, (255, 255, 255))
        background.paste(image, mask=image.getchannel("A"))
        image = background
    return image.convert("RGB")


def _fit_image(image: Image.Image, box: tuple[int, int], background: tuple[int, int, int]) -> Image.Image:
    width, height = box
    scale = min(width / image.width, height / image.height)
    fitted_size = (
        max(1, int(image.width * scale)),
        max(1, int(image.height * scale)),
    )
    fitted = image.resize(fitted_size, Image.Resampling.LANCZOS)
    canvas = Image.new("RGB", (width, height), background)
    x = (width - fitted.width) // 2
    y = (height - fitted.height) // 2
    canvas.paste(fitted, (x, y))
    return canvas


def _input_indexes(value: str, total: int) -> list[int]:
    indexes = []
    for item in value.split(","):
        item = item.strip()
        if not item:
            continue
        try:
            index = int(item)
        except ValueError:
            continue
        if 0 <= index < total and index not in indexes:
            indexes.append(index)
    return indexes or ([0] if total else [])


def _comparison_filename(filename: str) -> str:
    path = Path(filename)
    stem = path.stem or "image"
    return f"{stem}-对比图.png"


def _download_header(filename: str) -> str:
    fallback = "".join(ch if ch.isascii() and ch not in {'"', "\\"} else "-" for ch in filename) or "download.png"
    return f"attachment; filename=\"{fallback}\"; filename*=UTF-8''{quote(filename)}"


def _generated_image_path(row) -> Path:
    path = Path(row["storage_path"])
    if OUTPUT_DIR not in path.resolve().parents:
        raise HTTPException(status_code=404, detail="图片不存在。")
    if path.exists():
        return path
    thumbnail_path = thumbnail_path_for(path)
    if thumbnail_path.exists():
        return thumbnail_path
    raise HTTPException(status_code=404, detail="图片已清理。")


def _comparison_canvas(input_images: list[Image.Image], output_image: Image.Image) -> Image.Image:
    background = (248, 250, 252)
    line = (226, 232, 240)
    gap = 18
    padding = 24
    panel_width = 720
    panel_height = 720
    total_width = padding * 2 + panel_width * 2 + gap
    total_height = padding * 2 + panel_height
    canvas = Image.new("RGB", (total_width, total_height), background)
    canvas.paste(_input_panel(input_images, (panel_width, panel_height), background), (padding, padding))
    divider_x = padding + panel_width + gap // 2
    canvas.paste(Image.new("RGB", (2, panel_height), line), (divider_x, padding))
    canvas.paste(_fit_image(output_image, (panel_width, panel_height), (255, 255, 255)), (padding + panel_width + gap, padding))
    return canvas


def _input_panel(images: list[Image.Image], box: tuple[int, int], background: tuple[int, int, int]) -> Image.Image:
    width, height = box
    panel = Image.new("RGB", (width, height), (255, 255, 255))
    count = len(images)
    if count <= 1:
        return _fit_image(images[0], box, (255, 255, 255))
    columns = 2 if count > 1 else 1
    rows = math.ceil(count / columns)
    gap = 12
    cell_width = (width - gap * (columns - 1)) // columns
    cell_height = (height - gap * (rows - 1)) // rows
    for index, image in enumerate(images):
        row = index // columns
        column = index % columns
        x = column * (cell_width + gap)
        y = row * (cell_height + gap)
        panel.paste(_fit_image(image, (cell_width, cell_height), background), (x, y))
    return panel


@router.get("/images/{image_id}/comparison/download")
def download_comparison_image(image_id: str, input_indexes: str = "", user: dict = Depends(current_user)):
    row = _image_row_for_access(image_id, user)
    with connect() as conn:
        generation = conn.execute(
            """
            SELECT g.*
            FROM generations g
            JOIN generated_images gi ON gi.generation_id = g.id
            WHERE gi.id = ?
            """,
            (image_id,),
        ).fetchone()
    if not generation:
        raise HTTPException(status_code=404, detail="图片不存在。")
    input_paths = [Path(path) for path in generation_input_paths(generation)]
    selected_indexes = _input_indexes(input_indexes, len(input_paths))
    selected_paths = []
    for index in selected_indexes:
        path = input_paths[index]
        if path.exists() and UPLOAD_DIR in path.resolve().parents:
            selected_paths.append(path)
    if not selected_paths:
        raise HTTPException(status_code=404, detail="图片不存在。")
    generated_path = _generated_image_path(row)
    try:
        input_images = [_open_rgb_image(path) for path in selected_paths]
        output_image = _open_rgb_image(generated_path)
        comparison = _comparison_canvas(input_images, output_image)
    except OSError as exc:
        raise HTTPException(status_code=404, detail="图片不存在。") from exc
    output = BytesIO()
    comparison.save(output, format="PNG", optimize=True)
    return StreamingResponse(
        BytesIO(output.getvalue()),
        media_type="image/png",
        headers={"Content-Disposition": _download_header(_comparison_filename(row["filename"]))},
    )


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


@router.get("/generations/{generation_id}/inputs/{index}/thumbnail")
def preview_input_thumbnail(generation_id: str, index: int, user: dict = Depends(current_user)):
    with connect() as conn:
        row = _assert_generation_access(conn, generation_id, user)
    input_paths = generation_input_paths(row)
    if index < 0 or index >= len(input_paths):
        raise HTTPException(status_code=404, detail="图片不存在。")
    path = Path(input_paths[index])
    if not path.exists() or UPLOAD_DIR not in path.resolve().parents:
        raise HTTPException(status_code=404, detail="图片不存在。")
    thumbnail_path = ensure_thumbnail(path)
    return FileResponse(
        str(thumbnail_path),
        filename=thumbnail_path.name,
        media_type="image/webp",
        content_disposition_type="inline",
    )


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
            if OUTPUT_DIR not in path.resolve().parents:
                continue
            archive_path = path if path.exists() else thumbnail_path_for(path)
            if archive_path.exists():
                zip_file.write(archive_path, f"{index:02d}-{archive_path.name if archive_path.suffix == '.webp' else row['filename']}")
    if not archive.getbuffer().nbytes:
        raise HTTPException(status_code=404, detail="没有可下载的图片。")
    archive.seek(0)
    return StreamingResponse(
        archive,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="task-{task_id[:8]}-images.zip"'},
    )


@router.get("/images/{image_id}")
def preview_image(image_id: str, user: dict = Depends(current_user)):
    return image_file_response(image_id, download=False, user=user)


@router.get("/images/{image_id}/thumbnail")
def thumbnail_image(image_id: str, user: dict = Depends(current_user)):
    row = _image_row_for_access(image_id, user)
    path = Path(row["storage_path"])
    if OUTPUT_DIR not in path.resolve().parents:
        raise HTTPException(status_code=404, detail="图片不存在。")
    try:
        thumbnail_path = ensure_thumbnail(path) if path.exists() else thumbnail_path_for(path)
    except OSError as exc:
        raise HTTPException(status_code=404, detail="图片不存在。") from exc
    if not thumbnail_path.exists():
        raise HTTPException(status_code=404, detail="图片已清理。")
    return FileResponse(
        str(thumbnail_path),
        filename=thumbnail_path.name,
        media_type="image/webp",
        content_disposition_type="inline",
        headers={"Cache-Control": "public, max-age=2592000, immutable"},
    )


@router.get("/images/{image_id}/download")
def download_image(image_id: str, user: dict = Depends(current_user)):
    return image_file_response(image_id, download=True, user=user)
