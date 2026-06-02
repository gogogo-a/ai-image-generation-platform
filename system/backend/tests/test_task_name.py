import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

with tempfile.TemporaryDirectory() as tmp:
    os.environ['APP_DATA_DIR'] = tmp
    from app import database
    from app.services.serializers import task_response

    database.init_db()
    with database.connect() as conn:
        columns = {row['name'] for row in conn.execute('PRAGMA table_info(tasks)').fetchall()}
        assert 'task_name' in columns
        row = conn.execute(
            """
            SELECT * FROM tasks WHERE id = ?
            """,
            ('missing',),
        ).fetchone()

    from app.services.task_service import normalize_task_name

    assert normalize_task_name('', '图片生成').startswith('图片生成 ')
    assert normalize_task_name('  夏季主图  ', '图片生成') == '夏季主图'
    try:
        normalize_task_name('x' * 81, '图片生成')
    except Exception as exc:
        assert getattr(exc, 'status_code', None) == 400
    else:
        raise AssertionError('long task name should fail')

    with database.connect() as conn:
        now = database.now_iso()
        conn.execute(
            """
            INSERT INTO tasks
                (id, user_id, task_type, task_name, template_key, template_name, prompt, requested_count,
                 channel_id, total_items, total_images, completed_images, failed_items, status, quality,
                 aspect_ratio, resolution, output_size, model, error_message, stop_requested, retry_of,
                 created_at, started_at, completed_at)
            VALUES (?, 1, 'image', ?, 'none', '无模板优化', 'p', 1, NULL, 1, 1, 0, 0, 'queued',
                    'auto', '1:1', '1024', '1024x1024', 'm', NULL, 0, NULL, ?, NULL, NULL)
            """,
            ('named-task', '夏季主图', now),
        )
        row = conn.execute('SELECT * FROM tasks WHERE id = ?', ('named-task',)).fetchone()
        assert task_response(row)['task_name'] == '夏季主图'
        total = conn.execute(
            "SELECT COUNT(*) AS total FROM tasks WHERE task_name LIKE ?",
            ('%夏季%',),
        ).fetchone()['total']
        assert total == 1
