from __future__ import annotations

from uuid import uuid4

from fastapi import HTTPException

from ..database import (
    connect,
    dump_json_list,
    load_json_list,
    normalize_int_ids,
    normalize_keys,
    normalize_nav_items,
    now_iso,
    set_user_grants,
)
from ..dependencies import user_response
from ..security import hash_password, make_token, verify_password


def normalize_email(email: str | None) -> str:
    return (email or "").strip().lower()


def normalize_phone(phone: str | None) -> str:
    return "".join(ch for ch in (phone or "").strip() if ch.isdigit() or ch == "+")


def _is_phone(value: str) -> bool:
    clean = normalize_phone(value)
    digits = clean[1:] if clean.startswith("+") else clean
    return clean == value.strip() and 6 <= len(digits) <= 20 and digits.isdigit()


def _placeholder_email(phone: str) -> str:
    digits = normalize_phone(phone).lstrip("+") or "phone"
    return f"phone-{digits}@local"


def _account_where(clean_email: str, clean_phone: str, email_column: str = "email") -> tuple[str, list]:
    parts = []
    params = []
    if clean_email:
        parts.append(f"LOWER({email_column}) = ?")
        params.append(clean_email)
    if clean_phone:
        parts.append("phone = ?")
        params.append(clean_phone)
    return " OR ".join(parts) or "1 = 0", params


def login_user(account: str, password: str) -> dict:
    clean_account = (account or "").strip()
    clean_email = normalize_email(clean_account)
    clean_phone = normalize_phone(clean_account)
    with connect() as conn:
        where, params = _account_where(clean_email, clean_phone)
        row = conn.execute(f"SELECT * FROM users WHERE {where}", params).fetchone()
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
    email = normalize_email(invite["email"])
    phone = normalize_phone(invite["phone"] if "phone" in invite.keys() else "")
    return {"email": email, "phone": phone, "account": email or phone}


def _invite_payload(invite) -> dict:
    return {
        "nav_items": normalize_nav_items(load_json_list(invite["nav_items_json"])),
        "api_channel_ids": normalize_int_ids(load_json_list(invite["api_channel_ids_json"])),
        "image_template_keys": normalize_keys(load_json_list(invite["image_template_keys_json"])),
        "title_template_keys": normalize_keys(load_json_list(invite["title_template_keys_json"])),
    }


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
        clean_phone = normalize_phone(invite["phone"] if "phone" in invite.keys() else "")
        if not clean_email and not clean_phone:
            raise HTTPException(status_code=400, detail="邀请信息无效。")
        if not clean_email:
            clean_email = _placeholder_email(clean_phone)
        where, params = _account_where(clean_email, clean_phone)
        exists = conn.execute(f"SELECT id FROM users WHERE {where}", params).fetchone()
        if exists:
            raise HTTPException(status_code=400, detail="账号已存在。")
        created_at = now_iso()
        cursor = conn.execute(
            """
            INSERT INTO users
                (email, phone, password_hash, role, is_active, can_view_all, created_at, updated_at)
            VALUES (?, ?, ?, 'user', 1, 0, ?, ?)
            """,
            (clean_email, clean_phone or None, hash_password(password), created_at, created_at),
        )
        user_id = cursor.lastrowid
        conn.execute(
            "UPDATE invites SET is_used = 1, used_by = ?, used_at = ? WHERE id = ?",
            (user_id, created_at, invite["id"]),
        )
        set_user_grants(user_id, conn=conn, **_invite_payload(invite))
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


def create_invite(payload, admin_user: dict) -> dict:
    clean_email = normalize_email(payload.email if hasattr(payload, "email") else payload)
    clean_phone = normalize_phone(getattr(payload, "phone", None))
    if clean_email and "@" not in clean_email:
        raise HTTPException(status_code=400, detail="请填写有效邮箱。")
    if clean_phone and not _is_phone(clean_phone):
        raise HTTPException(status_code=400, detail="请填写有效手机号。")
    if not clean_email and not clean_phone:
        raise HTTPException(status_code=400, detail="请填写邮箱或手机号。")
    nav_items = normalize_nav_items(getattr(payload, "nav_items", None))
    api_channel_ids = normalize_int_ids(getattr(payload, "api_channel_ids", None))
    image_template_keys = normalize_keys(getattr(payload, "image_template_keys", None))
    title_template_keys = normalize_keys(getattr(payload, "title_template_keys", None))
    created_at = now_iso()
    code = uuid4().hex
    with connect() as conn:
        where, params = _account_where(clean_email, clean_phone)
        exists = conn.execute(f"SELECT id FROM users WHERE {where}", params).fetchone()
        if exists:
            raise HTTPException(status_code=400, detail="该账号已存在。")
        invite_where, invite_params = _account_where(clean_email, clean_phone)
        pending = conn.execute(
            f"SELECT id FROM invites WHERE is_used = 0 AND ({invite_where})",
            invite_params,
        ).fetchone()
        if pending:
            raise HTTPException(status_code=400, detail="该账号已有未使用邀请。")
        cursor = conn.execute(
            """
            INSERT INTO invites
                (email, phone, code, is_used, created_by, created_at, expires_at, nav_items_json,
                 api_channel_ids_json, image_template_keys_json, title_template_keys_json)
            VALUES (?, ?, ?, 0, ?, ?, NULL, ?, ?, ?, ?)
            """,
            (
                clean_email,
                clean_phone or None,
                code,
                admin_user["id"],
                created_at,
                dump_json_list(nav_items),
                dump_json_list(api_channel_ids),
                dump_json_list(image_template_keys),
                dump_json_list(title_template_keys),
            ),
        )
        row = conn.execute("SELECT * FROM invites WHERE id = ?", (cursor.lastrowid,)).fetchone()
    return invite_response(row)


def invite_response(row) -> dict:
    payload = _invite_payload(row)
    return {
        "id": row["id"],
        "email": row["email"],
        "phone": row["phone"] if "phone" in row.keys() else "",
        "account": row["email"] or (row["phone"] if "phone" in row.keys() else ""),
        "code": row["code"],
        "is_used": bool(row["is_used"]),
        "used_by": row["used_by"],
        "created_by": row["created_by"],
        "created_at": row["created_at"],
        "used_at": row["used_at"],
        "expires_at": row["expires_at"],
        **payload,
        "invite_path": f"/register?invite={row['code']}",
    }
