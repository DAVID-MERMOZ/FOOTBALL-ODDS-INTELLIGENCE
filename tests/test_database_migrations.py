import os
import tempfile
import unittest
from unittest.mock import patch

import database


class DatabaseTimestampMigrationTests(unittest.TestCase):
    def test_timestamp_kind_is_backfilled_only_from_explicit_provider(self):
        with tempfile.TemporaryDirectory() as directory:
            db_path = os.path.join(directory, "migration.db")
            with patch.object(database, "DB_PATH", db_path):
                conn = database.connect()
                conn.execute("""
                    INSERT INTO fixtures(
                        fixture_id, league_id, league_name, season,
                        home_team, away_team, kickoff_utc, last_seen_at
                    ) VALUES(1, 1, 'Test League', 2026, 'Home', 'Away',
                             '2026-12-07T12:00:00+00:00', '2026-12-06T12:00:00+00:00')
                """)
                rows = [
                    (1, "Betclic", "1X2", "1", 2.1, "2026-12-06T12:00:00+00:00",
                     "H_MINUS_5", "2026-12-06T11:59:00+00:00", "betclic_fr",
                     "the_odds_api", None),
                    (1, "Betclic", "BTTS", "YES", 1.8, "2026-12-06T12:00:00+00:00",
                     "H_MINUS_5", "2026-12-06T12:00:00+00:00", "betclic_fr",
                     "betclic_public_api", None),
                    (1, "Legacy", "1X2", "X", 3.0, "2026-12-06T12:01:00+00:00",
                     "H_MINUS_5", None, None, None, None),
                ]
                conn.executemany("""
                    INSERT INTO odds_snapshots(
                        fixture_id, bookmaker_name, market_key, selection, odd,
                        captured_at, phase, source_updated_at, bookmaker_key,
                        source_provider, source_timestamp_kind
                    ) VALUES(?,?,?,?,?,?,?,?,?,?,?)
                """, rows)
                conn.commit()
                conn.close()

                migrated = database.connect()
                kinds = migrated.execute("""
                    SELECT source_provider, source_timestamp_kind
                    FROM odds_snapshots ORDER BY id
                """).fetchall()
                self.assertEqual(kinds[0]["source_timestamp_kind"], "provider_updated_at")
                self.assertEqual(kinds[1]["source_timestamp_kind"], "observed_at")
                self.assertIsNone(kinds[2]["source_timestamp_kind"])
                self.assertIsNone(migrated.execute(
                    "SELECT bookmaker_key FROM odds_snapshots WHERE id=3"
                ).fetchone()[0])
                migrated.close()


if __name__ == "__main__":
    unittest.main()
