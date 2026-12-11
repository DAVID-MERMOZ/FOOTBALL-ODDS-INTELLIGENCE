import unittest
import sqlite3
import json
from datetime import datetime, timezone, timedelta
from snapshot_scheduler import (
    classify_phase, capture_state_key, capture_state_complete, parse_final_score,
    parse_bookmaker_filter, filter_event_bookmakers,
    merge_event_markets, missing_market_keys, market_fallback_due,
    mark_market_fallback, capture_retry_due, score_sync_due, mark_capture,
    is_upcoming_fixture
)

UTC = timezone.utc

class ThreeSnapshotScheduleTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 4, 12, 0, tzinfo=UTC)

    def test_default_bookmaker_filter_is_betclic_fr(self):
        self.assertEqual(parse_bookmaker_filter("betclic_fr"), ["betclic_fr"])

    def test_bookmaker_filter_rejects_empty_configuration(self):
        with self.assertRaises(ValueError):
            parse_bookmaker_filter(" , ")

    def test_event_filter_excludes_other_bookmakers(self):
        event = {"bookmakers": [
            {"key": "betclic_fr", "title": "Betclic"},
            {"key": "pinnacle", "title": "Pinnacle"},
        ]}
        filtered = filter_event_bookmakers(event, ["betclic_fr"])
        self.assertEqual([b["key"] for b in filtered["bookmakers"]], ["betclic_fr"])
        self.assertEqual(len(event["bookmakers"]), 2)

    def test_j_minus_1_window(self):
        self.assertEqual(classify_phase(self.now + timedelta(hours=24), self.now), "J_MINUS_1")
        self.assertEqual(classify_phase(self.now + timedelta(hours=18), self.now), "J_MINUS_1")
        self.assertEqual(classify_phase(self.now + timedelta(hours=30), self.now), "J_MINUS_1")
        self.assertEqual(classify_phase(self.now + timedelta(hours=17, minutes=50), self.now), "J_MINUS_1")
        self.assertEqual(classify_phase(self.now + timedelta(hours=30, minutes=10), self.now), "J_MINUS_1")

    def test_h_minus_5_window(self):
        self.assertEqual(classify_phase(self.now + timedelta(hours=5), self.now), "H_MINUS_5")
        self.assertEqual(classify_phase(self.now + timedelta(hours=4, minutes=10), self.now), "H_MINUS_5")
        self.assertEqual(classify_phase(self.now + timedelta(hours=4, minutes=20), self.now), "H_MINUS_5")
        self.assertEqual(classify_phase(self.now + timedelta(hours=5, minutes=40), self.now), "H_MINUS_5")
        self.assertEqual(classify_phase(self.now + timedelta(hours=4, minutes=30), self.now), "H_MINUS_5")
        self.assertEqual(classify_phase(self.now + timedelta(hours=5, minutes=30), self.now), "H_MINUS_5")

    def test_h_minus_1_one_hour_window(self):
        # H-1 capture accepts 35–75 minutes to absorb cron jitter.
        self.assertEqual(classify_phase(self.now + timedelta(minutes=75), self.now), "H_MINUS_1")
        self.assertEqual(classify_phase(self.now + timedelta(minutes=60), self.now), "H_MINUS_1")
        self.assertEqual(classify_phase(self.now + timedelta(minutes=35), self.now), "H_MINUS_1")
        self.assertIsNone(classify_phase(self.now + timedelta(minutes=34), self.now))
        self.assertIsNone(classify_phase(self.now + timedelta(minutes=76), self.now))
        self.assertIsNone(classify_phase(self.now + timedelta(minutes=15), self.now))

    def test_outside_windows_is_not_captured(self):
        for minutes in (31 * 60, 30 * 60 + 11, 17 * 60 + 49, 6 * 60, 5 * 60 + 41, 4 * 60 + 9, 3 * 60, 76, 34, 16, -1):
            self.assertIsNone(classify_phase(self.now + timedelta(minutes=minutes), self.now))

    def test_future_fixture_is_discovered_outside_capture_windows(self):
        kickoff = self.now + timedelta(days=4)
        self.assertTrue(is_upcoming_fixture(kickoff, self.now))
        self.assertIsNone(classify_phase(kickoff, self.now))
        self.assertFalse(is_upcoming_fixture(self.now - timedelta(minutes=1), self.now))

    def test_partial_market_coverage_accumulates_across_retries_same_source(self):
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        conn.execute("CREATE TABLE sync_state (state_key TEXT PRIMARY KEY, state_value TEXT, updated_at TEXT)")
        first = [
            (1, None, "Betclic", "1X2", selection, 2.0, self.now.isoformat(),
             "H_MINUS_5", None, "h2h", "betclic_fr", "the_odds_api")
            for selection in ("1", "X", "2")
        ]
        second = [
            (1, None, "Betclic", "BTTS", selection, 2.0, self.now.isoformat(),
             "H_MINUS_5", None, "btts", "betclic_fr", "the_odds_api")
            for selection in ("YES", "NO")
        ]
        mark_capture(conn, "event-merge", "H_MINUS_5", self.now.isoformat(), first)
        self.assertFalse(capture_state_complete(conn.execute(
            "SELECT state_value FROM sync_state WHERE state_key=?",
            (capture_state_key("event-merge", "H_MINUS_5"),)
        ).fetchone()["state_value"]))
        mark_capture(conn, "event-merge", "H_MINUS_5", (self.now + timedelta(minutes=15)).isoformat(), second)
        saved = conn.execute(
            "SELECT state_value FROM sync_state WHERE state_key=?",
            (capture_state_key("event-merge", "H_MINUS_5"),)
        ).fetchone()["state_value"]
        self.assertTrue(capture_state_complete(saved))
        conn.close()

    def test_later_phase_is_independent_from_missed_earlier_phase(self):
        # Phase keys are independent: missing J-1 cannot suppress H-5 or H_MINUS_1.
        self.assertNotEqual(capture_state_key("event-1", "J_MINUS_1"),
                            capture_state_key("event-1", "H_MINUS_5"))
        self.assertNotEqual(capture_state_key("event-1", "H_MINUS_5"),
                            capture_state_key("event-1", "H_MINUS_1"))

    def test_partial_market_state_is_retried(self):
        self.assertFalse(capture_state_complete('{"markets":["1X2"]}'))
        self.assertFalse(capture_state_complete('{"markets":[]}'))
        self.assertFalse(capture_state_complete('{"markets":["1X2","BTTS"]}'))

    def test_market_names_without_all_outcomes_are_not_complete(self):
        from snapshot_scheduler import capture_state_complete
        partial = {"outcomes_by_bookmaker": {
            "betclic_fr": {"1X2": ["1", "X"], "BTTS": ["YES", "NO"]}
        }}
        self.assertFalse(capture_state_complete(__import__("json").dumps(partial)))
        partial["outcomes_by_bookmaker"]["betclic_fr"]["1X2"] = ["1", "X", "2"]
        self.assertTrue(capture_state_complete(__import__("json").dumps(partial)))

    def test_outcomes_from_different_bookmakers_cannot_be_combined(self):
        from snapshot_scheduler import capture_state_complete
        state = {"outcomes_by_bookmaker": {
            "betclic_fr": {"1X2": ["1", "X", "2"]},
            "pinnacle": {"BTTS": ["YES", "NO"]}
        }}
        self.assertFalse(capture_state_complete(__import__("json").dumps(state)))

    def test_outcomes_from_different_source_providers_cannot_be_combined(self):
        state = {"outcomes_by_bookmaker": {
            "betclic_fr|the_odds_api": {"1X2": ["1", "X", "2"]},
            "betclic_fr|betclic_public_api": {"BTTS": ["YES", "NO"]}
        }}
        self.assertFalse(capture_state_complete(json.dumps(state)))

    def test_legacy_state_without_market_coverage_is_not_assumed_complete(self):
        # Older scheduler versions marked any non-empty response as complete.
        self.assertFalse(capture_state_complete('{"captured_at":"2026-12-04T12:00:00Z","rows":3}'))

    def test_completed_score_requires_both_valid_nonnegative_scores(self):
        event = {
            "completed": True, "home_team": "Home", "away_team": "Away",
            "scores": [{"name": "Home", "score": "2"}, {"name": "Away", "score": "1"}]
        }
        self.assertEqual(parse_final_score(event), (2, 1))
        self.assertIsNone(parse_final_score({**event, "scores": [{"name": "Home", "score": "2"}]}))
        self.assertIsNone(parse_final_score({**event, "scores": [{"name": "Home", "score": "-1"}, {"name": "Away", "score": "0"}]}))
        self.assertIsNone(parse_final_score({**event, "completed": False}))


    def test_missing_market_detection_identifies_only_missing_btts(self):
        rows = [
            (1, None, "Betclic", "1X2", selection, 2.0,
             "2026-12-04T12:00:00+00:00", "H_MINUS_5", None, "h2h",
             "betclic_fr", "the_odds_api")
            for selection in ("1", "X", "2")
        ]
        self.assertEqual(missing_market_keys(rows), ["btts"])

    def test_separate_market_response_merges_without_other_bookmakers(self):
        primary = {"bookmakers": [{
            "key": "betclic_fr", "title": "Betclic",
            "markets": [{"key": "h2h", "outcomes": [
                {"name": "Home", "price": 2.0},
                {"name": "Draw", "price": 3.0},
                {"name": "Away", "price": 4.0}
            ]}]
        }]}
        supplemental = {"bookmakers": [
            {"key": "betclic_fr", "title": "Betclic",
             "markets": [{"key": "btts", "outcomes": [
                 {"name": "Yes", "price": 1.8}, {"name": "No", "price": 2.0}
             ]}]},
            {"key": "pinnacle", "title": "Pinnacle",
             "markets": [{"key": "btts", "outcomes": [
                 {"name": "Yes", "price": 1.8}, {"name": "No", "price": 2.0}
             ]}]}
        ]}
        merged = merge_event_markets(primary, supplemental, ["betclic_fr"])
        self.assertEqual({m["key"] for m in merged["bookmakers"][0]["markets"]}, {"h2h", "btts"})
        self.assertEqual([b["key"] for b in merged["bookmakers"]], ["betclic_fr"])

    def test_market_fallback_has_thirty_minute_cooldown(self):
        conn = sqlite3.connect(":memory:")
        conn.execute("CREATE TABLE sync_state (state_key TEXT PRIMARY KEY, state_value TEXT, updated_at TEXT)")
        now = datetime(2026, 12, 4, 12, 0, tzinfo=UTC)
        self.assertTrue(market_fallback_due(conn, "event-1", "H_MINUS_5", now))
        mark_market_fallback(conn, "event-1", "H_MINUS_5", now.isoformat(), ["btts"], [])
        self.assertFalse(market_fallback_due(conn, "event-1", "H_MINUS_5", now + timedelta(minutes=15)))
        self.assertTrue(market_fallback_due(conn, "event-1", "H_MINUS_5", now + timedelta(minutes=30)))
        conn.close()


    def test_partial_capture_retry_cooldown_is_phase_aware(self):
        conn = sqlite3.connect(":memory:")
        conn.execute("CREATE TABLE sync_state (state_key TEXT PRIMARY KEY, state_value TEXT, updated_at TEXT)")
        now = datetime(2026, 12, 4, 12, 0, tzinfo=UTC)
        self.assertTrue(capture_retry_due(conn, "event-1", "H_MINUS_5", now))
        conn.execute(
            "INSERT INTO sync_state VALUES(?,?,?)",
            ("snapshot:event-1:H_MINUS_5",
             json.dumps({"captured_at": now.isoformat()}), now.isoformat())
        )
        self.assertFalse(capture_retry_due(conn, "event-1", "H_MINUS_5", now + timedelta(minutes=15)))
        self.assertTrue(capture_retry_due(conn, "event-1", "H_MINUS_5", now + timedelta(minutes=30)))
        conn.execute(
            "INSERT OR REPLACE INTO sync_state VALUES(?,?,?)",
            ("snapshot:event-2:J_MINUS_1",
             json.dumps({"captured_at": now.isoformat()}), now.isoformat())
        )
        self.assertFalse(capture_retry_due(conn, "event-2", "J_MINUS_1", now + timedelta(hours=5)))
        self.assertTrue(capture_retry_due(conn, "event-2", "J_MINUS_1", now + timedelta(hours=6)))
        conn.close()


    def test_forced_score_sync_bypasses_three_day_checkpoint_only_when_enabled(self):
        now = datetime(2026, 12, 6, 6, 0, tzinfo=UTC)
        next_sync = now + timedelta(days=2)
        self.assertFalse(score_sync_due(now, next_sync, force=False))
        self.assertTrue(score_sync_due(now, next_sync, force=True))
        self.assertTrue(score_sync_due(now, now - timedelta(hours=1), force=False))

    def test_naive_datetimes_are_treated_as_utc(self):
        kickoff = datetime(2026, 12, 4, 17, 0)
        now = datetime(2026, 12, 4, 12, 0)
        self.assertEqual(classify_phase(kickoff, now), "H_MINUS_5")

if __name__ == "__main__":
    unittest.main()
