from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
from pathlib import Path

from ..database import connect
from ..storage import OUTPUT_DIR, THUMBNAIL_DIR, delete_paths, thumbnail_path_for


def _parse_time(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def _managed_path(path_value: str | None, root: Path) -> Path | None:
    if not path_value:
        return None
    path = Path(path_value)
    try:
        resolved = path.resolve()
        if root.resolve() not in resolved.parents:
            return None
    except OSError:
        return None
    return path


def cleanup_expired_images(now: datetime | None = None) -> dict:
    current = now or datetime.now().astimezone()
    original_cutoff = current - timedelta(days=3)
    thumbnail_cutoff = current - timedelta(days=7)
    original_paths: list[Path] = []
    thumbnail_paths: list[Path] = []

    with connect() as conn:
        rows = conn.execute("SELECT storage_path, created_at FROM generated_images").fetchall()

    for row in rows:
        created = _parse_time(row["created_at"])
        if not created:
            continue
        output_path = _managed_path(row["storage_path"], OUTPUT_DIR)
        if not output_path:
            continue
        if created < original_cutoff:
            original_paths.append(output_path)
        if created < thumbnail_cutoff:
            thumbnail_paths.append(thumbnail_path_for(output_path))

    delete_paths(original_paths)
    delete_paths(thumbnail_paths)
    return {"originals": len(original_paths), "thumbnails": len(thumbnail_paths)}


def _seconds_until_next_midnight() -> float:
    now = datetime.now().astimezone()
    next_midnight = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return max(1.0, (next_midnight - now).total_seconds())


async def retention_loop() -> None:
    while True:
        await asyncio.sleep(_seconds_until_next_midnight())
        cleanup_expired_images()
