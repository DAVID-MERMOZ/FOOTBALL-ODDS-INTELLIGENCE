import sqlite3
import unittest
from datetime import datetime, timezone

from main import save_scores_sync_state


class ScoreSyncCheckpointTests(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(":memory:")
        self.conn.execute("CREATE TABLE sync_state (state_key TEXT PRIMARY KEY, state_value TEXT NOT NULL, updated_at TEXT NOT NULL)")

    def tearDown(self):
        self.conn.close()

    def test_incomplete_sync_does_not_advance_checkpoint(self):
        self.conn.execute("INSERT INTO sync_state VALUES('scores_last_sync', '2026-12-01T00:00:00+00:00', 'old')")
        now = datetime(2026, 12, 3, tzinfo=timezone.utc)
        self.assertFalse(save_scores_sync_state(self.conn, now, False))
        value = self.conn.execute("SELECT state_value FROM sync_state WHERE state_key='scores_last_sync'").fetchone()[0]
        self.assertEqual(value, "2026-12-01T00:00:00+00:00")

    def test_complete_sync_advances_checkpoint(self):
        now = datetime(2026, 12, 3, tzinfo=timezone.utc)
        self.assertTrue(save_scores_sync_state(self.conn, now, True))
        value = self.conn.execute("SELECT state_value FROM sync_state WHERE state_key='scores_last_sync'").fetchone()[0]
        self.assertEqual(value, now.isoformat())


if __name__ == "__main__":
    unittest.main()
