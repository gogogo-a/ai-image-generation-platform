from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query

from ..database import connect, now_iso, row_to_channel, row_to_template, set_user_grants, user_grants
from .title_controller import template_response
from ..dependencies import current_user, require_admin, user_response
from ..schemas import InviteCreate, UserUpdate
from ..security import hash_password
from ..services.auth_service import create_invite, invite_response, normalize_phone


router = APIRouter(prefix="/api/admin", tags=["admin"])
REPORT_TASK_TYPES = {"", "image", "batch_image"}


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


def _rounded_seconds(value) -> int | None:
    return None if value is None else int(float(value) + 0.5)


def _is_valid_phone(value: str) -> bool:
    clean = normalize_phone(value)
    digits = clean[1:] if clean.startswith("+") else clean
    return clean == value.strip() and 6 <= len(digits) <= 20 and digits.isdigit()


def admin_user_response(row) -> dict:
    data = user_response(row)
    data.update(user_grants(row["id"], row["role"]))
    return data


@router.get("/users")
def list_users(
    page: int = 1,
    page_size: int = 12,
    keyword: str = "",
    user: dict = Depends(current_user),
):
    require_admin(user)
    page, page_size = normalize_pagination(page, page_size)
    offset = (page - 1) * page_size
    filters = []
    params: list = []
    clean_keyword = keyword.strip()
    if clean_keyword:
        filters.append("(email LIKE ? OR phone LIKE ? OR role LIKE ?)")
        params.extend([f"%{clean_keyword}%"] * 3)
    where = f"WHERE {' AND '.join(filters)}" if filters else ""
    with connect() as conn:
        total = conn.execute(f"SELECT COUNT(*) AS total FROM users {where}", params).fetchone()["total"]
        rows = conn.execute(
            f"SELECT * FROM users {where} ORDER BY role ASC, created_at DESC LIMIT ? OFFSET ?",
            [*params, page_size, offset],
        ).fetchall()
    return {"items": [admin_user_response(row) for row in rows], "total": total, "page": page, "page_size": page_size}


@router.put("/users/{user_id}")
def update_user(user_id: int, payload: UserUpdate, user: dict = Depends(current_user)):
    require_admin(user)
    fields = []
    values = []
    if payload.is_active is not None:
        fields.append("is_active = ?")
        values.append(1 if payload.is_active else 0)
    if payload.can_view_all is not None:
        fields.append("can_view_all = ?")
        values.append(1 if payload.can_view_all else 0)
    if payload.role is not None:
        if user_id == user["id"] and payload.role != "admin":
            raise HTTPException(status_code=400, detail="不能修改当前用户的管理员角色。")
        fields.append("role = ?")
        values.append(payload.role)
    if payload.phone is not None:
        raw_phone = payload.phone.strip()
        clean_phone = normalize_phone(payload.phone)
        if raw_phone and (not clean_phone or not _is_valid_phone(clean_phone)):
            raise HTTPException(status_code=400, detail="请填写有效手机号。")
        fields.append("phone = ?")
        values.append(clean_phone or None)
    if payload.password:
        fields.append("password_hash = ?")
        values.append(hash_password(payload.password))
    grant_payload = {
        "nav_items": payload.nav_items,
        "api_channel_ids": payload.api_channel_ids,
        "image_template_keys": payload.image_template_keys,
        "title_template_keys": payload.title_template_keys,
    }
    has_grants = any(value is not None for value in grant_payload.values())
    if not fields and not has_grants:
        raise HTTPException(status_code=400, detail="没有需要保存的内容。")
    updated_at = now_iso()
    with connect() as conn:
        row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="用户不存在。")
        if payload.phone is not None:
            raw_phone = payload.phone.strip()
            clean_phone = normalize_phone(payload.phone)
            if raw_phone and (not clean_phone or not _is_valid_phone(clean_phone)):
                raise HTTPException(status_code=400, detail="请填写有效手机号。")
            if clean_phone:
                exists = conn.execute(
                    "SELECT id FROM users WHERE phone = ? AND id != ?",
                    (clean_phone, user_id),
                ).fetchone()
                if exists:
                    raise HTTPException(status_code=400, detail="该手机号已被使用。")
        if fields:
            fields.append("updated_at = ?")
            values.append(updated_at)
            values.append(user_id)
            conn.execute(f"UPDATE users SET {', '.join(fields)} WHERE id = ?", values)
        else:
            conn.execute("UPDATE users SET updated_at = ? WHERE id = ?", (updated_at, user_id))
        set_user_grants(user_id, conn=conn, **grant_payload)
        updated = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    return {"item": admin_user_response(updated)}


@router.delete("/users/{user_id}")
def disable_user(user_id: int, user: dict = Depends(current_user)):
    require_admin(user)
    if user_id == user["id"]:
        raise HTTPException(status_code=400, detail="不能停用当前用户。")
    with connect() as conn:
        row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="用户不存在。")
        conn.execute("UPDATE users SET is_active = 0, updated_at = ? WHERE id = ?", (now_iso(), user_id))
        updated = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    return {"item": user_response(updated)}


@router.get("/invites")
def list_invites(
    page: int = 1,
    page_size: int = 12,
    keyword: str = "",
    user: dict = Depends(current_user),
):
    require_admin(user)
    page, page_size = normalize_pagination(page, page_size)
    offset = (page - 1) * page_size
    filters = []
    params: list = []
    clean_keyword = keyword.strip()
    if clean_keyword:
        filters.append("(email LIKE ? OR phone LIKE ? OR code LIKE ?)")
        params.extend([f"%{clean_keyword}%"] * 3)
    where = f"WHERE {' AND '.join(filters)}" if filters else ""
    with connect() as conn:
        total = conn.execute(f"SELECT COUNT(*) AS total FROM invites {where}", params).fetchone()["total"]
        rows = conn.execute(
            f"SELECT * FROM invites {where} ORDER BY created_at DESC LIMIT ? OFFSET ?",
            [*params, page_size, offset],
        ).fetchall()
    return {"items": [invite_response(row) for row in rows], "total": total, "page": page, "page_size": page_size}


@router.post("/invites")
def create_user_invite(payload: InviteCreate, user: dict = Depends(current_user)):
    require_admin(user)
    return {"item": create_invite(payload, user)}


@router.get("/grant-options")
def grant_options(user: dict = Depends(current_user)):
    require_admin(user)
    with connect() as conn:
        channels = conn.execute(
            "SELECT * FROM api_channels WHERE user_id = ? ORDER BY is_active DESC, id DESC",
            (user["id"],),
        ).fetchall()
        image_templates = conn.execute(
            """
            SELECT * FROM style_templates
            WHERE user_id = ? AND template_type = 'image'
            ORDER BY is_active DESC, updated_at DESC
            """,
            (user["id"],),
        ).fetchall()
        title_templates = conn.execute(
            """
            SELECT * FROM title_templates
            WHERE user_id = ? AND template_type = 'title'
            ORDER BY is_active DESC, updated_at DESC
            """,
            (user["id"],),
        ).fetchall()
    return {
        "api_channels": [row_to_channel(row) for row in channels],
        "image_templates": [row_to_template(row) for row in image_templates],
        "title_templates": [template_response(row) for row in title_templates],
    }


@router.delete("/invites/{invite_id}")
def delete_invite(invite_id: int, user: dict = Depends(current_user)):
    require_admin(user)
    with connect() as conn:
        row = conn.execute("SELECT * FROM invites WHERE id = ?", (invite_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="邀请不存在。")
        if row["is_used"]:
            raise HTTPException(status_code=400, detail="已使用的邀请不能删除。")
        conn.execute("DELETE FROM invites WHERE id = ?", (invite_id,))
    return {"ok": True}


@router.get("/reports")
def reports(
    days: int = Query(30, ge=1, le=365),
    user_id: int | None = None,
    task_type: str = "",
    user: dict = Depends(current_user),
):
    require_admin(user)
    if task_type not in REPORT_TASK_TYPES:
        raise HTTPException(status_code=400, detail="请选择有效任务类型。")
    since = (datetime.now(timezone.utc) - timedelta(days=days - 1)).date().isoformat()
    filters = ["date(t.created_at) >= date(?)"]
    params: list = [since]
    duration_filters = ["date(ri.completed_at) >= date(?)"]
    duration_params: list = [since]
    if user_id:
        filters.append("t.user_id = ?")
        params.append(user_id)
        duration_filters.append("t.user_id = ?")
        duration_params.append(user_id)
    if task_type:
        filters.append("t.task_type = ?")
        params.append(task_type)
        duration_filters.append("t.task_type = ?")
        duration_params.append(task_type)
    else:
        filters.append("t.task_type IN ('image', 'batch_image')")
        duration_filters.append("t.task_type IN ('image', 'batch_image')")
    where = " AND ".join(filters)
    duration_filters.extend(
        [
            "ri.status IN ('completed', 'failed')",
            "ri.started_at IS NOT NULL",
            "ri.completed_at IS NOT NULL",
            "julianday(ri.completed_at) >= julianday(ri.started_at)",
        ]
    )
    duration_where = " AND ".join(duration_filters)
    with connect() as conn:
        summary = conn.execute(
            f"""
            SELECT COUNT(*) AS total,
                   SUM(CASE WHEN status = 'completed' THEN 1 ELSE 0 END) AS completed,
                   SUM(CASE WHEN status IN ('failed','partial','stopped') THEN 1 ELSE 0 END) AS failed,
                   SUM(total_images) AS total_images,
                   SUM(completed_images) AS completed_images
            FROM tasks t
            WHERE {where}
            """,
            params,
        ).fetchone()
        duration_summary = conn.execute(
            f"""
            SELECT COUNT(ri.id) AS item_count,
                   AVG((julianday(ri.completed_at) - julianday(ri.started_at)) * 86400.0) AS avg_seconds
            FROM task_run_items ri
            JOIN tasks t ON t.id = ri.task_id
            WHERE {duration_where}
            """,
            duration_params,
        ).fetchone()
        image_summary = conn.execute(
            f"""
            SELECT COUNT(gi.id) AS generated_images
            FROM generated_images gi
            JOIN generations g ON g.id = gi.generation_id
            JOIN tasks t ON t.id = g.task_id
            WHERE {where}
            """,
            params,
        ).fetchone()
        trend = conn.execute(
            f"""
            SELECT date(t.created_at) AS day, COUNT(*) AS total
            FROM tasks t
            WHERE {where}
            GROUP BY date(t.created_at)
            ORDER BY day ASC
            """,
            params,
        ).fetchall()
        image_trend = conn.execute(
            f"""
            SELECT date(gi.created_at) AS day, COUNT(gi.id) AS images
            FROM generated_images gi
            JOIN generations g ON g.id = gi.generation_id
            JOIN tasks t ON t.id = g.task_id
            WHERE {where}
            GROUP BY date(gi.created_at)
            ORDER BY day ASC
            """,
            params,
        ).fetchall()
        type_rows = conn.execute(
            f"""
            SELECT t.task_type, COUNT(*) AS total
            FROM tasks t
            WHERE {where}
            GROUP BY t.task_type
            """,
            params,
        ).fetchall()
        user_rows = conn.execute(
            f"""
            SELECT COALESCE(u.email, '未归属') AS email, COUNT(t.id) AS total
            FROM tasks t
            LEFT JOIN users u ON u.id = t.user_id
            WHERE {where}
            GROUP BY t.user_id
            ORDER BY total DESC
            LIMIT 10
            """,
            params,
        ).fetchall()
        user_image_rows = conn.execute(
            f"""
            SELECT COALESCE(u.email, u.phone, '未归属') AS email, COUNT(gi.id) AS images
            FROM generated_images gi
            JOIN generations g ON g.id = gi.generation_id
            JOIN tasks t ON t.id = g.task_id
            LEFT JOIN users u ON u.id = t.user_id
            WHERE {where}
            GROUP BY t.user_id
            ORDER BY images DESC
            LIMIT 10
            """,
            params,
        ).fetchall()
        api_rows = conn.execute(
            f"""
            SELECT COALESCE(a.name, '未配置') AS name, COUNT(t.id) AS total
            FROM tasks t
            LEFT JOIN api_channels a ON a.id = t.channel_id
            WHERE {where}
            GROUP BY t.channel_id
            ORDER BY total DESC
            LIMIT 10
            """,
            params,
        ).fetchall()
        duration_user_rows = conn.execute(
            f"""
            SELECT t.user_id AS user_id,
                   COALESCE(u.email, '未归属') AS email,
                   COUNT(ri.id) AS item_count,
                   AVG((julianday(ri.completed_at) - julianday(ri.started_at)) * 86400.0) AS avg_seconds
            FROM task_run_items ri
            JOIN tasks t ON t.id = ri.task_id
            LEFT JOIN users u ON u.id = t.user_id
            WHERE {duration_where}
            GROUP BY t.user_id
            ORDER BY avg_seconds ASC, item_count DESC
            """,
            duration_params,
        ).fetchall()
        duration_period_rows = conn.execute(
            f"""
            SELECT date(ri.completed_at) AS day,
                   t.user_id AS user_id,
                   COALESCE(u.email, '未归属') AS email,
                   COUNT(ri.id) AS item_count,
                   AVG((julianday(ri.completed_at) - julianday(ri.started_at)) * 86400.0) AS avg_seconds
            FROM task_run_items ri
            JOIN tasks t ON t.id = ri.task_id
            LEFT JOIN users u ON u.id = t.user_id
            WHERE {duration_where}
            GROUP BY date(ri.completed_at), t.user_id
            ORDER BY day ASC, email ASC
            """,
            duration_params,
        ).fetchall()
    return {
        "summary": {
            "total": summary["total"] or 0,
            "completed": summary["completed"] or 0,
            "failed": summary["failed"] or 0,
            "total_images": summary["total_images"] or 0,
            "completed_images": summary["completed_images"] or 0,
            "generated_images": image_summary["generated_images"] or 0,
            "avg_image_seconds": _rounded_seconds(duration_summary["avg_seconds"]),
            "duration_item_count": duration_summary["item_count"] or 0,
        },
        "trend": [dict(row) for row in trend],
        "image_trend": [dict(row) for row in image_trend],
        "task_types": [dict(row) for row in type_rows],
        "user_rank": [dict(row) for row in user_rows],
        "user_image_rank": [dict(row) for row in user_image_rows],
        "api_usage": [dict(row) for row in api_rows],
        "duration_by_user": [
            {
                "user_id": row["user_id"],
                "email": row["email"],
                "avg_image_seconds": _rounded_seconds(row["avg_seconds"]),
                "item_count": row["item_count"] or 0,
            }
            for row in duration_user_rows
        ],
        "duration_by_period": [
            {
                "day": row["day"],
                "user_id": row["user_id"],
                "email": row["email"],
                "avg_image_seconds": _rounded_seconds(row["avg_seconds"]),
                "item_count": row["item_count"] or 0,
            }
            for row in duration_period_rows
        ],
    }
