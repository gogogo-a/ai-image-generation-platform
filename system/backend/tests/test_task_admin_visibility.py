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
    image_controller = importlib.import_module("app.controllers.image_controller")
    schemas = importlib.import_module("app.schemas")
    database.init_db()
    storage.ensure_storage()
    return database, storage, image_controller, schemas


def write_png(path):
    from PIL import Image

    image = Image.new("RGB", (64, 64), color=(40, 120, 220))
    image.save(path, format="PNG")


class TaskAdminVisibilityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.tmp.name)
        self.database, self.storage, self.image_controller, self.schemas = load_modules(self.tmp_path)
        self.owner = {"id": 2, "role": "user", "can_view_all": 0}
        self.other_user = {"id": 3, "role": "user", "can_view_all": 0}
        self.admin = {"id": 1, "role": "admin", "can_view_all": 1}
        self._insert_user(2, "owner@example.com", "user")
        self._insert_user(3, "other@example.com", "user")

    def tearDown(self):
        self.tmp.cleanup()

    def _insert_user(self, user_id, email, role):
        now = self.database.now_iso()
        with self.database.connect() as conn:
            conn.execute(
                """
                INSERT INTO users
                    (id, email, password_hash, role, is_active, can_view_all, created_at, updated_at)
                VALUES (?, ?, 'hash', ?, 1, 0, ?, ?)
                """,
                (user_id, email, role, now, now),
            )

    def _insert_task(self, task_id, user_id, admin_visible=0):
        now = self.database.now_iso()
        upload_path = self.storage.UPLOAD_DIR / f"{task_id}-input.png"
        output_path = self.storage.OUTPUT_DIR / f"{task_id}-output.png"
        write_png(upload_path)
        write_png(output_path)
        with self.database.connect() as conn:
            conn.execute(
                """
                INSERT INTO tasks
                    (id, user_id, admin_visible, task_type, task_name, template_key, template_name, prompt,
                     requested_count, channel_id, total_items, total_images, completed_images, failed_items,
                     status, quality, aspect_ratio, resolution, output_size, model, error_message,
                     stop_requested, retry_of, created_at, started_at, completed_at, updated_at)
                VALUES (?, ?, ?, 'image', ?, 'none', '无模板优化', 'p', 1, NULL, 1, 1, 1, 0,
                        'completed', 'auto', '1:1', '1024', '1024x1024', 'm', NULL, 0, NULL,
                        ?, ?, ?, ?)
                """,
                (task_id, user_id, admin_visible, f"任务 {task_id}", now, now, now, now),
            )
            generation_id = f"generation-{task_id}"
            conn.execute(
                """
                INSERT INTO generations
                    (id, task_id, user_id, product_original_name, product_path, input_paths, template_key,
                     template_name, prompt, requested_count, status, error_message, channel_id, sort_order,
                     created_at, completed_at, quality, task_type, aspect_ratio, resolution, output_size, model)
                VALUES (?, ?, ?, 'input.png', ?, ?, 'none', '无模板优化', 'p', 1, 'completed', NULL,
                        NULL, 0, ?, ?, 'auto', 'image', '1:1', '1024', '1024x1024', 'm')
                """,
                (generation_id, task_id, user_id, str(upload_path), self.database.dump_path_list([upload_path]), now, now),
            )
            conn.execute(
                """
                INSERT INTO generated_images
                    (id, generation_id, filename, storage_path, created_at)
                VALUES (?, ?, 'output.png', ?, ?)
                """,
                (f"image-{task_id}", generation_id, str(output_path), now),
            )

    def test_tasks_have_admin_visible_default_private(self):
        with self.database.connect() as conn:
            columns = {row["name"] for row in conn.execute("PRAGMA table_info(tasks)").fetchall()}
            conn.execute(
                """
                INSERT INTO tasks
                    (id, user_id, task_type, task_name, template_key, template_name, prompt,
                     requested_count, channel_id, total_items, total_images, completed_images, failed_items,
                     status, quality, aspect_ratio, resolution, output_size, model, error_message,
                     stop_requested, retry_of, created_at, started_at, completed_at, updated_at)
                VALUES ('default-private', 2, 'image', '默认私有', 'none', '无模板优化', 'p',
                        1, NULL, 1, 1, 0, 0, 'queued', 'auto', '1:1', '1024', '1024x1024',
                        'm', NULL, 0, NULL, ?, NULL, NULL, ?)
                """,
                (self.database.now_iso(), self.database.now_iso()),
            )
            row = conn.execute("SELECT * FROM tasks WHERE id = 'default-private'").fetchone()

        self.assertIn("admin_visible", columns)
        self.assertEqual(row["admin_visible"], 0)

    def test_task_response_exposes_admin_visible(self):
        self._insert_task("visible-task", 2, admin_visible=1)

        data = self.image_controller.get_task_detail("visible-task", self.owner)

        self.assertTrue(data["task"]["admin_visible"])

    def test_owner_can_toggle_admin_visibility(self):
        self._insert_task("owner-task", 2, admin_visible=0)

        payload = self.schemas.TaskVisibilityUpdate(admin_visible=True)
        data = self.image_controller.update_task_visibility("owner-task", payload, self.owner)

        self.assertTrue(data["task"]["admin_visible"])

        hidden = self.image_controller.update_task_visibility(
            "owner-task",
            self.schemas.TaskVisibilityUpdate(admin_visible=False),
            self.owner,
        )
        self.assertFalse(hidden["task"]["admin_visible"])

    def test_admin_only_sees_authorized_tasks_and_can_filter_by_user(self):
        self._insert_task("private-task", 2, admin_visible=0)
        self._insert_task("visible-owner-task", 2, admin_visible=1)
        self._insert_task("visible-other-task", 3, admin_visible=1)

        data = self.image_controller.list_tasks(page=1, page_size=12, user=self.admin)
        ids = {item["id"] for item in data["items"]}
        filtered = self.image_controller.list_tasks(page=1, page_size=12, user_id=2, user=self.admin)
        filtered_ids = {item["id"] for item in filtered["items"]}

        self.assertEqual(ids, {"visible-owner-task", "visible-other-task"})
        self.assertEqual(filtered_ids, {"visible-owner-task"})

    def test_task_list_counts_visible_generated_images(self):
        self._insert_task("owner-task", 2, admin_visible=0)
        self._insert_task("other-task", 3, admin_visible=0)

        data = self.image_controller.list_tasks(page=1, page_size=12, user=self.owner)

        self.assertEqual(data["image_total"], 1)

    def test_admin_cannot_open_private_task_resources(self):
        self._insert_task("private-task", 2, admin_visible=0)

        blocked_calls = [
            lambda: self.image_controller.get_task_detail("private-task", self.admin),
            lambda: self.image_controller.thumbnail_image("image-private-task", self.admin),
            lambda: self.image_controller.download_task_images("private-task", user=self.admin),
        ]
        for call in blocked_calls:
            with self.assertRaises(HTTPException) as raised:
                call()
            self.assertEqual(raised.exception.status_code, 403)

    def test_task_changes_uses_admin_visibility_and_user_filter(self):
        self._insert_task("private-task", 2, admin_visible=0)
        self._insert_task("visible-owner-task", 2, admin_visible=1)
        self._insert_task("visible-other-task", 3, admin_visible=1)

        data = self.image_controller.list_task_changes(
            cursor="2000-01-01T00:00:00+00:00",
            page=1,
            page_size=12,
            user_id=2,
            user=self.admin,
        )
        task_ids = {item["id"] for item in data["tasks"]}
        image_task_ids = {item["task_id"] for item in data["new_images"]}

        self.assertEqual(task_ids, {"visible-owner-task"})
        self.assertEqual(image_task_ids, {"visible-owner-task"})


if __name__ == "__main__":
    unittest.main()
