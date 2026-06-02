from __future__ import annotations

import json
import asyncio
import re
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse

from ..database import connect, now_iso
from ..dependencies import current_user
from ..schemas import (
    TitleConversationCreate,
    TitleConversationUpdate,
    TitleMessageCreate,
    TitleTemplateCreate,
    TitleTemplateUpdate,
)
from ..services.task_service import ensure_channel, resolve_channel_model
from ..text_client import stream_chat_completion


router = APIRouter(prefix="/api/title", tags=["title"])


def _visible_chunks(text: str, size: int = 6):
    for index in range(0, len(text), size):
        yield text[index:index + size]


def _looks_like_reasoning_preamble(text: str) -> bool:
    cleaned = text.strip().lstrip("*# ").lower()
    return cleaned.startswith((
        "generating ",
        "i'm tasked ",
        "i’m tasked ",
        "i need to ",
        "i want to ",
        "let's ",
        "lets ",
    ))


def _first_answer_index(text: str) -> int:
    match = re.search(r"[\u4e00-\u9fff]", text)
    return match.start() if match else -1


def template_response(row) -> dict:
    return {
        "key": row["key"],
        "user_id": row["user_id"],
        "name": row["name"],
        "prompt": row["prompt"],
        "is_system": bool(row["is_system"]),
        "is_active": bool(row["is_active"]),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def conversation_response(row) -> dict:
    return {
        "id": row["id"],
        "title": row["title"],
        "channel_id": row["channel_id"],
        "message_count": row["message_count"] if "message_count" in row.keys() else 0,
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def message_response(row) -> dict:
    return {
        "id": row["id"],
        "conversation_id": row["conversation_id"],
        "role": row["role"],
        "content": row["content"],
        "reasoning": row["reasoning_content"] if "reasoning_content" in row.keys() else "",
        "template_key": row["template_key"],
        "channel_id": row["channel_id"],
        "created_at": row["created_at"],
    }


def _conversation(conn, conversation_id: str, user: dict):
    row = conn.execute("SELECT * FROM title_conversations WHERE id = ?", (conversation_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="对话不存在。")
    if user["role"] != "admin" and row["user_id"] != user["id"]:
        raise HTTPException(status_code=403, detail="没有权限访问。")
    return row


def _can_manage_template(row, user: dict) -> bool:
    if user["role"] == "admin":
        return True
    return not row["is_system"] and row["user_id"] == user["id"]


def _template(conn, template_key: str, user: dict, active_only: bool = False):
    filters = ["key = ?"]
    params: list = [template_key]
    if active_only:
        filters.append("is_active = 1")
    if user["role"] != "admin":
        filters.append("(is_system = 1 OR user_id = ?)")
        params.append(user["id"])
    row = conn.execute(f"SELECT * FROM title_templates WHERE {' AND '.join(filters)}", params).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="模板不存在。")
    return row


def _append_field(lines: list[str], label: str, value: str) -> None:
    cleaned = (value or "").strip()
    if cleaned:
        lines.append(f"{label}：{cleaned}")


def _has_title_input(payload: TitleMessageCreate) -> bool:
    return any(
        (value or "").strip()
        for value in [
            payload.product_name,
            payload.keywords,
            payload.selling_points,
            payload.specs,
            payload.target_audience,
            payload.content,
            payload.custom_template,
        ]
    )


def build_title_request(payload: TitleMessageCreate) -> str:
    if not _has_title_input(payload):
        raise HTTPException(status_code=400, detail="请输入要发送的内容。")
    has_structured_input = any(
        (value or "").strip()
        for value in [
            payload.product_name,
            payload.keywords,
            payload.selling_points,
            payload.specs,
            payload.target_audience,
            payload.custom_template,
        ]
    )
    if not has_structured_input:
        return payload.content.strip()
    lines = ["请根据以下商品信息处理本次请求。"]
    _append_field(lines, "商品名称", payload.product_name)
    _append_field(lines, "目标平台", payload.platform)
    _append_field(lines, "输出语言", payload.language)
    lines.append(f"标题数量：{payload.title_count} 个")
    _append_field(lines, "核心关键词", payload.keywords)
    _append_field(lines, "产品卖点", payload.selling_points)
    _append_field(lines, "规格参数", payload.specs)
    _append_field(lines, "目标人群或使用场景", payload.target_audience)
    _append_field(lines, "补充要求", payload.content)
    _append_field(lines, "自定义标题模板", payload.custom_template)
    return "\n".join(lines)


def build_system_prompt(template_prompt: str | None, payload: TitleMessageCreate) -> str:
    parts = [
        "你是电商产品标题与文案助手。请结合当前对话上下文回答用户，保留同一对话里的商品信息和用户偏好。",
        "用户要求生成标题时，请严格围绕用户提供的商品信息，不要编造不存在的品牌、认证、材质、规格或功能。",
        f"默认输出语言：{payload.language or '中文'}。默认标题数量：{payload.title_count} 个。",
        "需要生成多个标题时，使用 Markdown 编号列表输出，标题之间不要重复；普通追问按对话方式回答。",
    ]
    if payload.thinking_mode == "thinking":
        parts.append("当前为思考模式，请更完整地分析用户意图、商品定位和标题取舍后再输出。")
    if template_prompt:
        parts.append(template_prompt.strip())
    custom_template = payload.custom_template.strip()
    if custom_template:
        parts.append(f"用户自定义标题模板要求：\n{custom_template}")
    return "\n\n".join(parts)


@router.get("/templates")
def list_templates(user: dict = Depends(current_user)):
    if user["role"] == "admin":
        where = "1 = 1"
        params: list = []
    else:
        where = "is_system = 1 OR user_id = ?"
        params = [user["id"]]
    with connect() as conn:
        rows = conn.execute(
            f"SELECT * FROM title_templates WHERE {where} ORDER BY is_system DESC, updated_at DESC",
            params,
        ).fetchall()
    return {"items": [template_response(row) for row in rows]}


@router.post("/templates")
def create_template(payload: TitleTemplateCreate, user: dict = Depends(current_user)):
    key = f"title_{uuid4().hex}"
    created_at = now_iso()
    with connect() as conn:
        conn.execute(
            """
            INSERT INTO title_templates (key, user_id, name, prompt, is_system, is_active, created_at, updated_at)
            VALUES (?, ?, ?, ?, 0, ?, ?, ?)
            """,
            (key, user["id"], payload.name.strip(), payload.prompt.strip(), 1 if payload.is_active else 0, created_at, created_at),
        )
        row = conn.execute("SELECT * FROM title_templates WHERE key = ?", (key,)).fetchone()
    return {"item": template_response(row)}


@router.put("/templates/{template_key}")
def update_template(template_key: str, payload: TitleTemplateUpdate, user: dict = Depends(current_user)):
    fields = []
    values = []
    if payload.name is not None:
        fields.append("name = ?")
        values.append(payload.name.strip())
    if payload.prompt is not None:
        fields.append("prompt = ?")
        values.append(payload.prompt.strip())
    if payload.is_active is not None:
        fields.append("is_active = ?")
        values.append(1 if payload.is_active else 0)
    if not fields:
        raise HTTPException(status_code=400, detail="没有需要保存的内容。")
    fields.append("updated_at = ?")
    values.append(now_iso())
    values.append(template_key)
    with connect() as conn:
        existing = _template(conn, template_key, user)
        if not _can_manage_template(existing, user):
            raise HTTPException(status_code=403, detail="没有权限访问。")
        conn.execute(f"UPDATE title_templates SET {', '.join(fields)} WHERE key = ?", values)
        row = conn.execute("SELECT * FROM title_templates WHERE key = ?", (template_key,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="模板不存在。")
    return {"item": template_response(row)}


@router.delete("/templates/{template_key}")
def delete_template(template_key: str, user: dict = Depends(current_user)):
    with connect() as conn:
        row = _template(conn, template_key, user)
        if row["is_system"]:
            raise HTTPException(status_code=400, detail="系统模板不能删除。")
        if not _can_manage_template(row, user):
            raise HTTPException(status_code=403, detail="没有权限访问。")
        conn.execute("DELETE FROM title_templates WHERE key = ?", (template_key,))
    return {"ok": True}


@router.get("/conversations")
def list_conversations(user: dict = Depends(current_user)):
    where = "1 = 1" if user["role"] == "admin" or user.get("can_view_all") else "user_id = ?"
    params = [] if where == "1 = 1" else [user["id"]]
    with connect() as conn:
        rows = conn.execute(
            f"""
            SELECT c.*, COUNT(m.id) AS message_count
            FROM title_conversations c
            LEFT JOIN title_messages m ON m.conversation_id = c.id
            WHERE {where}
            GROUP BY c.id
            ORDER BY c.updated_at DESC
            LIMIT 200
            """,
            params,
        ).fetchall()
    return {"items": [conversation_response(row) for row in rows]}


@router.post("/conversations")
def create_conversation(payload: TitleConversationCreate, user: dict = Depends(current_user)):
    conversation_id = uuid4().hex
    created_at = now_iso()
    with connect() as conn:
        conn.execute(
            """
            INSERT INTO title_conversations (id, user_id, title, channel_id, created_at, updated_at)
            VALUES (?, ?, ?, NULL, ?, ?)
            """,
            (conversation_id, user["id"], payload.title.strip(), created_at, created_at),
        )
        row = conn.execute("SELECT * FROM title_conversations WHERE id = ?", (conversation_id,)).fetchone()
    return {"item": conversation_response(row)}


@router.get("/conversations/{conversation_id}")
def get_conversation(conversation_id: str, user: dict = Depends(current_user)):
    with connect() as conn:
        row = _conversation(conn, conversation_id, user)
        messages = conn.execute(
            "SELECT * FROM title_messages WHERE conversation_id = ? ORDER BY created_at ASC",
            (conversation_id,),
        ).fetchall()
    return {"item": conversation_response(row), "messages": [message_response(item) for item in messages]}


@router.put("/conversations/{conversation_id}")
def rename_conversation(conversation_id: str, payload: TitleConversationUpdate, user: dict = Depends(current_user)):
    with connect() as conn:
        _conversation(conn, conversation_id, user)
        conn.execute(
            "UPDATE title_conversations SET title = ?, updated_at = ? WHERE id = ?",
            (payload.title.strip(), now_iso(), conversation_id),
        )
        row = conn.execute("SELECT * FROM title_conversations WHERE id = ?", (conversation_id,)).fetchone()
    return {"item": conversation_response(row)}


@router.delete("/conversations/{conversation_id}")
def delete_conversation(conversation_id: str, user: dict = Depends(current_user)):
    with connect() as conn:
        _conversation(conn, conversation_id, user)
        conn.execute("DELETE FROM title_conversations WHERE id = ?", (conversation_id,))
    return {"ok": True}


@router.post("/conversations/{conversation_id}/messages")
async def create_message(conversation_id: str, payload: TitleMessageCreate, user: dict = Depends(current_user)):
    channel = ensure_channel(payload.channel_id)
    selected_model = resolve_channel_model(channel, payload.text_model, "text")
    created_at = now_iso()
    user_message_id = uuid4().hex
    assistant_message_id = uuid4().hex
    user_content = build_title_request(payload)
    with connect() as conn:
        _conversation(conn, conversation_id, user)
        template = None
        if payload.template_key:
            template = _template(conn, payload.template_key, user, active_only=True)
        prior = conn.execute(
            "SELECT role, content FROM title_messages WHERE conversation_id = ? ORDER BY created_at ASC LIMIT 20",
            (conversation_id,),
        ).fetchall()
        conn.execute(
            """
            INSERT INTO title_messages
                (id, conversation_id, user_id, role, content, template_key, channel_id, created_at)
            VALUES (?, ?, ?, 'user', ?, ?, ?, ?)
            """,
            (user_message_id, conversation_id, user["id"], user_content, payload.template_key, channel["id"], created_at),
        )
        conn.execute(
            "UPDATE title_conversations SET channel_id = ?, updated_at = ? WHERE id = ?",
            (channel["id"], created_at, conversation_id),
        )
    messages = []
    messages.append({"role": "system", "content": build_system_prompt(template["prompt"] if template else None, payload)})
    messages.extend({"role": row["role"], "content": row["content"]} for row in prior if row["role"] in {"user", "assistant"})
    messages.append({"role": "user", "content": user_content})

    async def event_stream():
        full = ""
        reasoning_full = ""
        content_seen = ""
        answer_started = False
        route_preamble_to_reasoning = False
        try:
            async for chunk, reasoning_chunk in stream_chat_completion(channel, messages, selected_model, payload.thinking_mode):
                if reasoning_chunk:
                    reasoning_full += reasoning_chunk
                    for visible_chunk in _visible_chunks(reasoning_chunk):
                        yield f"data: {json.dumps({'reasoning_delta': visible_chunk}, ensure_ascii=False)}\n\n"
                        await asyncio.sleep(0.015)
                    continue

                if not answer_started:
                    previous_length = len(content_seen)
                    content_seen += chunk
                    if route_preamble_to_reasoning or _looks_like_reasoning_preamble(content_seen):
                        route_preamble_to_reasoning = True
                        answer_index = _first_answer_index(content_seen)
                        if answer_index < 0:
                            reasoning_full += chunk
                            for visible_chunk in _visible_chunks(chunk):
                                yield f"data: {json.dumps({'reasoning_delta': visible_chunk}, ensure_ascii=False)}\n\n"
                                await asyncio.sleep(0.015)
                            continue

                        split_at = max(0, answer_index - previous_length)
                        reasoning_part = chunk[:split_at]
                        answer_part = chunk[split_at:]
                        if reasoning_part:
                            reasoning_full += reasoning_part
                            for visible_chunk in _visible_chunks(reasoning_part):
                                yield f"data: {json.dumps({'reasoning_delta': visible_chunk}, ensure_ascii=False)}\n\n"
                                await asyncio.sleep(0.015)
                        chunk = answer_part
                    answer_started = True

                if not chunk:
                    continue
                full += chunk
                for visible_chunk in _visible_chunks(chunk):
                    yield f"data: {json.dumps({'delta': visible_chunk}, ensure_ascii=False)}\n\n"
                    await asyncio.sleep(0.015)
            saved_at = now_iso()
            with connect() as conn:
                conn.execute(
                    """
                    INSERT INTO title_messages
                        (id, conversation_id, user_id, role, content, reasoning_content, template_key, channel_id, created_at)
                    VALUES (?, ?, ?, 'assistant', ?, ?, ?, ?, ?)
                    """,
                    (assistant_message_id, conversation_id, user["id"], full, reasoning_full, payload.template_key, channel["id"], saved_at),
                )
                conn.execute("UPDATE title_conversations SET updated_at = ? WHERE id = ?", (saved_at, conversation_id))
            yield f"data: {json.dumps({'done': True, 'message_id': assistant_message_id}, ensure_ascii=False)}\n\n"
        except Exception as exc:
            message = getattr(exc, "message", "标题生成失败，请稍后再试。")
            yield f"data: {json.dumps({'error': message}, ensure_ascii=False)}\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
