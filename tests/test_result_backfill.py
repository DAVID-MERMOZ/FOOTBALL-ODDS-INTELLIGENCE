import sqlite3
import unittest

from result_backfill import (
    normalize_team, parse_result_row, find_fixture_match, apply_result_candidate
)


class ResultBackfillTests(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(":memory:")
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("""
            CREATE TABLE fixtures (
                fixture_id INTEGER PRIMARY KEY,
                status_short TEXT, status_long TEXT,
                home_goals INTEGER, away_goals INTEGER,
                result_1x2 TEXT, result_btts TEXT,
                result_verified_at TEXT,
                result_source_provider TEXT, result_source_updated_at TEXT,
                result_crosscheck_provider TEXT, result_crosscheck_updated_at TEXT,
                result_crosscheck_status TEXT,
                result_crosscheck_home_goals INTEGER,
                result_crosscheck_away_goals INTEGER,
                last_seen_at TEXT
            )
        """)
        self.conn.execute("""
            INSERT INTO fixtures(fixture_id,status_short,home_goals,away_goals)
            VALUES(1,'NS',NULL,NULL)
        """)
        self.fixture = {
            "fixture_id": 1,
            "kickoff_utc": "2026-12-01T18:00:00+00:00",
            "home_team": "Manchester United",
            "away_team": "Chelsea"
        }

    def tearDown(self):
        self.conn.close()

    def test_team_alias_normalization(self):
        self.assertEqual(normalize_team("Man Utd"), normalize_team("Manchester United"))

    def test_common_provider_team_aliases_normalize_consistently(self):
        self.assertEqual(normalize_team("FC Bayern München"), normalize_team("Bayern Munich"))
        self.assertEqual(normalize_team("Olympique de Marseille"), normalize_team("Marseille"))
        self.assertEqual(normalize_team("R. Racing Club"), normalize_team("Racing Santander"))

    def test_parse_final_score_validates_result_code(self):
        self.assertEqual(parse_result_row({"ft_home":"2","ft_away":"1","ft_result":"H"}), (2,1))
        self.assertIsNone(parse_result_row({"ft_home":"2","ft_away":"1","ft_result":"D"}))
        self.assertIsNone(parse_result_row({"ft_home":"","ft_away":"0","ft_result":"A"}))

    def test_fixture_match_requires_teams_and_close_date(self):
        row = {"date":"2026-12-01","home":"Man Utd","away":"Chelsea"}
        self.assertEqual(find_fixture_match(row, [self.fixture])["fixture_id"], 1)
        wrong = {"date":"2026-12-10","home":"Man Utd","away":"Chelsea"}
        self.assertIsNone(find_fixture_match(wrong, [self.fixture]))

    def test_new_score_is_provisional_not_verified(self):
        status = apply_result_candidate(
            self.conn, self.fixture, (2,1), "fixturedl", "2026-12-05T06:56:18Z"
        )
        row = self.conn.execute("SELECT * FROM fixtures WHERE fixture_id=1").fetchone()
        self.assertEqual(status, "PROVISIONAL")
        self.assertEqual((row["home_goals"],row["away_goals"]), (2,1))
        self.assertEqual(row["result_source_provider"], "open_matchday:fixturedl")
        self.assertIsNone(row["result_verified_at"])
        self.assertEqual(row["result_crosscheck_status"], "PROVISIONAL")

    def test_existing_score_is_never_overwritten_by_backfill(self):
        self.conn.execute(
            "UPDATE fixtures SET home_goals=1,away_goals=0,result_verified_at='2026-12-02T00:00:00Z' WHERE fixture_id=1"
        )
        status = apply_result_candidate(
            self.conn, self.fixture, (1,0), "espn", "2026-12-05T06:56:18Z"
        )
        self.assertEqual(status, "MATCHED")
        status = apply_result_candidate(
            self.conn, self.fixture, (2,0), "espn", "2026-12-05T06:56:18Z"
        )
        row = self.conn.execute("SELECT * FROM fixtures WHERE fixture_id=1").fetchone()
        self.assertEqual(status, "CONFLICT")
        self.assertEqual((row["home_goals"],row["away_goals"]), (1,0))
        self.assertEqual((row["result_crosscheck_home_goals"],row["result_crosscheck_away_goals"]), (2,0))
        self.assertEqual(row["result_crosscheck_status"], "CONFLICT")


if __name__ == "__main__":
    unittest.main()
