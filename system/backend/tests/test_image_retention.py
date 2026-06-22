import importlib
import os
import sys
import tempfile
import unittest
from io import BytesIO
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zipfile import ZipFile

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
    image_controller = importlib.import_module("app.controllers.image_controller")
    database.init_db()
    storage.ensure_storage()
    return database, storage, image_controller, importlib.import_module("app.services.image_retention")


def write_png(path, color=(40, 120, 220)):
    from PIL import Image

    image = Image.new("RGB", (900, 700), color=color)
    image.save(path, format="PNG")


class ImageRetentionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.tmp.name)
        self.database, self.storage, self.image_controller, self.image_retention = load_modules(self.tmp_path)
        self.user = {"id": 1, "role": "admin", "can_view_all": 1}

    def tearDown(self):
        self.tmp.cleanup()

    def insert_image(self, image_id="image-1", created_at="2026-06-01T00:00:00+00:00"):
        input_path = self.storage.UPLOAD_DIR / f"{image_id}-input.png"
        write_png(input_path, color=(220, 60, 60))
        output_path = self.storage.OUTPUT_DIR / f"{image_id}.png"
        write_png(output_path)
        thumbnail_path = self.storage.ensure_thumbnail(output_path)
        with self.database.connect() as conn:
            conn.execute(
                """
                INSERT INTO tasks
                    (id, user_id, task_type, task_name, template_key, template_name, prompt, requested_count,
                     channel_id, total_items, total_images, completed_images, failed_items, status, quality,
                     aspect_ratio, resolution, output_size, model, error_message, stop_requested, retry_of,
                     created_at, started_at, completed_at, updated_at)
                VALUES ('task-1', 1, 'image', '任务', 'none', '无模板优化', 'p', 1, NULL, 1, 1, 1, 0,
                        'completed', 'auto', '1:1', '1024', '1024x1024', 'm', NULL, 0, NULL, ?, ?, ?, ?)
                """,
                (created_at, created_at, created_at, created_at),
            )
            conn.execute(
                """
                INSERT INTO generations
                    (id, task_id, user_id, product_original_name, product_path, template_key, template_name,
                     prompt, requested_count, status, error_message, channel_id, sort_order, created_at,
                     completed_at, quality, task_type, aspect_ratio, resolution, output_size, model)
                VALUES ('generation-1', 'task-1', 1, 'input.png', ?, 'none', '无模板优化', 'p', 1,
                        'completed', NULL, NULL, 0, ?, ?, 'auto', 'image', '1:1', '1024', '1024x1024', 'm')
                """,
                (str(input_path), created_at, created_at),
            )
            conn.execute(
                "UPDATE generations SET input_paths = ? WHERE id = 'generation-1'",
                (self.database.dump_path_list([input_path]),),
            )
            conn.execute(
                """
                INSERT INTO generated_images (id, generation_id, filename, storage_path, created_at)
                VALUES (?, 'generation-1', ?, ?, ?)
                """,
                (image_id, f"{image_id}.png", str(output_path), created_at),
            )
        return output_path, thumbnail_path

    def test_comparison_download_joins_input_and_generated_image(self):
        self.insert_image()

        response = self.image_controller.download_comparison_image("image-1", input_indexes="0", user=self.user)

        self.assertEqual(response.media_type, "image/png")
        chunks = []
        async def collect():
            async for chunk in response.body_iterator:
                chunks.append(chunk)

        import asyncio
        asyncio.run(collect())
        from PIL import Image

        with Image.open(BytesIO(b"".join(chunks))) as image:
            self.assertGreater(image.width, image.height)
            self.assertEqual(image.mode, "RGB")
            self.assertNotEqual(image.getpixel((image.width // 4, image.height // 2)), (248, 250, 252))

    def test_comparison_download_accepts_multiple_inputs_and_thumbnail_output(self):
        output_path, thumbnail_path = self.insert_image()
        second_input = self.storage.UPLOAD_DIR / "second-input.png"
        write_png(second_input, color=(60, 220, 80))
        with self.database.connect() as conn:
            conn.execute(
                "UPDATE generations SET input_paths = ? WHERE id = 'generation-1'",
                (self.database.dump_path_list([self.storage.UPLOAD_DIR / "image-1-input.png", second_input]),),
            )
        output_path.unlink()

        response = self.image_controller.download_comparison_image("image-1", input_indexes="0,1", user=self.user)

        self.assertTrue(thumbnail_path.exists())
        chunks = []
        async def collect():
            async for chunk in response.body_iterator:
                chunks.append(chunk)

        import asyncio
        asyncio.run(collect())
        from PIL import Image

        with Image.open(BytesIO(b"".join(chunks))) as image:
            self.assertGreater(image.width, image.height)
            self.assertEqual(image.mode, "RGB")

    def test_preview_and_download_fall_back_to_thumbnail_when_original_is_missing(self):
        output_path, thumbnail_path = self.insert_image()
        output_path.unlink()

        preview = self.image_controller.preview_image("image-1", self.user)
        download = self.image_controller.download_image("image-1", self.user)

        self.assertEqual(str(preview.path), str(thumbnail_path))
        self.assertEqual(str(download.path), str(thumbnail_path))

    def test_batch_download_uses_thumbnail_for_missing_originals(self):
        output_path, thumbnail_path = self.insert_image()
        output_path.unlink()

        response = self.image_controller.download_task_images("task-1", user=self.user)
        chunks = []
        async def collect():
            async for chunk in response.body_iterator:
                chunks.append(chunk)

        import asyncio
        asyncio.run(collect())
        archive_path = self.tmp_path / "images.zip"
        archive_path.write_bytes(b"".join(chunks))

        with ZipFile(archive_path) as zip_file:
            names = zip_file.namelist()

        self.assertEqual(len(names), 1)
        self.assertTrue(names[0].endswith(thumbnail_path.name))

    def test_cleanup_removes_old_originals_then_old_thumbnails(self):
        old_time = (datetime.now(timezone.utc) - timedelta(days=8)).isoformat()
        output_path, thumbnail_path = self.insert_image(created_at=old_time)

        self.image_retention.cleanup_expired_images(now=datetime.now(timezone.utc))

        self.assertFalse(output_path.exists())
        self.assertFalse(thumbnail_path.exists())

    def test_missing_original_and_thumbnail_returns_not_found(self):
        output_path, thumbnail_path = self.insert_image()
        output_path.unlink()
        thumbnail_path.unlink()

        with self.assertRaises(HTTPException) as raised:
            self.image_controller.preview_image("image-1", self.user)

        self.assertEqual(raised.exception.status_code, 404)


if __name__ == "__main__":
    unittest.main()
