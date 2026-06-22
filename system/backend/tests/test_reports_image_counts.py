import importlib
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def load_modules(tmp_path):
    os.environ["APP_DATA_DIR"] = str(tmp_path)
    for name in list(sys.modules):
        if name == "app" or name.startswith("app."):
            del sys.modules[name]
    database = importlib.import_module("app.database")
    database.init_db()
    return database, importlib.import_module("app.controllers.admin_controller")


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


def insert_task_with_images(database, task_id, user_id, day, image_count):
    with database.connect() as conn:
        conn.execute(
            """
            INSERT INTO tasks
                (id, user_id, task_type, task_name, template_key, template_name, prompt,
                 requested_count, channel_id, total_items, total_images, completed_images, failed_items,
                 status, quality, aspect_ratio, resolution, output_size, model, error_message,
                 stop_requested, retry_of, created_at, started_at, completed_at, updated_at)
            VALUES (?, ?, 'image', ?, 'none', '无模板优化', 'p', ?, NULL, 1, ?, ?, 0,
                    'completed', 'auto', '1:1', '1024', '1024x1024', 'm', NULL,
                    0, NULL, ?, ?, ?, ?)
            """,
            (task_id, user_id, task_id, image_count, image_count, image_count, day, day, day, day),
        )
        generation_id = f"generation-{task_id}"
        conn.execute(
            """
            INSERT INTO generations
                (id, task_id, user_id, product_original_name, product_path, template_key, template_name,
                 prompt, requested_count, status, error_message, channel_id, sort_order, created_at,
                 completed_at, quality, task_type, aspect_ratio, resolution, output_size, model)
            VALUES (?, ?, ?, 'input.png', '/tmp/input.png', 'none', '无模板优化',
                    'p', ?, 'completed', NULL, NULL, 0, ?, ?,
                    'auto', 'image', '1:1', '1024', '1024x1024', 'm')
            """,
            (generation_id, task_id, user_id, image_count, day, day),
        )
        for index in range(image_count):
            conn.execute(
                """
                INSERT INTO generated_images
                    (id, generation_id, filename, storage_path, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (f"image-{task_id}-{index}", generation_id, f"{index}.png", f"/tmp/{index}.png", day),
            )


def test_reports_count_generated_images_by_day_and_user():
    with tempfile.TemporaryDirectory() as tmp:
        database, admin_controller = load_modules(tmp)
        insert_user(database, 2, "user-two@example.com")
        insert_user(database, 3, "user-three@example.com")
        insert_task_with_images(database, "task-a", 2, "2026-06-06T10:00:00+00:00", 2)
        insert_task_with_images(database, "task-b", 2, "2026-06-07T10:00:00+00:00", 1)
        insert_task_with_images(database, "task-c", 3, "2026-06-07T11:00:00+00:00", 3)

        data = admin_controller.reports(days=365, user={"id": 1, "role": "admin", "can_view_all": 1})

        image_trend = {item["day"]: item["images"] for item in data["image_trend"]}
        user_images = {item["email"]: item["images"] for item in data["user_image_rank"]}

        assert data["summary"]["generated_images"] == 6
        assert image_trend["2026-06-06"] == 2
        assert image_trend["2026-06-07"] == 4
        assert user_images["user-two@example.com"] == 3
        assert user_images["user-three@example.com"] == 3
