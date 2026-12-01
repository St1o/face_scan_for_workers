import tempfile
from pathlib import Path
import unittest
import zipfile

import cv2

import deep_vision as vision
import demo_files
import platform_data as data


class PlatformTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        vision.DB_PATH = Path(self.tmp.name) / "test.sqlite3"
        self.db = data.connect()

    def tearDown(self):
        self.db.close()
        self.tmp.cleanup()

    def test_pending_approval_role_change_session_and_history(self):
        user_id = data.add_employee(self.db, "Test employee", "123", "2000-01-01")
        self.assertEqual(data.pending_count(self.db), 1)
        with self.assertRaises(PermissionError):
            data.start_session(self.db, user_id)
        self.assertFalse(data.can_open(self.db, user_id, "low/docx"))
        data.approve(self.db, user_id, "worker")
        session_id = data.start_session(self.db, user_id)
        self.assertTrue(data.can_open(self.db, user_id, "low/docx"))
        self.assertTrue(data.can_open(self.db, user_id, "middle/xlsx"))
        self.assertFalse(data.can_open(self.db, user_id, "high/mp4"))
        with self.assertRaises(PermissionError):
            data.open_file(self.db, session_id, "high/mp4")
        data.open_file(self.db, session_id, "middle/xlsx")
        # A second connection represents the concurrently running admin application.
        admin_db = data.connect()
        try:
            online = data.online_sessions(admin_db)
            self.assertEqual(online[user_id]["current_file"], "middle/xlsx")
            self.assertEqual(admin_db.execute("SELECT COUNT(*) FROM file_history WHERE user_id=?",
                                               (user_id,)).fetchone()[0], 1)
            data.add_remark(admin_db, user_id, "Please check your report")
            self.assertEqual(self.db.execute("SELECT text FROM remarks WHERE user_id=?",
                                             (user_id,)).fetchone()[0], "Please check your report")
            data.approve(admin_db, user_id, "visitor")
            self.assertFalse(data.can_open(self.db, user_id, "middle/xlsx"))
            data.close_file(self.db, session_id)
            self.assertIsNone(data.online_sessions(admin_db)[user_id]["current_file"])
            data.disable(admin_db, user_id)
            self.assertNotIn(user_id, data.online_sessions(admin_db))
            self.assertEqual(self.db.execute("SELECT COUNT(*) FROM file_history WHERE user_id=?",
                                             (user_id,)).fetchone()[0], 1)
        finally:
            admin_db.close()

    def test_twelve_real_sample_resources(self):
        old_root = demo_files.ROOT
        demo_files.ROOT = Path(self.tmp.name) / "content"
        try:
            demo_files.ensure_files()
            self.assertEqual(len(data.catalog()), 12)
            for record in data.catalog():
                path = demo_files.path_for(record["key"])
                self.assertTrue(path.exists())
                if record["kind"] == "folder":
                    self.assertTrue(path.is_dir())
                    self.assertIn("README.txt", demo_files.preview_text(record["key"]))
                elif record["kind"] == "mp4":
                    capture = cv2.VideoCapture(str(path))
                    try:
                        self.assertTrue(capture.isOpened())
                        self.assertTrue(capture.read()[0])
                    finally:
                        capture.release()
                else:
                    with zipfile.ZipFile(path) as archive:
                        self.assertIn("[Content_Types].xml", archive.namelist())
                    self.assertIn(record["level"], demo_files.preview_text(record["key"]))
        finally:
            demo_files.ROOT = old_root

    def test_employee_file_requires_admin_approval_and_role(self):
        old_root = demo_files.ROOT
        demo_files.ROOT = Path(self.tmp.name) / "content"
        try:
            source = Path(self.tmp.name) / "report.txt"
            source.write_text("Рабочий отчёт", encoding="utf-8")
            employee = data.add_employee(self.db, "Алексей", approved=True)
            session = data.start_session(self.db, employee)
            request_id = data.add_file(self.db, source, owner_id=employee)
            self.assertEqual(len(data.file_requests(self.db)), 1)
            self.assertIsNone(data.item(f"upload/{request_id}", self.db))
            with self.assertRaises(PermissionError):
                data.open_file(self.db, session, f"upload/{request_id}")
            admin_db = data.connect()
            try:
                data.decide_file(admin_db, request_id, True, 'worker')
                self.assertFalse(data.can_open(self.db, employee, f"upload/{request_id}"))
                data.approve(admin_db, employee, 'worker')
                self.assertEqual(demo_files.preview_text(f"upload/{request_id}", self.db), "Рабочий отчёт")
                data.open_file(self.db, session, f"upload/{request_id}")
                self.assertEqual(data.item(f"upload/{request_id}", admin_db)['level'], 'Средний')
                self.assertEqual(len(data.file_requests(admin_db)), 0)
                admin_file = data.add_file(admin_db, "Новая папка", role='admin', directory=True)
                self.assertTrue(demo_files.path_for(f"upload/{admin_file}", admin_db).is_dir())
                self.assertFalse(data.can_open(self.db, employee, f"upload/{admin_file}"))
                denied = data.add_file(admin_db, source, owner_id=employee)
                data.decide_file(admin_db, denied, False)
                self.assertIsNone(data.item(f"upload/{denied}", self.db))
            finally:
                admin_db.close()
        finally:
            demo_files.ROOT = old_root


if __name__ == "__main__":
    unittest.main()
