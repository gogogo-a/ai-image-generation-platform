from __future__ import annotations

from uuid import uuid4

from fastapi import HTTPException

from ..database import connect, now_iso
from ..dependencies import user_response
from ..security import hash_password, make_token, verify_password


def normalize_email(email: str | None) -> str:
    return (email or "").strip().lower()


def login_user(email: str, password: str) -> dict:
    clean_email = normalize_email(email)
    with connect() as conn:
        row = conn.execute(
            "SELECT * FROM users WHERE LOWER(email) = ?",
            (clean_email,),
        ).fetchone()
        if not row or not row["is_active"] or not verify_password(password, row["password_hash"]):
            raise HTTPException(status_code=400, detail="邮箱或密码不正确。")
        token = make_token()
        conn.execute(
            "INSERT INTO sessions (token, user_id, created_at, expires_at) VALUES (?, ?, ?, NULL)",
            (token, row["id"], now_iso()),
        )
    return {"token": token, "user": user_response(row)}


def get_invite_info(invite_code: str) -> dict:
    clean_code = invite_code.strip()
    with connect() as conn:
        invite = conn.execute(
            "SELECT * FROM invites WHERE code = ? AND is_used = 0",
            (clean_code,),
        ).fetchone()
    if not invite:
        raise HTTPException(status_code=400, detail="邀请码无效或已使用。")
    return {"email": normalize_email(invite["email"])}


def register_user(invite_code: str, password: str) -> dict:
    clean_code = invite_code.strip()
    with connect() as conn:
        invite = conn.execute(
            "SELECT * FROM invites WHERE code = ? AND is_used = 0",
            (clean_code,),
        ).fetchone()
        if not invite:
            raise HTTPException(status_code=400, detail="邀请码无效或已使用。")
        clean_email = normalize_email(invite["email"])
        if not clean_email:
            raise HTTPException(status_code=400, detail="邀请邮箱无效。")
        exists = conn.execute(
            "SELECT id FROM users WHERE LOWER(email) = ?",
            (clean_email,),
        ).fetchone()
        if exists:
            raise HTTPException(status_code=400, detail="邮箱已存在。")
        created_at = now_iso()
        cursor = conn.execute(
            """
            INSERT INTO users
                (email, password_hash, role, is_active, can_view_all, created_at, updated_at)
            VALUES (?, ?, 'user', 1, 0, ?, ?)
            """,
            (clean_email, hash_password(password), created_at, created_at),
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


def change_user_password(user_id: int, old_password: str, password: str) -> dict:
    with connect() as conn:
        row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        if not row or not row["is_active"]:
            raise HTTPException(status_code=404, detail="用户不存在。")
        if not verify_password(old_password, row["password_hash"]):
            raise HTTPException(status_code=400, detail="原密码不正确。")
        conn.execute(
            "UPDATE users SET password_hash = ?, updated_at = ? WHERE id = ?",
            (hash_password(password), now_iso(), user_id),
        )
        updated = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    return {"user": user_response(updated)}


def create_invite(email: str, admin_user: dict) -> dict:
    clean_email = normalize_email(email)
    if not clean_email or "@" not in clean_email:
        raise HTTPException(status_code=400, detail="请填写有效邮箱。")
    created_at = now_iso()
    code = uuid4().hex
    with connect() as conn:
        exists = conn.execute(
            "SELECT id FROM users WHERE LOWER(email) = ?",
            (clean_email,),
        ).fetchone()
        if exists:
            raise HTTPException(status_code=400, detail="该邮箱已存在。")
        pending = conn.execute(
            "SELECT id FROM invites WHERE LOWER(email) = ? AND is_used = 0",
            (clean_email,),
        ).fetchone()
        if pending:
            raise HTTPException(status_code=400, detail="该邮箱已有未使用邀请。")
        cursor = conn.execute(
            """
            INSERT INTO invites (email, code, is_used, created_by, created_at, expires_at)
            VALUES (?, ?, 0, ?, ?, NULL)
            """,
            (clean_email, code, admin_user["id"], created_at),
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
