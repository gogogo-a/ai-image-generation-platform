from __future__ import annotations

from fastapi import Header, HTTPException, Request

from .database import connect, user_nav_items


def user_response(row) -> dict:
    return {
        "id": row["id"],
        "email": row["email"],
        "phone": row["phone"] if "phone" in row.keys() else "",
        "role": row["role"],
        "is_active": bool(row["is_active"]),
        "can_view_all": bool(row["can_view_all"]),
        "nav_items": user_nav_items(row["id"], row["role"]),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def _token_from_request(request: Request, authorization: str | None) -> str:
    if authorization and authorization.lower().startswith("bearer "):
        return authorization.split(" ", 1)[1].strip()
    return request.cookies.get("session_token") or request.query_params.get("token", "").strip()


def current_user(request: Request, authorization: str | None = Header(default=None)) -> dict:
    token = _token_from_request(request, authorization)
    if not token:
        raise HTTPException(status_code=401, detail="请先登录。")
    with connect() as conn:
        row = conn.execute(
            """
            SELECT u.*
            FROM sessions s
            JOIN users u ON u.id = s.user_id
            WHERE s.token = ?
            """,
            (token,),
        ).fetchone()
    if not row or not row["is_active"]:
        raise HTTPException(status_code=401, detail="登录已失效，请重新登录。")
    return dict(row)


def optional_user(request: Request, authorization: str | None = Header(default=None)) -> dict | None:
    try:
        return current_user(request, authorization)
    except HTTPException:
        return None


def require_admin(user: dict) -> dict:
    if user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="没有权限访问。")
    return user


def can_view_task(user: dict, task_row) -> bool:
    if not task_row:
        return False
    if task_row["user_id"] == user["id"]:
        return True
    if user["role"] == "admin" or user.get("can_view_all"):
        try:
            return bool(task_row["admin_visible"])
        except (KeyError, IndexError):
            return False
    return False
