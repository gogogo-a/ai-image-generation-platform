from __future__ import annotations

import asyncio
from contextlib import ExitStack
from pathlib import Path
from urllib.parse import urlparse
import mimetypes

import httpx

from .storage import UserFacingError


def normalize_quality(value: str | None) -> str:
    mapping = {
        "standard": "medium",
        "hd": "high",
        "auto": "auto",
        "low": "low",
        "medium": "medium",
        "high": "high",
    }
    return mapping.get((value or "auto").strip(), "auto")


def _endpoint(base_url: str) -> str:
    clean = base_url.rstrip("/")
    if clean.endswith("/v1"):
        return f"{clean}/images/edits"
    return f"{clean}/v1/images/edits"


def chat_endpoint(base_url: str) -> str:
    clean = base_url.rstrip("/")
    if clean.endswith("/v1"):
        return f"{clean}/chat/completions"
    return f"{clean}/v1/chat/completions"


def _content_type(path: Path) -> str:
    content_type, _ = mimetypes.guess_type(path.name)
    return content_type or "image/png"


def split_batches(total: int, size: int) -> list[int]:
    result = []
    remaining = total
    while remaining > 0:
        current = min(size, remaining)
        result.append(current)
        remaining -= current
    return result


def _message_from_payload(payload: dict | None) -> str | None:
    if not isinstance(payload, dict):
        return None
    error = payload.get("error")
    if isinstance(error, dict):
        message = error.get("message")
        if isinstance(message, str) and message.strip():
            return message.strip()
    if isinstance(error, str) and error.strip():
        return error.strip()
    for key in ("message", "msg", "detail"):
        message = payload.get(key)
        if isinstance(message, str) and message.strip():
            return message.strip()
    return None


def _friendly_message(message: str | None) -> str:
    if not message:
        return "图片生成失败，请检查 API 配置或稍后再试。"
    if "image.pytn.blog" in message:
        return "图片接口需要使用图片专用域名，请稍后重试。"
    if message == "openai_error":
        return "图片生成服务暂时失败，请降低并发请求数后重试。"
    if message == "Upstream request failed":
        return "图片生成服务暂时失败，请稍后重试。"
    return message[:160]


async def _call_edit(
    channel: dict,
    input_paths: list[Path],
    prompt: str,
    count: int,
    image_field_style: str,
    quality: str = "auto",
    size: str = "1024x1024",
) -> list[dict]:
    field_name = "image[]" if image_field_style == "array" and len(input_paths) > 1 else "image"
    files = []
    with ExitStack() as stack:
        for path in input_paths:
            files.append(
                (
                    field_name,
                    (path.name, stack.enter_context(path.open("rb")), _content_type(path)),
                )
            )
        data = {
            "model": channel["model"],
            "prompt": prompt,
            "size": size,
            "n": str(count),
            "quality": normalize_quality(quality),
        }
        headers = {"Authorization": f"Bearer {channel['api_key']}"}
        try:
            async with httpx.AsyncClient(timeout=180) as client:
                response = await client.post(
                    _endpoint(channel["base_url"]),
                    headers=headers,
                    data=data,
                    files=files,
                )
        except httpx.HTTPError as exc:
            raise UserFacingError("图片生成失败，请检查 API 配置或稍后再试。") from exc

    try:
        payload = response.json()
    except ValueError as exc:
        raise UserFacingError("图片生成失败，请稍后再试。") from exc

    if response.status_code >= 400:
        raise UserFacingError(_friendly_message(_message_from_payload(payload)))

    data_list = payload.get("data")
    if not isinstance(data_list, list) or not data_list:
        raise UserFacingError(_friendly_message(_message_from_payload(payload)) or "本次没有返回可用图片。")
    return data_list


async def create_image_edits(
    channel: dict,
    product_path: Path,
    example_paths: list[Path],
    prompt: str,
    count: int,
    quality: str = "auto",
    size: str = "1024x1024",
) -> list[dict]:
    batch_size = max(1, min(int(channel.get("max_batch_size") or 5), 10))
    input_paths = [product_path, *example_paths]
    batch_counts = split_batches(count, batch_size)

    async def run_batch(batch_count: int) -> list[dict]:
        try:
            return await _call_edit(channel, input_paths, prompt, batch_count, "array", quality, size)
        except UserFacingError:
            if len(input_paths) <= 1:
                raise
            return await _call_edit(channel, input_paths, prompt, batch_count, "repeat", quality, size)

    results = await asyncio.gather(*(run_batch(batch_count) for batch_count in batch_counts))
    return [item for batch in results for item in batch]


async def create_image_edit_batch(
    channel: dict,
    product_path: Path,
    example_paths: list[Path],
    prompt: str,
    count: int,
    quality: str = "auto",
    size: str = "1024x1024",
) -> list[dict]:
    input_paths = [product_path, *example_paths]
    try:
        return await _call_edit(channel, input_paths, prompt, count, "array", quality, size)
    except UserFacingError:
        if len(input_paths) <= 1:
            raise
        return await _call_edit(channel, input_paths, prompt, count, "repeat", quality, size)


async def download_generated_url(url: str) -> tuple[bytes, str]:
    parsed = urlparse(url)
    suffix = Path(parsed.path).suffix.lower() or ".png"
    try:
        async with httpx.AsyncClient(timeout=120) as client:
            response = await client.get(url)
            response.raise_for_status()
    except httpx.HTTPError as exc:
        raise UserFacingError("生成图片下载失败。") from exc
    return response.content, suffix
