import asyncio
import importlib
import os
import sqlite3
import sys
import tempfile
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

from fastapi import HTTPException, UploadFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def load_app_modules(tmp_path):
    os.environ["APP_DATA_DIR"] = str(tmp_path)
    for name in list(sys.modules):
        if name == "app" or name.startswith("app."):
            del sys.modules[name]
    database = importlib.import_module("app.database")
    database.init_db()
    return {
        "database": database,
        "prompt_service": importlib.import_module("app.services.prompt_service"),
        "schemas": importlib.import_module("app.schemas"),
        "config_controller": importlib.import_module("app.controllers.config_controller"),
        "title_controller": importlib.import_module("app.controllers.title_controller"),
        "task_service": importlib.import_module("app.services.task_service"),
    }


def image_upload(name="image.png"):
    return UploadFile(filename=name, file=BytesIO(b"fake image data"), headers={"content-type": "image/png"})


def create_user_and_channel(database, email="user@example.com"):
    now = database.now_iso()
    with database.connect() as conn:
        user_id = conn.execute(
            """
            INSERT INTO users (email, password_hash, role, is_active, can_view_all, created_at, updated_at)
            VALUES (?, ?, 'user', 1, 0, ?, ?)
            """,
            (email, database.hash_password("123456"), now, now),
        ).lastrowid
        channel_id = conn.execute(
            """
            INSERT INTO api_channels
                (user_id, name, base_url, api_key_encrypted, model, text_model, max_batch_size, is_active, created_at, updated_at)
            VALUES (?, '测试通道', 'https://example.com', ?, 'img-model', 'txt-model', 5, 1, ?, ?)
            """,
            (user_id, database.encrypt_value("secret"), now, now),
        ).lastrowid
    return user_id, channel_id


def test_template_tables_have_type_and_description_fields():
    with tempfile.TemporaryDirectory() as tmp:
        modules = load_app_modules(tmp)
        database = modules["database"]

        with database.connect() as conn:
            style_columns = {row["name"] for row in conn.execute("PRAGMA table_info(style_templates)").fetchall()}
            title_columns = {row["name"] for row in conn.execute("PRAGMA table_info(title_templates)").fetchall()}
            assert {"description", "template_type"}.issubset(style_columns)
            assert {"description", "template_type"}.issubset(title_columns)
            assert conn.execute(
                "SELECT COUNT(*) AS total FROM style_templates WHERE template_type != 'image'"
            ).fetchone()["total"] == 0
            assert conn.execute(
                "SELECT COUNT(*) AS total FROM title_templates WHERE template_type != 'title'"
            ).fetchone()["total"] == 0


def test_template_responses_are_filtered_by_database_type_and_include_description():
    with tempfile.TemporaryDirectory() as tmp:
        modules = load_app_modules(tmp)
        database = modules["database"]
        title_controller = modules["title_controller"]
        now = database.now_iso()

        with database.connect() as conn:
            conn.execute(
                """
                INSERT INTO style_templates
                    (key, name, description, prompt, is_system, is_active, created_at, updated_at, template_type)
                VALUES ('bad_title_in_style', '错误标题模板', '不应出现在图片模板', 'p', 0, 1, ?, ?, 'title')
                """,
                (now, now),
            )
            conn.execute(
                """
                INSERT INTO title_templates
                    (key, user_id, name, description, prompt, is_system, is_active, created_at, updated_at, template_type)
                VALUES ('bad_image_in_title', NULL, '错误图片模板', '不应出现在标题模板', 'p', 1, 1, ?, ?, 'image')
                """,
                (now, now),
            )

        style_items = database.list_style_templates(user_id=1, active_only=False)
        assert all(item["template_type"] == "image" for item in style_items)
        assert "bad_title_in_style" not in {item["key"] for item in style_items}

        title_items = title_controller.list_templates({"id": 1, "role": "admin"})["items"]
        assert all(item["template_type"] == "title" for item in title_items)
        assert "bad_image_in_title" not in {item["key"] for item in title_items}
        assert all("description" in item for item in title_items)


def test_title_template_crud_supports_description():
    with tempfile.TemporaryDirectory() as tmp:
        modules = load_app_modules(tmp)
        title_controller = modules["title_controller"]
        schemas = modules["schemas"]
        user = {"id": 1, "role": "admin"}

        created = title_controller.create_template(
            schemas.TitleTemplateCreate(name="平台标题", description="适合平台货架", prompt="按模板生成标题"),
            user,
        )["item"]
        assert created["description"] == "适合平台货架"
        assert created["template_type"] == "title"

        updated = title_controller.update_template(
            created["key"],
            schemas.TitleTemplateUpdate(description="更新后的说明", prompt="新的模板提示词"),
            user,
        )["item"]
        assert updated["description"] == "更新后的说明"
        assert updated["prompt"] == "新的模板提示词"


def test_new_user_starts_with_empty_image_templates():
    with tempfile.TemporaryDirectory() as tmp:
        modules = load_app_modules(tmp)
        database = modules["database"]
        config_controller = modules["config_controller"]
        now = database.now_iso()

        with database.connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO users (email, password_hash, role, is_active, can_view_all, created_at, updated_at)
                VALUES ('user-a@example.com', ?, 'user', 1, 0, ?, ?)
                """,
                (database.hash_password("123456"), now, now),
            )
            user_id = cursor.lastrowid

        items = config_controller.list_templates({"id": user_id, "role": "user"})["items"]
        assert items == []


def test_image_templates_are_private_per_user():
    with tempfile.TemporaryDirectory() as tmp:
        modules = load_app_modules(tmp)
        database = modules["database"]
        config_controller = modules["config_controller"]
        schemas = modules["schemas"]
        now = database.now_iso()

        with database.connect() as conn:
            user_a = conn.execute(
                """
                INSERT INTO users (email, password_hash, role, is_active, can_view_all, created_at, updated_at)
                VALUES ('user-a@example.com', ?, 'user', 1, 0, ?, ?)
                """,
                (database.hash_password("123456"), now, now),
            ).lastrowid
            user_b = conn.execute(
                """
                INSERT INTO users (email, password_hash, role, is_active, can_view_all, created_at, updated_at)
                VALUES ('user-b@example.com', ?, 'user', 1, 0, ?, ?)
                """,
                (database.hash_password("123456"), now, now),
            ).lastrowid

        item_a = config_controller.create_template(
            schemas.StyleTemplateCreate(name="用户 A 模板", description="A", prompt="A prompt"),
            {"id": user_a, "role": "user"},
        )["item"]
        item_b = config_controller.create_template(
            schemas.StyleTemplateCreate(name="用户 B 模板", description="B", prompt="B prompt"),
            {"id": user_b, "role": "user"},
        )["item"]

        items_a = config_controller.list_templates({"id": user_a, "role": "user"})["items"]
        items_b = config_controller.list_templates({"id": user_b, "role": "user"})["items"]

        assert {item["key"] for item in items_a} == {item_a["key"]}
        assert {item["key"] for item in items_b} == {item_b["key"]}
        assert item_a["user_id"] == user_a
        assert item_b["user_id"] == user_b


def test_image_template_list_is_paginated():
    with tempfile.TemporaryDirectory() as tmp:
        modules = load_app_modules(tmp)
        database = modules["database"]
        config_controller = modules["config_controller"]
        schemas = modules["schemas"]
        user_id, _ = create_user_and_channel(database)

        for index in range(5):
            config_controller.create_template(
                schemas.StyleTemplateCreate(name=f"模板 {index}", description="", prompt=f"prompt {index}"),
                {"id": user_id, "role": "user"},
            )

        page = config_controller.list_templates(page=2, page_size=2, user={"id": user_id, "role": "user"})

        assert page["total"] == 5
        assert page["page"] == 2
        assert page["page_size"] == 2
        assert len(page["items"]) == 2


def test_image_template_list_can_be_searched():
    with tempfile.TemporaryDirectory() as tmp:
        modules = load_app_modules(tmp)
        database = modules["database"]
        config_controller = modules["config_controller"]
        schemas = modules["schemas"]
        user_id, _ = create_user_and_channel(database)

        config_controller.create_template(
            schemas.StyleTemplateCreate(name="基础白底", description="普通商品图", prompt="clean product"),
            {"id": user_id, "role": "user"},
        )
        target = config_controller.create_template(
            schemas.StyleTemplateCreate(name="高级生活感", description="自然光场景", prompt="soft lifestyle light"),
            {"id": user_id, "role": "user"},
        )["item"]

        by_name = config_controller.list_templates(keyword="生活感", user={"id": user_id, "role": "user"})
        by_description = config_controller.list_templates(keyword="自然光", user={"id": user_id, "role": "user"})
        by_prompt = config_controller.list_templates(keyword="lifestyle", user={"id": user_id, "role": "user"})

        assert [item["key"] for item in by_name["items"]] == [target["key"]]
        assert [item["key"] for item in by_description["items"]] == [target["key"]]
        assert [item["key"] for item in by_prompt["items"]] == [target["key"]]
        assert by_name["total"] == 1


def test_title_template_list_is_paginated():
    with tempfile.TemporaryDirectory() as tmp:
        modules = load_app_modules(tmp)
        title_controller = modules["title_controller"]
        schemas = modules["schemas"]
        user = {"id": 1, "role": "admin"}

        for index in range(5):
            title_controller.create_template(
                schemas.TitleTemplateCreate(name=f"标题模板 {index}", description="", prompt=f"prompt {index}"),
                user,
            )

        page = title_controller.list_templates(page=2, page_size=3, user=user)

        assert page["total"] >= 5
        assert page["page"] == 2
        assert page["page_size"] == 3
        assert len(page["items"]) == 3


def test_title_template_list_can_be_searched():
    with tempfile.TemporaryDirectory() as tmp:
        modules = load_app_modules(tmp)
        title_controller = modules["title_controller"]
        schemas = modules["schemas"]
        user = {"id": 1, "role": "admin"}

        title_controller.create_template(
            schemas.TitleTemplateCreate(name="普通标题", description="常规", prompt="normal title"),
            user,
        )
        target = title_controller.create_template(
            schemas.TitleTemplateCreate(name="平台爆款标题", description="适合广告投放", prompt="conversion keyword title"),
            user,
        )["item"]

        by_name = title_controller.list_templates(keyword="爆款", user=user)
        by_description = title_controller.list_templates(keyword="广告", user=user)
        by_prompt = title_controller.list_templates(keyword="conversion", user=user)

        assert [item["key"] for item in by_name["items"]] == [target["key"]]
        assert [item["key"] for item in by_description["items"]] == [target["key"]]
        assert [item["key"] for item in by_prompt["items"]] == [target["key"]]
        assert by_name["total"] == 1


def test_image_template_mutations_are_limited_to_owner():
    with tempfile.TemporaryDirectory() as tmp:
        modules = load_app_modules(tmp)
        database = modules["database"]
        config_controller = modules["config_controller"]
        schemas = modules["schemas"]
        now = database.now_iso()

        with database.connect() as conn:
            user_a = conn.execute(
                """
                INSERT INTO users (email, password_hash, role, is_active, can_view_all, created_at, updated_at)
                VALUES ('user-a@example.com', ?, 'user', 1, 0, ?, ?)
                """,
                (database.hash_password("123456"), now, now),
            ).lastrowid
            user_b = conn.execute(
                """
                INSERT INTO users (email, password_hash, role, is_active, can_view_all, created_at, updated_at)
                VALUES ('user-b@example.com', ?, 'user', 1, 0, ?, ?)
                """,
                (database.hash_password("123456"), now, now),
            ).lastrowid

        template = config_controller.create_template(
            schemas.StyleTemplateCreate(name="用户 A 模板", description="A", prompt="A prompt"),
            {"id": user_a, "role": "user"},
        )["item"]

        try:
            config_controller.update_template(
                template["key"],
                schemas.StyleTemplateUpdate(name="被修改"),
                {"id": user_b, "role": "user"},
            )
        except HTTPException as exc:
            assert exc.status_code == 404
        else:
            raise AssertionError("other user should not update private image template")

        try:
            config_controller.delete_template(template["key"], {"id": user_b, "role": "user"})
        except HTTPException as exc:
            assert exc.status_code == 404
        else:
            raise AssertionError("other user should not delete private image template")

        owner_items = config_controller.list_templates({"id": user_a, "role": "user"})["items"]
        assert owner_items[0]["name"] == "用户 A 模板"


def test_image_generation_cannot_use_another_users_template_key():
    with tempfile.TemporaryDirectory() as tmp:
        modules = load_app_modules(tmp)
        database = modules["database"]
        config_controller = modules["config_controller"]
        schemas = modules["schemas"]
        task_service = modules["task_service"]
        now = database.now_iso()

        with database.connect() as conn:
            user_a = conn.execute(
                """
                INSERT INTO users (email, password_hash, role, is_active, can_view_all, created_at, updated_at)
                VALUES ('user-a@example.com', ?, 'user', 1, 0, ?, ?)
                """,
                (database.hash_password("123456"), now, now),
            ).lastrowid
            user_b = conn.execute(
                """
                INSERT INTO users (email, password_hash, role, is_active, can_view_all, created_at, updated_at)
                VALUES ('user-b@example.com', ?, 'user', 1, 0, ?, ?)
                """,
                (database.hash_password("123456"), now, now),
            ).lastrowid

        template = config_controller.create_template(
            schemas.StyleTemplateCreate(name="用户 A 模板", description="A", prompt="A prompt"),
            {"id": user_a, "role": "user"},
        )["item"]

        try:
            asyncio.run(
                task_service.create_image_task(
                    user={"id": user_b, "role": "user"},
                    product_images=[],
                    task_name="",
                    template_key=template["key"],
                    count=1,
                    quality="auto",
                    custom_prompt="",
                    channel_id=None,
                    model="",
                    aspect_ratio="1:1",
                    resolution="1024",
                )
            )
        except HTTPException as exc:
            assert exc.status_code == 400
            assert exc.detail == "请选择有效模板。"
        else:
            raise AssertionError("other user should not generate with private image template")


def test_batch_image_task_uses_selected_image_template():
    with tempfile.TemporaryDirectory() as tmp:
        modules = load_app_modules(tmp)
        database = modules["database"]
        config_controller = modules["config_controller"]
        schemas = modules["schemas"]
        task_service = modules["task_service"]
        user_id, channel_id = create_user_and_channel(database)

        template = config_controller.create_template(
            schemas.StyleTemplateCreate(name="商品主图模板", description="主图", prompt="模板提示词"),
            {"id": user_id, "role": "user"},
        )["item"]

        with patch("app.services.task_service.start_task"):
            task_service_result = asyncio.run(
                task_service.create_batch_task(
                    user={"id": user_id, "role": "user"},
                    images=[image_upload()],
                    task_name="",
                    mode="optimize",
                    target_language="中文",
                    custom_prompt="用户补充要求",
                    template_key=template["key"],
                    quality="auto",
                    channel_id=channel_id,
                    model="img-model",
                    aspect_ratio="1:1",
                    resolution="1024",
                )
            )

        with database.connect() as conn:
            task = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_service_result["id"],)).fetchone()
            generation = conn.execute(
                "SELECT * FROM generations WHERE task_id = ?",
                (task_service_result["id"],),
            ).fetchone()

        assert task["template_key"] == template["key"]
        assert task["template_name"] == "商品主图模板"
        assert task["prompt"] == "模板提示词\n\n用户补充要求"
        assert generation["template_key"] == template["key"]
        assert generation["template_name"] == "商品主图模板"
        assert generation["prompt"] == "模板提示词\n\n用户补充要求"


def test_batch_image_translate_prompt_keeps_mode_prompt_with_template():
    with tempfile.TemporaryDirectory() as tmp:
        modules = load_app_modules(tmp)
        database = modules["database"]
        config_controller = modules["config_controller"]
        schemas = modules["schemas"]
        task_service = modules["task_service"]
        user_id, channel_id = create_user_and_channel(database)

        template = config_controller.create_template(
            schemas.StyleTemplateCreate(name="翻译模板", description="翻译", prompt="模板提示词"),
            {"id": user_id, "role": "user"},
        )["item"]

        with patch("app.services.task_service.start_task"):
            result = asyncio.run(
                task_service.create_batch_task(
                    user={"id": user_id, "role": "user"},
                    images=[image_upload("translate.png")],
                    task_name="",
                    mode="translate",
                    target_language="英文",
                    custom_prompt="用户补充要求",
                    template_key=template["key"],
                    quality="auto",
                    channel_id=channel_id,
                    model="img-model",
                    aspect_ratio="1:1",
                    resolution="1024",
                )
            )

        with database.connect() as conn:
            task = conn.execute("SELECT * FROM tasks WHERE id = ?", (result["id"],)).fetchone()

        assert task["template_key"] == template["key"]
        assert "模板提示词" in task["prompt"]
        assert "翻译为英文" in task["prompt"]
        assert "用户补充要求" in task["prompt"]


def test_batch_image_cannot_use_another_users_template_key():
    with tempfile.TemporaryDirectory() as tmp:
        modules = load_app_modules(tmp)
        database = modules["database"]
        config_controller = modules["config_controller"]
        schemas = modules["schemas"]
        task_service = modules["task_service"]
        user_a, _ = create_user_and_channel(database, "user-a@example.com")
        user_b, channel_b = create_user_and_channel(database, "user-b@example.com")

        template = config_controller.create_template(
            schemas.StyleTemplateCreate(name="用户 A 模板", description="A", prompt="A prompt"),
            {"id": user_a, "role": "user"},
        )["item"]

        try:
            asyncio.run(
                task_service.create_batch_task(
                    user={"id": user_b, "role": "user"},
                    images=[image_upload()],
                    task_name="",
                    mode="optimize",
                    target_language="中文",
                    custom_prompt="用户补充要求",
                    template_key=template["key"],
                    quality="auto",
                    channel_id=channel_b,
                    model="img-model",
                    aspect_ratio="1:1",
                    resolution="1024",
                )
            )
        except HTTPException as exc:
            assert exc.status_code == 400
            assert exc.detail == "请选择有效模板。"
        else:
            raise AssertionError("other user should not batch image with private image template")


def test_batch_image_without_template_keeps_default_batch_name():
    with tempfile.TemporaryDirectory() as tmp:
        modules = load_app_modules(tmp)
        database = modules["database"]
        task_service = modules["task_service"]
        user_id, channel_id = create_user_and_channel(database)

        with patch("app.services.task_service.start_task"):
            result = asyncio.run(
                task_service.create_batch_task(
                    user={"id": user_id, "role": "user"},
                    images=[image_upload()],
                    task_name="",
                    mode="optimize",
                    target_language="中文",
                    custom_prompt="用户补充要求",
                    template_key="",
                    quality="auto",
                    channel_id=channel_id,
                    model="img-model",
                    aspect_ratio="1:1",
                    resolution="1024",
                )
            )

        with database.connect() as conn:
            task = conn.execute("SELECT * FROM tasks WHERE id = ?", (result["id"],)).fetchone()
            generation = conn.execute("SELECT * FROM generations WHERE task_id = ?", (result["id"],)).fetchone()

        assert task["template_key"] == "none"
        assert task["template_name"] == "批量图片优化"
        assert generation["template_key"] == "none"
        assert generation["template_name"] == "批量图片优化"
        assert task["prompt"] == "用户补充要求"


def test_image_generation_prompt_uses_only_template_and_custom_input():
    with tempfile.TemporaryDirectory() as tmp:
        modules = load_app_modules(tmp)
        prompt_service = modules["prompt_service"]

        prompt = prompt_service.build_generation_prompt("模板提示词", "用户补充内容", "1:1", "1024x1024")
        assert prompt == "模板提示词\n\n用户补充内容"
        assert "最高优先级规则" not in prompt
        assert "输出要求" not in prompt

        try:
            prompt_service.build_generation_prompt("", "", "1:1", "1024x1024")
        except HTTPException as exc:
            assert exc.status_code == 400
        else:
            raise AssertionError("empty image prompt should fail")


def test_title_message_system_prompt_comes_only_from_selected_template():
    with tempfile.TemporaryDirectory() as tmp:
        modules = load_app_modules(tmp)
        database = modules["database"]
        title_controller = modules["title_controller"]
        schemas = modules["schemas"]
        captured = {}
        user = {"id": 1, "role": "admin"}
        now = database.now_iso()

        with database.connect() as conn:
            conn.execute(
                """
                INSERT INTO api_channels
                    (name, base_url, api_key_encrypted, model, text_model, max_batch_size, is_active, created_at, updated_at)
                VALUES ('测试通道', 'https://example.com', ?, 'img', 'txt', 5, 1, ?, ?)
                """,
                (database.encrypt_value("secret"), now, now),
            )
            conn.execute(
                """
                INSERT INTO title_conversations (id, user_id, title, channel_id, created_at, updated_at)
                VALUES ('conv1', 1, '标题', NULL, ?, ?)
                """,
                (now, now),
            )
            conn.execute(
                """
                INSERT INTO title_templates
                    (key, user_id, name, description, prompt, is_system, is_active, created_at, updated_at, template_type)
                VALUES ('title_only', NULL, '标题模板', '说明', '只使用这个标题模板', 1, 1, ?, ?, 'title')
                """,
                (now, now),
            )

        async def fake_stream(channel, messages, model, thinking_mode):
            captured["messages"] = messages
            yield "完成", ""

        payload = schemas.TitleMessageCreate(
            content="用户输入内容",
            template_key="title_only",
            channel_id=1,
            text_model="txt",
        )

        with patch("app.controllers.title_controller.stream_chat_completion", fake_stream):
            response = asyncio.run(title_controller.create_message("conv1", payload, user))
            async def consume():
                async for _ in response.body_iterator:
                    pass
            asyncio.run(consume())

        assert captured["messages"][0] == {"role": "system", "content": "只使用这个标题模板"}
        assert "电商产品标题与文案助手" not in captured["messages"][0]["content"]

        captured.clear()
        payload_without_template = schemas.TitleMessageCreate(
            content="用户输入内容",
            channel_id=1,
            text_model="txt",
        )
        with patch("app.controllers.title_controller.stream_chat_completion", fake_stream):
            response = asyncio.run(title_controller.create_message("conv1", payload_without_template, user))
            async def consume_without_template():
                async for _ in response.body_iterator:
                    pass
            asyncio.run(consume_without_template())

        assert captured["messages"][0]["role"] == "user"
        assert captured["messages"][0]["content"] == "用户输入内容"


def test_title_request_uses_only_user_entered_text():
    with tempfile.TemporaryDirectory() as tmp:
        modules = load_app_modules(tmp)
        title_controller = modules["title_controller"]
        schemas = modules["schemas"]

        payload = schemas.TitleMessageCreate(
            product_name="商品名称输入",
            keywords="关键词输入",
            content="补充输入",
            custom_template="自定义格式输入",
        )
        content = title_controller.build_title_request(payload)

        assert content == "商品名称输入\n关键词输入\n补充输入\n自定义格式输入"
        assert "请根据以下商品信息" not in content
        assert "商品名称：" not in content
        assert "补充要求：" not in content


if __name__ == "__main__":
    test_template_tables_have_type_and_description_fields()
    test_template_responses_are_filtered_by_database_type_and_include_description()
    test_title_template_crud_supports_description()
    test_image_generation_prompt_uses_only_template_and_custom_input()
    test_title_message_system_prompt_comes_only_from_selected_template()
    test_title_request_uses_only_user_entered_text()
