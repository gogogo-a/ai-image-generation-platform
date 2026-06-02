import importlib
import os
import sqlite3
import sys
import tempfile
from pathlib import Path

from fastapi import HTTPException

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def load_modules(tmp_path):
    os.environ["APP_DATA_DIR"] = str(tmp_path)
    for name in list(sys.modules):
        if name == "app" or name.startswith("app."):
            del sys.modules[name]
    database = importlib.import_module("app.database")
    database.init_db()
    return {
        "database": database,
        "auth_service": importlib.import_module("app.services.auth_service"),
        "admin_controller": importlib.import_module("app.controllers.admin_controller"),
    }


def assert_http_error(status_code, action):
    try:
        action()
    except HTTPException as exc:
        assert exc.status_code == status_code
    else:
        raise AssertionError("expected HTTPException")


def test_unused_invite_returns_bound_email_and_used_invite_is_hidden():
    with tempfile.TemporaryDirectory() as tmp:
        modules = load_modules(tmp)
        auth_service = modules["auth_service"]

        invite = auth_service.create_invite("User@Example.COM", {"id": 1})

        assert auth_service.get_invite_info(invite["code"]) == {"email": "user@example.com"}

        auth_service.register_user(invite["code"], "secret123")

        assert_http_error(400, lambda: auth_service.get_invite_info(invite["code"]))


def test_user_table_uses_email_without_username_column():
    with tempfile.TemporaryDirectory() as tmp:
        modules = load_modules(tmp)
        database = modules["database"]

        with database.connect() as conn:
            columns = {row["name"] for row in conn.execute("PRAGMA table_info(users)").fetchall()}

        assert "email" in columns
        assert "username" not in columns


def test_existing_username_column_is_migrated_to_email_identity():
    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "app.sqlite3"
        with sqlite3.connect(db_path) as conn:
            conn.execute(
                """
                CREATE TABLE users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    username TEXT NOT NULL UNIQUE,
                    email TEXT UNIQUE,
                    password_hash TEXT NOT NULL,
                    role TEXT NOT NULL DEFAULT 'user',
                    is_active INTEGER NOT NULL DEFAULT 1,
                    can_view_all INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                INSERT INTO users
                    (id, username, email, password_hash, role, is_active, can_view_all, created_at, updated_at)
                VALUES (7, 'legacy', NULL, 'hash', 'user', 1, 0, '2026-01-01', '2026-01-01')
                """
            )

        modules = load_modules(tmp)
        database = modules["database"]

        with database.connect() as conn:
            columns = {row["name"] for row in conn.execute("PRAGMA table_info(users)").fetchall()}
            row = conn.execute("SELECT * FROM users WHERE id = 7").fetchone()

        assert "username" not in columns
        assert row["email"] == "legacy@local"


def test_existing_invites_keep_working_after_username_migration():
    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "app.sqlite3"
        with sqlite3.connect(db_path) as conn:
            conn.execute("PRAGMA foreign_keys = ON")
            conn.execute(
                """
                CREATE TABLE users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    username TEXT NOT NULL UNIQUE,
                    email TEXT UNIQUE,
                    password_hash TEXT NOT NULL,
                    role TEXT NOT NULL DEFAULT 'user',
                    is_active INTEGER NOT NULL DEFAULT 1,
                    can_view_all INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE invites (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    email TEXT NOT NULL,
                    code TEXT NOT NULL UNIQUE,
                    is_used INTEGER NOT NULL DEFAULT 0,
                    used_by INTEGER,
                    created_by INTEGER,
                    created_at TEXT NOT NULL,
                    used_at TEXT,
                    expires_at TEXT,
                    FOREIGN KEY(used_by) REFERENCES users(id) ON DELETE SET NULL,
                    FOREIGN KEY(created_by) REFERENCES users(id) ON DELETE SET NULL
                )
                """
            )
            conn.execute(
                """
                INSERT INTO users
                    (id, username, email, password_hash, role, is_active, can_view_all, created_at, updated_at)
                VALUES (1, 'admin', 'admin@local', 'hash', 'admin', 1, 1, '2026-01-01', '2026-01-01')
                """
            )
            conn.execute(
                """
                INSERT INTO invites
                    (email, code, is_used, created_by, created_at)
                VALUES ('migrated@example.com', 'migrated-invite-code', 0, 1, '2026-01-01')
                """
            )

        modules = load_modules(tmp)
        auth_service = modules["auth_service"]

        data = auth_service.register_user("migrated-invite-code", "secret123")

        assert data["user"]["email"] == "migrated@example.com"


def test_broken_users_legacy_invite_foreign_key_is_repaired():
    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "app.sqlite3"
        with sqlite3.connect(db_path) as conn:
            conn.execute("PRAGMA foreign_keys = OFF")
            conn.execute(
                """
                CREATE TABLE users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    email TEXT NOT NULL UNIQUE,
                    password_hash TEXT NOT NULL,
                    role TEXT NOT NULL DEFAULT 'user',
                    is_active INTEGER NOT NULL DEFAULT 1,
                    can_view_all INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE invites (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    email TEXT NOT NULL,
                    code TEXT NOT NULL UNIQUE,
                    is_used INTEGER NOT NULL DEFAULT 0,
                    used_by INTEGER,
                    created_by INTEGER,
                    created_at TEXT NOT NULL,
                    used_at TEXT,
                    expires_at TEXT,
                    FOREIGN KEY(used_by) REFERENCES users_legacy(id) ON DELETE SET NULL,
                    FOREIGN KEY(created_by) REFERENCES users_legacy(id) ON DELETE SET NULL
                )
                """
            )
            conn.execute(
                """
                INSERT INTO users
                    (id, email, password_hash, role, is_active, can_view_all, created_at, updated_at)
                VALUES (1, 'admin@local', 'hash', 'admin', 1, 1, '2026-01-01', '2026-01-01')
                """
            )
            conn.execute(
                """
                INSERT INTO invites
                    (email, code, is_used, created_by, created_at)
                VALUES ('repair@example.com', 'repair-invite-code', 0, 1, '2026-01-01')
                """
            )

        modules = load_modules(tmp)
        auth_service = modules["auth_service"]

        data = auth_service.register_user("repair-invite-code", "secret123")

        assert data["user"]["email"] == "repair@example.com"


def test_register_uses_invite_email_as_identity_and_marks_invite_used():
    with tempfile.TemporaryDirectory() as tmp:
        modules = load_modules(tmp)
        database = modules["database"]
        auth_service = modules["auth_service"]

        invite = auth_service.create_invite("buyer@example.com", {"id": 1})
        data = auth_service.register_user(invite["code"], "secret123")

        assert data["user"]["email"] == "buyer@example.com"

        with database.connect() as conn:
            invite_row = conn.execute("SELECT * FROM invites WHERE code = ?", (invite["code"],)).fetchone()
        assert invite_row["is_used"] == 1
        assert invite_row["used_by"] == data["user"]["id"]


def test_invite_creation_rejects_existing_user_and_pending_invite_email():
    with tempfile.TemporaryDirectory() as tmp:
        modules = load_modules(tmp)
        auth_service = modules["auth_service"]

        auth_service.create_invite("same@example.com", {"id": 1})
        assert_http_error(400, lambda: auth_service.create_invite("SAME@example.com", {"id": 1}))

        invite = auth_service.create_invite("registered@example.com", {"id": 1})
        auth_service.register_user(invite["code"], "secret123")

        assert_http_error(400, lambda: auth_service.create_invite("registered@example.com", {"id": 1}))


def test_user_password_change_requires_old_password_and_updates_login_password():
    with tempfile.TemporaryDirectory() as tmp:
        modules = load_modules(tmp)
        auth_service = modules["auth_service"]

        invite = auth_service.create_invite("profile@example.com", {"id": 1})
        data = auth_service.register_user(invite["code"], "oldpass123")
        user = data["user"]

        assert_http_error(400, lambda: auth_service.change_user_password(user["id"], "badpass", "newpass123"))

        auth_service.change_user_password(user["id"], "oldpass123", "newpass123")

        assert_http_error(400, lambda: auth_service.login_user("profile@example.com", "oldpass123"))
        assert auth_service.login_user("profile@example.com", "newpass123")["user"]["email"] == "profile@example.com"


def test_admin_reset_password_allows_user_to_login_with_new_password():
    with tempfile.TemporaryDirectory() as tmp:
        modules = load_modules(tmp)
        auth_service = modules["auth_service"]
        admin_controller = modules["admin_controller"]

        invite = auth_service.create_invite("reset@example.com", {"id": 1})
        data = auth_service.register_user(invite["code"], "oldpass123")

        payload = admin_controller.UserUpdate(password="reset123")
        admin_controller.update_user(data["user"]["id"], payload, {"id": 1, "role": "admin"})

        assert_http_error(400, lambda: auth_service.login_user("reset@example.com", "oldpass123"))
        assert auth_service.login_user("reset@example.com", "reset123")["user"]["email"] == "reset@example.com"


def test_used_invite_cannot_be_deleted_by_admin():
    with tempfile.TemporaryDirectory() as tmp:
        modules = load_modules(tmp)
        auth_service = modules["auth_service"]
        admin_controller = modules["admin_controller"]

        unused = auth_service.create_invite("unused-delete@example.com", {"id": 1})
        used = auth_service.create_invite("used-delete@example.com", {"id": 1})
        auth_service.register_user(used["code"], "secret123")

        admin_controller.delete_invite(unused["id"], {"id": 1, "role": "admin"})

        assert_http_error(400, lambda: admin_controller.delete_invite(used["id"], {"id": 1, "role": "admin"}))
