from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query

from ..database import connect, now_iso
from ..dependencies import current_user, require_admin, user_response
from ..schemas import InviteCreate, UserUpdate
from ..security import hash_password
from ..services.auth_service import create_invite, invite_response


router = APIRouter(prefix="/api/admin", tags=["admin"])
REPORT_TASK_TYPES = {"", "image", "batch_image"}


def _rounded_seconds(value) -> int | None:
    return None if value is None else int(float(value) + 0.5)


@router.get("/users")
def list_users(page: int = Query(1, ge=1), page_size: int = Query(12, ge=1, le=100), user: dict = Depends(current_user)):
    require_admin(user)
    offset = (page - 1) * page_size
    with connect() as conn:
        total = conn.execute("SELECT COUNT(*) AS total FROM users").fetchone()["total"]
        rows = conn.execute(
            "SELECT * FROM users ORDER BY role ASC, created_at DESC LIMIT ? OFFSET ?",
            (page_size, offset),
        ).fetchall()
    return {"items": [user_response(row) for row in rows], "total": total, "page": page, "page_size": page_size}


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
    if payload.password:
        fields.append("password_hash = ?")
        values.append(hash_password(payload.password))
    if not fields:
        raise HTTPException(status_code=400, detail="没有需要保存的内容。")
    fields.append("updated_at = ?")
    values.append(now_iso())
    values.append(user_id)
    with connect() as conn:
        row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="用户不存在。")
        conn.execute(f"UPDATE users SET {', '.join(fields)} WHERE id = ?", values)
        updated = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    return {"item": user_response(updated)}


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
def list_invites(user: dict = Depends(current_user)):
    require_admin(user)
    with connect() as conn:
        rows = conn.execute("SELECT * FROM invites ORDER BY created_at DESC LIMIT 200").fetchall()
    return {"items": [invite_response(row) for row in rows]}


@router.post("/invites")
def create_user_invite(payload: InviteCreate, user: dict = Depends(current_user)):
    require_admin(user)
    return {"item": create_invite(payload.email, user)}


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
            "avg_image_seconds": _rounded_seconds(duration_summary["avg_seconds"]),
            "duration_item_count": duration_summary["item_count"] or 0,
        },
        "trend": [dict(row) for row in trend],
        "task_types": [dict(row) for row in type_rows],
        "user_rank": [dict(row) for row in user_rows],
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
