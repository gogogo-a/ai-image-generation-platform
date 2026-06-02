from __future__ import annotations

import json
from collections.abc import AsyncIterator

import httpx

from .image_client import chat_endpoint
from .storage import UserFacingError


def _message_from_payload(payload: dict | None) -> str | None:
    if not isinstance(payload, dict):
        return None
    error = payload.get("error")
    if isinstance(error, dict) and isinstance(error.get("message"), str):
        return error["message"].strip()
    if isinstance(error, str):
        return error.strip()
    message = payload.get("message") or payload.get("detail")
    return message.strip() if isinstance(message, str) else None


def _friendly_message(message: str | None) -> str:
    if not message:
        return "标题生成失败，请检查 API 配置后重试。"
    if "model" in message.lower():
        return "标题生成模型不可用，请切换模型后重试。"
    return message[:160]


def _content_from_value(value) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        parts = []
        for item in value:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict):
                text = item.get("text") or item.get("content")
                if isinstance(text, str):
                    parts.append(text)
        return "".join(parts)
    return ""


def _content_from_choice(choice: dict) -> tuple[str, str]:
    delta = choice.get("delta") or {}
    content = _content_from_value(delta.get("content"))
    if content:
        return content, ""
    reasoning = _content_from_value(delta.get("reasoning_content"))
    if reasoning:
        return "", reasoning
    message = choice.get("message") or {}
    return _content_from_value(message.get("content")), ""


def _content_from_payload(payload: dict) -> tuple[str, str]:
    choices = payload.get("choices")
    if isinstance(choices, list) and choices:
        content, reasoning = _content_from_choice(choices[0])
        if content or reasoning:
            return content, reasoning

    for key in ("delta", "content", "text", "message"):
        content = _content_from_value(payload.get(key))
        if content:
            return content, ""

    output = payload.get("output")
    if isinstance(output, list):
        return _content_from_value([
            part
            for item in output
            if isinstance(item, dict)
            for part in item.get("content", [])
        ]), ""
    return "", ""


def _decode_stream_events(buffer: str) -> tuple[list[str], str]:
    parts = buffer.split("\n\n")
    return parts[:-1], parts[-1]


def _content_from_sse_event(event: str) -> tuple[str, str]:
    data_lines = [
        line[5:].lstrip()
        for line in event.split("\n")
        if line.startswith("data:")
    ]
    raw = "\n".join(data_lines).strip()
    if not raw or raw == "[DONE]":
        return "", ""
    try:
        item = json.loads(raw)
    except ValueError:
        return "", ""
    return _content_from_payload(item) if isinstance(item, dict) else ("", "")


def _iter_text_chunks(text: str, size: int = 8):
    for index in range(0, len(text), size):
        yield text[index:index + size]


def _with_reasoning(payload: dict, model: str, thinking_mode: str) -> dict:
    if thinking_mode != "thinking":
        return payload
    if not (model.startswith("gpt-5") or model.startswith("o")):
        return payload
    return {**payload, "reasoning_effort": "medium"}


def _payload_text(payload: dict | list | None) -> str:
    if isinstance(payload, dict):
        content, _ = _content_from_payload(payload)
        if content:
            return content
        data = payload.get("data")
        if isinstance(data, dict):
            return _payload_text(data)
        if isinstance(data, list):
            return "".join(_payload_text(item) for item in data)
    if isinstance(payload, list):
        return "".join(_payload_text(item) for item in payload)
    return ""


async def _yield_json_response(response: httpx.Response) -> AsyncIterator[str]:
    try:
        data = json.loads((await response.aread()).decode("utf-8"))
    except Exception as exc:
        raise UserFacingError("标题生成失败，请检查 API 配置后重试。") from exc
    content = _payload_text(data)
    if not content:
        raise UserFacingError(_friendly_message(_message_from_payload(data)))
    for chunk in _iter_text_chunks(content):
        yield chunk


async def _stream_payload(channel: dict, payload: dict):
    headers = {
        "Authorization": f"Bearer {channel['api_key']}",
        "Content-Type": "application/json",
        "Accept": "text/event-stream",
    }
    async with httpx.AsyncClient(timeout=None) as client:
        async with client.stream(
            "POST",
            chat_endpoint(channel["base_url"]),
            headers=headers,
            json=payload,
        ) as response:
            if response.status_code >= 400:
                try:
                    error_payload = await response.aread()
                    data = json.loads(error_payload.decode("utf-8"))
                except Exception:
                    data = None
                raise UserFacingError(_friendly_message(_message_from_payload(data)))

            buffer = ""
            raw_response = ""
            has_stream_content = False
            async for text in response.aiter_text():
                buffer += text.replace("\r\n", "\n")
                raw_response += text
                events, buffer = _decode_stream_events(buffer)
                for event in events:
                    content, reasoning = _content_from_sse_event(event)
                    if content or reasoning:
                        has_stream_content = True
                        yield content, reasoning
            if buffer.strip():
                content, reasoning = _content_from_sse_event(buffer)
                if content or reasoning:
                    has_stream_content = True
                    yield content, reasoning
            if not has_stream_content:
                try:
                    data = json.loads(raw_response)
                except ValueError as exc:
                    raise UserFacingError("标题生成失败，请检查 API 配置后重试。") from exc
                content = _payload_text(data)
                if not content:
                    raise UserFacingError(_friendly_message(_message_from_payload(data)))
                for chunk in _iter_text_chunks(content):
                    yield chunk, ""


async def stream_chat_completion(channel: dict, messages: list[dict], model: str | None = None, thinking_mode: str = "instant"):
    selected_model = (model or channel.get("text_model") or channel.get("model")).strip()
    payload = {
        "model": selected_model,
        "messages": messages,
        "stream": True,
        "temperature": 0.7,
    }
    payload = _with_reasoning(payload, selected_model, thinking_mode)
    try:
        try:
            async for content, reasoning in _stream_payload(channel, payload):
                yield content, reasoning
        except UserFacingError as exc:
            if "reasoning_effort" not in payload:
                raise
            fallback_payload = {key: value for key, value in payload.items() if key != "reasoning_effort"}
            async for content, reasoning in _stream_payload(channel, fallback_payload):
                yield content, reasoning
    except httpx.HTTPError as exc:
        raise UserFacingError("标题生成失败，请检查 API 配置后重试。") from exc
