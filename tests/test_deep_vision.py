from pathlib import Path
import sqlite3
import tempfile
import unittest

import numpy as np

import deep_vision as dv


class DeepVisionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        dv.DB_PATH = Path(self.tmp.name) / "test.sqlite3"
        self.db = dv.connect()

    def tearDown(self):
        self.db.close()
        self.tmp.cleanup()

    def test_roles_deny_higher_zone(self):
        self.assertTrue(dv.allowed("visitor", "lobby"))
        self.assertFalse(dv.allowed("visitor", "workplace"))
        self.assertTrue(dv.allowed("worker", "workplace"))
        self.assertFalse(dv.allowed("worker", "administration"))
        self.assertTrue(dv.allowed("admin", "administration"))
        self.assertFalse(dv.allowed("other", "lobby"))

    def test_absent_unknown_or_multiple_faces_use_lowest_access(self):
        self.assertEqual(dv.effective_level([]), -1)
        self.assertEqual(dv.effective_level(["admin", None]), -1)
        self.assertEqual(dv.effective_level(["admin", "worker"]), 1)
        self.assertEqual(dv.effective_level(["worker", "visitor"]), 0)

    def test_existing_database_gains_employee_fields(self):
        old_path = Path(self.tmp.name) / "old.sqlite3"
        old = sqlite3.connect(old_path)
        old.execute("CREATE TABLE users (id INTEGER PRIMARY KEY, name TEXT, role TEXT, active INTEGER)")
        old.execute("INSERT INTO users(name,role,active) VALUES('Alexey','worker',1)")
        old.commit()
        old.close()
        dv.DB_PATH = old_path
        upgraded = dv.connect()
        try:
            row = upgraded.execute("SELECT name,phone,birth_date FROM users").fetchone()
            self.assertEqual(tuple(row), ("Alexey", "", ""))
        finally:
            upgraded.close()

    def test_deleting_user_removes_samples(self):
        with self.db:
            cursor = self.db.execute(
                "INSERT INTO users(name,role) VALUES(?,?)", ("Test", "worker")
            )
            user_id = cursor.lastrowid
            self.db.execute(
                "INSERT INTO samples(user_id,image) VALUES(?,?)", (user_id, b"test")
            )
            self.db.execute("DELETE FROM users WHERE id=?", (user_id,))
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM samples").fetchone()[0], 0)

    def test_depth_rejects_flat_and_missing(self):
        image = np.ones((480, 640), dtype=np.float32)
        self.assertIsNone(dv.depth_profile(image, (120, 100, 200, 200)))
        self.assertIsNone(dv.depth_profile(None, (120, 100, 200, 200)))

    def test_depth_match_requires_stored_template(self):
        with self.db:
            cursor = self.db.execute(
                "INSERT INTO users(name,role) VALUES('Test','worker')"
            )
            user_id = cursor.lastrowid
            self.db.execute(
                "INSERT INTO samples(user_id,image,depth_profile) VALUES(?,?,?)",
                (user_id, b"test", "[0,0,0,0.03,0,0.04,0,0,0]"),
            )
        self.assertTrue(dv.depth_matches(
            self.db, user_id, [0,0,0,0.03,0,0.04,0,0,0]
        ))
        self.assertFalse(dv.depth_matches(
            self.db, user_id, [1,1,1,1,1,1,1,1,1]
        ))


if __name__ == "__main__":
    unittest.main()
