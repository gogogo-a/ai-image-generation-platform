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


def normalize_pagination(page: int = 1, page_size: int = 12) -> tuple[int, int]:
    try:
        normalized_page = int(page)
    except (TypeError, ValueError):
        normalized_page = 1
    try:
        normalized_page_size = int(page_size)
    except (TypeError, ValueError):
        normalized_page_size = 12
    normalized_page = max(1, normalized_page)
    normalized_page_size = min(100, max(1, normalized_page_size))
    return normalized_page, normalized_page_size


def keyword_like(keyword: str) -> str:
    return f"%{(keyword or '').strip()}%"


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
        "description": row["description"] if "description" in row.keys() else "",
        "prompt": row["prompt"],
        "template_type": row["template_type"] if "template_type" in row.keys() else "title",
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
    filters = ["t.key = ?", "t.template_type = 'title'"]
    params: list = [template_key]
    if active_only:
        filters.append("t.is_active = 1")
    if user["role"] != "admin":
        filters.append("(t.is_system = 1 OR t.user_id = ? OR g.user_id IS NOT NULL)")
        params.append(user["id"])
        row = conn.execute(
            f"""
            SELECT DISTINCT t.*
            FROM title_templates t
            LEFT JOIN user_title_template_grants g ON g.template_key = t.key AND g.user_id = ?
            WHERE {' AND '.join(filters)}
            """,
            [user["id"], *params],
        ).fetchone()
    else:
        row = conn.execute(f"SELECT * FROM title_templates t WHERE {' AND '.join(filters)}", params).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="模板不存在。")
    return row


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
    return "\n".join(
        value.strip()
        for value in [
            payload.product_name,
            payload.keywords,
            payload.selling_points,
            payload.specs,
            payload.target_audience,
            payload.content,
            payload.custom_template,
        ]
        if value.strip()
    )


def build_system_prompt(template_prompt: str | None, payload: TitleMessageCreate) -> str:
    return (template_prompt or "").strip()


@router.get("/templates")
def list_templates(
    user: dict = Depends(current_user),
    page: int = 1,
    page_size: int = 12,
    keyword: str = "",
):
    page, page_size = normalize_pagination(page, page_size)
    offset = (page - 1) * page_size
    clean_keyword = keyword.strip()
    if user["role"] == "admin":
        where = "t.template_type = 'title'"
        params: list = []
        join = ""
    else:
        where = "t.template_type = 'title' AND (t.is_system = 1 OR t.user_id = ? OR g.user_id IS NOT NULL)"
        params = [user["id"], user["id"]]
        join = "LEFT JOIN user_title_template_grants g ON g.template_key = t.key AND g.user_id = ?"
    if clean_keyword:
        where += " AND (t.name LIKE ? OR t.description LIKE ? OR t.prompt LIKE ?)"
        params.extend([keyword_like(clean_keyword)] * 3)
    with connect() as conn:
        total = conn.execute(
            f"SELECT COUNT(DISTINCT t.key) AS total FROM title_templates t {join} WHERE {where}",
            params,
        ).fetchone()["total"]
        rows = conn.execute(
            f"""
            SELECT DISTINCT t.*
            FROM title_templates t {join}
            WHERE {where}
            ORDER BY t.is_system DESC, t.updated_at DESC
            LIMIT ? OFFSET ?
            """,
            [*params, page_size, offset],
        ).fetchall()
    return {"items": [template_response(row) for row in rows], "total": total, "page": page, "page_size": page_size}


@router.post("/templates")
def create_template(payload: TitleTemplateCreate, user: dict = Depends(current_user)):
    key = f"title_{uuid4().hex}"
    created_at = now_iso()
    with connect() as conn:
        conn.execute(
            """
            INSERT INTO title_templates
                (key, user_id, name, description, prompt, is_system, is_active, template_type, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, 0, ?, 'title', ?, ?)
            """,
            (
                key,
                user["id"],
                payload.name.strip(),
                payload.description.strip(),
                payload.prompt.strip(),
                1 if payload.is_active else 0,
                created_at,
                created_at,
            ),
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
    if payload.description is not None:
        fields.append("description = ?")
        values.append(payload.description.strip())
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
    where = "1 = 1" if user["role"] == "admin" or user.get("can_view_all") else "c.user_id = ?"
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
    channel = ensure_channel(payload.channel_id, user)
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
    system_prompt = build_system_prompt(template["prompt"] if template else None, payload)
    if system_prompt:
        messages.append({"role": "system", "content": system_prompt})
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
