import datetime as dt
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import willinghub_backup as backup

class BackupTests(unittest.TestCase):
    def test_snapshot(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder)/"source.db"
            target = Path(folder)/"target.db"
            with sqlite3.connect(source) as conn:
                conn.execute("create table sample (value integer)")
                conn.execute("insert into sample values (42)")
            with patch.object(backup, "DB", source):
                backup.snapshot(target)
            with sqlite3.connect(target) as conn:
                self.assertEqual(conn.execute("select value from sample").fetchone(), (42,))

    def test_retention(self):
        now = dt.datetime(2026,12,14,tzinfo=dt.timezone.utc)
        names = ["willinghub-"+day+"T030000000000Z.tar.gz" for day in
                 ["20261213","20261206","20261129","20261122","20261115","20261011","20260913","20260809","20260712","20260614"]]
        keep = backup.retention(names, now)
        self.assertTrue(set(names[:4]) <= keep)
        self.assertNotIn(names[-1], keep)
        self.assertNotIn(names[4], keep)
        self.assertIn(names[-2], keep)

if __name__ == "__main__":
    unittest.main()
