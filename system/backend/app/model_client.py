from __future__ import annotations

import json
from typing import Any

import httpx

from .database import DEFAULT_MODEL, DEFAULT_TEXT_MODEL, normalize_channel_models
from .storage import UserFacingError


IMAGE_HINTS = (
    "gpt-image",
    "image",
    "images",
    "dall-e",
    "dalle",
    "imagen",
    "flux",
    "stable-diffusion",
    "sdxl",
    "midjourney",
    "txt2img",
    "img2img",
)
TEXT_HINTS = (
    "gpt-",
    "o1",
    "o3",
    "o4",
    "o5",
    "claude",
    "gemini",
    "deepseek",
    "qwen",
    "doubao",
    "moonshot",
    "kimi",
    "grok",
    "llama",
    "mistral",
    "chatglm",
    "glm",
    "ernie",
    "yi-",
)


def models_endpoint(base_url: str) -> str:
    clean = base_url.rstrip("/")
    if clean.endswith("/v1"):
        return f"{clean}/models"
    return f"{clean}/v1/models"


def _collect_text(value: Any) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        return " ".join(_collect_text(item) for item in value.values())
    if isinstance(value, list):
        return " ".join(_collect_text(item) for item in value)
    return ""


def infer_model_type(item: dict, model_id: str) -> str:
    metadata = " ".join(
        _collect_text(item.get(key))
        for key in ("type", "mode", "model_type", "category", "capabilities", "modalities", "owned_by")
    ).lower()
    name = model_id.lower()
    combined = f"{metadata} {name}"
    if any(hint in combined for hint in IMAGE_HINTS):
        return "image"
    if any(hint in combined for hint in TEXT_HINTS):
        return "text"
    if any(word in metadata for word in ("chat", "completion", "language", "llm", "text")):
        return "text"
    return "unknown"


def normalize_models_payload(payload: Any) -> list[dict]:
    raw_items = []
    if isinstance(payload, dict):
        data = payload.get("data")
        if isinstance(data, list):
            raw_items = data
        elif isinstance(payload.get("models"), list):
            raw_items = payload["models"]
        elif isinstance(payload.get("items"), list):
            raw_items = payload["items"]
    elif isinstance(payload, list):
        raw_items = payload

    result = []
    seen = set()
    for item in raw_items:
        if isinstance(item, str):
            model_id = item.strip()
            model_type = infer_model_type({}, model_id)
        elif isinstance(item, dict):
            model_id = str(item.get("id") or item.get("name") or item.get("model") or "").strip()
            model_type = infer_model_type(item, model_id)
        else:
            continue
        if not model_id or model_id in seen:
            continue
        seen.add(model_id)
        result.append({"id": model_id, "type": model_type})
    return normalize_channel_models(result)


def choose_default_model(models: list[dict], model_type: str, preferred: str) -> str:
    candidates = [item["id"] for item in models if item.get("type") == model_type]
    if preferred in candidates:
        return preferred
    return candidates[0] if candidates else preferred


async def fetch_models(base_url: str, api_key: str) -> dict:
    headers = {"Authorization": f"Bearer {api_key}"}
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            response = await client.get(models_endpoint(base_url), headers=headers)
    except httpx.HTTPError as exc:
        raise UserFacingError("模型列表获取失败，请检查地址和密钥。") from exc

    try:
        payload = response.json()
    except json.JSONDecodeError as exc:
        raise UserFacingError("模型列表获取失败，请检查地址和密钥。") from exc

    if response.status_code >= 400:
        raise UserFacingError("模型列表获取失败，请检查地址和密钥。")

    models = normalize_models_payload(payload)
    if not models:
        raise UserFacingError("没有获取到可用模型。")
    return {
        "items": models,
        "model": choose_default_model(models, "image", DEFAULT_MODEL),
        "text_model": choose_default_model(models, "text", DEFAULT_TEXT_MODEL),
    }
