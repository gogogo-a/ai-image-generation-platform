from __future__ import annotations

from uuid import uuid4

from fastapi import HTTPException

from ..database import connect, now_iso
from ..dependencies import user_response
from ..security import hash_password, make_token, verify_password


def login_user(username: str, password: str) -> dict:
    with connect() as conn:
        row = conn.execute(
            "SELECT * FROM users WHERE username = ? OR email = ?",
            (username.strip(), username.strip()),
        ).fetchone()
        if not row or not row["is_active"] or not verify_password(password, row["password_hash"]):
            raise HTTPException(status_code=400, detail="账号或密码不正确。")
        token = make_token()
        conn.execute(
            "INSERT INTO sessions (token, user_id, created_at, expires_at) VALUES (?, ?, ?, NULL)",
            (token, row["id"], now_iso()),
        )
    return {"token": token, "user": user_response(row)}


def register_user(invite_code: str, username: str, password: str) -> dict:
    clean_code = invite_code.strip()
    clean_username = username.strip()
    if not clean_username:
        raise HTTPException(status_code=400, detail="请填写账号。")
    with connect() as conn:
        invite = conn.execute(
            "SELECT * FROM invites WHERE code = ? AND is_used = 0",
            (clean_code,),
        ).fetchone()
        if not invite:
            raise HTTPException(status_code=400, detail="邀请码无效或已使用。")
        exists = conn.execute(
            "SELECT id FROM users WHERE username = ? OR email = ?",
            (clean_username, invite["email"]),
        ).fetchone()
        if exists:
            raise HTTPException(status_code=400, detail="账号或邮箱已存在。")
        created_at = now_iso()
        cursor = conn.execute(
            """
            INSERT INTO users
                (username, email, password_hash, role, is_active, can_view_all, created_at, updated_at)
            VALUES (?, ?, ?, 'user', 1, 0, ?, ?)
            """,
            (clean_username, invite["email"], hash_password(password), created_at, created_at),
        )
        user_id = cursor.lastrowid
        conn.execute(
            "UPDATE invites SET is_used = 1, used_by = ?, used_at = ? WHERE id = ?",
            (user_id, created_at, invite["id"]),
        )
        row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        token = make_token()
        conn.execute(
            "INSERT INTO sessions (token, user_id, created_at, expires_at) VALUES (?, ?, ?, NULL)",
            (token, user_id, created_at),
        )
    return {"token": token, "user": user_response(row)}


def create_invite(email: str, admin_user: dict) -> dict:
    created_at = now_iso()
    code = uuid4().hex
    with connect() as conn:
        cursor = conn.execute(
            """
            INSERT INTO invites (email, code, is_used, created_by, created_at, expires_at)
            VALUES (?, ?, 0, ?, ?, NULL)
            """,
            (email.strip(), code, admin_user["id"], created_at),
        )
        row = conn.execute("SELECT * FROM invites WHERE id = ?", (cursor.lastrowid,)).fetchone()
    return invite_response(row)


def invite_response(row) -> dict:
    return {
        "id": row["id"],
        "email": row["email"],
        "code": row["code"],
        "is_used": bool(row["is_used"]),
        "used_by": row["used_by"],
        "created_by": row["created_by"],
        "created_at": row["created_at"],
        "used_at": row["used_at"],
        "expires_at": row["expires_at"],
        "invite_path": f"/register?invite={row['code']}",
    }
