import importlib
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.security import hash_password


def load_modules(tmp_path):
    os.environ["APP_DATA_DIR"] = str(tmp_path)
    for name in list(sys.modules):
        if name == "app" or name.startswith("app."):
            del sys.modules[name]
    database = importlib.import_module("app.database")
    database.init_db()
    return {
        "database": database,
        "title_controller": importlib.import_module("app.controllers.title_controller"),
    }


def test_user_conversation_list_filters_by_conversation_owner_without_ambiguous_user_id():
    with tempfile.TemporaryDirectory() as tmp:
        modules = load_modules(tmp)
        database = modules["database"]
        title_controller = modules["title_controller"]
        now = database.now_iso()

        with database.connect() as conn:
            conn.execute(
                """
                INSERT INTO users
                    (id, email, password_hash, role, is_active, can_view_all, created_at, updated_at)
                VALUES (2, 'title-user@example.com', ?, 'user', 1, 0, ?, ?)
                """,
                (hash_password("secret123"), now, now),
            )
            conn.execute(
                """
                INSERT INTO title_conversations
                    (id, user_id, title, channel_id, created_at, updated_at)
                VALUES ('own-conversation', 2, '自己的对话', NULL, ?, ?)
                """,
                (now, now),
            )
            conn.execute(
                """
                INSERT INTO title_conversations
                    (id, user_id, title, channel_id, created_at, updated_at)
                VALUES ('other-conversation', 1, '别人的对话', NULL, ?, ?)
                """,
                (now, now),
            )
            conn.execute(
                """
                INSERT INTO title_messages
                    (id, conversation_id, user_id, role, content, template_key, channel_id, created_at)
                VALUES ('message-1', 'own-conversation', 2, 'user', '内容', NULL, NULL, ?)
                """,
                (now,),
            )

        data = title_controller.list_conversations({"id": 2, "role": "user", "can_view_all": 0})

        assert [item["id"] for item in data["items"]] == ["own-conversation"]
        assert data["items"][0]["message_count"] == 1
