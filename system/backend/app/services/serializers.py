from __future__ import annotations

from pathlib import Path

from .image_options import image_options
from ..database import generation_input_paths
from ..storage import thumbnail_path_for


def generated_image_response(row) -> dict:
    output_path = Path(row["storage_path"])
    original_available = output_path.exists()
    thumbnail_available = thumbnail_path_for(output_path).exists()
    return {
        "id": row["id"],
        "filename": row["filename"],
        "preview_url": f"/api/images/{row['id']}",
        "thumbnail_url": f"/api/images/{row['id']}/thumbnail",
        "download_url": f"/api/images/{row['id']}/download",
        "original_available": original_available,
        "thumbnail_available": thumbnail_available,
        "is_degraded": not original_available and thumbnail_available,
        "created_at": row["created_at"],
    }


def run_item_response(row) -> dict:
    return {
        "id": row["id"],
        "task_id": row["task_id"],
        "generation_id": row["generation_id"],
        "label": row["label"],
        "status": row["status"],
        "attempt_count": row["attempt_count"] or 0,
        "retry_count": row["retry_count"] or 0,
        "active_slot": row["active_slot"],
        "error_message": row["error_message"],
        "created_at": row["created_at"],
        "started_at": row["started_at"],
        "completed_at": row["completed_at"],
        "updated_at": row["updated_at"],
    }


def generation_response(row, images: list[dict], runtime_items: list[dict] | None = None) -> dict:
    input_paths = generation_input_paths(row)
    data = {
        "id": row["id"],
        "product_original_name": row["product_original_name"],
        "product_preview_url": f"/api/generations/{row['id']}/original",
        "input_preview_urls": [
            f"/api/generations/{row['id']}/inputs/{index}" for index in range(len(input_paths))
        ],
        "input_thumbnail_urls": [
            f"/api/generations/{row['id']}/inputs/{index}/thumbnail" for index in range(len(input_paths))
        ],
        "template_key": row["template_key"],
        "template_name": row["template_name"],
        "requested_count": row["requested_count"],
        "quality": row["quality"],
        "model": row["model"] if "model" in row.keys() else "",
        "task_type": row["task_type"],
        "aspect_ratio": row["aspect_ratio"],
        "resolution": row["resolution"],
        "output_size": row["output_size"],
        "status": row["status"],
        "error_message": row["error_message"],
        "created_at": row["created_at"],
        "completed_at": row["completed_at"],
        "images": images,
    }
    if runtime_items is not None:
        data["runtime_items"] = runtime_items
    return data


def _runtime_summary(row) -> dict:
    return {
        "concurrency_limit": row["concurrency_limit"] or 0,
        "active_workers": row["active_workers"] or 0,
        "attempt_count": row["attempt_count"] or 0,
        "auto_retry_count": row["auto_retry_count"] or 0,
    }


def task_response(row, generations: list[dict] | None = None, preview_images: list[dict] | None = None) -> dict:
    total_images = row["total_images"] or 0
    completed_images = row["completed_images"] or 0
    progress = 0 if total_images <= 0 else round(completed_images / total_images * 100)
    data = {
        "id": row["id"],
        "user_id": row["user_id"],
        "admin_visible": bool(row["admin_visible"]) if "admin_visible" in row.keys() else False,
        "task_type": row["task_type"],
        "task_name": row["task_name"] if "task_name" in row.keys() else "",
        "template_key": row["template_key"],
        "template_name": row["template_name"],
        "prompt": row["prompt"],
        "requested_count": row["requested_count"],
        "quality": row["quality"],
        "channel_id": row["channel_id"],
        "model": row["model"] if "model" in row.keys() else "",
        "aspect_ratio": row["aspect_ratio"],
        "resolution": row["resolution"],
        "output_size": row["output_size"],
        "total_items": row["total_items"],
        "total_images": total_images,
        "completed_images": completed_images,
        "failed_items": row["failed_items"],
        "status": row["status"],
        "error_message": row["error_message"],
        "stop_requested": bool(row["stop_requested"]),
        "progress": progress,
        "runtime": _runtime_summary(row),
        "created_at": row["created_at"],
        "started_at": row["started_at"],
        "completed_at": row["completed_at"],
        "updated_at": row["updated_at"] if "updated_at" in row.keys() else row["created_at"],
    }
    try:
        data["owner_name"] = row["owner_name"]
    except (KeyError, IndexError):
        data["owner_name"] = ""
    if generations is not None:
        data["generations"] = generations
    if preview_images is not None:
        data["preview_images"] = preview_images
    return data


def task_response_with_runtime(
    row,
    preview_images: list[dict] | None = None,
    current_items: list[dict] | None = None,
) -> dict:
    data = task_response(row, preview_images=preview_images)
    if current_items is not None:
        data["runtime"]["current_items"] = current_items
    return data


def read_generation_with_images(conn, row) -> dict:
    image_rows = conn.execute(
        "SELECT * FROM generated_images WHERE generation_id = ? ORDER BY created_at ASC",
        (row["id"],),
    ).fetchall()
    run_rows = conn.execute(
        "SELECT * FROM task_run_items WHERE generation_id = ? ORDER BY created_at ASC",
        (row["id"],),
    ).fetchall()
    return generation_response(
        row,
        [generated_image_response(image) for image in image_rows],
        [run_item_response(item) for item in run_rows],
    )


def config_options() -> dict:
    return {
        "count_options": [1, 4, 8, 12, 20],
        "supported_formats": ["JPG", "PNG", "WEBP"],
        "quality_options": [
            {"value": "auto", "label": "自动"},
            {"value": "low", "label": "快速"},
            {"value": "medium", "label": "标准"},
            {"value": "high", "label": "高清"},
        ],
        **image_options(),
    }
