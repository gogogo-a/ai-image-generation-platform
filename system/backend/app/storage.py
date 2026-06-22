from __future__ import annotations

import base64
from pathlib import Path
import re
from typing import Iterable
from uuid import uuid4

from fastapi import UploadFile
from PIL import Image, ImageOps


BACKEND_ROOT = Path(__file__).resolve().parents[1]
STORAGE_ROOT = BACKEND_ROOT / "storage"
UPLOAD_DIR = STORAGE_ROOT / "uploads"
EXAMPLE_DIR = STORAGE_ROOT / "examples"
OUTPUT_DIR = STORAGE_ROOT / "outputs"
THUMBNAIL_DIR = STORAGE_ROOT / "thumbnails"

ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
ALLOWED_MIME_TYPES = {"image/jpeg", "image/png", "image/webp"}
MAX_FILE_SIZE = 50 * 1024 * 1024


class UserFacingError(Exception):
    def __init__(self, message: str):
        self.message = message
        super().__init__(message)


def ensure_storage() -> None:
    for path in (UPLOAD_DIR, EXAMPLE_DIR, OUTPUT_DIR, THUMBNAIL_DIR):
        path.mkdir(parents=True, exist_ok=True)


def _safe_suffix(filename: str | None) -> str:
    suffix = Path(filename or "").suffix.lower()
    return suffix if suffix in ALLOWED_EXTENSIONS else ".png"


def _safe_name(filename: str | None) -> str:
    if not filename:
        return "image"
    stem = Path(filename).stem
    stem = re.sub(r"[^a-zA-Z0-9._-]+", "-", stem).strip("-")
    return stem[:48] or "image"


async def save_upload(upload: UploadFile, folder: Path) -> Path:
    ensure_storage()
    suffix = _safe_suffix(upload.filename)
    if suffix not in ALLOWED_EXTENSIONS or upload.content_type not in ALLOWED_MIME_TYPES:
        raise UserFacingError("仅支持 JPG、PNG、WEBP 图片。")

    content = await upload.read()
    if len(content) == 0:
        raise UserFacingError("上传的图片为空。")
    if len(content) > MAX_FILE_SIZE:
        raise UserFacingError("单张图片不能超过 50MB。")

    filename = f"{uuid4().hex}-{_safe_name(upload.filename)}{suffix}"
    path = folder / filename
    path.write_bytes(content)
    try:
        ensure_thumbnail(path)
    except Exception:
        pass
    return path


def save_output_from_base64(value: str, image_id: str) -> Path:
    ensure_storage()
    path = OUTPUT_DIR / f"{image_id}.png"
    try:
        path.write_bytes(base64.b64decode(value))
    except Exception as exc:
        raise UserFacingError("生成图片保存失败。") from exc
    ensure_thumbnail(path)
    return path


def save_output_from_bytes(value: bytes, image_id: str, suffix: str = ".png") -> Path:
    ensure_storage()
    if suffix.lower() not in ALLOWED_EXTENSIONS:
        suffix = ".png"
    path = OUTPUT_DIR / f"{image_id}{suffix}"
    path.write_bytes(value)
    ensure_thumbnail(path)
    return path


def thumbnail_path_for(source_path: Path) -> Path:
    return THUMBNAIL_DIR / f"{source_path.stem}.webp"


def existing_thumbnail_path_for(source_path: Path) -> Path:
    return thumbnail_path_for(source_path)


def ensure_thumbnail(source_path: Path) -> Path:
    ensure_storage()
    thumbnail_path = thumbnail_path_for(source_path)
    if thumbnail_path.exists():
        return thumbnail_path
    with Image.open(source_path) as image:
        image = ImageOps.exif_transpose(image)
        image.thumbnail((320, 320), Image.Resampling.LANCZOS)
        if image.mode not in {"RGB", "RGBA"}:
            image = image.convert("RGB")
        if image.mode == "RGBA":
            background = Image.new("RGB", image.size, (255, 255, 255))
            background.paste(image, mask=image.getchannel("A"))
            image = background
        image.save(thumbnail_path, format="WEBP", quality=72, method=6)
    return thumbnail_path


def delete_paths(paths: Iterable[Path]) -> None:
    for path in paths:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass
