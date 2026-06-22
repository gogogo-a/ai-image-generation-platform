from __future__ import annotations

from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException

from ..database import (
    connect,
    dump_channel_models,
    get_active_channel,
    get_style_template,
    list_style_templates,
    now_iso,
    row_to_channel,
    row_to_template,
)
from ..dependencies import current_user
from ..model_client import fetch_models
from ..schemas import ApiChannelCreate, ApiChannelUpdate, ApiModelFetch, ConfigUpdate, StyleTemplateCreate, StyleTemplateUpdate
from ..security import encrypt_value
from ..services.serializers import config_options
from ..storage import UserFacingError


router = APIRouter(prefix="/api", tags=["config"])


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


def clean_error(exc: Exception) -> HTTPException:
    if isinstance(exc, UserFacingError):
        return HTTPException(status_code=400, detail=exc.message)
    if isinstance(exc, HTTPException):
        return exc
    return HTTPException(status_code=500, detail="操作失败，请稍后再试。")


def model_payload(models) -> str:
    return dump_channel_models([item.model_dump() if hasattr(item, "model_dump") else item for item in (models or [])])


@router.get("/config")
def get_config(user: dict = Depends(current_user)) -> dict:
    active = get_active_channel(user["id"])
    if active:
        active.pop("api_key", None)
    return {
        "active_channel": active,
        "templates": list_style_templates(user["id"], active_only=True),
        **config_options(),
    }


@router.put("/config")
def update_config(payload: ConfigUpdate, user: dict = Depends(current_user)) -> dict:
    active = get_active_channel(user["id"])
    if not active:
        raise HTTPException(status_code=400, detail="请先添加 API 配置。")
    fields = []
    values = []
    if payload.base_url is not None:
        fields.append("base_url = ?")
        values.append(payload.base_url.strip())
    if payload.model is not None:
        fields.append("model = ?")
        values.append(payload.model.strip())
    if payload.text_model is not None:
        fields.append("text_model = ?")
        values.append(payload.text_model.strip())
    if payload.max_batch_size is not None:
        fields.append("max_batch_size = ?")
        values.append(payload.max_batch_size)
    if fields:
        fields.append("updated_at = ?")
        values.append(now_iso())
        values.append(active["id"])
        with connect() as conn:
            values.append(user["id"])
            conn.execute(f"UPDATE api_channels SET {', '.join(fields)} WHERE id = ? AND user_id = ?", values)
    return get_config(user)


@router.get("/api-keys")
def list_api_keys(
    user: dict = Depends(current_user),
    page: int = 1,
    page_size: int = 12,
    keyword: str = "",
) -> dict:
    page, page_size = normalize_pagination(page, page_size)
    offset = (page - 1) * page_size
    filters = ["a.user_id = ? OR g.user_id IS NOT NULL"]
    params: list = [user["id"], user["id"]]
    clean_keyword = keyword.strip()
    if clean_keyword:
        filters.append("(a.name LIKE ? OR a.base_url LIKE ? OR a.model LIKE ? OR a.text_model LIKE ?)")
        params.extend([keyword_like(clean_keyword)] * 4)
    where = " AND ".join(f"({item})" for item in filters)
    with connect() as conn:
        total = conn.execute(
            f"""
            SELECT COUNT(DISTINCT a.id) AS total
            FROM api_channels a
            LEFT JOIN user_api_channel_grants g ON g.channel_id = a.id AND g.user_id = ?
            WHERE {where}
            """,
            params,
        ).fetchone()["total"]
        rows = conn.execute(
            f"""
            SELECT DISTINCT a.*
            FROM api_channels a
            LEFT JOIN user_api_channel_grants g ON g.channel_id = a.id AND g.user_id = ?
            WHERE {where}
            ORDER BY a.is_active DESC, a.id DESC
            LIMIT ? OFFSET ?
            """,
            [*params, page_size, offset],
        ).fetchall()
    return {"items": [row_to_channel(row) for row in rows], "total": total, "page": page, "page_size": page_size}


@router.post("/api-keys")
def create_api_key(payload: ApiChannelCreate, user: dict = Depends(current_user)) -> dict:
    created_at = now_iso()
    with connect() as conn:
        existing_count = conn.execute(
            "SELECT COUNT(*) AS total FROM api_channels WHERE user_id = ?",
            (user["id"],),
        ).fetchone()["total"]
        should_activate = payload.is_active or existing_count == 0
        if should_activate:
            conn.execute("UPDATE api_channels SET is_active = 0 WHERE user_id = ?", (user["id"],))
        cursor = conn.execute(
            """
            INSERT INTO api_channels
                (user_id, name, base_url, api_key_encrypted, model, text_model, models_json, models_updated_at,
                 max_batch_size, is_active, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                user["id"],
                payload.name.strip(),
                payload.base_url.strip(),
                encrypt_value(payload.api_key.strip()),
                payload.model.strip(),
                payload.text_model.strip(),
                model_payload(payload.models),
                created_at if payload.models else None,
                payload.max_batch_size,
                1 if should_activate else 0,
                created_at,
                created_at,
            ),
        )
        row = conn.execute("SELECT * FROM api_channels WHERE id = ?", (cursor.lastrowid,)).fetchone()
    return {"item": row_to_channel(row)}


@router.put("/api-keys/{channel_id}")
def update_api_key(channel_id: int, payload: ApiChannelUpdate, user: dict = Depends(current_user)) -> dict:
    fields = []
    values = []
    for key in ("name", "base_url", "model", "text_model"):
        value = getattr(payload, key)
        if value is not None:
            fields.append(f"{key} = ?")
            values.append(value.strip())
    if payload.models is not None:
        fields.append("models_json = ?")
        values.append(model_payload(payload.models))
        fields.append("models_updated_at = ?")
        values.append(now_iso())
    if payload.max_batch_size is not None:
        fields.append("max_batch_size = ?")
        values.append(payload.max_batch_size)
    if payload.api_key is not None and payload.api_key.strip():
        fields.append("api_key_encrypted = ?")
        values.append(encrypt_value(payload.api_key.strip()))
    if payload.is_active is not None:
        fields.append("is_active = ?")
        values.append(1 if payload.is_active else 0)
    if not fields:
        raise HTTPException(status_code=400, detail="没有需要保存的内容。")
    fields.append("updated_at = ?")
    values.append(now_iso())
    values.append(channel_id)
    values.append(user["id"])
    with connect() as conn:
        exists = conn.execute(
            "SELECT id FROM api_channels WHERE id = ? AND user_id = ?",
            (channel_id, user["id"]),
        ).fetchone()
        if not exists:
            raise HTTPException(status_code=404, detail="配置不存在。")
        if payload.is_active:
            conn.execute(
                "UPDATE api_channels SET is_active = 0 WHERE user_id = ? AND id != ?",
                (user["id"], channel_id),
            )
        conn.execute(f"UPDATE api_channels SET {', '.join(fields)} WHERE id = ? AND user_id = ?", values)
        row = conn.execute(
            "SELECT * FROM api_channels WHERE id = ? AND user_id = ?",
            (channel_id, user["id"]),
        ).fetchone()
    return {"item": row_to_channel(row)}


@router.post("/api-keys/models")
async def fetch_api_key_models(payload: ApiModelFetch, user: dict = Depends(current_user)) -> dict:
    if not payload.api_key or not payload.api_key.strip():
        raise HTTPException(status_code=400, detail="请填写 API Key。")
    try:
        return await fetch_models(payload.base_url.strip(), payload.api_key.strip())
    except Exception as exc:
        raise clean_error(exc)


@router.post("/api-keys/{channel_id}/models")
async def refresh_api_key_models(channel_id: int, payload: ApiModelFetch, user: dict = Depends(current_user)) -> dict:
    with connect() as conn:
        row = conn.execute(
            "SELECT * FROM api_channels WHERE id = ? AND user_id = ?",
            (channel_id, user["id"]),
        ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="配置不存在。")

    channel = row_to_channel(row, include_secret=True)
    api_key = payload.api_key.strip() if payload.api_key and payload.api_key.strip() else channel["api_key"]
    try:
        data = await fetch_models(payload.base_url.strip(), api_key)
    except Exception as exc:
        raise clean_error(exc)

    model_ids = {item["id"] for item in data["items"]}
    image_model = channel["model"] if channel["model"] in model_ids else data["model"]
    text_model = channel["text_model"] if channel["text_model"] in model_ids else data["text_model"]
    updated_at = now_iso()
    with connect() as conn:
        conn.execute(
            """
            UPDATE api_channels
            SET models_json = ?, models_updated_at = ?, model = ?, text_model = ?, updated_at = ?
            WHERE id = ? AND user_id = ?
            """,
            (dump_channel_models(data["items"]), updated_at, image_model, text_model, updated_at, channel_id, user["id"]),
        )
        updated = conn.execute(
            "SELECT * FROM api_channels WHERE id = ? AND user_id = ?",
            (channel_id, user["id"]),
        ).fetchone()
    return {"item": row_to_channel(updated), "items": data["items"], "model": image_model, "text_model": text_model}


@router.delete("/api-keys/{channel_id}")
def delete_api_key(channel_id: int, user: dict = Depends(current_user)) -> dict:
    with connect() as conn:
        row = conn.execute(
            "SELECT * FROM api_channels WHERE id = ? AND user_id = ?",
            (channel_id, user["id"]),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="配置不存在。")
        was_active = bool(row["is_active"])
        conn.execute("DELETE FROM api_channels WHERE id = ? AND user_id = ?", (channel_id, user["id"]))
        if was_active:
            next_row = conn.execute(
                "SELECT id FROM api_channels WHERE user_id = ? ORDER BY id DESC LIMIT 1",
                (user["id"],),
            ).fetchone()
            if next_row:
                conn.execute(
                    "UPDATE api_channels SET is_active = 1 WHERE id = ? AND user_id = ?",
                    (next_row["id"], user["id"]),
                )
    return {"ok": True}


@router.get("/templates")
def list_templates(
    user: dict = Depends(current_user),
    page: int = 1,
    page_size: int = 12,
    keyword: str = "",
) -> dict:
    page, page_size = normalize_pagination(page, page_size)
    offset = (page - 1) * page_size
    filters = ["s.template_type = 'image'", "s.user_id = ? OR g.user_id IS NOT NULL"]
    params = [user["id"], user["id"]]
    clean_keyword = keyword.strip()
    if clean_keyword:
        filters.append("(s.name LIKE ? OR s.description LIKE ? OR s.prompt LIKE ?)")
        params.extend([keyword_like(clean_keyword)] * 3)
    where = " AND ".join(f"({item})" for item in filters)
    sql = """
        FROM style_templates s
        LEFT JOIN user_image_template_grants g ON g.template_key = s.key AND g.user_id = ?
    """
    with connect() as conn:
        total = conn.execute(f"SELECT COUNT(DISTINCT s.key) AS total {sql} WHERE {where}", params).fetchone()["total"]
        rows = conn.execute(
            f"""
            SELECT DISTINCT s.*
            {sql}
            WHERE {where}
            ORDER BY s.created_at ASC
            LIMIT ? OFFSET ?
            """,
            [*params, page_size, offset],
        ).fetchall()
    return {
        "items": [row_to_template(row) for row in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.post("/templates")
def create_template(payload: StyleTemplateCreate, user: dict = Depends(current_user)) -> dict:
    created_at = now_iso()
    template_key = f"custom_{uuid4().hex}"
    with connect() as conn:
        conn.execute(
            """
            INSERT INTO style_templates
                (key, user_id, name, description, prompt, is_system, is_active, template_type, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, 0, ?, 'image', ?, ?)
            """,
            (
                template_key,
                user["id"],
                payload.name.strip(),
                payload.description.strip(),
                payload.prompt.strip(),
                1 if payload.is_active else 0,
                created_at,
                created_at,
            ),
        )
        row = conn.execute(
            "SELECT * FROM style_templates WHERE key = ? AND user_id = ? AND template_type = 'image'",
            (template_key, user["id"]),
        ).fetchone()
    return {"item": row_to_template(row)}


@router.put("/templates/{template_key}")
def update_template(template_key: str, payload: StyleTemplateUpdate, user: dict = Depends(current_user)) -> dict:
    fields = []
    values = []
    for key in ("name", "description", "prompt"):
        value = getattr(payload, key)
        if value is not None:
            fields.append(f"{key} = ?")
            values.append(value.strip())
    if payload.is_active is not None:
        fields.append("is_active = ?")
        values.append(1 if payload.is_active else 0)
    if not fields:
        template = get_style_template(template_key, user["id"])
        if not template:
            raise HTTPException(status_code=404, detail="模板不存在。")
        return {"item": template}
    fields.append("updated_at = ?")
    values.append(now_iso())
    values.append(template_key)
    values.append(user["id"])
    with connect() as conn:
        exists = conn.execute(
            "SELECT key FROM style_templates WHERE key = ? AND user_id = ? AND template_type = 'image'",
            (template_key, user["id"]),
        ).fetchone()
        if not exists:
            raise HTTPException(status_code=404, detail="模板不存在。")
        conn.execute(f"UPDATE style_templates SET {', '.join(fields)} WHERE key = ? AND user_id = ?", values)
        row = conn.execute(
            "SELECT * FROM style_templates WHERE key = ? AND user_id = ? AND template_type = 'image'",
            (template_key, user["id"]),
        ).fetchone()
    return {"item": row_to_template(row)}


@router.delete("/templates/{template_key}")
def delete_template(template_key: str, user: dict = Depends(current_user)) -> dict:
    with connect() as conn:
        row = conn.execute(
            "SELECT * FROM style_templates WHERE key = ? AND user_id = ? AND template_type = 'image'",
            (template_key, user["id"]),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="模板不存在。")
        conn.execute("DELETE FROM style_templates WHERE key = ? AND user_id = ?", (template_key, user["id"]))
    return {"ok": True}
