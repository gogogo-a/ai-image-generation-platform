import asyncio
import importlib
import os
import sys
import tempfile
from pathlib import Path

from fastapi import HTTPException
from unittest.mock import patch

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
        "schemas": importlib.import_module("app.schemas"),
        "auth_service": importlib.import_module("app.services.auth_service"),
        "admin_controller": importlib.import_module("app.controllers.admin_controller"),
        "config_controller": importlib.import_module("app.controllers.config_controller"),
        "title_controller": importlib.import_module("app.controllers.title_controller"),
        "task_service": importlib.import_module("app.services.task_service"),
    }


def insert_user(database, email, role="user"):
    now = database.now_iso()
    with database.connect() as conn:
        return conn.execute(
            """
            INSERT INTO users
                (email, password_hash, role, is_active, can_view_all, created_at, updated_at)
            VALUES (?, 'hash', ?, 1, 0, ?, ?)
            """,
            (email, role, now, now),
        ).lastrowid


def create_admin_resources(modules):
    database = modules["database"]
    schemas = modules["schemas"]
    config_controller = modules["config_controller"]
    title_controller = modules["title_controller"]
    admin = {"id": 1, "role": "admin", "can_view_all": 1}
    channel = config_controller.create_api_key(
        schemas.ApiChannelCreate(
            name="管理员配置",
            base_url="https://api.example.com",
            api_key="admin-secret",
            model="img-model",
            text_model="txt-model",
            max_batch_size=5,
            is_active=True,
        ),
        admin,
    )["item"]
    image_template = config_controller.create_template(
        schemas.StyleTemplateCreate(name="管理员图片模板", description="图片", prompt="图片模板提示词"),
        admin,
    )["item"]
    title_template = title_controller.create_template(
        schemas.TitleTemplateCreate(name="管理员标题模板", description="标题", prompt="标题模板提示词"),
        admin,
    )["item"]
    with database.connect() as conn:
        conn.execute(
            """
            INSERT INTO api_channels
                (user_id, name, base_url, api_key_encrypted, model, text_model, max_batch_size, is_active, created_at, updated_at)
            VALUES (1, '未分配配置', 'https://api.example.com', ?, 'img2', 'txt2', 5, 0, ?, ?)
            """,
            (database.encrypt_value("other-secret"), database.now_iso(), database.now_iso()),
        )
    return channel, image_template, title_template


def assert_status(status_code, action):
    try:
        action()
    except HTTPException as exc:
        assert exc.status_code == status_code
    else:
        raise AssertionError("expected HTTPException")


def test_invite_registration_inherits_resource_and_navigation_grants():
    with tempfile.TemporaryDirectory() as tmp:
        modules = load_modules(tmp)
        schemas = modules["schemas"]
        auth_service = modules["auth_service"]
        config_controller = modules["config_controller"]
        title_controller = modules["title_controller"]
        channel, image_template, title_template = create_admin_resources(modules)

        invite = auth_service.create_invite(
            schemas.InviteCreate(
                email="buyer@example.com",
                nav_items=["generate", "history", "profile"],
                api_channel_ids=[channel["id"]],
                image_template_keys=[image_template["key"]],
                title_template_keys=[title_template["key"]],
            ),
            {"id": 1, "role": "admin"},
        )
        data = auth_service.register_user(invite["code"], "secret123")
        user = data["user"]

        assert user["nav_items"] == ["generate", "history", "profile"]
        assert {item["id"] for item in config_controller.list_api_keys(user)["items"]} == {channel["id"]}
        assert {item["key"] for item in config_controller.list_templates(user)["items"]} == {image_template["key"]}
        assert title_template["key"] in {item["key"] for item in title_controller.list_templates(user)["items"]}


def test_admin_can_update_existing_user_grants():
    with tempfile.TemporaryDirectory() as tmp:
        modules = load_modules(tmp)
        database = modules["database"]
        schemas = modules["schemas"]
        admin_controller = modules["admin_controller"]
        config_controller = modules["config_controller"]
        title_controller = modules["title_controller"]
        channel, image_template, title_template = create_admin_resources(modules)
        user_id = insert_user(database, "buyer@example.com")

        updated = admin_controller.update_user(
            user_id,
            schemas.UserUpdate(
                nav_items=["titles", "profile"],
                api_channel_ids=[channel["id"]],
                image_template_keys=[image_template["key"]],
                title_template_keys=[title_template["key"]],
            ),
            {"id": 1, "role": "admin"},
        )["item"]

        assert updated["nav_items"] == ["titles", "profile"]
        user = {"id": user_id, "role": "user", "can_view_all": 0}
        assert [item["id"] for item in config_controller.list_api_keys(user)["items"]] == [channel["id"]]
        assert [item["key"] for item in config_controller.list_templates(user)["items"]] == [image_template["key"]]
        assert title_template["key"] in {item["key"] for item in title_controller.list_templates(user)["items"]}


def test_ungranted_admin_resources_cannot_be_used_by_plain_id():
    with tempfile.TemporaryDirectory() as tmp:
        modules = load_modules(tmp)
        database = modules["database"]
        task_service = modules["task_service"]
        title_controller = modules["title_controller"]
        schemas = modules["schemas"]
        channel, image_template, title_template = create_admin_resources(modules)
        user_id = insert_user(database, "buyer@example.com")
        user = {"id": user_id, "role": "user", "can_view_all": 0}

        conversation = title_controller.create_conversation(
            schemas.TitleConversationCreate(title="标题"),
            user,
        )["item"]
        assert_status(400, lambda: task_service.ensure_channel(channel["id"], user))
        assert_status(400, lambda: task_service.resolve_image_template(image_template["key"], user))

        async def send_title_message():
            with patch("app.controllers.title_controller.stream_chat_completion"):
                await title_controller.create_message(
                    conversation["id"],
                    schemas.TitleMessageCreate(
                        content="用户输入",
                        template_key=title_template["key"],
                        channel_id=channel["id"],
                        text_model="txt-model",
                    ),
                    user,
                )

        assert_status(400, lambda: asyncio.run(send_title_message()))
