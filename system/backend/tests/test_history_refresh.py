import importlib
import os
import sys
import tempfile
import unittest
from pathlib import Path

from fastapi import HTTPException

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def load_modules(tmp_path):
    os.environ["APP_DATA_DIR"] = str(tmp_path / "data")
    for name in list(sys.modules):
        if name == "app" or name.startswith("app."):
            del sys.modules[name]
    database = importlib.import_module("app.database")
    storage = importlib.import_module("app.storage")
    serializers = importlib.import_module("app.services.serializers")
    image_controller = importlib.import_module("app.controllers.image_controller")
    database.init_db()
    storage.ensure_storage()
    return database, storage, serializers, image_controller


def write_png(path):
    from PIL import Image

    image = Image.new("RGB", (1600, 1200), color=(220, 40, 40))
    image.save(path, format="PNG")


class HistoryRefreshTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.tmp.name)
        self.database, self.storage, self.serializers, self.image_controller = load_modules(self.tmp_path)
        self.user = {"id": 1, "role": "admin", "can_view_all": 1}

    def tearDown(self):
        self.tmp.cleanup()

    def insert_task_with_image(self, task_id="task-1", image_id="image-1", image_time=None):
        now = self.database.now_iso()
        image_time = image_time or now
        output_path = self.storage.OUTPUT_DIR / f"{image_id}.png"
        write_png(output_path)
        with self.database.connect() as conn:
            conn.execute(
                """
                INSERT INTO tasks
                    (id, user_id, task_type, task_name, template_key, template_name, prompt, requested_count,
                     channel_id, total_items, total_images, completed_images, failed_items, status, quality,
                     aspect_ratio, resolution, output_size, model, error_message, stop_requested, retry_of,
                     created_at, started_at, completed_at, updated_at)
                VALUES (?, 1, 'image', '任务', 'none', '无模板优化', 'p', 1, NULL, 1, 1, 1, 0, 'running',
                        'auto', '1:1', '1024', '1024x1024', 'm', NULL, 0, NULL, ?, ?, NULL, ?)
                """,
                (task_id, now, now, image_time),
            )
            conn.execute(
                """
                INSERT INTO generations
                    (id, task_id, user_id, product_original_name, product_path, template_key, template_name,
                     prompt, requested_count, status, error_message, channel_id, sort_order, created_at,
                     completed_at, quality, task_type, aspect_ratio, resolution, output_size, model)
                VALUES (?, ?, 1, 'input.png', ?, 'none', '无模板优化', 'p', 1, 'completed', NULL, NULL, 0,
                        ?, ?, 'auto', 'image', '1:1', '1024', '1024x1024', 'm')
                """,
                (f"generation-{task_id}", task_id, str(output_path), now, now),
            )
            conn.execute(
                """
                INSERT INTO generated_images
                    (id, generation_id, filename, storage_path, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (image_id, f"generation-{task_id}", f"{image_id}.png", str(output_path), image_time),
            )
        return output_path

    def test_generated_image_response_contains_thumbnail_url(self):
        self.insert_task_with_image()
        with self.database.connect() as conn:
            row = conn.execute("SELECT * FROM generated_images WHERE id = ?", ("image-1",)).fetchone()

        data = self.serializers.generated_image_response(row)

        self.assertEqual(data["preview_url"], "/api/images/image-1")
        self.assertEqual(data["thumbnail_url"], "/api/images/image-1/thumbnail")

    def test_thumbnail_route_creates_small_cached_image(self):
        output_path = self.insert_task_with_image()

        response = self.image_controller.thumbnail_image("image-1", self.user)

        thumbnail_path = self.storage.thumbnail_path_for(output_path)
        self.assertTrue(thumbnail_path.exists())
        self.assertEqual(response.path, str(thumbnail_path))
        self.assertLess(thumbnail_path.stat().st_size, output_path.stat().st_size)

    def test_task_changes_without_new_data_returns_no_images(self):
        cursor = "2026-06-02T10:00:00+00:00"
        self.insert_task_with_image(image_time="2026-06-02T09:59:59+00:00")

        data = self.image_controller.list_task_changes(cursor=cursor, page=1, page_size=12, user=self.user)

        self.assertEqual(data["tasks"], [])
        self.assertEqual(data["new_images"], [])
        self.assertGreaterEqual(data["cursor"], cursor)

    def test_task_changes_returns_only_new_images(self):
        self.insert_task_with_image(image_id="old-image", image_time="2026-06-02T09:59:59+00:00")
        self.insert_task_with_image(task_id="task-2", image_id="new-image", image_time="2026-06-02T10:00:01+00:00")

        data = self.image_controller.list_task_changes(
            cursor="2026-06-02T10:00:00+00:00",
            page=1,
            page_size=12,
            user=self.user,
        )

        image_ids = {item["image"]["id"] for item in data["new_images"]}
        self.assertEqual(image_ids, {"new-image"})
        self.assertEqual(data["new_images"][0]["image"]["thumbnail_url"], "/api/images/new-image/thumbnail")

    def test_thumbnail_route_blocks_other_users(self):
        self.insert_task_with_image()
        other_user = {"id": 2, "role": "user", "can_view_all": 0}

        with self.assertRaises(HTTPException) as raised:
            self.image_controller.thumbnail_image("image-1", other_user)

        self.assertEqual(raised.exception.status_code, 403)


if __name__ == "__main__":
    unittest.main()
