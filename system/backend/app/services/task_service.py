from __future__ import annotations

from datetime import datetime
from uuid import uuid4

from fastapi import HTTPException, UploadFile

from ..database import connect, dump_path_list, get_active_channel, get_style_template, now_iso, row_to_channel
from ..storage import UPLOAD_DIR, UserFacingError, save_upload
from ..task_runner import start_task
from .image_options import normalize_ratio, normalize_resolution, output_size
from .prompt_service import batch_prompt, build_generation_prompt
from .serializers import task_response


def get_channel(channel_id: int | None, user_id: int) -> dict | None:
    with connect() as conn:
        if channel_id:
            row = conn.execute(
                """
                SELECT DISTINCT a.*
                FROM api_channels a
                LEFT JOIN user_api_channel_grants g ON g.channel_id = a.id AND g.user_id = ?
                WHERE a.id = ? AND (a.user_id = ? OR g.user_id IS NOT NULL)
                """,
                (user_id, channel_id, user_id),
            ).fetchone()
            return row_to_channel(row, include_secret=True) if row else None
    return get_active_channel(user_id)


def ensure_channel(channel_id: int | None, user: dict) -> dict:
    channel = get_channel(channel_id, user["id"])
    if not channel:
        raise HTTPException(status_code=400, detail="请先添加 API 配置。")
    return channel


def resolve_channel_model(channel: dict, requested_model: str | None, model_type: str) -> str:
    default_model = channel.get("model") if model_type == "image" else channel.get("text_model")
    selected = (requested_model or default_model or "").strip()
    if not selected:
        message = "请选择可用图片模型。" if model_type == "image" else "请选择可用文本模型。"
        raise HTTPException(status_code=400, detail=message)

    models = channel.get("models") or []
    if not models:
        return selected

    allowed = {item["id"] for item in models if item.get("type") == model_type}
    if selected not in allowed:
        message = "请选择可用图片模型。" if model_type == "image" else "请选择可用文本模型。"
        raise HTTPException(status_code=400, detail=message)
    return selected


def normalize_task_name(value: str, default_prefix: str) -> str:
    name = (value or "").strip()
    if len(name) > 80:
        raise HTTPException(status_code=400, detail="任务名称不能超过 80 个字。")
    if name:
        return name
    created = datetime.now().strftime("%Y-%m-%d %H:%M")
    return f"{default_prefix} {created}"


def resolve_image_template(template_key: str, user: dict, active_only: bool = True) -> dict | None:
    clean_key = template_key.strip()
    template = get_style_template(clean_key, user["id"], active_only=active_only) if clean_key else None
    if clean_key and not template:
        raise HTTPException(status_code=400, detail="请选择有效模板。")
    return template


async def create_image_task(
    *,
    user: dict,
    product_images: list[UploadFile],
    task_name: str,
    template_key: str,
    count: int,
    quality: str,
    custom_prompt: str,
    channel_id: int | None,
    model: str,
    aspect_ratio: str,
    resolution: str,
    admin_visible: bool = False,
) -> dict:
    if count < 1 or count > 100:
        raise HTTPException(status_code=400, detail="生成数量需要在 1 到 100 之间。")
    if quality not in {"auto", "low", "medium", "high"}:
        raise HTTPException(status_code=400, detail="请选择有效图片质量。")
    template_key = template_key.strip()
    template = resolve_image_template(template_key, user, active_only=True)
    channel = ensure_channel(channel_id, user)
    selected_model = resolve_channel_model(channel, model, "image")
    ratio = normalize_ratio(aspect_ratio)
    res = normalize_resolution(resolution)
    size = output_size(ratio, res)
    base_prompt = template["prompt"] if template else ""
    task_template_key = template_key or "none"
    task_template_name = template["name"] if template else "无模板优化"
    display_name = normalize_task_name(task_name, "图片生成")
    prompt = build_generation_prompt(base_prompt, custom_prompt, ratio, size)

    saved_uploads = []
    for index, upload in enumerate(product_images):
        product_path = await save_upload(upload, UPLOAD_DIR)
        saved_uploads.append((index, upload.filename or "product-image", product_path))
    if not saved_uploads:
        raise UserFacingError("请先上传产品图片。")

    first_filename = saved_uploads[0][1]
    first_path = saved_uploads[0][2]
    input_paths = [path for _, _, path in saved_uploads]
    product_name = first_filename if len(saved_uploads) == 1 else f"{first_filename} 等 {len(saved_uploads)} 张"
    task_id = uuid4().hex
    generation_id = uuid4().hex
    created_at = now_iso()
    with connect() as conn:
        conn.execute(
            """
            INSERT INTO tasks
                (id, user_id, admin_visible, task_type, task_name, template_key, template_name, prompt, requested_count, channel_id,
                 total_items, total_images, completed_images, failed_items, status, quality, aspect_ratio,
                 resolution, output_size, model, error_message, stop_requested, retry_of, created_at, started_at, completed_at, updated_at)
            VALUES (?, ?, ?, 'image', ?, ?, ?, ?, ?, ?, 1, ?, 0, 0, 'queued', ?, ?, ?, ?, ?, NULL, 0, NULL, ?, NULL, NULL, ?)
            """,
            (
                task_id,
                user["id"],
                1 if admin_visible else 0,
                display_name,
                task_template_key,
                task_template_name,
                prompt,
                count,
                channel["id"],
                count,
                quality,
                ratio,
                res,
                size,
                selected_model,
                created_at,
                created_at,
            ),
        )
        conn.execute(
            """
            INSERT INTO generations
                (id, task_id, user_id, task_type, product_original_name, product_path, input_paths, template_key,
                 template_name, prompt, requested_count, quality, aspect_ratio, resolution, output_size, status,
                 model, error_message, channel_id, sort_order, created_at, completed_at)
            VALUES (?, ?, ?, 'image', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'queued', ?, NULL, ?, 0, ?, NULL)
            """,
            (
                generation_id,
                task_id,
                user["id"],
                product_name,
                str(first_path),
                dump_path_list(input_paths),
                task_template_key,
                task_template_name,
                prompt,
                count,
                quality,
                ratio,
                res,
                size,
                selected_model,
                channel["id"],
                created_at,
            ),
        )
        for index in range(1, count + 1):
            conn.execute(
                """
                INSERT INTO task_run_items
                    (id, task_id, generation_id, label, status, attempt_count, retry_count,
                     active_slot, error_message, created_at, started_at, completed_at, updated_at)
                VALUES (?, ?, ?, ?, 'queued', 0, 0, NULL, NULL, ?, NULL, NULL, ?)
                """,
                (f"{generation_id}:{index}", task_id, generation_id, f"生成图 {index}", created_at, created_at),
            )
        row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
    start_task(task_id)
    return task_response(row)


async def create_batch_task(
    *,
    user: dict,
    images: list[UploadFile],
    task_name: str,
    mode: str,
    target_language: str,
    custom_prompt: str,
    template_key: str,
    quality: str,
    channel_id: int | None,
    model: str,
    aspect_ratio: str,
    resolution: str,
    admin_visible: bool = False,
) -> dict:
    if mode not in {"optimize", "translate"}:
        raise HTTPException(status_code=400, detail="请选择有效处理方式。")
    if quality not in {"auto", "low", "medium", "high"}:
        raise HTTPException(status_code=400, detail="请选择有效图片质量。")
    template_key = template_key.strip()
    template = resolve_image_template(template_key, user, active_only=True)
    channel = ensure_channel(channel_id, user)
    selected_model = resolve_channel_model(channel, model, "image")
    ratio = normalize_ratio(aspect_ratio)
    res = normalize_resolution(resolution)
    size = output_size(ratio, res)
    default_template_name = "批量图片翻译" if mode == "translate" else "批量图片优化"
    task_template_key = template_key or "none"
    task_template_name = template["name"] if template else default_template_name
    prompt = batch_prompt(mode, custom_prompt, target_language, ratio, size, template["prompt"] if template else "")
    saved = []
    for upload in images:
        path = await save_upload(upload, UPLOAD_DIR)
        saved.append((upload.filename or "image", path))
    if not saved:
        raise UserFacingError("请先上传图片。")

    task_id = uuid4().hex
    created_at = now_iso()
    display_name = normalize_task_name(task_name, "批量改图")
    with connect() as conn:
        conn.execute(
            """
            INSERT INTO tasks
                (id, user_id, admin_visible, task_type, task_name, template_key, template_name, prompt, requested_count, channel_id,
                 total_items, total_images, completed_images, failed_items, status, quality, aspect_ratio,
                 resolution, output_size, model, error_message, stop_requested, retry_of, created_at, started_at, completed_at, updated_at)
            VALUES (?, ?, ?, 'batch_image', ?, ?, ?, ?, 1, ?, ?, ?, 0, 0, 'queued', ?, ?, ?, ?, ?, NULL, 0, NULL, ?, NULL, NULL, ?)
            """,
            (
                task_id,
                user["id"],
                1 if admin_visible else 0,
                display_name,
                task_template_key,
                task_template_name,
                prompt,
                channel["id"],
                len(saved),
                len(saved),
                quality,
                ratio,
                res,
                size,
                selected_model,
                created_at,
                created_at,
            ),
        )
        conn.execute(
            """
            INSERT INTO batch_process_tasks (id, task_id, mode, target_language, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (uuid4().hex, task_id, mode, target_language.strip(), created_at),
        )
        for index, (filename, path) in enumerate(saved):
            generation_id = uuid4().hex
            conn.execute(
                """
                INSERT INTO generations
                    (id, task_id, user_id, task_type, product_original_name, product_path, input_paths, template_key,
                     template_name, prompt, requested_count, quality, aspect_ratio, resolution, output_size, status,
                     model, error_message, channel_id, sort_order, created_at, completed_at)
                VALUES (?, ?, ?, 'batch_image', ?, ?, ?, ?, ?, ?, 1, ?, ?, ?, ?, 'queued', ?, NULL, ?, ?, ?, NULL)
                """,
                (
                    generation_id,
                    task_id,
                    user["id"],
                    filename,
                    str(path),
                    dump_path_list([path]),
                    task_template_key,
                    task_template_name,
                    prompt,
                    quality,
                    ratio,
                    res,
                    size,
                    selected_model,
                    channel["id"],
                    index,
                    created_at,
                ),
            )
            conn.execute(
                """
                INSERT INTO batch_process_items
                    (id, task_id, generation_id, source_path, status, error_message, created_at)
                VALUES (?, ?, ?, ?, 'queued', NULL, ?)
                """,
                (uuid4().hex, task_id, generation_id, str(path), created_at),
            )
            conn.execute(
                """
                INSERT INTO task_run_items
                    (id, task_id, generation_id, label, status, attempt_count, retry_count,
                     active_slot, error_message, created_at, started_at, completed_at, updated_at)
                VALUES (?, ?, ?, ?, 'queued', 0, 0, NULL, NULL, ?, NULL, NULL, ?)
                """,
                (f"{generation_id}:1", task_id, generation_id, filename, created_at, created_at),
            )
        row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
    start_task(task_id)
    return task_response(row)
