from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import os
import sqlite3

from dotenv import load_dotenv

from .security import encrypt_value, decrypt_value, mask_key, hash_password
from .templates import template_list


BACKEND_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = Path(os.getenv("APP_DATA_DIR", str(BACKEND_ROOT / "data")))
DB_PATH = DATA_DIR / "app.sqlite3"
DEFAULT_BASE_URL = "https://api.xstx.info"
DEFAULT_MODEL = "gpt-image-2"
DEFAULT_TEXT_MODEL = "gpt-5.5"
DEFAULT_MAX_BATCH_SIZE = 5
MODEL_TYPES = {"image", "text", "unknown"}
NAV_ITEMS = {
    "dashboard",
    "generate",
    "batch-image",
    "titles",
    "history",
    "templates",
    "api",
    "profile",
    "users",
    "invites",
}
DEFAULT_USER_NAV_ITEMS = ["generate", "batch-image", "titles", "history", "profile"]
ADMIN_NAV_ITEMS = ["dashboard", *DEFAULT_USER_NAV_ITEMS[:-1], "templates", "api", "profile", "users", "invites"]

load_dotenv(BACKEND_ROOT / ".env")


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def connect() -> sqlite3.Connection:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def _columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {row["name"] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}


def _add_column(conn: sqlite3.Connection, table: str, column: str, definition: str) -> None:
    if column not in _columns(conn, table):
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


def _legacy_email(row: sqlite3.Row) -> str:
    email = (row["email"] or "").strip().lower()
    if email:
        return email
    username = (row["username"] or "").strip().lower()
    if "@" in username:
        return username
    return f"{username or 'user'}@local"


def _migrate_users_to_email_identity(conn: sqlite3.Connection) -> None:
    columns = _columns(conn, "users")
    if "username" not in columns:
        return
    rows = conn.execute("SELECT * FROM users ORDER BY id ASC").fetchall()
    conn.commit()
    conn.execute("PRAGMA foreign_keys = OFF")
    conn.execute("PRAGMA legacy_alter_table = ON")
    conn.execute("ALTER TABLE users RENAME TO users_legacy")
    conn.execute(
        """
            CREATE TABLE users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email TEXT NOT NULL UNIQUE,
                phone TEXT UNIQUE,
                password_hash TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'user',
            is_active INTEGER NOT NULL DEFAULT 1,
            can_view_all INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """
    )
    used_emails: set[str] = set()
    for row in rows:
        email = _legacy_email(row)
        if email in used_emails:
            email = f"user-{row['id']}@local"
        used_emails.add(email)
        conn.execute(
            """
            INSERT INTO users
                (id, email, phone, password_hash, role, is_active, can_view_all, created_at, updated_at)
            VALUES (?, ?, NULL, ?, ?, ?, ?, ?, ?)
            """,
            (
                row["id"],
                email,
                row["password_hash"],
                row["role"],
                row["is_active"],
                row["can_view_all"],
                row["created_at"],
                row["updated_at"],
            ),
        )
    conn.execute("DROP TABLE users_legacy")
    conn.execute("PRAGMA legacy_alter_table = OFF")
    conn.execute("PRAGMA foreign_keys = ON")


def _quote_identifier(value: str) -> str:
    return '"' + value.replace('"', '""') + '"'


def _user_legacy_fk_tables(conn: sqlite3.Connection) -> list[str]:
    tables = [
        row["name"]
        for row in conn.execute(
            """
            SELECT name
            FROM sqlite_master
            WHERE type = 'table' AND name NOT LIKE 'sqlite_%'
            ORDER BY name ASC
            """
        ).fetchall()
    ]
    affected = []
    for table in tables:
        foreign_keys = conn.execute(f"PRAGMA foreign_key_list({_quote_identifier(table)})").fetchall()
        if any(row["table"] == "users_legacy" for row in foreign_keys):
            affected.append(table)
    return affected


def _repair_users_legacy_foreign_keys(conn: sqlite3.Connection) -> None:
    affected = _user_legacy_fk_tables(conn)
    if not affected:
        return
    conn.commit()
    conn.execute("PRAGMA foreign_keys = OFF")
    conn.execute("PRAGMA legacy_alter_table = ON")
    for table in affected:
        create_row = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = ?",
            (table,),
        ).fetchone()
        if not create_row or not create_row["sql"]:
            continue
        backup = f"{table}_legacy_fk"
        create_sql = create_row["sql"]
        create_sql = create_sql.replace("REFERENCES users_legacy", "REFERENCES users")
        create_sql = create_sql.replace('REFERENCES "users_legacy"', 'REFERENCES "users"')
        create_sql = create_sql.replace("REFERENCES 'users_legacy'", "REFERENCES 'users'")
        conn.execute(f"ALTER TABLE {_quote_identifier(table)} RENAME TO {_quote_identifier(backup)}")
        conn.execute(create_sql)
        columns = [row["name"] for row in conn.execute(f"PRAGMA table_info({_quote_identifier(backup)})").fetchall()]
        column_sql = ", ".join(_quote_identifier(column) for column in columns)
        conn.execute(
            f"""
            INSERT INTO {_quote_identifier(table)} ({column_sql})
            SELECT {column_sql}
            FROM {_quote_identifier(backup)}
            """
        )
        conn.execute(f"DROP TABLE {_quote_identifier(backup)}")
    conn.execute("PRAGMA legacy_alter_table = OFF")
    conn.execute("PRAGMA foreign_keys = ON")


def normalize_model_type(value: str | None) -> str:
    clean = (value or "unknown").strip().lower()
    return clean if clean in MODEL_TYPES else "unknown"


def normalize_channel_models(models) -> list[dict]:
    if not isinstance(models, list):
        return []
    result = []
    seen = set()
    for item in models:
        if isinstance(item, str):
            model_id = item.strip()
            model_type = "unknown"
        elif isinstance(item, dict):
            model_id = str(item.get("id") or item.get("name") or item.get("model") or "").strip()
            model_type = normalize_model_type(item.get("type"))
        else:
            continue
        if not model_id or model_id in seen:
            continue
        seen.add(model_id)
        result.append({"id": model_id, "type": model_type})
    return result


def load_channel_models(raw: str | None) -> list[dict]:
    if not raw:
        return []
    try:
        return normalize_channel_models(json.loads(raw))
    except (TypeError, ValueError):
        return []


def dump_channel_models(models) -> str:
    return json.dumps(normalize_channel_models(models), ensure_ascii=False)


def dump_json_list(values) -> str:
    return json.dumps(list(values or []), ensure_ascii=False)


def load_json_list(raw: str | None) -> list:
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
    except (TypeError, ValueError):
        return []
    return parsed if isinstance(parsed, list) else []


def normalize_nav_items(values) -> list[str]:
    cleaned = []
    seen = set()
    for value in values or []:
        item = str(value).strip()
        if item in NAV_ITEMS and item not in seen:
            seen.add(item)
            cleaned.append(item)
    return cleaned or list(DEFAULT_USER_NAV_ITEMS)


def normalize_int_ids(values) -> list[int]:
    cleaned = []
    seen = set()
    for value in values or []:
        try:
            item = int(value)
        except (TypeError, ValueError):
            continue
        if item > 0 and item not in seen:
            seen.add(item)
            cleaned.append(item)
    return cleaned


def normalize_keys(values) -> list[str]:
    cleaned = []
    seen = set()
    for value in values or []:
        item = str(value or "").strip()
        if item and item not in seen:
            seen.add(item)
            cleaned.append(item)
    return cleaned


def title_template_seed() -> list[tuple[str, str, str, str]]:
    return [
        (
            "amazon",
            "Amazon 标题",
            "适合 Amazon 商品标题",
            "根据商品信息生成 Amazon 商品标题。标题要清晰包含核心关键词、适用场景、规格卖点，避免夸张承诺。按本次选择的数量输出 Markdown 编号列表，每个标题都要可直接使用。",
        ),
        (
            "tiktok",
            "TikTok Shop 标题",
            "适合 TikTok Shop 货架标题",
            "根据商品信息生成 TikTok Shop 商品标题。标题要短促、有购买吸引力，突出使用场景和核心卖点。按本次选择的数量输出 Markdown 编号列表，并兼顾短视频货架搜索。",
        ),
        (
            "seo",
            "独立站 SEO 标题",
            "适合独立站搜索标题",
            "根据商品信息生成独立站 SEO 商品标题。标题要自然包含搜索关键词，兼顾点击率和可读性。按本次选择的数量输出 Markdown 编号列表，可补充简短关键词组合建议。",
        ),
        (
            "xiaohongshu",
            "小红书标题",
            "适合小红书种草标题",
            "根据商品信息生成小红书风格标题。标题要口语化、有种草感但不夸大。按本次选择的数量输出 Markdown 编号列表，可补充适合搭配的标签。",
        ),
    ]


def init_db() -> None:
    with connect() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS api_channels (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                name TEXT NOT NULL,
                base_url TEXT NOT NULL,
                api_key_encrypted TEXT NOT NULL,
                model TEXT NOT NULL,
                text_model TEXT NOT NULL DEFAULT 'gpt-5.5',
                models_json TEXT NOT NULL DEFAULT '[]',
                models_updated_at TEXT,
                max_batch_size INTEGER NOT NULL,
                is_active INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email TEXT NOT NULL UNIQUE,
                phone TEXT UNIQUE,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'user',
                is_active INTEGER NOT NULL DEFAULT 1,
                can_view_all INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS sessions (
                token TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL,
                created_at TEXT NOT NULL,
                expires_at TEXT,
                FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS invites (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email TEXT NOT NULL,
                phone TEXT,
                code TEXT NOT NULL UNIQUE,
                is_used INTEGER NOT NULL DEFAULT 0,
                used_by INTEGER,
                created_by INTEGER,
                created_at TEXT NOT NULL,
                used_at TEXT,
                expires_at TEXT,
                nav_items_json TEXT NOT NULL DEFAULT '[]',
                api_channel_ids_json TEXT NOT NULL DEFAULT '[]',
                image_template_keys_json TEXT NOT NULL DEFAULT '[]',
                title_template_keys_json TEXT NOT NULL DEFAULT '[]',
                FOREIGN KEY(used_by) REFERENCES users(id) ON DELETE SET NULL,
                FOREIGN KEY(created_by) REFERENCES users(id) ON DELETE SET NULL
            );

            CREATE TABLE IF NOT EXISTS user_nav_grants (
                user_id INTEGER NOT NULL,
                nav_item TEXT NOT NULL,
                created_at TEXT NOT NULL,
                PRIMARY KEY(user_id, nav_item),
                FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS user_api_channel_grants (
                user_id INTEGER NOT NULL,
                channel_id INTEGER NOT NULL,
                created_at TEXT NOT NULL,
                PRIMARY KEY(user_id, channel_id),
                FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE,
                FOREIGN KEY(channel_id) REFERENCES api_channels(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS user_image_template_grants (
                user_id INTEGER NOT NULL,
                template_key TEXT NOT NULL,
                created_at TEXT NOT NULL,
                PRIMARY KEY(user_id, template_key),
                FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE,
                FOREIGN KEY(template_key) REFERENCES style_templates(key) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS user_title_template_grants (
                user_id INTEGER NOT NULL,
                template_key TEXT NOT NULL,
                created_at TEXT NOT NULL,
                PRIMARY KEY(user_id, template_key),
                FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE,
                FOREIGN KEY(template_key) REFERENCES title_templates(key) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS generations (
                id TEXT PRIMARY KEY,
                task_id TEXT,
                product_original_name TEXT NOT NULL,
                product_path TEXT NOT NULL,
                template_key TEXT NOT NULL,
                template_name TEXT NOT NULL,
                prompt TEXT NOT NULL,
                requested_count INTEGER NOT NULL,
                status TEXT NOT NULL,
                error_message TEXT,
                channel_id INTEGER,
                sort_order INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                completed_at TEXT,
                FOREIGN KEY(channel_id) REFERENCES api_channels(id) ON DELETE SET NULL
            );

            CREATE TABLE IF NOT EXISTS generated_images (
                id TEXT PRIMARY KEY,
                generation_id TEXT NOT NULL,
                filename TEXT NOT NULL,
                storage_path TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY(generation_id) REFERENCES generations(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS style_templates (
                key TEXT PRIMARY KEY,
                user_id INTEGER,
                name TEXT NOT NULL,
                description TEXT NOT NULL,
                prompt TEXT NOT NULL,
                is_system INTEGER NOT NULL DEFAULT 0,
                is_active INTEGER NOT NULL DEFAULT 1,
                template_type TEXT NOT NULL DEFAULT 'image',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS tasks (
                id TEXT PRIMARY KEY,
                user_id INTEGER,
                admin_visible INTEGER NOT NULL DEFAULT 0,
                task_type TEXT NOT NULL DEFAULT 'image',
                task_name TEXT NOT NULL DEFAULT '',
                template_key TEXT NOT NULL,
                template_name TEXT NOT NULL,
                prompt TEXT NOT NULL,
                requested_count INTEGER NOT NULL,
                quality TEXT NOT NULL DEFAULT 'auto',
                channel_id INTEGER,
                total_items INTEGER NOT NULL,
                total_images INTEGER NOT NULL,
                completed_images INTEGER NOT NULL DEFAULT 0,
                failed_items INTEGER NOT NULL DEFAULT 0,
                concurrency_limit INTEGER NOT NULL DEFAULT 0,
                active_workers INTEGER NOT NULL DEFAULT 0,
                attempt_count INTEGER NOT NULL DEFAULT 0,
                auto_retry_count INTEGER NOT NULL DEFAULT 0,
                status TEXT NOT NULL,
                error_message TEXT,
                stop_requested INTEGER NOT NULL DEFAULT 0,
                retry_of TEXT,
                created_at TEXT NOT NULL,
                started_at TEXT,
                completed_at TEXT,
                updated_at TEXT NOT NULL DEFAULT '',
                FOREIGN KEY(channel_id) REFERENCES api_channels(id) ON DELETE SET NULL
            );

            CREATE TABLE IF NOT EXISTS batch_process_tasks (
                id TEXT PRIMARY KEY,
                task_id TEXT NOT NULL,
                mode TEXT NOT NULL,
                target_language TEXT,
                created_at TEXT NOT NULL,
                FOREIGN KEY(task_id) REFERENCES tasks(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS batch_process_items (
                id TEXT PRIMARY KEY,
                task_id TEXT NOT NULL,
                generation_id TEXT NOT NULL,
                source_path TEXT NOT NULL,
                status TEXT NOT NULL,
                error_message TEXT,
                created_at TEXT NOT NULL,
                FOREIGN KEY(task_id) REFERENCES tasks(id) ON DELETE CASCADE,
                FOREIGN KEY(generation_id) REFERENCES generations(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS task_run_items (
                id TEXT PRIMARY KEY,
                task_id TEXT NOT NULL,
                generation_id TEXT NOT NULL,
                label TEXT NOT NULL,
                status TEXT NOT NULL,
                attempt_count INTEGER NOT NULL DEFAULT 0,
                retry_count INTEGER NOT NULL DEFAULT 0,
                active_slot INTEGER,
                error_message TEXT,
                created_at TEXT NOT NULL,
                started_at TEXT,
                completed_at TEXT,
                updated_at TEXT NOT NULL,
                FOREIGN KEY(task_id) REFERENCES tasks(id) ON DELETE CASCADE,
                FOREIGN KEY(generation_id) REFERENCES generations(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS title_templates (
                key TEXT PRIMARY KEY,
                user_id INTEGER,
                name TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                prompt TEXT NOT NULL,
                is_system INTEGER NOT NULL DEFAULT 0,
                is_active INTEGER NOT NULL DEFAULT 1,
                template_type TEXT NOT NULL DEFAULT 'title',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS title_conversations (
                id TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                channel_id INTEGER,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE,
                FOREIGN KEY(channel_id) REFERENCES api_channels(id) ON DELETE SET NULL
            );

            CREATE TABLE IF NOT EXISTS title_messages (
                id TEXT PRIMARY KEY,
                conversation_id TEXT NOT NULL,
                user_id INTEGER NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                template_key TEXT,
                channel_id INTEGER,
                created_at TEXT NOT NULL,
                FOREIGN KEY(conversation_id) REFERENCES title_conversations(id) ON DELETE CASCADE,
                FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE,
                FOREIGN KEY(channel_id) REFERENCES api_channels(id) ON DELETE SET NULL
            );

            CREATE TABLE IF NOT EXISTS usage_stats (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                task_id TEXT,
                task_type TEXT NOT NULL,
                channel_id INTEGER,
                amount INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL,
                FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE SET NULL,
                FOREIGN KEY(channel_id) REFERENCES api_channels(id) ON DELETE SET NULL
            );
            """
        )
        _add_column(conn, "api_channels", "user_id", "INTEGER")
        _add_column(conn, "users", "phone", "TEXT")
        _add_column(conn, "invites", "phone", "TEXT")
        _add_column(conn, "invites", "nav_items_json", "TEXT NOT NULL DEFAULT '[]'")
        _add_column(conn, "invites", "api_channel_ids_json", "TEXT NOT NULL DEFAULT '[]'")
        _add_column(conn, "invites", "image_template_keys_json", "TEXT NOT NULL DEFAULT '[]'")
        _add_column(conn, "invites", "title_template_keys_json", "TEXT NOT NULL DEFAULT '[]'")
        _add_column(conn, "api_channels", "text_model", f"TEXT NOT NULL DEFAULT '{DEFAULT_TEXT_MODEL}'")
        _add_column(conn, "api_channels", "models_json", "TEXT NOT NULL DEFAULT '[]'")
        _add_column(conn, "api_channels", "models_updated_at", "TEXT")
        generation_columns = {
            row["name"] for row in conn.execute("PRAGMA table_info(generations)").fetchall()
        }
        if "task_id" not in generation_columns:
            conn.execute("ALTER TABLE generations ADD COLUMN task_id TEXT")
        if "sort_order" not in generation_columns:
            conn.execute("ALTER TABLE generations ADD COLUMN sort_order INTEGER NOT NULL DEFAULT 0")
        if "quality" not in generation_columns:
            conn.execute("ALTER TABLE generations ADD COLUMN quality TEXT NOT NULL DEFAULT 'auto'")
        if "input_paths" not in generation_columns:
            conn.execute("ALTER TABLE generations ADD COLUMN input_paths TEXT")
        _add_column(conn, "generations", "user_id", "INTEGER")
        _add_column(conn, "generations", "task_type", "TEXT NOT NULL DEFAULT 'image'")
        _add_column(conn, "generations", "aspect_ratio", "TEXT NOT NULL DEFAULT '1:1'")
        _add_column(conn, "generations", "resolution", "TEXT NOT NULL DEFAULT '1024'")
        _add_column(conn, "generations", "output_size", "TEXT NOT NULL DEFAULT '1024x1024'")
        _add_column(conn, "generations", "model", f"TEXT NOT NULL DEFAULT '{DEFAULT_MODEL}'")
        task_columns = {
            row["name"] for row in conn.execute("PRAGMA table_info(tasks)").fetchall()
        }
        if "quality" not in task_columns:
            conn.execute("ALTER TABLE tasks ADD COLUMN quality TEXT NOT NULL DEFAULT 'auto'")
        _add_column(conn, "tasks", "user_id", "INTEGER")
        _add_column(conn, "tasks", "admin_visible", "INTEGER NOT NULL DEFAULT 0")
        _add_column(conn, "tasks", "task_type", "TEXT NOT NULL DEFAULT 'image'")
        _add_column(conn, "tasks", "task_name", "TEXT NOT NULL DEFAULT ''")
        _add_column(conn, "tasks", "aspect_ratio", "TEXT NOT NULL DEFAULT '1:1'")
        _add_column(conn, "tasks", "resolution", "TEXT NOT NULL DEFAULT '1024'")
        _add_column(conn, "tasks", "output_size", "TEXT NOT NULL DEFAULT '1024x1024'")
        _add_column(conn, "tasks", "model", f"TEXT NOT NULL DEFAULT '{DEFAULT_MODEL}'")
        _add_column(conn, "tasks", "concurrency_limit", "INTEGER NOT NULL DEFAULT 0")
        _add_column(conn, "tasks", "active_workers", "INTEGER NOT NULL DEFAULT 0")
        _add_column(conn, "tasks", "attempt_count", "INTEGER NOT NULL DEFAULT 0")
        _add_column(conn, "tasks", "auto_retry_count", "INTEGER NOT NULL DEFAULT 0")
        _add_column(conn, "tasks", "updated_at", "TEXT NOT NULL DEFAULT ''")
        _add_column(conn, "title_templates", "user_id", "INTEGER")
        _add_column(conn, "style_templates", "user_id", "INTEGER")
        _add_column(conn, "style_templates", "template_type", "TEXT NOT NULL DEFAULT 'image'")
        _add_column(conn, "title_templates", "description", "TEXT NOT NULL DEFAULT ''")
        _add_column(conn, "title_templates", "template_type", "TEXT NOT NULL DEFAULT 'title'")
        _add_column(conn, "title_messages", "reasoning_content", "TEXT NOT NULL DEFAULT ''")
        _migrate_users_to_email_identity(conn)
        _repair_users_legacy_foreign_keys(conn)
        conn.execute("UPDATE style_templates SET template_type = 'image' WHERE template_type IS NULL OR template_type = ''")
        conn.execute("UPDATE title_templates SET template_type = 'title' WHERE template_type IS NULL OR template_type = ''")
        conn.execute("UPDATE tasks SET quality = 'medium' WHERE quality = 'standard'")
        conn.execute("UPDATE tasks SET quality = 'high' WHERE quality = 'hd'")
        conn.execute("UPDATE tasks SET updated_at = created_at WHERE updated_at IS NULL OR updated_at = ''")
        conn.execute("UPDATE generations SET quality = 'medium' WHERE quality = 'standard'")
        conn.execute("UPDATE generations SET quality = 'high' WHERE quality = 'hd'")
        created_at = now_iso()
        admin = conn.execute("SELECT * FROM users WHERE email = 'admin@local'").fetchone()
        if not admin:
            cursor = conn.execute(
                """
                INSERT INTO users
                    (email, password_hash, role, is_active, can_view_all, created_at, updated_at)
                VALUES ('admin@local', ?, 'admin', 1, 1, ?, ?)
                """,
                (hash_password("123456"), created_at, created_at),
            )
            admin_id = cursor.lastrowid
        else:
            admin_id = admin["id"]
        conn.execute("UPDATE api_channels SET user_id = ? WHERE user_id IS NULL", (admin_id,))
        conn.execute("UPDATE style_templates SET user_id = ? WHERE user_id IS NULL", (admin_id,))
        conn.execute("UPDATE tasks SET user_id = ? WHERE user_id IS NULL", (admin_id,))
        conn.execute("UPDATE generations SET user_id = ? WHERE user_id IS NULL", (admin_id,))
        for row in conn.execute(
            "SELECT id, product_path FROM generations WHERE input_paths IS NULL OR input_paths = ''"
        ).fetchall():
            conn.execute(
                "UPDATE generations SET input_paths = ? WHERE id = ?",
                (dump_path_list([row["product_path"]]), row["id"]),
            )
        count = conn.execute("SELECT COUNT(*) AS total FROM api_channels").fetchone()["total"]
        seed_key = os.getenv("OPENAI_API_KEY", "").strip()
        if count == 0 and seed_key:
            created_at = now_iso()
            conn.execute(
                """
                INSERT INTO api_channels
                    (user_id, name, base_url, api_key_encrypted, model, text_model, max_batch_size, is_active, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?, ?)
                """,
                (
                    admin_id,
                    "默认中转通道",
                    os.getenv("OPENAI_BASE_URL", DEFAULT_BASE_URL).strip() or DEFAULT_BASE_URL,
                    encrypt_value(seed_key),
                    os.getenv("OPENAI_IMAGE_MODEL", DEFAULT_MODEL).strip() or DEFAULT_MODEL,
                    os.getenv("OPENAI_TEXT_MODEL", DEFAULT_TEXT_MODEL).strip() or DEFAULT_TEXT_MODEL,
                    int(os.getenv("OPENAI_MAX_BATCH_SIZE", str(DEFAULT_MAX_BATCH_SIZE))),
                    created_at,
                    created_at,
                ),
            )
        conn.execute(
            "UPDATE api_channels SET text_model = ? WHERE text_model IS NULL OR text_model = ''",
            (DEFAULT_TEXT_MODEL,),
        )
        conn.execute(
            "UPDATE api_channels SET models_json = '[]' WHERE models_json IS NULL OR models_json = ''"
        )
        conn.execute(
            "UPDATE tasks SET model = ? WHERE model IS NULL OR model = ''",
            (DEFAULT_MODEL,),
        )
        conn.execute(
            "UPDATE generations SET model = ? WHERE model IS NULL OR model = ''",
            (DEFAULT_MODEL,),
        )
        title_count = conn.execute("SELECT COUNT(*) AS total FROM title_templates").fetchone()["total"]
        if title_count == 0:
            conn.executemany(
                """
                INSERT INTO title_templates
                    (key, user_id, name, description, prompt, is_system, is_active, template_type, created_at, updated_at)
                VALUES (?, NULL, ?, ?, ?, 1, 1, 'title', ?, ?)
                """,
                [
                    (key, name, description, prompt, created_at, created_at)
                    for key, name, description, prompt in title_template_seed()
                ],
            )
        else:
            for key, name, description, prompt in title_template_seed():
                conn.execute(
                    """
                    UPDATE title_templates
                    SET name = ?, description = ?, prompt = ?, template_type = 'title', updated_at = ?
                    WHERE key = ? AND is_system = 1
                    """,
                    (name, description, prompt, now_iso(), key),
                )


def row_to_channel(row: sqlite3.Row, include_secret: bool = False) -> dict:
    api_key = decrypt_value(row["api_key_encrypted"])
    data = {
        "id": row["id"],
        "user_id": row["user_id"] if "user_id" in row.keys() else None,
        "name": row["name"],
        "base_url": row["base_url"],
        "model": row["model"],
        "text_model": row["text_model"],
        "models": load_channel_models(row["models_json"] if "models_json" in row.keys() else "[]"),
        "models_updated_at": row["models_updated_at"] if "models_updated_at" in row.keys() else None,
        "max_batch_size": row["max_batch_size"],
        "is_active": bool(row["is_active"]),
        "masked_key": mask_key(api_key),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }
    if include_secret:
        data["api_key"] = api_key
    return data


def user_nav_items(user_id: int, role: str | None = None) -> list[str]:
    if role == "admin":
        return list(ADMIN_NAV_ITEMS)
    with connect() as conn:
        rows = conn.execute(
            "SELECT nav_item FROM user_nav_grants WHERE user_id = ? ORDER BY rowid ASC",
            (user_id,),
        ).fetchall()
    return normalize_nav_items([row["nav_item"] for row in rows])


def set_user_grants(
    user_id: int,
    *,
    nav_items=None,
    api_channel_ids=None,
    image_template_keys=None,
    title_template_keys=None,
    conn: sqlite3.Connection | None = None,
) -> None:
    own_conn = conn is None
    active_conn = conn or connect()
    try:
        now = now_iso()
        if nav_items is not None:
            active_conn.execute("DELETE FROM user_nav_grants WHERE user_id = ?", (user_id,))
            active_conn.executemany(
                "INSERT INTO user_nav_grants (user_id, nav_item, created_at) VALUES (?, ?, ?)",
                [(user_id, item, now) for item in normalize_nav_items(nav_items)],
            )
        if api_channel_ids is not None:
            active_conn.execute("DELETE FROM user_api_channel_grants WHERE user_id = ?", (user_id,))
            active_conn.executemany(
                "INSERT INTO user_api_channel_grants (user_id, channel_id, created_at) VALUES (?, ?, ?)",
                [(user_id, item, now) for item in normalize_int_ids(api_channel_ids)],
            )
        if image_template_keys is not None:
            active_conn.execute("DELETE FROM user_image_template_grants WHERE user_id = ?", (user_id,))
            active_conn.executemany(
                "INSERT INTO user_image_template_grants (user_id, template_key, created_at) VALUES (?, ?, ?)",
                [(user_id, item, now) for item in normalize_keys(image_template_keys)],
            )
        if title_template_keys is not None:
            active_conn.execute("DELETE FROM user_title_template_grants WHERE user_id = ?", (user_id,))
            active_conn.executemany(
                "INSERT INTO user_title_template_grants (user_id, template_key, created_at) VALUES (?, ?, ?)",
                [(user_id, item, now) for item in normalize_keys(title_template_keys)],
            )
    finally:
        if own_conn:
            active_conn.close()


def user_grants(user_id: int, role: str | None = None) -> dict:
    with connect() as conn:
        api_rows = conn.execute(
            "SELECT channel_id FROM user_api_channel_grants WHERE user_id = ? ORDER BY rowid ASC",
            (user_id,),
        ).fetchall()
        image_rows = conn.execute(
            "SELECT template_key FROM user_image_template_grants WHERE user_id = ? ORDER BY rowid ASC",
            (user_id,),
        ).fetchall()
        title_rows = conn.execute(
            "SELECT template_key FROM user_title_template_grants WHERE user_id = ? ORDER BY rowid ASC",
            (user_id,),
        ).fetchall()
    return {
        "nav_items": user_nav_items(user_id, role),
        "api_channel_ids": [row["channel_id"] for row in api_rows],
        "image_template_keys": [row["template_key"] for row in image_rows],
        "title_template_keys": [row["template_key"] for row in title_rows],
    }


def dump_path_list(paths) -> str:
    return json.dumps([str(path) for path in paths], ensure_ascii=False)


def generation_input_paths(row) -> list[str]:
    raw = None
    try:
        raw = row["input_paths"]
    except (IndexError, KeyError):
        raw = None
    paths: list[str] = []
    if raw:
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, list):
                paths = [str(item) for item in parsed if item]
        except (TypeError, ValueError):
            paths = []
    if paths:
        return paths
    try:
        product_path = row["product_path"]
    except (IndexError, KeyError):
        product_path = None
    return [str(product_path)] if product_path else []


def get_active_channel(user_id: int) -> dict | None:
    with connect() as conn:
        row = conn.execute(
            "SELECT * FROM api_channels WHERE user_id = ? AND is_active = 1 ORDER BY id DESC LIMIT 1",
            (user_id,),
        ).fetchone()
        if not row:
            row = conn.execute(
                "SELECT * FROM api_channels WHERE user_id = ? ORDER BY id DESC LIMIT 1",
                (user_id,),
            ).fetchone()
        if not row:
            row = conn.execute(
                """
                SELECT a.*
                FROM api_channels a
                JOIN user_api_channel_grants g ON g.channel_id = a.id
                WHERE g.user_id = ?
                ORDER BY a.is_active DESC, a.id DESC
                LIMIT 1
                """,
                (user_id,),
            ).fetchone()
        return row_to_channel(row, include_secret=True) if row else None


def row_to_template(row: sqlite3.Row) -> dict:
    return {
        "key": row["key"],
        "user_id": row["user_id"] if "user_id" in row.keys() else None,
        "name": row["name"],
        "description": row["description"],
        "template_type": row["template_type"] if "template_type" in row.keys() else "image",
        "prompt": row["prompt"],
        "is_system": bool(row["is_system"]),
        "is_active": bool(row["is_active"]),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def list_style_templates(user_id: int, active_only: bool = False) -> list[dict]:
    sql = """
        SELECT DISTINCT s.*
        FROM style_templates s
        LEFT JOIN user_image_template_grants g ON g.template_key = s.key AND g.user_id = ?
        WHERE s.template_type = 'image' AND (s.user_id = ? OR g.user_id IS NOT NULL)
    """
    params: list = [user_id]
    params.append(user_id)
    if active_only:
        sql += " AND s.is_active = 1"
    sql += " ORDER BY s.created_at ASC"
    with connect() as conn:
        rows = conn.execute(sql, params).fetchall()
    return [row_to_template(row) for row in rows]


def get_style_template(key: str, user_id: int, active_only: bool = False) -> dict | None:
    sql = """
        SELECT DISTINCT s.*
        FROM style_templates s
        LEFT JOIN user_image_template_grants g ON g.template_key = s.key AND g.user_id = ?
        WHERE s.key = ? AND s.template_type = 'image' AND (s.user_id = ? OR g.user_id IS NOT NULL)
    """
    params: list = [user_id, key, user_id]
    if active_only:
        sql += " AND s.is_active = 1"
    with connect() as conn:
        row = conn.execute(sql, params).fetchone()
    return row_to_template(row) if row else None
