import sqlite3
import unittest

from database import SCHEMA, insert_odds


class DatabaseIntegrityTests(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(":memory:")
        self.conn.executescript(SCHEMA)
        self.conn.execute(
            """INSERT INTO fixtures(
                fixture_id, league_id, league_name, season, home_team, away_team,
                kickoff_utc, last_seen_at
            ) VALUES(1, 10, 'Test League', 2026, 'Home', 'Away',
                     '2026-12-10T18:00:00+00:00', '2026-12-03T10:00:00+00:00')"""
        )

    def tearDown(self):
        self.conn.close()

    def row(self, odd=2.0, captured="2026-12-03T10:00:00+00:00"):
        return (1, None, "TestBook", "1X2", "1", odd, captured,
                "PREMATCH", None, "h2h")

    def test_duplicate_snapshot_is_not_inserted_twice(self):
        first = insert_odds(self.conn, [self.row()])
        second = insert_odds(self.conn, [self.row()])
        self.assertEqual(first, 1)
        self.assertEqual(second, 0)
        count = self.conn.execute("SELECT COUNT(*) FROM odds_snapshots").fetchone()[0]
        self.assertEqual(count, 1)

    def test_distinct_capture_times_are_preserved(self):
        rows = [
            self.row(captured="2026-12-03T10:00:00+00:00"),
            self.row(captured="2026-12-03T11:00:00+00:00"),
        ]
        self.assertEqual(insert_odds(self.conn, rows), 2)
        count = self.conn.execute("SELECT COUNT(*) FROM odds_snapshots").fetchone()[0]
        self.assertEqual(count, 2)

    def test_three_phases_are_persisted_as_distinct_snapshots(self):
        phases = [
            ("J_MINUS_1", "2026-12-09T18:00:00+00:00"),
            ("H_MINUS_5", "2026-12-10T13:00:00+00:00"),
            ("PREMATCH", "2026-12-10T17:55:00+00:00"),
        ]
        rows = [
            (1, None, "TestBook", "1X2", "1", 2.0, captured, phase, None, "h2h")
            for phase, captured in phases
        ]
        self.assertEqual(insert_odds(self.conn, rows), 3)
        saved = self.conn.execute(
            "SELECT phase, captured_at FROM odds_snapshots ORDER BY captured_at"
        ).fetchall()
        self.assertEqual([row[0] for row in saved], ["J_MINUS_1", "H_MINUS_5", "PREMATCH"])
        self.assertEqual(len({row[1] for row in saved}), 3)

    def test_database_rejects_odds_at_or_below_one(self):
        inserted = insert_odds(self.conn, [self.row(odd=1.0)])
        self.assertEqual(inserted, 0)
        count = self.conn.execute("SELECT COUNT(*) FROM odds_snapshots").fetchone()[0]
        self.assertEqual(count, 0)

    def test_fixture_foreign_key_is_enforced(self):
        with self.assertRaises(sqlite3.IntegrityError):
            insert_odds(self.conn, [(999, None, "TestBook", "1X2", "1", 2.0,
                                     "2026-12-03T10:00:00+00:00", "PREMATCH", None, "h2h")])


if __name__ == "__main__":
    unittest.main()
