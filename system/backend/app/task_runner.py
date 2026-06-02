from __future__ import annotations

import asyncio
from pathlib import Path
from uuid import uuid4

from .database import connect, generation_input_paths, now_iso, row_to_channel
from .image_client import create_image_edit_batch, download_generated_url
from .storage import UserFacingError, save_output_from_base64, save_output_from_bytes


RUNNING_TASKS: dict[str, asyncio.Task] = {}
MAX_GENERATION_RETRIES = 3
BATCH_STOP_POLL_SECONDS = 0.5
ACTIVE_RUN_STATUSES = ("processing", "retrying")


def _get_task(task_id: str) -> dict | None:
    with connect() as conn:
        row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
    return dict(row) if row else None


def _is_stop_requested(task_id: str) -> bool:
    with connect() as conn:
        row = conn.execute("SELECT stop_requested FROM tasks WHERE id = ?", (task_id,)).fetchone()
    return bool(row and row["stop_requested"])


def _recount_task(task_id: str) -> None:
    with connect() as conn:
        updated_at = now_iso()
        completed_images = conn.execute(
            """
            SELECT COUNT(*) AS total
            FROM generated_images gi
            JOIN generations g ON gi.generation_id = g.id
            WHERE g.task_id = ?
            """,
            (task_id,),
        ).fetchone()["total"]
        failed_items = conn.execute(
            "SELECT COUNT(*) AS total FROM generations WHERE task_id = ? AND status = 'failed'",
            (task_id,),
        ).fetchone()["total"]
        conn.execute(
            "UPDATE tasks SET completed_images = ?, failed_items = ?, updated_at = ? WHERE id = ?",
            (completed_images, failed_items, updated_at, task_id),
        )


def _generated_count(generation_id: str) -> int:
    with connect() as conn:
        row = conn.execute(
            "SELECT COUNT(*) AS total FROM generated_images WHERE generation_id = ?",
            (generation_id,),
        ).fetchone()
    return row["total"] if row else 0


def _concurrency_limit(channel: dict) -> int:
    try:
        value = int(channel.get("max_batch_size") or 5)
    except (TypeError, ValueError):
        value = 5
    return max(1, min(value, 10))


def _reset_task_runtime(task_id: str, concurrency_limit: int = 0) -> None:
    with connect() as conn:
        updated_at = now_iso()
        conn.execute(
            """
            UPDATE tasks
            SET concurrency_limit = ?, active_workers = 0, updated_at = ?
            WHERE id = ?
            """,
            (concurrency_limit, updated_at, task_id),
        )
    _refresh_task_runtime(task_id)


def _refresh_task_runtime(task_id: str) -> None:
    with connect() as conn:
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


def _set_task_concurrency(task_id: str, concurrency_limit: int) -> None:
    with connect() as conn:
        conn.execute(
            "UPDATE tasks SET concurrency_limit = ?, updated_at = ? WHERE id = ?",
            (max(0, concurrency_limit), now_iso(), task_id),
        )


def _run_item_id(generation_id: str, index: int) -> str:
    return f"{generation_id}:{index}"


def _ensure_run_items(task_id: str, generation_id: str, labels: list[str]) -> list[str]:
    created_at = now_iso()
    ids = []
    with connect() as conn:
        for index, label in enumerate(labels, start=1):
            item_id = _run_item_id(generation_id, index)
            ids.append(item_id)
            conn.execute(
                """
                INSERT OR IGNORE INTO task_run_items
                    (id, task_id, generation_id, label, status, attempt_count, retry_count,
                     active_slot, error_message, created_at, started_at, completed_at, updated_at)
                VALUES (?, ?, ?, ?, 'queued', 0, 0, NULL, NULL, ?, NULL, NULL, ?)
                """,
                (item_id, task_id, generation_id, label, created_at, created_at),
            )
    _refresh_task_runtime(task_id)
    return ids


def _generation_run_labels(row) -> list[str]:
    if row["task_type"] == "batch_image":
        return [row["product_original_name"]]
    return [f"生成图 {index}" for index in range(1, row["requested_count"] + 1)]


def _pending_run_item_ids(generation_id: str, limit: int) -> list[str]:
    if limit <= 0:
        return []
    with connect() as conn:
        rows = conn.execute(
            """
            SELECT id
            FROM task_run_items
            WHERE generation_id = ? AND status != 'completed'
            ORDER BY created_at ASC
            LIMIT ?
            """,
            (generation_id, limit),
        ).fetchall()
    return [row["id"] for row in rows]


def _mark_existing_run_items_completed(task_id: str, generation_id: str, completed_count: int) -> None:
    if completed_count <= 0:
        return
    completed_at = now_iso()
    with connect() as conn:
        rows = conn.execute(
            """
            SELECT id
            FROM task_run_items
            WHERE generation_id = ?
            ORDER BY created_at ASC
            LIMIT ?
            """,
            (generation_id, completed_count),
        ).fetchall()
        for row in rows:
            conn.execute(
                """
                UPDATE task_run_items
                SET status = 'completed',
                    active_slot = NULL,
                    error_message = NULL,
                    completed_at = COALESCE(completed_at, ?),
                    updated_at = ?
                WHERE id = ? AND status != 'completed'
                """,
                (completed_at, completed_at, row["id"]),
            )
    _refresh_task_runtime(task_id)


def _run_item_status(
    task_id: str,
    item_id: str,
    status: str,
    *,
    active_slot: int | None = None,
    error_message: str | None = None,
) -> None:
    updated_at = now_iso()
    started_at_sql = "started_at = COALESCE(started_at, ?), " if status in ACTIVE_RUN_STATUSES else ""
    completed_at_sql = "completed_at = ?, " if status in {"completed", "failed", "stopped"} else ""
    active_slot_value = active_slot if status in ACTIVE_RUN_STATUSES else None
    values: list = []
    if status in ACTIVE_RUN_STATUSES:
        values.append(updated_at)
    if status in {"completed", "failed", "stopped"}:
        values.append(updated_at)
    values.extend([status, active_slot_value, error_message, updated_at, item_id])
    with connect() as conn:
        conn.execute(
            f"""
            UPDATE task_run_items
            SET {started_at_sql}{completed_at_sql}
                status = ?, active_slot = ?, error_message = ?, updated_at = ?
            WHERE id = ?
            """,
            values,
        )
    _refresh_task_runtime(task_id)


def _record_run_attempt(task_id: str, item_id: str, active_slot: int, attempt: int) -> None:
    status = "processing" if attempt == 0 else "retrying"
    updated_at = now_iso()
    with connect() as conn:
        conn.execute(
            """
            UPDATE task_run_items
            SET status = ?,
                attempt_count = attempt_count + 1,
                active_slot = ?,
                error_message = NULL,
                started_at = COALESCE(started_at, ?),
                updated_at = ?
            WHERE id = ?
            """,
            (status, active_slot, updated_at, updated_at, item_id),
        )
    _refresh_task_runtime(task_id)


def _record_run_retry(task_id: str, item_id: str, active_slot: int, error_message: str) -> None:
    updated_at = now_iso()
    with connect() as conn:
        conn.execute(
            """
            UPDATE task_run_items
            SET status = 'retrying',
                retry_count = retry_count + 1,
                active_slot = ?,
                error_message = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (active_slot, error_message, updated_at, item_id),
        )
    _refresh_task_runtime(task_id)


def _finalize_open_run_items(task_id: str, status: str, error_message: str | None = None) -> None:
    completed_at = now_iso()
    with connect() as conn:
        conn.execute(
            """
            UPDATE task_run_items
            SET status = ?,
                active_slot = NULL,
                error_message = COALESCE(?, error_message),
                completed_at = COALESCE(completed_at, ?),
                updated_at = ?
            WHERE task_id = ? AND status IN ('queued', 'processing', 'retrying')
            """,
            (status, error_message, completed_at, completed_at, task_id),
        )
    _refresh_task_runtime(task_id)


def _set_batch_item_status(generation_id: str, status: str, error_message: str | None = None) -> None:
    with connect() as conn:
        conn.execute(
            "UPDATE batch_process_items SET status = ?, error_message = ? WHERE generation_id = ?",
            (status, error_message, generation_id),
        )


def _mark_task_stopped(task_id: str) -> None:
    completed_at = now_iso()
    with connect() as conn:
        conn.execute(
            """
            UPDATE generations
            SET status = 'stopped', completed_at = ?
            WHERE task_id = ? AND status IN ('queued', 'processing')
            """,
            (completed_at, task_id),
        )
        conn.execute(
            """
            UPDATE batch_process_items
            SET status = 'stopped', error_message = NULL
            WHERE task_id = ? AND status IN ('queued', 'processing')
            """,
            (task_id,),
        )
        conn.execute(
            "UPDATE tasks SET status = 'stopped', active_workers = 0, completed_at = ?, updated_at = ? WHERE id = ?",
            (completed_at, completed_at, task_id),
        )
    _finalize_open_run_items(task_id, "stopped")
    _recount_task(task_id)


def _finish_task_from_generations(task_id: str) -> None:
    final_status = "completed"
    final_message = None
    with connect() as conn:
        failed_items = conn.execute(
            "SELECT COUNT(*) AS total FROM generations WHERE task_id = ? AND status = 'failed'",
            (task_id,),
        ).fetchone()["total"]
        completed_items = conn.execute(
            "SELECT COUNT(*) AS total FROM generations WHERE task_id = ? AND status = 'completed'",
            (task_id,),
        ).fetchone()["total"]
        total_items = conn.execute(
            "SELECT COUNT(*) AS total FROM generations WHERE task_id = ?",
            (task_id,),
        ).fetchone()["total"]
        if completed_items == 0 and failed_items:
            final_status = "failed"
            first_error = conn.execute(
                """
                SELECT error_message
                FROM generations
                WHERE task_id = ? AND status = 'failed' AND error_message IS NOT NULL
                ORDER BY completed_at ASC
                LIMIT 1
                """,
                (task_id,),
            ).fetchone()
            final_message = (
                first_error["error_message"]
                if first_error and first_error["error_message"]
                else "图片生成失败，请检查 API 配置或稍后再试。"
            )
        elif failed_items and completed_items < total_items:
            final_status = "partial"
            final_message = "部分图片未完成。"
        conn.execute(
            """
            UPDATE tasks
            SET status = ?, error_message = ?, active_workers = 0, completed_at = ?, updated_at = ?
            WHERE id = ?
            """,
            (final_status, final_message, now_iso(), now_iso(), task_id),
        )
    _refresh_task_runtime(task_id)
    _recount_task(task_id)


async def _create_single_with_retries(
    task_id: str,
    run_item_id: str,
    active_slot: int,
    channel: dict,
    input_paths: list[Path],
    prompt: str,
    quality: str,
    output_size: str,
) -> list[dict]:
    last_error = "图片生成失败，请稍后再试。"
    for attempt in range(MAX_GENERATION_RETRIES + 1):
        _record_run_attempt(task_id, run_item_id, active_slot, attempt)
        try:
            return await create_image_edit_batch(channel, input_paths[0], input_paths[1:], prompt, 1, quality, output_size)
        except Exception as exc:
            last_error = exc.message if isinstance(exc, UserFacingError) else "图片生成失败，请稍后再试。"
            if attempt >= MAX_GENERATION_RETRIES:
                raise UserFacingError(last_error) from exc
            _record_run_retry(task_id, run_item_id, active_slot, last_error)
            await asyncio.sleep(1.5 * (attempt + 1))
    raise UserFacingError(last_error)


async def _save_generated_items(generation_id: str, generated: list[dict], remaining: int) -> list[dict]:
    saved_rows = []
    for item in generated[:remaining]:
        image_id = uuid4().hex
        if item.get("b64_json"):
            output_path = save_output_from_base64(item["b64_json"], image_id)
        elif item.get("image_base64"):
            output_path = save_output_from_base64(item["image_base64"], image_id)
        elif item.get("url"):
            content, suffix = await download_generated_url(item["url"])
            output_path = save_output_from_bytes(content, image_id, suffix)
        else:
            continue
        image_row = {
            "id": image_id,
            "generation_id": generation_id,
            "filename": Path(output_path).name,
            "storage_path": str(output_path),
            "created_at": now_iso(),
        }
        with connect() as conn:
            conn.execute(
                """
                INSERT INTO generated_images
                    (id, generation_id, filename, storage_path, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    image_row["id"],
                    image_row["generation_id"],
                    image_row["filename"],
                    image_row["storage_path"],
                    image_row["created_at"],
                ),
            )
        saved_rows.append(image_row)
    return saved_rows


async def _generate_images_concurrently(
    task_id: str,
    generation_id: str,
    channel: dict,
    input_paths: list[Path],
    prompt: str,
    requested_count: int,
    quality: str,
    output_size: str,
    run_item_ids: list[str],
    update_task_concurrency: bool = True,
) -> tuple[list[dict], str | None, bool]:
    concurrency = min(_concurrency_limit(channel), requested_count)
    next_index = 0
    image_rows: list[dict] = []
    first_error: str | None = None
    pending: dict[asyncio.Task, str] = {}

    def launch_next() -> None:
        nonlocal next_index
        if next_index >= requested_count or next_index >= len(run_item_ids):
            return
        run_item_id = run_item_ids[next_index]
        active_slot = (next_index % max(concurrency, 1)) + 1
        pending[
            asyncio.create_task(
                _create_single_with_retries(
                    task_id,
                    run_item_id,
                    active_slot,
                    channel,
                    input_paths,
                    prompt,
                    quality,
                    output_size,
                )
            )
        ] = run_item_id
        next_index += 1

    def cancel_pending(status: str = "stopped") -> None:
        for pending_task, run_item_id in pending.items():
            pending_task.cancel()
            _run_item_status(task_id, run_item_id, status)

    for run_item_id in run_item_ids:
        _run_item_status(task_id, run_item_id, "queued")

    if not run_item_ids:
        return image_rows, first_error, False

    if update_task_concurrency:
        _set_task_concurrency(task_id, concurrency)

    for _ in range(concurrency):
        launch_next()

    try:
        while pending:
            done, active = await asyncio.wait(pending, return_when=asyncio.FIRST_COMPLETED)
            task_items = pending
            pending = {task: task_items[task] for task in active}
            for task in done:
                run_item_id = task_items[task]
                if _is_stop_requested(task_id):
                    cancel_pending()
                    await asyncio.gather(*pending, return_exceptions=True)
                    _run_item_status(task_id, run_item_id, "stopped")
                    return image_rows, first_error, True
                try:
                    remaining = requested_count - len(image_rows)
                    saved = await _save_generated_items(generation_id, task.result(), remaining)
                    if saved:
                        image_rows.extend(saved)
                        _run_item_status(task_id, run_item_id, "completed")
                    else:
                        raise UserFacingError("本次没有返回可用图片。")
                    _recount_task(task_id)
                except Exception as exc:
                    message = exc.message if isinstance(exc, UserFacingError) else "图片生成失败，请稍后再试。"
                    _run_item_status(task_id, run_item_id, "failed", error_message=message)
                    if not first_error:
                        first_error = message

                if not _is_stop_requested(task_id) and len(image_rows) < requested_count:
                    launch_next()

            if _is_stop_requested(task_id):
                cancel_pending()
                await asyncio.gather(*pending, return_exceptions=True)
                return image_rows, first_error, True
    except asyncio.CancelledError:
        cancel_pending()
        await asyncio.gather(*pending, return_exceptions=True)
        raise

    return image_rows, first_error, False


async def _process_generation(
    task_id: str,
    row,
    channel: dict,
    sync_batch_item: bool = False,
) -> tuple[str, str | None]:
    generation_id = row["id"]
    existing_count = _generated_count(generation_id)
    remaining_count = max(0, row["requested_count"] - existing_count)
    run_item_ids = _ensure_run_items(task_id, generation_id, _generation_run_labels(row))
    _mark_existing_run_items_completed(task_id, generation_id, existing_count)
    if remaining_count <= 0:
        with connect() as conn:
            conn.execute(
                """
                UPDATE generations
                SET status = 'completed',
                    error_message = NULL,
                    completed_at = COALESCE(completed_at, ?)
                WHERE id = ?
                """,
                (now_iso(), generation_id),
            )
        if sync_batch_item:
            _set_batch_item_status(generation_id, "completed")
        for run_item_id in run_item_ids:
            _run_item_status(task_id, run_item_id, "completed")
        _recount_task(task_id)
        return "completed", None

    with connect() as conn:
        conn.execute(
            "UPDATE generations SET status = 'processing', error_message = NULL WHERE id = ?",
            (generation_id,),
        )
    if sync_batch_item:
        _set_batch_item_status(generation_id, "processing")

    try:
        generation_channel = {**channel, "model": row["model"] or channel["model"]}
        input_paths = [Path(path) for path in generation_input_paths(row)]
        if not input_paths:
            raise UserFacingError("请先上传产品图片。")
        active_run_item_ids = _pending_run_item_ids(generation_id, remaining_count)
        image_rows, first_error, was_stopped = await _generate_images_concurrently(
            task_id,
            generation_id,
            generation_channel,
            input_paths,
            row["prompt"],
            remaining_count,
            row["quality"],
            row["output_size"],
            active_run_item_ids,
            not sync_batch_item,
        )
        if was_stopped:
            completed_at = now_iso()
            with connect() as conn:
                conn.execute(
                    "UPDATE generations SET status = 'stopped', completed_at = ? WHERE id = ?",
                    (completed_at, generation_id),
                )
            if sync_batch_item:
                _set_batch_item_status(generation_id, "stopped")
            _finalize_open_run_items(task_id, "stopped")
            _recount_task(task_id)
            return "stopped", None
        if len(image_rows) < remaining_count:
            raise UserFacingError(first_error or "本次没有返回可用图片。")
        with connect() as conn:
            conn.execute(
                "UPDATE generations SET status = 'completed', error_message = NULL, completed_at = ? WHERE id = ?",
                (now_iso(), generation_id),
            )
        if sync_batch_item:
            _set_batch_item_status(generation_id, "completed")
        _recount_task(task_id)
        return "completed", None
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        message = exc.message if isinstance(exc, UserFacingError) else "图片生成失败，请稍后再试。"
        with connect() as conn:
            conn.execute(
                """
                UPDATE generations
                SET status = 'failed', error_message = ?, completed_at = ?
                WHERE id = ?
                """,
                (message, now_iso(), generation_id),
            )
        if sync_batch_item:
            _set_batch_item_status(generation_id, "failed", message)
        for run_item_id in _pending_run_item_ids(generation_id, remaining_count):
            _run_item_status(task_id, run_item_id, "failed", error_message=message)
        _recount_task(task_id)
        return "failed", message


async def _run_batch_image_task(task_id: str, channel: dict, generation_rows: list) -> None:
    generation_rows = [
        row for row in generation_rows
        if _generated_count(row["id"]) < row["requested_count"]
    ]
    if not generation_rows:
        _finish_task_from_generations(task_id)
        return
    concurrency = min(_concurrency_limit(channel), len(generation_rows))
    _set_task_concurrency(task_id, concurrency)
    next_index = 0
    pending: dict[asyncio.Task, object] = {}

    def launch_next() -> None:
        nonlocal next_index
        if _is_stop_requested(task_id):
            return
        while next_index < len(generation_rows) and len(pending) < concurrency:
            row = generation_rows[next_index]
            next_index += 1
            pending[asyncio.create_task(_process_generation(task_id, row, channel, True))] = row

    launch_next()
    while pending:
        if _is_stop_requested(task_id):
            for task in pending:
                task.cancel()
            await asyncio.gather(*pending, return_exceptions=True)
            _mark_task_stopped(task_id)
            return

        task_rows = pending
        done, active = await asyncio.wait(
            task_rows,
            timeout=BATCH_STOP_POLL_SECONDS,
            return_when=asyncio.FIRST_COMPLETED,
        )
        pending = {task: task_rows[task] for task in active}
        for task in done:
            try:
                status, _ = task.result()
            except asyncio.CancelledError:
                _mark_task_stopped(task_id)
                return
            except Exception:
                row = task_rows.get(task)
                if row is not None:
                    generation_id = row["id"]
                    message = "图片生成失败，请稍后再试。"
                    with connect() as conn:
                        conn.execute(
                            """
                            UPDATE generations
                            SET status = 'failed', error_message = ?, completed_at = ?
                            WHERE id = ?
                            """,
                            (message, now_iso(), generation_id),
                        )
                    _set_batch_item_status(generation_id, "failed", message)
                    for run_item_id in _pending_run_item_ids(generation_id, 1):
                        _run_item_status(task_id, run_item_id, "failed", error_message=message)
                    _recount_task(task_id)
                continue
            if status == "stopped":
                for active_task in pending:
                    active_task.cancel()
                await asyncio.gather(*pending, return_exceptions=True)
                _mark_task_stopped(task_id)
                return

        launch_next()

    if _is_stop_requested(task_id):
        _mark_task_stopped(task_id)
        return
    _finish_task_from_generations(task_id)


async def run_task(task_id: str) -> None:
    task = _get_task(task_id)
    if not task:
        return

    with connect() as conn:
        channel_row = conn.execute(
            "SELECT * FROM api_channels WHERE id = ? AND user_id = ?",
            (task["channel_id"], task["user_id"]),
        ).fetchone()
        generation_rows = conn.execute(
            "SELECT * FROM generations WHERE task_id = ? ORDER BY sort_order ASC, created_at ASC",
            (task_id,),
        ).fetchall()
        conn.execute(
            "UPDATE tasks SET status = 'running', started_at = ?, error_message = NULL, updated_at = ? WHERE id = ?",
            (now_iso(), now_iso(), task_id),
        )

    if not channel_row:
        with connect() as conn:
            conn.execute(
                """
                UPDATE tasks
                SET status = 'failed', error_message = ?, completed_at = ?, updated_at = ?
                WHERE id = ?
                """,
                ("API 配置不可用，请重新选择配置。", now_iso(), now_iso(), task_id),
            )
        return

    channel = row_to_channel(channel_row, include_secret=True)
    remaining_items = sum(
        max(0, row["requested_count"] - _generated_count(row["id"]))
        for row in generation_rows
    )
    _reset_task_runtime(task_id, min(_concurrency_limit(channel), max(remaining_items, 1)))

    try:
        if task["task_type"] == "batch_image":
            await _run_batch_image_task(task_id, channel, generation_rows)
            return

        for row in generation_rows:
            if _is_stop_requested(task_id):
                _mark_task_stopped(task_id)
                return

            status, _ = await _process_generation(task_id, row, channel)
            if status == "stopped":
                _mark_task_stopped(task_id)
                return

        _finish_task_from_generations(task_id)
    finally:
        RUNNING_TASKS.pop(task_id, None)


def start_task(task_id: str) -> None:
    if task_id in RUNNING_TASKS:
        return
    RUNNING_TASKS[task_id] = asyncio.create_task(run_task(task_id))
