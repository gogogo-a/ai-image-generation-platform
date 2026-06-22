import importlib
import os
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
        "schemas": importlib.import_module("app.schemas"),
        "config_controller": importlib.import_module("app.controllers.config_controller"),
        "task_service": importlib.import_module("app.services.task_service"),
    }


def user(user_id, role="user"):
    return {"id": user_id, "role": role, "can_view_all": 0}


def insert_user(database, user_id, email):
    now = database.now_iso()
    with database.connect() as conn:
        conn.execute(
            """
            INSERT INTO users
                (id, email, password_hash, role, is_active, can_view_all, created_at, updated_at)
            VALUES (?, ?, 'hash', 'user', 1, 0, ?, ?)
            """,
            (user_id, email, now, now),
        )


def create_channel(config_controller, schemas, owner, name, active=True):
    return config_controller.create_api_key(
        schemas.ApiChannelCreate(
            name=name,
            base_url="https://api.example.com",
            api_key=f"{name}-secret",
            model="image-model",
            text_model="text-model",
            max_batch_size=3,
            is_active=active,
        ),
        owner,
    )["item"]


def assert_status(status_code, action):
    try:
        action()
    except HTTPException as exc:
        assert exc.status_code == status_code
    else:
        raise AssertionError("expected HTTPException")


def test_api_channels_table_has_user_owner_and_existing_rows_belong_to_admin():
    with tempfile.TemporaryDirectory() as tmp:
        modules = load_modules(tmp)
        database = modules["database"]

        with database.connect() as conn:
            columns = {row["name"] for row in conn.execute("PRAGMA table_info(api_channels)").fetchall()}
            rows = conn.execute("SELECT user_id FROM api_channels").fetchall()

        assert "user_id" in columns
        assert all(row["user_id"] == 1 for row in rows)


def test_each_user_lists_only_own_api_channels():
    with tempfile.TemporaryDirectory() as tmp:
        modules = load_modules(tmp)
        database = modules["database"]
        config_controller = modules["config_controller"]
        schemas = modules["schemas"]
        user_two = user(2)
        user_three = user(3)
        insert_user(database, 2, "user-two@example.com")
        insert_user(database, 3, "user-three@example.com")

        create_channel(config_controller, schemas, user_two, "user-two")
        create_channel(config_controller, schemas, user_three, "user-three")

        user_two_items = config_controller.list_api_keys(user_two)["items"]
        user_three_items = config_controller.list_api_keys(user_three)["items"]

        assert {item["name"] for item in user_two_items} == {"user-two"}
        assert {item["name"] for item in user_three_items} == {"user-three"}
        assert all(item["user_id"] == 2 for item in user_two_items)
        assert all(item["user_id"] == 3 for item in user_three_items)


def test_api_channels_are_paginated():
    with tempfile.TemporaryDirectory() as tmp:
        modules = load_modules(tmp)
        database = modules["database"]
        config_controller = modules["config_controller"]
        schemas = modules["schemas"]
        owner = user(2)
        insert_user(database, 2, "owner@example.com")

        for index in range(5):
            create_channel(config_controller, schemas, owner, f"channel-{index}", active=False)

        page = config_controller.list_api_keys(page=2, page_size=2, user=owner)

        assert page["total"] == 5
        assert page["page"] == 2
        assert page["page_size"] == 2
        assert len(page["items"]) == 2


def test_api_channels_can_be_searched_by_name_url_and_models():
    with tempfile.TemporaryDirectory() as tmp:
        modules = load_modules(tmp)
        database = modules["database"]
        config_controller = modules["config_controller"]
        schemas = modules["schemas"]
        owner = user(2)
        insert_user(database, 2, "owner@example.com")

        create_channel(config_controller, schemas, owner, "主力通道", active=False)
        target = config_controller.create_api_key(
            schemas.ApiChannelCreate(
                name="海外备用",
                base_url="https://search.example.com",
                api_key="secret",
                model="image-search-model",
                text_model="copy-search-model",
                max_batch_size=3,
                is_active=False,
            ),
            owner,
        )["item"]

        by_name = config_controller.list_api_keys(keyword="备用", user=owner)
        by_url = config_controller.list_api_keys(keyword="search.example", user=owner)
        by_model = config_controller.list_api_keys(keyword="copy-search", user=owner)

        assert [item["id"] for item in by_name["items"]] == [target["id"]]
        assert [item["id"] for item in by_url["items"]] == [target["id"]]
        assert [item["id"] for item in by_model["items"]] == [target["id"]]
        assert by_name["total"] == 1


def test_user_cannot_update_or_delete_other_users_channel():
    with tempfile.TemporaryDirectory() as tmp:
        modules = load_modules(tmp)
        database = modules["database"]
        config_controller = modules["config_controller"]
        schemas = modules["schemas"]
        owner = user(2)
        other = user(3)
        insert_user(database, 2, "owner@example.com")
        insert_user(database, 3, "other@example.com")
        channel = create_channel(config_controller, schemas, owner, "owner-channel")

        assert_status(
            404,
            lambda: config_controller.update_api_key(
                channel["id"],
                schemas.ApiChannelUpdate(name="stolen"),
                other,
            ),
        )
        assert_status(404, lambda: config_controller.delete_api_key(channel["id"], other))

        items = config_controller.list_api_keys(owner)["items"]
        assert items[0]["name"] == "owner-channel"


def test_task_channel_resolution_rejects_other_users_channel():
    with tempfile.TemporaryDirectory() as tmp:
        modules = load_modules(tmp)
        database = modules["database"]
        config_controller = modules["config_controller"]
        schemas = modules["schemas"]
        task_service = modules["task_service"]
        owner = user(2)
        other = user(3)
        insert_user(database, 2, "owner@example.com")
        insert_user(database, 3, "other@example.com")
        channel = create_channel(config_controller, schemas, owner, "owner-channel")

        resolved = task_service.ensure_channel(channel["id"], owner)
        assert resolved["id"] == channel["id"]

        assert_status(400, lambda: task_service.ensure_channel(channel["id"], other))


def test_active_channel_is_per_user():
    with tempfile.TemporaryDirectory() as tmp:
        modules = load_modules(tmp)
        database = modules["database"]
        config_controller = modules["config_controller"]
        schemas = modules["schemas"]
        user_two = user(2)
        user_three = user(3)
        insert_user(database, 2, "user-two@example.com")
        insert_user(database, 3, "user-three@example.com")

        create_channel(config_controller, schemas, user_two, "user-two", active=True)
        create_channel(config_controller, schemas, user_three, "user-three", active=True)

        config_two = config_controller.get_config(user_two)
        config_three = config_controller.get_config(user_three)

        assert config_two["active_channel"]["name"] == "user-two"
        assert config_three["active_channel"]["name"] == "user-three"
